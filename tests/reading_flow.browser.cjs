// 临时 44 条书目。覆盖阅读页 → 单页取材 → 上下文回读，并检查用户确认前没有下载正文。
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const base=process.argv[2];
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1350,height:895},locale:'zh-CN'});
    page.setDefaultTimeout(10000);
    const by=s=>page.locator(s), errors=[], imports=[], chats=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*',route=>{
      const req=route.request(), url=new URL(req.url());
      if(url.origin!==base){errors.push('外部请求 '+url.origin);return route.abort();}
      if(url.pathname.startsWith('/api/study/item/'))imports.push(url.pathname+url.search);
      if(url.pathname==='/api/chat')chats.push(req.postDataJSON());
      return route.continue();
    });
    const shot=async name=>{
      if(process.env.STUDY_SCREENSHOTS==='1'){
        await page.evaluate(()=>document.fonts.ready);
        await page.screenshot({path:name+'.png',animations:'disabled',fullPage:true});
      }
    };
    async function fits(){
      const size=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);
      assert.ok(size[0]<=size[1]+1,'页面宽度 '+size.join('/'));
    }
    const items=await (await page.request.get(base+'/api/study/items')).json();
    assert.equal(items.length,44);
    const {id:pdf}=items.find(i=>i.fmt==='pdf'),{id:md}=items.find(i=>i.fmt==='md');
    await page.goto(base+'/read/'+md);
    await by('#mdbody .katex').first().waitFor();
    assert.equal(await by('#mdbody table').count(),1);
    assert.equal(await by('#mdbody img').count(),0);
    assert.match(await by('#mdbody a').first().innerText(),/查看原图/);
    await by('#q').fill('验证集');
    await by('#q').press('Enter');
    await by('#reader-evidence mark').first().waitFor();
    assert.equal(await by('#reader-evidence mark').first().innerText(),'验证集');
    assert.deepEqual(chats[0],{question:'验证集',item_id:md,local_only:true});
    await shot('reader-source');
    await page.setViewportSize({width:390,height:844});
    await fits();
    await shot('reader-source-mobile');
    await page.setViewportSize({width:1350,height:895});
    await page.goto(base+'/read/'+pdf+'?page=2');
    const range=async end=>page.waitForFunction(n=>
      document.getElementById('send-to-study').href.endsWith('&start=2&end='+n),end);
    await range(2);
    await by('#pd2').click();
    await range(3);
    await by('#q').fill('evidence');
    await by('#ask-send').click();
    await by('#reader-evidence mark').waitFor();
    assert.deepEqual(chats[1],{question:'evidence',item_id:pdf,local_only:true,page:2,end_page:3});
    assert.match(await by('#reader-evidence summary').innerText(),/第 2 页/);
    await by('#pd1').click();
    await range(2);
    await by('#send-to-study').click();
    await by('#page-start:enabled').waitFor();
    assert.equal(await by('#shelf').inputValue(),String(pdf));
    assert.equal(await by('#page-start').inputValue(),'2');
    assert.equal(await by('#page-end').inputValue(),'2');
    assert.equal(await page.evaluate(()=>localStorage.getItem('zhishu.desk.1')),null);
    assert.deepEqual(imports,[]);
    await shot('reader-import');
    await page.setViewportSize({width:390,height:844});
    await fits();
    await shot('reader-import-mobile');
    await page.setViewportSize({width:1350,height:895});
    await by('#page-end').fill('1');
    await by('#save .primary').click();
    assert.match(await by('#source-error').innerText(),/顺序/);
    assert.deepEqual(imports,[]);
    await by('#page-end').fill('2');
    await by('#save .primary').click();
    await by('#composer').waitFor({state:'hidden'});
    assert.deepEqual(imports,['/api/study/item/'+pdf+'?start=2&end=2']);
    assert.match(await by('#doclist').innerText(),/第 2 页/);
    await by('#query').fill('evidence');
    await by('#query').press('Enter');
    await by('#found mark').first().waitFor();
    await by('#found').getByText('看上下文').click();
    const link=by('#passage a');
    assert.equal(await link.getAttribute('href'),'/read/'+pdf+'?page=2');
    await link.click();
    await range(2);
    await by('#send-to-study').click();
    await by('#shelf-all').click();
    await by('#shelf-next').click();
    await by('#shelf-back').waitFor();
    assert.equal(await by('#shelf option').count(),5);
    await by('#shelf-filter').fill('pagelocator 材料 pdf');
    await page.waitForFunction(()=>document.getElementById('shelf').options.length===2);
    await by('#shelf').selectOption(String(pdf));
    await by('#page-start').fill('2');
    await by('#save .primary').click();
    await by('#composer').waitFor({state:'hidden'});
    assert.equal(await by('#doclist > div').count(),1);
    await page.goto(base+'/rag');
    await by('#retry').waitFor();
    assert.doesNotMatch(await by('body').innerText(),/33\.7 万/);
    await by('#retry').click();
    await by('#retry').waitFor();
    assert.match(await by('#status').innerText(),/加载失败/);
    await by('a[href="/study"]').first().click();
    await by('#doclist > div').first().waitFor();
    await page.reload();
    await by('#doclist > div').first().waitFor();
    assert.match(await by('#doclist').innerText(),/第 2 页/);
    assert.equal(await by('#doclist > div').count(),1);
    assert.deepEqual(errors,[]);
    console.log('PASS',browser.version(),'Markdown, local evidence, single/double page scope, consent, mobile, 44 items, return to source, missing index');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
