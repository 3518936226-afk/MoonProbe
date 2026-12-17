import {check, replay} from './stream-probe.mjs';
import {observe as broken} from '../integration/decoder/per-chunk.mjs';
import {observe as buffered} from '../integration/decoder/buffered.mjs';
import {writeFileSync} from 'node:fs';
import {join} from 'node:path';
import assert from 'node:assert/strict';

const test = Buffer.from('{"x":"雪"}');
const witness=check(test,broken,{jsonMode:true});
const partial=(b,c)=>(c.length>2?broken:buffered)(b,c);
const changed=(_b,c)=>({code:c.length?'LOST':'OK',value:'',events:[]});
const lazy=(_b,c)=>{
  const pending=c.length?['wrong']:['expected'];
  return {code:'OK',value:'',get events(){return pending.splice(0)}};
};
const summary = {
  originalCuts:witness.originalCuts, reducedCuts:witness.cuts,
  partialFix:replay(witness,partial).status,
  completeFix:replay(witness,buffered).status,
  changed:replay(witness,changed).status,
  getter:check(test,lazy).status,
};
let invalid=0, rejected=0, calls=0;
const observer=(b,c)=>{calls++;return buffered(b,c);};
for (const delta of [{difference:undefined},{difference:{kind:'VALUE'}},
    {difference:{...witness.difference,kind:'CODE'}},{original:'!!!'},{originalCuts:[0]},
    {originalCuts:[1]}, {bytes:Buffer.from('abcdefghijk').toString('base64')},
    {cuts:[2,1]}, {originalCuts:[]}, {originalCuts:[1.25]}]) {
  invalid++;
  try {replay({...witness,...delta},observer);} catch(e) {
    assert.ok(e instanceof TypeError || e instanceof RangeError);
    rejected++;
  }
}
Object.assign(summary,{invalid,rejected,invalidObserverCalls:calls});
const ok = summary.partialFix==='FAIL' && summary.completeFix==='PASS' && summary.getter==='FAIL' &&
  summary.changed==='CHANGED' && rejected===invalid && calls===0;
summary.status=ok?'PASS':'FAIL';
console.log(JSON.stringify(summary));
if(process.argv[2]) writeFileSync(join(process.argv[2],'replay-regression.json'),JSON.stringify(summary,null,2)+'\n');
if(!ok) process.exitCode=1;
