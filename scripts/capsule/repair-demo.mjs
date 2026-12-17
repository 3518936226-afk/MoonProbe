// Run each compiled MoonBit consumer. Only the first one creates the witness.
// Nothing is read from previously recorded results or written to disk.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath, pathToFileURL} from 'node:url';

function consumer(label, witness) {
  const file = fileURLToPath(new URL('./compiled/repair-'+label+'.cjs', import.meta.url));
  const env = {NODE_DISABLE_COMPILE_CACHE:'1'};
  if (witness) env.MOONPROBE_REFERENCE_WITNESS = JSON.stringify(witness);
  const p = spawnSync(process.execPath, [file], {env, encoding:'utf8', timeout:30000, windowsHide:true});
  assert.ifError(p.error);
  assert.equal(p.status, 0, 'RepairStream '+label+' 执行失败');
  return JSON.parse(p.stdout);
}

export function runRepairDemo() {
  const before = consumer('before');
  const witness = before.comparison;
  assert.equal(witness.format, 2);
  assert.equal(witness.reference, 'overlapping-drafts/1');
  assert.equal(witness.status, 'FAIL');
  assert.equal(witness.budgetHit, false);
  assert.ok(witness.attempts > 0);
  assert.deepEqual(witness.cuts, []);
  assert.deepEqual(witness.difference, {
    kind:'CODE', event:-1, control:'STABLE', observed:'PENDING', expectedItem:null, actualItem:null,
  });
  const input = Buffer.from(witness.original, 'base64');
  const reduced = Buffer.from(witness.bytes, 'base64');
  assert.ok(reduced.length > 0 && reduced.length < input.length);
  assert.deepEqual(witness.originalCuts, Array.from({length:input.length-1}, (_, i)=>i+1));
  const rows = {before, fixed:consumer('fixed', witness), current:consumer('current', witness)};
  const replay = {}, offsets = {};
  for (const [label, row] of Object.entries(rows)) {
    const {check, comparison, verification, checkpoints} = row;
    const old = label === 'before';
    const expected = old ? 'FAIL' : 'PASS';
    const hit = old ? witness.difference : null;
    assert.equal(check.status, 'PASS');
    assert.equal(check.checked, 128);
    assert.equal(check.pairwiseComplete, true);
    assert.equal(check.original, witness.original);
    assert.equal(comparison.reference, witness.reference);
    assert.equal(comparison.original, witness.original);
    assert.deepEqual(comparison.originalCuts, witness.originalCuts);
    assert.equal(comparison.status, expected);
    assert.deepEqual(comparison.difference, hit);
    assert.deepEqual(verification, {
      status:expected, expected:witness.difference, original:hit, reduced:hit,
    });
    assert.deepEqual(checkpoints.map(p=>p.bytes), [input.length, reduced.length]);
    for (const p of checkpoints) {
      assert.equal(p.expected, witness.difference.control);
      assert.equal(p.expectedOffset, String(p.bytes));
      assert.equal(p.whole, old ? witness.difference.observed : p.expected);
      assert.equal(p.offset, old ? '0' : p.expectedOffset);
      assert.equal(p.singleCuts, p.bytes-1);
      assert.equal(p.doubleCuts, (p.bytes-1)*(p.bytes-2)/2);
    }
    replay[label] = verification.status;
    offsets[label] = checkpoints.map(p=>Number(p.offset));
  }
  const tail = bytes => bytes.toString('utf8').split('\n').at(-1);
  return {
    partition:before.check.status, checked:before.check.checked, reference:witness.status,
    originalBytes:input.length, reducedBytes:reduced.length,
    originalCuts:witness.originalCuts.length, cuts:witness.cuts, attempts:witness.attempts,
    originalObject:tail(input), reducedObject:tail(reduced),
    observed:witness.difference.observed, expected:witness.difference.control, offsets, replay,
    fixed:rows.fixed.comparison.status, current:rows.current.comparison.status,
  };
}

export function printRepairDemo(r) {
  console.log('\n四、整段和分片结果一致，为什么界面还在等');
  console.log('    修复前      普通分片检查 '+r.partition+'（'+r.checked+' 个计划），独立参考 '+r.reference);
  console.log('    完整正文    预期 '+r.expected+'，整段和分片都报告 '+r.observed+'，偏移 '+r.offsets.before[0]);
  console.log('    缩减反例    '+r.originalBytes+' → '+r.reducedBytes+' 字节，切点 '+r.originalCuts+' → '+r.cuts.length);
  console.log('    保留草稿    正文从 '+r.originalObject+' 缩至 '+r.reducedObject);
  console.log('    双重回放    修复前 '+r.replay.before+'，修复提交 '+r.replay.fixed+'，固定版 0.5.0 '+r.replay.current);
  console.log('    修复后      原例和缩减例的闭合偏移分别为 '+r.offsets.fixed.join('、')+'。三版最终 JSON 均正确。');
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const report = runRepairDemo();
  if (process.argv[2] === '--json') console.log(JSON.stringify(report));
  else printRepairDemo(report);
}
