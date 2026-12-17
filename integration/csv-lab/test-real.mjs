import fs from 'node:fs';
import assert from 'node:assert/strict';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const [lib,record]=process.argv.slice(2);
let total=0, checks=0, positions=0,maxLatency=0;
for(const variant of ['csv','candidate']){
 const mod=await import(pathToFileURL(path.join(lib,variant+'.mjs')));
 const logs=fs.readFileSync(path.join(record,variant,'js.log'),'utf-8').trim().split(/\r?\n/).map(x=>JSON.parse(x));
 for (const {case:name,report,fixedSizes} of logs){
   const data=Uint8Array.from(Buffer.from(report.original,'base64')),n=data.length;
   const header=['header','arity','embedded'].includes(name),cap=name==='limit'?3:0;
   const t=performance.now();
   const r=JSON.parse(mod.searchReads(data,header,cap));
   maxLatency=Math.max(maxLatency,performance.now()-t);
   assert.deepEqual(r,report,name+' search');checks++;total+=r.checked;
   for(const {chunk,events,status} of fixedSizes){
     const cuts=[];for(let k=chunk;k<n;k+=chunk)cuts.push(k);
     const p=JSON.parse(mod.inspectRead(data,Int32Array.from(cuts),header,cap));
     assert.deepEqual(p.split,{events,status},variant+' '+name+' '+chunk);
     assert.deepEqual(p.whole,{events:fixedSizes.at(-1).events,status:fixedSizes.at(-1).status});
     assert.equal(!p.difference,JSON.stringify(events)===JSON.stringify(fixedSizes.at(-1).events));
     positions++;
   }
 }
}
console.log(JSON.stringify({total,checks,positions,maxLatency}));
