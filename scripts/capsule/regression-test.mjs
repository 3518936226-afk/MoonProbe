// Run from a Node trial with --out NEW_DIR. The historical decoder probe
// needs the affected runtime from the trial, Node 24.20.0.
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const [option,directory,...extra]=process.argv.slice(2);
assert.ok(option==='--out' && directory && !extra.length,'use --out NEW_DIR');
assert.equal(process.version,'v24.20.0','the fixture generator targets Node v24.20.0');
const out=resolve(directory);
mkdirSync(out);
const file=name=>fileURLToPath(new URL(name,import.meta.url));
const reader=file('reader.mjs'), fixed=file('fixed.mjs');
const source=JSON.stringify(new URL('reader.mjs',import.meta.url).href);
const env={...process.env,TMP:out,TEMP:out,TMPDIR:out,NODE_DISABLE_COMPILE_CACHE:'1'};
const secret='PRIVATE_WITNESS_VALUE';
function run(script,args,code) {
  const p=spawnSync(process.execPath,[file(script),...args],
    {cwd:out,env,timeout:45000,windowsHide:true,encoding:'utf8'});
  assert.ifError(p.error);
  assert.equal(p.status,code,'unexpected exit from '+script);
  assert.equal(p.stderr,'');
  assert.equal(p.stdout.trim().split('\n').length,1);
  if (script==='regression.mjs') {
    for (const value of [secret,'4oKs77u/','DECODE_MISMATCH','€','"difference":',JSON.stringify(out).slice(1,-1)])
      assert.ok(!p.stdout.includes(value),'unexpected detail in batch report');
  }
  return JSON.parse(p.stdout);
}
const split=run('stream-cli.mjs',['check',reader,file('amount.bin'),'--out','split.json'],1);
const model=run('stream-cli.mjs',['compare',reader,file('embedded.bin'),'--cuts','2','--out','model.json'],1);
assert.equal(split.format,1);
assert.equal(model.format,2);
assert.equal(split.bytes,model.bytes);
assert.notEqual(split.original,split.bytes);
const write=(name,text)=>writeFileSync(join(out,name),text,{flag:'wx'});
// Alter a copy's expected diagnostic to exercise CHANGED. The two actual
// decoder reports stay untouched. Extra fields cannot select an adapter.
write('changed.json',JSON.stringify({...split,difference:{...split.difference,observed:secret}}));
write('雪 case.json',JSON.stringify({...model,adapter:'./broken.mjs',module:'./broken.mjs'}));
write('bad.json','{'+secret);
write('broken.mjs','export function observe(){throw new Error("'+secret+'")}');
write('noisy.mjs','console.log("'+secret+'");export * from '+source+';');
write('unstable.mjs','let i=0; export function observe(){return {code:String(i++),value:"",events:[]}}');
const base='import * as base from '+source+';export const {domain,reference}=base;';
write('partial.mjs',base+'export function observe(b,c){return (b.length===6?base.fixed:base.observe)(b,c)}');
write('slow.mjs',base+'export async function observe(b,c){if(b.length>6) await new Promise(()=>{});return base.fixed(b,c)}');

const one=['--split','split.json'], two=['--reference','model.json'];
const both=[...one,...two], asyncFlags=['--async','--timeout-ms','30000'];
const codes={PASS:0,FAIL:1,CHANGED:3,ERROR:2};
const checks={};
function batch(name,args,status,items) {
  const r=run('regression.mjs',args,codes[status]);
  assert.equal(r.status,status);
  assert.equal(r.total,items.length);
  assert.deepEqual(r.results.map(x=>x.status),items);
  assert.deepEqual(r.results.map(x=>x.index),items.map((_,i)=>i+1));
  for (const key of Object.keys(codes)) assert.equal(r.counts[key],items.filter(x=>x===key).length);
  checks[name]=r;
  return r;
}
batch('original',[reader,...both],'FAIL',['FAIL','FAIL']);
batch('fixed',[fixed,...both],'PASS',['PASS','PASS']);
batch('web',[file('web-reader.mjs'),...both,...asyncFlags],'FAIL',['FAIL','FAIL']);
batch('webFixed',[file('web-fixed.mjs'),...both,...asyncFlags],'PASS',['PASS','PASS']);
batch('precedence',[reader,'--split','changed.json',...one],'CHANGED',['CHANGED','FAIL']);
const mixed=batch('mixed',['partial.mjs','--split','bad.json',...one,'--split','changed.json',
  '--reference','雪 case.json',...one],'ERROR',['ERROR','FAIL','CHANGED','PASS','FAIL']);
assert.equal(mixed.results[1].originalDiff,true);
assert.equal(mixed.results[1].reducedDiff,false);
assert.equal(mixed.results[3].file,'雪 case.json');
batch('inputs',[reader,'--reference','split.json','--split','model.json',
  '--split','missing.json',...two],'ERROR',['ERROR','ERROR','ERROR','FAIL']);
batch('throw',['broken.mjs',...one],'ERROR',['ERROR']);
batch('noisy',['noisy.mjs',...one],'ERROR',['ERROR']);
batch('unstable',['unstable.mjs',...one],'CHANGED',['CHANGED']);
const timed=batch('timeout',['slow.mjs',...both,'--async','--timeout-ms','1500'],'ERROR',['ERROR','PASS']);
assert.match(timed.results[0].reason,/timed out/);
batch('usage',[reader,...one,'--timeout-ms','100'],'ERROR',[]);
batch('noInput',[reader],'ERROR',[]);
assert.deepEqual(JSON.parse(readFileSync(join(out,'split.json'))),split);
assert.deepEqual(JSON.parse(readFileSync(join(out,'model.json'))),model);
write('results.json',JSON.stringify(checks,null,2)+'\n');
console.log(JSON.stringify({status:'PASS',runtime:process.version,scenarios:Object.keys(checks).length,
  files:Object.values(checks).reduce((sum,r)=>sum+r.total,0),mixed:mixed.counts}));
