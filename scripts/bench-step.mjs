// Compare two already-built JS releases on the same synchronous workloads.
// node scripts/bench-step.mjs <control release root> <step release root>
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { performance } from 'node:perf_hooks';
import { createHash } from 'node:crypto';

const roots = process.argv.slice(2).map(x => resolve(x));
assert.equal(roots.length,2);
assert.notEqual(roots[0],roots[1]);
const modes = ['control','step','async'];
const fingerprint = data => createHash('sha256').update(data).digest('hex');
const versions = roots.map(dir=>{
  const data=readFileSync(resolve(dir,'_build/js/release/build/cmd/streambridge/streambridge.js'));
  return {bytes:data.length,bridge:fingerprint(data),
    wrapper:fingerprint(readFileSync(resolve(dir,'scripts/stream-probe.mjs')))};
});
const old = await import(pathToFileURL(resolve(roots[0],'scripts/stream-probe.mjs')));
const core = await import(pathToFileURL(resolve(roots[1],'scripts/stream-probe.mjs')));
const noop = () => ({code:'OK',value:'',events:[]});
const marker = (data,cuts) => ({code:cuts.length && data.includes(88) ? 'LOST':'OK',value:'',events:[]});
const cases=[
  ['short',Buffer.alloc(8,97),noop,{limit:32}],
  ['exhaustive',Buffer.alloc(9,97),noop,{limit:256}],
  ['cover',Buffer.alloc(4096,97),noop,{limit:16,pairwise:true}],
  ['reduce',Buffer.from(JSON.stringify([ ...Array(80).fill(0),'X', ...Array(80).fill(0)])),
   marker,{jsonMode:true,domain:b=>b[0]===91}],
];
function stats(values) {
  const sorted=[...values].sort((a,b)=>a-b);
  return {median:sorted[Math.floor(values.length/2)],p95:sorted[Math.ceil(values.length*.95)-1],samples:values};
}
const rounds=21, repeat=4, seed=20261213;
const timings=[];
for (const [name,data,observe,opts] of cases) {
  const options={...opts,seed};
  const runs=[old.check, core.check, core.checkAsync];
  const raw=[[],[],[]];
  let expected, calls=0;
  for (const run of runs) {
    let n=0;
    const r=await run(data,(b,c)=>{n++;return observe(b,c);},options);
    if (!expected) { expected=r; calls=n; }
    assert.deepEqual(r,expected);assert.equal(n,calls);
  }
  const orders=[[0,1,2],[1,2,0],[2,0,1],[2,1,0],[1,0,2],[0,2,1]];
  for (let round=-6; round<rounds; round++) {
    for (const i of orders[(round+6)%orders.length]) {
      let last;
      const start=performance.now();
      if (i===2) {
        for (let j=0; j<repeat; j++) last=await runs[i](data,observe,options);
      } else {
        for (let j=0; j<repeat; j++) last=runs[i](data,observe,options);
      }
      const elapsed=(performance.now()-start)*1000/repeat;
      assert.deepEqual(last,expected);
      if (round>=0) raw[i].push(elapsed);
    }
  }
  timings.push({name,bytes:data.length,seed,limit:opts.limit??256,calls,checked:expected.checked,
    attempts:expected.attempts,expectedSHA256:fingerprint(JSON.stringify(expected)),
    microseconds:Object.fromEntries(raw.map((r,i)=>[modes[i],stats(r)]))});
}
console.log(JSON.stringify({status:'PASS',node:process.version, platform:process.platform,
  architecture:process.arch,rounds,repeat,versions,timings,synthetic:true,
  combinedMaxRSSKiB:process.resourceUsage().maxRSS}));
