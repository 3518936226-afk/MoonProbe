// From a MoonProbe checkout run node scripts/pairwise-widths.mjs OUTPUT_DIRECTORY.
// Import the public adapter of that checkout, independent of this script's location.
import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
const {check} = await import(pathToFileURL(resolve('scripts/stream-probe.mjs')).href);
const out = process.argv[2];
if (!out || process.argv.length !== 3) throw new Error('Expected output directory');
mkdirSync(out, {recursive:true});

// Compute central binomial coefficients from factorials rather than using
// the implementation's recurrence. All factorials here are at most 15!.
const factorial = k => k < 2 ? 1 : k * factorial(k - 1);
const population = q => factorial(q) / (factorial(Math.floor(q/2)) * factorial(Math.ceil(q/2)));
const widths = [];
const data = Buffer.alloc(4096);
const clean = {code:'OK', value:'', events:[]};
let tested = 0, truncations = 0, plans = 0, current = 0;
function scan(n) {
  const m = n - 1;
  let width = 1;
  while (population(width) < m) width++;
  const limit = m === 1 ? 1 : width + 1;
  const words = new Uint16Array(n);
  const trace = new Set();
  let calls = 0, total = 0;
  const opts = {seed:Math.imul(n,2654435761), pairwise:true, limit, shrink:0};
  const r = check(data.subarray(0,n), (_,cuts) => {
    if (calls++ % 2 !== 0 || !cuts.length) return clean;
    for (let i=0; i<cuts.length; i++) {
      const k = cuts[i];
      if (!(Number.isInteger(k) && k>0 && k<n && (!i || k>cuts[i-1]))) throw new Error('Invalid cut');
      words[k] |= 1 << total;
    }
    trace.add(cuts.join(','));
    total++;
    return clean;
  }, opts);
  assert.equal(calls, 2*(1+limit));
  assert.equal(total, limit);
  assert.equal(trace.size, limit);
  assert.equal(r.pairwise, true);
  assert.equal(r.pairwiseComplete, true);
  assert.equal(r.checked, limit);
  const seen = new Set();
  // Equal weight and distinct columns imply both 01 and 10 for every pair.
  // All columns share bit 0 (11), and the control supplies 00.
  for (let i=1; i<n; i++) {
    let x = words[i], count = 0;
    assert.ok(x & 1);
    seen.add(x);
    while (x) { count++; x &= x-1; }
    assert.equal(count, m===1 ? 1 : m<=4 ? 2 : 1+Math.floor(width/2));
  }
  assert.equal(seen.size, m);
  if (!widths.some(t => t.width === width)) widths.push({n,width,limit});
  if (n>2 && (n<=20 || n%97===0 || n>=4095 || population(width)===m || population(width-1)===m-1)) {
    const short = check(data.subarray(0,n), () => clean, {...opts, limit:limit-1});
    assert.equal(short.pairwiseComplete, false);
    assert.equal(short.checked, limit-1);
    truncations++;
  }
  tested++;
  plans += total;
}
let status = 'PASS', error;
try {
  for (current=2; current<=4096; current++) scan(current);
} catch(e) {
  error = {bytes:current, message:e.message};
  status = 'FAIL';
  process.exitCode = 1;
}
const result = {status, node:process.version, seed:'Math.imul(n,2654435761)', tested, truncations, plans, widths, error};
writeFileSync(join(out,'pairwise-widths.json'), JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result));
