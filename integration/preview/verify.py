import copy
import sys
import hashlib
import json
from pathlib import Path

cases = {
    'root-backslash': (b'"a\\', 2),
    'root-hex': (b'"a\\u12', 2),
    'root-surrogate': (b'"a\\uD834\\uDD', 2),
    'root-complete': (b'"a\\n"', None),
    'root-hex-complete': (b'"a\\u1234"', None),
    'root-surrogate-complete': (b'"a\\uD834\\uDD1E"', None),
    'object-backslash': (b'{"a":"x\\', 7),
    'object-complete': (b'{"a":"x\\n"}', None),
    'plain-incomplete': (b'"a', None),
    'plain-complete': (b'"a"', None),
}

def normalize(events):
    out = []
    for kind, fields in events:
        if (kind == 'StringDelta' and out and out[-1][0] == kind and
                out[-1][1]['path'] == fields['path']):
            prev = out[-1][1]
            prev['text'] += fields['text']
            prev['span']['end'] = fields['span']['end']
        else:
            out.append([kind, copy.deepcopy(fields)])
    return out

def verify(target):
    file = out / (target + '.jsonl')
    summary = {k:dict(hex=b.hex(), plans=0, normalizedDifferences=0, previewDifferences=0,
                      rawDifferences=0, finishDifferences=0, leavesDifferences=0)
               for k,(b,cut) in cases.items()}
    for line in file.read_text(encoding='utf8').splitlines():
        entry = json.loads(line)
        label = entry['sample']
        b,cut = cases[label]
        mask = summary[label]['plans']
        expected = [k for k in range(1, len(b)) if (mask >> (k-1)) & 1]
        assert entry['cuts'] == expected
        if mask == 0:
            baseline = entry
            base_events = normalize(entry['events'])
        normalized = normalize(entry['events'])
        different = cut in expected
        assert entry['result'] == baseline['result']
        assert entry['leaves'] == baseline['leaves']
        assert (normalized != base_events) == different
        assert (entry['preview'] != baseline['preview']) == different
        if entry['result'][0] == 'Completed':
            result = json.loads(b)
            assert entry['result'][1]['text'].encode() == b
            assert entry['leaves'] == 1
            assert entry['text'] == (result['a'] if isinstance(result,dict) else result)
        else:
            assert entry['result'][0] == 'Incomplete'
            assert entry['result'][1]['pos'] == len(b)
            assert entry['leaves'] == 0
        report = summary[label]
        report['plans'] += 1
        report['normalizedDifferences'] += normalized != base_events
        report['previewDifferences'] += entry['preview'] != baseline['preview']
        report['rawDifferences'] += entry['events'] != baseline['events']
        report['finishDifferences'] += entry['result'] != baseline['result']
        report['leavesDifferences'] += entry['leaves'] != baseline['leaves']
    for label,(b,_) in cases.items():
        assert summary[label]['plans'] == 2**(len(b)-1)
    return {'sha256':hashlib.sha256(file.read_bytes()).hexdigest(), 'cases':summary}

if not __debug__:
    raise RuntimeError('Assertion checks must be enabled')
out = Path(sys.argv[1])
reports = {target:verify(target) for target in ('js','wasm-gc','wasm')}
assert reports['js'] == reports['wasm-gc'] == reports['wasm']
report = dict(commit='16926f17d9ca20920cde2ffbb94e3f97da7c00de',
              coreTree='e69a1b54a88b6a8f56f8554f584ff06747ab2983',targets=list(reports),
              plansEach=sum(r['plans'] for r in reports['js']['cases'].values()), **reports['js'])
(out/'preview-independent.json').write_text(json.dumps(report,indent=2)+'\n', encoding='utf8')
print(json.dumps(report))
