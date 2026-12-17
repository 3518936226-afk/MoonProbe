import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {pathToFileURL} from 'node:url';
import {spawnSync} from 'node:child_process';
import {parseArgs} from 'node:util';
import {cpus} from 'node:os';

const {values: opts} = parseArgs({options:{
  baseline:{type:'string'}, candidate:{type:'string'}, out:{type:'string'},
  rounds:{type:'string',default:'16'}, reverse:{type:'boolean',default:false},
}});
const rounds = Number(opts.rounds);
assert.ok(opts.baseline && opts.candidate && opts.out, 'use --baseline DIR --candidate DIR --out NEW_DIR [--rounds 16] [--reverse]');
assert.ok(Number.isInteger(rounds) && rounds >= 8 && rounds <= 40 && rounds % 2 === 0, 'rounds must be even, 8 to 40');
const out = resolve(opts.out);
mkdirSync(out);
const tmp = join(out,'tmp');
mkdirSync(tmp);
const env = {...process.env, TEMP:tmp, TMP:tmp, TMPDIR:tmp, XDG_CACHE_HOME:join(tmp,'cache'),
  MOON_NO_TELEMETRY:'1', NODE_DISABLE_COMPILE_CACHE:'1'};
const read = (...p) => readFileSync(join(...p),'utf8');
const hash = data => createHash('sha256').update(data).digest('hex');
const json = (...p) => JSON.parse(read(...p));
const save = (path, obj) => writeFileSync(join(out,path),JSON.stringify(obj,null,2)+'\n');
const commit = '16926f17d9ca20920cde2ffbb94e3f97da7c00de';
const tree = 'e69a1b54a88b6a8f56f8554f584ff06747ab2983';
const sourceHash = {
  baseline:'8c37e96729a098156205aea67faa375d1c294c5d3e2188a054ce1f841df53072',
  candidate:'1d13f9e4c54d089bbd1d5351ad3d857c0acc4635ef69f8061693155fcd5762ee',
};
const before = json(opts.baseline,'preview.json');
const after = json(opts.candidate,'candidate.json');
assert.ok(before.commit === commit && after.baseline === commit && before.coreTree === tree && after.coreTree === tree);
assert.ok(before.status === 'PASS' && after.status === 'PASS' && before.verified.status === 'FAIL');
assert.equal(after.checks.js.preview.replay.status, 'PASS');
const files = ['document.mbt','error.mbt','event.mbt','limits.mbt','moon.mod','moon.pkg','parser.mbt',
  'path.mbt','scanner.mbt','span.mbt','preview/moon.pkg','preview/node.mbt','preview/preview.mbt',
  'session/moon.pkg','session/session.mbt'].sort();
const bridge = `///|
fn parse(parts : FixedArray[Bytes], apply : Bool) -> Int32 raise {
  let p = @moonstream.Parser::new()
  let view = if apply { Some(@preview.Preview::new()) } else { None }
  let mut count = 0
  for bytes in parts {
    let events = p.feed(bytes)
    count += events.length()
    if view is Some(v) {
      v.apply_all(events)
    }
  }
  let (tail, result) = p.finish()
  if view is Some(v) {
    v.apply_all(tail)
    count += v.node_count()
  }
  count + tail.length() + (if result is Completed(_) { 1 } else { 0 })
}

///|
#export_name("runBatch")
pub fn run_batch(parts : FixedArray[Bytes], apply : Bool, n : Int32) -> Int32 {
  let mut check = 0
  for _ in 0..<n {
    check += parse(parts, apply) catch { _ => abort("unexpected parse error") }
  }
  check
}

///|
fn snapshot(parts : FixedArray[Bytes]) -> Json raise {
  let parser = @moonstream.Parser::new()
  let view = @preview.Preview::new()
  let batches = []
  for bytes in parts {
    let events = parser.feed(bytes)
    view.apply_all(events)
    batches.push(events)
  }
  let (tail, result) = parser.finish()
  view.apply_all(tail)
  {
    "batches": @json.to_json(batches),
    "tail": @json.to_json(tail),
    "result": @json.to_json(result),
    "preview": @json.to_json(view.lookup(@moonstream.Path::root())),
  }
}

///|
#export_name("trace")
pub fn trace(parts : FixedArray[Bytes]) -> String {
  let report = snapshot(parts) catch { _ => abort("unexpected trace error") }
  report.stringify()
}
`;
function launch(folder, args) {
  const p = spawnSync('moon',args,{cwd:folder, env, encoding:'utf8', timeout:120000, windowsHide:true});
  if (p.error) throw p.error;
  assert.equal(p.status,0,p.stderr+p.stdout);
  return p.stdout.trim();
}
const buildArgs = ['build','bridge','--target','js','--release','--frozen'];
const programs = {}, generated = {};
const variants = opts.reverse ? ['candidate','baseline'] : ['baseline','candidate'];
for (const label of variants) {
  const folder = join(out,label);
  const hashes = {};
  for (const file of files) {
    const text = read(opts[label],'upstream',file).replaceAll('\r\n','\n');
    hashes[file] = hash(text);
    const dest = join(folder,'upstream',file);
    mkdirSync(dirname(dest),{recursive:true});
    writeFileSync(dest,text);
  }
  assert.equal(hash(JSON.stringify(hashes)),sourceHash[label],label+' is not the pinned source');
  const expected = label === 'baseline' ? after.before : after.after;
  for (const file of ['parser.mbt','scanner.mbt']) assert.equal(hashes[file],expected[file]);
  const lib = join(folder,'bridge');
  mkdirSync(lib);
  writeFileSync(join(folder,'moon.work'),'members = ["./upstream", "./bridge"]\n');
  writeFileSync(join(lib,'moon.mod'),'name = "example/bench"\nversion = "0.1.0"\nimport { "trail-it/moonstream@0.1.1", }\n');
  writeFileSync(join(lib,'moon.pkg'),`import {
  "trail-it/moonstream",
  "trail-it/moonstream/preview",
  "moonbitlang/core/json",
}
pkgtype(kind: "foreign_library")
options(link: { "js": { "format": "esm" } })
supported_targets = "js"
`);
  writeFileSync(join(lib,'bridge.mbt'),bridge);
  launch(folder,buildArgs);
  const data = readFileSync(join(folder,'_build/js/release/build/example/bench/bench.js'));
  const module = join(folder,'parser.mjs');
  writeFileSync(module,data);
  generated[label] = hash(data);
  programs[label] = await import(pathToFileURL(module));
}

// Every element is one encoded scalar. Construct expected text and exclusive
// byte ends before timing, without consulting either MoonStream parser.
function fixture(name, atoms, repeat, width=0, tail='"', apply=false, extraFirst=0) {
  const tokens = atoms.map(raw => ({value:JSON.parse('"'+raw+'"'), n:Buffer.byteLength(raw)}));
  const body = atoms.join('').repeat(repeat);
  const value = JSON.parse('"'+body+'"');
  const source = '"'+body+tail;
  const input = Buffer.from(source);
  const size = width || input.length;
  const parts = [];
  for (let i=0; i<input.length;) {
    const stop=i+size+(i===0?extraFirst:0);
    parts.push(input.subarray(i,stop));
    i=stop;
  }
  const complete = tail === '"';
  const chunks = [];
  const path = {segments:[]};
  let boundary=0, end=1, at=0;
  for (const part of parts) {
    boundary += part.length;
    let delta = '';
    while (at < repeat*tokens.length) {
      const token = tokens[at % tokens.length];
      if (end+token.n > boundary) break;
      delta += token.value;
      end += token.n;
      at++;
    }
    const batch = [];
    if (delta) batch.push(['StringDelta',{path,text:delta,span:{start:0,end}}]);
    if (complete && boundary === input.length)
      batch.push(['ValueComplete',{path,value:['String',value],span:{start:0,end:input.length}}]);
    chunks.push(batch);
  }
  const expected = complete ? ['Complete',{value:['String',value]}] : ['IncompleteString',{text:value}];
  const traces = {}, checks = {}, events = {};
  for (const label of variants) {
    const trace = traces[label] = JSON.parse(programs[label].trace(parts));
    assert.deepEqual(trace.tail,[]);
    if (complete) assert.deepEqual(trace.result,['Completed',{text:source,byte_length:input.length}]);
    else {
      assert.equal(trace.result[0],'Incomplete');
      assert.equal(trace.result[1].pos,input.length);
    }
    events[label] = trace.batches.flat().length;
    checks[label] = events[label] + Number(complete) + Number(apply && trace.preview !== 'Missing');
    assert.equal(programs[label].runBatch(parts,apply,1),checks[label]);
  }
  const {baseline:a,candidate:b} = traces;
  assert.deepEqual(a.result,b.result);
  assert.deepEqual(b.preview,expected);
  assert.deepEqual(b.batches,chunks);
  assert.deepEqual(a.batches.flat().filter(e=>e[0]!=='StringDelta'),
                   b.batches.flat().filter(e=>e[0]!=='StringDelta'));
  const initial = a.batches.flat().filter(e=>e[0]==='StringDelta').map(e=>e[1].text).join('');
  const changed = a.batches.filter((row,i)=>JSON.stringify(row)!==JSON.stringify(chunks[i])).length;
  let kind = changed ? 'delivery' : 'identical';
  if (tail.startsWith('\\')) {
    // These deliberately unfinished escapes all follow at least one complete
    // scalar in the last feed. The old reader kept that last delta pending.
    const withheld = chunks.at(-1)[0][1].text;
    assert.equal(initial+withheld,value);
    assert.deepEqual(a.preview,initial ? ['IncompleteString',{text:initial}] : 'Missing');
    kind='restored';
  } else {
    assert.equal(initial,value);
    assert.deepEqual(a.preview,expected);
  }
  const info = {name, bytes:input.length, chunkBytes:width||null, firstChunkBytes:parts[0].length, feeds:parts.length,
    mode:apply?'parser+preview':'parser', kind, finish:b.result[0], events, changedBatches:changed,
    textUnits:{baseline:initial.length,candidate:value.length},inputSHA256:hash(input)};
  return {info, parts, apply, checks};
}
const plain = [...'abcdefgh'];
const dense = ['\\n','\\t','\\u0041','\\"','\\\\','\\uD834\\uDD1E'];
// One encoded block is 32 bytes. With the opening quote, a 32-byte
// first feed falls inside the final escape. A 33-byte first feed aligns it.
const block = [...dense,'\\u0041'];
const cases = [
  fixture('short', [...'ok'],1),
  fixture('short-escape',['a','\\n','b'],1),
  fixture('plain-8k',plain,1024),
  fixture('escapes-8k',dense,315),
  fixture('utf8-8k',['a','雪','😀'],1024),
  fixture('ascii-feed-64',plain,512,64),
  fixture('ascii-feed-1',plain,32,1),
  fixture('plain-preview',plain,512,64,'"',true),
  fixture('open-string',plain,512,0,''),
  fixture('utf8-feed-31',['a','雪','😀'],512,31),
  fixture('escape-aligned',block,128,32,'"',false,1),
  fixture('escape-feed-32',block,128,32),
  fixture('aligned-preview',block,128,32,'"',true,1),
  fixture('escape-preview',block,128,32,'"',true),
  fixture('mixed-preview',block,128,31,'"',true),
  fixture('trailing-slash',['a'],1,0,'\\',true),
  fixture('partial-hex',plain,512,0,'\\u12',true),
  fixture('partial-hex-feed',plain,512,64,'\\u12',true),
];
for (const [x,y] of [['escape-aligned','escape-feed-32'],['aligned-preview','escape-preview']]) {
  const a=cases.find(c=>c.info.name===x).info, b=cases.find(c=>c.info.name===y).info;
  assert.equal(a.inputSHA256,b.inputSHA256);
  assert.equal(a.feeds,b.feeds);
  assert.equal(a.kind,'identical');
  assert.equal(b.kind,'delivery');
}
save('semantics.json',cases.map(c=>c.info));

function batch(test,label,n) {
  const fn=programs[label].runBatch;
  const start=process.hrtime.bigint();
  const sum=fn(test.parts,test.apply,n);
  const ns=Number(process.hrtime.bigint()-start);
  assert.equal(sum,n*test.checks[label]);
  return ns;
}
function q(values,p) {
  const v=[...values].sort((a,b)=>a-b);
  const pos=(v.length-1)*p;
  const lo=Math.floor(pos);
  return v[lo]+(v[Math.ceil(pos)]-v[lo])*(pos-lo);
}
const median = v=>q(v,.5);
const stats = v=>({p25:q(v,.25),p50:median(v),p75:q(v,.75)});
const target=20_000_000;
const clamp = n=>Math.max(1,Math.min(200000,Math.round(n)));
for (const test of cases) {
  const preheat=clamp(64000/test.info.bytes);
  for (const label of variants) batch(test,label,preheat);
  let n=clamp(120000/test.info.bytes);
  const samples=[];
  for (let i=0;i<4;i++) {
    const pair=variants.map((_,k)=>batch(test,variants[(k+i)%2],n)/n);
    samples.push(...pair);
    n=clamp(target/median(samples.slice(-4)));
  }
  test.n=n;
  test.raw=[];
}
// Rotate the case order and balance which implementation goes first.
// All measured calls use the same prebuilt buffers and number of parses.
for (let r=0;r<rounds;r++) {
  for (let j=0;j<cases.length;j++) {
    const i=(r*7+j)%cases.length;
    const test=cases[i], n=test.n;
    const first=variants[(r+i)%2], second=variants[(r+i+1)%2];
    const a=batch(test,first,n), b=batch(test,second,n);
    test.raw.push({round:r+1,first,[first]:a,[second]:b});
  }
}
function summarize({info,raw,n}) {
  const ratio = s=>s.candidate/s.baseline;
  const medByFirst=Object.fromEntries(variants.map(label=>
    [label,median(raw.filter(s=>s.first===label).map(ratio))]));
  return {...info, iterations:n, baselineUs:stats(raw.map(s=>s.baseline/n/1000)),
    candidateUs:stats(raw.map(s=>s.candidate/n/1000)), ratio:stats(raw.map(ratio)),
    medianByFirst:medByFirst, slowerPairs:raw.filter(s=>ratio(s)>1).length, rawBatchNs:raw};
}
const rows=cases.map(summarize);
const report={status:'PASS', meaning:'The semantic checks passed. Timings are descriptive only.',
  commit,tree,sourceHash,generated,bridgeSHA256:hash(bridge),buildArgs,
  runtime:{node:process.version, v8:process.versions.v8, platform:process.platform, arch:process.arch,
    cpu:cpus()[0]?.model, moon:launch(out,['version','--all']).split('\n').filter(s=>/^moon(c)? /.test(s)).map(s=>s.split(')')[0]+')')},
  rounds,targetBatchMs:target/1e6,importOrder:variants,rows};
save('performance.json',report);
const pct=r=>((r-1)*100).toFixed(1)+'%';
const lines=[
  '# MoonStream JS preview experiment','',
  'One process ran both release builds. Each paired round used the same pre-split bytes, a fresh parser per parse, and the same iteration count. Signs show candidate time relative to baseline. Positive means slower.',
  '',
  '| Case | Output | Events old / new | Baseline µs | Candidate µs | Paired median | Paired IQR |',
  '|---|---|---:|---:|---:|---:|---:|',
  ...rows.map(r=>['',r.name,r.kind,r.events.baseline+' / '+r.events.candidate,
    r.baselineUs.p50.toFixed(2),r.candidateUs.p50.toFixed(2),pct(r.ratio.p50),
    pct(r.ratio.p25)+' to '+pct(r.ratio.p75),''].join('|')),
  '',
  'Only identical rows deliver the same events per feed. Delivery rows change batching or spans, with matching final text. Restored rows recover missing text at an unfinished escape. Compare each separately.',
  '',
  'The model checks each candidate delta, byte range and terminal value before timing. JSON encoding, byte splitting, I/O and assertions are outside timed batches. Timings include parser construction, feed and finish. Preview rows also apply events.',
  '',
  'The two aligned rows start with 33 bytes. Their matched escape rows start with 32. Subsequent full feeds have 32 bytes in both plans. These four cases use identical source bytes and equal feed counts. The mixed row uses a 31-byte stride.',
  '',
  'Inspect both first-run orders and raw samples in performance.json. Repeat with --reverse before drawing conclusions. This is a local candidate on synthetic string inputs.',
];
writeFileSync(join(out,'performance.md'),lines.join('\n')+'\n');
console.log(JSON.stringify({status:report.status,rounds,cases:rows.length,
  percentByCase:Object.fromEntries(rows.map(r=>[r.name,pct(r.ratio.p50)]))}));
