'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const [base,mode]=process.argv.slice(2);

async function check(){
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1280,height:920},locale:'zh-CN',reducedMotion:'no-preference'});
    page.setDefaultTimeout(8500);
    const errors=[], widths=[320,360,390,620,768,800,910,1024,1280];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('response',res=>{if(res.url().includes('/static/')&&!res.ok())errors.push(res.url());});
    await page.route('**/*',r=>{
      const u=new URL(r.request().url());
      if(u.origin!==base){errors.push(u.origin);return r.abort();}
      if(['/api/rag_status','/api/rag_warmup'].includes(u.pathname))return r.fulfill({json:{state:'ready',ok:true}});
      return r.continue();
    });
    const by=s=>page.locator(s),click=s=>by(s).click(),value=s=>by(s).innerText();
    const shot=async name=>{
      if(process.env.STUDY_SCREENSHOTS==='1'){
        await page.evaluate(()=>document.fonts.ready);
        await page.screenshot({path:mode+'-'+name+'.png',animations:'disabled',fullPage:true});
      }
    };
    const layout=async(name,phone=false)=>{
      for(const width of widths){
        await page.setViewportSize({width,height:width<600?812:920});
        if(phone && width===390)await shot(name+'-mobile');
        const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
        if(overflow>0)errors.push([name,width,overflow]);
      }
      await shot(name);
    };
    if(mode==='full'){
      await page.goto(base+'/');
      await by('#grid-books .volume').first().waitFor();
      await layout('shelf',true);
      await click('#discover-study');
      await by('#exp-intro').waitFor();
      await click('#try-shared');
      await by('#candidates .citation').first().waitFor({timeout:30000});
      assert.match(await value('#candidates'),/论语/);
      await shot('shared');
      await click('[data-view=find]');
    }else await page.goto(base+'/study');
    await layout('desk',true);
    await click('[data-view=experiment]');
    await layout('intro',true);
    await click('[data-view=find]');
    await click('#try-experiment');
    await by('#run-experiment:disabled').waitFor();
    await by('#exp-output').waitFor({timeout:60000});
    assert.match(await value('#verified'),/一致/);
    assert.match(await value('#methods'),/152.*213/);
    assert.match(await value('#paired-text'),/净增 8 段/);
    assert.equal(await by('#loss-chart polyline').evaluate(el=>getComputedStyle(el).animationName),'inkCurve');
    await layout('experiment',true);
    await page.setViewportSize({width:1280,height:720});
    assert(await by('#paired-actions').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight),'projection height');
    await shot('projector');
    await by('#epoch').press('Home');
    assert.equal(await value('#loss'),'1.9645');
    await by('#epoch').press('End');
    assert.equal(await value('#loss'),'0.0876');
    await click('.exp-details summary');
    await layout('source');
    await click('#class-rows button:has-text("列子")');
    assert.match(await value('#case-position'),/20$/);
    await click('[data-pane=performance]');
    await click('.exp-details summary');
    await click('#paired-actions button:last-child');
    assert.equal(await value('#case-position'),'1 / 3');
    assert.match(await value('#case-panel'),/测试段 076/);
    assert.match(await value('#case-insight'),/之所/);
    assert.match(await value('#case-insight'),/偏向《中庸》/);
    await by('#case-book').selectOption('三十六计');
    assert.equal(await value('#case-position'),'0 / 0');
    assert(await by('#check-case').isDisabled());
    assert.equal(await value('#case-insight'),'');
    await by('#case-book').selectOption('');
    await layout('losses',true);
    await click('#case-options button:first-child');
    assert.match(await value('#case-panel'),/测试段 076/);
    assert.equal((await value('#case-panel mark')).length,8);
    await click('[data-pane=performance]');
    await click('#paired-actions button:first-child');
    assert.equal(await value('#case-position'),'1 / 11');
    await click('[data-pane=length]');
    await click('#length-options button:first-child');
    assert.match(await value('#length-story'),/65 段.*63 段/);
    await layout('length',true);
    await click('#inspect-misses');
    assert.equal(await value('#case-position'),'1 / 63');
    assert.match(await value('#case-insight'),/偏向《三十六计》/);
    const query=await value('#case-panel mark');
    await click('#next-case');
    assert.notEqual(await value('#case-panel mark'),query);
    await click('#prev-case');
    await click('#case-options button:last-child');
    assert.equal(await value('#case-panel dd:nth-of-type(3)'),'《三十六计》 › 《列子》 › 《道德经》');
    await click('#case-options button:first-child');
    await by('#case-filter').selectOption('outside');
    await click('#check-case');
    await by('#candidates .citation').first().waitFor({timeout:30000});
    assert.equal(await by('#quote').inputValue(),query);
    assert.match(await value('#candidates'),/三十六计/);
    assert.match(await value('#candidates'),/未进模型前三/);
    await click('#candidates .score-detail summary');
    assert.match(await value('#candidates .score-detail'),/正值偏向《列子》/);
    await layout('evidence');
    await click('#open-experiment');
    assert.equal(await value('#case-position'),'1 / 63');
    const [download]=await Promise.all([page.waitForEvent('download'),click('#export-run')]);
    const run=JSON.parse(await fs.readFile(await download.path(),'utf8'));
    assert.equal(run.cases.length,852);
    assert.equal(run.paired.gained,11);
    await page.emulateMedia({reducedMotion:'reduce'});
    await click('[data-pane=performance]');
    assert.equal(await by('#loss-chart polyline').evaluate(el=>getComputedStyle(el).animationName),'none');
    assert.equal(await page.evaluate(()=>document.getAnimations().length),0);
    await page.route('**/api/study/experiment',r=>r.fulfill({status:409,json:{error:'已有实验在运行，请稍后重试。'}}));
    await click('#run-experiment');
    await by('#run-status:has-text("保留上次结果")').waitFor();
    assert(await by('#exp-output').isVisible());
    await page.route('**/api/study/experiment',r=>r.fulfill({json:{}}));
    await click('#run-experiment');
    await by('#run-status:has-text("未能读取")').waitFor();
    assert.match(await value('#paired-text'),/净增 8 段/);
    await click('[data-view=find]');
    await by('#query').fill('审批记录');
    await click('#search button');
    await click('.quick-start button:first-of-type');
    assert.match(await value('#found'),/电子发票/);
    await click('#found .card button:has-text("摘录并制卡")');
    await click('#make .primary');
    await click('[data-view=review]');
    await click('#exercise button');
    assert.match(await value('#exercise'),/电子发票/);
    assert.equal(await page.evaluate(()=>document.activeElement.textContent),'需要再练');
    await click('#exercise button:has-text("记住了")');
    assert.match(await value('#exercise'),/下次复习/);
    assert.deepEqual(errors,[]);
    console.log('PASS',browser.version(),mode,'retrain, ablation, per-book, lengths, original, export, retry, motion, review, widths');
  }finally{await browser.close();}
}
check().catch(e=>{console.error(e);process.exitCode=1;});
