// Independent bit masks enumerate every cut set, including the unsplit
// control. Compare events against the manual table, not the proposed fix.
import {createHash} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';

const [work]=process.argv.slice(2);
const fixtures=JSON.parse(fs.readFileSync(path.join(work,'expectations.json'),'utf8'));
const counts={};
const same=(a,b)=>a.status===b.status&&JSON.stringify(a.events)===JSON.stringify(b.events);
const inspect=(lib,data,cuts,s)=>{
  const out=JSON.parse(lib.inspectRead(data,Int32Array.from(cuts),s.header,s.cap));
  assert.ok(!out.error);
  assert.equal(!out.difference,same(out.whole,out.split));
  return out;
};
for(const version of ['csv','candidate']){
  const lib=await import(pathToFileURL(path.join(work,version+'.mjs')));
  const rows=[];
  const digest=createHash("sha256");
  for(const spec of fixtures){
    const data=Uint8Array.from(Buffer.from(spec.hex,'hex'));
    assert.ok(data.length>=2&&data.length<=14);
    const total=2**(data.length-1);
    const stats={case:spec.id,bytes:data.length,nonempty:total-1,
      wrongWhole:0,wrongSplit:0,differentFromWhole:0,terminalDrift:0,readsMissingRecords:0};
    const baseline=inspect(lib,data,[],spec).whole;
    for(let mask=0;mask<total;mask++){
      const cuts=[];
      for(let i=1;i<data.length;i++)if((mask & (1<<(i-1)))!==0)cuts.push(i);
      const r=inspect(lib,data,cuts,spec);
      assert.deepEqual(r.whole,baseline);
      digest.update(JSON.stringify([spec.id,mask,r.split.status,r.split.events])+'\n');
      if(mask===0)assert.deepEqual(r.split,baseline);
      if(!same(spec.expected,r.split))stats[mask?'wrongSplit':'wrongWhole']++;
      if(!same(r.split,baseline))stats.differentFromWhole++;
      if(spec.expected.status!==r.split.status)stats.terminalDrift++;
      if(spec.expected.events.length>r.split.events.length)stats.readsMissingRecords++;
    }
    const search=JSON.parse(lib.searchReads(data,spec.header,spec.cap));
    assert.equal(search.status,stats.differentFromWhole?'FAIL':'PASS');
    if(!stats.differentFromWhole){
      assert.equal(search.checked,total-1);
      assert.equal(search.exhaustive,true);
    }
    assert.equal(stats.terminalDrift,0);
    assert.equal(stats.readsMissingRecords,stats.wrongWhole+stats.wrongSplit);
    if(version==='candidate')assert.equal(stats.readsMissingRecords,0);
    rows.push(stats);
  }
  const sum={};
  for(const key of ['nonempty','wrongWhole','wrongSplit','differentFromWhole','terminalDrift','readsMissingRecords'])
    sum[key]=rows.reduce((a,r)=>a+r[key],0);
  assert.equal(sum.nonempty,13520);
  assert.equal(rows.length,10);
  counts[version]={sum,rows,observationsSHA256:digest.digest('hex')};
  console.log(version,JSON.stringify(sum));
}
const out={status:'PASS',model:'All ordered non-empty chunks, including one whole read separately per fixture',counts};
fs.writeFileSync(path.join(work,'census.json'),JSON.stringify(out,null,2)+'\n');
