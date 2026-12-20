'use strict';
// 本页的搜索词、各份材料正在读的段落只在当前页面有效。
function createComparison() {
  const T=StudyTopics;
  let selected='', pane='matched', query='', positions=new Map();
  const current=()=>state.topics.find(t=>t.id===selected);
  const material=id=>state.docs.find(d=>d.id===id);
  const title='随机划分数据一定可靠吗？';
  const example=[
    ['讲义 A · 独立样本','当样本独立、来自相同分布，目标是估计同分布新样本的表现时，可以随机划分训练集和测试集。\n\n若各类别数量相差很大，可考虑分层抽样，并报告各类的评估结果。'],
    ['讲义 B · 同源段落','若一篇文章切成多个重叠窗口，逐窗随机划分会让相似内容同时出现在训练集和测试集中，导致测得的成绩偏高。\n\n要估计模型在新文章上的表现，可先按原文分组，再在各组内切窗。']
  ];
  function select(topic,view,term='') {
    selected=topic?.id||'';
    pane=view || (topic?.quotes.length?'collected':'matched');
    query=term;
    $('topic-query').value=query;
    positions.clear();
    render();
  }
  function withTopic(t) {
    return {...state,topics:state.topics.some(o=>o.id===t.id) ?
      state.topics.map(o=>o.id===t.id?t:o) : [t,...state.topics]};
  }
  function dialog(id,save) {
    const box=$(id),error=box.querySelector('.form-error');
    error.textContent='';
    box.querySelector('form').onsubmit=e=>{
      e.preventDefault();
      try {save();box.close();}
      catch(err){error.textContent=err.message;}
    };
    box.showModal();
  }
  function checkTitle(input,id) {
    const text=$(input).value.trim();
    if(!text)throw Error('请填写研究问题。');
    if(state.topics.some(t=>t.title===text && t.id!==id))throw Error('已有同名专题，请换个问题或选择已有专题。');
    return text;
  }
  function configure(existing) {
    $('topic-label').textContent=existing?'编辑专题与选材':'新建专题';
    $('topic-title').value=existing?.title||'';
    const options=$('topic-options');
    options.replaceChildren();
    if(!state.docs.length)options.append(node('small','还没有材料。可先保存问题，再添加材料。'));
    const order=existing ? [...existing.scope.map(material),...state.docs.filter(d=>!existing.scope.includes(d.id))] : state.docs;
    for(const d of order) {
      const option=node('label'),input=node('input');
      input.type='checkbox';
      input.value=d.id;
      input.checked=existing?existing.scope.includes(d.id):d.id===$('scope').value;
      option.append(input,node('span',d.title));options.append(option);
    }
    dialog('topic-dialog',()=>{
      const name=checkTitle('topic-title',existing?.id);
      const scope=[...options.querySelectorAll(':checked')].map(el=>el.value);
      const t=existing ? {...existing,title:name,scope} : T.create(uid(),name,scope);
      commit(withTopic(t));
      select(t,'matched',existing?query:'');
      notice();
    });
  }
  function demo() {
    const docs=state.docs.slice();
    const scope=example.map(([title,text])=>{
      let d=docs.find(x=>x.title===title && x.pages.length===1 && x.pages[0].text===text && x.pages[0].page===0);
      if(!d){d={id:uid(),title,pages:[{page:0,text}]};docs.push(d);}
      return d.id;
    });
    const prior=state.topics.find(t=>t.example===true && t.scope.length===scope.length &&
      scope.every(id=>t.scope.includes(id)));
    const t=prior||{...T.create(uid(),title,scope),example:true};
    for(let n=2;!prior && state.topics.some(o=>o.title===t.title);n++)t.title=title+'（示例 '+n+'）';
    if(!prior && !apply({...withTopic(t),docs}))return;
    select(t,'matched','随机划分');tab('compare');
  }

  // 只收录每本书此刻展示的一处，复用已有专题时保留其批注、结论与原始编号。
  function compareOriginals(rows) {
    const prior=state.topics.find(t=>rows.every(row=>T.find(t,row)));
    if(!prior){
      const phrase=Array.from(rows[0].text.replace(/\s+/g,'')).slice(0,24).join('');
      const name='「'+phrase+'」在不同书中怎样使用？';
      let t=T.create(uid(),name);
      for(let n=2;state.topics.some(o=>o.title===t.title);n++)t.title=name+'（'+n+'）';
      for(const row of rows)t=T.add(t,row);
      if(!apply(withTopic(t)))return;
      select(t,'collected');
    }else select(prior,'collected');
    tab('compare');
    notice(prior?'已打开含这些出处的专题。':'已保留 '+rows.length+' 处引文。展开上下文，比较前后句，再写结论。');
  }

  function collect(row,editing=false,scoped=false) {
    const dst=$('collect-target');
    const fixed=editing||scoped;
    dst.replaceChildren(...state.topics.map(t=>new Option(t.title,t.id)),new Option('＋ 新建专题',''));
    dst.value=selected;
    $('destination').hidden=fixed;
    $('collect-hint').hidden=fixed;
    $('collect-label').textContent=editing?'编辑引文批注':'加入专题';
    $('new-title').value='';
    $('quote-note').value=editing?row.note:'';
    $('quote-role').value=editing?row.role:T.roles[0];
    $('collect-source').textContent=row.source+'\n'+row.text;
    dst.onchange=()=>{
      $('fresh-title').hidden=!!dst.value;
      $('new-title').required=!dst.value;
    };
    dst.onchange();
    dialog('collect-dialog',()=>{
      let t=state.topics.find(o=>o.id===dst.value);
      if(!t)t=T.create(uid(),checkTitle('new-title'),material(row.doc)?[row.doc]:[]);
      const role=$('quote-role').value,note=$('quote-note').value.trim();
      if(editing)t={...t,quotes:t.quotes.map(q=>q.no===row.no?{...q,role,note}:q)};
      else {
        const old=T.find(t,row);
        if(old)throw Error('该段已经收入专题，编号为 '+T.mark(old.no)+'。可在「引文与结论」编辑。');
        t=T.add(t,row,role,note);
      }
      commit(withTopic(t));
      if(!fixed) {
        select(t,'collected');
        notice('已加入「'+t.title+'」。');
        $('message').append(action('查看专题',()=>tab('compare')));
      } else notice();
    });
  }
  function displayGroup(topic,doc,rows,match) {
    const card=node('section',undefined,'comparison-card');
    const id=doc.id;
    function draw() {
      const i=Math.min(positions.get(id)||0,Math.max(0,rows.length-1)),r=rows[i];
      const heading=node('div',undefined,'row');
      heading.append(node('h3',doc.title),node('small',r?(i+1)+' / '+rows.length:'0 段'));
      card.replaceChildren(heading);
      if(!r) {
        card.append(node('p','没有匹配段落。可换用原文中的词，或清空检索词逐段阅读。','hint'));
        return;
      }
      const hit=match(r);
      const kind=!query?'':hit.kind==='full'?' · 连续匹配':
        hit.kind==='gap'?' · 原文中间多一字，请核对':' · 仅部分词项匹配';
      const passage=highlight(r.text,query);
      if(hit.phrase && r.text.includes(hit.phrase)) {
        passage.replaceChildren();
        r.text.split(hit.phrase).forEach((piece,i)=>{
          if(i)passage.append(node('mark',hit.phrase));
          passage.append(piece);
        });
      }
      card.append(node('small',(r.page?'第 '+r.page+' 页 · ':'')+'第 '+r.index+' 段'+kind),passage);
      const actions=node('div',undefined,'actions'),old=T.find(topic,r);
      const save=action(old?'已收 '+T.mark(old.no):'收作引文',()=>collect(r,false,true));
      save.disabled=!!old;
      save.className='primary';
      actions.append(save,action('看上下文',()=>context(r)));
      if(rows.length>1) {
        const prev=action('上段',()=>{positions.set(id,i-1);draw();});
        const next=action('下段',()=>{positions.set(id,i+1);draw();});
        prev.disabled=i===0;next.disabled=i===rows.length-1;
        actions.append(prev,next);
      }
      card.append(actions);
    }
    draw();return card;
  }
  function grid(box,count) {
    box.replaceChildren();
    box.classList.toggle('pair',count>1);
  }
  function matches(t) {
    const groups=T.groups(t.scope,passages,query,compareRank);
    const match=phraseMatcher(query);
    const hits=[...groups.values()].filter(rows=>rows.length).length;
    const full=query?[...groups.values()].filter(rows=>rows.length && containsPhrase(rows[0],query)).length:0;
    $('coverage').textContent=groups.size ?
      (query?'「'+query+'」命中 '+hits+' / '+groups.size+' 份材料，连续匹配 '+full+' 份':'逐段阅读 · '+groups.size+' 份材料') :
      '尚未选材。勾选要对照的材料，或从古文、摘录直接加入引文。';
    const box=$('group-results');
    grid(box,groups.size);
    for(const [id,rows] of groups)box.append(displayGroup(t,material(id),rows,match));
  }

  function quoteCard(topic,q) {
    const card=node('section',undefined,'comparison-card');
    card.id='reference-'+q.no;
    card.tabIndex=-1;
    const heading=node('div',undefined,'row');
    heading.append(node('h3','引文 '+T.mark(q.no)),node('span',q.role,'role'));
    card.append(heading,node('small',q.source),node('blockquote',q.text));
    if(q.note)card.append(node('p',q.note,'annotation'));
    if(q.before!==undefined)card.append(savedContext(q));
    const actions=node('div',undefined,'actions');
    if(q.doc) {
      if(material(q.doc))actions.append(action('看上下文',()=>context(q)));
      else card.append(node('small','材料已移除，保留摘录时的原文。'));
    }
    actions.append(action('编辑批注',()=>collect(q,true)),action('移出专题',()=>{
      const used=topic.conclusion.includes(T.mark(q.no));
      if(confirm('移出引文 '+T.mark(q.no)+'？'+(used?'结论引用了这条原文，需修改结论才能导出。':'')))
        apply(withTopic({...topic,quotes:topic.quotes.filter(x=>x.no!==q.no)}));
    }));
    card.append(actions);
    return card;
  }
  function collected(t) {
    const text=$('answer-text'),used=T.cited(t);
    text.replaceChildren();
    if(!t.conclusion)text.textContent='对照下方引文，写下你的判断和适用条件。';
    for(const part of t.conclusion.split(/(〔[0-9]+〕)/)) {
      const ref=used.find(q=>T.mark(q.no)===part);
      if(!ref){text.append(part);continue;}
      const jump=action(part,()=>{
        const card=$('reference-'+ref.no);
        card.focus({preventScroll:true});
        card.scrollIntoView({block:'center'});
      });
      jump.title=ref.source;
      jump.setAttribute('aria-label','查看引文 '+part+' '+ref.source);
      text.append(jump);
    }
    $('write').textContent=t.conclusion?'编辑结论':'写结论';
    const missing=T.missing(t),pending=t.quotes.filter(q=>q.role===T.roles[0]).length;
    const status=missing.length?'缺少引文 '+missing.join('、')+'。请修改结论后再导出。':
      pending?pending+' 条引文待核对，导出时会保留标记。':
      t.quotes.length?'导出包含本专题的全部引文和批注。':'先从检索结果、古文或摘录收集引文。';
    $('audit').textContent=status;
    $('audit').classList.toggle('form-error',!!missing.length);
    $('quote-count').textContent=t.quotes.length+' 条引文';
    $('topic-markdown').disabled=!t.quotes.length || missing.length>0;
    $('cited-markdown').hidden=!used.length || used.length===t.quotes.length || !!missing.length;
    $('cited-markdown').textContent='仅导出已引用的 '+used.length+' 条';
    const box=$('topic-quotes');
    grid(box,t.quotes.length);
    for(const q of t.quotes)box.append(quoteCard(t,q));
  }
  function write(t) {
    const field=$('conclusion'),list=$('insert-refs');
    field.value=t.conclusion;
    $('answer-topic').textContent=t.title;
    list.replaceChildren();
    for(const q of t.quotes) {
      const btn=action('插入 '+T.mark(q.no)+' '+q.role+' · '+q.source,()=>{
        const mark=T.mark(q.no);
        if(field.value.length-field.selectionEnd+field.selectionStart+mark.length>field.maxLength) {
          $('answer-form').querySelector('.form-error').textContent='结论最多 6000 字。';
          return;
        }
        field.setRangeText(mark,field.selectionStart,field.selectionEnd,'end');
        field.focus();
      });
      btn.append(node('small',q.text));
      list.append(btn);
    }
    dialog('answer-dialog',()=>{
      const next={...t,conclusion:field.value.trim()},lost=T.missing(next);
      if(lost.length)throw Error('找不到 '+lost.join('、')+'，请改用下方的引文编号。');
      commit(withTopic(next));
    });
    field.focus();
    field.setSelectionRange(field.value.length,field.value.length);
  }
  function render() {
    $('desk-start').hidden=state.topics.length>0 || !!state.docs.length;
    if(!current() && state.topics.length)return select(state.topics[0]);
    const t=current();
    $('empty-topic').hidden=!!t;
    $('topic-body').hidden=!t;
    if(!t || $('compare').hidden)return;
    const menu=$('topic-select');
    menu.replaceChildren(...state.topics.map(o=>new Option(o.title,o.id)));
    menu.value=t.id;
    menu.hidden=state.topics.length===1;
    $('topic-heading').textContent=t.title;
    $('show-quotes').textContent='引文与结论 · '+t.quotes.length;
    for(const [part,button] of [['matched','show-matches'],['collected','show-quotes']]) {
      $(part).hidden=pane!==part;
      $(button).setAttribute('aria-pressed',part===pane);
    }
    if(pane==='matched')matches(t);
    else collected(t);
  }
  for(const role of T.roles)$('quote-role').add(new Option(role,role));
  $('try-topic').onclick=$('case').onclick=demo;
  $('new-topic').onclick=()=>configure();
  $('edit-topic').onclick=$('choose-docs').onclick=()=>configure(current());
  $('topic-select').onchange=e=>{select(state.topics.find(t=>t.id===e.target.value));notice();};
  $('delete-topic').onclick=()=>{
    const t=current();
    if(confirm('删除专题「'+t.title+'」及其 '+t.quotes.length+' 条引文和结论？原材料与复习卡保留。') &&
       apply({...state,topics:state.topics.filter(o=>o.id!==t.id)}))select(state.topics[0]);
  };
  $('show-matches').onclick=()=>{pane='matched';render();};
  $('show-quotes').onclick=()=>{pane='collected';render();};
  $('compare-search').onsubmit=e=>{
    e.preventDefault();
    query=$('topic-query').value.trim();positions.clear();matches(current());
  };
  $('topic-query').oninput=()=>{if(!$('topic-query').value)$('compare-search').requestSubmit();};
  $('write').onclick=()=>write(current());
  $('topic-markdown').onclick=()=>{
    const t=current();
    download(T.filename(t),T.markdown(t),'text/markdown;charset=utf-8');
  };
  $('cited-markdown').onclick=()=>{
    const t=current();
    download(T.filename(t).replace(/\.md$/,'-已引用.md'),T.markdown(t,true),'text/markdown;charset=utf-8');
  };
  return {render,compareOriginals,reset:()=>select(state.topics[0]),button:row=>action('加入专题',()=>collect(row))};
}
