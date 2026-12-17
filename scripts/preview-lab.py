"""Reproduce an unfinished-string preview difference on the pinned MoonStream.
Use --demo for the short JS run. The full run also includes an independent
enumerator with no MoonProbe dependency in a separate consumer module.
"""
from pathlib import Path
import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
# Embedded Python may omit the entry script's own directory from sys.path.
sys.path.insert(0, str(ROOT/"scripts"))
from moonprobe_env import use_sdk

PIN = '16926f17d9ca20920cde2ffbb94e3f97da7c00de'
TREE = 'e69a1b54a88b6a8f56f8554f584ff06747ab2983'
REPO = ROOT/'work/stream-cache/moonstream.git'
SOURCE = ROOT/'integration/preview'


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def build_lab(out):
    tree = subprocess.check_output(['git', '-C', REPO, 'rev-parse', PIN+':core']).decode().strip()
    require(tree == TREE, 'unexpected MoonStream tree')
    data = subprocess.check_output(['git', '-C', REPO, 'archive', '--format=zip', tree])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(out/'upstream')
    (out/'probe').mkdir()
    shutil.copy2(ROOT/'moon.mod', out/'probe')
    for folder in ('engine', 'stream'):
        shutil.copytree(ROOT/folder, out/'probe'/folder)
    for name, src in [('preview', SOURCE), ('reference', SOURCE/'reference')]:
        (out/name).mkdir()
        for item in ('moon.mod','moon.pkg','main.mbt'):
            shutil.copy2(src/item, out/name)
    (out/'moon.work').write_text(
        'members = ["./probe","./upstream","./preview","./reference"]\n', encoding='utf8')


def launch(out, label, args, dst=None):
    result = subprocess.run(args, cwd=out, capture_output=True, timeout=120)
    (out/(label+'.log')).write_bytes(result.stderr)
    (out/(dst or (label+'.txt'))).write_bytes(result.stdout)
    require(result.returncode == 0, label+' failed\n'+result.stderr.decode('utf8','replace')[-1000:])
    return result.stdout


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--out', type=Path)
    cli.add_argument('--demo', action='store_true')
    args = cli.parse_args()
    require(REPO.is_dir(), 'Run scripts/stream-lab.py once to cache MoonStream.')
    out = args.out.resolve() if args.out else Path(tempfile.mkdtemp(prefix='preview-', dir=ROOT/'work'))
    if args.out:
        out.mkdir(parents=True, exist_ok=False)
    tmp = out/'tmp'
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp), TMPDIR=str(tmp), NODE_COMPILE_CACHE=str(tmp/'node'))
    os.environ.update(GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='file')
    build_lab(out)
    launch(out, 'fmt', ['moon','fmt','--check','preview','reference'])
    targets = ['js'] if args.demo else ['js','wasm-gc','wasm']
    hashes = {}
    rows = []
    for target in targets:
        data = launch(out, 'preview-'+target, ['moon','run','preview','--target',target])
        result = json.loads(data)
        rows.append(result)
        require(result == rows[0], 'backend disagreement')
        require([r['outcome'] for r in result['prefixes']] == ['PASS']+['FAIL']*5+['PASS']*2,
                'unexpected prefix behavior')
        require(result['scan']['finding'] == result['witness'] and result['scan']['checked'] == 53
                and result['scan']['sourceBytes'] == 9, 'automatic scan drift')
        require(result['witness']['bytes'] == 'ImFc' and result['witness']['cuts'] == [2]
                and result['verified']['status'] == 'FAIL' and result['completeExhaustive'],
                'unexpected replay or completed string')
        require([r['preview'] for r in result['schedules']] ==
                ['Missing']*2 + [['IncompleteString', {'text':'a'}]]*2, 'preview drift')
        hashes[target] = hashlib.sha256(data).hexdigest()
        if not args.demo:
            launch(out, 'reference-'+target, ['moon','run','reference','--target',target], target+'.jsonl')
    report = dict(status='PASS', commit=PIN, coreTree=TREE, targets=targets, rawSHA256=hashes, **rows[0])
    if not args.demo:
        reference = json.loads(launch(out, 'reference',
            [sys.executable, '-B', str(SOURCE/'verify.py'), str(out)]))
        require(reference['plansEach'] == 19898 and reference['commit'] == PIN
                and reference['coreTree'] == TREE, 'reference enumeration mismatch')
        report['independentPlansPerTarget'] = reference['plansEach']
    (out/'preview.json').write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n', encoding='utf8')
    print(json.dumps(report, ensure_ascii=True))


if __name__ == '__main__':
    use_sdk(ROOT)
    main()
