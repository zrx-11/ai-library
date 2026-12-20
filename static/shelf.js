// 首页以服务端给出的书目为准，搜索和阅读记录留在当前浏览器。
const el = id => document.getElementById(id);
const glyphs = {
  books: 'M3 4q5-2 9 1 4-3 9-1v16q-5-2-9 1-4-3-9-1zM12 5v16',
  library: 'M3 4v16M8 4v16M13 7v13M16 4l5 15',
  search: 'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6',
  links: 'M10 13a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l2-2',
  weread: 'M3 5q5-2 9 1 4-3 9-1v12q-5-2-9 1-4-3-9-1zM12 6v12M6 21h12',
  problems: 'M3 21l5-1L21 7l-4-4L4 16zM14 6l4 4M12 21h9',
  agent: 'M3 5h18v13H9l-6 4zM8 10h8M8 14h5',
  settings: 'M3 6h4m4 0h10M3 18h10m4 0h4M9 3v6M15 15v6',
  plus: 'M5 12h14M12 5v14',
  phone: 'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2M11 18h2',
  spark: 'M10 3q0 10 9 10-9 0-9 9 0-9-9-9 9 0 9-10zM19 2v6M16 5h6',
  learn: 'M12 3 2 8l10 5 10-5-10-5zM6 11v5c3 2 9 2 12 0v-5M22 8v6',
};
function icon(key) {
  return '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' + glyphs[key] + '"/></svg>';
}

const BOOK_PAGE_SIZE = 120;
let BOOK_LIMIT = BOOK_PAGE_SIZE;
const progress = new Map();
function loadProgress() {
  progress.clear();
  const books = new Map();
  for (const book of ITEMS) if (book.type === 'book') books.set(String(book.id), book);
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key || !key.startsWith('ailib_read_v1_')) continue;
      const book = books.get(key.slice('ailib_read_v1_'.length));
      if (!book || book.exists === false) continue;
      let p;
      try { p = JSON.parse(localStorage.getItem(key)); } catch { continue; }
      if (!p || p.fmt !== book.fmt || !Number.isFinite(p.updated)) continue;
      if (p.title !== book.title && !(book.file_title &&
          (p.title === book.file_title || p.fileTitle === book.file_title))) continue;
      if (book.fmt === 'epub') {
        if (typeof p.cfi !== 'string' || !/^epubcfi\(.+\)$/.test(p.cfi)) continue;
        p.page = p.total = 0;
      } else if (!['pdf','cbz'].includes(book.fmt) || !Number.isSafeInteger(p.page) ||
                 !Number.isSafeInteger(p.total) || p.page < 1 || p.page > p.total) continue;
      progress.set(book.id, p);
    }
  } catch {} // 受限存储或无效记录只影响对应的续读入口。
}
function readingBar(item) {
  const p = progress.get(item.id);
  if (!p) return '';
  if (!p.total) return '<div class="reading-position">已保存阅读位置</div>';
  return '<div class="reading-position"><progress value="' + p.page + '" max="' + p.total +
    '"></progress><span>' + p.page + ' / ' + p.total + ' 页</span></div>';
}
function renderResume(books) {
  const box = el('resume');
  box.hidden = !books.length || VIEW === 'reading';
  if (box.hidden) return;
  box.innerHTML = '<div class="section-row"><h2>继续阅读</h2><button class="quiet" onclick="setView(\'reading\')">查看最近阅读 →</button></div>' +
    '<div class="recent-list">' + books.slice(0,3).map(b =>
      '<a class="recent" href="/read/' + b.id + '">' +
      coverMarkup(b,b.cover) +
      '<div><strong>' + escapeHtml(b.title || '未命名') + '</strong>' + readingBar(b) + '</div></a>'
    ).join('') + '</div>';
}
function setView(v) {
  VIEW = v;
  BOOK_LIMIT = BOOK_PAGE_SIZE;
  if (ACTIVE_CAT !== null) closeCat();
  else renderShelf();
}
function showMoreBooks() {
  BOOK_LIMIT += BOOK_PAGE_SIZE;
  renderShelf();
}
function renderShelf() {
  const box = el('grid-books');
  const all = ITEMS.filter(i => i.type === 'book');
  const recent = all.filter(b => progress.has(b.id)).sort((a,b) => progress.get(b.id).updated - progress.get(a.id).updated);
  renderResume(recent);
  el('discover-study').hidden = VIEW!=='all' || recent.length>0 || ACTIVE_CAT!==null;
  const fmt = el('book-format').value;
  const tagSel = el('book-tag');
  const tag = tagSel ? tagSel.value : '';
  const order = el('book-order').value;
  const books = (VIEW === 'reading' ? recent : all).filter(b =>
    (!fmt || b.fmt === fmt) && (!tag || (b.tags || '') === tag));
  el('book-count').textContent = books.length + ' 本';
  el('book-order').hidden = VIEW !== 'all';
  for (const v of ['all','time','reading']) {
    el('vw-' + v).classList.toggle('active', VIEW === v);
    el('vw-' + v).setAttribute('aria-pressed', VIEW === v);
  }
  try { sessionStorage.setItem('ailib_filters', JSON.stringify({fmt,tag,order,view:VIEW})); } catch {}
  box.classList.toggle('grid', VIEW !== 'time');
  const more = el('more-books');
  if (more) {
    more.hidden = books.length <= BOOK_LIMIT;
    more.textContent = '显示更多（已显示 ' + Math.min(books.length, BOOK_LIMIT) + ' / ' + books.length + '）';
  }
  if (!books.length) {
    const empty = document.createElement('div');
    empty.className = 'shelf-empty';
    const description = document.createElement('p');
    description.textContent = fmt || tag ? '当前视图中没有符合筛选的书。' :
      VIEW === 'reading' ? '打开 PDF、EPUB 或 CBZ 后，可以在这里继续阅读。' : '导入第一本书，开始阅读。';
    const action = document.createElement('button');
    action.className = 'btn ghost';
    action.textContent = fmt || tag ? '清除筛选' : VIEW === 'reading' ? '浏览全部图书' : '选择本地文件';
    action.onclick = () => {
      if (fmt || tag) {
        el('book-format').value = '';
        if (tagSel) tagSel.value = '';
        BOOK_LIMIT = BOOK_PAGE_SIZE;
        renderShelf();
      }
      else if (VIEW === 'reading') setView('all');
      else { showImporter(true); el('bookfile').click(); }
    };
    empty.append(description,action);
    box.replaceChildren(empty);
  } else if (VIEW === 'time') {
    const groups = new Map();
    for (const book of books.slice(0, BOOK_LIMIT)) {
      const day = (book.created_at || '').slice(0,10) || '未知';
      if (!groups.has(day)) groups.set(day, []);
      groups.get(day).push(book);
    }
    box.innerHTML = Array.from(groups, ([day,entries]) =>
      '<div class="daygroup"><div class="daytitle">' + escapeHtml(dayLabel(day)) +
      '<span class="cnt">' + entries.length + ' 本</span></div><div class="grid">' +
      entries.map(card).join('') + '</div></div>').join('');
  } else {
    if (VIEW === 'all' && order === 'old') books.reverse();
    if (VIEW === 'all' && order === 'title') books.sort((a,b) => (a.title || '').localeCompare(b.title || '', 'zh-CN', {numeric:true}));
    box.innerHTML = books.slice(0, BOOK_LIMIT).map(card).join('');
  }
}
const labels = {all:'全部',book:'图书',link:'链接',note:'笔记',weread:'微信读书',problem:'题目'};
const norm = value => String(value || '').normalize('NFKC').toLowerCase().trim();
let catalog, scope = 'all', limit = 30;
function searchCatalog() {
  const query = el('find').value.trim();
  const isOpen = !!query;
  el('results').hidden = !isOpen;
  el('library-tabs').hidden = isOpen;
  const demo = el('deep-search').dataset.demo === '1';
  el('deep-search').href = demo ? '/study#lab?q=' + encodeURIComponent(query || '温故而知新') :
    isOpen ? '/rag?q=' + encodeURIComponent(query) : '/rag';
  try { sessionStorage.setItem('ailib_search', JSON.stringify({query,scope,limit})); } catch {}
  if (!isOpen) return;
  const terms = norm(query).split(/\s+/);
  const matches = catalog.filter(x => terms.every(t => x.text.includes(t)));
  const results = matches.filter(x => scope === 'all' || scope === x.kind);
  const score = x => x.title === norm(query) ? 3 : x.title.startsWith(terms[0]) ? 2 : terms.every(t=>x.title.includes(t)) ? 1 : 0;
  results.sort((a,b) => score(b) - score(a));
  el('hit-count').textContent = results.length + ' 条';
  el('scopes').innerHTML = Object.entries(labels).map(([key,label]) =>
    '<button data-scope="' + key + '" aria-pressed="' + (key === scope) + '">' + label + ' ' +
    (key === 'all' ? matches.length : matches.filter(x => x.kind === key).length) + '</button>').join('');
  el('hits').innerHTML = results.slice(0,limit).map(({item,kind}) =>
    '<a class="hit" href="/read/' + item.id + '"><span class="tag">' + labels[kind] + '</span><div><strong>' +
    escapeHtml(item.title || '未命名') + '</strong><small>' +
    escapeHtml([item.fmt?.toUpperCase(),item.tags,(item.created_at || '').slice(0,10),item.exists === false ? '文件缺失' : ''].filter(Boolean).join(' · ')) +
    '</small></div><span>→</span></a>').join('') ||
    '<div class="shelf-empty">没有匹配项。试试其他关键词，或使用上方的「'+(demo?'古文辨源':'正文检索')+'」。</div>';
  el('more-hits').hidden = results.length <= limit;
}
function clearSearch() {
  el('find').value = '';
  scope = 'all';
  limit = 30;
  searchCatalog();
}
function restoreSearch() {
  try {
    const state = JSON.parse(sessionStorage.getItem('ailib_search'));
    if (!state?.query) return;
    el('find').value = state.query;
    scope = Object.hasOwn(labels,state.scope) ? state.scope : 'all';
    limit = Number.isSafeInteger(state.limit) ? Math.max(30,state.limit) : 30;
    searchCatalog();
  } catch {}
}

let wrCount = 0;
function renderWeread(more = false) {
  if (wrCount && !more) return;
  const books = ITEMS.filter(i => i.tags === '微信读书');
  const batch = books.slice(wrCount,wrCount + 36);
  if (!books.length) el('grid-weread').innerHTML = '<p class="hint">还没有微信读书的书，请先同步或手动导入。</p>';
  el('grid-weread').insertAdjacentHTML('beforeend', batch.map(wereadCard).join(''));
  wrCount += batch.length;
  el('more-weread').hidden = wrCount >= books.length;
  el('more-weread').textContent = '显示更多（' + wrCount + ' / ' + books.length + '）';
}

let uploading = false;
function showImporter(open) {
  el('dropzone').hidden = !open;
  el('add-books').setAttribute('aria-expanded', open);
}
function dzOver(e) { e.preventDefault(); el('dropzone').classList.add('over'); }
function dzLeave() { el('dropzone').classList.remove('over'); }
function dropFiles(e) {
  e.preventDefault();
  dzLeave();
  if (e.dataTransfer.files.length) uploadBook(e.dataTransfer.files);
}
async function uploadBook(files = el('bookfile').files) {
  if (uploading) return;
  const queue = Array.from(files);
  const status = el('import-status');
  status.hidden = false;
  if (!queue.length) { status.textContent = '请先选择书籍文件。'; return; }
  uploading = true;
  el('upload-confirm').disabled = el('bookfile').disabled = true;
  let added = 0, reused = 0;
  const errors = [];
  try {
    for (const [index,file] of queue.entries()) {
      status.textContent = '正在导入 ' + (index + 1) + ' / ' + queue.length + ' · ' + file.name;
      const form = new FormData();
      form.append('file', file);
      try {
        const result = await postForm('/api/upload_book', form);
        if (!result.ok) errors.push(file.name + ' · ' + (result.msg || '导入失败'));
        else if (result.dedup) reused++;
        else added++;
      } catch { errors.push(file.name + ' · 请求失败，请检查书架后重试'); }
    }
    const summary = '新增 ' + added + ' 本，复用 ' + reused + ' 本，失败 ' + errors.length + ' 本';
    status.textContent = [summary,...errors].join('\n');
    if (added) {
      try {
        sessionStorage.setItem('ailib_import', status.textContent);
        sessionStorage.removeItem('ailib_filters');
        sessionStorage.removeItem('ailib_search');
        location.reload();
      } catch {
        const reload = document.createElement('button');
        reload.className = 'quiet';
        reload.textContent = '刷新书架';
        reload.onclick = () => location.reload();
        status.append(reload);
      }
    }
    el('bookfile').value = '';
    el('bfname').textContent = '';
  } finally {
    uploading = false;
    el('upload-confirm').disabled = el('bookfile').disabled = false;
  }
}

function initShelf() {
  setupBookControls();
  const compact = matchMedia('(max-width:620px)');
  const adaptSearch = () => {
    el('find').placeholder = compact.matches ? '搜索全库' : '搜书名、作者、标签、笔记或题目';
  };
  adaptSearch();
  compact.addEventListener('change',adaptSearch);
  document.querySelectorAll('[data-icon]').forEach(node => node.innerHTML = icon(node.dataset.icon));
  const formats = new Set(ITEMS.filter(i=>i.type==='book' && i.fmt).map(b=>b.fmt));
  for (const fmt of [...formats].sort()) el('book-format').add(new Option(fmt.toUpperCase(),fmt));
  const tags = new Set(ITEMS.filter(i=>i.type==='book' && i.tags).map(b=>b.tags));
  for (const tag of [...tags].sort((a,b) => a.localeCompare(b,'zh-CN',{numeric:true}))) {
    el('book-tag').add(new Option(tag, tag));
  }
  try {
    const message = sessionStorage.getItem('ailib_import');
    if (message) {
      el('import-status').textContent = message;
      el('import-status').hidden = false;
      sessionStorage.removeItem('ailib_import');
    }
    const saved = JSON.parse(sessionStorage.getItem('ailib_filters') || '{}');
    if (formats.has(saved.fmt)) el('book-format').value = saved.fmt;
    if (tags.has(saved.tag)) el('book-tag').value = saved.tag;
    if (['old','title'].includes(saved.order)) el('book-order').value = saved.order;
    if (['time','reading'].includes(saved.view)) VIEW = saved.view;
  } catch {}
  loadProgress();
  const refresh = () => { loadProgress(); renderShelf(); };
  window.addEventListener('pageshow', e => { if (e.persisted) refresh(); });
  window.addEventListener('storage', e => { if (!e.key || e.key.startsWith('ailib_read_v1_')) refresh(); });
  el('add-books').onclick = () => showImporter(el('dropzone').hidden);
  el('bookfile').onchange = e => el('bfname').textContent = Array.from(e.target.files).map(f => f.name).join('、');
  const resetShelfView = () => { BOOK_LIMIT = BOOK_PAGE_SIZE; renderShelf(); };
  el('book-format').onchange = el('book-tag').onchange = el('book-order').onchange = resetShelfView;
  el('more-weread').onclick = () => renderWeread(true);
  el('catname').onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) newCat(); };
  document.addEventListener('dragend', () => {
    document.querySelectorAll('.card.dragging').forEach(c=>c.classList.remove('dragging'));
    DRAG_ID = null;
  });
  el('tab-books').addEventListener('dragover', e => {
    if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); showImporter(true); }
  });
  el('tab-books').addEventListener('drop', e => {
    if (!e.defaultPrevented && e.dataTransfer.files.length) dropFiles(e);
  });
  catalog = ITEMS.map(catalogEntry);
  el('find').oninput = () => { scope = 'all'; limit = 30; searchCatalog(); };
  el('end-search').onclick = clearSearch;
  el('more-hits').onclick = () => { limit += 30; searchCatalog(); };
  el('scopes').onclick = e => {
    if (!e.target.dataset.scope) return;
    scope = e.target.dataset.scope;
    limit = 30;
    searchCatalog();
  };
  document.addEventListener('keydown', e => {
    if (el('book-menu').open || e.isComposing || e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.key === '/' && !e.target.closest('input,textarea,select,[contenteditable]')) {
      e.preventDefault();
      el('find').focus();
      el('find').select();
    } else if (e.key === 'Escape' && !el('results').hidden) {
      e.preventDefault();
      clearSearch();
      el('find').focus();
    } else if (e.key === 'Enter' && e.target === el('find') && !el('results').hidden) {
      el('hits').querySelector('a')?.click();
    }
  });
}

// 图书封面与列表视图共用同一份书目和操作菜单。
Object.assign(glyphs, {
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  rows:'M8 5h13M8 12h13M8 19h13M3 5h.2M3 12h.2M3 19h.2',
  folder:'M2 6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v10a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z',
  close:'M6 6l12 12M18 6 6 18',
  more:'M5 12h.1M12 12h.1M19 12h.1',
  trash:'M3 6h18M5 6l1.5 15h11L19 6M9 6V3h6v3M10 10v7M14 10v7',
  check:'M4 12l5 5L20 6',
  reset:'M4 4v6h6M4 10a8.5 8.5 0 1 1 1 7',
  arrow:'M5 12h14m-6-6 6 6-6 6',
  library:'M12 8C10 5 6 4 2 4v13c4 0 8 1 10 4 2-3 6-4 10-4V4c-4 0-8 1-10 4v13M6 2c2 0 4 1 6 3 2-2 4-3 6-3'
});
const cloth = ['#245a50','#994e37','#40566e','#845f38','#535477','#426956','#84434c'];
function catalogEntry(item) {
  const kind = item.tags === '微信读书' ? 'weread' : item.type;
  const text = [item.title,item.tags,item.fmt,labels[kind]];
  if (kind === 'book' && item.file_title) {
    text.push(item.file_title + '.' + item.fmt, item.file_title.replace(/[_-]+/g, ' '));
  }
  if (['note','problem'].includes(kind)) text.push(item.content);
  if (kind === 'link') text.push(item.excerpt);
  if (kind === 'weread' && item.content?.startsWith('{')) {
    try { text.push(JSON.parse(item.content).author); } catch {}
  }
  return {item,kind,title:norm(item.title),text:norm(text.join(' '))};
}
function printedTitle(it, fmt) {
  const title = it.title || '未命名';
  const lesson = it.fmt === 'pdf' &&
    title.match(/^(.{2,58}?)\s*[:,–—-]?\s+(Lecture|Chapter|Problem Set|Solution)\s+(\d+)\b[\s:–—-]*(.*)$/i);
  if (lesson) {
    const units = {lecture:'第 # 讲', chapter:'第 # 章', 'problem set':'习题 #', solution:'解答 #'};
    const label = units[lesson[2].toLowerCase()].replace('#',lesson[3]);
    return '<small>' + label + '　/　' + fmt + '</small><b class="course' + (!lesson[4] ? ' solo' : '') + '">' +
      escapeHtml(lesson[1]) + '</b><span class="subject">' + escapeHtml(lesson[4]) + '</span>';
  }
  return '<small>知 枢　/　' + fmt + '</small><b' + (title.length > 25 ? ' class="long-title"' : '') +
    '>' + escapeHtml(title) + '</b>';
}
function coverMarkup(it, source) {
  const fmt = escapeHtml((it.fmt || '').toUpperCase());
  const seed = Array.from(it.title || '').reduce((n,c) => (n * 31 + c.codePointAt(0)) >>> 0, it.id);
  const image = source ? '<img class="bookcover" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" src="' +
    escapeHtml(source) + '" onerror="this.remove()">' : '';
  return '<div class="binding" style="--cloth:' + cloth[seed % cloth.length] + '">' +
    '<div class="print art-' + (seed % 3) + '" aria-hidden="true">' + printedTitle(it, fmt) +
    '<i></i></div>' + image + '</div>';
}
function libraryCard(it) {
  const name = escapeHtml(it.title || '未命名');
  const fmt = escapeHtml((it.fmt || '').toUpperCase());
  const date = escapeHtml((it.created_at || '').slice(0,10));
  const missing = it.exists === false;
  const href = '/read/' + it.id;
  const cover = coverMarkup(it, it.cover);
  return '<article class="card volume" draggable="true" ondragstart="dragStart(event,' + it.id + ')"' +
    ' ondragover="cardOver(event)" ondragleave="cardLeave(event)" ondrop="cardDrop(event)">' +
    '<a class="jacket" href="' + href + '" aria-label="打开《' + name + '》" tabindex="-1" draggable="false">' + cover + '</a>' +
    '<div class="caption"><div class="t"><a href="' + href + '" title="' + name + '" draggable="false">' + name + '</a></div>' +
    '<div class="m"><span class="tag">' + fmt + '</span><time>' + date + '</time>' +
    (missing ? '<span class="unavailable">文件缺失</span>' : '') + '</div></div>' +
    readingBar(it) + '<button class="item-actions" aria-label="管理《' + name + '》" aria-haspopup="dialog" onclick="manageBook(' +
    it.id + ')">' + icon('more') + '</button></article>';
}
function changeLayout(layout) {
  const list = layout === 'list';
  el('tab-books').classList.toggle('list-mode',list);
  el('as-list').setAttribute('aria-pressed', list);
  el('as-grid').setAttribute('aria-pressed', !list);
  try { localStorage.setItem('ailib_layout',list ? 'list' : 'grid'); } catch {}
}
function reportShelf(message) {
  const status = el('action-status');
  status.textContent = message;
  status.hidden = false;
  clearTimeout(reportShelf.timer);
  reportShelf.timer = setTimeout(() => status.hidden = true, 3200);
}
function manageBook(id) {
  const it = ITEMS.find(b => b.id === id);
  if (!it) return;
  const modal = el('book-menu');
  modal.dataset.item = String(id);
  const form = el('choose-collection');
  el('menu-title').textContent = it.title || '未命名';
  const rename = el('rename-form');
  const field = el('rename-title');
  el('rename-book').open = false;
  el('old-title').textContent = it.file_title ? '原名　' + it.file_title : '仅修改书架书名，保留原文件。';
  field.value = it.title || '';
  el('rename-error').textContent = '';
  rename.onsubmit = async e => {
    e.preventDefault();
    const title = field.value.trim();
    const button = rename.querySelector('button');
    if (button.disabled) return;
    if (!title) { el('rename-error').textContent = '请输入书名'; field.focus(); return; }
    if (title === it.title) { modal.close(); return; }
    button.disabled = true;
    try {
      const body = new FormData();
      body.append('title', title);
      const result = await postForm('/api/item/' + id + '/edit',body);
      if (!result.ok) throw Error(result.msg || '保存失败，请重试');
      it.file_title ||= it.title;
      it.title = title;
      catalog[ITEMS.indexOf(it)] = catalogEntry(it);
      const saved = progress.get(id);
      if (saved) {
        saved.title = title;
        saved.fileTitle = it.file_title;
        try { localStorage.setItem('ailib_read_v1_' + id,JSON.stringify(saved)); } catch {}
      }
      if (modal.open && modal.dataset.item === String(id)) modal.close();
      renderShelf();
      if (el('find').value) searchCatalog();
      if (ACTIVE_CAT !== null) await openCat(ACTIVE_CAT,true);
      reportShelf('书名已保存');
    } catch(err) { el('rename-error').textContent = err.message || '保存失败，请重试'; }
    finally { button.disabled = false; }
  };
  el('menu-open').href = '/read/' + it.id;
  el('menu-error').textContent = '';
  const choices = el('menu-collections');
  choices.replaceChildren(...CATS.map(c => new Option(c.name,c.id)),new Option('＋ 新建合集','new'));
  const name = el('menu-cat-name');
  name.value = '';
  choices.onchange = () => { name.hidden = choices.value !== 'new'; name.required = !name.hidden; };
  choices.onchange();
  form.onsubmit = async e => {
    e.preventDefault();
    const submit = form.querySelector('button');
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      let cid = choices.value;
      if (cid === 'new') {
        if (!name.value.trim()) throw Error('请输入合集名称');
        const body = new FormData();
        body.append('name',name.value.trim());
        const created = await postForm('/api/categories',body);
        if (!created.ok) throw Error(created.msg || '合集创建失败');
        cid = created.id;
      }
      const data = new FormData();
      data.append('item_id',id);
      const result = await postForm('/api/category/' + cid + '/add',data);
      if (!result.ok) throw Error(result.msg || '加入合集失败');
      await loadCats();
      if (ACTIVE_CAT === Number(cid)) await openCat(Number(cid),true);
      modal.close();
      reportShelf('已加入「' + (CATS.find(c=>c.id===Number(cid))?.name || '合集') + '」');
    } catch(err) { el('menu-error').textContent = err.message || '操作失败，请重试'; }
    finally { submit.disabled = false; }
  };
  el('menu-delete').onclick = () => delItem(id);
  const reset = el('menu-reset');
  reset.hidden = !progress.has(id);
  reset.onclick = () => {
    try { localStorage.removeItem('ailib_read_v1_' + id); }
    catch { el('menu-error').textContent = '浏览器未允许修改阅读记录'; return; }
    modal.close();
    loadProgress();
    renderShelf();
    if (ACTIVE_CAT !== null) openCat(ACTIVE_CAT,true);
    reportShelf('已重置阅读位置，书签已保留');
  };
  modal.showModal();
}
function setupBookControls() {
  let layout;
  try { layout = localStorage.getItem('ailib_layout'); } catch {}
  changeLayout(layout);
  el('as-grid').onclick = () => changeLayout('grid');
  el('as-list').onclick = () => changeLayout('list');
  const modal = el('book-menu');
  modal.onclick = e => {
    if (e.target === modal) {
      const {left,right,top,bottom} = modal.getBoundingClientRect();
      if (e.clientX < left || e.clientX > right || e.clientY < top || e.clientY > bottom) modal.close();
    }
  };
  el('menu-close').onclick = () => modal.close();
  document.querySelectorAll('.navitem').forEach(btn => {
    btn.setAttribute('aria-label',btn.querySelector('.lbl').textContent);
    btn.title = btn.getAttribute('aria-label');
  });
}
