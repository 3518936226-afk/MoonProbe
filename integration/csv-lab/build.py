"""Build the standalone dual-reader CSV lab from a MoonProbe 0.4.1 checkout."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent


def need(condition, why):
    if not condition:
        raise ValueError(why)


def put(path, text):
    path.write_bytes(text.encode('utf8'))


def get(path):
    return path.read_text(encoding='utf8')


def parse():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project',type=Path,default=HERE.parent.parent,
                    help='MoonProbe checkout containing scripts/verify-downstream.py')
    ap.add_argument('--out',type=Path,required=True,help='fresh build directory')
    ap.add_argument('--cache',type=Path,help='Git cache used by verify-downstream')
    ap.add_argument('--archive',type=Path)
    ap.add_argument('--offline',action='store_true')
    ap.add_argument('--export-target',choices=['js','wasm-gc','wasm','native'],
                    nargs='+',default=['js'],help='backends for the exported moon test modules')
    return ap.parse_args()


def build(project, work, driver, args):
    # Resolve and test the same tree IDs as the regression gate. Do not
    # build a browser bundle from an arbitrary local fork or untested JS.
    records = work/'verified'
    args.cache = (args.cache or (project/'work/downstream-cache')).resolve()
    args.out = records
    args.target = ['js']
    driver['run'](args)
    sources = records/'sources'
    source = project/'integration/downstream/csv'
    adapter = get(source/'main.mbt').split('///|\nfn probe(')[0].rstrip()+'\n'
    imports = get(source/'moon.pkg').split('pkgtype')[0]
    for name in ('csv','candidate'):
        mods = {k:sources/k for k in ('probe','moonknob','moonvar')}
        mods['mooncsv'] = sources/name
        root = work/name
        driver['workspace'](root,mods,['csv'])
        put(root/'csv/main.mbt',adapter)
        put(root/'csv/moon.pkg',imports+'''pkgtype(kind: "foreign_library")

options(
  link: { "js": { "format": "esm" } },
)

supported_targets = "js"
''')
        shutil.copyfile(HERE/'bridge.mbt.in',root/'csv/bridge.mbt')
        sp.run(['moon','build','csv','--release','--target','js','--deny-warn','--frozen'],
               cwd=root,check=True,timeout=180)
        compiled, = (root/'_build/js/release/build').rglob('csv_partitions.js')
        shutil.copyfile(compiled,work/(name+'.mjs'))
    sp.run(['node', HERE/'test-real.mjs', work, records],check=True,timeout=120)
    config = configuration(project,records,driver)
    put(work/'expectations.json', json.dumps(config['inputs'],indent=2)+'\n')
    sp.run(['node',HERE/'test-all-plans.mjs',work],check=True,timeout=160)
    sp.run([sys.executable,'-B',HERE/'independent.py',work,sources,'js','wasm-gc','wasm'],
           check=True,timeout=600)
    put(work/'config.json', json.dumps(config)+'\n')
    sp.run([sys.executable,'-B',HERE/'test-exports.py',work,*args.export_target],check=True,timeout=600)
    return records


def wrap(source):
    body, mark, exports = source.rpartition('\nexport {')
    need(mark and exports.rstrip().rstrip(';').endswith('}'),'unexpected JS exports')
    names = {}
    for row in exports.rstrip().rstrip(';')[:-1].split(','):
        name, _, alias = row.strip().partition(' as ')
        need(re.fullmatch(r'[A-Za-z0-9_$]+',name),'bad export')
        names[alias or name] = name
    need(set(names) == {'inspectRead','searchReads'},'unexpected lab interface')
    return '(()=>{\n'+body+'\nreturn {'+','.join(k+':'+v for k,v in names.items())+'};})();'


def configuration(project, records, driver):
    sample = project/'integration/downstream/csv'
    source = get(sample/'main.mbt')
    adapter = source.split('///|\nfn allowed(')[0].rstrip()+'\n'
    imports = get(sample/'moon.pkg').split('pkgtype')[0].rstrip()+' for "test"\n'
    inputs = []
    for name,(data,status,events) in driver['EXPECTED'].items():
        inputs.append(dict(id=name,hex=data.hex(),header=name in ('header','arity','embedded'),
                           cap=3 if name=='limit' else 0,expected=dict(status=status,events=events)))
    sdk = Path(os.environ['MOON_HOME'])
    notices = [
        'MoonProbe CSV lab 0.4.1 · Apache-2.0',
        'Offline comparison of two independently compiled CSV readers. The proposal modifies the source reader, not the upstream release. See the source links for exact revisions.',
        'https://github.com/3518936226-afk/MoonProbe/tree/v0.4.1',
        get(project/'LICENSE'),
    ]
    for name in ('csv','candidate','moonvar','moonknob'):
        repo, commit, tree = driver['PINS'][name]
        notices.append(name+' · https://github.com/'+repo+'/tree/'+commit+'\nGit tree '+tree)
        licence = get(records/'sources'/name/'LICENSE')
        if licence not in notices:
            notices.append(licence)
    notices.extend(['MoonBit core · RC2', get(sdk/'lib/core/LICENSE'),get(sdk/'lib/core/NOTICE')])
    return dict(inputs=inputs,adapter=adapter,imports=imports,mod=get(sample/'moon.mod'),
                license=get(project/'LICENSE'),notices='\n\n'.join(notices))


def render(project,work,records,driver):
    data=configuration(project,records,driver)
    data['census'] = json.loads((work/'census.json').read_bytes())['counts']
    script = "'use strict';\n(()=>{\n"
    for name in ('csv','candidate'):
        script+='const '+name+'='+wrap(get(work/(name+'.mjs')))+'\n'
    script+='const config='+json.dumps(data,ensure_ascii=True).replace('<','\\u003c')+';\n'
    script+=get(HERE/'regression.js')+'\n'+get(HERE/'screen.js')+'\n})();\n'
    need(not re.search(r'</?script\b|<!--|\x00',script,re.I),'unsafe script delimiter')
    html=get(HERE/'screen.html')
    need(html.count('/*LAB*/')==1,'missing script slot')
    html=html.replace('/*LAB*/',script)
    need(not re.search(r'[a-z]:[/\\]+users[/\\]|<script[^>]+src=|<link\b',html,re.I),'path or external asset')
    output=work/'MoonProbe-CSV.html'
    put(output,html)
    print(json.dumps({'status':'PASS','bytes':output.stat().st_size,
                      'sha256':hashlib.sha256(output.read_bytes()).hexdigest()}))


def main():
    args=parse()
    project=args.project.resolve()
    work=args.out.resolve()
    work.mkdir(parents=True,exist_ok=False)
    driver=runpy.run_path(str(project/'scripts/verify-downstream.py'))
    render(project,work,build(project,work,driver,args),driver)


if __name__=='__main__':
    main()
