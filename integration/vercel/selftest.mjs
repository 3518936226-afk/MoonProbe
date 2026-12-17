import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { makeRunner } from './runner.mjs';
import { sourceInfo, verify } from './sources.mjs';

if (process.argv.length !== 3) throw new Error('Usage: node selftest.mjs <cache-dir>');
const workdir = process.argv[2];
const before = makeRunner('before', workdir);
const after = makeRunner('after', workdir);
const document = Buffer.from('{"a":"\\u1234"}', 'utf8');
const base64 = document.toString('base64');
const expectedFailure = { code: 'INVALID_PREVIEW', detail: 'Invalid repaired JSON at byte 10' };
const expectedSuccess = { code: 'OK', detail: 'Parsed all 2 repaired prefixes' };
assert.equal(base64, 'eyJhIjoiXHUxMjM0In0=');
assert.deepEqual(before(document, [10]), expectedFailure);
assert.deepEqual(after(document, [10]), expectedSuccess);

// Enumerate every partition independently of MoonProbe. A split just after
// the 'u' or after one to three hex digits must distinguish the revisions.
let invalidBefore = 0;
let invalidAfter = 0;
const partitions = 2 ** (document.length - 1);
for (let mask = 0; mask < partitions; mask++) {
  const cuts = [];
  for (let byte = 1; byte < document.length; byte++) {
    if (mask & (1 << (byte - 1))) cuts.push(byte);
  }
  const first = cuts.find(cut => cut >= 8 && cut <= 11);
  const oldResult = before(document, cuts);
  const newResult = after(document, cuts);
  assert.equal(oldResult.code, first === undefined ? 'OK' : 'INVALID_PREVIEW');
  if (first !== undefined) {
    assert.equal(oldResult.detail, 'Invalid repaired JSON at byte ' + first);
    invalidBefore++;
  }
  if (newResult.code === 'INVALID_PREVIEW') invalidAfter++;
  assert.equal(newResult.code, 'OK');
}
assert.equal(partitions, 8192);
assert.equal(invalidBefore, 7680);
assert.equal(invalidAfter, 0);

// Split inside multi-byte UTF-8 and immediately before escaped ASCII.
// An escaped backslash followed by 'u' is ordinary text.
for (const run of [before, after]) {
  for (const text of ['{"a":"中😀"}', '{"a":"\\\\u1234"}']) {
    const bytes = new TextEncoder().encode(text);
    assert.equal(run(bytes, Array.from({ length: bytes.length - 1 }, (_, i) => i + 1)).code, 'OK');
  }
  for (const cuts of [[0], [14], [10, 10], [10, 9], [10, 15], [1.25], [NaN]]) {
    assert.throws(() => run(document, cuts), RangeError);
  }
  for (const bytes of [Buffer.from('{"a":"\\u'), Uint8Array.of(34, 255, 34)]) {
    assert.throws(() => run(bytes, []), /complete UTF-8 JSON/);
  }
}
assert.throws(() => makeRunner('unreviewed', workdir), /Version/);
const pin = sourceInfo('after', workdir);
assert.throws(() => verify(pin, new Uint8Array(pin.length)), /digest/);

const script = fileURLToPath(new URL('./runner.mjs', import.meta.url));
function invoke(version, input, cuts, expected) {
  const result = spawnSync(process.execPath, [script, version, workdir, input, cuts], {
    timeout: 10_000, encoding: 'utf8', windowsHide: true,
  });
  assert.ifError(result.error);
  assert.equal(result.status, expected === undefined ? 2 : 0, result.stderr);
  if (expected === undefined) {
    assert.equal(result.stdout, '');
    assert.ok(result.stderr.trim().length > 0);
  } else {
    assert.equal(result.stdout.trim().split(/\r?\n/).length, 1);
    assert.deepEqual(JSON.parse(result.stdout), expected);
  }
}
invoke('before', base64, '10', expectedFailure);
invoke('after', base64, '10', expectedSuccess);
invoke('before', base64, '10,11', expectedFailure);
invoke('before', base64, '-', { code: 'OK', detail: 'Parsed complete document' });
invoke('before', base64, '10,10');
invoke('after', base64 + '!', '-');
invoke('other', base64, '10');

console.log(JSON.stringify({
  node: process.version,
  base64,
  cuts: [10],
  before: before(document, [10]),
  after: after(document, [10]),
  partitions,
  invalidBefore,
  invalidAfter,
}));
