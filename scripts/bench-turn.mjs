// One Node process and a single bridge. Alternate a host with setImmediate
// and the identical implementation using its timer fallback.
import assert from 'node:assert/strict';
import { performance } from 'node:perf_hooks';
import { checkAsync } from './stream-probe.mjs';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
const immediate=globalThis.setImmediate;
assert.equal(typeof immediate,'function');
const input=Buffer.alloc(9,97);
const rounds=20;
const seed=20261213;
let reference;
const raw={immediate:[],timer:[]};
try {
  for (let round=-4;round<rounds;round++) {
    for (const kind of round%2 ? ['immediate','timer'] : ['timer','immediate']) {
      globalThis.setImmediate=kind==='immediate'?immediate:undefined;
      let calls=0;
      const observer=()=>{calls++;return {code:'OK',value:'',events:[]};};
      const start=performance.now();
      const r=await checkAsync(input,observer,{seed,limit:256});
      const elapsed=performance.now()-start;
      assert.equal(r.status,'PASS');
      assert.equal(r.checked,255);
      assert.equal(calls,512);
      reference??=r;
      assert.deepEqual(r,reference);
      if(round>=0) raw[kind].push(elapsed);
    }
  }
} finally {
  globalThis.setImmediate=immediate;
}
function summarize(values) {
  const sorted=[...values].sort((a,b)=>a-b);
  return {medianMs:(sorted[9]+sorted[10])/2,p95Ms:sorted[18],samplesMs:values};
}
const driver=readFileSync(new URL('./stream-probe.mjs',import.meta.url));
console.log(JSON.stringify({status:'PASS',node:process.version,platform:process.platform,seed,
  driverSHA256:createHash('sha256').update(driver).digest('hex'),rounds,callsPerCheck:512,
  timer:summarize(raw.timer),immediate:summarize(raw.immediate)}));
