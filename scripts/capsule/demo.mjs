// The two MoonStream programs below really execute the MoonBit observer,
// scheduler and replay checks. No recorded result is used as their output.
import {readFileSync} from 'node:fs';
import {runRepairDemo,printRepairDemo} from './repair-demo.mjs';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';

const onlyJSON = process.argv[2] === '--json';
const url = name => new URL(name, import.meta.url);

function verifyFiles() {
  const info = JSON.parse(readFileSync(url('./manifest.json'),'utf8'));
  for (const [file,expected] of Object.entries(info.files)) {
    assert.match(file,/^[A-Za-z0-9_./-]+$/);
    assert.ok(!file.includes('..') && !file.startsWith('/'));
    const digest = createHash('sha256').update(readFileSync(url(file))).digest('hex');
    assert.equal(digest,expected,'File changed: '+file);
  }
  return Object.keys(info.files).length;
}

function consumer(name) {
  const r=spawnSync(process.execPath,[fileURLToPath(url('./compiled/'+name+'.cjs'))],
    {encoding:'utf8', timeout:30000,windowsHide:true});
  assert.ifError(r.error);
  assert.equal(r.status,0,r.stderr);
  return JSON.parse(r.stdout);
}

async function run() {
  const files = verifyFiles();
  const repair = runRepairDemo();
  const old = consumer('original');
  const local = consumer('candidate');
  assert.equal(old.verified.status,'FAIL');
  assert.equal(old.completeExhaustive,true);
  assert.deepEqual(old.witness.cuts,[2]);
  assert.equal(local.replay.status,'PASS');
  assert.deepEqual(local.replay.expected,old.witness.difference);
  assert.ok(local.all.exhaustive && local.all.checked === 502);
  const {check,verifyWitness,checkAsync,verifyWitnessAsync} = await import('./stream-probe.mjs');
  const {observe,domain,fixed} = await import('./reader.mjs');
  const bytes = readFileSync(url('./embedded.bin'));
  const amount = readFileSync(url('./amount.bin'));
  const issue = check(amount,observe,{domain,limit:64,shrink:512});
  const recovery = check(bytes,fixed,{domain,limit:64,shrink:128});
  assert.ok(recovery.exhaustive && recovery.status === 'PASS');
  const decoder = {runtime:process.version,detected:issue.status,checked:issue.checked,
    cuts:issue.cuts, originalBytes:amount.length, reducedBytes:Buffer.from(issue.bytes,'base64').length, fixed:recovery.status,fixedPlansWithControl:recovery.checked+1};
  if (issue.status==='FAIL') {
    const raw=JSON.stringify(issue);
    assert.equal(verifyWitness(raw,observe,domain).status,'FAIL');
    assert.equal(verifyWitness(raw,fixed,domain).status,'PASS');
  }
  // A newer runtime can legitimately stop exhibiting the historical symptom.
  if (process.version==='v24.20.0') assert.equal(issue.status,'FAIL');
  assert.ok(['FAIL','PASS'].includes(issue.status));
  // Use a new ReadableStream per observation. A valid report describes
  // bytes and cuts only, so both callback styles can consume the same file.
  const web = await import('./web-reader.mjs');
  const scan = await checkAsync(amount,web.observe,{domain:web.domain,limit:64,shrink:512});
  assert.ok(['FAIL','PASS'].includes(scan.status));
  const control = await checkAsync(bytes,web.fixed,{domain:web.domain,limit:64});
  assert.ok(control.exhaustive && control.status==='PASS' && control.checked===31);
  const webStreams = {
    detected:scan.status, checked:scan.checked, cuts:scan.cuts, originalBytes:amount.length,
    reducedBytes:Buffer.from(scan.bytes,'base64').length, fixed:control.status,
    fixedPlansWithControl:control.checked+1,
    replay:null, restored:null, asyncToSync:null, syncToAsync:null,
  };
  if (scan.status==='FAIL') {
    const raw=JSON.stringify(scan);
    const reduced=Buffer.from(scan.bytes,'base64');
    const actual=await web.observe(reduced,scan.cuts);
    const corrected=await web.fixed(reduced,scan.cuts);
    assert.equal(actual.code,'DECODE_MISMATCH');
    assert.equal(corrected.value,actual.events[0]);
    const points = text => Array.from(text, code =>
      'U+' + code.codePointAt(0).toString(16).toUpperCase().padStart(4,'0'));
    webStreams.observedPoints=points(actual.value);
    webStreams.restoredPoints=points(corrected.value);
    const before = await verifyWitnessAsync(raw,web.observe,{domain:web.domain});
    const after = await verifyWitnessAsync(raw,web.fixed,{domain:web.domain});
    assert.deepEqual(before.original,scan.difference);
    assert.deepEqual(before.reduced,scan.difference);
    assert.equal(after.status,'PASS');
    webStreams.replay=before.status;
    webStreams.restored=after.status;
    webStreams.asyncToSync=verifyWitness(raw,observe,domain).status;
    assert.equal(verifyWitness(raw,fixed,domain).status,'PASS');
  }
  if (issue.status==='FAIL') {
    const raw=JSON.stringify(issue);
    webStreams.syncToAsync=(await verifyWitnessAsync(raw,web.observe,{domain:web.domain})).status;
    assert.equal((await verifyWitnessAsync(raw,web.fixed,{domain:web.domain})).status,'PASS');
  }
  if (process.version==='v24.20.0') {
    assert.deepEqual(scan,issue);
    assert.equal(webStreams.asyncToSync,'FAIL');
    assert.equal(webStreams.syncToAsync,'FAIL');
  }
  return {status:'PASS',files,repair,source:old.scan.sourceBytes,
    completed:old.completeNonempty+1,checked:old.scan.checked,
    hex:Buffer.from(old.witness.bytes,'base64').toString('hex'),
    cuts:old.witness.cuts, original:old.verified.status,
    localCandidate:local.replay.status, prefixPlans:local.all.checked,
    upstreamPatch:false,decoder,webStreams};
}

try {
  const r = await run();
  if (onlyJSON) console.log(JSON.stringify(r));
  else {
    console.log('MoonProbe  |  离线试用  |  '+r.files+' 个文件通过校验\n');
    console.log('一、提前结束时，为什么相同的字节会显示不同内容');
    console.log('    完整文档    '+r.source+' 字节，全部 '+r.completed+' 种分片通过');
    console.log('    允许截断    第 '+r.checked+' 个计划发现预览差异');
    console.log('    保留字节    '+r.hex.toUpperCase().match(/../g).join(' ')+'，仅在第 '+r.cuts[0]+' 个字节后切开');
    console.log('    原始实现    '+r.original+'，一边没有内容，另一边显示 a');
    console.log('    本地候选    '+r.localCandidate+'，全部 '+r.prefixPlans+' 个非空前缀计划通过');
    console.log('    该候选修复只在本地实验，尚未经上游确认。\n');
    console.log('二、当前 Node.js 对正文中 U+FEFF 的处理');
    console.log('    运行时      '+r.decoder.runtime);
    if (r.decoder.detected==='FAIL')
      console.log('    默认配置    已复现字符丢失，'+r.decoder.originalBytes+' 字节缩至 '+r.decoder.reducedBytes+' 字节，切点 ['+r.decoder.cuts+']');
    else console.log('    默认配置    当前运行时未复现历史行为');
    console.log('    对照配置    '+r.decoder.fixed+'，全部 '+r.decoder.fixedPlansWithControl+' 种分片通过');
    const web = r.webStreams;
    console.log('\n三、异步读取同一笔金额，跨接口回放证据');
    if (web.detected==='FAIL') {
      console.log('    Web Streams  已复现字符丢失，'+web.originalBytes+' 字节缩至 '+web.reducedBytes+' 字节，切点 ['+web.cuts+']');
      console.log('    实际字符    '+web.observedPoints.join(' ')+'，对照读取器保留 '+web.restoredPoints.join(' '));
      console.log('    异步重放    原始读取器 '+web.replay+'，保留正文的读取器 '+web.restored);
      console.log('    异步证据交给同步接口    '+web.asyncToSync);
    } else console.log('    Web Streams  当前运行时未复现历史行为');
    if (web.syncToAsync) console.log('    同步证据交给异步接口    '+web.syncToAsync);
    console.log('    异步对照    '+web.fixed+'，全部 '+web.fixedPlansWithControl+' 种分片通过');
    printRepairDemo(r.repair);
    console.log('\n四项演示均已完成。请打开 README.md 查看接入与回放命令。');
  }
} catch (error) {
  console.error('MoonProbe 运行中断。'+error.message);
  process.exitCode=2;
}
