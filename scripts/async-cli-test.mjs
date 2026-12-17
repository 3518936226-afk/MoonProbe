import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const directory = resolve(process.argv[2],'async-cli');
mkdirSync(directory, {recursive:true});
const root = fileURLToPath(new URL('./',import.meta.url));
const input = join(directory,'amount.bin');
const bad = join(root,'capsule','web-reader.mjs');
const ok = join(root,'capsule','web-fixed.mjs');
const seven = join(directory,'seven.bin');
writeFileSync(seven,'abcdefg',{flag:'wx'});
const record = join(directory,'failure.json');
const failed = join(directory,'no-report.json');
const rows = [];
writeFileSync(input, Buffer.from('e282acefbbbf31322e35300a','hex'), {flag:'wx'});
function invoke(id, expected, ...args) {
  const result = spawnSync(process.execPath, ['--unhandled-rejections=strict',
    join(root,'stream-cli.mjs'), ...args], {cwd:directory, encoding:'utf-8',timeout:12000});
  assert.equal(result.status,expected,id+' '+result.stderr+' '+result.stdout.slice(0,300));
  const verdict = JSON.parse(result.stdout);
  assert.equal(verdict.status,['PASS','FAIL','ERROR','CHANGED'][expected]);
  rows.push({id, status:verdict.status, exit:result.status});
  return verdict;
}
const finding = invoke('web-stream',1,'check',bad,input,'--async','--out',record);
assert.equal(Buffer.from(finding.bytes,'base64').toString('hex'),'e282acefbbbf');
assert.deepEqual(finding.cuts,[2]);
invoke('original',1,'replay',bad,record,'--async');
invoke('fixed',0,'replay',ok,record,'--async');
invoke('prefixes',0,'prefixes',ok,input,'--async','--pairwise','--limit','64');
invoke('explicit-opt-in',2,'check',bad,input);
invoke('missing-async',2,'check',ok,input,'--timeout-ms','50');
invoke('repeated-async',2,'replay',ok,record,'--async','--async');
invoke('invalid-budget',2,'check',ok,input,'--async','--timeout-ms','0');
invoke('replay-option',2,'replay',ok,record,'--async','--pairwise');
invoke('preserve-evidence',2,'check',ok,input,'--async','--out',record);
assert.deepEqual(JSON.parse(readFileSync(record)),finding);
for (const [name, body] of [
  ['rejected','async () => { throw new Error("reader rejected") }'],
  ['pending','() => new Promise(() => {})'],
  ['aborted','(_,__,signal) => new Promise((resolve,reject) => signal.addEventListener("abort",()=>reject(signal.reason)))'],
]) {
  const adapter = join(directory,name+'.mjs');
  writeFileSync(adapter,'export const observe = '+body+';\n',{flag:'wx'});
  const r = invoke(name,2,'check',adapter,input,'--async','--timeout-ms',name==='rejected'?'3000':'100','--out',failed);
  assert.match(r.message,name==='rejected' ? /reader rejected/ : /time/i);
  assert.equal(existsSync(failed),false);
}
// Timer callbacks alone miss fast microtask chains and cannot preempt
// blocking imports. An adapter may also keep its own handles alive.
for (const [name, body, ms, command='check', match=/timed out/i] of [
  ['microtasks','export async function observe(){return {code:"OK",value:"",events:[]}}',1],
  ['import-pending','await new Promise(()=>{})',120],
  ['ignores-abort','export function observe(){setInterval(()=>{},1000);return new Promise(()=>{})}',120],
  ['synchronous','export function observe(){const t=performance.now()+450;while(performance.now()<t){};return {code:"OK",value:"",events:[]}}',120,'prefixes'],
  ['replay-pending','export async function observe(){return new Promise(()=>{})}',120,'replay'],
  ['no-reply','process.exit(0)',3000,'check',/without a result/i],
  ['thrown-null','throw null',3000,'check',/unexpected value/i],
  ['cleanup','import {writeFileSync} from "node:fs"; export function observe(_,__,signal){signal.addEventListener("abort",()=>writeFileSync("cleanup.ok","cancelled"));return new Promise(()=>{})}',1000],
]) {
  const adapter=join(directory,name+'.mjs');
  writeFileSync(adapter,body+'\n',{flag:'wx'});
  const start=performance.now();
  const r=invoke(name,2,command,adapter,command==='replay'?record:name==='microtasks'?seven:input,
    '--async','--timeout-ms',String(ms),...(command==='replay'?[]:['--out',failed]));
  assert.match(r.message,match);
  assert.equal(existsSync(failed),false);
  assert.ok(performance.now()-start < 6000, 'worker did not exit promptly: '+name);
}
assert.equal(readFileSync(join(directory,'cleanup.ok'),'utf8'),'cancelled');
const noisy=join(directory,'noisy.mjs');
writeFileSync(noisy,'console.log("adapter loaded");setInterval(()=>{},500);export function observe(){return {code:"OK",value:"",events:[]}}',{flag:'wx'});
invoke('one-result',0,'check',noisy,input,'--async','--timeout-ms','3000');
const summary={status:'PASS',checks:rows.length,rows};
writeFileSync(join(directory,'summary.json'),JSON.stringify(summary,null,2)+'\n',{flag:'wx'});
console.log(JSON.stringify(summary));
