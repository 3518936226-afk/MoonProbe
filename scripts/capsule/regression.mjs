// One trusted adapter per invocation. Only stream-cli reads the witnesses.
import {spawnSync} from 'node:child_process';
import {basename} from 'node:path';
import {fileURLToPath} from 'node:url';

const cli = fileURLToPath(new URL('./stream-cli.mjs', import.meta.url));
const exit = {PASS:0, FAIL:1, CHANGED:3, ERROR:2};
const usage = 'regression.mjs ADAPTER.mjs (--split FILE | --reference FILE)... [--async [--timeout-ms 1..600000]]';

function parse([adapter,...args]) {
  const jobs = [];
  let async = false, timeout;
  if (!adapter || adapter.startsWith('--')) return;
  for (let i=0; i<args.length; i++) {
    const key = args[i];
    if (key === '--async' && !async) async=true;
    else if (key === '--timeout-ms' && timeout === undefined && /^\d+$/.test(args[i+1])) {
      timeout=Number(args[++i]);
      if (!Number.isInteger(timeout) || timeout<1 || timeout>600000) return;
    } else if (key === '--split' || key === '--reference') {
      const file=args[++i];
      if (!file || file.startsWith('--')) return;
      jobs.push({mode:key.slice(2),file});
    } else return;
  }
  if (!jobs.length || (timeout !== undefined && !async)) return;
  return {adapter,jobs,async,timeout:timeout ?? 30000};
}

function error(reason) {
  return {status:'ERROR', reason};
}

// Child messages can include paths, input or arbitrary adapter text.
// Emit a small set of fixed diagnostics instead of forwarding them.
function diagnostic(message) {
  if (message === 'Async observation timed out') return error('Async replay timed out');
  if (/^(ENOENT:|EACCES:|EPERM:|EISDIR:|ENOTDIR:|Expected regular file|File truncated)/.test(message))
    return error('Cannot read witness file (maximum 1 MiB)');
  if (/^(witness:|invalid cut|cuts must|payload exceeds|The encoded data was not valid)/.test(message))
    return error('Invalid witness or mismatched replay mode or reference');
  if (message === 'input outside replay domain') return error('Witness outside adapter domain');
  if (message === 'Expected a synchronous observer or domain') return error('Async adapter requires --async');
  return error('Adapter could not load or replay this witness');
}

function replay(config,job) {
  const args=[cli,'replay',config.adapter,job.file];
  if (job.mode === 'reference') args.push('--reference');
  if (config.async) args.push('--async','--timeout-ms',String(config.timeout));
  // Keep a stuck synchronous adapter from blocking later files. In async
  // mode the CLI owns the worker deadline. Allow time for startup and cleanup.
  const p=spawnSync(process.execPath,args,{
    windowsHide:true,encoding:'utf8',stdio:['ignore','pipe','ignore'],maxBuffer:4*1024*1024,
    timeout:config.async ? config.timeout+5000 : 30000, killSignal:'SIGKILL',
  });
  if (p.error?.code === 'ETIMEDOUT') return error('Replay process timed out');
  if (p.error || p.signal) return error('Replay process failed or exceeded its output limit');
  let r;
  try { r=JSON.parse(p.stdout); } catch { return error('Missing or noisy CLI output'); }
  if (r?.status === 'UNSTABLE' && p.status === 3)
    return {status:'CHANGED',reason:'Unstable observations across repeats'};
  if (r?.status === 'ERROR' && p.status === 2 && typeof r.message === 'string')
    return diagnostic(r.message);
  if (!['PASS','FAIL','CHANGED'].includes(r?.status) || exit[r.status] !== p.status ||
      r.reproduced !== (r.status === 'FAIL') || !r.expected || !('original' in r) || !('reduced' in r))
    return error('Unexpected replay result or exit code');
  return {status:r.status,originalDiff:r.original !== null,reducedDiff:r.reduced !== null};
}

function run(config) {
  const results=[], counts={PASS:0,FAIL:0,CHANGED:0,ERROR:0};
  if (!config) return {status:'ERROR',total:0,counts,results,reason:usage};
  for (const job of config.jobs) {
    let result;
    try { result=replay(config,job); } catch { result=error('Could not start replay'); }
    counts[result.status]++;
    results.push({index:results.length+1,mode:job.mode,file:basename(job.file),...result});
  }
  const status=['ERROR','CHANGED','FAIL','PASS'].find(s=>counts[s]);
  return {status,total:results.length,counts,results};
}

const summary=run(parse(process.argv.slice(2)));
console.log(JSON.stringify(summary));
process.exitCode=exit[summary.status];
