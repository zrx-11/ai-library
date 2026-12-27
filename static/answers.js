'use strict';

// 共用答复视图。原始 Markdown 留给对话历史、复制和笔记，显示时才排版。
const Answers = (() => {
  const delimiters = [
    ['$$', '$$', true], ['\\[', '\\]', true],
    ['\\(', '\\)', false], ['$', '$', false]
  ];

  function formulaAt(text, start) {
    const pair = delimiters.find(([left]) => text.startsWith(left, start));
    if (!pair) return;
    const [left, right, display] = pair;
    const begin = start + left.length;
    if (left === '$' && /\s/.test(text[begin])) return;
    let braces = 0;
    for (let i = begin; i < text.length; i++) {
      if (!display && text[i] === '\n') return;
      if (!braces && text.startsWith(right, i)) {
        if (left === '$' && (/\s/.test(text[i - 1]) || /\d/.test(text[i + 1]))) return;
        const tex = text.slice(begin, i).trim();
        if (!tex) return;
        return {tex, display, end: i + right.length};
      }
      if (text[i] === '\\') i++;
      else if (text[i] === '{') braces++;
      else if (text[i] === '}' && braces) braces--;
    }
  }

  function mathPlugin(md) {
    // 在 Markdown 处理反斜杠、下划线和星号之前读取公式，代码块由原解析器接管。
    md.inline.ruler.before('escape', 'answer_math', (state, silent) => {
      const pos = state.pos, src = state.src;
      if (src[pos] !== '$' && src[pos] !== '\\') return false;
      const hit = formulaAt(src, pos);
      if (!hit || hit.end > state.posMax) return false;
      if (!silent) {
        const token = state.push('answer_math', '', 0);
        token.content = src.slice(pos, hit.end);
        token.meta = hit;
      }
      state.pos = hit.end;
      return true;
    });
    md.renderer.rules.answer_math = (tokens, i) => {
      const {tex, display} = tokens[i].meta;
      if (window.katex) {
        try {
          return window.katex.renderToString(tex, {
            displayMode: display, trust: false, throwOnError: true, maxSize: 20, maxExpand: 1000
          });
        } catch { /* 单个公式有误时保留其原文。 */ }
      }
      return '<code class="tex-source">' + md.utils.escapeHtml(tokens[i].content) + '</code>';
    };

    // markdown-it 会先按竖线切表格列，先保护公式内的绝对值符号。
    md.core.ruler.before('block', 'answer_table_math', state => {
      if (!state.src.includes('|')) return;
      const lines = state.src.split('\n');
      let fence = '', inTable = false;
      for (let n = 0; n < lines.length; n++) {
        const s = lines[n];
        const mark = s.match(/^ {0,3}(\x60{3,}|~{3,})/);
        if (mark) {
          if (!fence) fence = mark[1];
          else if (mark[1].startsWith(fence)) fence = '';
          inTable = false;
          continue;
        }
        if (fence || !s.includes('|')) { inTable = false; continue; }
        if (!inTable && !/^\s*\|?[\s:|-]*-[\s:|-]*$/.test(lines[n + 1] || '')) continue;
        inTable = true;
        let row = '', last = 0;
        for (let i = 0; i < s.length; i++) {
          if (s[i] !== '$' && s[i] !== '\\') continue;
          const hit = formulaAt(s, i);
          if (!hit) continue;
          row += s.slice(last, i) + s.slice(i, hit.end).replaceAll('|', '\\|');
          last = hit.end;
          i = last - 1;
        }
        lines[n] = row + s.slice(last);
      }
      state.src = lines.join('\n');
    });
  }

  function buildRenderer(article=false) {
    const md = window.markdownit({html: false, breaks: !article, linkify: article});
    md.use(mathPlugin);
    // 文章保留已归档的插图。外部图片由读者选择是否打开，答复只展示图注。
    const image = md.renderer.rules.image;
    const stored = url => /^\/api\/local\/(?:snapshots\/imgs|annotations)\/[^/\\?#]+$/i.test(url);
    md.renderer.rules.image = (tokens, i, opts, env, renderer) => {
      const src = tokens[i].attrGet('src') || '';
      const alt = md.utils.escapeHtml(tokens[i].content || '图片');
      if (article && stored(src)) {
        tokens[i].attrSet('loading','lazy');
        return image(tokens, i, opts, env, renderer);
      }
      if (article && /^https?:\/\//i.test(src)) {
        return '<a target="_blank" rel="noopener noreferrer" href="' +
          md.utils.escapeHtml(src) + '">查看原图 · ' + alt + ' ↗</a>';
      }
      return alt;
    };
    md.validateLink = url => /^https?:\/\/|^mailto:|^#/i.test(url) || (article && stored(url));
    md.renderer.rules.link_open = (tokens, i, opts, env, renderer) => {
      tokens[i].attrSet('rel', 'noreferrer noopener');
      tokens[i].attrSet('target', '_blank');
      return renderer.renderToken(tokens, i, opts);
    };
    return md;
  }

  let parser, articleParser;
  function renderArticle(box, source) {
    try {
      articleParser ||= buildRenderer(true);
      box.innerHTML = articleParser.render(source);
    } catch {
      box.textContent = source;
    }
  }
  function plain(box, text) {
    box.classList.remove('answer-md');
    box.textContent = text;
  }
  function render(box, text) {
    const source = String(text || '');
    if (!source.trim()) return plain(box, '没有收到回答内容。');
    try {
      parser ||= buildRenderer();
      box.innerHTML = parser.render(source);
      box.classList.add('answer-md');
    } catch {
      plain(box, source);
    }
  }

  // Flask 每次输出一行 JSON。缓冲分片直至完整的一行，兼容 CRLF 和末尾无换行。
  async function* events(response) {
    if (!response.body) throw Error('没有收到回答内容。');
    const reader = response.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    try {
      while (true) {
        const {value, done} = await reader.read();
        buf += dec.decode(value, {stream: !done});
        const lines = buf.split('\n');
        buf = done ? '' : lines.pop();
        for (const line of lines) {
          if (line.startsWith('data:')) yield JSON.parse(line.slice(5).trim());
        }
        if (done) return;
      }
    } finally {
      reader.releaseLock();
    }
  }

  async function chatWith(endpoint, box, payload, onPaint, signal, onSources) {
    plain(box, '思考中…');
    box.setAttribute('aria-busy', 'true');
    let answer = '', meta = [], finished = false, extra = {};
    try {
      const res = await fetch(endpoint, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload), signal
      });
      if (!res.ok || res.headers.get('content-type')?.includes('application/json')) {
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) throw Error(data.msg || data.text || '请求失败 ' + res.status);
        answer = data.answer || data.text || '';
        meta = data.meta || [];
        extra = data;
        onSources?.(meta, data.local === true);
        finished = true;
      } else {
        let painted = -Infinity;
        for await (const d of events(res)) {
          if (d.stage && !answer && !d.chunk && !d.done) {
            plain(box, d.stage);
            continue;
          }
          if (Array.isArray(d.meta)) {
            meta = d.meta;
            onSources?.(meta, false);
          }
          if (d.error) throw Error(d.error);
          if (d.chunk) {
            answer += d.chunk;
            if (performance.now() - painted >= 100) {
              render(box, answer);
              onPaint?.();
              painted = performance.now();
            }
          }
          if (d.done) {
            extra = {...extra, ...d};
            finished = true;
            break;
          }
        }
      }
      if (!finished) throw Error('连接中断，以上为已收到的部分。');
      render(box, answer);
      if (answer.trim()) return {answer, meta, ...extra};
    } catch (err) {
      if (signal?.aborted) return;
      if (answer) {
        render(box, answer);
        const note = document.createElement('p');
        note.className = 'answer-warning';
        note.textContent = err.message;
        box.append(note);
      } else plain(box, err.message || '暂时没有收到回答，请稍后重试。');
    } finally {
      box.removeAttribute('aria-busy');
      onPaint?.();
    }
  }
  function chat(box, payload, onPaint, signal, onSources) {
    return chatWith('/api/chat', box, payload, onPaint, signal, onSources);
  }
  return {plain, render, renderArticle, events, chat, chatWith};
})();
