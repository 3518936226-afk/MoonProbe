// Public bridge only. The oracle enumerates deletions, with no greedy token search.
import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { check, replay, verifyWitness } from './stream-probe.mjs';

const out = process.argv[2];
if (!out || process.argv.length !== 3) throw new Error('node scripts/replay-oracle.mjs OUTPUT_DIRECTORY');
mkdirSync(out, {recursive: true});
const seed = 20261213;
const summary = {
  seed, node: process.version, alphabet: [0, 255], minBytes: 2, maxBytes: 5,
  sources: 0, deletions: 0, reachable: 0, impossibleCuts: 0, impossibleBytes: 0,
  malformed: 0, signatures: 0, replayVerdicts: 0, getterChecks: 0,
  invalidRaw: 0, domainRejections: 0, byLength: [],
};
const encode = bytes => Buffer.from(bytes).toString('base64');
const clean = () => ({code: 'OK', value: '', events: []});
const key = (bytes, cuts) => encode(bytes) + ':' + cuts.join(',');
const indices = n => Array.from({length: n}, (_, i) => i);
let current;

function* nonemptySubsets(items) {
  for (let mask = 1; mask < 2 ** items.length; mask++) {
    yield items.filter((_, i) => mask & (1 << i));
  }
}

// Each surviving boundary is the count of kept bytes on its left. Edges
// disappear and adjacent boundaries coalesce after deleting intervening data.
function enumerate(keptByteSets, originalCuts) {
  const allowed = new Set();
  for (const selected of nonemptySubsets(originalCuts)) {
    for (const {bytes, kept} of keptByteSets) {
      summary.deletions++;
      const shifted = selected.map(k => kept.filter(i => i < k).length);
      const cuts = [...new Set(shifted.filter(k => k > 0 && k < bytes.length))];
      if (cuts.length) allowed.add(key(bytes, cuts));
    }
  }
  return allowed;
}

function reject(w, reason) {
  current = {reason, witness: w};
  let calls = 0;
  const expected = reason === 'malformed' ? Error : /unreachable reduction/;
  assert.throws(() => replay(w, () => { calls++; return clean(); }), expected, reason);
  assert.equal(calls, 0, 'Unvalidated input reached an observer');
  summary[reason]++;
}

function accept(w) {
  current = {reason: 'reachable', witness: w};
  const seen = new Set();
  const result = replay(w, (bytes, cuts) => {
    seen.add(key(bytes, cuts));
    return clean();
  });
  assert.equal(result.status, 'PASS');
  assert.deepEqual(seen, new Set([
    w.original + ':', w.original + ':' + w.originalCuts.join(','),
    w.bytes + ':', w.bytes + ':' + w.cuts.join(','),
  ]));
  summary.reachable++;
}

function compareAll() {
  for (let n = summary.minBytes; n <= summary.maxBytes; n++) {
    const before = {...summary};
    for (let mask = 0; mask < 2 ** n; mask++) {
      const input = Buffer.from(indices(n).map(i => (mask & (1 << i)) ? 255 : 0));
      const keptSets = [...nonemptySubsets(indices(n))].filter(k => k.length > 1)
        .map(kept => ({kept, bytes: Buffer.from(kept.map(i => input[i]))}));
      // Keep every embedding above, but query each distinct target only once.
      const payloads = new Map(keptSets.map(({bytes}) => [encode(bytes), bytes.length]));
      const targets = [];
      for (const [bytes, length] of payloads) {
        for (const cuts of nonemptySubsets(indices(length).slice(1))) targets.push({bytes, cuts});
      }
      for (const originalCuts of nonemptySubsets(indices(n).slice(1))) {
        const wanted = originalCuts.join(',');
        current = {input: encode(input), originalCuts};
        const witness = check(input, (_, cuts) => ({
          ...clean(), code: cuts.join(',') === wanted ? 'LOST' : 'OK',
        }), {seed, limit: 16, shrink: 0});
        assert.equal(witness.status, 'FAIL');
        assert.deepEqual(witness.originalCuts, originalCuts);
        assert.equal(witness.original, encode(input));
        summary.sources++;
        const allowed = enumerate(keptSets, originalCuts);
        for (const target of targets) {
          const w = {...witness, ...target};
          if (allowed.delete(w.bytes + ':' + w.cuts.join(','))) accept(w);
          else reject(w, 'impossibleCuts');
        }
        assert.equal(allowed.size, 0, 'Missed a deletion result');
        // A foreign byte and a same-length substitution cannot be deletions.
        const changed = Buffer.from(input);
        changed[0] ^= 255;
        reject({...witness, bytes: encode(changed)}, 'impossibleBytes');
        reject({...witness, bytes: encode([0, 127]), cuts: [1]}, 'impossibleBytes');
      }
    }
    summary.byLength.push({
      bytes: n, sources: summary.sources - before.sources, reachable: summary.reachable - before.reachable,
      impossibleCuts: summary.impossibleCuts - before.impossibleCuts,
    });
  }
  assert.equal(summary.sources, 620);
  assert.ok(summary.impossibleCuts > 0 && summary.reachable > 0);
}

function signatures() {
  const input = Buffer.from('aba');
  for (const [kind, delta] of [
    ['CODE', {code: 'LOST'}], ['VALUE', {value: 'changed'}],
    ['EVENT', {events: ['B']}], ['EVENT_COUNT', {events: []}],
    ['EVENT_COUNT', {events: ['A', '']}],
  ]) {
    const observe = (_, cuts) => ({...clean(), events: ['A'], ...(cuts.length ? delta : {})});
    const w = check(input, observe, {seed});
    current = {reason: 'valid signature', witness: w};
    assert.equal(w.difference.kind, kind);
    assert.equal(replay(w, observe).status, 'FAIL');
    assert.equal(replay(w, clean).status, 'PASS');
    summary.signatures++;
    for (const field of ['kind', 'event', 'control', 'observed', 'expectedItem', 'actualItem']) {
      const d = {...w.difference};
      delete d[field];
      reject({...w, difference: d}, 'malformed');
    }
    for (const patch of [
      {kind: 'UNKNOWN'}, {event: 0.5}, {event: kind.startsWith('EVENT') ? -1 : 0},
      {control: false}, {observed: null}, {actualItem: 12},
      {observed: kind === 'CODE' ? 'OK' : 'OTHER'},
      kind === 'CODE' ? {expectedItem: 'bad'} : {actualItem: w.difference.expectedItem},
    ]) reject({...w, difference: {...w.difference, ...patch}}, 'malformed');
  }
}

function regression() {
  const input = Buffer.from('abc');
  const threshold = n => (_, cuts) => ({...clean(), events: cuts.length >= n ? ['lost'] : []});
  const w = check(input, threshold(1), {seed});
  assert.equal(w.originalCuts.length, 2);
  assert.equal(w.cuts.length, 1);
  for (const [label, observer, status, original, reduced] of [
    ['original still broken', threshold(2), 'FAIL', true, false],
    ['reduced still broken', (_, c) => ({...clean(), events: c.length === 1 ? ['lost'] : []}), 'FAIL', false, true],
    ['different defect', (_, c) => ({...clean(), value: c.length ? 'changed' : ''}), 'CHANGED', true, true],
    ['both fixed', clean, 'PASS', false, false],
  ]) {
    current = {reason: label, witness: w};
    assert.equal(replay(w, observer).status, status);
    const r = verifyWitness(JSON.stringify(w), observer);
    assert.equal(r.status, status);
    assert.deepEqual(r.expected, w.difference);
    assert.equal(r.original !== null, original);
    assert.equal(r.reduced !== null, reduced);
    summary.replayVerdicts++;
  }
  for (const change of [
    {original: '!!!'}, {originalCuts: []}, {originalCuts: [2, 1]}, {originalCuts: [1, 1]},
    {originalCuts: [0]}, {originalCuts: [3]}, {originalCuts: [1.5]}, {difference: null},
    {format: 2}, {status: 'PASS'}, {cuts: [0]}, {bytes: 'YWI'}, {bytes: 'YWJ='},
  ]) reject({...w, ...change}, 'malformed');
  for (const field of ['code', 'events', 'value']) {
    current = {reason: 'read once', field};
    const report = check(input, (_, cuts) => {
      const queue = [cuts.length ? 'changed' : 'original'];
      return {...clean(), get [field]() { return field === 'events' ? queue.splice(0) : queue.pop() ?? ''; }};
    }, {seed});
    assert.equal(report.status, 'FAIL');
    summary.getterChecks++;
  }
}

function rawAndDomain() {
  const w = check(Buffer.from('abcde'), (_, cuts) => ({
    ...clean(), code: cuts.length ? 'LOST' : 'OK',
  }), {seed, domain: () => true});
  assert.notEqual(w.original, w.bytes);
  const raw = JSON.stringify(w);
  for (const bad of [
    '{"format":1,' + raw.slice(1),
    '{"\\u0066ormat":1,' + raw.slice(1),
    raw.replace('"format":1', '"format":1.0'),
    raw.replace('"format":1', '"format":1e0'),
    raw.replace('"event":-1', '"event":-1.00000000000000001'),
    raw.replace('"originalCuts":[1,', '"originalCuts":[1.00000000000000001,'),
    raw.replace('"difference":{', '"difference":{"kind":"CODE",'),
  ]) {
    current = {reason: 'invalid raw document', raw: bad};
    assert.notEqual(bad, raw);
    let calls = 0;
    assert.throws(() => verifyWitness(bad, () => { calls++; return clean(); },
      () => { calls++; return true; }), Error);
    assert.equal(calls, 0);
    summary.invalidRaw++;
  }
  for (const blocked of [w.original, w.bytes]) {
    current = {reason: 'outside replay domain', blocked, witness: w};
    let calls = 0;
    assert.throws(() => replay(w, () => { calls++; return clean(); }, bytes => encode(bytes) !== blocked),
      /outside replay domain/);
    assert.equal(calls, 0);
    summary.domainRejections++;
  }
}

try {
  compareAll();
  signatures();
  regression();
  rawAndDomain();
  const report = {status: 'PASS', ...summary};
  writeFileSync(join(out, 'replay-oracle.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report));
} catch (error) {
  const report = {status: 'FAIL', ...summary, current, message: error.message};
  writeFileSync(join(out, 'replay-oracle.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report));
  process.exitCode = 1;
}
