import assert from 'node:assert/strict';
import { getEventListeners } from 'node:events';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { setImmediate as tick } from 'node:timers/promises';
import { replayCutsAsync as replay, check, checkAsync, checkPrefixes, checkPrefixesAsync,
         verifyWitness, verifyWitnessAsync } from './stream-probe.mjs';
import * as raw from '../_build/js/release/build/cmd/streambridge/streambridge.js';

const bytes = Uint8Array.of(0xE2, 0x82, 0xAC);
const cuts = [1,2], good = () => ({code:'OK', value:'€', events:['ready','done']});
const tests = [];
async function test(name, f) {
  await f();
  tests.push(name);
}
function deadline(p) {
  let timer;
  const over = new Promise((_,reject) => {
    timer = setTimeout(() => reject(new Error('observer not cancelled')), 1000);
  });
  return Promise.race([p, over]).finally(() => clearTimeout(timer));
}
const eq = assert.deepStrictEqual;
await test('sync baseline and empty plan', async () => {
  eq(await replay(bytes, cuts, good), {status:'PASS'});
  let n = 0;
  eq(await replay(new Uint8Array(), [], () => { n++; return good(); }), {status:'PASS'});
  eq(n,2);
});
await test('one in flight, snapshots and input detachment', async () => {
  let active = 0;
  const plans = [], original = bytes.slice(), originalCuts = cuts.slice();
  const events = [];
  const task = replay(original, originalCuts, async (b,c) => {
    eq(++active, 1);
    await tick();
    eq(b,bytes);
    plans.push(c.slice());
    events.length = 0;
    events.push(c.length ? 'split' : 'whole');
    c.push(999);
    b.fill(0);
    active--;
    return {...good(), events};
  });
  original.fill(0);
  originalCuts.length = 0;
  eq(await task, {status:'FAIL', difference:{kind:'EVENT', event:0, control:'OK', observed:'OK',
    expectedItem:'whole', actualItem:'split'}});
  eq(plans,[[],[],cuts,cuts]);
  eq(active,0);
});
await test('synchronous array snapshot precedes queued mutation', async () => {
  const r = await replay(bytes, cuts, (_,c) => {
    const o = good();
    if (c.length) queueMicrotask(() => o.events.push('late'));
    return o;
  });
  eq(r.status,'PASS');
});
for (const withSignal of [false,true]) {
  await test('snapshot before a subsequent microtask clears resolved events, signal='+withSignal,async()=>{
    const data=Buffer.from('ab');
    const sample=c=>({code:'OK',value:'v',events:c.length?['extra']:[]});
    const borrowed=(_,c)=>new Promise(resolve=>setImmediate(()=>{
      const o=sample(c);
      resolve(o);
      queueMicrotask(()=>o.events.length=0);
    }));
    const options=withSignal?{signal:new AbortController().signal}:{};
    const w=check(data,(_,c)=>sample(c));
    eq(w.difference.kind,'EVENT_COUNT');
    eq(await checkAsync(data,borrowed,options),w);
    eq((await checkPrefixesAsync(data,borrowed,options)).finding,w);
    eq((await replay(data,[1],borrowed,options)).difference,w.difference);
    eq((await verifyWitnessAsync(JSON.stringify(w),borrowed,options)).status,'FAIL');
  });
}
await test('thenable and event-count signature', async () => {
  const r = await replay(bytes,cuts,(_,c)=>({then(resolve) {
    resolve({...good(),events:c.length ? ['ready'] : good().events});
  }}));
  eq(r.difference,{kind:'EVENT_COUNT',event:1,control:'OK',observed:'OK',
                   expectedItem:'done',actualItem:null});
});
await test('one-shot frame FFI', () => {
  const f = raw.startReplay(bytes,Int32Array.from(cuts));
  eq(f.done,false);
  assert(f.bytes instanceof Uint8Array && Array.isArray(f.cuts));
  const g = f.send(['OK','€']);
  eq(JSON.parse(f.send(['OK','€']).raw).status,'ERROR');
  eq(JSON.parse(g.send(['OK','€']).send(['OK','€']).send(['OK','€']).raw),{status:'PASS'});
});
for (const changed of [2,4]) {
  await test('unstable on sample '+changed, async () => {
    let calls = 0;
    const r = await replay(bytes,cuts,async () => ({...good(),value:++calls===changed?'!':'€'}));
    eq(r,{status:'UNSTABLE'});
    eq(calls,changed);
  });
}
await test('validation before first observer', async () => {
  let n = 0;
  const obs = () => { n++; return good(); };
  for (const c of [[0],[1,1],[2,1],[3],[2.1],[1e30],['1'],[undefined],null])
    await assert.rejects(replay(bytes,c,obs),RangeError);
  for (const options of [[],null,{observe:good},{signal:{}},{signal:null}])
    await assert.rejects(replay(bytes,cuts,obs,options),TypeError);
  await assert.rejects(replay(Uint8Array.from({length:4097}),cuts,obs), RangeError);
  eq(n,0);
});
await test('invalid response never passes', async () => {
  for (const value of [null,{}, { ...good(), code: 1 }, {...good(), value:'\uD800'},
    {...good(),events:['\uDFFF']}, {...good(),events:Array(2)}])
    await assert.rejects(replay(bytes,cuts,async () => value),TypeError);
});
await test('pre-abort never invokes observer', async () => {
  const ac = new AbortController(), reason = new Error('stop');
  ac.abort(reason);
  let n = 0;
  await assert.rejects(replay(bytes,cuts,()=>{ n++; return good(); }, {signal:ac.signal}),e=>e===reason);
  eq(n,0);
});
for (const mode of ['throw','reject','syncAbort','microtaskAbort','abortReject','pending']) {
  for (let at=1;at<=4;at++) {
    await test(mode+' sample '+at, async () => {
      const ac = new AbortController(), reason = new Error(mode);
      let calls = 0, late;
      const task = replay(bytes,cuts,(_,__,signal) => {
        eq(signal,ac.signal);
        if (++calls !== at) return good();
        if (mode === 'throw') throw reason;
        if (mode === 'reject') return Promise.reject(reason);
        if (mode === 'syncAbort') { ac.abort(reason); return good(); }
        if (mode === 'microtaskAbort') { queueMicrotask(() => ac.abort(reason)); return good(); }
        if (mode === 'abortReject') { ac.abort(reason); return Promise.reject(new Error('late')); }
        signal.addEventListener('abort',e=>e.stopImmediatePropagation(),{once:true});
        late = Promise.withResolvers();
        setImmediate(() => ac.abort(reason));
        return late.promise;
      }, {signal:ac.signal});
      await assert.rejects(deadline(task),e=>e===reason);
      if (late) {
        if (at%2) late.resolve(good());
        else late.reject(new Error('late'));
      }
      await tick();
      eq(calls,at);
      eq(getEventListeners(ac.signal,'abort').length,0);
    });
  }
}
await test('cancel from final normalization getter', async () => {
  const ac = new AbortController();
  let n=0;
  await assert.rejects(replay(bytes,cuts,()=>({
    ...good(), get events() { if (++n===4) ac.abort(); return []; }
  }), {signal:ac.signal}), {name:'AbortError'});
  eq(n,4);
});
await test('simultaneous independent sessions',async()=>{
  const answers=await Promise.all(Array.from({length:48},(_,i)=>replay(bytes,cuts,async(_,c)=>{
    await tick();
    return {...good(),value:String(i+(i%2&&c.length?1:0))};
  })));
  for(let i=0;i<answers.length;i++) eq(answers[i].status,i%2?'FAIL':'PASS');
});
await test('sync check retains synchronous-only guards',async () => {
  assert.throws(()=>check(bytes,async()=>{throw new Error('late')}),TypeError);
  eq(check(bytes,good).status,'PASS');
  await tick();
});

// Captured from the synchronous bridge before Step-based search. Keep this
// constant independent of the current scheduler and shrinker.
const saved = JSON.stringify({
  format:1, status:'FAIL', checked:1, covered:2, singles:0, exhaustive:false,
  pairwise:false, pairwiseComplete:false, original:'4oKs', originalCuts:[1,2],
  bytes:'4oKs', cuts:[2], difference:{kind:'EVENT_COUNT', event:1, control:'OK',
    observed:'OK', expectedItem:'done', actualItem:null}, attempts:1, budgetHit:false, seed:20261213
});
const drop = (_,c) => c.length ? {...good(), events:['ready']} : good();
await test('persisted v1 witness, including partial fixes',async()=>{
  for (const [observer,status] of [
    [drop,'FAIL'], [good,'PASS'],
    [(b,c)=>c.length>1?drop(b,c):good(),'FAIL'],
    [(b,c)=>c.length===1?drop(b,c):good(),'FAIL'],
    [(_,c)=>({...good(),code:c.length?'BAD':'OK'}),'CHANGED'],
  ]) {
    const r=await verifyWitnessAsync(saved,async (b,c)=>observer(b,c));
    eq(r,verifyWitness(saved,observer));
    eq(r.status,status);
  }
});
await test('witness verification rejects invalid input before callbacks',async()=>{
  let observed=0;
  const obs=()=>{observed++;return good()};
  for (const raw of ['{}','\ud800','{"format":1,'+saved.slice(1),
      saved.replace('"cuts":[2]','"cuts":[0]'),saved.replace('"bytes":"4oKs"','"bytes":"YWJj"')]) {
    await assert.rejects(verifyWitnessAsync(raw,obs),e=>e instanceof TypeError || e instanceof RangeError);
  }
  await assert.rejects(verifyWitnessAsync(saved,obs,{domain:()=>false}),RangeError);
  eq(observed,0);
});
const APIs = [
  ['check', (observe,opt)=>checkAsync(bytes,observe,opt), f=>check(bytes,f)],
  ['prefixes', (observe,opt)=>checkPrefixesAsync(bytes,observe,opt), f=>checkPrefixes(bytes,f)],
  ['verify', (observe,opt)=>verifyWitnessAsync(saved,observe,opt), f=>verifyWitness(saved,f)],
];
for (const [label,fn,sync] of APIs) {
  await test(label+' shares validation and synchronous domains',async()=>{
    let calls=0;
    const observer=()=>{calls++;return good()};
    for (const options of [[],null,{domain:42},{domain:async()=>false},{domain:()=>1},
        {domain:async()=>{throw null}},{signal:{}},{typo:true},{[Symbol('extra')]:true}])
      await assert.rejects(fn(observer,options),TypeError);
    await assert.rejects(fn(observer,{domain:()=>false}),RangeError);
    const ac = new AbortController(), reason = new Error('domain cancelled');
    let domains=0;
    await assert.rejects(fn(observer,{signal:ac.signal,domain:()=>{
      domains++; ac.abort(reason); return true;
    }}),e=>e===reason);
    eq(domains,1);
    eq(calls,0);
    for (const key of ['code','value','events']) {
      const obs=()=>({...good(),[key]:key==='events'?['\udfff']:'\ud800'});
      await assert.rejects(fn(async()=>obs()),TypeError);
      assert.throws(()=>sync(obs),TypeError);
    }
  });
  await test(label+' reads getters once',async()=>{
    const counts={code:0,value:0,events:0,then:0};
    let calls=0;
    const r=await fn((b,c)=>{
      calls++;
      const o=drop(b,c);
      return {get then(){counts.then++;return resolve=>resolve({
        get code(){counts.code++;return o.code},
        get value(){counts.value++;return o.value},
        get events(){counts.events++;return o.events},
      })}};
    });
    eq(r,sync(drop));
    eq(r.status,'FAIL');
    for (const n of Object.values(counts)) eq(n,calls);
    const err=new Error('bad getter');
    await assert.rejects(fn(async()=>({get events(){throw err}})),e=>e===err);
  });
  await test(label+' abort before start and at final handoff',async()=>{
    const ac=new AbortController();
    let total=0, n=0;
    const answer=sync(()=>{total++;return good()});
    eq(answer.status,'PASS');
    const observer=async()=>{if(++n===total)ac.abort();return good()};
    await assert.rejects(fn(observer,{signal:ac.signal}),{name:'AbortError'});
    await assert.rejects(fn(observer,{signal:ac.signal}),{name:'AbortError'});
    eq(n,total);
  });
  await test(label+' never turns interrupted work into a report',async()=>{
    const reason=new Error('late');
    let n=0;
    await assert.rejects(fn(async()=>{if(++n===3) throw reason;return good()}),e=>e===reason);
    eq(n,3);
    const ac=new AbortController(), p=Promise.withResolvers();
    n=0;
    const task=fn(()=>{n++;return p.promise},{signal:ac.signal});
    ac.abort(reason);
    await assert.rejects(deadline(task),e=>e===reason);
    p.resolve(good());
    await tick();
    eq(n,1);
  });
}
await test('prefix domain and prefix-only finding',async()=>{
  const doc=Buffer.from('abcdef');
  const obs=(b,c)=> b.length===4 ? drop(b,c) : good();
  const options={seed:17,limit:8,pairwise:true,shrink:2,domain:b=>b.length%2===0};
  const prefix=await checkPrefixesAsync(doc,async(b,c)=>obs(b,c),options);
  eq(prefix,checkPrefixes(doc,obs,options));
  eq(prefix.status,'FAIL');
  eq((await checkAsync(doc,obs,options)).status,'PASS');
  const savedPrefix=JSON.stringify(prefix.finding);
  eq(verifyWitness(savedPrefix,obs,options.domain).status,'FAIL');
  eq((await verifyWitnessAsync(savedPrefix,obs,{domain:options.domain})).status,'FAIL');
  await assert.rejects(checkPrefixesAsync(doc,obs,{jsonMode:false}),TypeError);
});
await test('search parity including JSON reduction and pairwise coverage',async()=>{
  for (const [data,obs,options] of [
    [Buffer.from('{"a":1,"b":[1,2,3]}'),drop,{seed:11,limit:16,shrink:64,jsonMode:true}],
    [Buffer.alloc(4096),good,{seed:-2147483648,limit:16,pairwise:true,shrink:0}],
    [Buffer.from('abcdef'),drop,{domain:b=>{const ok=b.length>=2;b.fill(0);return ok}}],
  ]) {
    const trace=[];
    const search=async (b,c)=>{trace.push([Buffer.from(b).toString('hex'),c.slice()]);return obs(b,c)};
    const r=await checkAsync(data,search,options);
    let n=0;
    eq(r,check(data,(b,c)=>{eq([Buffer.from(b).toString('hex'),c],trace[n++]);return obs(b,c)},options));
    eq(n,trace.length);
    if(r.status==='FAIL') {
      const text=JSON.stringify(r);
      eq(verifyWitness(text,obs).status,'FAIL');
      eq(await verifyWitnessAsync(text,obs),verifyWitness(text,obs));
    }
  }
});
await test('independent simultaneous searches and aborts',async()=>{
  const tasks = Array.from({length:24},async(_,i)=>{
    const signal=new AbortController();
    const task=checkAsync(bytes,async(_,c)=>{
      await tick();
      return {...good(),value:String(i+(i%2&&c.length?1:0))};
    },{signal:signal.signal});
    if(i%3===0){signal.abort();await assert.rejects(task,{name:'AbortError'})}
    else eq((await task).status,i%2?'FAIL':'PASS');
  });
  await Promise.all(tasks);
});
await test('long search yields to timer-based cancellation',async()=>{
  const ac=new AbortController(), data=Buffer.alloc(15);
  let calls=0;
  const timer=setTimeout(()=>ac.abort(),0);
  try {
    await assert.rejects(checkAsync(data,()=>{calls++;return good()},{limit:8192,signal:ac.signal}),
                         {name:'AbortError'});
    assert(calls>0 && calls<8192);
  } finally {clearTimeout(timer)}
});
await test('maximum budget does not recurse on the host stack',async()=>{
  const r=await checkAsync(Buffer.alloc(15),good,{seed:2147483647,limit:8192});
  eq(r.checked,8192);
  eq(r.status,'PASS');
});

const summary = {status:'PASS', node:process.version, checks:tests.length, pendingAbortPositions:4,
  concurrentReplays:48, concurrentSearches:24, maxPlans:8192, oneShot:true,
  strictRejections:process.execArgv.includes('--unhandled-rejections=strict')};
if (process.argv[2]) {
  mkdirSync(process.argv[2],{recursive:true});
  writeFileSync(join(process.argv[2],'async-test.json'),JSON.stringify({...summary,tests},null,2)+'\n');
}
console.log(JSON.stringify(summary));
