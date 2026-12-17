// External schedule audit. Observe actual calls, including whole-input controls.
import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { check } from './stream-probe.mjs';

const out = process.argv[2];
if (!out || process.argv.length !== 3) throw new Error('node scripts/pairwise-oracle.mjs OUTPUT_DIRECTORY');
mkdirSync(out, {recursive: true});
const seed = 20261213;
const budget = 16;
const clean = {code: 'OK', value: '', events: []};
const options = (pairwise, limit, key) =>
  ({limit, seed: key, shrink: 0, ...(pairwise === undefined ? {} : {pairwise})});
const summary = {
  node: process.version, seed, budget, control: 'Unsplit input supplies 00 for every pair',
  exhaustive: {minBytes: 2, maxBytes: 14, nonemptyPlansPerMode: 0},
  comparisons: [], extraSeeds: [], onePlanChecks: 0, repeatedSchedules: 0,
};
let current;

function trace(n, mode, limit = budget, key = seed) {
  current = {stage: 'trace', bytes: n, pairwise: mode ?? 'default', limit, seed: key};
  const visits = new Map();
  const plans = [];
  const result = check(Buffer.alloc(n), (data, cuts) => {
    assert.equal(data.length, n);
    let previous = 0;
    for (const k of cuts) {
      assert.ok(Number.isInteger(k) && previous < k && k < n);
      previous = k;
    }
    const id = cuts.join(',');
    if (cuts.length && !visits.has(id)) plans.push(cuts.slice());
    visits.set(id, (visits.get(id) ?? 0) + 1);
    return clean;
  }, options(mode, limit, key));
  assert.equal(result.status, 'PASS');
  assert.equal(result.seed, key);
  const total = n <= 14 ? 2 ** (n - 1) - 1 : Infinity;
  assert.equal(result.checked, Math.min(total, limit));
  assert.equal(result.exhaustive, result.checked === total);
  assert.equal(visits.get(''), 2, 'Expected two whole-input observations');
  assert.equal(plans.length, result.checked, 'Duplicate plan in search budget');
  for (const count of visits.values()) assert.equal(count, 2);
  assert.equal(result.singles, plans.filter(cuts => cuts.length === 1).length);
  assert.equal(result.covered, new Set(plans.flat()).size);
  return plans;
}

function exhaustive() {
  for (let n = 2; n <= 14; n++) {
    const total = 2 ** (n - 1) - 1;
    for (const mode of [undefined, true]) {
      const plans = trace(n, mode, 8192);
      const seen = new Set(plans.map(cuts => cuts.reduce((mask, k) => mask | (1 << (k - 1)), 0)));
      for (let mask = 1; mask <= total; mask++) assert.ok(seen.delete(mask), 'Missing partition ' + mask);
      assert.equal(seen.size, 0);
    }
    summary.exhaustive.nonemptyPlansPerMode += total;
  }
  assert.equal(summary.exhaustive.nonemptyPlansPerMode, 16369);
}

// Bit i of a column says whether the i-th nonempty plan cuts at that offset.
// One 16-bit word per boundary. We never materialize a matrix of position pairs.
function coverage(n, plans) {
  assert.ok(plans.length <= 16);
  const columns = new Uint16Array(n);
  let chunks = 0;
  for (const [i, cuts] of plans.entries()) {
    chunks += cuts.length + 1;
    for (const cut of cuts) columns[cut] |= 1 << i;
  }
  let both = 0, leftOnly = 0, rightOnly = 0, complete = 0;
  let missing = null;
  for (let a = 1; a < n; a++) {
    for (let b = a + 1; b < n; b++) {
      const x = columns[a], y = columns[b];
      const together = x & y, first = x & ~y, second = y & ~x;
      if (together) both++;
      if (first) leftOnly++;
      if (second) rightOnly++;
      if (together && first && second) complete++;
      else if (!missing) missing = {a, b, '01': !!second, '10': !!first, '11': !!together};
    }
  }
  return {
    plans: plans.length, singles: plans.filter(p => p.length === 1).length,
    chunks, pairs: (n - 1) * (n - 2) / 2, complete, both, leftOnly, rightOnly, missing,
  };
}

// Exercise both positive and negative controls through the public checker.
// Every ordered pair is one "cut here, but not there" failure. Each singleton
// is a failure that needs exactly that one cut and no other cuts anywhere.
function controls(n, mode, expected) {
  const input = Buffer.alloc(n);
  const config = options(mode, budget, seed);
  let directed = 0, singleton = 0;
  function detects(bad) {
    const r = check(input, (_, cuts) => bad(cuts) ? {...clean, code: 'SYNTHETIC'} : clean, config);
    assert.ok(['FAIL', 'PASS'].includes(r.status));
    if (r.status === 'FAIL') {
      assert.equal(r.difference.observed, 'SYNTHETIC');
      assert.ok(bad(r.originalCuts));
      return 1;
    }
    return 0;
  }
  for (let i = 1; i < n; i++) {
    current = {stage: 'exact singleton', bytes: n, mode: mode ?? 'default', i};
    singleton += detects(cuts => cuts.length === 1 && cuts[0] === i);
    for (let j = 1; j < n; j++) {
      if (i === j) continue;
      current = {stage: 'directed pair', bytes: n, mode: mode ?? 'default', i, j};
      directed += detects(cuts => cuts.includes(i) && !cuts.includes(j));
    }
  }
  assert.equal(directed, expected.leftOnly + expected.rightOnly);
  assert.equal(singleton, expected.singles);
  return {directed, singleton};
}

function run() {
  exhaustive();
  for (const n of [2, 3, 4, 5, 8, 14, 15, 16, 17, 18, 31, 32, 33, 64, 128, 256, 512, 1024, 2048, 4095, 4096]) {
    const baseline = trace(n, undefined);
    assert.deepEqual(trace(n, false), baseline, 'Explicit false changed the default schedule');
    const pairwise = trace(n, true);
    const row = {bytes: n, baseline: coverage(n, baseline), pairwise: coverage(n, pairwise)};
    summary.comparisons.push(row);
    trace(n, true, 1);
    summary.onePlanChecks++;
    if (n === 32) {
      summary.synthetic = {
        bytes: n, directedTotal: (n - 1) * (n - 2), singletonTotal: n - 1,
        baseline: controls(n, undefined, row.baseline), pairwise: controls(n, true, row.pairwise),
      };
    }
  }
  const distinct = new Set();
  for (const key of [0, -1, 2147483647, -2147483648]) {
    const first = trace(4096, true, budget, key);
    const repeat = trace(4096, true, budget, key);
    assert.deepEqual(first, repeat);
    summary.repeatedSchedules++;
    distinct.add(JSON.stringify(first));
    summary.extraSeeds.push({seed: key, ...coverage(4096, first)});
  }
  assert.ok(distinct.size > 1, 'Seed did not vary the search order');
  for (const row of summary.comparisons) {
    current = {stage: 'four states', bytes: row.bytes, seed, missing: row.pairwise.missing};
    assert.equal(row.pairwise.complete, row.pairwise.pairs, 'Incomplete cut-pair coverage');
  }
  for (const row of summary.extraSeeds) {
    current = {stage: 'four states', bytes: 4096, seed: row.seed, missing: row.missing};
    assert.equal(row.complete, row.pairs);
  }
  assert.equal(summary.synthetic.pairwise.directed, summary.synthetic.directedTotal);
  assert.ok(summary.synthetic.pairwise.singleton < summary.synthetic.baseline.singleton,
    'Expected a tradeoff on exact singleton faults within 16 plans');
}

let result;
try {
  run();
  result = {status: 'PASS', ...summary};
} catch (error) {
  result = {status: 'FAIL', ...summary, current, message: error.message.slice(0, 512)};
  process.exitCode = 1;
}
writeFileSync(join(out, 'pairwise-oracle.json'), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify(result));
