'use strict';
// 可选的端到端测试。使用临时浏览器上下文。完整模式配合临时五页书架夹具运行。
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const [url='http://127.0.0.1:5088',mode='mini']=process.argv.slice(2);
async function check(){
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1280,height:940},locale:'zh-CN'});
    page.setDefaultTimeout(5000);
    const errors=[],base=new URL(url).origin;
    page.on('pageerror',e=>errors.push(e.message));
    page.on('dialog',async d=>{if(d.type()==='alert')errors.push(d.message());await d.accept();});
    await page.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort());
    const by=s=>page.locator(s),click=s=>by(s).click(),fill=(s,x)=>by(s).fill(x);
    const value=s=>by(s).innerText();
    const shot=async s=>{
      if(process.env.STUDY_SCREENSHOTS==='1'){
        await page.evaluate(()=>document.fonts.ready);
        await page.screenshot({path:mode+'-'+s+'.png',animations:'disabled',fullPage:true});
      }
    };
    const download=async s=>{
      const [d]=await Promise.all([page.waitForEvent('download'),click(s)]);
      return fs.readFile(await d.path(),'utf8');
    };
    const restore=async obj=>{
      await by('#restore').setInputFiles({name:'desk.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(obj))});
    };
    const checkWidth=async (width,height=890)=>{
      await page.setViewportSize({width,height});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'页面横向溢出 '+width);
    };
    const collect=async (s,role,note='')=>{
      await click(s);
      await by('#quote-role').selectOption({label:role});
      await fill('#quote-note',note);
      await click('#collect-form .primary');
      await by('#collect-dialog').waitFor({state:'hidden'});
    };
    const group=n=>'#group-results section:nth-child('+n+')';
    const search=async q=>{await fill('#topic-query',q);await click('#compare-search button');};
    await page.goto(base+'/study');
    await click('#try-topic');
    await click('#case');
    assert.equal(await by('#doclist div').count(),2);
    assert.equal(await by('#topic-select option').count(),1);
    assert.match(await value('#coverage'),/2 \/ 2/);
    await shot('compare');
    await search('分层');
    assert.match(await value('#coverage'),/1 \/ 2/);
    assert.match(await value(group(2)),/没有匹配/);
    await search('同一篇文章');
    assert.match(await value(group(2)),/仅部分词项匹配/);
    await search('重叠口的');
    assert.match(await value(group(2)),/仅部分词项匹配/);
    await search('多个重窗口');
    assert.match(await value(group(2)),/原文中间多一字/);
    assert.equal(await value(group(2)+' mark'),'多个重叠窗口');
    assert.match(await value('#coverage'),/连续匹配 0 份/);
    await search('');
    await click(group(2)+' button:has-text("下段")');
    assert.match(await value(group(2)),/按原文分组/);
    await search('随机划分');
    await collect(group(1)+' .primary','支持','需要相同分布和独立样本。');
    assert(await by(group(1)+' .primary').isDisabled());
    await collect(group(2)+' .primary','限制','切窗前，先按原文分组。');
    await click('#show-quotes');
    await click('#write');
    await fill('#conclusion','样本独立同分布时可随机划分');
    await click('#insert-refs button:first-child');
    await by('#conclusion').press('End');
    await by('#conclusion').pressSequentially('。');
    await page.keyboard.insertText('同一篇文章的重叠窗口要按来源分组');
    await click('#insert-refs button:last-child');
    await click('#answer-form .primary');
    assert.match(await value('#answer-text'),/划分〔1〕。同一篇文章的重叠窗口要按来源分组〔2〕/);
    await click('#answer-text button:last-child');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'reference-2');
    await by('#answer-text button:last-child').blur();
    await page.evaluate(()=>window.scrollTo(0,0));
    await shot('quotes');
    for(const w of [320,360,390,768,820,1024,1280]){
      await checkWidth(w);
      if(w===360){
        await shot('phone');
        await click('#mobile-docs');
        await by('#materials').waitFor();
        await click('#mobile-docs');
      }
      await click('#show-matches');
      await checkWidth(w);
      await click('#show-quotes');
    }
    await click('#topic-quotes section:first-child button:has-text("编辑批注")');
    await fill('#quote-note','必须说明适用条件。');
    await click('#collect-form .primary');
    await click('#sample');
    await click('[data-view=compare]');
    assert.equal(await by('#doclist div').count(),5);
    await click('#show-matches');
    await search('报销');
    assert.match(await value('#coverage'),/0 \/ 2/);
    await click('#show-quotes');
    const exported=await download('#topic-markdown');
    assert.match(exported,/讲义 B · 同源段落 · 第 1 段/);
    assert.match(exported,/〔2〕 限制/);
    assert.match(exported,/必须说明适用条件/);
    assert.doesNotMatch(exported,/报销|召回率/);
    assert.equal(await value('#count'),'0');
    const backup=JSON.parse(await download('#backup'));
    assert.equal(backup.version,2);
    assert.equal(backup.topics[0].quotes.length,2);
    await page.reload();
    await click('[data-view=compare]');
    assert.equal(await download('#topic-markdown'),exported);
    await click('#topic-quotes section:first-child button:has-text("移出专题")');
    assert.match(await value('#audit'),/缺少引文 〔1〕/);
    assert(await by('#topic-markdown').isDisabled());
    await click('#write');
    await fill('#conclusion','假编号〔9〕');
    await click('#answer-form .primary');
    assert.match(await value('#answer-form .form-error'),/〔9〕/);
    await fill('#conclusion','仅引用〔2〕');
    await click('#answer-form .primary');
    assert.doesNotMatch(await download('#topic-markdown'),/讲义 A/);
    await click('#doclist div:has-text("讲义 B") button');
    assert.match(await value('#topic-quotes'),/材料已移除/);
    await click('#show-matches');
    assert.equal(await by('#group-results section').count(),1);
    await click('#delete-topic');
    await restore(backup);
    await by('#topic-body').waitFor();
    assert.equal(await download('#topic-markdown'),exported);
    const bad=structuredClone(backup);
    bad.topics[0].quotes[0].no=2;
    await restore(bad);
    await by('#message:has-text("无法恢复")').waitFor();
    assert.equal(await download('#topic-markdown'),exported);
    await click('#new-topic');
    await fill('#topic-title','查找制度');
    await by('#topic-options label:has-text("报销") input').check();
    await click('#topic-form .primary');
    await search('审批记录');
    assert.match(await value('#coverage'),/1 \/ 1/);
    await collect(group(1)+' .primary','待核对');
    await click('#show-quotes');
    assert.doesNotMatch(await download('#topic-markdown'),/讲义/);
    await by('#topic-select').selectOption({index:1});
    assert.equal(await download('#topic-markdown'),exported);
    await click('[data-view=lab]');
    await click('#examples button:first-child');
    await click('.citation:first-child button:has-text("加入专题")');
    await by('#collect-target').selectOption('');
    await fill('#new-title','两处的后文有何不同？');
    await click('#collect-form .primary');
    await collect('.citation:nth-child(2) button:has-text("加入专题")','支持');
    await click('#message button');
    const md=await download('#topic-markdown');
    assert.match(md,/中庸.*59 行/);assert.match(md,/论语.*65 行/);
    assert.doesNotMatch(md,/可以为师矣|敦厚以崇礼|随机划分/);
    await click('#write');
    await fill('#conclusion','引用第二处〔2〕');
    await click('#answer-form .primary');
    const chosen=await download('#cited-markdown');
    assert.match(chosen,/论语.*65 行/);
    assert.doesNotMatch(chosen,/中庸|59 行/);
    await click('#topic-quotes section:last-child summary');
    assert.match(await value('#topic-quotes'),/可以为师矣/);
    await click('[data-view=lab]');
    await click('.citation:nth-child(2) button:has-text("加入专题")');
    await click('#collect-form .primary');
    assert.match(await value('#collect-form .form-error'),/已经收入/);
    await click('#collect-form .close');

    const old={version:1,docs:[],clips:[{id:'v1',question:'旧问题',text:'旧摘录',source:'旧版来源',memo:'隐私笔记',level:3,due:2000000000000}]};
    await restore(old);
    await by('#message:has-text("恢复完成")').waitFor();
    await click('[data-view=notes]');
    assert.match(await value('#clips'),/旧问题/);
    await click('#clips button:has-text("加入专题")');
    await fill('#new-title','重用旧摘录');
    await click('#collect-form .primary');
    await click('#message button');
    assert.doesNotMatch(await download('#topic-markdown'),/隐私笔记/);
    const migrated=JSON.parse(await download('#backup'));
    assert.deepEqual(migrated.clips,old.clips);
    assert.equal(migrated.topics.length,1);

    if(mode==='full'){
      await click('#add');
      await by('#shelf').selectOption({index:1});
      await click('#save .primary');
      await collect('#found .card:first-of-type button:has-text("加入专题")','支持');
      await click('#message button');
      assert.match(await download('#topic-markdown'),/Demo PDF · 第 2 页 · 第 1 段/);
      await click('#topic-quotes section:last-child button:has-text("看上下文")');
      assert.match(await by('#passage a').getAttribute('href'),/page=2$/);
    }
    assert.deepEqual(errors,[]);
    console.log('PASS',browser.version(),mode,'compare, scope, citations, deletion, export, restore, v1 migration, widths');
  }finally{await browser.close();}
}
check().catch(e=>{console.error(e);process.exitCode=1;});
