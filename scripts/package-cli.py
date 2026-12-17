"""Build and test a standalone Node trial from local, already verified workspaces."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from moonprobe_env import use_sdk
from repair_capsule import package_repair

PIN = '16926f17d9ca20920cde2ffbb94e3f97da7c00de'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprints(folder):
    return {p.relative_to(folder).as_posix():digest(p.read_bytes())
            for p in sorted(folder.rglob('*')) if p.is_file()}


def run(folder, command, code=0):
    p = subprocess.run(command,cwd=folder,capture_output=True,timeout=160)
    require(p.returncode == code, command[0]+' failed: '+(p.stderr+p.stdout)[-1100:].decode('utf8','replace'))
    return p.stdout


def generated(folder, package, output):
    run(folder,['moon','build',package,'--target','js','--release'])
    return (folder/'_build/js/release/build'/output).read_bytes()


def smoke(folder):
    # A separate process sees only this folder and Node. No compiler, Python
    # path, original SDK, or pre-populated script cache is needed at runtime.
    node = shutil.which('node')
    require(node, 'missing Node')
    os.environ.pop('MOON_HOME',None)
    os.environ.pop('NODE_PATH',None)
    os.environ.pop('NODE_COMPILE_CACHE',None)
    os.environ['NODE_DISABLE_COMPILE_CACHE']='1'
    os.environ['PATH']=str(Path(node).parent)
    demo = json.loads(run(folder,[node,'demo.mjs','--json']))
    require(demo['status']=='PASS' and demo['localCandidate']=='PASS' and demo['original']=='FAIL'
            and demo['decoder']['reducedBytes']==6, 'demo failed')
    repair = demo['repair']
    require(repair['partition']=='PASS' and repair['checked']==128 and repair['reference']=='FAIL'
            and repair['originalBytes']==81 and repair['reducedBytes']==71 and repair['originalCuts']==80
            and repair['cuts']==[] and repair['replay']=={'before':'FAIL','fixed':'PASS','current':'PASS'}
            and repair['offsets']=={'before':[0,0],'fixed':[81,71],'current':[81,71]},
            'historical reference did not distinguish the known repair')
    web = demo['webStreams']
    require(web['detected'] == web['replay'] == web['asyncToSync'] == web['syncToAsync'] == 'FAIL'
            and web['restored'] == web['fixed'] == 'PASS' and web['fixedPlansWithControl'] == 32
            and web['cuts'] == [2] and web['reducedBytes'] == 6
            and web['observedPoints'] == ['U+20AC']
            and web['restoredPoints'] == ['U+20AC','U+FEFF'], 'web demo failed')
    direct = json.loads(run(folder,[node,'reader-test.mjs']))
    stream = json.loads(run(folder,[node,'web-test.mjs']))
    for check in (direct,stream):
        require(check['status'] == 'PASS' and check['partitions'] == 2529
                and check['observedFailures'] == 229 and check['fixedFailures'] == 0,
                'decoder comparison failed')
    require(stream['aborted'] and stream['disagreements'] == 0, 'web reader mismatch')
    scenarios = []
    def cli(expected, *args):
        row = json.loads(run(folder,[node,'--unhandled-rejections=strict','stream-cli.mjs',*args],expected))
        wanted = 'BUDGET' if args[0] == 'budget' and expected == 0 else ('PASS','FAIL','ERROR','CHANGED')[expected]
        require(row['status'] == wanted, 'unexpected CLI output')
        scenarios.append(expected)
        return row
    before = cli(1,'check','reader.mjs','amount.bin','--out','issue.json')
    require(before['cuts']==[2] and before['bytes']=='4oKs77u/', 'decoder witness')
    require(cli(1,'replay','reader.mjs','issue.json')['reproduced'], 'original replay')
    require(cli(0,'replay','fixed.mjs','issue.json')['status']=='PASS', 'fixed replay')
    require(cli(2,'check','reader.mjs','amount.bin','--out','issue.json')['status']=='ERROR',
            'replaced evidence')
    require(read(folder/'issue.json')==before,'witness changed')
    require(cli(0,'prefixes','fixed.mjs','embedded.bin','--limit','64')['status']=='PASS','prefix usage')
    require(cli(0,'check','fixed.mjs','embedded.bin','--limit','16','--pairwise')['pairwiseComplete'],
            'pairwise usage')
    async_flags = ('--async','--timeout-ms','30000')
    web_issue = cli(1,'check','web-reader.mjs','amount.bin',*async_flags,'--out','web.json')
    require(web_issue == before and read(folder/'web.json') == web_issue, 'witness mismatch')
    # Replay both files on both APIs. A matching exit code alone could miss
    # mismatches in the original plan or the reduced one.
    for record in ('web.json','issue.json'):
        bad = cli(1,'replay','web-reader.mjs',record,*async_flags)
        good = cli(0,'replay','web-fixed.mjs',record,*async_flags)
        require(bad['reproduced'] and bad['original'] == bad['reduced'] == before['difference'],
                'async reproduction incomplete')
        require(good['original'] is None and good['reduced'] is None, 'async fix incomplete')
    require(cli(1,'replay','reader.mjs','web.json')['reproduced'], 'synchronous cross replay')
    cli(0,'replay','fixed.mjs','web.json')
    fixed = cli(0,'check','web-fixed.mjs','embedded.bin','--async','--limit','64')
    require(fixed['exhaustive'] and fixed['checked'] == 31, 'async exhaustive check')
    prefix = cli(0,'prefixes','web-fixed.mjs','embedded.bin','--async','--limit','64')
    require(prefix['exhaustive'] and prefix['checked'] == 34, 'async prefix check')
    cli(2,'check','web-reader.mjs','amount.bin')
    cli(2,'check','web-reader.mjs','amount.bin','--async','--timeout-ms','0')
    cli(2,'replay','web-reader.mjs','web.json','--timeout-ms','50')
    cli(2,'check','web-fixed.mjs','amount.bin','--async','--out','web.json')
    require(read(folder/'web.json') == web_issue, 'overwrote async evidence')
    cost = cli(0,'budget','reader.mjs','embedded.bin','--cuts','2')
    require(cost['exactBudget'] == 108, 'distinct deletion estimate')
    require(cli(0,'budget','web-reader.mjs','embedded.bin','--cuts','2',*async_flags) == cost, 'same estimate in worker')
    cli(2,'budget','reader.mjs','embedded.bin','--cuts','2,2')
    comparison = cli(1,'compare','reader.mjs','embedded.bin','--cuts','2','--out','semantic.json')
    require(comparison['format'] == 2 and comparison['minimal'] and comparison['cuts'] == [2]
            and comparison['reference'] == 'utf8/single-leading-bom/v1', 'reference result')
    require(cli(1,'compare','web-reader.mjs','embedded.bin','--cuts','2',*async_flags)==comparison,
            'asynchronous semantic comparison')
    cli(2,'replay','reader.mjs','semantic.json')
    cli(2,'replay','reader.mjs','web.json','--reference')
    for name, flags in [('reader.mjs',()),('web-reader.mjs',async_flags)]:
        require(cli(1,'replay',name,'semantic.json','--reference',*flags)['reproduced'],
                'semantic reproduction')
    cli(0,'replay','fixed.mjs','semantic.json','--reference')
    cli(0,'replay','web-fixed.mjs','semantic.json','--reference',*async_flags)
    require(read(folder/'semantic.json')==comparison,'overwrote semantic evidence')
    batch = json.loads(run(folder,[node,'regression-test.mjs','--out','batch']))
    require(batch['status']=='PASS' and batch['scenarios']>=13 and batch['files']>=24
            and batch['mixed']==dict(PASS=1,FAIL=2,ERROR=1,CHANGED=1), 'batched replay checks')
    return dict(corpus=batch,estimate=cost,comparison=comparison,demo=demo, cliScenarios=len(scenarios), decoderTests='PASS',
                webTests={k:stream[k] for k in ('status','partitions','observedFailures',
                                               'fixedFailures','disagreements','aborted')})


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--baseline',type=Path,required=True)
    ap.add_argument('--reference',type=Path,required=True)
    ap.add_argument('--candidate',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    use_sdk(ROOT)
    baseline, candidate, out = (p.resolve() for p in (args.baseline,args.candidate,args.out))
    out.mkdir(parents=True,exist_ok=False)
    tmp=out/'tmp'
    tmp.mkdir()
    os.environ.update(TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),NODE_COMPILE_CACHE=str(tmp/'node'))
    require(run(out,['node','-v']).strip()==b'v24.20.0','expected Node.js v24.20.0')
    before,after=read(baseline/'preview.json'),read(candidate/'candidate.json')
    require(before['commit']==after['baseline']==PIN and before['verified']['status']=='FAIL'
            and after['checks']['js']['preview']['replay']['status']=='PASS','wrong workspaces')
    for side, folder in [('before',baseline),('after',candidate)]:
        for path,expected in after[side].items():
            data=(folder/'upstream'/path).read_bytes()
            require(digest(data.replace(b'\r\n',b'\n'))==expected,'changed upstream '+path)
        for source in (ROOT/'stream').glob('*.mbt'):
            require((folder/'probe/stream'/source.name).read_bytes()==source.read_bytes(),
                    'different stream implementation: '+source.name)
    capsule=out/'MoonProbe-Node'
    compiled=capsule/'compiled'
    licenses=capsule/'LICENSES'
    licenses.mkdir(parents=True)
    compiled.mkdir()
    for filename in ('demo.mjs','reader.mjs','reader-test.mjs','fixed.mjs',
                     'web-reader.mjs','web-fixed.mjs','web-test.mjs','README.md','Try.cmd',
                     'regression.mjs','regression-test.mjs','REGRESSION-EN.md'):
        shutil.copy2(ROOT/'scripts/capsule'/filename,capsule)
    shutil.copy2(ROOT/'scripts/stream-cli.mjs',capsule)
    import_path='../_build/js/release/build/cmd/streambridge/streambridge.js'
    source=(ROOT/'scripts/stream-probe.mjs').read_text(encoding='utf8')
    require(source.count(import_path)==1, 'unexpected bridge path')
    (capsule/'stream-probe.mjs').write_bytes(source.replace(import_path,'./compiled/bridge.mjs').encode())
    (compiled/'bridge.mjs').write_bytes(generated(ROOT,'cmd/streambridge','cmd/streambridge/streambridge.js'))
    executable='example/moonprobe_preview/moonprobe_preview.js'
    (compiled/'original.cjs').write_bytes(generated(baseline,'preview',executable))
    (compiled/'candidate.cjs').write_bytes(generated(candidate,'candidate',executable))
    for name,expected in [('original',before),('candidate',after['checks']['js']['preview'])]:
        data = json.loads(run(capsule,['node','compiled/'+name+'.cjs']))
        require(data == {key:expected[key] for key in data},'consumer differs from verified output')
    marker=bytes.fromhex('e282acefbbbf')
    (capsule/'embedded.bin').write_bytes(marker)
    (capsule/'amount.bin').write_bytes(marker+b'12.50\n')
    core=Path(os.environ['MOON_HOME'])/'lib/core'
    shutil.copy2(ROOT/'LICENSE',licenses/'MoonProbe.txt')
    shutil.copy2(core/'LICENSE',licenses/'MoonBit-core.txt')
    shutil.copy2(core/'NOTICE',licenses/'MoonBit-core-NOTICE.txt')
    shutil.copy2(baseline/'upstream/LICENSE',licenses/'MoonStream.txt')
    (licenses/'CHANGES.txt').write_text(
        'MoonProbe local trial with code generated by the MoonBit JS backend.\n'
        'https://github.com/3518936226-afk/MoonProbe\n'
        'https://github.com/moonbitlang/core\n'
        'https://github.com/trail-it/moonstream/tree/'+PIN+'/core\n'
        'original.cjs includes the unmodified MoonStream source at this revision compiled to JS.\n'
        'candidate.cjs includes a local experiment, not a change from upstream.\n'
        'In parser.mbt and scanner.mbt it tracks the end offset of the last completed value character,\n'
        'then reuses a common delta flush at feed boundaries and at the closing quote.\n'
        'Both programs include a MoonProbe observer and verification code. No endorsement is implied.\n',
        encoding='utf8')
    repair_pins = package_repair(args.reference.resolve(), capsule)
    manifest={'repairVersions':repair_pins,'nodeTested':'v24.20.0','moonstream':PIN,'files':fingerprints(capsule)}
    (capsule/'manifest.json').write_bytes((json.dumps(manifest,indent=2)+'\n').encode())
    archive=out/'MoonProbe-Node.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name in sorted(fingerprints(capsule)):
            data=(capsule/name).read_bytes()
            require(not re.search(rb'(?i)[a-z]:[\\/]+users[\\/]|[-]{5}BEGIN .*PRIVATE KEY|gh[pousr]_[a-z0-9]{32,}',data),
                    'unwanted content '+name)
            entry=zipfile.ZipInfo('MoonProbe-Node/'+name,(2026,12,13,0,0,0))
            z.writestr(entry,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    extracted=out/'clean'
    with zipfile.ZipFile(archive) as z:
        require(z.testzip() is None,'corrupt archive')
        z.extractall(extracted)
    isolated=extracted/capsule.name
    require(fingerprints(isolated)==fingerprints(capsule),'round trip changed files')
    result=dict(status='PASS',archiveBytes=archive.stat().st_size,archiveSHA256=digest(archive.read_bytes()),
                **smoke(isolated))
    (out/'delivery.json').write_bytes((json.dumps(result,indent=2)+'\n').encode())
    print(json.dumps(result))


if __name__=='__main__':
    main()
