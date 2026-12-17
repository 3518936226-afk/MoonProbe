// Re-run the same Wasm-GC binary. Defer parsing and logging until the last
// sample, so per-phase formatting and console buffers do not build up.
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

assert.equal(typeof globalThis.gc, 'function', 'Run with node --expose-gc');
const trace = Buffer.alloc(32 * 1024);
const heap = new Float64Array(128);
let offset = 0, phase = 0;
function print_char(code) {
  // The driver emits compact ASCII JSON lines followed by DONE.
  assert.ok(code < 128 && offset < trace.length && phase < heap.length);
  trace[offset++] = code;
  if (code === 10) {
    globalThis.gc();
    heap[phase++] = process.memoryUsage().heapUsed;
  }
}

const wasm = readFileSync(process.argv[2]);
const { instance } = await WebAssembly.instantiate(wasm, { spectest: { print_char } });
instance.exports._start();
const lines = trace.toString('ascii', 0, offset).trimEnd().split('\n');
assert.equal(lines.length, phase);
assert.equal(lines.pop(), 'DONE');
for (const [i, line] of lines.entries()) {
  console.log(JSON.stringify({ ...JSON.parse(line), heapBytes: heap[i] }));
}
console.log('DONE');
