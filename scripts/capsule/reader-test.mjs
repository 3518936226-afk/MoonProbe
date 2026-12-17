// Run with "node reader-test.mjs". Only the sibling adapter and Node are needed.
import assert from 'node:assert/strict';
import { domain, observe, fixed } from './reader.mjs';

// The expected text is written out by hand, including invisible U+FEFF.
const examples = [
  ['empty', '', ''],
  ['plain', '616263', 'abc'],
  ['signature only', 'efbbbf', ''],
  ['signature before A', 'efbbbf41', 'A'],
  ['A before mark', '41efbbbf', 'A\uFEFF'],
  ['space before mark', '20efbbbf', ' \uFEFF'],
  ['euro before mark', 'e282acefbbbf', '\u20AC\uFEFF'],
  ['two leading marks', 'efbbbfefbbbf', '\uFEFF'],
  ['three leading marks', 'efbbbfefbbbfefbbbf', '\uFEFF\uFEFF'],
  ['signature then text and mark', 'efbbbf41efbbbf', 'A\uFEFF'],
  ['astral prefix', 'f09f8c8defbbbf', '\u{1F30D}\uFEFF'],
  ['price line', 'e282acefbbbf31322e35300a', '\u20AC\uFEFF12.50\n'],
];

// At each interior boundary, either continue the block or end it here.
function* plans(length, at = 1, cuts = []) {
  if (at >= length) {
    yield cuts;
  } else {
    yield* plans(length, at + 1, cuts);
    yield* plans(length, at + 1, cuts.concat(at));
  }
}

let partitions = 0;
let observedFailures = 0;
const failures = new Map();
for (const [name, hex, text] of examples) {
  const bytes = Buffer.from(hex, 'hex');
  assert.equal(domain(bytes), true);
  const correct = {code: 'OK', value: text, events: [text]};
  assert.deepEqual(observe(bytes, []), correct, name);
  let count = 0;
  const mismatches = [];
  for (const cuts of plans(bytes.length)) {
    const actual = observe(bytes, cuts);
    assert.deepEqual(actual.events, [text], name);
    assert.equal(actual.code, actual.value === text ? 'OK' : 'DECODE_MISMATCH');
    if (actual.code !== 'OK') mismatches.push(cuts);
    assert.deepEqual(fixed(bytes, cuts), correct, name + ' at ' + cuts.join(','));
    count++;
  }
  assert.equal(count, 2 ** Math.max(0, bytes.length - 1));
  partitions += count;
  observedFailures += mismatches.length;
  failures.set(name, mismatches);
}

const fixture = Buffer.from('e282acefbbbf', 'hex');
const affected = process.version === 'v24.20.0';
const euroCuts = failures.get('euro before mark');
const doubleCuts = failures.get('two leading marks');
if (affected) {
  // The first chunk contains an incomplete scalar. An embedded mark must
  // not be mistaken for the signature, including when the first scalar is one.
  assert.deepEqual(euroCuts, [[2], [1], [1, 2]]);
  assert.deepEqual(doubleCuts, euroCuts);
  assert.equal(observe(fixture, [2]).value, '\u20AC');
  assert.equal(observe(Buffer.from('efbbbfefbbbf', 'hex'), [2]).value, '');
}
for (const name of ['A before mark', 'space before mark', 'signature before A'])
  assert.deepEqual(failures.get(name), []);

// Check deletion minimality within this particular six-byte witness.
// Other code points can produce shorter inputs, e.g. U+00A2 before a mark.
let validSubsequences = 0;
for (let mask = 0; mask < 2 ** fixture.length - 1; mask++) {
  const bytes = fixture.filter((_, i) => (mask & (1 << i)) !== 0);
  if (!domain(bytes)) continue;
  validSubsequences++;
  for (const cuts of plans(bytes.length))
    assert.equal(observe(bytes, cuts).code, 'OK');
}

assert.equal(validSubsequences, 8);

for (const invalid of ['80', 'e282', 'c080', 'eda080', 'f4908080']) {
  const bytes = Buffer.from(invalid, 'hex');
  assert.equal(domain(bytes), false);
  assert.throws(() => observe(bytes, []), RangeError);
  assert.throws(() => fixed(bytes, []), RangeError);
}
assert.equal(domain('text'), false);
assert.equal(domain(new Uint8Array(4096)), true);
assert.equal(domain(new Uint8Array(4097)), false);
for (const bad of [[0], [6], [3, 2], [1, 1], [1.5]])
  assert.throws(() => fixed(fixture, bad), RangeError);

console.log(JSON.stringify({
  status: 'PASS', node: process.version, cases: examples.length, partitions,
  observedFailures, fixedFailures: 0, euroCuts, doubleCuts, validSubsequences,
}));
