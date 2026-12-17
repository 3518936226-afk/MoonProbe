"""Offline counterfactual. Patch only two files of a freshly extracted tree.
Never modify the pristine run, repository, source cache, or original evidence.
"""
import argparse
import sys
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
# Embedded Python may omit the entry script's own directory from sys.path.
sys.path.insert(0, str(ROOT/"scripts"))
from moonprobe_env import use_sdk

SOURCE = ROOT/'integration/preview'
REPO = ROOT/'work/stream-cache/moonstream.git'
COMMIT = '16926f17d9ca20920cde2ffbb94e3f97da7c00de'
TREE = 'e69a1b54a88b6a8f56f8554f584ff06747ab2983'
TARGETS = ['js','wasm-gc','wasm']
BEFORE = {
    'parser.mbt':'76c2cb7c6b4f7967b38aa78969d8564b6b5aae181e6821fc994e82d4a83a03ca',
    'scanner.mbt':'570a7c832d100288da41cd10209cf30ad4a4e1720365a34dbe854e8c93c182ab',
}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def apply_local_change(directory):
    # Indexing below is valid only on the exact files above. Replace ranges
    # from the bottom up. The cache always holds the original tree.
    after = {}
    for name, expected in BEFORE.items():
        file = directory/name
        source = file.read_bytes().replace(b'\r\n',b'\n')
        require(sha256(source).hexdigest() == expected, 'refuse unpinned input '+name)
        lines = source.decode().splitlines(keepends=True)
        if name == 'parser.mbt':
            lines[463] = lines[463].replace('self.inner.offset','self.inner.str_delta_end')
            lines[456:459] = ['  if !self.inner.in_key && !self.inner.str_delta.is_empty() {\n']
            lines.insert(181, '    str_delta_end: 0,\n')
            lines.insert(130, '  /// Exclusive byte end of the last complete value scalar, valid while str_delta is nonempty.\n  mut str_delta_end : Int\n')
        else:
            lines.insert(460, '    // feed_inner advances offset after this scalar\'s final byte is processed.\n    self.inner.str_delta_end = self.inner.offset + 1\n')
            lines[429:441] = ['    // The last completed scalar ends just before the closing quote.\n    self.flush_string_delta()\n']
        data = ''.join(lines).encode()
        after[name] = sha256(data).hexdigest()
        file.write_bytes(data)
    return after


def setup(out, witness):
    tree = subprocess.check_output(['git','-C',REPO,'rev-parse',COMMIT+':core']).decode().strip()
    require(tree == TREE, 'core tree mismatch')
    raw = subprocess.check_output(['git','-C',REPO,'archive','--format=zip',tree])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        z.extractall(out/'upstream')
    pristine = out/'unmodified'
    pristine.mkdir()
    shutil.copytree(out/'upstream', pristine/'upstream')
    shutil.copytree(SOURCE/'reference', pristine/'reference')
    hashes = apply_local_change(out/'upstream')
    (out/'probe').mkdir()
    for name in ('engine','stream'):
        shutil.copytree(ROOT/name, out/'probe'/name)
    shutil.copy2(ROOT/'moon.mod',out/'probe')
    shutil.copytree(SOURCE/'reference', out/'reference')
    (out/'candidate').mkdir()
    for f in ('moon.mod','moon.pkg'):
        shutil.copy2(SOURCE/f, out/'candidate')
    consumer = (SOURCE/'main.mbt').read_text(encoding='utf8')
    observer, separator, _ = consumer.partition('///|\nfn run()')
    require(separator, 'consumer interface changed')
    code = (SOURCE/'candidate.mbt.in').read_text(encoding='utf8')
    record = json.dumps(witness,ensure_ascii=True,separators=(',',':'))
    (out/'candidate/main.mbt').write_bytes((observer+code.replace('__WITNESS__',record)).encode())
    return hashes


def launch(out, label, command, folder=None):
    run = subprocess.run(command, cwd=folder or out, capture_output=True, timeout=180)
    (out/(label+'.err')).write_bytes(run.stderr)
    (out/(label+'.log')).write_bytes(run.stdout)
    require(run.returncode == 0, label+' failed\n'+(run.stderr+run.stdout)[-1100:].decode('utf8','replace'))
    return run.stdout


def merged(entry):
    events = []
    for kind, fields in entry['events']:
        if (kind == 'StringDelta' and events and events[-1][0] == kind
                and events[-1][1]['path'] == fields['path']):
            head = events[-1][1]
            head['text'] += fields['text']
            head['span']['end'] = fields['span']['end']
        else:
            events.append([kind,fields])
    return events


def compare(pristine, data):
    # Use each case's old, already fully visible observation as reference.
    # Never turn off the original test which expects the historical difference.
    old = pristine.splitlines()
    new = data.splitlines()
    require(len(old) == len(new) == 19898, 'missing rows')
    expected = {}
    for raw in old:
        row = json.loads(raw)
        name = row['sample']
        if name not in expected or len(row['text']) > len(expected[name]['text']):
            expected[name] = row
    require(len(expected) == 10,'unexpected corpus')
    for r in expected.values():
        r['events'] = merged(r)
    changed = 0
    unchanged_complete = 0
    for i, (a, b) in enumerate(zip(old,new)):
        first, second = json.loads(a), json.loads(b)
        for key in ('sample','cuts','result','leaves'):
            require(first[key] == second[key], f'row {i}: changed {key}')
        truth = expected[second['sample']]
        events = merged(second)
        require(events == truth['events'] and second['preview'] == truth['preview']
                and second['text'] == truth['text'], f'row {i}: preview or interval mismatch')
        different = first['preview'] != second['preview'] or merged(first) != events
        if second['result'][0] == 'Completed':
            require(not different, f'row {i}: changed completed input')
            unchanged_complete += 1
        changed += int(different)
    require(changed == 1106,'unexpected set of restored deltas')
    return dict(total=len(old), restored=changed, unchangedCompleted=unchanged_complete,
                normalizedDisagreements=0, finishChanges=0, leafCountChanges=0)


EXTRA = {
    'utf-first': (3,'a',0,2), 'utf-second': (4,'a',0,2),
    'utf-only': (3,None,0,1), 'utf-key': (5,None,0,3),
    'utf-complete': (6,'a雪',0,5), 'utf-slash': (6,'a雪',0,5),
    'utf-after-escape': (4,'\n',0,3), 'utf-after-escape-fixed': (7,'\n雪',0,6),
    'utf-four': (5,'a',0,2), 'utf-four-complete': (7,'a😀',0,6),
    'key-slash': (4,None,0,0), 'key-hex': (7,None,0,0),
    'key-complete': (14,'y',10,12), 'value-hex': (11,'y',5,7),
    'value-slash-first': (7,None,0,0), 'root-slash-first': (2,None,0,0),
    'empty': (2,None,0,0), 'after-escape': (8,'a',0,7), 'after-pair': (14,'𝄞',0,13),
}
invalid_utf = {'utf-first','utf-second','utf-only','utf-key','utf-after-escape','utf-four'}

def extended(old, new):
    report = dict(plans=0, oldEventDifferences=0, oldPreviewDifferences=0,
                  newEventDifferences=0, newPreviewDifferences=0)
    count = {k:0 for k in EXTRA}
    for a, b in zip(old.splitlines(), new.splitlines(), strict=True):
        baseline, fixed = json.loads(a), json.loads(b)
        name = baseline['sample']
        n, text, start, stop = EXTRA[name]
        plan = [k for k in range(1,n) if (count[name] >> (k-1)) & 1]
        require(fixed['cuts'] == baseline['cuts'] == plan and fixed['sample'] == name, 'wrong cut set')
        require(baseline['result'] == fixed['result'], 'finish changed')
        if name in invalid_utf:
            require(fixed['result'] == ['InvalidUtf8', {'pos':stop, 'kind':'InvalidContinuation'}],
                    'incorrect UTF-8 position')
        old_events, new_events = merged(baseline), merged(fixed)
        old_view = [baseline['root'],baseline['child']]
        view = [fixed['root'],fixed['child']]
        if not plan:
            control = (name,old_events,old_view,new_events,view)
        require(control[0] == name and control[3:] == (new_events,view), 'new disagreement '+name)
        require([x for x in old_events if x[0] != 'StringDelta'] ==
                [x for x in new_events if x[0] != 'StringDelta'], 'unrelated event changed')
        deltas = [x[1] for x in new_events if x[0] == 'StringDelta']
        if text is None:
            require(not deltas,'unexpected key or partial scalar delta')
        else:
            require(len(deltas) == 1 and deltas[0]['text'] == text
                    and deltas[0]['span'] == {'start':start,'end':stop}
                    and deltas[0]['path']['segments'] == ([['Key','a']] if start else []),
                    'unexpected text, span or path '+name)
        if fixed['result'][0] == 'Completed':
            require(old_events == new_events and old_view == view,'complete case changed')
        if name in ('key-slash','key-hex','utf-key'):
            require([x[0] for x in new_events] == ['ObjectBegin'] and view[1] == 'Missing',
                    'premature key delivery')
        if name == 'value-slash-first':
            require(view[1] == 'Pending','lost pending value')
        report['oldEventDifferences'] += old_events != control[1]
        report['oldPreviewDifferences'] += old_view != control[2]
        count[name] += 1
        report['plans'] += 1
    require(all(count[k] == 1 << (EXTRA[k][0]-1) for k in count),'incomplete enumeration')
    require(report['plans'] == 17924 and report['oldEventDifferences'] == 4728
            and report['oldPreviewDifferences'] == 4702, 'unmodified behavior drift')
    return dict(**report, cases=count, before=sha256(old).hexdigest(), after=sha256(new).hexdigest())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--baseline',type=Path,required=True,help='an unmodified full preview-lab run')
    ap.add_argument('--out',type=Path,required=True)
    args = ap.parse_args()
    baseline = args.baseline.resolve()
    original = json.loads((baseline/'preview.json').read_bytes())
    reference = json.loads((baseline/'preview-independent.json').read_bytes())
    require(original['commit'] == COMMIT and original['coreTree'] == TREE and
            original['verified']['status'] == 'FAIL' and original['targets'] == TARGETS, 'expected full pristine run')
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    temp = out/'tmp'
    temp.mkdir()
    os.environ.update(TMP=str(temp),TEMP=str(temp),TMPDIR=str(temp),NODE_COMPILE_CACHE=str(temp/'node'),
                      GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='file')
    after = setup(out, original['witness'])
    counts = {}
    for label, folder in [('before',out/'unmodified'),('after',out)]:
        counts[label] = {}
        for target in TARGETS:
            raw = launch(out,label+'-suite-'+target,['moon','test','--target',target],folder/'upstream')
            match = re.search(rb'Total tests: ([0-9]+), passed: ([0-9]+), failed: 0\.',raw)
            require(match and match[1] == match[2] and int(match[1]) == 116, 'upstream suite '+target)
            counts[label][target] = int(match[1])
    (out/'unmodified/moon.work').write_text('members = ["./upstream","./reference"]\n')
    (out/'moon.work').write_text('members = ["./candidate","./probe","./upstream","./reference"]\n')
    checks = {}
    for target in TARGETS:
        stored = (baseline/(target+'.jsonl')).read_bytes()
        require(sha256(stored).hexdigest() == reference['sha256'], 'pristine log drift')
        run = json.loads(launch(out,'candidate-'+target,['moon','run','candidate','--target',target]))
        require(run['replay']['status'] == 'PASS' and run['all']['exhaustive'], 'candidate replay')
        raw = launch(out,'reference-'+target,['moon','run','reference','--target',target])
        cmd = ['moon','run','reference/checks','--target',target]
        original_extra = launch(out,'original-extra-'+target,cmd,out/'unmodified')
        fixed_extra = launch(out,'candidate-extra-'+target,cmd)
        checks[target] = dict(preview=run, comparison=compare(stored,raw), sha256=sha256(raw).hexdigest(),
                              extended=extended(original_extra,fixed_extra))
    require(all(v == checks['js'] for v in checks.values()), 'candidate target mismatch')
    report = dict(status='PASS', experiment='local only, not an upstream release', baseline=COMMIT,
                  coreTree=TREE, before=BEFORE, after=after, upstreamTests=counts, checks=checks)
    (out/'candidate.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report))


if __name__ == '__main__':
    use_sdk(ROOT)
    main()
