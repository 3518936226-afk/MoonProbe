import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { check, replay } from './stream-probe.mjs';
import { makeRunner } from '../integration/vercel/runner.mjs';

const [cache, saved] = process.argv.slice(2);
if (!cache) throw new Error('Usage: node scripts/stream-demo.mjs <verified cache directory> [new witness.json]');
const adapter = version => {
  const run = makeRunner(version,cache);
  return (bytes,cuts) => ({code:run(bytes,cuts).code, value:'', events:[]});
};
const before = adapter('before'), after = adapter('after');
const input = Buffer.from('{"city":"Shanghai","a":"\\u1234","n":123}');
function domain(b) {
  try {
    const doc = JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(b));
    return doc !== null && typeof doc === 'object' && !Array.isArray(doc) &&
      Object.keys(doc).includes('a') && typeof doc.a === 'string' && doc.a.length > 0;
  } catch { return false; }
}
const old = check(input,before,{domain,jsonMode:true,shrink:512});
assert.equal(old.status,'FAIL');
assert.equal(old.difference.observed,'INVALID_PREVIEW');
assert.equal(old.cuts.length,1);
assert.equal(old.budgetHit,false);
assert.ok(domain(Buffer.from(old.bytes,'base64')));
assert.ok(Buffer.from(old.bytes,'base64').length < input.length);
if (saved) writeFileSync(saved,JSON.stringify(old,null,2)+'\n',{flag:'wx'});
const w = saved ? JSON.parse(readFileSync(saved,'utf8')) : JSON.parse(JSON.stringify(old));
assert.deepEqual(replay(w,before),{status:'FAIL',difference:w.difference});
assert.equal(replay(w,after).status,'PASS');
const fixed = check(Buffer.from(w.bytes,'base64'),after,{limit:8192});
assert.ok(fixed.exhaustive && fixed.status==='PASS' && fixed.checked>0);
console.log(JSON.stringify({upstream:'vercel/ai#16230', originalBytes:input.length, originalCuts:old.originalCuts.length,
  reduced: Buffer.from(old.bytes,'base64').toString(),cuts:old.cuts,attempts:old.attempts,
  oldReplay:replay(w,before).status,newReplay:replay(w,after).status,newPartitions:1+fixed.checked,
  exhaustive:fixed.exhaustive}));
