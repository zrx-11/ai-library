'use strict';
// 阅读问答与公开书库检索使用相同的引文卡。原文永远按纯文本显示。
const ReaderSources = (() => {
  function element(tag, text) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    return el;
  }
  function highlight(text, query) {
    const body = element('p');
    query = Array.from(query).slice(0, 200).join('');
    const terms = query.match(/[a-zA-Z0-9]+|[\u3400-\u9fff]+/g) || [];
    const lower = text.toLowerCase();
    const keys = query && lower.includes(query.toLowerCase()) ? [query] : [...new Set(
      terms.flatMap(t => /^[\u3400-\u9fff]{3,}$/.test(t) && !lower.includes(t)
        ? Array.from({length:t.length-1},(_,i)=>t.slice(i,i+2)) : [t])
        .filter(t => lower.includes(t.toLowerCase()))
    )].sort((a,b)=>b.length-a.length);
    if (!keys.length) {
      body.textContent = text;
      return body;
    }
    const escaped = keys.map(s => s.replace(/[.*+?^{}$()|[\]\\]/g,'\\$&'));
    const pattern = new RegExp('(' + escaped.join('|') + ')','giu');
    text.split(pattern).forEach((part,i) => body.append(i%2 ? element('mark',part) : part));
    return body;
  }
  function render(target, rows, query, local) {
    target.replaceChildren();
    target.hidden = !rows?.length;
    if (target.hidden) return;
    target.classList.add('reading-sources');
    for (const [i, row] of rows.entries()) {
      const card = element('details');
      const where = row.page ? ' · 第 ' + row.page + ' 页' : '';
      const copy = row.copy ? ' · 库内副本' : '';
      const summary = element('summary','〔' + (i+1) + '〕' + (row.title || '未命名') + where + copy);
      card.open = !!local && i === 0;
      card.append(summary);
      const labels = {phrase:'连续匹配',terms:'关键词相关',body:'短文原文'};
      if (labels[row.match]) {
        card.append(element('small', labels[row.match] + ' · ' + (row.page ? '页内' : '正文') +
          '第 ' + (row.offset+1) + ' 字起'));
      }
      if (row.snippet) card.append(highlight(row.snippet, query));
      if (/^[1-9]\d*$/.test(String(row.id))) {
        const link = element('a', row.page ? '查看第 ' + row.page + ' 页' : '打开原文');
        link.href = '/read/' + row.id + (row.page ? '?page=' + row.page : '');
        const desk = element('a','在研读台核对');
        desk.href = '/study?item=' + row.id + (row.page ? '&start=' + row.page : '');
        card.append(link);
        if (row.match) card.append(desk);
      }
      target.append(card);
    }
  }
  return {render};
})();
