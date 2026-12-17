// Public calls plus separate Node processes. None of the rejecting adapters
// may create a corpus record or turn a configuration failure into exit 1.
import {spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {check, verifyWitness} from './stream-probe.mjs';
import assert from 'node:assert/strict';

const out = process.argv[2];
mkdirSync(out, {recursive:true});
const data = Buffer.from('ab'), base = {code:'OK',value:'',events:[]};
const badOptions = [[], 20, {json_mode:true}, {domian:()=>false}, {limits:1}];
const report = {rejected:[], failures:[], cli:[], roundtrips:0, seed:20261213};
function reject(name, expected, fn) {
  try { fn(); }
  catch (e) {
    if (e instanceof expected) { report.rejected.push(name); return; }
  }
  report.failures.push(name);
}
for (const [i, cfg] of badOptions.entries()) {
  let calls = 0;
  reject('config-'+i, TypeError, () => check(data,()=>{calls++;return base;},cfg));
  if (calls) report.failures.push('config-observed-'+i);
}
for (const key of ['code','value','events']) {
  const high = '\ud800';
  reject(key, TypeError, () => check(data,(_,c)=>c.length
    ? {...base,[key]:key==='events'?[high]:high} : base));
}
reject('size', RangeError, () => check(data, (_,c)=>({...base, value:c.length?'x'.repeat(1048576):''})));
reject('escaped-size', RangeError, () => check(data, (_,c)=>({...base, value:c.length?'\0'.repeat(180000):''})));
let state=report.seed;
function rng() {
  state ^= state<<13; state ^= state>>>17; state ^= state<<5;
  return state>>>0;
}
for (let i=0;i<1000;i++) {
  let s='雪\u0000\n"\ufeff😀';
  for (let j=0;j<5;j++) {
    const v=rng()%0x110000;
    if (v<0xd800 || v>0xdfff) s+=String.fromCodePoint(v);
  }
  for (const [x,y] of [[base,{...base,code:s}],[base,{...base,value:s}],
                      [base,{...base,events:[s]}],[{...base,events:['']},{...base,events:[s]}]]) {
    const obs=(_,c)=>c.length?y:x;
    const raw=JSON.stringify(check(data,obs));
    const r=verifyWitness(raw,obs);
    assert.ok(r.status==='FAIL' && r.original && r.reduced);
    report.roundtrips++;
  }
}
const input=join(out,'input.bin');
writeFileSync(input,data,{flag:'wx'});
for (const [name, source] of Object.entries({
  null:'export function observe(){throw null}',
  primitive:'export function observe(){throw "bad input"}',
  accessor:'export function observe(){throw {get message(){throw null}}}',
  async:'export async function observe(){throw new Error("rejected")}',
  predicate:'export function observe(){return {code:"OK",value:"",events:[]}} export async function domain(){throw null}',
  surrogate:'export function observe(_,c){return {code:"OK",value:c.length?"\\ud800":"",events:[]}}',
})) {
  const module=join(out,name+'.mjs'), dest=join(out,name+'.json');
  writeFileSync(module,source,{flag:'wx'});
  const p=spawnSync(process.execPath,['scripts/stream-cli.mjs','check',module,input,'--out',dest],
    {encoding:'utf8',windowsHide:true,timeout:15000});
  let r;
  try { r=JSON.parse(p.stdout); } catch {}
  const valid=p.status===2 && r?.status==='ERROR' && typeof r.message==='string' && !!r.message
    && !existsSync(dest) && p.stderr==='';
  report.cli.push({name,exit:p.status,valid,created:existsSync(dest)});
  if (!valid) report.failures.push('cli-'+name);
}
report.status=report.failures.length?'FAIL':'PASS';
writeFileSync(join(out,'boundaries.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report));
if (report.status!=='PASS') process.exitCode=1;
