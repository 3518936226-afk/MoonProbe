// Usage: node scripts/bench-wide.mjs <baseline root> [--random]. Build both bridges first.
// Synthetic faults isolate JSON reduction. No external parser is under test.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import * as current from './stream-probe.mjs';

const args = process.argv.slice(2);
const randomized = args.includes('--random');
if (randomized) args.splice(args.indexOf('--random'), 1);
const [root, ...rest] = args;
if (!root || root.startsWith('--') || rest.length)
  throw new Error('Expected one baseline project root and optional --random');
const baseline = await import(pathToFileURL(resolve(root, 'scripts/stream-probe.mjs')));
const seed = 20261213;
const placementSeed = 0x43c767ab;
const markerCounts = [2, 3, 4];
const placements = 8;
const widths = randomized ? [7, 13, 27, 65, 139, 243] : [3, 4, 16, 64, 256, 2046];
const budgets = randomized ? [21, 53, 128, 301] : [0, 16, 64, 128, 512];
const rows = [];
const utf8 = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true});
const parse = bytes => JSON.parse(utf8.decode(bytes));
const encode = value => Buffer.from(JSON.stringify(value));
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const bridge = '_build/js/release/build/cmd/streambridge/streambridge.js';
const sha = file => createHash('sha256').update(readFileSync(file)).digest('hex');

// Width counts all siblings, including the marked items. These are compact
// fixtures. The target holds only required structure, keys and exact strings.
// Use char strings with quotes, backslashes and punctuation to exercise the
// range scan inside a quoted token as well as real structural punctuation.
function* examples(n) {
  const mid = Math.floor(n / 2);
  const list = (fill = 0) => Array(n).fill(fill);
  for (const [position, i] of [['head', 0], ['middle', mid], ['tail', n - 1]]) {
    const a = list();
    a[i] = 'X';
    if (n === 2046) a[(i + 1) % n] = 10; // exactly 4096 UTF-8 bytes
    yield ['array', position, a, ['X'], v => v.includes('X')];
    if (n <= 256) {
      const entries = a.map((_, j) => j === i ? ['x', 'X'] : ['p' + j, 0]);
      yield ['object', position, Object.fromEntries(entries), {x:'X'}, v => v.x === 'X'];
    }
  }
  if (n > 256) return;
  for (const [position, l, r] of [
    ['ends', 0, n - 1],
    ['interior', Math.max(1, Math.floor(n / 4)), Math.floor(3 * n / 4)],
  ]) {
    const a = list();
    a[l] = 'X';
    a[r] = 'Y';
    yield ['two-array', position, a, ['X','Y'], v =>
      v.indexOf('X') >= 0 && v.lastIndexOf('Y') > v.indexOf('X')];
    const map = Object.fromEntries(a.map((_, i) =>
      i === l ? ['x','X'] : i === r ? ['y','Y'] : ['p' + i,0]));
    yield ['two-object', position, map, {x:'X',y:'Y'}, v => v.x === 'X' && v.y === 'Y'];
  }

  const mark = '雪🚀,[]{}"\\';
  const symbols = list('界,]');
  symbols[mid] = mark;
  yield ['unicode', 'middle', symbols, [mark], v => v.includes(mark)];

  const groups = list();
  const first = list();
  const second = list();
  first[mid] = 'X';
  second[n - 1] = 'Y';
  groups[0] = {items:first};
  groups[n - 1] = {items:second};
  const has = (row, letter) => Array.isArray(row?.items) && row.items.includes(letter);
  yield ['nested', 'two-branches', {groups},
    {groups:[{items:['X']},{items:['Y']}]}, v => {
      if (!Array.isArray(v.groups)) return false;
      const x = v.groups.findIndex(row => has(row, 'X'));
      return x >= 0 && v.groups.slice(x + 1).some(row => has(row, 'Y'));
    }];
}

// Reproduce every placement using xorshift32. The observer requires all
// markers together, independent of where deletion moves them.
function* randomExamples(n) {
  for (const k of markerCounts) {
    const markers = ['X', '雪', '🚀', '",]'].slice(0, k);
    const keys = markers.map((_, i) => 'k' + i);
    let state = (placementSeed ^ (n << 4) ^ k) >>> 0;
    const random = () => {
      state ^= state << 13;
      state ^= state >>> 17;
      state ^= state << 5;
      return state >>> 0;
    };
    const seen = new Set();
    while (seen.size < placements) {
      const slots = new Set();
      while (slots.size < k) slots.add(random() % n);
      const placement = [...slots].sort((a,b)=>a-b);
      const position = placement.join('-');
      if (seen.has(position)) continue;
      seen.add(position);
      const values = Array(n).fill(0);
      for (const [index,offset] of placement.entries()) values[offset] = markers[index];
      yield [k+'-array',position,values,markers,v=>markers.every(m=>v.includes(m))];
      const source = Object.fromEntries(values.map((m,i)=>{
        const idx = markers.indexOf(m);
        return idx < 0 ? ['p'+i,0] : [keys[idx],m];
      }));
      const target = Object.fromEntries(markers.map((m,i)=>[keys[i],m]));
      yield [k+'-object',position,source,target,v=>keys.every((key,i)=>v[key]===markers[i])];
    }
  }
}

// At least one split exposes the simulated loss, but only if all marked
// values survive. The domain merely fixes the root kind. The reduction
// algorithm receives neither the marked positions nor the target length.
function measure(api, other, input, target, keep, budget) {
  const accepts = Array.isArray(target) ? Array.isArray : object;
  const domain = bytes => accepts(parse(bytes));
  const observe = (bytes, cuts) => ({
    code: cuts.length && keep(parse(bytes)) ? 'MARKER_LOST' : 'OK',
    value: '', events: [],
  });
  const r = api.check(input, observe, {seed, limit:1, shrink:budget, jsonMode:true, domain});
  assert.equal(r.status, 'FAIL');
  assert.equal(r.checked, 1);
  assert.equal(r.difference.observed, 'MARKER_LOST');
  assert.ok(r.attempts <= budget);
  assert.equal(r.original, input.toString('base64'));
  const data = Buffer.from(r.bytes, 'base64');
  assert.ok(domain(data) && keep(parse(data)));
  const raw = JSON.stringify(r);
  let replayCount = 0;
  for (const replay of [api, other]) {
    const result = replay.verifyWitness(raw, observe, domain);
    assert.equal(result.status, 'FAIL');
    assert.deepEqual(result.original, r.difference);
    assert.deepEqual(result.reduced, r.difference);
    replayCount++;
  }
  const targetBytes = encode(target).length;
  assert.ok(data.length >= targetBytes && data.length <= input.length);
  return {
    attempts:r.attempts, bytes:data.length, cuts:r.cuts.length, budgetHit:r.budgetHit,
    atTarget:data.length === targetBytes && r.cuts.length === 1, replayed:replayCount === 2,
  };
}

const fixtures = randomized ? randomExamples : examples;
for (const width of widths) {
  for (const [category, position, source, target, keep] of fixtures(width)) {
    const input = encode(source);
    assert.ok(input.length <= 4096 && keep(source) && keep(target));
    for (const budget of budgets) {
      const before = measure(baseline, current, input, target, keep, budget);
      const after = measure(current, baseline, input, target, keep, budget);
      rows.push({category, position, width, budget, inputBytes:input.length,
        targetBytes:encode(target).length, before, after});
    }
  }
}

// This set mixes syntax errors with profile exclusions such as duplicate
// keys. No row here can become a successful reduction or invoke the observer.
function reject(api, data) {
  let calls = 0;
  const observe = () => { calls++; return {code:'OK', value:'', events:[]}; };
  assert.throws(() => api.check(data, observe, {jsonMode:true, seed, limit:1}),
    error => error instanceof RangeError && /outside shrink domain/.test(error.message));
  assert.equal(calls, 0);
  return {rejected:calls === 0, calls};
}
const excluded = [
  ['trailing-comma', '[0,"X",]'],
  ['truncated-object', '{"x":["X"]'],
  ['escaped-quote', '["X\\"],[0]'],
  ['mismatched', '[1,{"x":"X"]}'],
  ['leading-zero', '[00,"X"]'],
  ['duplicate-key', '{"x":0,"x":"X"}'],
  ['escaped-duplicate-key', '{"x":0,"\\u0078":"X"}'],
  ['bom', '\uFEFF["X"]'],
  ['invalid-utf8', Buffer.from('5b22e282225d', 'hex')],
  ['depth-33', '['.repeat(33) + '"X"' + ']'.repeat(33)],
].map(([name, raw]) => {
  const bytes = Buffer.from(raw);
  return {name, before:reject(baseline, bytes), after:reject(current, bytes)};
});

function summary(group) {
  const count = test => group.filter(test).length;
  const sum = f => group.reduce((s, r) => s + f(r), 0);
  const totals = k => ({
    atTarget:count(r => r[k].atTarget), replayed:count(r => r[k].replayed),
    bytes:sum(r => r[k].bytes), attempts:sum(r => r[k].attempts),
    budgetHits:count(r => r[k].budgetHit),
  });
  return {
    cases:group.length, inputBytes:sum(r => r.inputBytes),
    before:totals('before'), after:totals('after'),
    smaller:count(r => r.after.bytes < r.before.bytes),
    equal:count(r => r.after.bytes === r.before.bytes),
    larger:count(r => r.after.bytes > r.before.bytes),
    moreAttempts:count(r => r.after.attempts > r.before.attempts),
    lostTarget:count(r => r.before.atTarget && !r.after.atTarget),
  };
}
function grouped(key) {
  return Object.fromEntries([...new Set(rows.map(row => row[key]))]
    .map(value => [value, summary(rows.filter(row => row[key] === value))]));
}

console.log(JSON.stringify({
  status:'PASS', synthetic:true, node:process.version, seed, widths, budgets, searchLimit:1,
  ...(randomized ? {
    placementSeed, markerCounts, placements, random:true,
    byMarkerCount:Object.fromEntries(markerCounts.map(n =>
      [n, summary(rows.filter(r => r.category.startsWith(n + '-')))])),
  } : {}),
  target:'compact marked structure and one interior cut',
  excludedCount:excluded.length,
  replay:'both original and reduced signatures in both builds',
  baselineSHA256:sha(resolve(root, bridge)), currentSHA256:sha(new URL('../' + bridge, import.meta.url)),
  total:summary(rows), byCategory:grouped('category'), byWidth:grouped('width'),
  byBudget:grouped('budget'), excluded, rows,
}));
