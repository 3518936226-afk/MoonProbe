// Compare the public textChunks bridge with a persistent WHATWG TextDecoder.
// A malformed payload must be rejected; the batch API exposes no error offset.
import assert from 'node:assert/strict';
import { isUtf8 } from 'node:buffer';
import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const out = process.argv[2];
if (process.argv.length !== 3 || !out) throw new Error('Usage: node scripts/utf8-oracle.mjs <outdir>');
mkdirSync(out, { recursive: true });

const seed = 20261213;
let state = seed;
function random(n) {
  state ^= state << 13;
  state ^= state >>> 17;
  state ^= state << 5;
  return (state >>> 0) % n;
}
const options = { fatal: true, ignoreBOM: true };
const summary = {
  node: process.version, seed, generator: 'xorshift32', reference: 'TextDecoder', options,
  cases: 0, valid: 0, invalid: 0, badCuts: 0, chunksCompared: 0, emptyDeltas: 0,
  oracleRejectedOnFlush: 0, groups: {},
};
let textChunks, current = { test: 'load public interface' };
const records = [];
const allCuts = b => Array.from({length: Math.max(0, b.length - 1)}, (_, i) => i + 1);
const randomCuts = b => allCuts(b).filter(() => random(3) === 0);

function decode(data, cuts, config = options) {
  const decoder = new TextDecoder('utf-8', config);
  let start = 0;
  const parts = [];
  for (const end of [...cuts, data.length]) {
    parts.push(decoder.decode(data.subarray(start, end), {stream: true}));
    start = end;
  }
  // Explicit flush is essential: the last chunk may end inside a character.
  const rest = decoder.decode();
  assert.equal(rest, '', 'Unexpected delayed output after the last UTF-8 scalar');
  return parts;
}

// Check the decoder itself against known scalars. Assign each scalar to the
// physical chunk containing its final byte, retaining even zero-length deltas.
function byScalar(text, cuts) {
  const result = Array(cuts.length + 1).fill('');
  let byte = 0, chunk = 0;
  for (const scalar of text) {
    byte += Buffer.byteLength(scalar);
    while (chunk < cuts.length && byte > cuts[chunk]) chunk++;
    result[chunk] += scalar;
  }
  return result;
}

function sample(group, data, cuts, known = undefined) {
  current = { group, index: records.length, hex: data.toString('hex'), cuts: [...cuts] };
  const valid = isUtf8(data);
  if (known !== undefined) assert.equal(valid, known !== null, 'Unexpected fixture validity');
  let expected;
  try {
    expected = decode(data, cuts);
  } catch (error) {
    if (!(error instanceof TypeError) || error.code !== 'ERR_ENCODING_INVALID_ENCODED_DATA') throw error;
    expected = 'RangeError'; // translate only the documented fatal decoding error
  }
  current.expected = expected;
  assert.equal(Array.isArray(expected), valid, 'Streaming reference disagrees with whole-buffer validity');
  if (valid) {
    assert.deepEqual(expected, byScalar(known ?? data.toString('utf8'), cuts));
    assert.equal(Buffer.from(expected.join('')).toString('hex'), current.hex, 'Decoder altered UTF-8');
  }
  let actual, rejected = false;
  try {
    actual = textChunks(data, cuts);
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    rejected = true;
    actual = 'RangeError';
  }
  current.actual = actual;
  assert.equal(rejected, !valid);
  assert.deepEqual(actual, expected);
  assert.equal(data.toString('hex'), current.hex);
  assert.deepEqual(cuts, current.cuts);
  summary.groups[group] = (summary.groups[group] ?? 0) + 1;
  summary.cases++;
  if (valid) {
    summary.valid++;
    summary.chunksCompared += actual.length;
    summary.emptyDeltas += actual.filter(s => s === '').length;
  } else summary.invalid++;
  records.push(current);
}

function everySplit(group, data, known) {
  const interior = allCuts(data);
  assert.ok(interior.length <= 10);
  for (let mask = 0; mask < 2 ** interior.length; mask++) {
    sample(group, data, interior.filter(i => mask & (1 << (i - 1))), known);
  }
}

function boundaries() {
  // https://datatracker.ietf.org/doc/html/rfc3629#section-4
  const legal = [
    ['00', 0], ['7f', 0x7f], ['c280', 0x80], ['dfbf', 0x7ff],
    ['e0a080', 0x800], ['e0bfbf', 0xfff], ['e18080', 0x1000], ['ecbfbf', 0xcfff],
    ['ed8080', 0xd000], ['ed9fbf', 0xd7ff], ['ee8080', 0xe000], ['efbfbd', 0xfffd],
    ['efbfbf', 0xffff], ['f0908080', 0x10000], ['f0bfbfbf', 0x3ffff],
    ['f1808080', 0x40000], ['f3bfbfbf', 0xfffff], ['f4808080', 0x100000],
    ['f48fbfbf', 0x10ffff],
  ];
  everySplit('empty', Buffer.alloc(0), '');
  for (const [hex, point] of legal) {
    everySplit('rfcValid', Buffer.from(hex, 'hex'), String.fromCodePoint(point));
  }
  for (const hex of [
    '80', 'bf', 'c080', 'c1bf', 'c27f', 'dfc0', 'e09fbf', 'eda080', 'edbfbf',
    'eda080edb080', 'f08fbfbf', 'f4908080', 'f5808080', 'f888808080', 'fc8480808080',
    'fe', 'ff', 'e228a1', 'f0904180', 'f0908041', '41c28080808080',
  ]) everySplit('rfcInvalid', Buffer.from(hex, 'hex'), null);
  for (const hex of ['c2', 'e0', 'e0a0', 'efbb', 'f0', 'f090', 'f09080', '41f48fbf']) {
    const data = Buffer.from(hex, 'hex');
    everySplit('truncated', data, null);
    const d = new TextDecoder('utf-8', options);
    d.decode(data, {stream: true});
    assert.throws(() => d.decode(), TypeError);
    summary.oracleRejectedOnFlush++;
  }
}

function applications() {
  // https://github.com/nodejs/node/issues/67561. The default decoder on some
  // Node releases drops the embedded U+FEFF. Record that observation separately.
  const bytes = Buffer.from('e282acefbbbf', 'hex');
  const points = deltas => [...deltas.join('')].map(c => c.codePointAt(0).toString(16));
  summary.node67561 = {
    hex: bytes.toString('hex'), cuts: [2],
    default: points(decode(bytes, [2], {})),
    configured: points(decode(bytes, [2])),
  };
  assert.deepEqual(summary.node67561.configured, ['20ac', 'feff']);
  for (const text of ['\uFEFF', '\uFEFF\uFEFF', '¢\uFEFF', '€\uFEFF', '😀\uFEFF', 'X\uFEFFY']) {
    everySplit('bom', Buffer.from(text), text);
  }
  const messages = [
    '{"a":"\\u1234","escaped":"\\\\uD800"}',
    'data: {"content":"雪🌙","s":"\\uD83C\\uDF19"}\r\n\r\n',
    '\uFEFF{"a":"中"}\n{"b":"\\n\\""}\n',
    'e\u0301👩\u200d💻\u0000\uFFFD',
  ];
  for (const text of messages) {
    const data = Buffer.from(text);
    for (const cuts of [[], allCuts(data), randomCuts(data)]) sample('wire', data, cuts, text);
  }
  const longest = '🌙'.repeat(1024);
  sample('maximum', Buffer.from(longest), [1, 2, 3, 4, 1023, 4093, 4094, 4095], longest);
}

function generated() {
  function scalar() {
    const band = random(5);
    if (band === 0) return random(0x80);
    if (band === 1) return 0x80 + random(0x780);
    if (band === 2) return 0x800 + random(0xd000);
    if (band === 3) return 0xe000 + random(0x2000);
    return 0x10000 + random(0x100000);
  }
  const illegal = ['80', 'c080', 'ff', 'edbfbf', 'f4908080', 'e08080', 'f5808080'];
  for (let i = 0; i < 256; i++) {
    const text = String.fromCodePoint(...Array.from({length: 1 + random(12)}, scalar));
    const bytes = Buffer.from(text);
    sample('randomValid', bytes, randomCuts(bytes), text);
    const bad = Buffer.from(illegal[random(illegal.length)], 'hex');
    const broken = Buffer.concat([bytes, bad, Buffer.from('!')]);
    sample('randomInvalid', broken, randomCuts(broken), null);
    const arbitrary = Buffer.from(Array.from({length: 1 + random(14)}, () => random(256)));
    sample('randomBytes', arbitrary, randomCuts(arbitrary));
  }
}

function invalidOffsets() {
  for (const cuts of [[0], [4], [-1], [2,1], [2,2], [1,3,2], [1,2,3,4], [1.5]]) {
    current = { group: 'invalidOffsets', hex: '61626364', cuts, expected: 'RangeError' };
    assert.throws(() => textChunks(Buffer.from('abcd'), cuts), RangeError);
    current.actual = 'RangeError';
    records.push(current);
    summary.badCuts++;
  }
}

try {
  ({textChunks} = await import('./stream-probe.mjs'));
  assert.equal(typeof textChunks, 'function');
  boundaries();
  applications();
  generated();
  invalidOffsets();
  assert.equal(summary.valid + summary.invalid, summary.cases);
  assert.equal(summary.cases + summary.badCuts, records.length);
  assert.equal(summary.groups.randomValid, 256);
  assert.equal(summary.groups.randomInvalid, 256);
  assert.equal(summary.groups.randomBytes, 256);
  assert.equal(summary.badCuts, 8);
  summary.status = 'PASS';
  summary.recordsSha256 = createHash('sha256').update(JSON.stringify(records)).digest('hex');
  const head = JSON.stringify(summary, null, 2).slice(0, -2);
  writeFileSync(join(out, 'utf8.json'), head + ',\n  "records": [\n' +
    records.map(r => '    ' + JSON.stringify(r)).join(',\n') + '\n  ]\n}\n');
  console.log(JSON.stringify(summary));
} catch (error) {
  writeFileSync(join(out, 'utf8-failure.json'), JSON.stringify({
    status: 'FAIL', seed, state, case: current, progress: summary,
    expected: current.expected ?? error.expected ?? 'oracle agreement',
    actual: current.actual ?? error.actual ?? error.message,
    message: error.message, stack: error.stack,
  }, null, 2) + '\n');
  console.error(error);
  process.exitCode = 1;
}
