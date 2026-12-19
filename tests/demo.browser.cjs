// 使用 run_local.py --demo 所建临时书架，核实真实文本与工作区隔离。
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const base=process.argv[2];
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    const p=await browser.newPage({viewport:{width:1350,height:895},locale:'zh-CN'});
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/*',route=>{
      if(new URL(route.request().url()).origin!==base){errors.push('non-local request');return route.abort();}
      return route.continue();
    });
    p.setDefaultTimeout(12000);
    const shot=async name=>{
      if(process.env.STUDY_SCREENSHOTS==='1'){
        await p.evaluate(()=>document.fonts.ready);
        await p.screenshot({path:name+'.png',animations:'disabled'});
      }
    };
    await p.goto(base);
    const cards=p.locator('#grid-books .volume');
    await cards.first().waitFor();
    assert.equal(await cards.count(),13);
    const titles=await p.locator('#grid-books .volume .caption a').allTextContents();
    assert.equal(new Set(titles.map(t=>t.trim())).size,13);
    await shot('demo-shelf');
    await cards.filter({hasText:'论语'}).locator('.caption a').click();
    await p.getByText('学而时习之',{exact:false}).first().waitFor();
    await shot('demo-book');
    await p.goto(base);
    await p.locator('[data-tab="tab-links"]').first().click();
    await p.locator('#grid-links').getByText('同一句话的两处出处',{exact:true}).first().waitFor();
    await p.locator('#grid-links a[href*="/read/"]').first().click();
    await p.locator('blockquote').first().waitFor();
    assert.equal(await p.locator('blockquote').count(),2);
    await shot('demo-note');
    await p.goto(base+'/study');
    const result=await p.request.post(base+'/api/study/identify',{data:{text:'温故而知新'}});
    assert.deepEqual((await result.json()).exact_books,['中庸','论语']);
    assert.deepEqual(errors,[]);
    console.log('PASS',browser.version(),'13 distinct titles, TXT, Markdown, two original sources');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
