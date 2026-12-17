// Offline end-to-end comparison of the MoonBit Reference reducers via one JS bridge.
// node reference-performance.mjs --before <r5> --after <r6> --out <new directory>
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {cpus} from 'node:os';
import {spawnSync} from 'node:child_process';
import {readFileSync,writeFileSync,mkdirSync,readdirSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {parseArgs} from 'node:util';

const {values:args} = parseArgs({options:{
  before:{type:'string'}, after:{type:'string'}, out:{type:'string'},
  rounds:{type:'string',default:'12'}, seconds:{type:'string',default:'90'},
  reverse:{type:'boolean', default:false}, measure:{type:'boolean', default:false},
}});
assert.ok(args.before && args.after && args.out,'need --before DIR --after DIR --out NEW_DIR');
const out=resolve(args.out), rounds=Number(args.rounds), seconds=Number(args.seconds);
assert.ok(Number.isInteger(rounds) && rounds>=4 && rounds<=24 && !(rounds%2));
assert.ok(Number.isInteger(seconds) && seconds>=15 && seconds<=180);
const labels=args.reverse ? ['r6','r5'] : ['r5','r6'];
const sha=data=>createHash('sha256').update(data).digest('hex');
const read=file=>readFileSync(file);
const save=(name,data)=>writeFileSync(join(out,name),JSON.stringify(data,null,2)+'\n');
const dir=label=>join(out,label);
const build=['build','cmd/streambridge','--target','js','--release','--frozen'];
if (!args.measure) {
  mkdirSync(out);
  const temp=join(out,'tmp');
  mkdirSync(temp);
  const env={...process.env,TEMP:temp,TMP:temp,TMPDIR:temp,NODE_DISABLE_COMPILE_CACHE:'1',
    XDG_CACHE_HOME:join(temp,'cache'),MOON_NO_TELEMETRY:'1'};
  const sdk=spawnSync('moon',['version','--all'],{cwd:out,env,windowsHide:true,encoding:'utf8',timeout:10000});
  assert.equal(sdk.status,0,'use the pinned MoonBit SDK on PATH');
  const source={}, artifacts={};
  writeFileSync(join(out,'package.json'),'{"type":"module"}\n');
  for (const label of labels) {
    source[label]={};
    function copy(base,name) {
      const data=read(join(base,name));
      const dest=join(dir(label),name);
      mkdirSync(dirname(dest),{recursive:true});
      writeFileSync(dest,data);
      source[label][name]=sha(data);
    }
    const sourceDir=label==='r5'?args.before:args.after;
    copy(sourceDir,'moon.mod');
    for (const pkg of ['engine','stream','cmd/streambridge']) {
      const base=pkg==='cmd/streambridge'?args.before:sourceDir;
      for (const name of readdirSync(join(base,pkg)).sort()) {
        if (name==='moon.pkg' || (name.endsWith('.mbt') && !/_(wb)?test\.mbt$/.test(name)))
          copy(base,pkg+'/'+name);
      }
    }
    copy(args.before,'scripts/stream-probe.mjs');
    const b=spawnSync('moon',build,{cwd:dir(label),env,windowsHide:true,timeout:90000});
    if (b.error) throw b.error;
    assert.equal(b.status,0,String(b.stderr));
    artifacts[label]=sha(read(join(dir(label),'_build/js/release/build/cmd/streambridge/streambridge.js')));
  }
  const keys=[...new Set([...Object.keys(source.r5),...Object.keys(source.r6)])];
  const difference=keys.filter(k=>source.r5[k]!==source.r6[k]).sort();
  assert.deepEqual(difference,['stream/check.mbt','stream/exact.mbt','stream/reference.mbt'],'unrelated production source change');
  const moon=sdk.stdout.split('\n').filter(s=>/^moon(c)? /.test(s)).map(s=>s.split(')')[0]+')');
  save('sources.json',{source,artifacts,difference,build,moon});
  // Hard elapsed bound for the single measurement process, including warmup.
  const p=spawnSync(process.execPath,['--max-old-space-size=512',fileURLToPath(import.meta.url),
    ...process.argv.slice(2),'--measure'],{env,encoding:'utf8',windowsHide:true,timeout:seconds*1000});
  if (p.error) throw p.error;
  assert.equal(p.status,0,p.stderr);
  process.stdout.write(p.stdout);
  process.exit(0);
}
const lib={};
for (const label of labels)
  lib[label]=await import(pathToFileURL(join(dir(label),'scripts/stream-probe.mjs')));

// Synthetic failure conditions. Their shortest witnesses follow directly
// from the byte threshold and the number of boundaries required.
const fixtures=[];
const repeated=n=>Buffer.alloc(n,65);
const distinct=n=>Buffer.from(Array.from({length:n},(_,i)=>i%251));
const dense=n=>Array.from({length:n-1},(_,i)=>i+1);
const spaced=(n,m)=>Array.from({length:m},(_,i)=>Math.floor(n*(i+1)/(m+1)));
function add(name, input, cuts, shrink, optimum, fails, policy='any') {
  fixtures.push({name,input,cuts,shrink,optimum,fails,policy});
}
const full=n=>data=>data.length===n;
const anyByte=data=>data.length>0;
const needsAB=(d,c)=>c.length>0 && d.some((b,i)=>b===65 && d[i+1]===66);
add('repeat-12',repeated(12),[],128,[1,0],anyByte);
add('repeat-12-full',repeated(12),[],4096,[12,0],full(12));
add('distinct-7-full',distinct(7),[],128,[7,0],full(7));
add('distinct-8-full',distinct(8),[],128,[8,0],full(8));
add('distinct-12-full',distinct(12),[],4096,[12,0],full(12));
add('ab-11',Buffer.from('ABA'),[1,2],11,[2,1],needsAB);
add('ab-12',Buffer.from('ABA'),[1,2],12,[2,1],needsAB);
add('dense-7',repeated(7),dense(7),128,[3,2],(_,c)=>c.length>=2);
add('sparse-7',repeated(7),[2,5],128,[3,2],(_,c)=>c.length>=2);
add('dense-7-full',repeated(7),dense(7),128,[7,6],(d,c)=>d.length===7 && c.length===6);
add('repeat-128-early',repeated(128),[],128,[1,0],anyByte);
add('repeat-128-full',repeated(128),[],128,[128,0],full(128));
add('repeat-128-gap',repeated(128),[],128,[1,0],d=>d.length===1 || d.length===128);
add('fixed-128-7',distinct(128),spaced(128,7),128,[128,7],(_,c)=>c.length===7,'fixed');
add('fixed-128-8',distinct(128),spaced(128,8),128,[128,8],(_,c)=>c.length===8,'fixed');
add('mixed-4096-128',distinct(4096),[],128,[4096,0],full(4096));
add('repeat-4096-early',repeated(4096),[],4096,[1,0],anyByte);
add('repeat-4096-full',repeated(4096),[],4096,[4096,0],full(4096));
add('domain-4096-full',repeated(4096),[],4096,[4096,0],anyByte,'only-full');
add('fixed-4096-early',distinct(4096),spaced(4096,12),4096,[4096,0],()=>true,'fixed');
add('fixed-4096-full',distinct(4096),spaced(4096,12),4096,[4096,12],(_,c)=>c.length===12,'fixed');

const ok={code:'OK',value:'',events:[]};
const hit={code:'DIFF',value:'',events:[]};
function adapters(f,count) {
  const judge=(d,c)=>f.fails(d,c)?hit:ok;
  const allow=f.policy==='only-full'?full(f.input.length):()=>true;
  const spec={id:'bench/'+f.name,expected:count ? d=>{
    count.expected++;count.expectedBytes+=d.length;return ok;
  } : ()=>ok};
  if (f.policy!=='fixed') spec.domain=count ? d=>{ count.domain++; return allow(d); } : allow;
  const observe=count ? (d,c)=>{count.observe++;count.observeBytes+=d.length;return judge(d,c);} : judge;
  return {observe,spec,options:{cuts:f.cuts,shrink:f.shrink}};
}
function invoke(api,f,hooks) {
  return api.compare(f.input,hooks.observe,hooks.spec,hooks.options);
}
function characterize(api,f) {
  const calls={expected:0,observe:0,domain:0,expectedBytes:0,observeBytes:0};
  const proof=invoke(api,f,adapters(f,calls));
  assert.equal(proof.status,'FAIL');
  assert.equal(proof.reference,'bench/'+f.name);
  assert.ok(proof.attempts<=f.shrink);
  const bytes=Buffer.from(proof.bytes,'base64');
  const solution=[bytes.length,proof.cuts.length];
  const optimal=solution[0]===f.optimum[0] && solution[1]===f.optimum[1];
  assert.ok(solution[0]>f.optimum[0] || (solution[0]===f.optimum[0] && solution[1]>=f.optimum[1]));
  assert.ok(!proof.minimal || optimal,'incorrect minimum for '+f.name);
  assert.ok(f.fails(bytes,proof.cuts));
  assert.equal(calls.expected,calls.observe);
  assert.equal(calls.expectedBytes,calls.observeBytes);
  const row={solution,cuts:proof.cuts,optimal,certified:proof.minimal,attempts:proof.attempts,
    budgetHit:proof.budgetHit,calls,sha256:sha(bytes)};
  if (bytes.length<=20) row.hex=bytes.toString('hex');
  return {proof,row};
}
const tests=[];
const evidence=[];
for (const f of fixtures) {
  const results={}, hooks=adapters(f,null);
  for (const label of labels) {
    const {row,proof}=characterize(lib[label],f);
    assert.deepEqual(invoke(lib[label],f,hooks),proof);
    for (const other of labels) {
      const replay=lib[other].verifyComparison(JSON.stringify(proof),hooks.observe,hooks.spec);
      assert.equal(replay.status,'FAIL');
      assert.deepEqual(replay.original,proof.difference);
      assert.deepEqual(replay.reduced,proof.difference);
      assert.equal(lib[other].verifyComparison(JSON.stringify(proof),()=>ok,hooks.spec).status,'PASS');
    }
    results[label]=row;
  }
  const info={name:f.name,bytes:f.input.length,cuts:f.cuts,budget:f.shrink,policy:f.policy,
    optimum:f.optimum,r5:results.r5,r6:results.r6};
  tests.push({f,hooks,info,rounds:[],n:1});
  evidence.push(info);
}
save('quality.json',evidence);

// Timing uses separate hooks with no counters, replay or per-callback logging.
function batch(t,label,n) {
  const fn=lib[label].compare;
  const {input}=t.f, {observe,spec,options}=t.hooks;
  let total=0;
  const start=process.hrtime.bigint();
  for (let k=0;k<n;k++) {
    const r=fn(input,observe,spec,options);
    total += r.attempts + r.bytes.length + r.cuts.length + Number(r.minimal);
  }
  const elapsed=Number(process.hrtime.bigint()-start);
  const row=t.info[label];
  const expected=row.attempts+4*Math.ceil(row.solution[0]/3)+row.solution[1]+Number(row.certified);
  assert.equal(total,n*expected);
  return elapsed;
}
function quantile(values,p) {
  const v=[...values].sort((a,b)=>a-b);
  const pos=(v.length-1)*p;
  const lo=Math.floor(pos);
  return v[lo]+(v[Math.ceil(pos)]-v[lo])*(pos-lo);
}
const stats=v=>({p25:quantile(v,.25),p50:quantile(v,.5),p75:quantile(v,.75)});
const targetNs=10000000;
for (const t of tests) {
  const pilot=[];
  // A common batch size keeps invocation counts equal even for asymmetric cases.
  for (let j=0;j<3;j++) {
    const a=batch(t,labels[j%2],t.n);
    const b=batch(t,labels[(j+1)%2],t.n);
    pilot.push(Math.max(a,b)/t.n);
    t.n=Math.max(1,Math.min(2000,Math.round(targetNs/quantile(pilot,.5))));
  }
  t.limit=quantile(pilot,.5)>20000000 ? 4 : rounds;
}
for (let round=0;round<rounds;round++) {
  for (let offset=0;offset<tests.length;offset++) {
    const index=(round*5+offset)%tests.length;
    const t=tests[index];
    if (round>=t.limit) continue;
    const first=labels[(round+index)%2], last=labels[(round+index+1)%2];
    const a=batch(t,first,t.n), b=batch(t,last,t.n);
    t.rounds.push({first,[first]:a,[last]:b});
  }
}
const rows=tests.map(t=>{
  const ratio=p=>p.r6/p.r5;
  const dist=label=>stats(t.rounds.map(p=>p[label]/t.n/1e3));
  const order=label=>quantile(t.rounds.filter(p=>p.first===label).map(ratio),.5);
  return {...t.info,iterations:t.n,rounds:t.limit,
    r5Us:dist('r5'),r6Us:dist('r6'),ratio:stats(t.rounds.map(ratio)),
    medianByFirst:{r5:order('r5'),r6:order('r6')},batchNs:t.rounds};
});
const summary=Object.fromEntries(['r5','r6'].map(label=>[label,{
  certified:rows.filter(r=>r[label].certified).length,
  optimal:rows.filter(r=>r[label].optimal).length,
}]));
const metadata=JSON.parse(read(join(out,'sources.json')));
const report={status:'PASS',cases:rows.length,summary,
  runtime:{node:process.version,v8:process.versions.v8,platform:process.platform,arch:process.arch,
    cpu:cpus()[0]?.model,moon:metadata.moon},
  artifacts:metadata.artifacts, sourceSHA256:sha(read(fileURLToPath(import.meta.url))),
  order:labels,rounds,targetBatchMs:targetNs/1e6,hardLimitSeconds:seconds,rows};
save('performance.json',report);
const show=r=>r.solution.join('/')+(r.certified?'*':'');
const lines=[
  '# Reference reducer comparison','',
  'Paired medians include MoonBit search, JS callback delivery, snapshots and JSON report handling. They exclude the correctness checks, callback counters and replay. Positive ratios above 1 mean R6 took longer.',
  '',
  '| Case | Bytes / cuts R5 → R6 | Observer calls | R5 µs | R6 µs | Median ratio | Ratio IQR | Pairs |',
  '|---|---|---|---:|---:|---:|---:|---:|',
  ...rows.map(r=>['',r.name,show(r.r5)+' → '+show(r.r6),
    r.r5.calls.observe+' → '+r.r6.calls.observe,r.r5Us.p50.toFixed(1),r.r6Us.p50.toFixed(1),
    r.ratio.p50.toFixed(2),r.ratio.p25.toFixed(2)+'–'+r.ratio.p75.toFixed(2),r.rounds,''].join('|')),
  '',
  'An asterisk marks a minimum certified by the reducer. These synthetic predicates have known shortest examples. The same failure reproduces on both inputs when each report is given to either version. Changing to a matching observer clears both.',
  '',
  'Each observed call has a corresponding reference call. Domain calls are separate. See performance.json for counts and raw batch times. Slow cases use four paired rounds. Timing differences are descriptive and specific to this machine.',
];
writeFileSync(join(out,'performance.md'),lines.join('\n')+'\n');
console.log(JSON.stringify({status:report.status,cases:rows.length,summary}));
