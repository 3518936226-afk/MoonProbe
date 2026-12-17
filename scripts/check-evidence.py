"""Check a local December review snapshot without a compiler, Git or network.

This checks internal consistency and accidental file changes. A manifest
delivered next to the source is not a signature or proof of authorship.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT/'evidence/december'
DATA = PROOF/'round6'
PREVIOUS = PROOF/'round2'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(file):
    def no_duplicates(pairs):
        fields = dict(pairs)
        require(len(fields) == len(pairs), 'duplicate JSON key in '+file.name)
        return fields
    return json.loads(file.read_bytes(), object_pairs_hook=no_duplicates)


def check_files(entries, lf, originals=None):
    for path, digest in entries.items():
        f = (ROOT/path).resolve()
        require(f.is_relative_to(ROOT), 'path outside snapshot')
        data = originals[path].encode() if originals and path in originals else f.read_bytes()
        if lf:
            data = data.replace(b'\r\n',b'\n')
        require(sha256(data).hexdigest() == digest, 'file changed: '+path)
    return len(entries)


def check_async(record, report, trial, pinned):
    js, cli = record('async-test'), record('async-cli')
    require(js['status'] == cli['status'] == 'PASS' and js['strictRejections']
            and len(js['tests']) == report['asyncAPI'] == js['checks'] >= 58
            and len(cli['rows']) == report['asyncCLI'] == cli['checks'] >= 22, 'async tests')
    rows = {r['id']:r['exit'] for r in cli['rows']}
    require(len(rows) == cli['checks'] and rows['web-stream'] == rows['original'] == 1
            and rows['fixed'] == rows['one-result'] == 0
            and all(rows[k] == 2 for k in ('microtasks','import-pending','ignores-abort','cleanup',
                    'synchronous','no-reply','pending','replay-pending')), 'worker timeout')
    web = record('web')
    require(sum(len(c['failures']) for c in web['cases']) == web['observedFailures'] == 229
            and sum(c['total'] for c in web['cases']) == web['partitions'] == report['webPartitions']
            and all(not c['disagreements'] for c in web['cases'])
            and web['aborted'] and web['fixedFailures'] == web['disagreements'] == 0,
            'Web Streams')
    case = trial['demo']['webStreams']
    require(trial['cliScenarios'] >= 19 and case['originalBytes'] == 12 and case['reducedBytes'] == 6
            and case['cuts'] == [2] and case['syncToAsync'] == case['asyncToSync'] == 'FAIL'
            and case['replay'] == 'FAIL' and case['restored'] == 'PASS'
            and all(web[k] == v for k,v in trial['webTests'].items()), 'web reader trial')
    lines = record('jsonl')
    j = lines['jsonl']
    require(lines['status'] == 'PASS' and lines['target'] == 'wasm' and lines['officialTests'] == 10
            and j['checked'] == report['lines'] == 142
            and j['observations'] == 2*j['cases'] + 4*j['checked'] == 606
            and j['pauses'] == j['dataReads'] + j['eofReads'] + j['readErrors'] == 4226
            and lines['injected']['witness']['cuts'] == [2]
            and lines['injected']['replayed'] == 'FAIL' and lines['injected']['restored'] == 'PASS',
            'JSON Lines')
    frame = lines['frames']['wasm']
    require(frame == lines['frames']['js'] and frame['cancelAt'] == 3 and frame['otherCalls'] == 32
            and frame['errorAt'] == 5 and frame['before'] == 'FAIL' and frame['after'] == 'PASS'
            and frame['witness']['cuts'] == [4] and all(frame[k] for k in
                ('cancelled','cleanup','concurrent','consumed','typedQueueError')), 'bounded queue')
    runs = record('endurance')
    require(runs['status'] == 'PASS' and runs['maxPlans'] == 8192
            and set(runs['measurements']) == {'wasm','wasm-gc','native','node-gc'}, 'schedulers')
    for target, m in runs['measurements'].items():
        require(m['searches'] == m['passed'] + m['threw'] + m['cancelled'] == 372
                and m['threw'] == m['cancelled'] == 123 and m['calls'] == 194376
                and m['resumes'] == 98949, 'async schedule '+target)
        if m['memory'] is not None:
            require(len(m['memory']['afterBytes']) == runs['parallelRounds'], 'memory samples '+target)

    paired, playback = record('paired'), record('compatibility')
    require(len(paired) == len(playback) == 3 and {x['seed'] for x in paired} == {1,20261213,4294967295},
            'R3 compatibility coverage')
    before, after = record('step-metrics')['versions']
    for a, b in zip(paired, playback):
        expected = read(ROOT/'integration/compat'/(str(a['seed'])+'.json'))
        payload = json.dumps(expected,separators=(',',':')).encode()
        require(a['mode'] == 'paired' and b['mode'] == 'golden'
                and {**a, 'mode':'golden'} == b and b['status'] == 'PASS'
                and b['bridges'] == dict(before=before['bridge'],after=after['bridge'])
                and b['traceSHA256'] == sha256(payload).hexdigest()
                and b['traceGroups'] == len(expected['groups']) == (a['cases']+31)//32
                and expected['groups'][-1]['through'] == b['cases'], 'R3 stored callback traces')
    for k, n in [('cases',3710),('observe',280651),('domain',110284),('attempts',86540)]:
        require(sum(t[k] for t in paired) == n, 'R3 '+k)
    from statistics import median
    for stats in [record('turns'), record('turn-sample')]:
        require(stats['driverSHA256'] == after['wrapper'] == pinned['scripts/stream-probe.mjs']
                and all(len(stats[name]['samplesMs']) == stats['rounds'] == 20
                and median(stats[name]['samplesMs']) == stats[name]['medianMs']
                for name in ('timer','immediate')), 'turn measurement')
    for case in record('step-metrics')['timings']:
        require(set(case['microseconds']) == {'control','step','async'} and
                all(len(v['samples']) == 21 and median(v['samples']) == v['median']
                for v in case['microseconds'].values()), 'bridge measurement '+case['name'])


def check_reference(record, report, trial):
    import base64
    refs = record('reference-api')
    require(refs['status'] == 'PASS' and report['referenceAPI'] == refs['api'] == len(refs['tests'])
            and report['referenceCLI'] == refs['cli'] == len(refs['rows'])
            and refs['synthetic']['format'] == refs['embedded']['format'] == 2
            and refs['synthetic']['bytes'] == 'WA==' and not refs['synthetic']['cuts']
            and refs['embedded']['minimal'] and refs['embedded']['cuts'] == [2]
            and trial['cliScenarios'] >= 30 and trial['estimate'] == {'status':'BUDGET','exactBudget':108}
            and trial['comparison'] == refs['embedded'],
            'comparison drivers or offline release')
    cases = record('corpus')
    batch = trial['corpus']
    require(batch['status']=='PASS' and batch['scenarios']==len(cases)==13
            and batch['files']==sum(row['total'] for row in cases.values())==24
            and batch['mixed']==cases['mixed']['counts']==dict(PASS=1,FAIL=2,CHANGED=1,ERROR=1)
            and [r['status'] for r in cases['mixed']['results']]==['ERROR','FAIL','CHANGED','PASS','FAIL']
            and [r['status'] for r in cases['timeout']['results']]==['ERROR','PASS'], 'batch replay')
    oracle = record('ref-oracle')
    scores = record('ref-budgets')
    require(oracle['status'] == 'PASS' and oracle['rebuilt'] == ['baseline','intermediate','masks']
            and oracle['cases'] == report['referenceCases'] == oracle['passes'] + oracle['failures'] == 7751
            and oracle['boundary'] == 28 and oracle['full'] == scores['4096']
            and oracle['default'] == scores['128'] and scores['128']['gaps'] == 0 and scores['128']['certified'] == 5689
            and scores['4096']['certified'] == oracle['failures'] == report['refCertified'] == 5712
            and scores['4096']['gaps'] == scores['4096']['hits'] == 0, 'small reference oracle')
    distinct = record('distinct')
    require(distinct['status'] == 'PASS' and set(distinct['targets']) == {'js','wasm','wasm-gc'}
            and distinct['fixtures']==1377 and distinct['rows']==report['distinctCases']==2687
            and distinct['complete']==1375 and distinct['below']==1310 and distinct['overflow']==2
            and distinct['fullVisits']==41434 and distinct['visits']==56211 and distinct['observerCalls']==123170
            and distinct['maxPayload']==distinct['maxVisits']==4096
            and distinct['traceSHA256']=='7194933e860a5dbf9def05ec611388eae8f67e379d74531edff481d66694e43b',
            'exact budget and observed candidate set')
    old = record('sse-history')
    require(old['status']=='PASS' and old['cases']==report['sseHistorical']==2 and old['revisions']==4
            and len(set(old['commits'].values()))==4 and set(old['targets'])=={'js','wasm-gc'},
            'SSE historical revisions')
    for name,plans,cut,kind in [('fields',511,[],'EVENT_COUNT'),('utf8',2047,[8],'EVENT')]:
        r=old['results'][name]
        reports=record('sse-'+name+'-reports')
        proof=record('sse-'+name+'-witness')
        require(r['fixedChecked']==plans and r['cuts']==cut and r['difference']==kind
                and r['partition']==('PASS' if name=='fields' else 'FAIL') and r['before']=='FAIL' and r['fixed']=='PASS'
                and proof['status']=='FAIL' and proof['minimal'] and proof['cuts']==cut
                and proof['difference']['kind']==kind and len(reports)==4, 'SSE record '+name)
        for t in old['targets']:
            a=reports[name+'-before-'+t]
            b=reports[name+'-fixed-'+t]
            require(a['comparison']==proof and a['replay']=='FAIL' and b['replay']=='PASS'
                    and b['comparison']['status']=='PASS' and b['checked']==plans, 'SSE replay '+name+' '+t)
    recorded = read(ROOT/'integration/reference-oracle/history.json')
    require(recorded['masks']['budgets']['128']['gaps']==49
            and record('ref-masks-vs-current')['128']==dict(smaller=49,larger=0,same=5663),
            'default budget against mask enumeration')
    for label in ('baseline','intermediate','masks'):
        previous = recorded[label]['budgets']
        contrast = record('ref-'+label+'-vs-current')
        require(set(previous) == set(contrast) == set(scores)
                and all(row['same'] + row['larger'] + row['smaller'] == 5712 for row in contrast.values())
                and previous['4096']['gaps'] == contrast['4096']['smaller']
                and not contrast['4096']['larger'], 'reference delta '+label)

    semantic, witness = record('semantic'), record('semantic-witness')
    sample = trial['demo']['repair']
    original = base64.b64decode(witness['original'],validate=True)
    reduced = base64.b64decode(witness['bytes'],validate=True)
    require(witness['format'] == 2 and witness['reference'] == 'overlapping-drafts/1'
            and witness['status'] == 'FAIL' and not witness['minimal'] and not witness['budgetHit']
            and witness['attempts'] == semantic['attempts'] == sample['attempts'] <= 4096
            and len(original) == sample['originalBytes'] == 81 and len(reduced) == sample['reducedBytes'] == 71
            and original[:63] == reduced[:63] and sample['originalObject'].encode() == original[63:]
            and sample['reducedObject'].encode() == reduced[63:]
            and witness['originalCuts'] == list(range(1,81)) and witness['cuts'] == sample['cuts'] == []
            and witness['difference']['control'] == 'STABLE' and witness['difference']['observed'] == 'PENDING',
            'semantic input and version')
    require(semantic['status'] == 'PASS' and semantic['targets'] == ['js','wasm-gc']
            and semantic['partition']['before'] == sample['partition'] == 'PASS'
            and semantic['reference']['before'] == report['semanticBefore'] == sample['reference'] == 'FAIL'
            and semantic['reference'] == semantic['replay'] == sample['replay'] ==
                {'before':'FAIL','fixed':'PASS','current':'PASS'}, 'historical checkpoint replay')
    for label, cases in semantic['checkpoints'].items():
        require([r['bytes'] for r in cases] == [81,71]
                and sample['offsets'][label] == [int(r['offset']) for r in cases]
                and all(r['expected'] == 'STABLE' and r['whole'] == ('PENDING' if label=='before' else 'STABLE')
                        and r['singleCuts'] == r['bytes']-1 and r['doubleCuts'] == (r['bytes']-1)*(r['bytes']-2)//2
                        and int(r['offset']) == (0 if label=='before' else r['bytes'])
                        for r in cases), 'checkpoint semantics '+label)
    sse = record('sse')
    require(sse['status'] == 'PASS' and sse['targets'] == ['js','wasm-gc']
            and sse['upstreamTests'] == 6 and sse['allPairs'] == sse['cases'] == 10
            and sse['checked'] == report['ssePlans'] == 14335 and sse['prefixes'] == 2560
            and sse['endpoints'] == 247 and sse['reference']['cases'] == 13
            and sse['reference']['whole'] == sse['reference']['bytewise'] == 409,
            'SSE parser and reconnect state')


def check_benchmarks(record, pinned):
    from math import isclose
    from statistics import median
    evidence = record('prefix-proof')
    for mode, labels, count in [('round5', ['r5','r6'], 21), ('prefix', ['base','demand'], 21),
                                ('preview', ['baseline','candidate'], 18)]:
        paired = None
        identities = None
        for side in ('a','b'):
            folder = mode+'-'+side+'/'
            timing = record(folder+'performance')
            order = labels if side=='a' else labels[::-1]
            key = 'importOrder' if mode=='preview' else 'order'
            rows = timing['rows']
            require(timing['status']=='PASS' and timing[key]==order and len(rows)==count
                    and len({x['name'] for x in rows})==count, folder+' run')
            if mode != 'preview':
                inputs = record(folder+'sources')
                proof = record(folder+'quality')
                require(inputs['artifacts']==timing['artifacts'] and (identities is None or inputs==identities)
                        and timing['sourceSHA256']==(pinned['scripts/reference-performance.mjs']
                        if mode=='round5' else evidence['benchmarkScript']), folder+' identity')
                identities = inputs
                for name in ('stream/exact.mbt','stream/reference.mbt','stream/check.mbt'):
                    require(inputs['source'][labels[1]][name]==pinned[name], folder+name)
                if mode=='prefix':
                    require(inputs['difference']==['stream/exact.mbt'] and
                            all(r['base']==r['demand'] and len(r['base']['calls']['traceSHA256'])==64
                                for r in proof), folder+' callback order')
                else:
                    quality = {label:{field:sum(int(r[label][field]) for r in proof)
                               for field in ('optimal','certified')} for label in labels}
                    require(quality==timing['summary']=={'r5':dict(optimal=18,certified=3),
                            'r6':dict(optimal=20,certified=17)},folder+' outcomes')
            else:
                proof = record(folder+'semantics')
                require(record('preview-pairs')['scriptSHA256']==pinned['scripts/preview-performance.mjs']
                        and timing['rounds']==20 and sum(p['kind']=='identical' for p in proof)==11,
                        folder+' preview inputs')
            require(len(proof)==len(rows) and (paired is None or proof==paired), folder+' load order')
            paired = proof
            for row, expected in zip(rows, proof):
                require(all(row[k]==v for k,v in expected.items()), folder+row['name']+' fixture')
                batches = row['rawBatchNs'] if mode=='preview' else row['batchNs']
                require(len(batches)==row.get('rounds',20) and len(batches)>=4 and row['iterations']>0,
                        folder+row['name']+' batches')
                for label in labels:
                    require(sum(p['first']==label for p in batches)*2==len(batches) and
                            all(p[label]>0 for p in batches) and
                            isclose(median(p[label] for p in batches)/row['iterations']/1000,
                                    row[label+'Us']['p50']), folder+row['name']+' median')
                require(isclose(median(p[labels[1]]/p[labels[0]] for p in batches),row['ratio']['p50']),
                        folder+row['name']+' ratio')


def check_040(folder, contents):
    previous = folder.parent/'0.4.0'
    earlier = read(previous/'archive-files.json')
    added = {'README.md', 'engine/README.md', 'stream/README.md',
             'examples/stream/README.md', 'examples/reference/README.md', 'examples/library/README.md'}
    require(set(contents) == set(earlier) | added and
            {k for k in earlier if contents[k] != earlier[k]} ==
            {'.moonignore','moon.mod','README.mooncakes.md'}, 'unexpected library change in doc patch')
    old_inputs = read(previous/'sources.json')['files']
    preserved = read(folder/'previous-inputs.json')
    require(preserved['commit']=='7fc8cac68ceccacd92c1dbdfd8470342a4eebf0e'
            and set(preserved['files']) <= set(old_inputs) | set(earlier), 'previous source mapping')
    check_files(old_inputs,True,preserved['files'])
    check_files(earlier,True,preserved['files'])
    public = read(folder/'registry-0.4.0.json')
    guide = read(previous/'guide.json')
    require(public['sameArchive'] and public['coldCache'] and not public['workspaceOverrides']
            and public['checksum']==guide['archiveSHA256']
            and public['contentSHA256']==guide['contentSHA256'] and public['files']==59
            and set(public['tutorial'])=={'js','wasm','wasm-gc'}
            and all(item['green'] and item['recovered'] and item['detected']=='FAIL EVENT'
                    and item['reducedCuts']==[2] for item in public['tutorial'].values()),
            'public 0.4.0 consumer')


def check_lab(folder):
    proposal = read(folder/'proposals.json')
    csv, reader = proposal['csv'], proposal['jsonl']
    require(proposal['runBy']=='MoonProbe' and proposal['status']=='PASS'
            and csv['baseline']==5 and csv['withNewTests']=={'pass':5,'fail':2} and csv['candidate']==7
            and reader['moduleTests']==15 and reader['cliTests']==7 and reader['schedules']==4095
            and reader['partitionTest']=='PASS' and reader['unchangedFiles']==24
            and reader['registryContentSHA256']==read(folder/'registry-0.4.0.json')['contentSHA256'],
            'isolated PR validation')
    census = read(folder/'census.json')
    direct = read(folder/'independent.json')
    require(census['status']=='PASS' and set(census['counts'])==set(direct)=={'csv','candidate'},
            'reader pair')
    for name, result in census['counts'].items():
        totals, cases = result['sum'], result['rows']
        require(len({r['case'] for r in cases})==len(cases)==10 and
                all(r['nonempty']==(1<<(r['bytes']-1))-1 and
                    r['readsMissingRecords']==r['wrongWhole']+r['wrongSplit'] and
                    r['terminalDrift']==0 for r in cases) and
                all(v==sum(r[k] for r in cases) for k,v in totals.items()),'enumeration totals')
        require(totals['nonempty']==13520 and totals['terminalDrift']==0
                and totals['readsMissingRecords']==(2076 if name=='csv' else 0)
                and set(direct[name])=={'js','wasm-gc','wasm'}
                and all(run['sha256']==result['observationsSHA256']
                        and run['wrong']==totals['readsMissingRecords'] for run in direct[name].values()),
                'independent enumeration '+name)
    ui, exports = read(folder/'lab-browser.json'), read(folder/'regressions.json')
    files = {f['name']:f['sha256'] for f in ui['exports']}
    cases = exports['versions']
    require(ui['status']==exports['status']=='PASS' and ui['offline']
            and ui['errors']==ui['httpRequests']==0 and len(ui['stats'])==10
            and len(ui['layouts'])==17 and all(l['w']==l['actual'] and not l['elements'] for l in ui['layouts'])
            and exports['archives']['reduced']==files['reduced.zip']
            and exports['archives']['custom']==files['custom-input.zip']
            and set(cases['csv'])==set(cases['candidate'])==set(exports['archives'])
            and len(exports['archives'])==11 and set(cases['candidate'].values())=={'PASS'}
            and set(exports['targets'])=={'js','wasm','wasm-gc'}
            and sum(v=='EXPECTED_DIFFERENCE' for v in cases['csv'].values())==6,
            'browser or regression modules')
    return dict(plansPerReader=13530, missingBefore=2076, missingAfter=0,
                standaloneZips=len(exports['archives']),layouts=len(ui['layouts']))


def check_current_release():
    folder = ROOT/'evidence/releases/0.4.1'
    contents = read(folder/'archive-files.json')
    check_040(folder,contents)
    guide = read(folder/'guide.json')
    downstream = read(folder/'downstream.json')
    canonical = json.dumps(contents, sort_keys=True, separators=(',',':')).encode()
    require(guide['status'] == downstream['status'] == 'PASS'
            and guide['archiveSHA256'] == downstream['archiveSHA256']
            and guide['contentSHA256'] == sha256(canonical).hexdigest()
            and guide['archiveEntries'] == check_files(contents, True) == 65
            and guide['readme'] == 'README.md'
            and {('README.md' if f=='module' else f+'/README.md'):d['contentSHA256']
                 for f,d in guide['documentation'].items()} ==
                {k:v for k,v in contents.items() if k.endswith('README.md')}
            and guide['contract'] == guide['targets']
            and guide['examples'] == 7 and guide['asyncJS'] == 'PASS'
            and guide['quickstart'] == guide['targets']
            and guide['resetOffset'] == {t: 'EXPECTED_DIFFERENCE' for t in guide['targets']}
            and set(guide['targets']) == set(downstream['targets']) == {'wasm-gc','js','wasm'}
            and set(guide['targets'].values()) == {'PASS'}, 'release package or examples')
    run = downstream['targets']['js']
    require(all(r == run for r in downstream['targets'].values()), 'downstream disagreement')
    base, fixed = run['csv'], run['candidate']
    require(base['cases'] == fixed['cases'] == 10
            and base['fixedSizes'] == fixed['fixedSizes'] == 72
            and base['splitFailures'] == ['quote','reduced','two','arity','limit']
            and base['oracleFailures'] == ['quote','reduced','two','header','arity','limit']
            and fixed['oracleFailures'] == fixed['splitFailures'] == []
            and fixed['nonemptySchedules'] == 13520, 'CSV control or candidate results')
    original, negative = run['jsonl'], run['simulated']
    require(not original['simulated'] and negative['simulated']
            and original['upstream'] == negative['upstream'] == 15
            and original['singleCuts'] == negative['singleCuts'] == 12
            and original['partitionResult'] == 'PASS' and original['nonemptySchedules'] == 4095
            and negative['partitionResult'] == 'EXPECTED_DIFFERENCE'
            and negative['reducedCuts'] == [4,5], 'JSON Lines controls')
    return dict(contentSHA256=guide['contentSHA256'], entries=len(contents), portableDocs=len(guide['documentation']),
                guideSnippets=guide['examples'], engineSnippets=2, csvLab=check_lab(folder),
                targets=sorted(guide['targets']), csvSchedules=fixed['nonemptySchedules'],
                jsonlSchedules=original['nonemptySchedules'])


def evidence():
    manifest = read(PROOF/'sources.json')
    pinned = manifest['files']
    for path in ['stream/check.mbt', 'stream/prefix.mbt','scripts/stream-lab.py',
                 'integration/preview/main.mbt','integration/preview/reference/main.mbt']:
        require(path in pinned,'missing source '+path)
    # A package upgrade must not silently re-label old measurements. The
    # JSON stores only changed text files from the archived experiment.
    archived = read(PROOF/'preserved-inputs.json')
    require(archived['commit'] == '60e1b283ab6a90477a65cbbca503918fda8248ed',
            'unexpected December snapshot')
    originals = archived['files']
    require(set(originals) <= set(pinned), 'untracked historical input')
    source_count = check_files(pinned, True, originals)
    package = read(ROOT/'evidence/releases/0.4.1/sources.json')
    require(set(originals) <= set(package['files']) and
            {'stream/assert_chunks.mbt','stream/assert_chunks_test.mbt'} <= set(package['files']),
            'missing current release inputs')
    release_count = check_files(package['files'], True)
    proof_count = check_files(manifest['evidence'], True)
    source_index = ROOT/'SOURCE-SHA256.json'
    snapshot = check_files(read(source_index),False) if source_index.exists() else None

    def record(name):
        item = name+'.json'
        if name in ('reader-test',) and not (DATA/item).exists():
            return read(PREVIOUS/item)
        return read(DATA/item)

    check_benchmarks(record,pinned)
    sdk = record('sdk-install')
    simulation = record('sdk-mock')
    require(sdk['status']==simulation['status']=='PASS' and sdk['realSDK'] and not simulation['realSDK']
            and sdk['cases']==simulation['cases']+['real'] and sdk['passed']==15 and simulation['passed']==14,
            'SDK recovery and activation')
    report = record('summary')
    units = report['units']
    require(report['status'] == 'PASS' and set(units) == {'js','wasm-gc','wasm'}, 'stream suite')
    native = read(PROOF/'native/checks.json')
    require(all(value == native['engineNative']+report['nativeStream']['passed'] for value in units.values())
            and report['nativeStream']['failed'] == 0, 'test counts across targets')
    for name in ('harness','process'):
        items = native[name] if name=='harness' else native[name]['checks']
        require(len(items) == native[name+'Count'] and all(x['status']=='passed' for x in items),
                'native check '+name)
    require(read(PROOF/'native/independent.json')['mismatches'] == 0, 'reference validation')
    changes = record('mutations')
    require(len({v['id'] for v in changes}) == len(changes) == report['mutantsKilled']
            and all(v['outcome']=='killed' and v['tests'] for v in changes), 'mutations')
    mutants = read(PROOF/'native/mutations.json')
    require(mutants['defined'] == mutants['compiled'] == mutants['killed'] == len(mutants['mutations'])
            and mutants['survived'] == 0 and all(v['failed_tests'] and v['compiled']
            and v['status'] == 'killed' for v in mutants['mutations']), 'native mutants')
    for change in mutants['mutations'] + changes:
        path = change['file'] if change in mutants['mutations'] else 'stream/' + change['file']
        require(pinned[path] == change.get('source_sha256',change.get('source')), 'mutation source '+path)
    goals = record('goals')
    compare = read(PROOF/'engine/current/summary.json')['coverage']
    require(goals['fixtures'] == report['goalFixtures'] == len(goals['checks'])
            and goals['status'] == 'PASS' and goals['expectedBudgetErrors'] == 6
            and all(x['passed'] for x in goals['checks']), 'catalog checks')
    enums = record('enum-oracle')
    require(set(enums) == set(units) and len({x['probeSHA256'] for x in enums.values()}) == 1
            and all(x['fixtures'] == x['passed'] == report['enumFixtures']
                    and x['engineSHA256'] == goals['engineSHA256']
                    and x['rejected'] + x['outside'] + x['exhausted'] == x['fixtures']
                    for x in enums.values()), 'scalar enum checks')
    for name, live in [('goals',goals), ('enum',enums['wasm-gc'])]:
        old = compare['baseline'][name]
        new = compare['fixed'][name]
        require(old['inputsSHA256'] == new['inputsSHA256'] == live['inputsSHA256']
                and new['engineSHA256'] == live['engineSHA256']
                and old['status'] == 'FAIL' and new['status'] == 'PASS'
                and old['failures'] and not new['failures'], 'same coverage workload '+name)
    pair_rows = 0
    small = large = lost = 0
    for name in ('wide','wide-random'):
        data = record(name)
        rows = data['rows']
        totals = data['total']
        require(data['status'] == 'PASS' and data['synthetic'] and data['ablation']['source'] ==
                pinned['stream/json.mbt'] and data['baselineSHA256'] != data['currentSHA256']
                and totals['cases'] == len(rows), name+' source')
        for side in ('before','after'):
            actual = {k:sum(r[side][field] for r in rows) for k, field in
                      [('atTarget','atTarget'),('replayed','replayed'),('bytes','bytes'),
                       ('attempts','attempts'),('budgetHits','budgetHit')]}
            require(actual == totals[side] and actual['replayed'] == len(rows)
                    and all(r[side]['attempts'] <= r['budget'] for r in rows), name+' totals')
        for field, value in [('smaller',sum(r['after']['bytes'] < r['before']['bytes'] for r in rows)),
                             ('larger',sum(r['after']['bytes'] > r['before']['bytes'] for r in rows)),
                             ('lostTarget',sum(r['before']['atTarget'] and not r['after']['atTarget']
                                               for r in rows))]:
            require(totals[field] == value, name+' '+field)
        small += totals['smaller']
        large += totals['larger']
        lost += totals['lostTarget']
        pair_rows += len(rows)
    require(pair_rows == report['wideCases'], 'wide cases')
    outcomes = record('prefix-oracle')
    require(outcomes['status']=='PASS' and outcomes['targeted']==report['prefixTargets'], 'prefix oracle')
    geometry = record('pairwise-oracle')['comparisons'][-1]
    pairs = (geometry['bytes']-1)*(geometry['bytes']-2)//2
    require(pairs == geometry['pairwise']['complete'] == report['pairsAtMaxSize'], 'pair coverage')
    replay = record('replay-oracle')
    require(replay['reachable'] == report['replayAllowed'] and
            replay['impossibleBytes']+replay['impossibleCuts'] == report['replayDenied'], 'reachability')

    guide, trial = record('guide'), record('trial')
    require(guide['archiveSHA256'] == report['archiveSHA256'] and guide['examples'] == 5 and guide['asyncJS'] == 'PASS'
            and all(v == 'PASS' for v in guide['targets'].values()), 'documented consumer drift')
    require(trial['status'] == 'PASS' and trial['demo']['original'] == 'FAIL'
            and trial['demo']['localCandidate']=='PASS' and trial['demo']['decoder']['fixed']=='PASS'
            and record('reader-test')['fixedFailures']==0, 'standalone trial')
    check_async(record, report, trial, pinned)
    check_reference(record, report, trial)
    sample, reference = record('preview'), record('preview-independent')
    require(sample['scan']['finding'] == sample['witness'] and
            sample['verified']['original'] == sample['verified']['reduced'] == sample['witness']['difference'],
            'original and reduced disagreement')
    require(sample['commit'] == reference['commit'] == report['upstreamCommit']
            and reference['coreTree'] == report['coreTree'], 'wrong MoonStream revision')
    totals = sum((Counter({k:v for k,v in case.items() if type(v) is int})
                  for case in reference['cases'].values()), Counter())
    require(totals['plans']==report['previewPlansPerBackend'] and
            totals['finishDifferences']==totals['leavesDifferences']==0,'independent run')
    candidate = record('candidate')
    require(candidate['baseline'] == sample['commit'] and set(candidate['checks']) == set(units),
            'candidate baseline')
    for target, row in candidate['checks'].items():
        require(row['comparison']['restored']==totals['normalizedDifferences']==totals['previewDifferences']
                and row['comparison']['normalizedDisagreements']==0
                and row['preview']['replay']['status']=='PASS' and row['preview']['all']['exhaustive']
                and row['extended']['newEventDifferences']==row['extended']['newPreviewDifferences']==0
                and candidate['upstreamTests']['before'][target]==candidate['upstreamTests']['after'][target]==116,
                'proposal on '+target)

    text = record('utf8')
    payload = json.dumps(text['records'],ensure_ascii=False,separators=(',',':')).encode()
    require(text['recordsSha256'] == sha256(payload).hexdigest() == record('utf8-backends')['recordsSha256'],
            'UTF-8 corpus integrity')
    require(record('repair-history')['replay']==report['repairHistory'], 'repair replay')
    ui = record('defense')
    require(ui['status']=='PASS' and ui['offline'] is True and ui['httpRequests']==ui['errors']==0
            and ui['exact']==['已证明最小','A | B'] and ui['limited']==['未证明最小','AB | A']
            and sorted(ui['cases'])==[[],[1],[1,2],[2]], 'defense demo cases')
    require({r['name'] for r in ui['exports']}=={'moonstream','repair','ab'}
            and len(ui['exports'])==3 and all(r['bytes']>0 for r in ui['exports'])
            and sorted({r['width'] for r in ui['layouts']})==[320,375,768,1024,1320]
            and all(r['width']==r['actual'] for r in ui['layouts']), 'defense layouts or downloads')
    replay = record('cross-replay')
    require(replay['status']=='PASS' and replay['browserFiles']==replay['mixedValid']==3
            and replay['mixedInvalid']==11 and replay['generatedFiles']==60
            and replay['editable']==dict(total=26790,cases=2439,limited=19852,errors=0,count=60),
            'cross-runtime download replay')
    for row in ui['exports']:
        data = (ROOT/'scripts/defense/downloads'/(row['name']+'-witness.json')).read_bytes()
        data = data.replace(b'\r\n', b'\n')
        require(len(data)==row['bytes'] and sha256(data).hexdigest()==row['sha256'], 'download drift')
    release_ui = read(ROOT/'evidence/releases/0.4.0/defense.json')
    require({**release_ui, 'htmlSHA256': ui['htmlSHA256'], 'browser': ui['browser']} == ui,
            'release demo observations, exports or layouts changed')
    demo_version = None
    if len(sys.argv)==2:
        versions = {ui['htmlSHA256']: 'December snapshot', release_ui['htmlSHA256']: '0.4.0 / 0.4.1'}
        demo_version = versions.get(sha256(Path(sys.argv[1]).read_bytes()).hexdigest())
        require(demo_version is not None, 'different demo HTML')
    else:
        require(len(sys.argv)==1, 'expected optional path to MoonProbe-Demo.html')
    kit = record('review')
    require(kit['status']=='PASS' and kit['commit']==candidate['baseline']
            and kit['before']==candidate['before'] and kit['after']==candidate['after']
            and kit['files']['previews_test.mbt']==pinned['integration/preview/review/previews_test.mbt'],
            'maintainer kit files')
    for label,total,passed in [('base',116,116),('red',117,116),('green',117,117)]:
        require(set(kit['tests'][label])==set(units) and
                all(row==dict(total=total,passed=passed,failed=total-passed) for row in kit['tests'][label].values()),
                'standalone preview regression '+label)
    require(record('demo')==report['demo'] and report['demo']['newPartitions']==8192,'historical demo')
    return dict(status='PASS', baseline=manifest['baseline'], sources=source_count, evidence=proof_count,
                restoredInputs=len(originals), releaseSources=release_count,
                currentRelease=check_current_release(),
                editableChecks=replay['editable']['total'],
                demoBrowser=ui['browser'], demoArtifactChecked=len(sys.argv)==2,
                releaseBrowser=release_ui['browser'], matchedDemo=demo_version,
                distinctCases=report['distinctCases'], sseHistory=report['sseHistorical'],
                referenceCases=report['referenceCases'],exactFailures=report['refCertified'],
                repairReplay=record('semantic')['replay'], ssePlans=report['ssePlans'],
                asyncCases=report["asyncAPI"], asyncCLI=report["asyncCLI"], compatibilityCases=3710,
                exportFiles=snapshot, testsPerTarget=units, independentPreviewSchedules=totals['plans'],
                mutationKills=len(changes)+mutants['killed'], enumCases=report['enumFixtures'],
                wideCases=pair_rows, smaller=small, larger=large, lostTarget=lost,
                observedPreviewDifferences=totals['previewDifferences'], localCandidateDifferences=0)


if __name__=='__main__':
    try:
        print(json.dumps(evidence(),indent=2))
    except (KeyError,IndexError,TypeError,ValueError,OSError) as exc:
        print('Evidence check failed: '+str(exc),file=sys.stderr)
        sys.exit(1)
