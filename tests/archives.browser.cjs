'use strict';
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const [base,article,note] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:830},locale:'zh-CN'});
    const errors = [];
    page.on('pageerror', e=>errors.push(e.message));
    page.setDefaultTimeout(9000);
    await page.route('**/*',route=>{
      const u = new URL(route.request().url());
      if (u.origin!==base) {errors.push(u.origin);return route.abort();}
      return route.continue();
    });
    const snap = async name=>{
      if(process.env.STUDY_SCREENSHOTS==='1'){
        await page.evaluate(()=>document.fonts.ready);
        await page.screenshot({path:name+'.png',animations:'disabled'});
      }
    };
    await page.goto(base);
    await page.locator('[data-tab="tab-links"]').first().click();
    const grid = page.locator('#grid-links');
    await grid.getByText('同一句话，怎样核对两个出处？',{exact:true}).first().waitFor();
    assert.match(await grid.innerText(),/课程资源导航/);
    assert.match(await grid.innerText(),/读书笔记/);
    await snap('archives');
    for (const [id,source,phrase] of [[article,'snapshot','可以为师矣'],[note,'saved','为什么要多看一行']]){
      const response = page.waitForResponse(base+'/api/file/'+id);
      await page.goto(base+'/read/'+id);
      assert.equal((await response).headers()['x-archive-source'], source);
      await page.getByText(phrase,{exact:false}).first().waitFor();
      if(id===article)assert.equal(await page.locator('blockquote').count(),2);
      else assert.match(await page.locator('#archive-info').innerText(),/副本/);
      await snap('read-'+source);
      await page.setViewportSize({width:390,height:812});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      await page.setViewportSize({width:1280,height:830});
    }
    assert.deepEqual(errors,[]);
    console.log('PASS', browser.version(),'archive migration, stored copy, local-only rendering, mobile');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
