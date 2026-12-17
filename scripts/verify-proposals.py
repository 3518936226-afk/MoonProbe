"""Run tests from the exact two public PR heads. Requires network for registry resolution."""
import argparse
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
D = runpy.run_path(str(ROOT/'scripts/verify-downstream.py'))
PINS = {k: D['PINS'][k] for k in ('csv', 'candidate', 'jsonl')}
PINS['jsonl_test'] = ('3518936226-afk/jsonl-inspector',
    '43a23564f6e81fd5934b8aa843e839594947c7b5', 'daff9e9030cad68a0740c3de9720c777818852c6')
need, sha = D['need'], D['sha']


def extract(name, out, cache):
    raw = D['pinned_archive'](name, PINS[name], cache, False)
    folder = out/name
    folder.mkdir()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for entry in z.infolist():
            if entry.is_dir():
                continue
            key = PurePosixPath(entry.filename)
            target = (folder/key).resolve()
            need(target.is_relative_to(folder) and not target.exists(), 'unsafe or duplicate input')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(z.read(entry))
    return folder


def command(cwd, key, *args, fail=False):
    r = subprocess.run(args,cwd=cwd,capture_output=True,timeout=240)
    text = (r.stdout+r.stderr).decode('utf8','replace')
    (cwd.parent/(cwd.name+'-'+key+'.log')).write_bytes(text.encode())
    need((r.returncode != 0)==fail, f'{cwd.name} {key}\n{text[-1000:]}')
    return text


def tests(text, passed, failed=0):
    line = f'Total tests: {passed+failed}, passed: {passed}, failed: {failed}.'
    need(line in text,'test count changed: '+line)


def public_contents(root):
    module = root/'.mooncakes/3518936226-afk/moonprobe'
    need(module.is_dir() and not module.is_symlink(), 'expected a registry install')
    actual = {f.relative_to(module).as_posix():sha(f.read_bytes())
              for f in module.rglob('*') if f.is_file()}
    known = json.loads((ROOT/'evidence/releases/0.4.0/archive-files.json').read_bytes())
    need(actual==known, 'registry files differ from the version used by the PR')
    return sha(json.dumps(actual,sort_keys=True,separators=(',',':')).encode())


def check_jsonl(original, proposed, targets):
    original_files = {p.relative_to(original):p.read_bytes() for p in original.rglob('*') if p.is_file()}
    for path,data in original_files.items():
        need((proposed/path).read_bytes()==data,'unexpected source modification at '+str(path))
    added = {p.relative_to(proposed) for p in proposed.rglob('*') if p.is_file()}-original_files.keys()
    need(len(added)==7 and all(p.parent==Path('tests/partitions') for p in added),
         'unreviewed JSONL addition')
    command(proposed,'check','moon','check','--deny-warn')
    command(proposed,'build','moon','build','cmd/check')
    tests(command(proposed,'original','moon','test'),15)
    result=command(proposed,'cli','node','--test','tests/cli.test.cjs')
    need(re.search(r'\bpass 7\b',result) and re.search(r'\bfail 0\b',result),'expected seven CLI tests')
    for t in targets:
        text=command(proposed,'partition-'+t,'moon','-C','tests/partitions','test','.',
                     '--target',t,'--deny-warn')
        tests(text,1)
    content=public_contents(proposed/'tests/partitions')
    def package(folder):
        # A git archive has no repository boundary. Under work/ the parent
        # checkout's ignore rules otherwise make BOTH ZIPs empty. Initialize
        # only the two disposable extractions, without templates or hooks.
        need(not (folder/'.git').exists(), 'unexpected repository in archive')
        D['git'](folder, 'init', '--quiet', '--template=', '.')
        command(folder,'pack','moon','package','--list')
        archive,=(folder/'_build/publish').glob('*.zip')
        with zipfile.ZipFile(archive) as z:
            need(len(z.namelist())==len(set(z.namelist())), 'duplicate package path')
            return {path:sha(z.read(path)) for path in z.namelist()}
    before,after=package(original),package(proposed)
    need(len(before)==24, f'expected 24 original JSONL files, got {len(before)}')
    need(before==after, f'JSONL package changed, {len(before)} original and {len(after)} proposed')
    checksum=sha(json.dumps(before,sort_keys=True,separators=(',',':')).encode())
    need(checksum=='03ca66d57114e7c85b546d05bec7114ed99fd6cf1ac28c40ed8cad5a4d15dc70',
         'JSONL package differs from the verified standalone checkout')
    need(all(not k.startswith('tests/partitions/') for k in before),'test module leaked')
    return dict(added=len(added), moduleTests=15, cliTests=7, partitionTest='PASS',
                schedules=4095, registryContentSHA256=content, unchangedFiles=len(before),
                packageContentSHA256=checksum)


def check_csv(original, proposed, targets):
    def contents(root):
        return {p.relative_to(root).as_posix():sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
    before, after=contents(original),contents(proposed)
    changed={k for k in before if before[k]!=after.get(k)}
    need(before.keys()==after.keys() and changed=={'src/source_reader.mbt','src/stream.mbt','src/csv_test.mbt'},
         'CSV proposal changed scope')
    command(proposed,'check','moon','check','--deny-warn')
    for t in targets:
        tests(command(original,'baseline-'+t,'moon','test','--target',t),5)
    shutil.copyfile(proposed/'src/csv_test.mbt',original/'src/csv_test.mbt')
    for t in targets:
        red=command(original,'red-'+t,'moon','test','--target',t,fail=True)
        tests(red,5,2)
        need('pull reader drains complete rows' in red and 'headers does not surface' in red
             and 'BareQuote(' in red,'CSV controls failed for a different reason')
        tests(command(proposed,'green-'+t,'moon','test','--target',t),7)
    return dict(changed=sorted(changed), baseline=5, withNewTests={'pass':5,'fail':2}, candidate=7)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',required=True,type=Path)
    ap.add_argument('--cache',default=ROOT/'work/downstream-cache',type=Path)
    ap.add_argument('--target',choices=['js','wasm','wasm-gc','native'],nargs='+',default=['js'])
    args=ap.parse_args()
    out,cache=args.out.resolve(),args.cache.resolve()
    out.mkdir(exist_ok=False,parents=True)
    cache.mkdir(exist_ok=True,parents=True)
    tmp=out/'tmp'
    tmp.mkdir()
    os.environ.update(TMP=str(tmp),TEMP=str(tmp),TMPDIR=str(tmp),GIT_ALLOW_PROTOCOL='https',
                      NODE_COMPILE_CACHE=str(tmp/'node'),GIT_TERMINAL_PROMPT='0',
                      GIT_NO_REPLACE_OBJECTS='1',GIT_NO_LAZY_FETCH='1',NO_COLOR='1')
    for key in ('GIT_DIR','GIT_COMMON_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_OBJECT_DIRECTORY'):
        os.environ.pop(key,None)
    dirs={name:extract(name,out,cache) for name in PINS}
    jsonl=check_jsonl(dirs['jsonl'],dirs['jsonl_test'],args.target)
    print('JSONL: 15 module + 7 CLI, 4095 split schedules, 24 package files unchanged',flush=True)
    csv=check_csv(dirs['csv'],dirs['candidate'],args.target)
    print('CSV: 5 original tests, 2 expected failures, 7 passed on candidate',flush=True)
    report=dict(status='PASS',runBy='MoonProbe',sourcePins=PINS,targets=args.target,jsonl=jsonl,csv=csv)
    D['write_json'](out/'summary.json',report)


if __name__ == '__main__':
    main()
