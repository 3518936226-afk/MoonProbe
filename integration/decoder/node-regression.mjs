// Reproduce https://github.com/nodejs/node/issues/67561 on the affected build.
// This integration intentionally uses Node's decoder, including its default options.
import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const pinned = 'v24.20.0';
const data = Buffer.from('e282acefbbbf', 'hex');
const expected = '\u20ac\ufeff';
const dropped = '\u20ac';
const points = text => [...text].map(c =>
  'U+' + c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0'));

const defaultDecoder = () => new TextDecoder();
const preserveDecoder = () => new TextDecoder('utf-8', {ignoreBOM: true});
function settings(create) {
  const {encoding, fatal, ignoreBOM} = create();
  return {encoding, fatal, ignoreBOM};
}

function observer(create) {
  return (bytes, cuts) => {
    const decoder = create();
    let value = '', start = 0;
    for (const end of [...cuts, bytes.length]) {
      value += decoder.decode(bytes.subarray(start, end), {stream: true});
      start = end;
    }
    value += decoder.decode();
    return { code: 'OK', value, events: [] };
  };
}
const ordinary = observer(defaultDecoder);
const preserve = observer(preserveDecoder);

// Independent bit-mask enumeration, including the one-block control. Report
// code points since a bare U+FEFF would be invisible in a terminal.
function distribution(bytes, defaultTruth, preserveTruth) {
  const rows = [];
  for (let mask = 0; mask < 2 ** (bytes.length - 1); mask++) {
    const cuts = [];
    for (let k = 1; k < bytes.length; k++) {
      if (mask & (1 << (k - 1))) cuts.push(k);
    }
    const a = ordinary(bytes, cuts).value;
    const b = preserve(bytes, cuts).value;
    rows.push({cuts, default: points(a), preserve: points(b)});
  }
  const failures = (key, truth) => rows.filter(row =>
    row[key].join(' ') !== points(truth).join(' ')).map(row => row.cuts);
  return {
    hex: bytes.toString('hex'), partitions: rows.length,
    defaultTruth: points(defaultTruth), preserveTruth: points(preserveTruth),
    defaultFailureCuts: failures('default', defaultTruth),
    preserveFailureCuts: failures('preserve', preserveTruth), rows,
  };
}

async function run() {
  assert.equal(process.version, pinned, 'This historical regression requires Node ' + pinned);
  const {check, replay} = await import('../../scripts/stream-probe.mjs');
  const defaults = settings(defaultDecoder);
  const configured = settings(preserveDecoder);
  assert.deepEqual(defaults, {encoding: 'utf-8', fatal: false, ignoreBOM: false});
  assert.deepEqual(configured, {...defaults, ignoreBOM: true});

  // A U+FEFF following U+20AC is data, never a leading stream signature.
  assert.equal(defaultDecoder().decode(data), expected);
  assert.equal(preserveDecoder().decode(data), expected);
  assert.equal(ordinary(data, [2]).value, dropped);
  assert.equal(preserve(data, [2]).value, expected);

  // The automatic search receives only the whole document, no failing plan.
  const options = {seed: 20261213, limit: 64, shrink: 128};
  const witness = JSON.parse(JSON.stringify(check(data, ordinary, options)));
  const difference = {
    kind: 'VALUE', event: -1, control: 'OK', observed: 'OK',
    expectedItem: expected, actualItem: dropped,
  };
  assert.equal(witness.status, 'FAIL');
  assert.equal(witness.bytes, data.toString('base64'));
  assert.deepEqual(witness.difference, difference);
  const defaultReplay = replay(witness, ordinary);
  const preserveReplay = replay(witness, preserve);
  assert.deepEqual(defaultReplay, {status: 'FAIL', difference});
  assert.deepEqual(preserveReplay, {status: 'PASS'});
  const comparison = check(data, preserve, options);
  assert.equal(comparison.status, 'PASS');
  assert.equal(comparison.exhaustive, true);
  assert.equal(comparison.checked, 31);

  const main = distribution(data, expected, expected);
  const issue = main.rows.find(r => r.cuts.length === 1 && r.cuts[0] === 2);
  const affected = [[1], [2], [1,2]];
  assert.equal(main.partitions, 32);
  assert.deepEqual(main.defaultFailureCuts, affected);
  assert.deepEqual(main.preserveFailureCuts, []);
  assert.ok(affected.some(plan => plan.join() === witness.cuts.join()));
  for (const row of main.rows) {
    const mismatch = affected.some(plan => plan.join() === row.cuts.join());
    assert.deepEqual(row.default, points(mismatch ? dropped : expected));
  }

  // ignoreBOM:true keeps a genuine leading signature as well. These are
  // different policies; neither is a replacement for the upstream patch.
  const leading = distribution(Buffer.from('efbbbf41', 'hex'), 'A', '\ufeffA');
  assert.deepEqual(leading.defaultFailureCuts, []);
  assert.deepEqual(leading.preserveFailureCuts, []);
  const double = distribution(Buffer.from('efbbbfefbbbf', 'hex'), '\ufeff', '\ufeff\ufeff');
  assert.deepEqual(double.defaultFailureCuts, affected);
  assert.deepEqual(double.preserveFailureCuts, []);
  assert.deepEqual(double.rows[2].default, []);
  return {
    status: 'PASS', upstream: 'https://github.com/nodejs/node/issues/67561',
    node: process.version, defaults, configured, issue,
    partitions: main.partitions, defaultFailures: main.defaultFailureCuts.length,
    preserveFailures: main.preserveFailureCuts.length,
    witness, defaultReplay, preserveReplay, comparison,
    embeddedBOM: main, leadingBOM: leading, doubleBOM: double,
  };
}

try {
  if (process.argv.length > 3) throw new Error('Expected at most one output directory');
  const report = await run();
  const dir = process.argv[2];
  if (dir) {
    mkdirSync(dir, {recursive: true});
    writeFileSync(join(dir, 'node-regression.json'), JSON.stringify(report, null, 2) + '\n');
  }
  console.log(JSON.stringify(report));
} catch (error) {
  console.error(error);
  process.exitCode = 1;
}
