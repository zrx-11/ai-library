'use strict';
const $ = id => document.getElementById(id);
const key = 'zhishu.desk.1';
const samples = [
  ['课程复习 · 模型评估','过拟合指模型在训练集上表现好，却难以推广到新样本。可用验证集选择正则化强度，保留测试集用于最终评估。\n\n把同一原文的重叠窗口随机分入训练集与测试集，可能造成数据泄漏。可先按文档或章节分组，再分别切分。'],
  ['论文阅读 · 检索指标','召回率衡量相关材料找回了多少。若相关段落有五段，前十条结果包含其中三段，则 Recall@10 为 3/5。\n\n精确率衡量返回的结果中有多少相关。同一例子的 Precision@10 为 3/10。报告中还应说明相关性标注方法。'],
  ['团队手册 · 模拟报销制度','差旅报销需提交行程单、电子发票和审批记录。项目助理核对金额与出行日期，缺件时退回补齐。\n\n示例制度规定，出差结束后十个工作日内提交报销申请。实际期限以所在单位制度为准。']
];
function node(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function action(text, fn) {
  const b = node('button',text);
  b.type = 'button';
  b.onclick = fn;
  return b;
}
function notice(text='') {
  $('message').textContent = text;
  $('message').hidden = !text;
}
let state = {version:2,docs:[],clips:[],topics:[]}, passages=[], editing, revision;
let unreadable=false;
const uid = () => crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36)+Math.random().toString(36).slice(2);
const valid = s => typeof s === 'string' && s.trim().length > 0;
function validate(v) {
  const identifier = id => typeof id === 'string' && /^[a-zA-Z0-9_-]{1,80}$/.test(id);
  if (v?.version===1 && v.topics===undefined)v={...v,version:2,topics:[]};
  if (v?.version!==2 || !Array.isArray(v.docs) || !Array.isArray(v.clips) ||
      !v.docs.every(d=>d && identifier(d.id) && valid(d.title) && (!d.iid || Number.isSafeInteger(d.iid)) &&
        Array.isArray(d.pages) && d.pages.length && d.pages.every(p=>valid(p?.text) && Number.isSafeInteger(p.page) && p.page>=0)) ||
      !v.clips.every(c=>c && identifier(c.id) && valid(c.question) && valid(c.text) && valid(c.source) &&
        typeof c.memo==='string' && (c.before===undefined || (typeof c.before==='string' && typeof c.after==='string')) &&
         Number.isSafeInteger(c.due) && c.due>=0 && c.due<8640000000000000 &&
        Number.isInteger(c.level) && c.level>=0 && c.level<=5 && (!c.doc || identifier(c.doc)) &&
        (!c.index || Number.isInteger(c.index))) ||
      [v.docs,v.clips].some(xs=>new Set(xs.map(x=>x.id)).size!==xs.length)) {
    throw Error('备份格式错误，请选择研读台导出的 JSON 文件。');
  }
  StudyTopics.validate(v.topics,v.docs);
  return v;
}
function commit(next,restoring=false) {
  if(unreadable && !restoring)throw Error('原数据读取失败，已停止写入。请先备份，再恢复有效的 JSON。');
  next=validate(next);
  const json = JSON.stringify(next);
  try {
    if (localStorage.getItem(key)!==revision) throw Error('stale');
    localStorage.setItem(key,json);
  } catch(err) {
    throw Error(err.message==='stale' ? '另一窗口更新了研读台，请刷新后再试。' : '保存失败。请检查存储权限，或备份后减少材料。');
  }
  const onlyTopics=state.docs===next.docs && state.clips===next.clips;
  revision = json;
  unreadable=false;
  state = next;
  if(!onlyTopics)render();
  else comparison.render();
}
function apply(next) {
  try {commit(next);return true;} catch(e){notice(e.message);return false;}
}
function addDoc(title,pages,iid) {
  if (!title.trim() || !pages.length || !pages.some(p=>p.text.trim())) throw Error('请填写标题与正文。');
  if (pages.reduce((n,p)=>n+p.text.length,0)>500000) throw Error('单份正文最多 50 万字。');
  const old = state.docs.find(d=>d.iid===iid && d.title===title && JSON.stringify(d.pages)===JSON.stringify(pages));
  if (old) return old.id;
  const doc={title,pages,iid,id:uid()};
  commit({...state,docs:[doc,...state.docs]});
  return doc.id;
}
function context(row) {
  const source=passages.find(r=>r.doc===row.doc && r.index===row.index && r.text===row.text);
  if (!source) return notice('找不到对应的材料，仍可阅读已保存的原文。');
  $('where').textContent=source.source;
  const box=$('passage');
  box.replaceChildren();
  for(const r of passages.filter(r=>r.doc===source.doc && Math.abs(r.index-source.index)<=1)) {
    box.append(node('small',r.source),node(r===source?'blockquote':'p',r.text));
  }
  if (source.iid && !$('home').hidden) {
    const link=node('a',source.page?'打开原书第 '+source.page+' 页':'打开书架原文');
    link.href='/read/'+source.iid+(source.page?'?page='+source.page:'');
    box.append(link);
  }
  $('context').showModal();
}
function edit(row) {
  editing=row;
  $('source').textContent=row.source+'\n'+row.text;
  $('question').value=row.question || (row.doc && $('query').value.trim() ?
    '如何解释「'+$('query').value.trim()+'」？' : '这段文字说明了什么？');
  $('memo').value=row.memo||'';
  $('editor').showModal();
}
function highlight(text,q) {
  const paragraph=node('p');
  const terms=tokens(q);
  if(!terms.length) {paragraph.textContent=text;return paragraph;}
  const re=new RegExp('('+terms.join('|')+')','giu');
  text.split(re).forEach((part,i)=>paragraph.append(i%2 ? node('mark',part):part));
  return paragraph;
}
function evidence(r,query='') {
  const card=node('div',undefined,'card');
  card.append(node('small',r.source),highlight(r.text,query));
  const actions=node('div',undefined,'actions');
  if (r.doc) actions.append(action('看上下文',()=>context(r)));
  actions.append(action('摘录并制卡',()=>edit(r)));
  if(r.doc)actions.append(comparison.button(r));
  card.append(actions);
  return card;
}
function search() {
  const query=$('query').value.trim();
  const rows=passages.filter(r=>!$('scope').value || r.doc===$('scope').value);
  const found=$('found');
  found.replaceChildren();
  $('desk-start').hidden=state.docs.length>0 || state.topics.length>0;
  $('desk-guide').textContent=state.docs.length?'已收录 '+state.docs.length+' 份材料，选择段落可查看上下文或制作复习卡。':'从一句话出发，读原文、对照材料、留下摘录。';
  if(!rows.length) {
    const helper=node('div',undefined,'quick-start');
    helper.append(node('span',query?'还没有可检索的材料。':'可以先用课程、论文和报销制度练习。'),
      action('载入三份示例',()=>loadSamples(query)),action('添加自己的材料',()=>$('add').click()));
    found.append(helper);return;
  }
  const results=query?rank(rows,query):rows;
  found.append(node('small',(query?'匹配 ':'共 ')+results.length+' 段'+(results.length>15?'，先显示前 15 段。':'')));
  if(!results.length)found.append(node('p','当前范围没有匹配的原文。请换用资料中的关键词。'));
  let start=0;
  const more=action('继续查看',batch);
  function batch() {
    more.remove();
    results.slice(start,start+15).forEach(r=>found.append(evidence(r,query)));
    start+=15;
    if(start<results.length)found.append(more);
  }
  batch();
}
function notes() {
  const list=$('clips');
  list.replaceChildren();
  $('markdown').disabled=!state.clips.length;
  if(!state.clips.length)list.append(node('p','从检索结果摘录一段原文，写下一个可以自测的问题。'));
  for(const c of state.clips) {
    const item=node('div',undefined,'card');
    item.append(node('small',c.source),node('h3',c.question),node('blockquote',c.text),node('p',c.memo));
    const actions=node('div',undefined,'actions');
    if(c.before!==undefined)item.append(savedContext(c));
    if(c.doc)actions.append(action('看上下文',()=>context(c)));
    actions.append(comparison.button(c),action('编辑',()=>edit(c)),action('移除',()=>{
      if(confirm('移除这条摘录及其复习记录？'))apply({...state,clips:state.clips.filter(x=>x.id!==c.id)});
    }));
    item.append(actions);list.append(item);
  }
}
function review() {
  const now=Date.now(), queue=state.clips.slice().sort((a,b)=>a.due-b.due);
  const box=$('exercise');
  box.replaceChildren();
  $('due').textContent=queue.filter(c=>c.due<=now).length;
  const c=queue[0];
  if(!c || c.due>now){
    box.append(node('p',c?'本轮已完成。下次复习时间为 '+new Date(c.due).toLocaleString():'还没有复习卡，先去摘录原文。'));
    return;
  }
  const card=node('div',undefined,'card');
  card.append(node('h3',c.question));
  const reveal=action('显示原文',()=>{
    reveal.remove();
    const buttons=node('div',undefined,'actions');
    const grade=good=>{
      const level=good?Math.min(5,c.level+1):0;
      const due=Date.now()+(good?[1,3,7,14,30][level-1]*86400000:600000);
      apply({...state,clips:state.clips.map(x=>x.id===c.id?{...x,level,due}:x)});
    };
    buttons.append(action('需要再练',()=>grade(false)),action('记住了',()=>grade(true)));
    card.append(node('small',c.source),node('blockquote',c.text),node('p',c.memo));
    if(c.before!==undefined)card.append(savedContext(c));
    card.append(buttons);
    card.classList.add('revealed');
    buttons.firstChild.focus({preventScroll:true});
  });
  card.append(reveal);
  box.append(card);
}
function render() {
  const selected=$('scope').value;
  $('doclist').replaceChildren();
  $('scope').replaceChildren(new Option('全部材料（'+state.docs.length+'）',''));
  for(const d of state.docs) {
    $('scope').add(new Option(d.title,d.id));
    const first=d.pages[0].page, last=d.pages.at(-1).page;
    const range=first?' · 第 '+first+(last>first?'–'+last:'')+' 页':'';
    const row=node('div'), label=node('span',d.title+range);
    label.title=d.title;
    const del=action('移除',()=>{
      if(confirm('移除材料「'+d.title+'」？已保存的摘录、专题引文会保留。'))
        apply(StudyTopics.removeDoc(state,d.id));
    });
    row.append(label,del);$('doclist').append(row);
  }
  if(state.docs.some(d=>d.id===selected)) $('scope').value=selected;
  $('count').textContent=state.clips.length;
  passages=state.docs.flatMap(segment);
  search();notes();review();comparison.render();
}
function tab(name) {
  document.body.dataset.page=name;
  $('mobile-docs').setAttribute('aria-expanded','false');
  document.querySelectorAll('[data-view]').forEach(b=>{
    const on=b.dataset.view===name;
    $(b.dataset.view).hidden=!on;
    b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);
  });
  notice();
  if(name==='review')review();
  if(name==='compare')comparison.render();
  if(location.hash!==(name==='find'?'':'#'+name)){
    history.replaceState(null,'',location.pathname+location.search+(name==='find'?'':'#'+name));
  }
}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>tab(b.dataset.view));
$('mobile-docs').onclick=e=>{
  const button=e.currentTarget;
  button.setAttribute('aria-expanded',button.getAttribute('aria-expanded')!=='true');
};
document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('search').onsubmit=e=>{e.preventDefault();search();};
$('query').oninput=()=>{if(!$('query').value)search();};
$('scope').onchange=()=>{tab('find');search();};
for(const q of ['过拟合','召回率','报销']) $('suggestions').append(action(q,()=>{
  $('query').value=q;search();
}));
function loadSamples(query=''){
  try {
    for(const [title,text] of samples)addDoc(title,[{page:0,text}]);
    $('scope').value='';$('query').value=query;tab('find');search();
  } catch(e){notice(e.message);}
}
$('sample').onclick=()=>loadSamples();
$('restore-button').onclick=()=>$('restore').click();
const integrated = document.body.dataset.integrated==='True';
const shelfBatch = 40;
let shelfOffset=0, pendingCatalog, filterTimer, selectedImport;
function updateShelfChoice() {
  const manual=!$('shelf').value;
  $('manual').hidden=!manual;
  $('title').required=$('body').required=manual;
  $('shelf-privacy').hidden=manual;
  const pdf=$('shelf').selectedOptions[0]?.dataset.fmt==='pdf';
  $('pdf-range').hidden=!pdf;
  $('page-start').disabled=$('page-end').disabled=!pdf;
  $('page-start').value=$('page-end').value='';
  $('source-error').textContent='';
}
async function loadCatalog(offset=0,preselect=null) {
  pendingCatalog?.abort();
  const request=pendingCatalog=new AbortController();
  const params=new URLSearchParams({limit:shelfBatch,offset,q:$('shelf-filter').value.trim()});
  if(preselect)params.set('id',preselect.get('item'));
  const select=$('shelf');
  select.disabled=true;
  $('shelf-total').textContent='正在查找书目…';
  $('shelf-all').hidden=!(preselect || params.get('q'));
  $('shelf-back').hidden=$('shelf-next').hidden=true;
  try{
    const response=await fetch('/api/study/items?'+params,{signal:request.signal});
    if(!response.ok)throw Error();
    const {items,total}=await response.json();
    if(request.signal.aborted)return;
    shelfOffset=offset;
    select.replaceChildren(new Option('自行输入或选择文本文件',''));
    for(const item of items){
      const option=new Option((item.title||'未命名')+' · '+item.fmt.toUpperCase(),item.id);
      option.dataset.fmt=item.fmt;
      select.add(option);
    }
    $('shelf-back').hidden=!offset;
    $('shelf-next').hidden=offset+items.length>=total;
    $('shelf-total').textContent=preselect ? '已从阅读页选取，输入关键词可改选。' :
      items.length?'第 '+(offset+1)+'–'+(offset+items.length)+' 条，共 '+total+' 条':
        offset?'本批已无材料，请返回上一批。':'未找到可选材料，可手动添加。';
    if(preselect && items.length)select.value=preselect.get('item');
    updateShelfChoice();
    if(preselect && !items.length)$('shelf-total').textContent='条目已移除或没有正文，请查找其他材料。';
    if(preselect && !$('pdf-range').hidden){
      $('page-start').value=preselect.get('start')||'';
      $('page-end').value=preselect.get('end')||'';
    }
  }catch(err){
    if(request.signal.aborted)return;
    select.replaceChildren(new Option('自行输入或选择文本文件',''));
    updateShelfChoice();
    $('shelf-total').textContent='书架暂时无法加载，可手动添加或重新搜索。';
  }finally{
    if(!request.signal.aborted)select.disabled=false;
  }
}
function openComposer(preselect=null) {
  $('source-error').textContent='';
  $('library').hidden=!integrated;
  $('composer').showModal();
  if(integrated){
    $('shelf-filter').value='';
    loadCatalog(0,preselect);
  }
}
$('add').onclick=()=>openComposer();
$('composer').addEventListener('close',()=>{
  clearTimeout(filterTimer);
  pendingCatalog?.abort();
  selectedImport?.abort();
});
$('shelf-filter').oninput=()=>{
  pendingCatalog?.abort();
  clearTimeout(filterTimer);
  $('shelf').disabled=true;
  filterTimer=setTimeout(()=>loadCatalog(),180);
};
$('shelf-filter').onkeydown=e=>{if(e.key==='Enter' && !e.isComposing){
  e.preventDefault();clearTimeout(filterTimer);loadCatalog();
}};
$('shelf-back').onclick=()=>loadCatalog(Math.max(0,shelfOffset-shelfBatch));
$('shelf-all').onclick=()=>{
  clearTimeout(filterTimer);
  $('shelf-filter').value='';
  loadCatalog();
};
$('shelf-next').onclick=()=>loadCatalog(shelfOffset+shelfBatch);
$('shelf').onchange=()=>{
  updateShelfChoice();
};
$('file').onchange=async()=>{
  const f=$('file').files[0];
  if(!f)return;
  try{
    if(f.size>2000000)throw Error('文件过大');
    $('body').value=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());
    $('title').value=f.name.slice(0,120);
    $('source-error').textContent='';
  }catch{$('source-error').textContent='请选择 2 MB 以内的 UTF-8 文本。';$('body').value='';}
};
$('save').onsubmit=async e=>{
  e.preventDefault();
  const submit=$('save').querySelector('.primary');
  if(submit.disabled || $('shelf').disabled)return;
  submit.disabled=true;
  const request=selectedImport=new AbortController();
  try {
    const iid=$('shelf').value;
    let id, copy=false;
    if(iid) {
      const params=new URLSearchParams();
      if(!$('pdf-range').hidden){
        const start=$('page-start').value,end=$('page-end').value;
        if(end && (!start || Number(end)<Number(start)))throw Error('请检查起止页码和顺序。');
        if(start)params.set('start',start);
        if(end)params.set('end',end);
      }
      submit.textContent='正在读取…';
      $('library').inert=true;
      $('library').setAttribute('aria-busy','true');
      $('source-error').textContent='';
      const res=await fetch('/api/study/item/'+encodeURIComponent(iid)+(params.size?'?'+params:''),{signal:request.signal});
      const d=await res.json();
      if(request.signal.aborted)return;
      if(!res.ok)throw Error(d.error);
      if(iid!==$('shelf').value || $('shelf').disabled)throw Error('选项已变更，请核对后重新加入。');
      copy=d.source==='saved' && ['link','note'].includes(d.kind);
      id=addDoc((d.title||'未命名')+(copy?'（库内副本）':''),d.pages,d.id);
    } else id=addDoc($('title').value.trim(),[{text:$('body').value.trim(),page:0}]);
    $('scope').value=id;
    $('query').value='';
    $('composer').close();$('save').reset();$('shelf').onchange();tab('find');search();
    if(copy)notice('未找到完整存档，已使用库内副本，内容可能不完整。');
  }catch(err){if(!request.signal.aborted)$('source-error').textContent=
    err instanceof TypeError || err instanceof SyntaxError ? '未能读取正文，请检查书架服务后重试。' : err.message;}
  finally{
    $('library').inert=false;
    $('library').removeAttribute('aria-busy');
    submit.disabled=false;
    submit.textContent='加入研读台';
  }
};
$('make').onsubmit=e=>{
  e.preventDefault();
  const question=$('question').value.trim();
  if(!question)return;
  const clip={id:uid(),level:0,due:0,...editing,question,memo:$('memo').value.trim()};
  try {
    const clips=editing.id?state.clips.map(x=>x.id===editing.id?clip:x):[clip,...state.clips];
    commit({...state,clips});$('editor').close();notice('摘录已保存，可以进入复习。');
  }catch(err){alert(err.message);}
};
function download(name,body,type) {
  const a=node('a'),url=URL.createObjectURL(new Blob([body],{type}));
  a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
}
$('backup').onclick=()=>download('知枢研读备份.json',unreadable && revision ? revision : JSON.stringify(state),'application/json');
$('markdown').onclick=()=>download('知枢研读摘录.md','# 研读摘录\n\n'+state.clips.map(c=>
  '## '+c.question+'\n\n'+c.text.split('\n').map(t=>'> '+t).join('\n')+'\n\n来源　'+c.source+'\n\n'+c.memo).join('\n\n'),'text/markdown');
$('restore').onchange=async()=>{
  try{
    const f=$('restore').files[0];
    if(!f)return;
    if(f.size>12000000)throw Error('备份文件过大。');
    const data=validate(JSON.parse(await f.text()));
    if(confirm('将用备份中的 '+data.docs.length+' 份材料、'+data.clips.length+' 条摘录、'+data.topics.length+
      ' 个专题替换当前研读台（含现有 '+state.topics.length+' 个专题），继续吗？')) {
      commit(data,true);comparison.reset();notice('恢复完成。');
    }
  }catch(e){notice('无法恢复。'+e.message);}
  finally{$('restore').value='';}
};
// 原文卡片独立于前三名。把命中前后文分开存，复习和导出不会把邻句混入引文。
function citedPassage(c) {
  const p=node('p',undefined,'original');
  p.append(c.before, node('mark',c.text), c.after);
  return p;
}
function savedContext(clip) {
  const details=node('details');
  details.append(node('summary','查看摘录时的上下文'), citedPassage(clip));
  return details;
}
function originalCard(book, hits, rank, selected) {
  const card=node('section',undefined,'citation');
  let pos=0;
  function draw() {
    const h=hits[pos];
    const line='第 '+h.line+(h.end_line===h.line?'':'–'+h.end_line)+' 行';
    const source='《'+book+'》 · 随包 TXT '+line;
    const clip={source,text:h.quote,before:h.before,after:h.after};
    selected.set(book,clip);
    const title=node('div',undefined,'row');
    title.append(node('h3','《'+book+'》'),node('small',rank ? '模型第 '+rank+' 名':'未进模型前三'));
    const pager=node('div',undefined,'actions');
    pager.append(action('摘录并制卡',()=>edit(clip)),comparison.button(clip));
    if(hits.length>1) {
      const back=action('上一处',()=>{pos--;draw();});
      const next=action('下一处',()=>{pos++;draw();});
      back.disabled=pos===0;
      next.disabled=pos===hits.length-1;
      pager.append(back,node('small',(pos+1)+' / '+hits.length),next);
    }
    card.replaceChildren(title,node('small','随包 TXT '+line),citedPassage(clip),pager);
  }
  draw();
  return card;
}
function lengthStudy(rows) {
  const details=node('details',undefined,'lengths');
  details.append(node('summary','只记得几个字，排名有多可靠？'));
  const table=node('table');
  const head=table.createTHead().insertRow();
  for(const s of ['摘录','首选命中','前三命中','前三外仍有原句'])head.append(node('th',s));
  const body=table.createTBody();
  for(const r of rows) {
    const tr=body.insertRow();
    for(const s of [r.characters+' 字',r.top1,r.top3,r.source_outside_top3])tr.append(node('td',s));
  }
  details.append(node('p','同一批 '+rows[0].samples+' 个测试段分别取开头若干字。固定模型，每列按段计数。'),table,
    node('small','末列统计来源书未进前三、仍可在该书找到原句的段数。查找使用全书，结果不计入分类准确率。'));
  return details;
}
function showResult(data,text) {
  const box=$('candidates'), books=data.exact_books;
  const n=books.reduce((sum,b)=>sum+data.matches[b].length,0);
  const title=books.length?'在 '+books.length+' 本书中找到 '+n+' 处原文':'13 本书中未找到完整原句';
  const hint=books.length>1?'这句话见于多本书。可分别保存高亮引文，也可将每本书当前显示的一处加入同一专题。':
    n>1?'同一句出现了多次。逐处比较后，可保存高亮引文。':
    n?'高亮部分将随书名和行号一起保存。':'请核对用字或缩短引文。相似段落只能提供查找线索。';
  box.replaceChildren(node('h2',title),node('p',hint,'hint'));
  if(n) {
    const selected=new Map();
    const grid=node('div',undefined,'originals'+(books.length>1?' pair':''));
    for(const book of books) {
      const rank=data.candidates.findIndex(r=>r.book===book)+1;
      grid.append(originalCard(book,data.matches[book],rank,selected));
    }
    box.append(grid);
    if(books.length>1){
      const join=action('对读这 '+books.length+' 处引文 →',()=>comparison.compareOriginals([...selected.values()]));
      join.id='compare-originals';
      join.className='primary';
      join.title='每本书收录当前显示的一处引文，保留行号与上下文';
      box.append(join);
    }
  }
  box.append(node('h2','模型候选'),node('p',data.warning+'。分数只表示相对偏好。','hint'));
  for(const [i,r] of data.candidates.entries()) {
    const row=node('div',undefined,'prediction');
    const score=node('span',(r.score*100).toFixed(1)+'%','rank-score');
    score.style.setProperty('--ratio',r.score);
    row.append(node('strong',(i+1)+'　'+r.book),score);
    if(r.exact || !r.excerpt) {
      row.append(node('small',r.exact?'有完整原句':'未找到可比对的原句'));
    } else {
      const details=node('details');
      const source='《'+r.book+'》 · 随包 TXT 第 '+r.line+' 行 · 相似段落';
      details.append(node('summary','对照相似段落'),evidence({source,text:r.excerpt},text.slice(0,70)));
      row.append(details);
    }
    box.append(row);
  }
  if(data.difference)box.append(scoreDetails(data.difference));
  box.append(lengthStudy(data.length_study));
}
const presets=[
  ['同句多书','温故而知新'],
  ['跨行引文','关关雎鸠，在河之洲。窈窕淑女，君子好逑。'],
  ['同书多处','窈窕淑女'],
  ['现代文','机器学习用训练数据来预测新的结果。']
];
for(const [label,quote] of presets)$('examples').append(action(label,()=>{
  $('quote').value=quote;
  $('quote').oninput();
  $('classify').requestSubmit($('classify').querySelector('.primary'));
}));
let requestId=0;
$('quote').oninput=()=>{
  requestId++;
  $('candidates').replaceChildren();
  $('classify').querySelector('.primary').disabled=false;
};
$('classify').onsubmit=async e=>{
  e.preventDefault();
  const btn=$('classify').querySelector('.primary'),box=$('candidates');
  const id=++requestId;
  btn.disabled=true;box.textContent='正在本机核对原句，首次查询会训练模型…';
  try {
    const text=$('quote').value.trim();
    const res=await fetch('/api/study/identify',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});
    const data=await res.json();
    if(id!==requestId)return;
    if(!res.ok)throw Error(data.error);
    showResult(data,text);
  }catch(e){if(id===requestId)box.textContent=e.message;}
  finally{if(id===requestId)btn.disabled=false;}
};
const comparison=createComparison();
createExperiment();
try {
  revision=localStorage.getItem(key);
  if(revision)state=validate(JSON.parse(revision));
}catch {unreadable=true;notice('未能读取本地数据。请检查浏览器存储权限或恢复备份。');}
render();
const initialPage=Array.from(document.querySelectorAll('[data-view]')).find(b=>'#'+b.dataset.view===location.hash);
if(!unreadable && location.hash.startsWith('#lab?')){
  const phrase=new URLSearchParams(location.hash.slice(5)).get('q')?.slice(0,2000);
  tab('lab');
  if(phrase){
    $('quote').value=phrase;
    if(phrase.length>=4)$('classify').requestSubmit();
  }
}else if(!unreadable)tab(initialPage?.dataset.view||'find');
$('home').hidden=!integrated;
const selection=new URLSearchParams(location.search);
if(integrated && !unreadable && /^[1-9]\d{0,17}$/.test(selection.get('item')||'')){
  history.replaceState(null,'',location.pathname+location.hash);
  openComposer(selection);
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden && !$('review').hidden)review();});
