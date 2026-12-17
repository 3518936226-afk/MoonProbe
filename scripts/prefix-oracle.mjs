// Independent oracle for bounded prefix searches. Counts are reconstructed
// from public observer calls. Only the small-input oracle enumerates masks.
import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { check, checkPrefixes, replay } from './stream-probe.mjs';

const out = process.argv[2];
if (!out || process.argv.length !== 3) throw new Error('node scripts/prefix-oracle.mjs OUTPUT_DIRECTORY');
mkdirSync(out, {recursive: true});
const seed = 20261213;
const summary = {
  node: process.version, seed, passRuns: 0, checkedPlans: 0, exhaustiveRuns: 0,
  sampledRuns: 0, repeatedRuns: 0, targeted: 0, fullInputMisses: 0, replays: 0,
  unstable: 0, invalidRejected: 0, boundaryCases: [],
};
let current;
const clean = {code: 'OK', value: '', events: []};
const input = n => Buffer.from(Array.from({length: n}, (_, i) => (37 * i + 11) % 256));
const lengths = n => Array.from({length: n - 1}, (_, i) => n - i);
const encode = b => Buffer.from(b).toString('base64');
const id = (n, cuts) => n + ':' + cuts.join(',');
const mask = cuts => cuts.reduce((bits, k) => bits | (1 << (k - 1)), 0);

function pass(n, options, allowed = lengths(n)) {
  const {limit, pairwise} = options;
  current = {stage: 'accounting', n, limit, seed: options.seed, pairwise, eligible: allowed.length};
  const source = input(n);
  const expected = new Set(allowed);
  const controls = new Map(), plans = new Map(), visited = new Set();
  const r = checkPrefixes(source, (bytes, cuts) => {
    const k = bytes.length;
    assert.ok(expected.has(k), 'Observer received an ineligible length');
    assert.ok(source.subarray(0, k).equals(bytes), 'Observer received different bytes');
    visited.add(k);
    let previous = 0;
    for (const cut of cuts) {
      assert.ok(Number.isInteger(cut) && cut > previous && cut < k);
      previous = cut;
    }
    const key = id(k, cuts), counts = cuts.length ? plans : controls;
    counts.set(key, (counts.get(key) ?? 0) + 1);
    return clean;
  }, options);
  // 8193 is a sentinel above every supported budget. Avoid large bit shifts.
  const capacity = allowed.reduce((sum, k) => sum + (k >= 15 ? 8193 : 2 ** (k - 1) - 1), 0);
  assert.equal(r.status, 'PASS');
  assert.equal(r.sourceBytes, n);
  assert.equal(r.finding, null);
  assert.equal(r.eligible, allowed.length);
  assert.equal(r.visited, visited.size);
  assert.equal(r.visited, Math.min(allowed.length, limit));
  assert.equal(r.checked, Math.min(capacity, limit));
  assert.equal(r.checked, plans.size, 'Duplicated or unaccounted search plan');
  assert.equal(r.exhaustive, capacity <= limit);
  const withCuts = new Set([...plans.keys()].map(k => Number(k.split(':')[0])));
  assert.deepEqual(withCuts, visited);
  for (const k of visited) assert.ok(controls.get(id(k, [])) >= 2);
  for (const count of plans.values()) assert.equal(count, 2);
  if (limit < allowed.length) {
    // Check the spacing invariant in eligible-rank space, without assuming
    // whether implementations round an interior point up or down.
    const ranks = [...visited].map(k => allowed.indexOf(k));
    assert.equal(ranks[0], 0);
    if (limit > 1) {
      assert.equal(ranks.at(-1), allowed.length - 1);
      const gaps = ranks.slice(1).map((rank, i) => rank - ranks[i]);
      assert.ok(Math.min(...gaps) >= 1 && Math.max(...gaps) - Math.min(...gaps) <= 1);
    }
    summary.sampledRuns++;
  } else {
    assert.deepEqual(visited, expected);
  }
  if (r.exhaustive) {
    const remaining = new Set(plans.keys());
    for (const k of allowed) {
      for (let m = 1; m < 2 ** (k - 1); m++) {
        const cuts = [];
        for (let i = 1; i < k; i++) if (m & (1 << (i - 1))) cuts.push(i);
        assert.ok(remaining.delete(id(k, cuts)), 'Missing partition at prefix length ' + k);
      }
    }
    assert.equal(remaining.size, 0);
    summary.exhaustiveRuns++;
  }
  summary.passRuns++;
  summary.checkedPlans += r.checked;
  return {trace: [...plans.keys()], visited: [...visited], checked: r.checked, exhaustive: r.exhaustive};
}

function accounting() {
  for (const pairwise of [false, true]) {
    const opts = limit => ({limit, pairwise, seed, shrink: 0});
    for (let n = 2; n <= 14; n++) pass(n, opts(8192));
    for (const [n, limit] of [[13, 8177], [13, 8178], [23, 1], [23, 2], [23, 9], [23, 22],
      [23, 23], [4096, 1], [4096, 16]]) {
      const r = pass(n, opts(limit));
      summary.boundaryCases.push({n, pairwise, limit, visited: r.visited.length, checked: r.checked, exhaustive: r.exhaustive});
    }
    // Eligible lengths need not contain the source or form a contiguous set.
    const allowed = [34, 31, 24, 23, 19, 17, 11, 6, 5, 2];
    for (const limit of [1, 2, 4, 8, 10, 11, 123]) {
      pass(37, {...opts(limit), domain: b => allowed.includes(b.length)}, allowed);
    }
    // Exactly 8191 nonempty plans from length 14 plus one from length 2.
    const two = [14, 2];
    for (const limit of [8191, 8192]) {
      pass(18, {...opts(limit), domain: b => two.includes(b.length)}, two);
    }
    const signatures = new Set();
    for (const key of [-2147483648, 0, 2147483647]) {
      const config = {...opts(91), seed: key};
      const first = pass(19, config);
      assert.deepEqual(first, pass(19, config));
      signatures.add(JSON.stringify(first.trace));
      summary.repeatedRuns++;
    }
    assert.ok(signatures.size > 1, 'Seed does not change any observed schedule');
  }
}

function targeted() {
  // A single bad (length, cut mask) among all 57 possibilities. A whole-input
  // checker alone cannot see a failure that requires an earlier finish.
  const b = input(6);
  for (const pairwise of [false, true]) {
    for (const n of lengths(b.length)) {
      for (let target = 1; target < 2 ** (n - 1); target++) {
        current = {stage: 'unique failure', n, target, pairwise};
        const observer = (data, cuts) => data.length === n && mask(cuts) === target
          ? {...clean, events: ['lost']} : clean;
        const options = {seed, limit: 57, shrink: 0, pairwise};
        if (n < b.length) {
          assert.equal(check(b, observer, options).status, 'PASS');
          summary.fullInputMisses++;
        }
        const plans = new Set(), visited = new Set();
        let found = false;
        const r = checkPrefixes(b, (data, cuts) => {
          const k = data.length;
          assert.ok(b.subarray(0, k).equals(data));
          if (found) assert.ok(k === n && (!cuts.length || mask(cuts) === target), 'Search continued after failure');
          visited.add(k);
          if (cuts.length) plans.add(id(k, cuts));
          if (k === n && mask(cuts) === target) found = true;
          return observer(data, cuts);
        }, options);
        assert.equal(r.status, 'FAIL');
        assert.equal(r.exhaustive, false);
        assert.equal(r.visited, visited.size);
        assert.equal(r.checked, plans.size);
        assert.equal(r.eligible, b.length - 1);
        const w = JSON.parse(JSON.stringify(r.finding));
        assert.equal(w.status, 'FAIL');
        assert.equal(w.original, encode(b.subarray(0, n)));
        assert.equal(mask(w.originalCuts), target);
        assert.equal(w.difference.kind, 'EVENT_COUNT');
        assert.equal(replay(w, observer).status, 'FAIL');
        assert.equal(replay(w, () => clean).status, 'PASS');
        summary.targeted++;
        summary.replays += 2;
      }
    }
  }
  assert.equal(summary.targeted, 114);
  assert.equal(summary.fullInputMisses, 52);
}

function domainAndStability() {
  current = {stage: 'domain checked during reduction'};
  const source = Buffer.from('[paddingXYtail]unfinished');
  const domain = b => b[0] === 91 && b.at(-1) === 93;
  const observe = (b, cuts) => {
    assert.ok(domain(b), 'Out-of-domain reduction reached observer');
    return {...clean, code: cuts.some(k => b[k-1] === 88 && b[k] === 89) ? 'LOST' : 'OK'};
  };
  const r = checkPrefixes(source, observe, {domain, seed, limit: 16, shrink: 512});
  assert.equal(r.status, 'FAIL');
  assert.equal(r.eligible, 1);
  assert.equal(r.finding.original, encode(Buffer.from('[paddingXYtail]')));
  assert.equal(r.finding.bytes, encode(Buffer.from('[XY]')));
  assert.equal(replay(r.finding, observe, domain).status, 'FAIL');
  summary.replays++;
  summary.domainReduction = true;
  for (const split of [false, true]) {
    current = {stage: 'flaky observation', split};
    let calls = 0;
    const unstable = checkPrefixes(input(8), (b, cuts) => {
      assert.equal(b.length, 8, 'Later prefix visited after an unstable observation');
      return {...clean, value: (!!cuts.length === split) ? String(++calls) : ''};
    }, {seed, limit: 7, shrink: 0});
    assert.equal(unstable.status, 'UNSTABLE');
    assert.equal(unstable.checked, split ? 1 : 0);
    assert.equal(unstable.exhaustive, false);
    assert.equal(unstable.finding?.difference ?? null, null);
    summary.unstable++;
  }
}

function invalid() {
  const bad = [
    {limit: 0}, {limit: 8193}, {limit: 1.5}, {shrink: -1}, {shrink: 4097},
    {seed: 2147483648}, {seed: -2147483649}, {pairwise: 1}, {jsonMode: true},
    {domain: 'no'}, {domain: () => false}, {domain: () => 1},
  ];
  for (const [n, options] of [[0, {}], [1, {}], [4097, {}], ...bad.map(x => [6, x])]) {
    current = {stage: 'invalid input', n, keys: Object.keys(options)};
    let calls = 0;
    assert.throws(() => checkPrefixes(input(n), () => { calls++; return clean; }, options));
    assert.equal(calls, 0);
    summary.invalidRejected++;
  }
}

let result;
try {
  accounting();
  targeted();
  domainAndStability();
  invalid();
  result = {status: 'PASS', ...summary};
} catch (error) {
  result = {status: 'FAIL', ...summary, current, message: error.message.slice(0, 512)};
  process.exitCode = 1;
}
writeFileSync(join(out, 'prefix-oracle.json'), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify(result));
