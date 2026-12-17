// Compare the same release build with and without the complete-peer pass.
import assert from 'node:assert/strict';
import { statSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { cpus, platform, arch } from 'node:os';
import { performance } from 'node:perf_hooks';
import * as current from './stream-probe.mjs';
import { makeRunner } from '../integration/vercel/runner.mjs';

const [baseline,cache] = process.argv.slice(2);
const prior = await import(pathToFileURL(join(baseline,'scripts/stream-probe.mjs')));
const input = Buffer.from('{"city":"Shanghai","a":"\\u1234","n":123}');
const run = makeRunner('before',cache);
const domain = b => typeof JSON.parse(Buffer.from(b).toString())?.a === 'string' &&
  JSON.parse(Buffer.from(b).toString()).a.length>0;
const opts = {seed:20261213,jsonMode:true,shrink:512,domain};
const observe = (b,c) => ({code:run(b,c).code, value:'', events:[]});
const size = '_build/js/release/build/cmd/streambridge/streambridge.js';

function inspect(core,path) {
  let calls=0;
  const r = core.check(input,(b,c) => { calls++; return observe(b,c); },opts);
  assert.equal(r.status,'FAIL');
  assert.equal(r.difference.observed,'INVALID_PREVIEW');
  assert.equal(r.budgetHit,false);
  assert.deepEqual(core.replay(r,observe),{status:'FAIL',difference:r.difference});
  const witness = Buffer.from(r.bytes,'base64');
  assert.ok(domain(witness));
  return {attempts:r.attempts,calls,cuts:r.cuts,bytes:witness.length,witness:witness.toString(),
    bridgeBytes:statSync(join(path,size)).size,usPerCheck:[]};
}

const byteOnly = inspect(prior,baseline);
const structured = inspect(current,fileURLToPath(new URL('../',import.meta.url)));
const series = [[prior,byteOnly],[current,structured]];
for (let i=0;i<12;i++) for(const [core] of series) core.check(input,observe,opts);
const repeats = 5;
for(let k=0;k<21;k++){
  for (const [core,result] of k%2 ? series.slice().reverse() : series) {
    let attempts=0;
    const start = performance.now();
    for (let j=0;j<repeats;j++) attempts += core.check(input,observe,opts).attempts;
    result.usPerCheck.push((performance.now()-start)*1000/repeats);
    assert.equal(attempts,result.attempts*repeats);
  }
}
for (const [,result] of series){
  const sorted = result.usPerCheck.slice().sort((a,b)=>a-b);
  result.medianUs = sorted[10];
  result.p95Us = sorted[19];
  result.checksPerSecond = 1e6/result.medianUs;
  assert.ok(sorted.length===21 && sorted.every(x=>x>0 && Number.isFinite(x)));
}
assert.ok(structured.bytes<byteOnly.bytes);
console.log(JSON.stringify({node:process.version,cpu:cpus()[0].model,platform:platform(),arch:arch(),
  seed:opts.seed,warmup:12,rounds:21,repeats,inputBytes:input.length,byteOnly,structured,
  combinedProcessMaxRssKiB:process.resourceUsage().maxRSS}));
