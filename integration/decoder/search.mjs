// Fixed-budget search for the Node.js #67561 regression, with a position control.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { check } from '../../scripts/stream-probe.mjs';

const out = process.argv[2];
if (!out || process.argv.length !== 3) throw new Error('node integration/decoder/search.mjs OUTPUT_DIRECTORY');
const lengths = [16, 64, 256, 1024, 4096];
const limit = 16, shrink = 0, seeds = 32;
const marker = Buffer.from('e282acefbbbf', 'hex');
const hash = input => createHash('sha256').update(input).digest('hex');
const summary = {
  status: 'PASS', node: process.version, upstream: 'https://github.com/nodejs/node/issues/67561',
  limit, shrink, seeds, seedRange: [0, seeds - 1], rows: [],
};
const trials = [];
let current;

function decode(bytes, cuts) {
  const decoder = new TextDecoder();
  let start = 0, text = '';
  for (const end of cuts) {
    text += decoder.decode(bytes.subarray(start, end), {stream: true});
    start = end;
  }
  return text + decoder.decode(bytes.subarray(start), {stream: true}) + decoder.decode();
}

function fixture(n, offset) {
  const bytes = Buffer.alloc(n, 0x78);
  marker.copy(bytes, offset);
  const expected = 'x'.repeat(offset) + '\u20ac\ufeff' + 'x'.repeat(n - marker.length - offset);
  const dropped = expected.replace('\ufeff', '');
  // Keep these known cuts outside the search. A leading ASCII byte moves
  // the same cut relative to U+20AC from offset 2 to offset 3.
  assert.equal(new TextDecoder().decode(bytes), expected);
  assert.equal(decode(bytes, []), expected);
  assert.equal(decode(bytes, [2]), offset ? expected : dropped);
  if (offset) assert.equal(decode(bytes, [3]), expected);
  return {bytes, expected, dropped, offset};
}

function trial({bytes, expected, dropped, offset}, mode, seed) {
  current = {bytes: bytes.length, offset, mode, seed};
  const calls = [];
  let first = null;
  function observe(data, cuts) {
    const value = decode(data, cuts);
    calls.push(cuts.length + 1);
    if (value !== expected && first === null) {
      assert.equal(offset, 0, 'Unexpected mismatch on ASCII-prefixed input');
      assert.equal(value, dropped, 'Unexpected difference beyond U+FEFF loss');
      first = {
        observerCall: calls.length, valueIndex: 1, missing: 'U+FEFF',
        cutCount: cuts.length, firstCut: cuts[0], cutsThroughMarker: cuts.filter(k => k <= marker.length),
        cutsSha256: hash(JSON.stringify(cuts)),
      };
    }
    return {code: 'OK', value, events: []};
  }
  const opts = {seed, limit, shrink};
  if (mode === 'pairwise') opts.pairwise = true;
  const r = check(bytes, observe, opts);
  assert.equal(r.pairwise, mode === 'pairwise');
  assert.equal(r.attempts, 0);
  assert.equal(r.status, first ? 'FAIL' : 'PASS');
  assert.ok(r.checked > 0 && r.checked <= limit);
  if (first) {
    first.plan = r.checked;
    assert.equal(first.observerCall, 2 * first.plan + 1);
    assert.equal(hash(JSON.stringify(r.originalCuts)), first.cutsSha256);
    assert.deepEqual(r.cuts, r.originalCuts);
    assert.equal(r.difference.kind, 'VALUE');
    assert.equal(r.difference.expectedItem, expected);
    assert.equal(r.difference.actualItem, dropped);
  } else {
    assert.equal(r.checked, limit);
    assert.equal(r.difference, null);
  }
  // Two controls and two observations per searched plan. A failure gets
  // one confirmation pair plus a full two-sample replay, even at shrink=0.
  const searchCalls = 2 + 2 * r.checked;
  const confirmations = calls.slice(searchCalls);
  assert.deepEqual(calls.slice(0, 2), [1, 1]);
  assert.deepEqual(confirmations, first ? [1, first.cutCount+1, 1, 1, first.cutCount+1, first.cutCount+1] : []);
  const sum = values => values.reduce((a, b) => a + b, 0);
  const chunks = sum(calls);
  return {
    seed, status: r.status, first, plans: r.checked, singles: r.singles,
    pairwiseComplete: r.pairwiseComplete, observerCalls: calls.length, chunks,
    confirmationCalls: confirmations.length, confirmationChunks: sum(confirmations),
    decodeCalls: chunks + calls.length,
  };
}

function compare(input) {
  const result = {};
  for (const mode of ['default', 'pairwise']) {
    const runs = Array.from({length: seeds}, (_, seed) => trial(input, mode, seed));
    const totals = {detected: runs.filter(row => row.first).length};
    for (const name of ['plans', 'observerCalls', 'chunks', 'confirmationCalls', 'confirmationChunks', 'decodeCalls']) {
      totals[name] = runs.reduce((s, row) => s + row[name], 0);
    }
    result[mode] = totals;
    trials.push({bytes: input.bytes.length, offset: input.offset, sha256: hash(input.bytes), mode, runs});
  }
  return result;
}

try {
  assert.equal(process.version, 'v24.20.0', 'Use the affected Node build for this experiment');
  for (const bytes of lengths) {
    current = {bytes, stage: 'controls'};
    const primary = fixture(bytes, 0), shifted = fixture(bytes, 1);
    summary.rows.push({bytes, ...compare(primary), prefixed: compare(shifted)});
  }
} catch (error) {
  Object.assign(summary, {status: 'FAIL', current, message: error.message.slice(0, 500)});
  process.exitCode = 1;
}
const method = {
  markerHex: marker.toString('hex'), fillHex: '78', markerOffsets: [0, 1],
  controls: 'Whole input retains U+FEFF. [2] loses it only at marker offset 0. Shifted [3] retains it.',
  unit: 'One trial per seed, stopping at first mismatch. Counts sum 32 trials per length, mode and offset.',
  plans: 'Nonempty schedules checked once each, excluding the unsplit control and confirmations.',
  observerCalls: 'All TextDecoder instances in check, including controls, duplicate samples and confirmations.',
  chunks: 'Nonempty decode calls across all observer invocations. decodeCalls also includes one flush per observer.',
  confirmation: 'Subset of totals. One confirmation pair and two replay pairs on a failure. Fixture guards excluded.',
  first: 'Plan and observer call are 1-based. Value index is 0-based. Hash is SHA-256 of JSON.stringify(cuts).',
  scope: 'Fixed deterministic seeds for this marker, placement, runtime and suffix. Counts are not general probabilities.',
};
mkdirSync(out, {recursive: true});
writeFileSync(join(out, 'node-search.json'), JSON.stringify({...summary, method, trials}, null, 2) + '\n');
console.log(JSON.stringify(summary));
