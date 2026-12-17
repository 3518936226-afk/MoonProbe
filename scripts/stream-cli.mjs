// Trusted local adapters only. Never load an adapter named by a witness.
import { openSync, fstatSync, closeSync, readSync, writeFileSync } from 'node:fs';
import { Worker, parentPort, isMainThread, workerData } from 'node:worker_threads';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { check, checkPrefixes, verifyWitness, checkAsync, checkPrefixesAsync, verifyWitnessAsync,
  exactBudget, compare, compareAsync, verifyComparison, verifyComparisonAsync } from './stream-probe.mjs';

function read(file, maximum) {
  const fd = openSync(file,'r');
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || stat.size > maximum) throw new Error('Expected regular file <= '+maximum+' bytes');
    const b = Buffer.alloc(stat.size);
    for(let done=0; done<b.length;) {
      const n = readSync(fd,b,done,b.length-done,done);
      if (!n) throw new Error('File truncated during read');
      done+=n;
    }
    return b;
  } finally { closeSync(fd); }
}

async function main(args) {
  const [command,module,file,...flags] = args;
  const prefixes = command==='prefixes';
  const estimating = command==='budget';
  const comparing = command==='compare' || estimating;
  const isCheck = command==='check' || prefixes || comparing;
  if (!(isCheck || command==='replay') || !module || !file)
    throw new Error('(check|prefixes) ADAPTER.mjs INPUT [--json (check only)] [--pairwise] [--seed N] [--limit N] [--shrink N] [--out NEW.json] | budget ADAPTER.mjs INPUT [--cuts 1,2] | compare ADAPTER.mjs INPUT [--cuts 1,2] [--shrink N] [--out NEW.json] | replay ADAPTER.mjs WITNESS.json [--reference] (all commands accept --async [--timeout-ms N])');
  const config={}, seen=new Set();
  let output, timeout;
  let asynchronous = false, useReference = comparing;
  for(let i=0; i<flags.length; i++) {
    const flag = flags[i];
    if (seen.has(flag)) throw new Error('Repeated option: '+flag);
    seen.add(flag);
    if (flag==='--async') asynchronous=true;
    else if (flag==='--timeout-ms' && /^\d+$/.test(flags[i+1])) {
      timeout=Number(flags[++i]);
      if (!Number.isInteger(timeout) || timeout<1 || timeout>600000)
        throw new RangeError('Timeout must be 1..600000 milliseconds');
    } else if (!isCheck && flag==='--reference') useReference=true;
    else if (comparing && flag==='--cuts' && /^\d+(,\d+)*$/.test(flags[i+1])) {
      config.cuts=flags[++i].split(',').map(Number);
    } else if (estimating) throw new Error('Bad budget option: '+flag);
    else if (comparing && !['--out','--shrink'].includes(flag)) {
      throw new Error('Unknown compare option: '+flag);
    } else if (!isCheck) throw new Error('Unknown replay option: '+flag);
    else if (flag==='--json') config.jsonMode=true;
    else if (flag==='--pairwise') config.pairwise=true;
    else if (flag==='--out' && flags[i+1] && !flags[i+1].startsWith('--')) output=flags[++i];
    else if (['--seed','--limit','--shrink'].includes(flag) && /^-?\d+$/.test(flags[i+1]))
      config[flag.slice(2)]=Number(flags[++i]);
    else throw new Error('Bad option or argument: '+flag);
  }
  if (timeout !== undefined && !asynchronous) throw new Error('--timeout-ms requires --async');
  const buffer=read(file,isCheck?4096:1048576);
  const job = {buffer, url:pathToFileURL(resolve(module)).href, config, command, useReference};
  const report = asynchronous ? await runWorker(job, timeout ?? 30000) : await execute(job);
  if (isCheck) {
    // Save only the failing prefix. The parent alone may create a report,
    // and only after a complete result arrives within the deadline.
    const record = JSON.stringify(report.finding ?? report)+'\n';
    if (Buffer.byteLength(record)>1048576) throw new Error('Report exceeds 1 MiB. Normalize observations.');
    if (output) writeFileSync(output,record,{flag:'wx'});
  }
  return report;
}

async function execute({buffer, url, config, command, useReference}, signal) {
  const {observe,domain,reference} = await import(url);
  if (command==='replay') {
    const raw = new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(buffer);
    if (useReference) {
      const verified = signal ? await verifyComparisonAsync(raw,observe,reference,{signal})
                              : verifyComparison(raw,observe,reference);
      return {...verified,reproduced:verified.status==='FAIL'};
    }
    const result = signal ? await verifyWitnessAsync(raw,observe,{domain,signal})
                          : verifyWitness(raw,observe,domain);
    return {...result,reproduced:result.status==='FAIL'};
  }
  if (command==='budget') return {status:'BUDGET',exactBudget:exactBudget(buffer,reference,config)};
  if (command==='compare') {
    return signal ? compareAsync(buffer,observe,reference,{...config,signal})
                  : compare(buffer,observe,reference,config);
  }
  const prefix = command==='prefixes';
  if (signal) return (prefix ? checkPrefixesAsync : checkAsync)(buffer,observe,{...config,domain,signal});
  return (prefix ? checkPrefixes : check)(buffer,observe,{...config,domain});
}

function detail(e) {
  try {
    const message=typeof e==='string' ? e : e?.message;
    if (typeof message==='string' && message.length) return message;
  } catch { /* The adapter's message getter may throw. */ }
  return 'Adapter threw an unexpected value';
}

// This isolates the deadline from a blocked JS event loop. A worker is not
// a security boundary. Adapters remain trusted local programs with full I/O.
async function runWorker(job, ms) {
  const deadline=performance.now()+ms;
  const worker=new Worker(new URL(import.meta.url),{workerData:job,stdout:true});
  worker.stdout.resume(); // The parent owns the single JSON stdout record.
  let timer;
  try {
    return await new Promise((resolve,reject) => {
      let expired=false;
      const expire=()=>{
        const remaining=deadline-performance.now();
        if (remaining>0) {
          timer=setTimeout(expire,Math.ceil(remaining));
          return;
        }
        if (expired) return;
        expired=true;
        worker.postMessage('cancel');
        // Allow cooperative cleanup before terminating ignored cancellation.
        timer=setTimeout(()=>reject(new Error('Async observation timed out')),100);
      };
      function reply(error, report) {
        if (expired || performance.now()>=deadline) reject(new Error('Async observation timed out'));
        else if (error) reject(error);
        else resolve(report);
      }
      worker.once('message', result=>{
        if (result?.report?.status) reply(null,result.report);
        else reply(new Error(result?.error ?? 'Worker exited without a result'));
      });
      worker.once('error',e=>reply(new Error(detail(e))));
      worker.once('exit',()=>reply(new Error('Worker exited without a result')));
      expire();
    });
  } finally {
    clearTimeout(timer);
    await worker.terminate();
  }
}

if (!isMainThread) {
  const controller=new AbortController();
  parentPort.once('message',()=>controller.abort(new Error('Async observation timed out')));
  try {
    parentPort.postMessage({report:await execute(workerData,controller.signal)});
  } catch(e) {
    parentPort.postMessage({error:detail(e)});
  }
} else {
  try {
    const report=await main(process.argv.slice(2));
    console.log(JSON.stringify(report));
    process.exitCode=({BUDGET:0,PASS:0,FAIL:1,CHANGED:3,UNSTABLE:3})[report.status]??2;
  } catch(e) {
    console.log(JSON.stringify({status:'ERROR',message:detail(e)}));
    process.exitCode=2;
  }
}
