const labels={
  name:['CSV 分块实验室','CSV split lab'],offline:['离线运行','Offline'],title:['同一份 CSV，第一行去哪了？','Same CSV. Where did the first row go?'],
  lead:['改变读取边界，比较出错前已经交付的记录。','Change the read boundaries and compare records delivered before an error.'],
  export:['导出回归测试','Export regression'],sample:['输入样例','Input'],edit:['编辑输入','Edit input'],
  split:['切点偏移','Split offsets'],none:['整段','Unsplit'],each:['逐字节','Byte by byte'],reset:['重置切点','Reset cuts'],
  lengths:['每次读取的字节数','Bytes per read'],instruction:['点数字添加或移除切点。黄色表示已选。','Toggle numbered cuts. Selected cuts are gold.'],
  search:['自动搜索与缩减','Search and reduction'],details:['查看运行记录','Inspect runs'],apply:['载入缩减反例','Load reduced case'],
  foot:['MoonProbe 0.5.0　·　MoonBit 编译至 JavaScript','MoonProbe 0.5.0　·　MoonBit compiled to JavaScript'],
  about:['读法与版本','Method & versions'],license:['开源许可','Licences'],bounds:['输入 2 到 64 个字节。需要保留 CRLF 或无效 UTF-8 时请用十六进制。','Enter 2–64 bytes. Use hex to preserve CRLF or invalid UTF-8.'],
  hex:['十六进制','Hex'],text:['UTF-8 文本','UTF-8 text'],header:['第一行为表头','First row is a header'],cap:['每个字段最多 3 字节','3-byte field limit'],
  private:['此文件离线计算。导出内容包含完整输入，请勿分享敏感样例。','This file runs offline. Exports contain the exact bytes. Keep private samples private.'],
  cancel:['取消','Cancel'],run:['运行两版读取器','Run both readers'],close:['关闭','Close'],
  reduced:['非法引号前的完整行','A row before a bare quote'],quote:['14 字节原始样例','Original 14-byte case'],two:['两行后出现错误','Two rows before an error'],
  headerCase:['所有读法都丢表头','A header missed in every read'],arity:['字段数不匹配','Mismatched field count'],limit:['达到字段长度限制','Field length exceeded'],
  eof:['引号未闭合','Unterminated quote'],embedded:['带换行的字段','Multiline quoted field'],bytes:['含非 UTF-8 字节','Non-UTF-8 bytes'],
  'no-rows':['首行直接出错','Error on the first line'],custom:['自定义输入','Custom input'],
  original:['原版','Original'],fixed:['修复候选','Proposed fix'],reader:['读取器','Reader'],whole:['整段读入','Unsplit read'],splitRead:['按切点读入','Scheduled reads'],
  bad:['分块结果不同','Different across reads'],miss:['未满足预期','Missed expectation'],good:['本组符合预期','Matches expectation'],agree:['本组分块一致','Same across reads'],
  headerEvent:['表头','Header'],empty:['未交付记录','No records'],end:['正常结束','End of input'],
  customNote:['没有手写预期，仅比较两种读法。','No manual oracle. Only the two reads are compared.'],
  equalMiss:['整段和分块都没有交付预期的表头 h。只检查切法能否一致，会漏掉这个问题。','Both reads omit the expected header h. Partition checks alone cannot catch this.'],
  expectedMiss:['原版结果一致，但未交付预期的完整记录。试一下逐字节读取。','The original reads agree but miss an expected record. Try byte-by-byte reads.'],
  noCuts:['当前没有切点，两列都整段读取。','No cuts selected. Both columns read the whole input.'],
  quoteCause:['原版提前报告第二行的引号错误，整段读取时第一行 a 消失。候选版两次都先交付 a，再报错。','The original reports a quote error on line 2 before returning a in the unsplit read. Both reads of the candidate return a first.'],
  genericBad:['两列输入字节相同。原版改变了交付顺序、记录内容或终态。','The bytes are identical. The original changed the events or the terminal status.'],
  equalGood:['两种读法都满足手写预期。出现语法错误时，错误位置和已交付记录也要正确。','Both reads satisfy the manual oracle. For malformed input this includes the location of the error and all prior records.'],
  inputError:['请输入 2 到 64 个完整字节。十六进制只接受 0–9、A–F 和空白。','Enter 2–64 full bytes. Hex accepts 0–9, A–F and whitespace.'],
  invalidUtf:['无法无损转换为文本，请继续使用十六进制。','Cannot convert these bytes to text without loss. Continue using hex.'],
  detailsIntro:['切点从 1 开始。whole 和 split 对应上面两列。搜索结果含原始数据和缩减后的字节，使用 Base64 表示。','Offsets start at 1. Whole and split correspond to the columns above. Search reports include original and reduced bytes in Base64.'],
  save:['下载 ZIP','Download ZIP'],report:['下载 JSON','Download JSON'],byteCount:['字节','bytes'],
  exportInfo:['压缩包内有独立的 MoonBit 测试模块。解压到现有工作区之外，进入 csv-regression 目录运行 moon test --target js。首次运行需要联网获取依赖。','Extract the standalone test module outside any existing workspace. In csv-regression run moon test --target js. Initial dependency resolution requires a connection.'],
  aboutInfo:['两版读取器使用同一份输入、读取上限和 MoonProbe 驱动。候选行为由提案定义，是否合入请查看上游。','Both readers have the same input, read limit and MoonProbe adapter. The proposal defines the candidate behaviour. Check upstream for its review status.'],
  notes:['下列许可证和声明随编译产物提供。','The compiled programs include these licences and notices.'],
  caught:['执行失败，请重置样例。','Execution failed. Please reset the sample.'],
  unexpected:['候选版在本组仍有差异或未满足预期。请保存记录复核。','The candidate differs or misses the expectation. Save the report for review.']
};
const $=s=>document.getElementById(s);
let language=0, current, cuts=[], scans=[], latest=null, mode='hex';
const L=(zh,en)=>language ? en:zh;
const tr=k=>labels[k][language];
function node(tag,text,cls) {
  const n=document.createElement(tag);
  if(text!==null)n.textContent=text;
  if(cls)n.className=cls;
  return n;
}
function unhex(s) {
  const compact=s.replace(/\s/g,'');
  if(!/^(?:[0-9a-fA-F]{2}){2,64}$/.test(compact))throw Error('bad bytes');
  return Uint8Array.from(compact.match(/../g),hex=>parseInt(hex,16));
}
const hex=(data,sep='')=>Array.from(data,hexByte).join(sep);
const toBytes=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
const ordered=['reduced','quote','two','header','arity','limit','eof','embedded','bytes','no-rows'];
const specs=new Map(config.inputs.map(s=>[s.id,{...s,data:unhex(s.hex)}]));
const sampleName=id=>tr(id==='header'?'headerCase':id);
const eventEquals=(a,b)=>a.status===b.status&&JSON.stringify(a.events)===JSON.stringify(b.events);
const initialCuts=s=>s.id==='reduced'?[3]:s.id==='two'?[4]:s.id==='quote'?[3]:[Math.floor(s.data.length/2)];
function identify(data,header,cap) {
  const s=hex(data);
  return Array.from(specs.values()).find(r=>r.hex===s&&r.header===header&&r.cap===cap)||
    {data,hex:s,header,cap,id:'custom',expected:null};
}
function call(fn,...args) {
  const r=JSON.parse(fn(...args));
  if(r.error || r.status==='UNSTABLE')throw Error('unstable or invalid example');
  return r;
}
function describe(s) {
  const bits=[s.data.length+' '+tr('byteCount')];
  if(s.header)bits.push(tr('header'));
  if(s.cap)bits.push(tr('cap'));
  return bits.join(' · ');
}
function setExample(s,plan=initialCuts(s)) {
  const results=[csv,candidate].map(mod=>call(mod.searchReads,s.data,s.header,s.cap));
  current=s;cuts=plan;scans=results;
  $('notice').hidden=true;
  render();
  $('track').scrollLeft=0;
}
function updatePicker(){
  const options=ordered.map(id=>new Option(sampleName(id),id));
  if(current.id==='custom')options.push(new Option(sampleName('custom'),'custom'));
  $('example').replaceChildren(...options);
  $('example').value=current.id;
  $('summaryMeta').textContent=describe(current);
  $('example').setAttribute('aria-label',tr('sample')+' · '+describe(current));
}
function displayByte(x) {
  return x===10?'LF':x===13?'CR':x===9?'HT':x===32?'␣':x>32&&x<127?String.fromCharCode(x):'·';
}
function track(){
  const rail=$('track');
  rail.replaceChildren();
  rail.setAttribute('aria-label',tr('instruction'));
  current.data.forEach((x,i)=>{
    if(i){
      const toggle=node('button',null,'splice');
      toggle.dataset.cut=i;
      toggle.setAttribute('aria-label',L('切点 ','Cut ')+i);
      toggle.append(node('b',String(i)));
      toggle.onclick=()=>{
        const next=cuts.includes(i)?cuts.filter(k=>k!==i):[...cuts,i].sort((a,b)=>a-b);
        selectCuts(next);
      };
      rail.append(toggle);
    }
    const el=node('span',null,'byte');
    el.append(node('span',displayByte(x),'symbol'),node('span',hexByte(x).toUpperCase(),'hex'));
    el.setAttribute('aria-label',L('字节 ','Byte ')+(i+1)+', 0x'+hexByte(x));
    rail.append(el);
  });
}
function renderMap(){
  const panel=$('map'),note=$('censusNote');
  const key=current.id;
  panel.replaceChildren();
  panel.hidden=true;note.hidden=true;
  if(!current.expected)return;
  const item=v=>config.census[v].rows.find(r=>r.case===key);
  const base=item('csv'),fixed=item('candidate');
  const whole=base.nonempty+1;
  const count=base.readsMissingRecords, fixedCount=fixed.readsMissingRecords;
  note.textContent=L(
    '单独枚举全部 '+whole+' 种读法（含整段），原版 '+count+' 种缺记录，候选版 '+fixedCount+' 种。',
    'All '+whole+' read plans including unsplit, independently enumerated. Missing records in '+count+' original and '+fixedCount+' proposed reads.');
  note.hidden=false;
  if(current.data.length>4)return;
  const caption=node('div',null,'caption');
  caption.append(node('span',L('全部读法（含整段）','All plans incl. unsplit')),
    node('b',L('原版缺记录 '+count+' / '+whole,'Original misses '+count+' / '+whole)));
  const bits=node('div',null,'bits');
  let misses=0;
  for(let mask=0;mask<whole;mask++){
    const plan=[];
    for(let k=1;k<current.data.length;k++)if(mask & (1<<(k-1)))plan.push(k);
    const result=call(csv.inspectRead,current.data,Int32Array.from(plan),current.header,current.cap);
    const lost=!eventEquals(result.split,current.expected);
    if(lost)misses++;
    const btn=node('button',lost?'×':'✓',lost?'lost':'');
    const hint=tr('split')+' ['+plan.join(', ')+'] · '+(lost?tr('miss'):tr('good'));
    btn.setAttribute('aria-label',hint);btn.title=hint;
    btn.dataset.plan=plan.join(',');
    btn.onclick=()=>selectCuts(plan);
    bits.append(btn);
  }
  if(misses!==count)throw Error('stale census');
  panel.append(caption,bits,node('small',L('点格子加载对应切点。× 表示漏交付。','Select a plan. × means a missing record.')));
  panel.hidden=false;
}
function markCuts(){
  $('map').querySelectorAll('button').forEach(e=>e.setAttribute('aria-pressed',String(e.dataset.plan===cuts.join(','))));
  let tail=false;
  for(const el of $('track').children){
    if(el.dataset.cut){
      const active=cuts.includes(Number(el.dataset.cut));
      el.setAttribute('aria-pressed',String(active));
      if(active)tail=!tail;
    }else el.classList.toggle('tail',tail);
  }
  const plan=[0,...cuts,current.data.length];
  $('chunks').textContent=plan.slice(1).map((k,i)=>k-plan[i]).join(' + ');
  $('splitValue').textContent='['+cuts.join(', ')+']';
}
function decodeField(s){
  const bytes=toBytes(s);
  try {
    return JSON.stringify(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes));
  }catch{return '0x'+hex(bytes);}
}
function renderCell(result,label){
  const missed=current.expected&&!eventEquals(current.expected,result);
  const el=node('div',null,'cell'+(missed?' badcell':''));
  el.append(node('span',label,'mobile'));
  if(!result.events.length)el.append(node('div',tr('empty'),'value'));
  for(const ev of result.events){
    const line=node('div',null,'value');
    if(ev.startsWith('row/')){
      const n=ev.split('/')[1];
      const fields=JSON.parse(ev.slice(n.length+5));
      line.append(node('span',L('第 '+n+' 行','Row '+n)),node('code',fields.map(decodeField).join(' , ')));
    }else if(ev.startsWith('header/')){
      line.append(node('span',tr('headerEvent')),node('code',ev.slice(7)));
    }else line.textContent=ev;
    el.append(line);
  }
  let terminal=result.status;
  if(terminal==='EOF')terminal=tr('end')+' · EOF';
  el.append(node('div',terminal,'terminal'));
  return el;
}
function verdictClass(r){
  if(r.difference)return 'bad';
  if(!current.expected)return 'agree';
  return eventEquals(current.expected,r.whole)?'good':'miss';
}
function buildMatrix(){
  const plans=[csv,candidate].map(mod=>call(mod.inspectRead,current.data,Int32Array.from(cuts),current.header,current.cap));
  latest={format:'moonprobe.csv/1',input:current.hex,cuts:[...cuts],header:current.header,
    maxFieldOverride:current.cap||null,expectation:current.expected,
    original:{selected:plans[0],search:scans[0]},candidate:{selected:plans[1],search:scans[1]}};
  const rack=$('matrix');
  rack.replaceChildren(...['reader','whole','splitRead'].map(k=>node('div',tr(k),'hd')));
  plans.forEach((p,i)=>{
    const who=node('div',null,'who');
    const title=node('h3',i?tr('fixed')+' · PR #1':tr('original')+' · 0.1.0');
    const v=verdictClass(p);
    const verdict=node('div',tr(v),'verdict '+(v==='miss'?'bad':v));
    const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');
    icon.setAttribute('viewBox','0 0 22 22');
    icon.setAttribute('aria-hidden','true');
    const d=document.createElementNS('http://www.w3.org/2000/svg','path');
    d.setAttribute('d','M21 11a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M'+(v==='miss'||v==='bad'?'11 6v6m0 3v.5':v==='agree'?'6 9h10M6 13h10':'6 11l3 3 7-7'));
    d.setAttribute('fill','none');d.setAttribute('stroke','currentColor');d.setAttribute('stroke-width','1.9');d.setAttribute('stroke-linecap','round');
    icon.append(d);verdict.prepend(icon);
    who.append(title,verdict);
    rack.append(who,renderCell(p.whole,tr('whole')),renderCell(p.split,tr('splitRead')));
  });
  const v=verdictClass(plans[0]),v2=verdictClass(plans[1]);
  const key=['miss','bad'].includes(v2)?'unexpected':
    v==='miss'&&current.id==='header'?'equalMiss':
    v==='bad'&&['quote','reduced'].includes(current.id)?'quoteCause':
    v==='bad'?'genericBad':
    v==='miss'?'expectedMiss':!cuts.length?'noCuts':!current.expected?'customNote':'equalGood';
  const hint=$('hint');
  hint.replaceChildren(node('b',L('怎么看','How to read it')),document.createTextNode(tr(key)));
  if(!current.expected && key!=='customNote')hint.append(' '+tr('customNote'));
}
function searchSummary(){
  const [old,fix]=scans;
  const count=String(fix.checked).replace(/\B(?=(\d{3})+(?!\d))/g,',');
  const n=current.data.length,m=toBytes(old.bytes).length;
  const found=old.status==='FAIL';
  const plan='['+old.cuts.join(', ')+']';
  const primary=!found?
    L('原版在已查的 '+old.checked+' 种切法中无差异。','Original agrees across '+old.checked+' tested splits.'):
    m===n?L('原版有分块差异，缩减切点 '+plan+'。','Original differs. Reduced cuts '+plan+'.'):
    L('原版 '+n+' → '+m+' 字节，缩减切点 '+plan+'。','Original '+n+' → '+m+' bytes, reduced cuts '+plan+'.');
  const secondary=fix.status==='FAIL'?L('候选版仍有差异。','The candidate still differs.'):
    fix.exhaustive?L('候选版全部 '+count+' 种非空切分一致。','Candidate agrees on all '+count+' nonempty splits.'):
      L('候选版已试 '+count+' 种切法，未穷举。','Candidate agrees on '+count+' sampled splits.');
  $('scan').textContent=primary+' '+secondary;
  $('apply').hidden=!found;
  if(found){
    const already=current.hex===hex(toBytes(old.bytes))&&cuts.join()===old.cuts.join();
    $('apply').textContent=already?tr('apply'):L('载入反例 '+plan,'Use cuts '+plan);
    $('apply').hidden=already;
  }
}
function selectCuts(plan){
  cuts=[...plan];
  markCuts();
  buildMatrix();
  searchSummary();
}
function render(){
  document.documentElement.lang=language?'en':'zh-CN';
  document.title='MoonProbe · '+tr('name');
  document.querySelectorAll('[data-t]').forEach(el=>el.textContent=tr(el.dataset.t));
  $('language').textContent=L('English','中文');
  $('close').setAttribute('aria-label',tr('close'));
  $('source').setAttribute('aria-label',tr('edit'));
  updatePicker();track();renderMap();selectCuts(cuts);
  for(const id of ['export','mobileExport','inspect','apply'])$(id).disabled=false;
}
function openDialog(title,edit){
  $('heading').textContent=title;
  $('editor').hidden=!edit;
  $('information').hidden=edit;
  $('modal').showModal();
  $('modal').scrollTop=0;
}
function showInfo(title,info,body,download,caption){
  $('intro').textContent=info;
  $('body').textContent=body||'';
  $('body').scrollTop=0;
  $('save').hidden=!download;
  $('save').textContent=caption||'';
  $('save').onclick=download||null;
  openDialog(title,false);
}
function save(blob,filename){
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');
  a.href=url;a.download=filename;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),10000);
}
function exportTest(){
  if(!cuts.length&&!current.expected){
    showInfo(tr('export'),tr('customNote'),L('请至少选择一个切点，再导出这条自定义测试。','Select at least one cut before exporting this custom test.'));
    return;
  }
  const files=makeRegression(current,cuts);
  const read=latest.original.selected;
  const v=verdictClass(read);
  const note=v==='bad'||v==='miss'?
    L('预期原版测试失败。','The original is expected to fail.'):
    L('预期原版在当前切点通过。','The original should pass at these selected cuts.');
  showInfo(tr('export'),tr('exportInfo')+' '+note+' '+tr('private'),
    'moon test --target js --deny-warn\n\n'+files['partition_test.mbt'].split('///|\ntest ').at(-1).replace(/^"/,'test "'),
    ()=>save(archiveText(files),'MoonProbe-CSV-regression.zip'),tr('save'));
}
function readInput(m) {
  const bytes=m==='hex'?unhex($('source').value):new TextEncoder().encode($('source').value);
  if(bytes.length<2||bytes.length>64)throw Error('length');
  return bytes;
}
function selectMode(next) {
  document.querySelectorAll('input[name="mode"]').forEach(x=>x.checked=x.value===next);
  mode=next;
}
function changeMode(next){
  try{
    const data=readInput(mode);
    if(next==='text'&&data.includes(13))throw Error('CR');
    const value=next==='hex'?hex(data,' '):new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(data);
    $('source').value=value;selectMode(next);$('invalid').textContent='';
  }catch{
    if(!$('source').value.trim()){selectMode(next);$('source').value='';$('invalid').textContent='';return;}
    selectMode(mode);$('invalid').textContent=tr(next==='text'?'invalidUtf':'inputError');
  }
}
function failUI(){
  $('notice').textContent=tr('caught');$('notice').hidden=false;
  for(const id of ['export','mobileExport','inspect','apply'])$(id).disabled=true;
}
window.addEventListener('error',failUI);
window.addEventListener('unhandledrejection',failUI);
$('example').onchange=e=>{if(specs.has(e.target.value))setExample(specs.get(e.target.value));};
$('none').onclick=()=>selectCuts([]);
$('each').onclick=()=>selectCuts(Array.from({length:current.data.length-1},(_,i)=>i+1));
$('reset').onclick=()=>selectCuts(initialCuts(current));
$('language').onclick=()=>{language=1-language;render();};
$('apply').onclick=()=>{
  const r=scans[0];
  setExample(identify(toBytes(r.bytes),current.header,current.cap),r.cuts);
};
$('close').onclick=$('cancel').onclick=()=>$('modal').close();
$('export').onclick=$('mobileExport').onclick=exportTest;
$('inspect').onclick=()=>{
  const json=JSON.stringify(latest,null,2)+'\n';
  showInfo(tr('details'),tr('detailsIntro')+' '+tr('private'),json,
    ()=>save(new Blob([json],{type:'application/json'}),'MoonProbe-CSV-report.json'),tr('report'));
};
$('edit').onclick=()=>{
  selectMode('hex');
  $('source').value=hex(current.data,' ');
  $('invalid').textContent='';$('header').checked=current.header;$('cap').checked=!!current.cap;
  openDialog(tr('edit'),true);
  $('source').focus();
};
document.querySelectorAll('input[name="mode"]').forEach(e=>e.onchange=()=>changeMode(e.value));
$('run').onclick=()=>{
  let data;
  try{data=readInput(mode);}catch{$('invalid').textContent=tr('inputError');return;}
  setExample(identify(data,$('header').checked,$('cap').checked?3:0));
  $('modal').close();
};
$('license').onclick=()=>showInfo(tr('license'),tr('notes'),config.notices);
$('about').onclick=()=>showInfo(tr('about'),tr('aboutInfo'),[
  'MoonProbe 0.5.0 · MoonBit v1.0.0-rc2+ca74ebe6d',
  'mooncsv 0.1.0 · 6035bc2da7fdb609e077669590309bc6e6918faf',
  'PR #1 · 2cafd090b13d346ef9a7210f345a1f3898278970',
  'https://github.com/moonbitstack/mooncsv/pull/1',
  '',
  L('白色字符下方为十六进制字节。LF 是换行，CR 是回车，HT 是制表符。数字 k 表示第 k 个字节之后的切点。','Below each character is its hex byte. LF is line feed, CR is carriage return, HT is tab. Cut k is after byte k.'),
  L('上方只对照选中的切点与整段读取。自动搜索单独检查其他非空分块，遇到稳定差异便停止。','The table compares the selected cuts with an unsplit read. The search examines other nonempty schedules, stopping at a stable difference.'),
  L('2 至 14 字节最多检查 8,191 种非空分块。更长时预算 256 种。缩减预算 256 步，不保证全局最小。','For 2–14 bytes the search checks at most 8,191 nonempty splits. Longer inputs sample up to 256. Reduction has a budget of 256 attempts and does not prove a global minimum.'),
  L('预置输入有逐条手写的记录和错误位置预期。自定义输入只检查分块一致性。导出的测试只验证已选切法。','Presets have hand-written expectations for events and terminal statuses. Custom inputs only compare splits. The exported test exercises just the chosen cuts.'),
  L('每个预置样例均由另一份不依赖 MoonProbe 的读取程序在三个后端复验。汇总计数包含整段。红格表示原版少交付了预期的记录或表头。','A separate reader without MoonProbe checked every preset on three backends. Totals include unsplit. Red boxes indicate missing records or headers.'),
  L('ZIP 包含原始字节。CSV 报告为本实验室格式，不能直接用作 stream-cli 的单个见证文件。','ZIP files contain the raw input. The JSON report is a lab record, not a single stream-cli witness.')
].join('\n\n'));
setExample(specs.get('reduced'));
