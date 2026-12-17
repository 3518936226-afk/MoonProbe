// Build first with moon build cmd/streambridge --target js --release.
import * as core from '../_build/js/release/build/cmd/streambridge/streambridge.js';

function integer(n, lo, hi) {
  if (!Number.isInteger(n) || n < lo || n > hi) throw new RangeError('Invalid integer or budget');
  return n;
}

function payload(data) {
  if (!(data instanceof Uint8Array) || data.length > 4096) throw new RangeError('Expected <=4096 bytes');
  return Uint8Array.from(data);
}

function offsets(bytes, cuts) {
  if (!Array.isArray(cuts) || cuts.length > Math.max(0, bytes.length-1))
    throw new RangeError('Invalid cut count');
  return Int32Array.from(cuts, n => integer(n, 1, bytes.length-1));
}

// Read a thenable's getter only once. Preserve ordinary synchronous snapshots.
function pending(value, snapshot) {
  const then = value?.then;
  if (typeof then !== 'function') return null;
  return new Promise((resolve, reject) => {
    let settled = false;
    const once = (success, v) => {
      if (settled) return;
      settled = true;
      if (!success) return reject(v);
      // An observer may immediately reuse its event array in a queued job.
      // Take ownership on the first fulfillment, before any await or race.
      try { resolve(snapshot ? snapshot(v) : v); }
      catch (error) { reject(error); }
    };
    try { Reflect.apply(then, value, [v => once(true,v), err => once(false,err)]); }
    catch (error) { once(false,error); }
  });
}

function synchronous(value) {
  const task = pending(value);
  if (task) {
    // Consume any rejection before reporting the configuration error.
    task.catch(() => {});
    throw new TypeError('Expected a synchronous observer or domain');
  }
  return value;
}

function scalarString(s) {
  return typeof s === 'string' && s.isWellFormed();
}

function normalize(observation) {
  const {code, value, events} = observation ?? {};
  if (!scalarString(code) || !scalarString(value) || !Array.isArray(events))
    throw new TypeError('Expected {code:string,value:string,events:string[]}');
  const snapshot = Array.from(events);
  if (snapshot.some(e => !scalarString(e))) throw new TypeError('Expected string events');
  return [code, value, ...snapshot];
}

function wrap(fn, predicate, signal) {
  if (typeof fn !== 'function') throw new TypeError('Expected an observer');
  if (predicate !== undefined && typeof predicate !== 'function') throw new TypeError('Expected a domain predicate');
  return {
    observe(bytes, cuts) {
      return normalize(synchronous(fn(bytes, cuts)));
    },
    domain(bytes) {
      signal?.throwIfAborted();
      const ok = synchronous(predicate(bytes));
      signal?.throwIfAborted();
      if (typeof ok !== 'boolean') throw new TypeError('Expected a synchronous boolean domain');
      return ok;
    }
  };
}

function result(s) {
  const report = JSON.parse(s);
  if (report.status === 'ERROR') {
    if (report.message.startsWith('witness:')) throw new TypeError(report.message);
    throw new RangeError(report.message);
  }
  return report;
}

function optionsOf(options, fields) {
  if (!options || typeof options !== 'object' || Array.isArray(options) ||
      ![null, Object.prototype].includes(Object.getPrototypeOf(options)))
    throw new TypeError('Expected a plain options object');
  for (const key of Reflect.ownKeys(options))
    if (!fields.includes(key)) throw new TypeError('Unknown check option: '+String(key));
}

function signalOf({signal}) {
  if (signal !== undefined && !(signal instanceof AbortSignal)) throw new TypeError('Expected AbortSignal');
  signal?.throwIfAborted();
  return signal;
}

// A pending observer can outlive cancellation. The race handles a late
// rejection and the listener is detached on either outcome.
async function response(raw, cancellation) {
  const task = pending(raw, value => {
    cancellation?.throwIfAborted();
    return normalize(value);
  });
  if (!task) return normalize(raw);
  if (!cancellation) return task;
  let stop;
  try {
    const abort = new Promise((_, reject) => {
      stop = () => reject(cancellation.reason);
      if (cancellation.aborted) stop();
      else cancellation.addEventListener('abort', stop, {once:true});
    });
    const value = await Promise.race([abort, task]);
    cancellation.throwIfAborted();
    return value;
  } finally {
    cancellation.removeEventListener('abort', stop);
  }
}

// Yield to the next event-loop turn without paying a whole platform timer
// tick on Node. Hosts without setImmediate fall back to a zero-delay timer.
function yieldTurn() {
  return new Promise(resolve => {
    if (typeof globalThis.setImmediate === 'function') globalThis.setImmediate(resolve);
    else setTimeout(resolve, 0);
  });
}

async function drive(frame, observe, signal) {
  // An observer may stop propagation on the original signal.
  const cancellation = signal && AbortSignal.any([signal]);
  for (let i = 0; !frame.done; i++) {
    // Let timers deliver aborts even on long runs of synchronous observers.
    if (i && i % 128 === 0) await yieldTurn();
    signal?.throwIfAborted();
    const fields = await response(observe(frame.bytes, frame.cuts, signal), cancellation);
    signal?.throwIfAborted();
    frame = frame.send(fields);
  }
  signal?.throwIfAborted();
  return result(frame.raw);
}

function search(bytes, observe, options, prefixes, asynchronous) {
  const fields = ['seed','limit','shrink','pairwise','domain'];
  if (!prefixes) fields.push('jsonMode');
  if (asynchronous) fields.push('signal');
  optionsOf(options, fields);
  const signal = asynchronous ? signalOf(options) : undefined;
  const {seed=20261213, limit=256, shrink=128, jsonMode=false, pairwise=false, domain} = options;
  if (typeof pairwise !== 'boolean') throw new TypeError('Expected boolean pairwise');
  if (typeof jsonMode !== 'boolean') throw new TypeError('Expected boolean jsonMode');
  const args=[payload(bytes),wrap(observe, domain, signal),integer(seed,-2147483648,2147483647),
    integer(limit,1,8192),integer(shrink,0,4096),domain !== undefined];
  if (!prefixes) args.push(jsonMode);
  args.push(pairwise);
  if (!asynchronous) return result((prefixes ? core.checkPrefixes : core.check)(...args));
  return drive((prefixes ? core.startPrefixes : core.startCheck)(...args), observe, signal);
}

export function check(bytes, observe, options = {}) {
  return search(bytes, observe, options, false, false);
}

export function checkPrefixes(bytes, observe, options = {}) {
  return search(bytes, observe, options, true, false);
}

export async function checkAsync(bytes, observe, options = {}) {
  return search(bytes, observe, options, false, true);
}

export async function checkPrefixesAsync(bytes, observe, options = {}) {
  return search(bytes, observe, options, true, true);
}

// Accept the file verbatim so the MoonBit parser can reject duplicate keys.
// The adapter and optional predicate always come from the caller.
function verify(raw, observe, domain, asynchronous, signal) {
  if (!scalarString(raw)) throw new TypeError('Expected witness text');
  const hooks = wrap(observe, domain, signal);
  if (!asynchronous) return result(core.verifyWitness(raw, hooks, domain !== undefined));
  return drive(core.startVerify(raw, hooks, domain !== undefined), observe, signal);
}

export function verifyWitness(raw, observe, domain) {
  return verify(raw, observe, domain, false);
}

export async function verifyWitnessAsync(raw, observe, options = {}) {
  optionsOf(options, ['signal','domain']);
  return verify(raw, observe, options.domain, true, signalOf(options));
}

// Compare one plan. No claim about any other partition or saved witness.
export async function replayCutsAsync(data, cuts, observe, options = {}) {
  optionsOf(options, ['signal']);
  const signal = signalOf(options);
  if (typeof observe !== 'function') throw new TypeError('Expected an observer');
  const bytes = payload(data);
  return drive(core.startReplay(bytes, offsets(bytes, cuts)), observe, signal);
}

export function replay(witness, observe, domain) {
  const r=verifyWitness(JSON.stringify(witness),observe,domain);
  if (r.status === 'FAIL') return {status:r.status,difference:r.expected};
  if (r.status === 'CHANGED') return r;
  return {status:r.status};
}

export function textChunks(data,cuts) {
  const bytes=payload(data);
  return result(core.textChunks(bytes,offsets(bytes,cuts))).parts;
}

// Compare one known delivery plan against a named, deterministic specification.
// Only the implementation may be async. Keeping the model synchronous makes
// the same specification usable by both drivers and the shrinker.
function referenceArgs(spec, signal) {
  optionsOf(spec, ['id','expected','domain','jsonMode']);
  const {id, expected, domain, jsonMode=false} = spec;
  if (!scalarString(id) || typeof expected !== 'function' || typeof jsonMode !== 'boolean')
    throw new TypeError('Expected {id:string,expected:function,domain?,jsonMode?}');
  const hooks=wrap(bytes=>{
    signal?.throwIfAborted();
    return expected(bytes);
  },domain,signal);
  return [hooks,id,domain!==undefined,jsonMode];
}

function runComparison(input, observe, spec, options, replay, asynchronous) {
  const fields = replay ? [] : ['cuts','shrink'];
  if (asynchronous) fields.push('signal');
  optionsOf(options,fields);
  const signal=asynchronous?signalOf(options):undefined;
  const implementation=wrap(observe,undefined,signal);
  const args=referenceArgs(spec,signal);
  let frame;
  if (replay) {
    if (!scalarString(input)) throw new TypeError('Expected witness text');
    frame=core.startComparisonReplay(input,...args);
  } else {
    const bytes=payload(input);
    const {cuts=[],shrink=128}=options;
    frame=core.startCompare(bytes,offsets(bytes,cuts),...args,integer(shrink,0,4096));
  }
  if (asynchronous) return drive(frame,observe,signal);
  while (!frame.done) frame=frame.send(implementation.observe(frame.bytes,frame.cuts));
  return result(frame.raw);
}

// Exact search visits at most this many alternate plans. The model's
// domain, parser and expected function are never invoked by the estimate.
export function exactBudget(bytes,reference,options={}) {
  optionsOf(options,['cuts']);
  const data=payload(bytes);
  const {cuts=[]}=options;
  return result(core.exactBudget(data,offsets(data,cuts),...referenceArgs(reference))).exactBudget;
}

export function compare(bytes,observe,reference,options={}) {
  return runComparison(bytes,observe,reference,options,false,false);
}

export async function compareAsync(bytes,observe,reference,options={}) {
  return runComparison(bytes,observe,reference,options,false,true);
}

export function verifyComparison(raw,observe,reference) {
  return runComparison(raw,observe,reference,{},true,false);
}

export async function verifyComparisonAsync(raw,observe,reference,options={}) {
  return runComparison(raw,observe,reference,options,true,true);
}
