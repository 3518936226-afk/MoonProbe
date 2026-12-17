'use strict';
const $=id=>document.getElementById(id);
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
let tab=0,selection=[2],word='ABA',cuts=[1,2],budget=12,choice=0,patched=false,preview,repair,witness,details,job=0;
const length64=s=>atob(s).length;
const marks=(s,c)=>[...s].map((x,i)=>(c.includes(i)?' | ':'')+x).join('');
const status=(ok,label)=>'<span class="pill '+(ok?'ok':'')+'">'+esc(label)+'</span>';
const pair=(label,v,cls='')=>'<div class="pair"><span>'+esc(label)+'</span><b class="'+cls+'">'+esc(v)+'</b></div>';
function tiles(s,positions){
 let body='';
 for(let i=0;i<s.length;i++){
  if(i)body+='<button class="sep" aria-pressed="'+positions.includes(i)+'" aria-label="在第 '+i+' 个字节后切分" data-pos="'+i+'"><span>'+ (positions.includes(i)?'Ⅱ':'+')+'</span></button>';
  if(i===4&&s.length>=7)body+='<i class="split" aria-hidden="true"></i>';
  body+='<div class="byte '+(tab===0&&i===1?'diff':'')+'"><b>'+esc(s[i])+'</b><small>'+s.charCodeAt(i).toString(16).toUpperCase().padStart(2,'0')+'</small></div>';
 }
 return '<div class="tiles '+(s.length>4?'compact':'')+'">'+body+'</div>';
}
function display(subject,title,lead,left,right,steps){
 $('main').innerHTML='<div class="headline"><div><div class="meta">'+subject+'</div><h1>'+title+'</h1><p>'+lead+'</p></div><button class="link" id="rerun">↻　重新运行</button></div><div class="desk"><section class="stage">'+left+'</section><section class="board" aria-live="polite">'+right+'</section></div><section class="track">'+steps.map(([name,text])=>'<div><b>'+name+'</b><p>'+text+'</p></div>').join('')+'</section>';
 $('rerun').onclick=()=>launch(tab,true);
 $('detail').onclick=()=>openDetails('本次运行的原始结果',JSON.stringify(details,null,2),!!witness);
 for(const b of document.querySelectorAll('[data-pos]')){
  b.onclick=()=>{
   const pos=Number(b.dataset.pos);
   const list=tab===0?selection:cuts;
   if(list.includes(pos))list.splice(list.indexOf(pos),1);else list.push(pos);
   list.sort((a,b)=>a-b);render();
   document.querySelector('[data-pos="'+pos+'"]').focus({preventScroll:true});
  }
 }
}
const inspect='<button class="secondary" id="detail">查看证据</button>';
function showPreview(){
 const {before:b,after:f}=preview;
 const input=atob(b.witness.bytes);
 const row=b.schedules.find(x=>String(x.cuts)===String(selection));
 const view=t=>Array.isArray(t)?'“'+t[1].text+'”':'没有预览';
 const whole=patched?f.preview:b.schedules.find(x=>x.cuts.length===0).preview;
 const actual=patched?f.preview:row.preview;
 const same=view(whole)===view(actual);
 witness=b.witness;details={selectedOriginal:row,original:b,candidate:f,candidateInference:'候选程序穷举所有前缀切分。当前切分结果由穷举通过和整块预览共同推得。'};
 display('MoonStream　/　前缀检查','同样的三个字节，为什么少了一个 a？','一个 JSON 字符串停在反斜线后。字符 a 已经读完，预览却会随分片方式变化。',
  '<div class="level"><h2>选择字节切点</h2><button id="reset" class="link">还原反例</button></div>'+
  tiles(input,selection)+'<div><div class="trace">feed　<b>'+esc(marks(input,selection))+'</b></div><p class="space">点击字节间的符号改变切点。下方数字是十六进制字节值。</p></div>',
  '<div class="level"><h2>'+(patched?'本地候选修复':'上游原始版本')+'</h2>'+status(same,same?'本组一致':'预览不同')+'</div><div>'+
  pair('整块输入',view(whole),'cn')+pair(patched?'当前切分（穷举推得）':'当前切分',view(actual),'cn '+(same?'good':'bad'))+'</div><p>'+
  (patched?'所有前缀切分都与整块预览一致。候选修复交付已解码的 a，转义仍未完成。补丁尚未提交上游。':
   same?'这组切点没有暴露差异。试试在 a 后切开，或点击「还原反例」。':'两边都返回未完成。只有在 a 后断开时，解析器才先交付这个已经读到的字符。')+
  '</p><div class="actions"><button id="patch" class="primary">'+(patched?'查看原始版本':'在候选版回放')+'</button>'+inspect+'</div>',
  [['完整字符串','9 字节输入的 '+(b.completeNonempty+1)+' 种交付方式都通过。'],['搜索截断位置','第 '+b.scan.checked+' 个分片计划发现差异，'+length64(witness.original)+' 字节缩至 '+input.length+' 字节。'],['候选版复验',f.all.checked+' 个前缀计划全部通过。维护者尚未确认前缀契约。']]);
 $('patch').onclick=()=>{patched=!patched;render()};
 $('reset').onclick=()=>{selection=b.witness.cuts.slice();patched=false;render()};
}
function showRepair(){
 const b=repair.before, item=[b,repair.fixed,repair.current][choice], issue=b.comparison;
 const c=item.checkpoints;
 const ok=item.verification.status==='PASS';
 details=repair;witness=issue;
 const gauge=c.map(r=>'<div><div class="level"><span>'+r.bytes+' 字节</span><b>'+r.offset+' / '+r.expectedOffset+'</b></div><div class="bar"><i class="'+(+r.offset?'':'empty')+'" style="width:'+Math.max(0,Math.min(100,100*Number(r.offset)/Number(r.expectedOffset)))+'%"></i></div></div>').join('');
 display('RepairStream　/　历史回归','每种切法都一致，答案就对了吗？','三个版本读取同一段包含重叠草稿的输入。独立规格要求读到最后一个右花括号时，正文就应稳定，无需等待 finalize()。',
 '<div class="level"><h2>已确认的正文偏移</h2><span class="sub">实际值 / 预期值</span></div><div class="gauge">'+gauge+'</div><div class="settings">'+['修复前','修复提交','0.5.0'].map((t,i)=>'<button data-variant="'+i+'" class="'+(i===choice?'primary':'secondary')+'" aria-pressed="'+(i===choice)+'">'+t+'</button>').join('')+'</div>',
 '<div class="level"><h2>两种检查</h2>'+status(ok,ok?'回放通过':'漏掉稳定状态')+'</div><div>'+pair('仅比较切分',item.check.status,'good')+pair('独立参考',item.comparison.status,ok?'good':'bad')+'</div><p>'+(ok?'原始输入与缩减反例都返回稳定状态，修复前保存的两份差异都已消失。':'整段和分片都停在同一个错误状态。去掉所有切点，仍能重现。这个历史问题已由上游修复。')+'</p><div class="actions"><button id="repair" class="primary">'+(ok?'回到修复前':'在上游修复版回放')+'</button>'+inspect+'</div>',
 [['切分对照','修复前 '+b.check.checked+' 个分片计划都与整段结果相同。'],['缩减反例',length64(issue.original)+' → '+length64(issue.bytes)+' 字节，'+issue.originalCuts.length+' → '+issue.cuts.length+' 个切点。未证明最小。'],['同一份记录','用本次保存的格式 2 见证分别检查两个修复版本。']]);
 $('repair').onclick=()=>{choice=ok?0:1;render()};
 for(const btn of document.querySelectorAll('[data-variant]'))btn.onclick=()=>{choice=+btn.dataset.variant;render()};
}
function showLab(){
 const data=new TextEncoder().encode(word), api=window.MoonProbe;
 const expected=()=>({code:'OK',value:'',events:[]});
 const model={id:'ab/1',expected,domain:()=>true};
 const observe=(b,c)=>({...expected(),code:c.length&&new TextDecoder().decode(b).includes('AB')?'LOST':'OK'});
 const k=api.exactBudget(data,model,{cuts});
 const report=api.compare(data,observe,model,{cuts,shrink:budget});
 const failed=report.status==='FAIL';
 const small=marks(atob(report.bytes),report.cuts);
 const replay=failed?api.verifyComparison(JSON.stringify(report),expected,model):null;
 witness=failed?report:null;details={exactBudget:k,comparison:report,replayWithCorrectReader:replay};
 display('MoonProbe　/　可编辑的合成用例','能把这份反例缩到多小？','模拟一个读取器，只要输入含有相邻的 AB 并且发生切分，就会漏掉结果。试着把预算从 11 调到 12。',
 '<div class="level"><h2>输入与分片</h2><button id="reset" class="link">恢复 A | B | A</button></div>'+tiles(word,cuts)+'<form id="form"><div class="settings"><label>字节串 <input id="word" maxlength="8" value="'+word+'" pattern="[ABab]{1,8}" required></label><label>预算 <input id="budget" type="number" min="0" max="4096" step="1" value="'+budget+'" required></label><button type="submit" class="primary">运行</button></div><p class="space">输入 1–8 个 A 或 B。更改内容后自动逐字节切分。</p></form>',
 '<div class="level"><h2>缩减结果</h2>'+status(!failed,failed?(report.minimal?'已证明最小':'未证明最小'):'本组未触发')+'</div><div>'+pair('保留的输入',small||'空串')+pair('精确预算',k===null?'超过 4096':k,'cn')+pair('本次尝试',report.attempts)+'</div><p>'+(failed?'原始输入和缩减输入在修复后回放'+(replay.status==='PASS'?'均通过。':'仍有差异。'):'至少保留一个切点，并让输入中出现 AB。')+'</p><div class="actions"><button id="boundary" class="primary">'+(k===null?'回到示例':budget===k&&k>0?'预算少一次':'使用精确预算')+'</button>'+inspect+'</div>',
 [['先计算成本','按不同的字节与切点组合计数，相同结果只计算一次。'],['按尺寸比较','先比字节数，再比切点数。预算不足时只尝试部分删除。'],['确认修复','重放原始和缩减两份输入，防止只修复了小例子。']]);
 $('reset').onclick=()=>{word='ABA';cuts=[1,2];budget=12;render()};
 $('boundary').onclick=()=>{if(k===null){$('reset').click();return}budget=(budget===k&&k>0)?k-1:k;render()};
 $('form').onsubmit=e=>{e.preventDefault();const next=$('word').value.toUpperCase();if(!/^[AB]{1,8}$/.test(next))return;if(next!==word){word=next;cuts=Array.from({length:word.length-1},(_,i)=>i+1)}budget=Number($('budget').value);render()};
}
function openDetails(title,text,canSave){
 $('save').textContent=['保存原版失败见证（切点 2）','保存修复前的失败见证','保存本次失败见证'][tab];
 $('dt').textContent=title;$('content').textContent=text;$('save').hidden=!canSave;$('save').style.display=canSave?'':'none';$('modal').showModal();$('content').scrollTop=0;
}
$('save').onclick=()=>{if(!witness)return;const url=URL.createObjectURL(new Blob([JSON.stringify(witness)+'\n'],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=['moonstream','repair','ab'][tab]+'-witness.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),8000)};
$('close').onclick=()=>$('modal').close();
$('sources').onclick=()=>openDetails('来源与开源许可',/*NOTICES*/,false);
function render(){[showPreview,showRepair,showLab][tab]()}
function launch(n,force=false){
 const ticket=++job;
 tab=n;
 for(const b of document.querySelectorAll('[data-tab]'))b.setAttribute('aria-pressed',String(+b.dataset.tab===n));
 const wait=(n===0&&(!preview||force))||(n===1&&(!repair||force));
 function go(){
  if(job!==ticket)return;
  try {
   if(wait&&n===0){preview=runPreview();if(preview.before.verified.status!=='FAIL'||preview.after.replay.status!=='PASS'||preview.after.all.status!=='PASS'||preview.after.all.checked!==502||!preview.after.all.exhaustive)throw Error('前缀复验未达预期')}
   if(wait&&n===1){repair=runRepair();if(repair.before.verification.status!=='FAIL'||repair.fixed.verification.status!=='PASS'||repair.current.verification.status!=='PASS')throw Error('历史复验未达预期')}
   render();
  }catch(e){$('main').innerHTML='<section class="headline"><div><h1>运行没有完成</h1><p>'+esc(e.message)+'</p></div></section>';console.error(e)}
 }
 if(wait){$('main').innerHTML='<div class="headline" role="status"><div><h1>正在本机运行 '+(n?'RepairStream':'MoonStream')+'</h1><p>正在比较原始输入与缩减反例，完成后显示结果。</p></div></div>';setTimeout(go,35)}
 else go();
}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>launch(+b.dataset.tab);
launch(0);

