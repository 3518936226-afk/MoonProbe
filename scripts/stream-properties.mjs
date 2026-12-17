// Exercise only the public JS bridge. No generated names, fixtures or toolchain calls.
// Run after building cmd/streambridge: node scripts/stream-properties.mjs <outdir>
import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const dir = process.argv[2];
if (!dir || process.argv.length !== 3) throw new Error('Expected one evidence directory');
mkdirSync(dir, { recursive: true });
const seed = 20261213;
let state = seed;
function random(max) {
  // Xorshift32 is independent of the scheduler's permutation generator.
  state ^= state << 13;
  state ^= state >>> 17;
  state ^= state << 5;
  return (state >>> 0) % max;
}

const summary = {
  seed, generator: 'xorshift32', node: process.version,
  exhaustive: { minBytes: 2, maxBytes: 14, controls: 0, nonemptyPlans: 0, byLength: [] },
  sampledRuns: 0, sampledPlans: 0, deterministicRepeats: 0, targetedFailures: 0,
  reductions: 0, budgetStops: 0, locallyMinimal: 0, singleDeletionChecks: 0,
  utf8Json: 0, failureReplays: 0, repairedReplays: 0, invalidRejected: 0,
};
let current = { test: 'load JS bridge' };
let check, replay;
const encode = b => Buffer.from(b).toString('base64');
const decode = s => Buffer.from(s, 'base64');
const empty = () => ({ code: 'OK', value: '', events: [] });
const allCuts = n => Array.from({ length: n - 1 }, (_, i) => i + 1);
function begin(test, input, params = {}) {
  current = { test, input: encode(input), ...params };
}

function validatePlan(bytes, cuts) {
  let last = 0;
  for (const cut of cuts) {
    assert.ok(Number.isInteger(cut) && cut > last && cut < bytes.length, 'Invalid byte boundary');
    last = cut;
  }
}

// Count plans by their actual callback arguments. Repeated stability samples
// are never counted as additional partitions.
function plans(input, options) {
  const visits = new Map();
  const report = check(input, (b, cuts) => {
    validatePlan(b, cuts);
    assert.equal(encode(b), current.input);
    const key = cuts.join(',');
    visits.set(key, (visits.get(key) ?? 0) + 1);
    // Consistent error observations are invariant under segmentation.
    return { code: 'INVALID_DOCUMENT', value: 'same', events: ['prefix'] };
  }, options);
  assert.equal(report.status, 'PASS');
  assert.equal(report.seed, options.seed);
  assert.equal(report.difference, null);
  assert.equal(visits.get(''), 2);
  visits.delete('');
  const m = input.length - 1;
  const total = m <= 13 ? 2 ** m - 1 : Infinity;
  assert.equal(report.checked, Math.min(total, options.limit));
  assert.equal(visits.size, report.checked);
  assert.equal(report.exhaustive, report.checked === total);
  for (const count of visits.values()) assert.equal(count, 2);
  const keys = [...visits.keys()];
  const union = new Set(keys.flatMap(key => key.split(',')));
  assert.equal(report.covered, union.size);
  assert.equal(report.covered, m);
  assert.equal(report.singles, keys.filter(key => !key.includes(',')).length);
  return keys;
}

function exhaustive() {
  for (let n = 2; n <= 14; n++) {
    const input = Uint8Array.from({length: n}, () => random(256));
    const options = { seed, limit: 8192, shrink: 0 };
    begin('all partitions vs bit masks', input, options);
    const actual = new Set(plans(input, options));
    // Enumerate combinations by bit mask without using the implementation's
    // ordering, permutation or arity loops. Detect skipped/repeated plans.
    const universe = 2 ** (n - 1);
    for (let mask = 1; mask < universe; mask++) {
      const cuts = allCuts(n).filter(cut => mask & (1 << (cut - 1)));
      assert.equal(actual.delete(cuts.join(',')), true, 'Missing mask ' + mask);
    }
    assert.equal(actual.size, 0);
    summary.exhaustive.controls++;
    summary.exhaustive.nonemptyPlans += universe - 1;
    summary.exhaustive.byLength.push({ bytes: n, plans: universe - 1 });
  }
  assert.equal(summary.exhaustive.nonemptyPlans, 16369);
}

function sampled() {
  for (let i = 0; i < 64; i++) {
    const n = i === 0 ? 4096 : 15 + random(82);
    const data = Uint8Array.from({length: n}, () => random(256));
    const key = [-2147483648, 2147483647, 0, -1][i] ?? state;
    const options = { seed: key, limit: i === 0 ? 2 : 1 + random(150) };
    begin('seeded schedule prefix', data, { i, ...options });
    const first = plans(data, options);
    assert.deepEqual(plans(data, options), first);
    summary.sampledRuns++;
    summary.sampledPlans += first.length;
    summary.deterministicRepeats++;
  }
  const probe = Buffer.alloc(37);
  begin('seed affects the order of singleton probes', probe, { seeds: [0, 42], limit: 9 });
  assert.notDeepEqual(plans(probe, {seed: 0, limit: 9}), plans(probe, {seed: 42, limit: 9}));
  summary.seedOrderDiffers = true;
}

function replayBoth(report, observe, fixed, expected) {
  const witness = JSON.parse(JSON.stringify(report));
  current.witness = witness;
  assert.equal(report.status, 'FAIL');
  assert.deepEqual(report.difference, expected);
  assert.deepEqual(replay(witness, observe), { status: 'FAIL', difference: expected });
  assert.deepEqual(replay(witness, fixed), { status: 'PASS' });
  summary.failureReplays++;
  summary.repairedReplays++;
}

const codeDiff = observed => ({
  kind: 'CODE', event: -1, control: 'OK', observed, expectedItem: null, actualItem: null,
});

function targeted() {
  const control = () => ({code: 'OK', value: 'clean', events: ['start', 'end']});
  const variants = [
    [{code: 'ERR', value: 'bad', events: []}, codeDiff('ERR')],
    [{value: 'lost'}, ['VALUE', -1, 'clean', 'lost']],
    [{events: ['start', 'other'], value: 'bad'}, ['EVENT', 1, 'end', 'other']],
    [{events: ['start']}, ['EVENT_COUNT', 1, 'end', null]],
    [{events: ['start', 'end', '']}, ['EVENT_COUNT', 2, null, '']],
  ];
  for (let i = 0; i < 40; i++) {
    const n = 4 + random(7);
    const mask = 1 + random(2 ** (n - 1) - 1);
    const target = allCuts(n).filter(cut => mask & (1 << (cut - 1)));
    const data = Buffer.alloc(n, random(256));
    const [patch, descriptor] = variants[i % variants.length];
    const expected = Array.isArray(descriptor) ? {
      kind: descriptor[0], event: descriptor[1], expectedItem: descriptor[2],
      actualItem: descriptor[3], control: 'OK', observed: 'OK',
    } : descriptor;
    const observe = (_, cuts) => cuts.join(',') === target.join(',')
      ? { ...control(), ...patch } : control();
    begin('only one failing partition', data, { i, target, expected, seed: state });
    const report = check(data, observe, { seed: state, limit: 8192 });
    assert.deepEqual(report.originalCuts, target);
    assert.deepEqual(report.cuts, target);
    assert.equal(report.budgetHit, false);
    replayBoth(report, observe, control, expected);
    summary.targetedFailures++;
  }
}

// Independently rebase each boundary by counting the surviving bytes on
// its left. Check one-edit minimality only after a non-truncated reduction.
function verifyReduction(input, observe, accepts, budget, options, code, fixed = empty) {
  const report = check(input, observe, { ...options, shrink: budget, seed: current.seed });
  replayBoth(report, observe, fixed, codeDiff(code));
  assert.equal(report.original, encode(input));
  assert.deepEqual(report.originalCuts, allCuts(input.length));
  assert.equal(report.checked, 1);
  assert.ok(report.attempts >= 0 && report.attempts <= budget);
  const data = decode(report.bytes);
  const cuts = report.cuts;
  validatePlan(data, cuts);
  assert.ok(cuts.length && accepts(data));
  assert.ok(data.length <= input.length && cuts.length <= report.originalCuts.length);
  summary.reductions++;
  if (report.budgetHit) {
    assert.equal(report.attempts, budget);
    summary.budgetStops++;
    return;
  }
  function challenge(b, plan) {
    if (!plan.length || !accepts(b)) return;
    current.candidate = { bytes: encode(b), cuts: plan };
    assert.equal(observe(b, plan).code, 'OK', 'Removable cut or byte remains');
    summary.singleDeletionChecks++;
  }
  for (const cut of cuts) challenge(data, cuts.filter(k => k !== cut));
  for (let i = 0; i < data.length; i++) {
    const kept = Array.from(data.keys()).filter(j => j !== i);
    const adjacent = cuts.map(k => kept.filter(j => j < k).length);
    challenge(Buffer.from(kept.map(j => data[j])),
      [...new Set(adjacent)].filter(k => k > 0 && k < kept.length));
  }
  summary.locallyMinimal++;
  return {data, cuts};
}

function reductions() {
  const accepts = b => b[0] === 91 && b[b.length - 1] === 93;
  const observe = (bytes, cuts) => {
    assert.ok(accepts(bytes), 'Out-of-domain candidate reached observer');
    const bad = cuts.some(i => bytes[i - 1] === 88 && bytes[i] === 89);
    return bad ? {...empty(), code: 'LOST_XY'} : empty();
  };
  for (let i = 0; i < 64; i++) {
    const padding = () => 'a'.repeat(random(25));
    const data = Buffer.from('[' + padding() + 'XY' + padding() + ']');
    for (const budget of [i % 9, 4096]) {
      begin('binary domain and deletion budget', data, { i, budget, seed: state });
      const reduced = verifyReduction(data, observe, accepts, budget, {domain: accepts}, 'LOST_XY');
      if (budget === 4096) {
        assert.ok(reduced);
        assert.equal(reduced.data.toString(), '[XY]');
        assert.deepEqual(reduced.cuts, [2]);
      }
      if (budget === 0) assert.equal(reduced, undefined);
    }
  }
}

const utf8 = () => new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
function jsonCases() {
  const domain = bytes => {
    // Parsing must succeed before any custom domain predicate runs. If
    // jsonMode is bypassed here, the callback throws on malformed edits.
    const obj = JSON.parse(utf8().decode(bytes));
    return typeof obj?.keep?.[0]?.s === 'string' && obj.keep[0].s.includes('雪');
  };
  const accepts = bytes => {
    try {
      return domain(bytes);
    } catch { return false; }
  };
  const observe = (bytes, cuts, repaired = false) => {
    assert.ok(accepts(bytes), 'Invalid JSON/UTF-8 or a violated domain reached observer');
    const decoder = utf8();
    let start = 0, streamed = '', broken = '';
    for (const end of [...cuts, bytes.length]) {
      const part = bytes.subarray(start, end);
      streamed += decoder.decode(part, {stream: end < bytes.length});
      broken += new TextDecoder().decode(part);
      start = end;
    }
    assert.equal(streamed, utf8().decode(bytes));
    const output = repaired ? streamed : broken;
    return output === utf8().decode(bytes) ? empty() : {...empty(), code: 'UTF8_LOSS'};
  };
  for (let i = 0; i < 12; i++) {
    const noise = [String.raw`a\"},[]`, { k: ['🎑', random(200), null] }];
    const keep = [{s: 'a'.repeat(random(9)) + '雪' + 'x'.repeat(random(9)), junk: noise}];
    const object = i % 2 ? { keep, extra: noise } : { junk: noise, keep, other: false };
    const bytes = Buffer.from(JSON.stringify(object, null, i % 3));
    begin('nested JSON with split UTF-8', bytes, {i, budget: 4096, seed: state});
    const reduced = verifyReduction(bytes, observe, accepts, 4096,
      {jsonMode: true, domain}, 'UTF8_LOSS', (b, c) => observe(b, c, true));
    assert.ok(reduced);
    assert.ok(reduced.data.length < bytes.length);
    assert.equal(reduced.cuts.length, 1);
    summary.utf8Json++;
  }
}

function stability() {
  const b = Buffer.from('abcd');
  begin('mutation isolation', b);
  const shared = [];
  const report = check(b, (bytes, cuts) => {
    const good = encode(bytes) === current.input && !cuts.includes(-1);
    shared.length = 0;
    shared.push(good ? 'ok' : 'changed');
    bytes.fill(0);
    cuts.fill(-1);
    return {...empty(), events: shared};
  }, {domain: bytes => { bytes.fill(0); return true; }});
  assert.equal(encode(b), current.input);
  assert.equal(report.status, 'PASS');
  assert.equal(report.original, current.input);
  assert.equal(report.bytes, current.input);
  assert.equal(report.checked, 7);

  begin('shrink must preserve the specific mismatch', b);
  for (const field of ['value', 'events']) {
    const guarded = check(b, (_, cuts) => {
      const item = cuts.length === 0 ? 'clean' : cuts.length === 3 ? 'corrupt' : 'lost';
      return { ...empty(), [field]: field === 'events' ? [item] : item };
    });
    assert.deepEqual(guarded.cuts, [1, 2, 3]);
    assert.equal(guarded.difference.expectedItem, 'clean');
    assert.equal(guarded.difference.actualItem, 'corrupt');
  }
  summary.preservedMismatchItems = ['value', 'events'];

  begin('nondeterministic split and replay', b);
  let split = 0;
  const flaky = (_, cuts) => cuts.length && ++split % 2 === 0 ? {...empty(), code: 'FLAKY'} : empty();
  const unstable = check(b, flaky);
  assert.equal(unstable.status, 'UNSTABLE');
  assert.equal(unstable.exhaustive, false);
  assert.equal(unstable.difference, null);
  const witness = check(b, (_, cuts) => ({...empty(), code: cuts.length ? 'ERR' : 'OK'}));
  assert.equal(replay(witness, flaky).status, 'UNSTABLE');
  assert.equal(replay(witness, () => empty()).status, 'PASS');
  summary.unstableChecks = ['check', 'replay'];
  return witness;
}

function rejection(witness) {
  const b = Buffer.from('abc');
  function rejected(label, action, expected = RangeError) {
    begin('reject ' + label, b, { expected: expected.name });
    assert.throws(action, expected, label);
    summary.invalidRejected++;
  }
  for (const opts of [
    {seed: 2147483648}, {limit: 0}, {limit: 8193}, {limit: NaN},
    {shrink: -1}, {shrink: 4097}, {shrink: 1.1},
  ]) rejected(String(Object.keys(opts)) + '=' + Object.values(opts), () => check(b, empty, opts));
  rejected('oversize', () => check(Buffer.alloc(4097), empty));
  rejected('outside domain', () => check(b, empty, {domain: () => false}));
  rejected('non-boolean domain', () => check(b, empty, {domain: () => 1}), TypeError);
  rejected('async observer', () => check(b, async () => empty()), TypeError);
  rejected('sparse event array', () => check(b, () => ({...empty(), events: Array(1)})), TypeError);
  rejected('non-boolean jsonMode', () => check(b, empty, {jsonMode: 1}), TypeError);
  for (const value of [
    Buffer.from([34, 255, 34]), Buffer.from('{"k":1,"k":2}'), Buffer.from('{"k":}'),
    Buffer.from('\uFEFF[]'), Buffer.from('["\\u123"]'), Buffer.from('[1,]'),
  ]) rejected('jsonMode ' + encode(value), () => check(value, empty, {jsonMode: true}));
  for (const cuts of [[0], [4], [2,1], [2,2], [-1], [1.25]]) {
    rejected('cuts ' + cuts, () => replay({...witness, cuts}, empty));
  }
  for (const change of [{status:'PASS'}, {format:2}, {bytes:'!!!'}, {cuts:[]}]) {
    rejected('witness ' + JSON.stringify(change), () => replay({...witness, ...change}, empty), TypeError);
  }
}

function save(name, object) {
  writeFileSync(join(dir, name), JSON.stringify(object, null, 2) + '\n');
}

try {
  ({check, replay} = await import('./stream-probe.mjs'));
  exhaustive();
  sampled();
  targeted();
  reductions();
  jsonCases();
  rejection(stability());
  assert.equal(summary.utf8Json, 12);
  assert.ok(summary.singleDeletionChecks > 0 && summary.budgetStops > 0);
  summary.status = 'PASS';
  save('properties.json', summary);
  console.log(JSON.stringify(summary));
} catch (error) {
  save('failure.json', {
    status: 'FAIL', seed, state, case: current, progress: summary,
    expected: typeof error.expected === 'function' ? error.expected.name :
      error.expected ?? current.expected ?? 'property holds',
    actual: error.actual instanceof Error ? String(error.actual) : error.actual ?? error.message,
    message: error.message, stack: error.stack,
  });
  console.error(error);
  process.exitCode = 1;
}
