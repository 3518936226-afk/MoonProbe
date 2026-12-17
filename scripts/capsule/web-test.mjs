// All expectations are literal Unicode strings. A bit per byte boundary
// independently enumerates the same examples as the synchronous test.
import assert from 'node:assert/strict';
import { observe as direct, fixed as directFixed } from './reader.mjs';
import { observe, fixed, domain } from './web-reader.mjs';

const examples = [
  ['', ''], ['abc', 'abc'], ['\uFEFF', ''], ['\uFEFFA', 'A'], ['A\uFEFF', 'A\uFEFF'],
  [' \uFEFF', ' \uFEFF'], ['€\uFEFF','€\uFEFF'], ['\uFEFF\uFEFF','\uFEFF'],
  ['\uFEFF\uFEFF\uFEFF', '\uFEFF\uFEFF'], ['\uFEFFA\uFEFF','A\uFEFF'],
  ['🌍\uFEFF', '🌍\uFEFF'], ['€\uFEFF12.50\n','€\uFEFF12.50\n'],
];
const cases = [];
for (const [source, expected] of examples) {
  const bytes = Buffer.from(source);
  const total = 2 ** Math.max(0, bytes.length-1);
  const failures = [];
  let disagreements = 0;
  for (let mask=0; mask<total; mask++) {
    const cuts=[];
    for (let i=1; i<bytes.length; i++) if(mask & (1 << (i-1))) cuts.push(i);
    const result = await observe(bytes,cuts);
    const reference = { code:'OK',value:expected,events:[expected] };
    assert.deepEqual(result.events,reference.events);
    if (result.value !== expected) failures.push(mask);
    assert.equal(result.code, result.value === expected ? 'OK' : 'DECODE_MISMATCH');
    assert.deepEqual(await fixed(bytes,cuts),reference);
    if (direct(bytes,cuts).value !== result.value) disagreements++;
    assert.deepEqual(directFixed(bytes,cuts),reference);
  }
  cases.push({hex:bytes.toString('hex'), total, failures, disagreements});
}
const sum = field => cases.reduce((s,r) => s+r[field],0);
const lost = cases.reduce((s,r) => s+r.failures.length,0);
if (process.version === 'v24.20.0') {
  assert.deepEqual(cases.find(x=>x.hex==='e282acefbbbf').failures,[1,2,3]);
  assert.equal(lost,229);
  assert.equal(sum('disagreements'),0);
}
for (const hex of ['80','e282','c080','eda080','f4908080']) {
  const bytes=Buffer.from(hex,'hex');
  assert.equal(domain(bytes),false);
  await assert.rejects(observe(bytes,[]),RangeError);
  await assert.rejects(fixed(bytes,[]),RangeError);
}
const abort = new AbortController();
const inFlight = observe(Buffer.from('abc'),[1,2],abort.signal);
abort.abort(new Error('cancel reader'));
await assert.rejects(inFlight,/cancel reader/);
console.log(JSON.stringify({status:'PASS',node:process.version,partitions:sum('total'),
  observedFailures:lost,fixedFailures:0,disagreements:sum('disagreements'),aborted:true,cases}));
