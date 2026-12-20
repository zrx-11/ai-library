'use strict';
// 只在临时书架上运行。测试用固定响应覆盖模型入口，浏览器不联网。
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const [base,note]=process.argv.slice(2);
const sample=[
  '**模块 3　数学物理方程的建立与定解问题**',
  '学完能从物理守恒律导出三类方程，并为具体问题写全初始条件与边界条件。',
  '三类典型方程的导出 → 初始条件与三类边界条件 → 二阶线性偏微分方程的分类',
  '',
  '**模块 4　分离变量法与固有值问题**',
  '学完能用分离变量法求解直角坐标和圆域上齐次与非齐次的定解问题。',
  '齐次问题的分离变量 → 傅里叶级数求展开系数 → 非齐次方程按固有函数展开 → 极坐标与圆域',
  '',
  '**模块 5　特殊函数**',
  '学完能在球坐标、柱坐标问题里使用勒让德多项式和贝塞尔函数，并做正交性展开。',
  '勒让德方程与多项式 → 其正交性与展开 → 贝塞尔方程与函数 → 其正交性与域问题',
  '',
  '**模块 6　格林函数与方法综合**',
  '学完能面对一个新的物理定解问题，自己选方法、搭出完整求解方案。',
  '格林函数的意义与构造 → 用格林函数求解泊松方程与边值问题 → 综合案例',
].join('\n');
const math=[
  '## 例题 · 波动方程',
  '考虑一维弦振动，设波速为 $c$，位移为 \\(u(x,t)\\)。',
  '$$',
  '\\frac{\\partial^2 u}{\\partial t^2} = c^2 \\frac{\\partial^2 u}{\\partial x^2}',
  '$$',
  '1. **分离变量**，令 $u(x,t)=X(x)T(t)$。',
  '2. 结合边界条件确定特征值。',
  '',
  '| 量 | 表达式 |',
  '| --- | --- |',
  '| 模长 | $|x|$ |',
  '| 范数 | $\\left|a_1 + b_2\\right|$ |',
  '',
  '> 显示公式与行内公式都应保留上下标。',
  '\\[\\sqrt{x_1^2+x_2^2}\\]',
  '',
  '\x60\x60\x60python',
  'print("**保留源码** $x$")',
  '\x60\x60\x60',
  '',
  '参考 [公式说明](https://example.com/guide) · \x60$x$\x60',
].join('\n');
const stream=items=>items.map(d=>'data: '+JSON.stringify(d)+'\n\n').join('');
async function run(){
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1440,height:960},locale:'zh-CN'});
    page.setDefaultTimeout(6000);
    const bad=[],history=[];
    page.on('pageerror',err=>bad.push(err.message));
    page.on('response',res=>{if(res.url().includes('/static/') && !res.ok())bad.push(res.url());});
    let dt={ok:true,text:sample};
    await page.route('**/*',route=>{
      const req=route.request(),url=new URL(req.url());
      if(url.origin!==base){bad.push('unexpected '+url.origin);return route.abort();}
      const json=v=>route.fulfill({json:v});
      if(url.pathname==='/api/deeptutor')return json(dt);
      if(url.pathname==='/api/chat'){
        history.push(req.postDataJSON());
        return route.continue();
      }
      if(url.pathname==='/api/rag_warmup')return json({ok:true});
      if(url.pathname==='/api/rag_status')return json({state:'ready',count:1});
      if(url.pathname==='/api/rag_books')return json({ok:true,books:[]});
      if(url.pathname==='/api/ask_stream')return route.fulfill({
        contentType:'text/event-stream',
        body:stream([{t:'d',v:math.slice(0,26)},{t:'end',v:{answer:math,ms:21,kb:'临时书架'}}])
      });
      return route.continue();
    });
    const by=s=>page.locator(s),click=s=>by(s).click();
    const shot=async (node,title)=>{
      await page.evaluate(()=>document.fonts.ready);
      if(process.env.ANSWER_SHOTS==='1')await by(node).screenshot({path:title+'.png',animations:'disabled'});
    };
    const layout=async width=>{
      await page.setViewportSize({width,height:940});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow '+width);
    };
    const checkMath=async s=>{
      assert.equal(await by(s+' h2').count(),1);
      assert.equal(await by(s+' table tbody tr').count(),2);
      assert.equal(await by(s+' td').count(),4);
      assert.equal(await by(s+' .katex').count(),7);
      assert.equal(await by(s+' .katex-display').count(),2);
      assert.equal(await by(s+' li').count(),2);
      assert.equal(await by(s+' pre .katex').count(),0);
      assert.match(await by(s+' pre').innerText(),/保留源码/);
      assert.equal(await by(s+' a').getAttribute('href'),'https://example.com/guide');
      assert.equal(await by(s+' .tex-source').count(),0);
    };
    await page.goto(base+'/');
    await click('[data-tab="tab-agent"]:visible');
    await by('#dt_msg').fill('什么是数学物理方法？');
    await by('#dt_cap').selectOption('mastery_path');
    const solve=async()=>{
      await click('.dt-row button');
      await by('#dt_out:not([aria-busy])').waitFor();
    };
    await solve();
    assert.equal(await by('#dt_out strong').count(),4);
    assert.equal(await by('#dt_out br').count(),8);
    assert.doesNotMatch(await by('#dt_out').innerText(),/\*\*/);
    assert.equal(await by('#dt_out strong').first().evaluate(n=>getComputedStyle(n).fontWeight),'700');
    await shot('.dt-panel','mastery');
    for(const width of [320,375,768,915,1440]){
      await layout(width);
      if(width===375)await shot('.dt-panel','mastery-mobile');
    }
    dt={ok:true,text:math};
    await by('#dt_cap').selectOption('deep_solve');
    await solve();
    await checkMath('#dt_out');
    await page.setViewportSize({width:1440,height:1180});
    await shot('.dt-panel','math');
    await layout(360);
    await layout(1440);
    dt={ok:true,text:'<b>按原文显示</b> ![图片](https://example.com/img.png)\n\n**有效内容** $\\missingmacro{x}$'};
    await solve();
    assert.equal(await by('#dt_out img, #dt_out b').count(),0);
    assert.equal(await by('#dt_out .tex-source').count(),1);
    assert.match(await by('#dt_out').innerText(),/有效内容/);
    dt={ok:false,text:'**调用提示**'};
    await solve();
    assert.equal(await by('#dt_out').innerText(),'调用失败：**调用提示**');
    const ask=async question=>{
      await by('#q').fill(question);
      await click('#agent-send');
      await by('#agent-send:enabled').waitFor();
    };
    await ask('**保留问题**');
    assert.equal(await by('.bubble.user').innerText(),'**保留问题**');
    assert.equal(await by('.bubble.ai strong').innerText(),'学习路径');
    assert.equal(await by('.bubble.ai .katex').count(),1);
    assert.match(await by('.bubble.rag').innerText(),/临时讲义/);
    await ask('第二轮');
    assert.match(history[1].history[1].content,/\*\*学习路径\*\*/);
    assert.equal(await by('.bubble.ai .katex').count(),2);
    await ask('模拟中断');
    assert.match(await by('.bubble.ai').last().innerText(),/局部内容/);
    assert.match(await by('.answer-warning').innerText(),/服务暂时不可用/);
    assert.doesNotMatch(await by('.answer-warning').innerText(),/临时错误/);
    await page.goto(base+'/read/'+note);
    await by('#q').fill('这段讲义讲什么？');
    await click('.askbar button');
    await by('#answer strong').waitFor();
    assert.equal(await by('#answer strong').innerText(),'学习路径');
    assert.equal(await by('#answer .katex').count(),1);
    await by('#reader-evidence details').waitFor();
    assert.equal(history.at(-1).item_id,Number(note));
    assert.equal(history.at(-1).context,undefined);
    assert.match(await by('#reader-evidence').textContent(),/模拟课堂资料/);
    await page.goto(base+'/rag');
    await page.evaluate(()=>runAsk('波动方程',false));
    await checkMath('#askBody');
    await page.reload();
    await by('#askBody h2').waitFor();
    await checkMath('#askBody');
    assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('ailib_last_ask_v1')).md),math);
    assert.deepEqual(bad,[]);
    console.log('PASS Chrome',browser.version(),'Mastery Path, math, tables, plain errors, live SSE, history, reader, restored search, small screens');
  } finally {await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
