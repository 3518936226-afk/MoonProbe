// Exercise public JS and CLI boundaries. Use a tiny synthetic lost event
// for the protocol tests, then a real Node stream for the offline trial.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { exactBudget, compare, compareAsync, check, verifyComparison, verifyComparisonAsync,
  verifyWitness, verifyWitnessAsync } from './stream-probe.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const work = resolve(process.argv[2]);
mkdirSync(work, {recursive:true});
const tests = [];
const record = async (id, run) => {
  await run();
  tests.push(id);
};
const input = Buffer.from('abcXdef');
const cuts = [1,2,3,4,5,6];
const lost = () => ({code:'OK',value:'',events:[]});
const spec = {id:'marker/1',domain:()=>true,
  expected:bytes=>({...lost(),events:bytes.includes(88)?['X']:[]})};
const fixed = bytes=>spec.expected(bytes);
const issue=compare(input,lost,spec,{cuts});
const raw=JSON.stringify(issue);
await record('shared semantic error',()=>{
  const blind=check(input,lost);
  assert.equal(blind.status,'PASS');
  assert.equal(blind.checked,63);
  assert.equal(issue.format,2);
  assert.equal(issue.status,'FAIL');
  assert.equal(issue.minimal,false); // more than 128 distinct plans
  assert.equal(Buffer.from(issue.bytes,'base64').toString(),'X');
  assert.deepEqual(issue.cuts,[]);
  assert.equal(issue.difference.kind,'EVENT_COUNT');
});
await record('sync and async share a witness',async()=>{
  assert.deepEqual(await compareAsync(input,async()=>lost(),spec,{cuts}),issue);
  assert.equal(verifyComparison(raw,lost,spec).status,'FAIL');
  assert.equal((await verifyComparisonAsync(raw,async b=>fixed(b),spec)).status,'PASS');
  const partial = verifyComparison(raw,b=>b.length===1?fixed(b):lost(),spec);
  assert.equal(partial.original.kind,'EVENT_COUNT');
  assert.equal(partial.reduced,null);
  assert.equal(partial.status,'FAIL');
  assert.equal(verifyComparison(raw,()=>({...lost(),code:'NEW'}),spec).status,'CHANGED');
});
await record('no accidental witness conversion',async()=>{
  let called=0;
  const never=()=>{called++;return lost()};
  assert.throws(()=>verifyWitness(raw,never),/format 1/);
  await assert.rejects(verifyWitnessAsync(raw,never),/format 1/);
  const v1=JSON.stringify(check(input,(b,c)=>c.length?lost():fixed(b)));
  assert.throws(()=>verifyComparison(v1,never,spec),/format 2/);
  for (const data of [JSON.stringify({...issue,bytes:'WQ=='}),raw.replace('"format":','"format":2,"format":'),
                      JSON.stringify({...issue,reference:'marker/2'}),JSON.stringify({...issue,cuts:[1]})]) {
    assert.throws(()=>verifyComparison(data,never,{...spec,expected:never}),/witness|cut/);
  }
  assert.equal(called,0);
});
await record('size limit includes escaping, UTF-8 and a trailing newline',async()=>{
  const bytes=Buffer.from('ab'), model={id:'size/1',expected:lost};
  const reader=value=>()=>({...lost(),value});
  const size=body=>Buffer.byteLength(JSON.stringify(compare(bytes,reader(body),model)));
  const space=1048576-size('x')+1;
  const last=reader('x'.repeat(space-1));
  const text=JSON.stringify(compare(bytes,last,model))+'\n';
  assert.equal(Buffer.byteLength(text),1048576);
  assert.equal(verifyComparison(text,last,model).status,'FAIL');
  for(const value of ['x'.repeat(space),'\0'.repeat(180000),'雪'.repeat(350000)]){
    assert.throws(()=>compare(bytes,reader(value),model),/report exceeds 1 MiB/);
    await assert.rejects(compareAsync(bytes,async()=>reader(value)(),model),/report exceeds 1 MiB/);
  }
});
await record('budget without callbacks',()=>{
  let calls=0;
  const unexpected=()=>{calls++;throw new Error('called')};
  const fixed={id:'cost/v1',expected:unexpected};
  const edit={...fixed,domain:unexpected};
  const d=Buffer.from('ABA');
  assert.equal(exactBudget(d,edit,{cuts:[1,2]}),12);
  assert.equal(exactBudget(d,fixed,{cuts:[1,2]}),3);
  assert.equal(exactBudget(d,{...fixed,jsonMode:true},{cuts:[1,2]}),12);
  assert.equal(exactBudget(d,fixed),0);
  assert.equal(exactBudget(new Uint8Array(4096),edit),4096);
  assert.equal(exactBudget(new Uint8Array(4096),edit,{cuts:[1]}),null);
  assert.throws(()=>exactBudget(d,edit,{cuts:[1,1]}));
  assert.throws(()=>exactBudget(d,edit,{shrink:4}));
  assert.equal(calls,0);
});
await record('precise tiny selection',()=>{
  const data=Buffer.from('ABA');
  const model={id:'ab/1',expected:lost,domain:()=>true};
  const broken=(b,c)=>({...lost(),code:c.length&&Buffer.from(b).includes('AB')?'bad':'OK'});
  const r=compare(data,broken,model,{cuts:[1,2],shrink:12});
  assert.equal(r.minimal,true);
  assert.equal(r.budgetHit,false);
  assert.equal(Buffer.from(r.bytes,'base64').toString(),'AB');
  assert.deepEqual(r.cuts,[1]);
  assert.equal(compare(data,broken,model,{cuts:[1,2],shrink:11}).minimal,false);
});
await record('empty input and budget',()=>{
  const model={id:'no-body/v1',expected:()=>({...lost(),code:'no-body'}),domain:()=>true};
  const r=compare(input,lost,model);
  assert.equal(r.bytes,'');
  assert.equal(r.minimal,true);
  assert.equal(verifyComparison(JSON.stringify(r),lost,model).status,'FAIL');
  const unedited=compare(input,lost,spec,{shrink:0});
  assert.equal(unedited.budgetHit,true);
  assert.equal(unedited.attempts,0);
  assert.equal(unedited.original,unedited.bytes);
});
await record('fresh operands on both sides',async()=>{
  const temp=input.slice().map(x=>x);
  const points=[...cuts];
  const model={...spec,expected:b=>{const r=fixed(b); b.fill(0);return r},domain:b=>{b.fill(1);return true}};
  const run=compareAsync(temp,(b,c)=>{b.fill(1);c.length=0;return lost()},model,{cuts:points});
  temp.fill(2); points.length=0;
  assert.deepEqual(await run,issue);
});
await record('strict input and specification',async()=>{
  for (const opts of [{limit:0},{cuts:[3,1]},{cuts:[1,1]},{cuts:[7]},{shrink:-1},{shrink:4097}])
    assert.throws(()=>compare(input,lost,spec,opts));
  for (const model of [null,{},{...spec,id:''},{...spec,id:'a b'},{...spec,id:'x'.repeat(129)},
    {...spec,expected:()=>({})},{...spec,expected:async()=>lost()},{...spec,bogus:true},
    {...spec,domain:async()=>false},{...spec,jsonMode:true},{...spec,domain:()=>false}])
    assert.throws(()=>compare(input,lost,model));
  assert.throws(()=>compare(input,async()=>lost(),spec));
  await assert.rejects(compareAsync(input,lost,{...spec,expected:async()=>{throw Error('rejected reference')}}),
                       /synchronous/);
});
await record('observer and reference drift',()=>{
  let count=0;
  assert.equal(compare(input,lost,{...spec,expected:b=>++count===1?fixed(b):lost()}).status,'UNSTABLE');
  count=0;
  assert.equal(compare(input,b=>++count===1?fixed(b):lost(),spec).status,'UNSTABLE');
});
await record('observer cancellation before and during a request',async()=>{
  const c=new AbortController();
  let calls=0;
  const run=compareAsync(input,()=>{calls++;return new Promise(()=>{})},spec,{signal:c.signal});
  c.abort();
  await assert.rejects(run,{name:'AbortError'});
  await assert.rejects(verifyComparisonAsync(raw,lost,spec,{signal:c.signal}),{name:'AbortError'});
  assert.equal(calls,1);
});
await record('JSON domain during reduction',async()=>{
  const b=Buffer.from('[0,1,"X",2]');
  const model={...spec,domain:b=>b[0]===91,jsonMode:true};
  const r=await compareAsync(b,lost,model);
  assert.equal(Buffer.from(r.bytes,'base64').toString(),'["X"]');
  assert.equal(verifyComparison(JSON.stringify(r),fixed,model).status,'PASS');
});

const data=join(work,'embedded.bin');
const witness=join(work,'record.json');
writeFileSync(data,Buffer.from('e282acefbbbf','hex'),{flag:'wx'});
const adapter=name=>join(root,'capsule',name+'.mjs');
const rows=[];
function invoke(status,command,name,file,...flags) {
  const r=spawnSync(process.execPath,['--unhandled-rejections=strict',join(root,'stream-cli.mjs'),
    command,adapter(name),file,...flags],{encoding:'utf8',cwd:work,timeout:15000});
  assert.equal(r.status,status,r.stdout+' '+r.stderr);
  const result=JSON.parse(r.stdout);
  assert.equal(result.status,command==='budget' && status===0?'BUDGET':['PASS','FAIL','ERROR','CHANGED'][status]);
  rows.push({command,name,flags:flags.map(f=>f===witness?'record.json':f),exit:status});
  return result;
}
assert.equal(invoke(0,'budget','reader',data,'--cuts','2').exactBudget,108);
assert.equal(invoke(0,'budget','reader',data,'--async').exactBudget,63);
invoke(2,'budget','reader',data,'--cuts','1,1');
invoke(2,'budget','reader',data,'--shrink','0');
const embedded=invoke(1,'compare','reader',data,'--cuts','2','--out',witness);
assert.deepEqual(JSON.parse(readFileSync(witness,'utf8')),embedded);
assert.equal(embedded.reference,'utf8/single-leading-bom/v1');
assert.equal(embedded.minimal,true);
assert.deepEqual(embedded.cuts,[2]);
assert.deepEqual(invoke(1,'compare','web-reader',data,'--cuts','2','--async'),embedded);
invoke(0,'compare','reader',data);
invoke(0,'compare','web-fixed',data,'--async','--cuts','2');
invoke(1,'replay','reader',witness,'--reference');
invoke(0,'replay','fixed',witness,'--reference');
invoke(1,'replay','web-reader',witness,'--reference','--async');
invoke(0,'replay','web-fixed',witness,'--async','--reference');
invoke(2,'replay','reader',witness);
invoke(2,'compare','reader',data,'--cuts','2','--out',witness);
assert.deepEqual(JSON.parse(readFileSync(witness,'utf8')),embedded);
for (const args of [['--cuts','0'],['--cuts','2,2'],['--cuts','1,'],['--pairwise'],
                    ['--json'],['--reference'],['--limit','2']]) {
  invoke(2,'compare','reader',data,...args,'--out','invalid.json');
  assert(!existsSync(join(work,'invalid.json')));
}
invoke(2,'check','reader',data,'--reference');
const summary={status:'PASS',synthetic:issue,api:tests.length,tests,cli:rows.length,rows,embedded};
writeFileSync(join(work,'summary.json'),JSON.stringify(summary,null,2)+'\n',{flag:'wx'});
console.log(JSON.stringify(summary));
