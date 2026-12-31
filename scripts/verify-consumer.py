"""Run the portable and JS-only MoonBit snippets printed in the *packaged* README."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from moonprobe_env import use_sdk


def require(ok, error):
    if not ok:
        raise RuntimeError(error)


def verify_release_tree(z, config, *, source):
    match = re.search(r'(?m)^version\s*=\s*"(\d+\.\d+\.\d+)"', config)
    require(match, 'expected a release version in moon.mod')
    version = match[1]
    manifest = ROOT/'evidence'/'releases'/version/'archive-files.json'
    # A new file may be harmless, but the package needs an explicit review
    # before a repository-only guide, test data or a local secret can ship.
    expected = json.loads(manifest.read_bytes())
    if source:
        # A checkout can move past a published package without rewriting its digests.
        changes = ROOT/'evidence'/'december'/'rc3'/(version+'.json')
        require(changes.is_file(), 'missing reviewed source changes for '+version)
        expected.update(json.loads(changes.read_bytes()))
    names = set(z.namelist())
    require(names == set(expected), 'package paths differ from reviewed list: ' +
            str(sorted(names.symmetric_difference(expected))))
    for name, digest in expected.items():
        require(hashlib.sha256(z.read(name)).hexdigest() == digest,
                'package contents differ from reviewed source: '+name)
    canonical = json.dumps(expected,sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(canonical).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--archive',type=Path,required=True)
    ap.add_argument('--source', action='store_true',
                    help='verify the reviewed RC3 checkout instead of the immutable registry archive')
    ap.add_argument('--out',type=Path,required=True)
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    temp = out/'tmp'
    temp.mkdir()
    os.environ.update(TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),
                      NODE_COMPILE_CACHE=str(temp/'node'),GIT_ALLOW_PROTOCOL='file')
    with zipfile.ZipFile(args.archive) as z:
        names = z.namelist()
        require(len(set(names)) == len(names), 'duplicate archive path')
        for name in names:
            path = PurePosixPath(name)
            require(not path.is_absolute() and '..' not in path.parts and ':' not in name
                    and '\\' not in name, 'invalid path in archive')
        config = z.read('moon.mod').decode()
        content_hash = verify_release_tree(z, config, source=args.source)
        readme = re.search(r'(?m)^readme\s*=\s*"([^"]+)"',config)[1]
        version = re.search(r'(?m)^version\s*=\s*"(\d+\.\d+\.\d+)"',config)[1]
        require(readme == 'README.md', 'the portal needs README.md')
        text = z.read('README.mooncakes.md').decode().replace('\r\n','\n')

        def page(name):
            body = z.read(name).decode().replace('\r\n','\n')
            require('moon add 3518936226-afk/moonprobe@'+version in body,
                    'missing pinned install command in '+name)
            return re.findall(r'(?ms)^```moonbit\n(.*?)^```$', body)
        links = re.findall(r'\]\(([^)]+)\)',text)
        for href in links:
            require(href in names, 'broken package link '+href)
        blocks = re.findall(r'(?ms)^~~~moonbit\n(.*?)^~~~$',text)
        require(len(blocks)==8, 'expected a test import, two stream tests and five consumer snippets')
        for entry in ('README.md','stream/README.md'):
            require(page(entry) == blocks[:2], entry+' must show the tested partition example')
        contract = page('engine/README.md')
        require(len(contract) == 2, 'expected an import and an engine test')
        z.extractall(out/'probe')
    (out/'consumer').mkdir()
    files = ['moon.work','consumer/moon.mod','consumer/moon.pkg','consumer/main.mbt']
    for name, block in zip(files, blocks[2:6], strict=True):
        (out/name).write_bytes(block.encode())
    # Check what moon doc actually carries through to the static site. The
    # readme setting in moon.mod alone did not populate the 0.4.0 pages.
    verify_docs = runpy.run_path(str(ROOT/'scripts/verify-portal.py'))
    docs = verify_docs['check_generated'](out/'probe',out/'doc-build',version)
    engine = out/'consumer'/'contract'
    engine.mkdir()
    (engine/'moon.pkg').write_bytes(contract[0].encode())
    (engine/'contract_test.mbt').write_bytes(contract[1].encode())
    contract_tests = {}
    # Run the first quickstart in its own package so its test-only import
    # cannot be satisfied accidentally by the executable's normal imports.
    tests = out/'consumer'/'quickstart'
    tests.mkdir()
    (tests/'moon.pkg').write_bytes(blocks[0].encode())
    (tests/'partition_test.mbt').write_bytes(blocks[1].encode())
    (tests/'reader_test.mbt').write_bytes(blocks[7].encode())
    english = (ROOT/'docs/QUICKSTART.md').read_text(encoding='utf8')
    require(re.findall(r'(?ms)^~~~moonbit\n(.*?)^~~~$',english) == blocks[:2],
            'English quickstart must use the tested examples')
    # Exercise the intentional regression in the instructions as well. Moving
    # the declaration would put offset out of scope, making this a compile error.
    anchor = '      for part in parts {\n'
    require(blocks[1].count(anchor) == 1, 'expected one chunk loop in quickstart')
    broken_test = blocks[1].replace(anchor,anchor+'        offset = 0\n')
    negative = out/'consumer'/'reset_offset'
    negative.mkdir()
    (negative/'moon.pkg').write_bytes(blocks[0].encode())
    (negative/'partition_test.mbt').write_bytes(broken_test.encode())
    reset = {}
    results = {}
    quickstart = {}
    for target in ('js','wasm-gc','wasm','native'):
        contract_run = subprocess.run(['moon','test','consumer/contract','--target',target,'--deny-warn'],
                                      cwd=out,capture_output=True,timeout=100)
        output = contract_run.stdout + contract_run.stderr
        (out/('contract-'+target+'.log')).write_bytes(output)
        require(contract_run.returncode == 0 and b'Total tests: 1, passed: 1, failed: 0.' in output,
                target+' engine README failed\n'+output.decode('utf8','replace')[-1200:])
        contract_tests[target] = 'PASS'
        tested = subprocess.run(['moon','test','consumer/quickstart','--target',target,'--deny-warn'],
                                cwd=out,capture_output=True,timeout=100)
        detail = tested.stdout + tested.stderr
        (out/('test-'+target+'.log')).write_bytes(detail)
        require(tested.returncode == 0 and b'Total tests: 2, passed: 2, failed: 0.' in detail,
                target+' partition test failed\n'+detail.decode('utf8','replace')[-1200:])
        quickstart[target] = 'PASS'
        broken = subprocess.run(['moon','test','consumer/reset_offset','--target',target,'--deny-warn'],
                                cwd=out,capture_output=True,timeout=100)
        detail = broken.stdout + broken.stderr
        (out/('reset-'+target+'.log')).write_bytes(detail)
        require(broken.returncode != 0 and b'Total tests: 1, passed: 0, failed: 1.' in detail
                and b'MoonProbe FAIL EVENT event=0 bytes=7' in detail
                and b'reducedBytes=7 reducedCuts=[2]' in detail,
                target+' offset reset must reproduce a specific event mismatch, not a compiler error\n'
                +detail.decode('utf8','replace')[-1200:])
        reset[target] = 'EXPECTED_DIFFERENCE'
        cmd = ['moon','run','consumer','--target',target,'--deny-warn']
        result = subprocess.run(cmd,cwd=out,capture_output=True,timeout=100)
        (out/(target+'.log')).write_bytes(result.stdout+result.stderr)
        require(result.returncode == 0 and result.stdout.strip() == b'PASS',
                target+' consumer failed\n'+result.stderr.decode('utf8','replace')[-1000:])
        results[target] = 'PASS'
    (out/'consumer/main.mbt').write_bytes(blocks[6].encode())
    async_js = subprocess.run(['moon','run','consumer','--target','js','--deny-warn'],
                              cwd=out,capture_output=True,timeout=100)
    (out/'async-js.log').write_bytes(async_js.stdout+async_js.stderr)
    require(async_js.returncode == 0 and async_js.stdout.strip() == b'PASS',
            'async JS consumer failed '+async_js.stderr.decode('utf8','replace')[-1000:])
    (out/'consumer/main.mbt').write_bytes(blocks[5].encode())
    report = dict(asyncJS='PASS', status='PASS', archiveSHA256=hashlib.sha256(args.archive.read_bytes()).hexdigest(),
                  contentSHA256=content_hash, archiveBytes=args.archive.stat().st_size, archiveEntries=len(names), readme=readme,
                  links=links, examples=len(blocks), targets=results, quickstart=quickstart, resetOffset=reset,
                  documentation=docs, contract=contract_tests)
    (out/'guide.json').write_text(json.dumps(report,indent=2)+'\n', encoding='utf8')
    print(json.dumps(report))


if __name__ == '__main__':
    use_sdk(ROOT)
    main()
