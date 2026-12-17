"""Cross-check all cut sets with a separate reader, isolated from MoonProbe."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys


def need(flag,reason):
    if not flag:
        raise ValueError(reason)


def write(p, body):
    p.write_bytes(body.encode('utf8'))


def module(src,dest,version):
    dest.mkdir()
    for pkg in ('moonknob','moonvar','mooncsv'):
        shutil.copytree(src/(version if pkg=='mooncsv' else pkg), dest/pkg)
    write(dest/'moon.work','members = ["./mooncsv", "./moonvar", "./moonknob", "./check"]\n')
    folder=dest/'check'
    folder.mkdir()
    write(folder/'moon.mod','''name = "tests/csv_direct"
version = "0.1.0"
import {
  "moonbitstack/mooncsv@0.1.0",
  "moonbitstack/moonvar@0.3.4",
}
''')
    write(folder/'moon.pkg','''import {
  "moonbitstack/mooncsv" @csv,
  "moonbitstack/moonvar/slice",
  "moonbitlang/core/encoding/base64",
}
pkgtype(kind: "executable")
''')
    return folder


def produce(work,sources,targets):
    expectations=json.loads((work/'expectations.json').read_bytes())
    census=json.loads((work/'census.json').read_bytes())['counts']
    template=Path(__file__).with_name('independent.mbt.in').read_text(encoding='utf8')
    calls=[]
    for row in expectations:
        payload=bytes.fromhex(row['hex'])
        literal=''.join('\\x%02x'%x for x in payload)
        calls.append('  run_fixture("%s", b"%s", %s, %d)'%(
            row['id'],literal,str(row['header']).lower(),row['cap']))
    full=template.rstrip()+'\n\n///|\nfn main {\n'+'\n'.join(calls)+'\n}\n'
    report={}
    for version in ('csv','candidate'):
        dest=work/('direct-'+version)
        fixture=module(sources,dest,version)
        write(fixture/'main.mbt',full)
        report[version]={}
        for target in targets:
            cmd=['moon','run','check','--target',target,'--frozen','--deny-warn']
            p=sp.run(cmd,cwd=dest,capture_output=True,timeout=180)
            (dest/(target+'.err')).write_bytes(p.stderr)
            need(p.returncode==0,p.stderr.decode('utf8','replace')[-1400:])
            # A single extra record, missing record or reordered cut is an error.
            lines=iter(p.stdout.splitlines())
            digest=hashlib.sha256()
            counts={}
            for spec in expectations:
                wrong=0
                for mask in range(1<<(len(spec['hex'])//2-1)):
                    got=json.loads(next(lines))
                    need(got['case']==spec['id'] and got['mask']==mask,'reader ordering')
                    expect=spec['expected']
                    need(got['status']==expect['status'],'terminal status')
                    wrong+=got['events']!=expect['events']
                    digest.update((json.dumps([got['case'],mask,got['status'],got['events']],
                                              separators=(',',':'))+'\n').encode())
                counts[spec['id']]=wrong
            need(next(lines,None) is None,'extra output')
            table=census[version]
            need(counts=={r['case']:r['readsMissingRecords'] for r in table['rows']},'per-case totals')
            need(digest.hexdigest()==table['observationsSHA256'],'cross-runtime observations')
            report[version][target]=dict(sha256=digest.hexdigest(),wrong=sum(counts.values()))
            print(version,target,report[version][target],flush=True)
    write(work/'independent.json',json.dumps(report,indent=2,sort_keys=True)+'\n')


if __name__=='__main__':
    produce(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),sys.argv[3:] or ['js','wasm-gc','wasm'])
