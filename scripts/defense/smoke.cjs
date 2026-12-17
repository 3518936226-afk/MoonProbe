// Optional disconnected UI verification. Point PW_BIND at an installed playwright-core.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {createHash} = require('node:crypto');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PW_BIND || 'playwright-core');
const [input, out] = process.argv.slice(2).map(p => path.resolve(p));
if (!input || !out) throw Error('Use smoke.cjs DEMO.html NEW_DIRECTORY');
const file = name => path.join(out, name);
async function run() {
  fs.mkdirSync(out, {recursive:false});
  const ctx = await chromium.launchPersistentContext(file('profile'), {
    executablePath:process.env.EDGE_PATH || undefined, headless:true, offline:true,
    downloadsPath:file('downloads'), artifactsDir:file('cache'),
    args:['--no-first-run','--disable-background-networking','--disable-component-update',
      '--disable-breakpad','--disable-sync','--disable-crash-reporter','--disk-cache-dir='+file('cache')],
    viewport:{width:1320,height:854}
  });
  try {
    const pg=ctx.pages()[0], errors=[], requests=[], layouts=[], exports=[];
    const loc=s=>pg.locator(s), click=s=>loc(s).click(), see=s=>loc(s).waitFor();
    const label=()=>loc('.board .pill').innerText();
    const pairs=()=>loc('.pair b').allTextContents();
    pg.setDefaultTimeout(9000);
    ctx.on('request',r=>{ if(/^https?:/.test(r.url())) requests.push(r.url()) });
    pg.on('pageerror',e=>errors.push(e.message.slice(0,240)));
    pg.on('console',m=>{ if(m.type()==='error') errors.push(m.text().slice(0,240)) });
    async function save(name, extract) {
      await click('#detail');
      const data=JSON.parse(await loc('#content').textContent());
      const wait=pg.waitForEvent('download');
      await click('#save');
      const result=await wait;
      assert.equal(result.suggestedFilename(),name+'-witness.json');
      const target=file(result.suggestedFilename());
      await result.saveAs(target);
      const bytes=fs.readFileSync(target);
      assert.deepEqual(JSON.parse(bytes),extract(data));
      exports.push({name,bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
      await click('#close');
      return data;
    }
    async function layout(name, width, height) {
      await pg.setViewportSize({width,height});
      await pg.evaluate(()=>window.scrollTo(0,0));
      const actual=await pg.evaluate(()=>document.documentElement.scrollWidth);
      const clipped=await pg.evaluate(()=>[...document.querySelectorAll('.tiles,.byte,.byte b,.byte small,.stage,.board,.settings,.actions,.pair,nav,.level')].filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.className));
      await pg.screenshot({path:file(name+'.png'),fullPage:true});
      assert.equal(actual,width,name+' document width');
      assert.deepEqual(clipped,[],name+' content overflow');
      layouts.push({name,width,height,actual});
    }
    await pg.goto(pathToFileURL(input).href);
    await see('#patch');
    assert.equal(await pg.evaluate(()=>navigator.onLine),false);
    await layout('original',1320,854);
    const d=await save('moonstream', x=>x.original.witness);
    assert.equal(d.original.scan.checked,53);
    assert.equal(d.candidate.all.checked,502);
    const cases=[];
    for (const i of [0,1,2,1]) {
      if (i) await click('[data-pos="'+i+'"]');
      const selected=await pg.locator('[data-pos][aria-pressed=true]').evaluateAll(els=>els.map(b=>Number(b.dataset.pos)));
      cases.push(selected);
      assert.equal(await label(),selected.includes(2)?'预览不同':'本组一致');
      await click('#patch');
      assert.deepEqual(await pairs(),['“a”','“a”']);
      assert.ok((await loc('.board').innerText()).includes('穷举推得'));
      await click('#patch');
    }
    assert.equal(new Set(cases.map(String)).size,4);
    await click('#reset'); await click('#rerun'); await see('#patch');
    assert.equal(await label(),'预览不同');
    await layout('phone',375,812);
    await click('#patch'); await layout('candidate',768,960);
    await click('#sources'); assert.ok((await loc('#content').innerText()).length>4000);
    assert.equal(await loc('#save').isVisible(),false); await click('#close');
    await click('[data-tab="1"]'); await see('#repair');
    assert.deepEqual(await pairs(),['PASS','FAIL']);
    await save('repair',x=>x.before.comparison);
    await layout('history',375,812);
    await click('#repair'); assert.deepEqual(await pairs(),['PASS','PASS']);
    await click('[data-variant="2"]'); assert.deepEqual(await pairs(),['PASS','PASS']);
    await click('#repair'); assert.deepEqual(await pairs(),['PASS','FAIL']);
    await click('[data-tab="2"]');
    const result=async()=>[await label(),(await pairs())[0]];
    const exact=await result();
    assert.deepEqual(exact,['已证明最小','A | B']);
    await save('ab',x=>x.comparison);
    await click('#boundary');
    const limited=await result();
    assert.deepEqual(limited,['未证明最小','AB | A']);
    await click('#boundary');assert.deepEqual(await result(),exact);
    await loc('#word').fill('aa');await click('#form button');
    assert.equal(await label(),'本组未触发');
    await click('#detail'); assert.equal(await loc('#save').isVisible(),false); await click('#close');
    await loc('#word').fill('abababab'); await click('#form button');
    assert.equal(await loc('[data-pos]').count(),7);
    for(const w of [320,375,768,1024,1320])await layout('lab-'+w,w,812);
    await click('#reset');assert.deepEqual(await result(),exact);
    await click('[data-tab="1"]');await click('#rerun');await click('[data-tab="0"]');
    await pg.waitForTimeout(160);await see('#patch');
    assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
    const report={status:'PASS',browser:ctx.browser()?.version() || await pg.evaluate(()=>navigator.userAgent),
      htmlSHA256:createHash('sha256').update(fs.readFileSync(input)).digest('hex'),
      offline:true,httpRequests:requests.length,errors:errors.length,layouts,exports,cases,exact,limited};
    fs.writeFileSync(file('validation.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
    console.log(JSON.stringify(report));
  } catch(e) {
    console.error(e.message.slice(0,550)); process.exitCode=1;
  } finally {await ctx.close()}
}
run().catch(e=>{console.error(e.message.slice(0,400));process.exitCode=1});
