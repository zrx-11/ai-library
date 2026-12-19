// 仅用于 run_study_browser.py 的临时书架。验证历史进度、改名、原名检索与续读。
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const base = process.argv[2];

(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:800}});
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    page.setDefaultTimeout(8000);
    const stem = 'a'.repeat(32) + '_MIT18_905F16_lec3';
    const title = 'Algebraic Topology I: Lecture 3 Categories, Functors, Natural Transformations';
    await page.goto(base);
    const card = page.locator('#grid-books .volume').filter({hasText:title});
    assert.equal(await card.count(),1);
    const href = await card.locator('.jacket').getAttribute('href');
    const key = 'ailib_read_v1_' + href.split('/').pop();
    await page.evaluate(({key,stem}) => localStorage.setItem(key,JSON.stringify({
      title:stem,fmt:'pdf',page:2,total:2,updated:Date.now()
    })),{key,stem});
    await page.reload();
    assert.match(await card.locator('.print').innerText(), /第 3 讲/);
    assert.doesNotMatch(await card.innerText(), /aaaaaaaa/);
    assert.match(await card.locator('.reading-position').innerText(), /2 \/ 2/);
    await card.locator('.caption a').click();
    await page.waitForFunction(() => window.__pdfPage === 2);
    assert.equal(await page.title(),title);
    await page.goto(base);
    for (const width of [320,390,768,1280]) {
      await page.setViewportSize({width,height:800});
      await card.locator('.item-actions').click();
      assert.equal(await page.locator('#menu-title').innerText(),title);
      await page.locator('#rename-book summary').click();
      assert((await page.locator('#old-title').innerText()).includes(stem));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
        document.querySelector('#book-menu').scrollWidth <= document.querySelector('#book-menu').clientWidth + 1));
      await page.keyboard.press('Escape');
    }
    await page.locator('#as-list').click();
    await card.locator('.item-actions').click();
    await page.locator('#rename-book summary').click();
    await page.locator('#rename-title').fill('  ');
    await page.locator('#rename-form button').click();
    assert.equal(await page.locator('#rename-error').innerText(),'请输入书名');
    const name = '讲义 <三> & 函子';
    await page.locator('#rename-title').fill(name);
    await page.locator('#rename-form button').click();
    await page.locator('#book-menu').waitFor({state:'hidden'});
    await page.reload();
    for (const q of [stem+'.pdf','MIT18 905F16 lec3','函子']) {
      await page.locator('#find').fill(q);
      assert.equal(await page.locator('#hits strong').innerText(),name);
      assert.equal(await page.locator('#hits a').getAttribute('href'),href);
    }
    await page.locator('#hits a').click();
    await page.waitForFunction(() => window.__pdfPage === 2);
    assert.equal(await page.title(),name);
    assert.deepEqual(errors,[]);
    console.log('PASS',browser.version(),'book titles, widths, legacy position, edit, search, reopen');
  } finally { await browser.close(); }
})().catch(e => {console.error(e);process.exitCode = 1;});
