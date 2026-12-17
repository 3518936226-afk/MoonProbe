"""Build and re-test a stand-alone MoonStream review bundle in a fresh directory."""
import argparse
import difflib
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from moonprobe_env import use_sdk

COMMIT = '16926f17d9ca20920cde2ffbb94e3f97da7c00de'
TREE = 'e69a1b54a88b6a8f56f8554f584ff06747ab2983'
TARGETS = ('wasm-gc','js','wasm')
TEMPLATE = ROOT/'integration/preview/review'
TEST = 'previews_test.mbt'
PATCH = 'decoded-prefix.patch'


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def checkout(repo, out, kit):
    def git(*args):
        return subprocess.check_output(['git','-c','core.autocrlf=false','-C',repo,*args])
    require(git('rev-parse',COMMIT+':core').decode().strip() == TREE, 'unexpected core tree')
    (kit/'LICENSE').write_bytes(git('show',COMMIT+':LICENSE'))
    with zipfile.ZipFile(io.BytesIO(git('archive','--format=zip',TREE))) as archive:
        archive.extractall(out/'core')


def run_tests(out, stage, target):
    result = subprocess.run(['moon','test','--target',target,'--frozen'],cwd=out/'core',
                            capture_output=True, timeout=200)
    log = result.stdout + result.stderr
    (out/f'{stage}-{target}.log').write_bytes(log)
    summary = re.findall(rb'Total tests: (\d+), passed: (\d+), failed: (\d+)\.',log)
    keys = ['total','passed','failed']
    expect = {'base':[116,116,0],'red':[117,116,1],'green':[117,117,0]}[stage]
    require(len(summary)==1 and list(map(int,summary[0]))==expect, f'{stage} {target} count')
    if stage == 'red':
        clean = log.replace(b'\r\n',b'\n')
        require(result.returncode != 0 and TEST.encode() in clean and
                b'same decoded prefix before an unfinished escape' in clean and
                b'\n-a\n' in clean, 'the added test must fail for the missing prefix')
    else:
        require(result.returncode==0, f'{stage} {target} exit code')
    return dict(zip(keys,map(int,summary[0])))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--candidate',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--source',type=Path,default=ROOT/'work/stream-cache/moonstream.git')
    args = ap.parse_args()
    out = args.out.resolve()
    candidate = args.candidate.resolve()
    record = json.loads((candidate/'candidate.json').read_bytes())
    require(record['status']=='PASS' and record['baseline']==COMMIT and record['coreTree']==TREE,
            'expected a full pinned preview-candidate run')
    out.mkdir(parents=True,exist_ok=False)
    kit = out/'MoonStream-Review'
    kit.mkdir()
    tmp = out/'temp'
    tmp.mkdir()
    os.environ.update(TMP=str(tmp),TEMP=str(tmp),TMPDIR=str(tmp),NODE_COMPILE_CACHE=str(tmp/'node'),
                      GIT_NO_REPLACE_OBJECTS='1',GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='file')
    checkout(args.source,out,kit)
    core = out/'core'
    for name in (TEST,'README.md'):
        (kit/name).write_bytes((TEMPLATE/name).read_bytes().replace(b'\r\n',b'\n'))
    diffs = []
    for name in ['parser.mbt','scanner.mbt']:
        before = core/name
        after = candidate/'upstream'/name
        require(digest(before)==record['before'][name] and digest(after)==record['after'][name],name)
        diffs.extend(difflib.unified_diff(before.read_text(encoding='utf8').splitlines(True),
                                         after.read_text(encoding='utf8').splitlines(True),
                                         'a/core/'+name,'b/core/'+name))
    patch = kit/PATCH
    patch.write_bytes(''.join(diffs).encode())
    results = {}
    for stage in ['base','red','green']:
        if stage == 'red':
            require(not (core/TEST).exists(),'test path already in use')
            shutil.copyfile(kit/TEST,core/TEST)
        if stage == 'green':
            for flags in (['--check'],[]):
                subprocess.run(['git','-c','core.autocrlf=false','apply','--no-index','--whitespace=error',*flags,patch],
                               cwd=out,check=True)
            for name, value in record['after'].items():
                require(digest(core/name)==value, 'applied bytes differ from measured candidate')
        results[stage] = {t:run_tests(out,stage,t) for t in TARGETS}
        print(stage,results[stage],flush=True)
    report = dict(status='PASS',commit=COMMIT,coreTree=TREE,targets=TARGETS,tests=results,
                  before=record['before'],after=record['after'],files={p.name:digest(p)
                  for p in sorted(kit.iterdir())},scope='local, no network, no upstream action')
    (kit/'checks.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    package = out/'MoonStream-Review.zip'
    with zipfile.ZipFile(package,'x') as z:
        for path in sorted(kit.iterdir()):
            item = zipfile.ZipInfo(kit.name+'/'+path.name)
            item.external_attr = 0o100644 << 16
            z.writestr(item,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(package) as z:
        require(z.testzip() is None and len(z.infolist())==5,'invalid archive')
        for p in kit.iterdir():
            require(z.read(kit.name+'/'+p.name)==p.read_bytes(),p.name)
    report['archiveSha256']=digest(package)
    (out/'review.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    print(package.name,report['archiveSha256'])


if __name__ == '__main__':
    use_sdk(ROOT)
    main()

