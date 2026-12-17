// Offline companion to the R6 HTML. Accept only that demo's three record shapes.
// Run with Node.js 24.20.0. No npm install and no user-supplied executable adapters.
import {readFileSync,statSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {basename} from 'node:path';
import {isDeepStrictEqual as equal} from 'node:util';
import {verifyComparison, compare, exactBudget} from './MoonProbe-Node/stream-probe.mjs';

function need(ok, message) {
  if (!ok) throw new Error(message);
}

function execute(program, raw) {
  const entry = fileURLToPath(new URL('./MoonProbe-Node/compiled/'+program+'.cjs', import.meta.url));
  const env = {NODE_DISABLE_COMPILE_CACHE:'1'};
  if (raw) env.MOONPROBE_REFERENCE_WITNESS = raw;
  const result = spawnSync(process.execPath, [entry], {
    env, encoding:'utf8', timeout:30000, windowsHide:true, maxBuffer:1024*1024
  });
  need(!result.error && result.status===0, '无法执行本地用例 '+program);
  return JSON.parse(result.stdout);
}

function checkBoth(w, old, fixed) {
  need(old.status==='FAIL' && equal(old.expected,w.difference) &&
       equal(old.original,w.difference) && equal(old.reduced,w.difference),
       '原文或缩减反例未重现记录中的差异');
  for (const next of fixed) {
    need(next.status==='PASS' && equal(next.expected,w.difference) &&
         next.original===null && next.reduced===null, '修复后的原文或缩减反例仍有差异');
  }
  return ['FAIL', ...fixed.map(()=> 'PASS')];
}

function replay(file) {
  const st=statSync(file);
  need(st.isFile() && st.size>0 && st.size<=8192,'需要本演示直接下载的小型 JSON 文件');
  const raw=new TextDecoder('utf-8',{fatal:true}).decode(readFileSync(file)).trim();
  const w=JSON.parse(raw);
  need(w && raw===JSON.stringify(w) && w.status==='FAIL','需要原样下载的单行失败记录');
  let scope, result;
  if (w.format===1) {
    const before=execute('original');
    need(equal(w,before.witness),'该文件与本机 MoonStream 重新生成的反例不同');
    // This consumer already embeds this one record. It does not import arbitrary input.
    const after=execute('candidate');
    need(after.all.exhaustive && after.all.checked===502 && after.all.status==='PASS',
         '候选程序未通过完整前缀检查');
    scope='MoonStream · 原版重新生成一致，候选版回放内嵌记录';
    result=checkBoth(w,before.verified,[after.replay]);
  } else if (w.format===2 && w.reference==='overlapping-drafts/1') {
    const before=execute('repair-before');
    need(equal(w,before.comparison),'该文件与本机 RepairStream 重新生成的反例不同');
    const repaired=['repair-fixed','repair-current'].map(p=>execute(p,raw).verification);
    scope='RepairStream · 修复前 / 修复提交 / 0.5.0';
    result=checkBoth(w,before.verification,repaired);
  } else if (w.format===2 && w.reference==='ab/1') {
    const bytes=Buffer.from(w.original,'base64');
    need(/^[AB]{1,8}$/.test(bytes.toString('latin1')),'合成输入只能包含 1–8 个 A 或 B');
    const expected=()=>({code:'OK',events:[],value:''});
    const spec={id:'ab/1',expected,domain:()=>true};
    const bad=(data,cuts)=>({...expected(),code:cuts.length && Buffer.from(data).includes('AB')?'LOST':'OK'});
    const costs=exactBudget(bytes,spec,{cuts:w.originalCuts});
    // The report records spent attempts, not the originally requested limit.
    // Re-run at a sufficient exact bound or at the recorded effort for a partial search.
    const bound=w.minimal?costs:w.attempts;
    need(Number.isSafeInteger(bound) && bound>=0 && bound<=4096,'预算记录无效');
    const again=compare(bytes,bad,spec,{cuts:w.originalCuts,shrink:bound});
    need(equal(w,again),'合成用例的输入、切点或缩减记录与重新运行不符');
    result=checkBoth(w,verifyComparison(raw,bad,spec),[verifyComparison(raw,expected,spec)]);
    scope='AB · 合成读取器 / 正确读取器';
  } else {
    throw new Error('请使用本次演示下载的 JSON。通用见证请用 MoonProbe-Node 的回放命令。');
  }
  console.log(JSON.stringify({file:basename(file),scope,result,
    bytes:[Buffer.from(w.original,'base64').length,Buffer.from(w.bytes,'base64').length],
    cuts:[w.originalCuts.length,w.cuts.length],verified:true}));
}

const input=process.argv.slice(2);
if (!input.length) {
  console.log('用法  node replay-download.mjs --samples  或  node replay-download.mjs 文件.json [更多文件.json]');
  process.exitCode=2;
} else {
  const files=input.length===1 && input[0]==='--samples'
    ? ['moonstream','repair','ab'].map(x=>fileURLToPath(new URL('./downloads/'+x+'-witness.json',import.meta.url)))
    : input;
  let passed=0;
  for (const file of files) {
    try {replay(file);passed++}
    catch (error) {
      console.error(JSON.stringify({file:basename(file),verified:false,error:error.message.slice(0,180)}));
    }
  }
  console.log('复验通过 '+passed+' / '+files.length+'。首项 FAIL 表示已重现原问题。');
  if (passed!==files.length) process.exitCode=2;
}
