'use strict';
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {createHash}=require('node:crypto');
const {chromium}=require(process.env.PW_BIND||'playwright-core');
const [input,out]=process.argv.slice(2).map(v=>path.resolve(v));
const file=name=>path.join(out,name);
const fingerprint=file=>createHash('sha256').update(fs.readFileSync(file)).digest('hex');
(async()=>{
  fs.mkdirSync(out);
  const ctx=await chromium.launchPersistentContext(file('profile'),{
    headless:true,offline:true,executablePath:process.env.EDGE_PATH||undefined,
    downloadsPath:file('downloads'),artifactsDir:file('artifacts'),timeout:30000,
    args:['--no-first-run','--disable-background-networking','--disable-sync','--disable-component-update',
          '--disable-breakpad','--disable-crash-reporter','--disk-cache-dir='+file('cache')],
    viewport:{width:1360,height:900}
  });
  const pg=ctx.pages()[0], requests=[],errors=[],layouts=[],exports=[],stats=[];
  pg.setDefaultTimeout(7000);
  ctx.on('request',r=>{if(/^https?:/.test(r.url()))requests.push(r.url());});
  pg.on('pageerror',e=>errors.push(e.message.slice(0,170)));
  pg.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,170));});
  const $=s=>pg.locator(s),click=s=>$(s).click(),content=s=>$(s).innerText();
  const pick=async name=>$('#example').selectOption(name);
  async function shot(name,w,h) {
    await pg.setViewportSize({width:w,height:h});
    await pg.screenshot({path:file(name+'.png'),fullPage:true});
    const result=await pg.evaluate(()=>({actual:document.documentElement.scrollWidth,
      elements:Array.from(document.querySelectorAll('h1,.verdict,.aside button,.hint,.rack>.cell,.byte,.primary')).filter(e=>e.offsetWidth&&e.scrollWidth>e.clientWidth+2).map(e=>e.className)}));
    layouts.push({name,w,h,...result});
    assert.equal(result.actual,w,name+' page overflow');
    assert.deepEqual(result.elements,[],name+' elements overflow');
  }
  async function download(name){
    const event=pg.waitForEvent('download');
    await click('#save');
    const handle=await event;
    const dest=file(name);
    await handle.saveAs(dest);
    exports.push({name,sha256:fingerprint(dest),bytes:fs.statSync(dest).size});
    await click('#close');
  }
  try {
    await pg.goto(pathToFileURL(input).href);
    await shot('original',1360,900);
    assert.deepEqual(errors,[]);
    assert.equal(await content('#splitValue'),'[3]');
    assert.equal(await $('.rack .badcell').count(),1);
    assert.match(await content('.rack .badcell'),/未交付/);
    assert.match(await content('#hint'),/第一行 a/);
    assert.equal(await $('#map button').count(),8);
    assert.equal(await $('#map .lost').count(),2);
    await click('[data-plan="1"]');assert.equal(await content('#splitValue'),'[1]');
    await click('[data-plan="3"]');assert.equal(await content('#splitValue'),'[3]');
    await click('#export');await download('reduced.zip');
    await click('#none');assert.equal(await content('#splitValue'),'[]');
    assert.equal(await $('.rack .badcell').count(),2);
    await click('#each');assert.equal(await content('#splitValue'),'[1, 2, 3]');
    await click('[data-cut="2"]');assert.equal(await content('#splitValue'),'[1, 3]');
    await $('[data-cut="1"]').press('Space');assert.equal(await content('#splitValue'),'[3]');
    await click('#inspect');await download('selected.json');
    const log=JSON.parse(fs.readFileSync(file('selected.json')));
    assert.deepEqual(log.cuts,[3]);
    assert.equal(log.original.selected.difference.kind,'EVENT_COUNT');
    assert.equal(log.candidate.selected.difference,null);
    await pick('quote');assert.match(await content('#scan'),/14 → 4/);
    await click('#apply');assert.equal(await $('#example').inputValue(),'reduced');
    for(const id of ['reduced','quote','two','header','arity','limit','eof','embedded','bytes','no-rows']){
      await pick(id);await click('#each');
      const verdicts=await $('.verdict').allTextContents();stats.push({id,verdicts});
      assert.equal(verdicts[1],'本组符合预期');
      if(id==='header') {
        assert.match(await content('#hint'),/表头 h/);
        assert.equal(verdicts[0],'未满足预期');
        await shot('header',1210,845);
      } else if(['reduced','quote','two','arity','limit'].includes(id))assert.equal(verdicts[0],'分块结果不同');
      else assert.equal(verdicts[0],'本组符合预期');
    }
    await pick('bytes');await click('#edit');await click('input[value="text"]');
    assert.match(await content('#invalid'),/无损/);await click('#cancel');
    await pick('reduced');await click('#edit');await $('#source').fill('a2 z');await click('#run');
    assert.match(await content('#invalid'),/2 到 64/);
    await $('#source').fill('00 '.repeat(65));await click('#run');assert.ok(await $('#invalid').isVisible());
    await $('#source').fill('61 62');await click('input[value="text"]');assert.equal(await $('#source').inputValue(),'ab');
    const s='</script><svg onload=alert(1)>\n雪';
    await $('#source').fill(s);await click('#run');
    assert.equal(await $('#example').inputValue(),'custom');
    assert.equal(await $('svg[onload]').count(),0);
    await click('#none');await click('#export');assert.ok(await $('#save').isHidden());await click('#close');
    await click('#each');await shot('custom',360,750);
    await click('#mobileExport');await download('custom-input.zip');
    await pick('reduced');await click('#reset');
    for(const width of [320,375,430,640,646,768,900,1024])await shot('zh-'+width,width,820);
    await click('#language');assert.match(await content('h1'),/Same CSV/);
    for(const width of [320,390,645,646,768,1150])await shot('en-'+width,width,840);
    await click('#about');assert.match(await content('#body'),/6035bc2/);await pg.keyboard.press('Escape');
    await click('#license');assert.match(await content('#body'),/Apache License/);await click('#close');
    assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
    const report={status:'PASS',browser:ctx.browser()?.version(),htmlSHA256:fingerprint(input),offline:true,
      httpRequests:requests.length,errors:errors.length,layouts,exports,stats};
    fs.writeFileSync(file('validation.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
    console.log('PASS',layouts.length,'layouts',stats.length,'cases',exports.length,'exports');
  }catch(e){
    console.error(e.message.slice(0,350),errors.slice(0,4));
    await pg.screenshot({path:file('failed.png'),fullPage:true});
    process.exitCode=1;
  }finally{await ctx.close();}
})().catch(e=>{console.error(e.message.slice(0,400));process.exitCode=1;});
