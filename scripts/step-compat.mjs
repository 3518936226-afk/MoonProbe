// Build both roots with moon build cmd/streambridge --target js --release.
// node scripts/step-compat.mjs BEFORE_ROOT AFTER_ROOT NEW_OUTDIR [seed] [--v050]
// Use --golden for BEFORE_ROOT to check pinned R3 traces, without its sources.
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';

const [before, after, dest, rawSeed = '20261213', baseline] = process.argv.slice(2);
const seed = Number(rawSeed);
const playback = before==='--golden';
// 0.5.0 stopped repeating domain callbacks when only the cuts changed.
const v050 = baseline === '--v050';
const golden = playback ? JSON.parse(readFileSync(resolve(after,'integration/compat',v050?'0.5.0':'',rawSeed+'.json'),'utf8')) : null;
if (golden) {
  assert.equal(golden.seed,seed);
  assert.equal(golden.version,1);
  assert.equal(golden.stride,32);
}
if (!dest || process.argv.length > 7 || (baseline !== undefined && !v050) || !Number.isInteger(seed) || seed < 1 || seed > 0xffffffff)
  throw Error('Expected BEFORE_ROOT AFTER_ROOT NEW_OUTDIR [positive uint32 seed] [--v050]');
if (resolve(before) === resolve(after)) throw Error('Use separate source roots');
mkdirSync(dest, {recursive: true});
const save = (name,row) => writeFileSync(join(dest,name),JSON.stringify(row,null,2)+'\n',{flag:'wx'});
const api = root => import(pathToFileURL(resolve(root,'scripts/stream-probe.mjs')).href);
const digest = root => createHash('sha256').update(readFileSync(
  resolve(root,'_build/js/release/build/cmd/streambridge/streambridge.js'))).digest('hex');
let state = seed;
function random(max) {
  state ^= state << 13; state ^= state >>> 17; state ^= state << 5;
  return (state >>> 0) % max;
}
const pick = xs => xs[random(xs.length)];
const b64 = b => Buffer.from(b).toString('base64');
const stats = {node:process.version,seed,rng:'xorshift32',cases:0,methods:{},results:{},
  random:0,pairwise:0,jsonMode:0,mutable:0,shrinkBudgets:{},differences:{},unstableAt:[],
  observe:0,domain:0,rejected:0,attempts:0,stress:[]};
const add = (obj,k) => obj[k] = (obj[k] ?? 0)+1;
// Length-prefixed callback bytes, cut offsets and result in little endian.
// A checkpoint every 32 cases keeps the distribution small and limits the
// number of random draws needed to locate a compatibility failure.
const groups=[];
let hash = createHash('sha256');
const header = Buffer.alloc(8);
function append(bytes,cuts) {
  header.writeUInt32LE(bytes.length);
  header.writeInt32LE(cuts===null ? -1 : cuts.length,4);
  hash.update(header).update(bytes);
  if (cuts?.length) {
    const positions=Buffer.allocUnsafe(cuts.length*2);
    for (let i=0;i<cuts.length;i++) positions.writeUInt16LE(cuts[i],2*i);
    hash.update(positions);
  }
}
function checkpoint() {
  const sha256=hash.digest('hex');
  const group={through:stats.cases,sha256};
  if (golden) assert.deepEqual(group,golden.groups[groups.length],
    (v050?'0.5.0':'R3')+' trace mismatch. Replay seed '+seed+' through case '+stats.cases);
  groups.push(group);
  hash=createHash('sha256');
}
let current = {}, mismatch;
let oldAPI,newAPI;

// Hold only the current reference run. Snapshot all arguments before letting
// a destructive callback touch them, compare each subsequent call in order.
function run(lib,t,trace,reference) {
  const source = Buffer.from(t.input,'base64');
  const shared = [];
  let index=0,observe=0,domain=0,rejected=0,streak=0,maxRejected=0;
  const describe = row => row && {input:b64(row.bytes),cuts:row.cuts ? [...row.cuts] : null};
  function record(bytes,cuts) {
    // Both APIs pass owned arrays. Scalar validity is checked before packing.
    if (!(bytes instanceof Uint8Array) || (cuts !== null && (!Array.isArray(cuts) ||
        !cuts.every((v,i)=>Number.isInteger(v) && v>(cuts[i-1]??0) && v<bytes.length))))
      throw Error('Invalid callback arguments');
    if (reference) {
      append(bytes,cuts);
      if (!playback) trace.push({bytes:Buffer.from(bytes),cuts:cuts===null?null:Uint16Array.from(cuts)});
    } else {
      const ref=trace[index];
      if (!ref || !ref.bytes.equals(bytes) || (ref.cuts===null)!==(cuts===null) ||
          (cuts && (ref.cuts.length!==cuts.length || cuts.some((x,i)=>x!==ref.cuts[i])))) {
        mismatch={index,expected:describe(ref),actual:describe({bytes,cuts})};
        throw Error('Callback trace mismatch');
      }
    }
    index++;
  }
  function predicate(b) {
    record(b,null); domain++;
    let ok;
    switch(t.policy){
      case 'none': ok=false; break;
      case 'length': ok=b.length===source.length; break;
      case 'marker': ok=b.includes(88); break;
      case 'mod': ok=b.length%3!==0 || b.length===source.length; break;
      case 'array': ok=Array.isArray(JSON.parse(Buffer.from(b))); break;
      case 'first-only': ok=domain===1; break; // Deliberate stateful stress fixture.
      case 'throw': throw new Error('domain fixture');
      case 'invalid': return 1;
      default: ok=true;
    }
    if (!ok) {rejected++;maxRejected=Math.max(maxRejected,++streak)} else streak=0;
    if (t.mutate) b.fill(42);
    return ok;
  }
  function observer(b,c){
    record(b,c); observe++; streak=0;
    if (observe === t.throwAt) throw new Error('observer fixture');
    if (observe === t.invalidAt) return {code:'OK',value:'',events:[null]};
    let hit;
    switch(t.trigger){
      case 'pass': hit=false; break;
      case 'dense': hit=c.length===b.length-1; break;
      case 'single': hit=c.length===1; break;
      case 'pair': hit=c.length===2; break;
      case 'hole': hit=c.includes(t.k) && !c.includes(t.other); break;
      case 'earlier': hit=b.length===t.endpoint && c.includes(t.k); break;
      case 'marker': hit=c.some(k=>b[k]===88 || b[k-1]===88); break;
      case 'utf8': hit=c.some(k=>(b[k]&0xc0)===0x80); break;
      default: hit=c.length!==0;
    }
    const kind=hit ? t.kind : undefined;
    shared.length=0;
    shared.push('start',kind==='EVENT'?'wrong':'leaf');
    if (kind==='EVENT_COUNT') shared.push('extra');
    const value=(kind==='VALUE'?'bad':'ok')+(observe===t.driftAt?'!':'');
    if(t.mutate){b.fill(0);c.fill(-1);c.length=0}
    return {code:kind==='CODE'?'LOST':'OK',value,events:shared};
  }
  const eligible=t.policy?predicate:undefined;
  let report;
  try {
    if (t.method==='verifyWitness') report=lib.verifyWitness(t.raw,observer,eligible);
    else if (t.method==='replay') report=lib.replay(JSON.parse(t.raw),observer,eligible);
    else report=lib[t.method](source,observer,{...t.options,domain:eligible});
  } catch(error){
    if (mismatch || error.message==='Invalid callback arguments' ||
        /call stack|recursion/i.test(error.message)) throw error;
    report={status:'THREW',name:error.name,message:error.message};
  }
  if (!reference && index!==trace.length){
    mismatch={index,expected:describe(trace[index]),actual:null};
    throw Error('Missing callback');
  }
  assert.equal(b64(source),t.input,'mutated caller buffer');
  return {report,observe,domain,rejected,maxRejected};
}

function compare(label,data,config={}) {
  const t={method:'check',kind:'CODE',label,input:b64(data),...config};
  current={ordinal:stats.cases,label,scenario:t}; mismatch=undefined;
  const trace=[];
  const a=run(oldAPI,t,trace,true);
  current.expected=a;
  if (!playback) {
    const b=run(newAPI,t,trace,false);
    current.actual=b;
    assert.deepStrictEqual(b,a);
  }
  const outcome=Buffer.from(JSON.stringify([t,a]));
  header.writeInt32LE(outcome.length);
  header.writeInt32LE(-2,4);
  hash.update(header).update(outcome);
  const r=a.report, s=r.finding??r;
  if(t.expected) assert.equal(r.status,t.expected,label);
  else assert.notEqual(r.status,'THREW',label);
  stats.cases++;
  if (stats.cases%32===0) checkpoint();
  add(stats.methods,t.method);add(stats.results,r.status);
  if(t.options) add(stats.shrinkBudgets,t.options.shrink??128);
  if(t.options?.pairwise) stats.pairwise++;
  if(t.options?.jsonMode) stats.jsonMode++;
  if(t.mutate) stats.mutable++;
  if(s.difference) add(stats.differences,s.difference.kind);
  stats.attempts+=s.attempts??0;
  for(const key of ['observe','domain','rejected']) stats[key]+=a[key];
  if(t.stress) stats.stress.push({label,status:r.status,observe:a.observe,domain:a.domain,
    maxRejected:a.maxRejected,checked:r.checked,visited:r.visited,attempts:s.attempts,budgetHit:s.budgetHit});
  return a;
}

try {
  if (playback) oldAPI=await api(after);
  else [oldAPI,newAPI]=await Promise.all([api(before),api(after)]);
  stats.bridges={before:golden?.baseline??digest(before),after:digest(after)};
  const tiny=Buffer.from('abc');
  const stable=compare('dense then one cut',tiny,{mutate:true,expected:'FAIL'});
  assert.equal(stable.observe,11);
  for(let driftAt=1;driftAt<=stable.observe;driftAt++){
    compare('drift during check',tiny,{driftAt,expected:'UNSTABLE'});
    stats.unstableAt.push(driftAt);
    compare('observer throws',tiny,{throwAt:driftAt,expected:'THREW'});
  }
  for(const method of ['verifyWitness','replay']){
    const raw=JSON.stringify(stable.report);
    for(const [trigger,kind,expected] of [['all','CODE','FAIL'],['pass','CODE','PASS'],['all','EVENT','CHANGED']])
      compare('replay status',tiny,{raw,method,trigger,kind,expected,policy:'all',mutate:true});
    for(let driftAt=1;driftAt<=8;driftAt++)
      compare('drift during double replay',tiny,{raw,method,driftAt,expected:'UNSTABLE'});
    compare('replay outside domain',tiny,{raw,method,policy:'none',expected:'THREW'});
  }
  for (const config of [{policy:'invalid'},{policy:'throw'},{policy:'none'},
    {invalidAt:4},{method:'checkPrefixes',policy:'none'},{options:{limit:0}},
    {options:{shrink:4097}},{options:{jsonMode:true}}])
    compare('rejected argument or input',tiny,{...config,expected:'THREW'});
  for (const text of ['{"a":1,"a":2}','[[{}]','\ufeff[]','[1,]'])
    compare('invalid JSON',Buffer.from(text),{options:{jsonMode:true},policy:'all',expected:'THREW'});
  for(const n of [0,1,4097]) compare('length guard',Buffer.alloc(n),{expected:'THREW'});

  for(let i=0;i<720;i++){
    const json=i%3===0, prefixes=i%3===1, length=2+random(96);
    let b;
    if(json) {
      const nested={a:[0,'雪🙂','a\\"b','X',random(500)],b:{'k,}':['\\',false,null]}};
      b=Buffer.from(i%2 ? JSON.stringify([nested,'X',...Array(random(18)).fill(0)]) :
        ' [1e-3, "\\u96ea", '+JSON.stringify(nested)+', "X"] ');
    } else {
      b=Buffer.from(Array.from({length},()=>random(256)));
      b[random(length)]=88;
    }
    const k=1+random(b.length-1);
    const trigger=pick(['pass','all','dense','single','pair','marker','hole','utf8',prefixes?'earlier':'pair']);
    const policy=pick([undefined,'all','marker','length','mod',json?'array':undefined]);
    const options={seed:pick([0,-1,2147483647,-2147483648,random(2**32)|0]),
      limit:pick([1,2,15,16,31,128,256]),shrink:[0,1,128,4096][i%4],pairwise:!!random(2)};
    if(json) options.jsonMode=true;
    const kind=pick(['CODE','EVENT','EVENT_COUNT','VALUE']);
    const config={method:prefixes?'checkPrefixes':'check',k,other:k===1?2:1,trigger,kind,options,
      endpoint:2+random(b.length-1),mutate:i%5===0,policy};
    const {report}=compare('random '+i,b,config);
    stats.random++;
    if(report.status==='FAIL'){
      const raw=JSON.stringify(report.finding??report);
      compare('random witness '+i,b,{...config,options:undefined,method:i%2?'verifyWitness':'replay',raw,expected:'FAIL'});
    }
  }

  const big=Buffer.alloc(4096,97);
  const full={seed:-2147483648,limit:8192,shrink:4096,pairwise:true};
  const many=compare('8192 search plans',Buffer.alloc(15,97),{
    trigger:'pass',options:full,expected:'PASS',stress:true});
  assert.equal(many.observe,16386);
  const prefixes=compare('4095 eligible end positions',big,{method:'checkPrefixes',trigger:'pass',
    options:{...full,pairwise:false},policy:'all',expected:'PASS',stress:true});
  assert.equal(prefixes.report.visited,4095);
  assert.equal(prefixes.observe,2*(8192+4095));
  const reject=compare(v050?'4096 edits (stateful domain)':'4096 rejected edits (stateful domain)',big,{
    options:full,policy:'first-only',stress:true,expected:'FAIL'});
  assert.equal(reject.maxRejected,v050 ? 4075 : 4096);
  assert.equal(reject.observe,v050 ? 21 : 10);
  const decline=compare('4096 nonmatching signatures',big,{
    options:full,trigger:'dense',stress:true,expected:'FAIL'});
  assert.equal(decline.observe,4106);
  for(const x of [reject,decline]){
    assert.equal(x.report.attempts,4096);
    assert.equal(x.report.budgetHit,true);
  }
  compare('immutable length domain',big,{policy:'length',trigger:'single',options:full,
    stress:true,expected:'FAIL'});
  compare('wide JSON siblings',Buffer.from(JSON.stringify(['X',...Array(1024).fill(0)])),
    {trigger:'marker',policy:'array',options:{...full,jsonMode:true},stress:true,expected:'FAIL'});
  if (stats.cases%32) checkpoint();
  const trace={version:1,seed,stride:32,baseline:stats.bridges.before,groups};
  if (golden) assert.deepStrictEqual(trace,golden);
  else save('checkpoints.json',trace);
  stats.traceSHA256=createHash('sha256').update(JSON.stringify(trace)).digest('hex');
  stats.traceGroups=groups.length;
  stats.mode=playback?'golden':'paired';
  stats.status='PASS';
  save('step-compat.json',stats);
  console.log(JSON.stringify(stats));
} catch(error){
  save('step-compat-failure.json',{seed,...current,mismatch,error:String(error),stats});
  console.error(String(error));process.exitCode=1;
}
