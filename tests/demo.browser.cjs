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
        await p.screenshot({path:name+'.png',animations:'disabled',fullPage:name==='demo-pair'});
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
    assert.equal((await p.request.post(base+'/api/settings',{data:{}})).status(),403);
    await p.goto(base+'/rag?q='+encodeURIComponent('温故而知新'));
    await p.locator('#compare-originals').click();
    await p.locator('#topic-quotes section').first().waitFor();
    assert.equal(await p.locator('#topic-quotes section').count(),2);
    for (const word of ['中庸','论语','59','65']) assert.ok((await p.locator('#topic-quotes').innerText()).includes(word));
    await p.locator('#write').click();
    const answer='《中庸》把温故知新与崇礼并列〔1〕，而《论语》由此谈为师的条件〔2〕。';
    await p.locator('#conclusion').fill(answer);
    await p.locator('#answer-form .primary').click();
    await p.locator('#answer-text').getByText('《中庸》',{exact:false}).first().waitFor();
    await p.locator('[data-view=lab]').click();
    await p.locator('#compare-originals').click();
    assert.equal(await p.locator('#topic-quotes section').count(),2);
    assert.match(await p.locator('#answer-text').innerText(),/谈为师的条件/);
    for (const summary of await p.locator('#topic-quotes details summary').all()) await summary.click();
    assert.match(await p.locator('#topic-quotes').innerText(),/可以为师/);
    assert.match(await p.locator('#topic-quotes').innerText(),/敦厚以崇礼/);
    await p.evaluate(()=>window.scrollTo(0,0));
    await shot('demo-pair');
    assert.deepEqual(errors,[]);
    console.log('PASS',browser.version(),'13 distinct titles, TXT, Markdown, two original sources');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
