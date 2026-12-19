'use strict';
// 正负号对应两个书名，关闭动画或复制文本也能读懂。
function scoreDetails(difference,open=false){
  const {first,other,gap,terms,rest}=difference;
  const panel=node('details',undefined,'score-detail');
  panel.open=open;
  panel.append(node('summary','哪些字词让《'+first+'》排在《'+other+'》前面？'));
  const info=node('p','两书的原始得分相差 '+gap.toFixed(4)+'。正值偏向《'+first+'》，负值偏向《'+other+'》。');
  const grid=node('div',undefined,'term-grid');
  const max=Math.max(...terms.map(t=>Math.abs(t.value)),.00000001);
  const signed=x=>(x>0?'+':'')+x.toFixed(4);
  for(const [title,positive] of [[first,true],[other,false]]){
    const column=node('div');
    column.append(node('strong','偏向《'+title+'》'));
    const entries=terms.filter(item=>positive?item.value>0:item.value<0);
    if(!entries.length)column.append(node('small','无对应项'));
    for(const item of entries){
      const line=node('div'),bar=node('i');
      bar.setAttribute('aria-hidden','true');
      bar.style.setProperty('--ratio',Math.abs(item.value)/max);
      line.append(node('b',item.term),bar,node('span',signed(item.value)));
      column.append(line);
    }
    grid.append(column);
  }
  panel.append(info,grid,node('small','每侧最多列 3 项，其余项合计 '+signed(rest)+'。每项等于该字词的 TF-IDF 值乘以两书的权重差。分差按 softmax 之前的得分计算，只解释这次排序。'));
  return panel;
}

// 实验结果只保存在当前页面。切换面板和字数均复用同一轮数据。
function createExperiment() {
  let data, size, filtered=[], position=0;
  const run=$('run-experiment'), status=$('run-status');
  const modelName='单字＋双字';
  const percent=f=>(100*f).toFixed(2)+'%';
  const nav=Array.from(document.querySelectorAll('[data-pane]'));
  const mark=(b,selected)=>b.setAttribute('aria-pressed',String(selected));
  function pane(name,move=false) {
    nav.forEach(b=>{
      const active=b.dataset.pane===name;
      $(b.dataset.pane).hidden=!active;
      mark(b,active);
      if(active && move)b.focus();
    });
  }
  nav.forEach(b=>b.onclick=()=>pane(b.dataset.pane));
  function clue(q){
    tab('lab');
    $('quote').value=q;
    $('quote').oninput();
    $('quote').focus();
    $('classify').requestSubmit();
  }
  $('try-shared').onclick=()=>clue('温故而知新');
  $('open-experiment').onclick=()=>{tab('experiment');run.focus();};
  $('try-experiment').onclick=()=>{tab('experiment');run.focus();if(!data)run.click();};
  $('check-case').onclick=()=>{if(filtered[position])clue(filtered[position].query);};
  $('export-run').onclick=()=>download('古文辨源实验.json',JSON.stringify(data,null,2),'application/json');

  function meter(value) {
    const track=node('div',undefined,'exp-track'), bar=node('i');
    track.setAttribute('aria-hidden','true');
    bar.style.setProperty('--ratio',value);
    track.append(bar);
    return track;
  }
  function drawCurve(losses) {
    const svg=tag=>document.createElementNS('http://www.w3.org/2000/svg',tag);
    const graph=svg('svg'), dots=[], line=svg('polyline'), input=$('epoch');
    graph.setAttribute('viewBox','0 0 278 106');
    graph.setAttribute('role','img');
    graph.setAttribute('aria-label','训练损失逐轮为 '+losses.join('、'));
    const max=Math.ceil(Math.max(...losses,0.001));
    const points=losses.map((loss,i)=>[29+i*232/Math.max(1,losses.length-1),80-72*loss/max]);
    function axis(x,y,label,anchor='middle'){
      const t=svg('text');
      t.setAttribute('x',x);t.setAttribute('y',y);t.setAttribute('text-anchor',anchor);
      t.textContent=label;graph.append(t);
    }
    for(const [y,tick] of [[8,max],[44,max/2],[80,0]]){
      const guide=svg('path');
      guide.setAttribute('d','M29 '+y+'h232');
      graph.append(guide);
      axis(20,y+4,tick,'end');
    }
    line.setAttribute('pathLength','1');
    line.setAttribute('points',points.map(p=>p.join(',')).join(' '));
    graph.append(line);
    points.forEach(([x,y],i)=>{
      const dot=svg('circle'), title=svg('title');
      if(i===0 || i===losses.length-1 || (i+1)%4===0)axis(x,100,i===losses.length-1?(i+1)+' 轮':i+1);
      title.textContent='第 '+(i+1)+' 轮 · '+losses[i];
      dot.append(title);
      dot.setAttribute('cx',x);dot.setAttribute('cy',y);dot.setAttribute('r','3');
      dots.push(dot);graph.append(dot);
    });
    input.max=losses.length;input.value=losses.length;
    input.oninput=()=>{
      const index=Number(input.value)-1;
      dots.forEach((dot,i)=>dot.classList.toggle('selected',index===i));
      $('round').textContent=index+1;
      $('loss').textContent=losses[index].toFixed(4);
      input.setAttribute('aria-valuetext','第 '+(index+1)+' 轮，平均交叉熵 '+losses[index]);
    };
    graph.onclick=e=>{
      const x=new DOMPoint(e.clientX,e.clientY).matrixTransform(graph.getScreenCTM().inverse()).x;
      input.value=Math.round(1+(x-29)*(losses.length-1)/232);
      input.oninput();
    };
    $('loss-chart').replaceChildren(graph);input.oninput();
  }
  function methods() {
    const {record:r,unigram,paired:p}=data, {metrics:m,parameters:a}=r;
    const summary=$('exp-summary');
    summary.replaceChildren();
    for(const [title,value] of [['训练段',r.train_size],['测试段',r.test_size],['主模型特征数',r.features.toLocaleString('zh-CN')],['48 字首选准确率',percent(m.logistic.accuracy)]]) {
      const item=node('div');item.append(node('small',title),node('strong',value));summary.append(item);
    }
    const table=node('table'), head=table.createTHead().insertRow();
    ['方法','首选命中','前三','宏 F1'].forEach(s=>head.append(node('th',s)));
    const body=table.createTBody();
    for(const [name,result] of [['多数类',m.majority],['TF-IDF 质心',m.centroid],['只用单字',unigram.metrics],[modelName,m.logistic]]){
      const row=body.insertRow(), amount=node('td',result.correct+' / '+r.test_size);
      amount.append(meter(result.correct/r.test_size));
      row.append(node('th',name),amount,node('td',result.top3_correct),node('td',result.macro_f1.toFixed(4)));
    }
    $('methods').replaceChildren(table);
    $('method-caption').textContent='同一批 '+a.window+' 字测试段。后两行均为逻辑回归，前三按命中段数计。';
    drawCurve(r.online_loss);
    const delta=p.gained-p.lost;
    $('paired-text').textContent='两次都对 '+p.both+' 段，都错 '+p.neither+' 段。加入双字后，首选命中'+
      (delta===0?'数不变。':(delta>0?'净增 ':'净减 ')+Math.abs(delta)+' 段。');
    $('paired-actions').replaceChildren(
      action('由错变对　'+p.gained+' 段 →',()=>inspect('gained',a.window)),
      action('由对变错　'+p.lost+' 段 →',()=>inspect('lost',a.window)));
    $('method-notes').replaceChildren(
      node('p','清除题头、括号校注、非汉字与书名。每书按顺序切成不重叠的 '+a.window+' 字段，以 80% 为界隔开一段，前取至多 '+a.train_cap+' 段、后取至多 '+a.test_cap+' 段，训练优先去重。'),
      node('p','仅用训练段建 TF-IDF 词表，至少出现于 '+a.min_df+' 段。单字 '+unigram.features+' 维，加入相邻双字后 '+r.features+' 维。用 softmax 做 '+r.labels.length+' 分类，种子 '+a.seed+'，初始学习率 '+a.learning_rate+'，随机梯度下降 '+a.epochs+' 轮。'),
      node('p','宏 F1 对各书等权平均。下表按来源书统计单字加双字的首选表现。点击书名可以逐段核对。'));
    const classes=node('table'), titles=classes.createTHead().insertRow();
    ['来源书','训练段','首选 / 测试段','最常误判为'].forEach(s=>titles.append(node('th',s)));
    const rows=classes.createTBody();
    m.logistic.confusion_matrix.forEach((row,i)=>{
      const book=r.labels[i], errors=row.map((x,j)=>j===i?0:x), high=Math.max(...errors);
      const mistakes=r.labels.filter((_,j)=>errors[j]===high);
      const miss=high ? mistakes.join('、')+'（'+(mistakes.length>1?'各 ':'')+high+' 段）':'—';
      const th=node('th');th.append(action(book,()=>inspect('all',a.window,book)));
      rows.insertRow().append(th,node('td',r.train_per_book[book]),node('td',row[i]+' / '+r.test_per_book[book]),node('td',miss));
    });
    $('class-rows').replaceChildren(classes);
  }

  // 同一组控件保留焦点，柱长由真实计数改变，不补帧伪造测量。
  function drawLength() {
    const r=data.record.length_study.find(row=>row.characters===size);
    const bars=$('length-bars');
    const fields=[['首选正确',r.top1],['前三命中',r.top3],['来源书有原句',r.source_found]];
    if(!bars.childElementCount)for(const [label] of fields){
      const row=node('div',undefined,'length-measure');
      row.append(node('span',label),meter(0),node('strong'),node('small'));bars.append(row);
    }
    fields.forEach(([,n],i)=>{
      const row=bars.children[i];
      row.querySelector('i').style.setProperty('--ratio',n/r.samples);
      row.querySelector('strong').textContent=n+' / '+r.samples;
      row.querySelector('small').textContent=percent(n/r.samples);
    });
    $('length-story').textContent='只看前 '+size+' 字时，有 '+(r.samples-r.top3)+' 段的来源书排在前三之外，其中 '+r.source_outside_top3+' 段仍能在来源书里找到原句。';
    $('inspect-misses').disabled=!r.source_outside_top3;
  }
  const filters={
    all:['全部测试段',()=>true],
    outside:['前三漏掉，原书可查',c=>!c.top.includes(c.truth)&&c.found],
    wrong:['首选错误',c=>c.top[0]!==c.truth],
    missing:['来源书无连续原句',c=>!c.found],
    gained:['由错变对',c=>c.single!==c.truth&&c.top[0]===c.truth],
    lost:['由对变错',c=>c.single===c.truth&&c.top[0]!==c.truth]
  };
  function drawCase(){
    const c=filtered[position], box=$('case-panel');
    $('prev-case').disabled=position<=0;
    $('next-case').disabled=position+1>=filtered.length;
    $('case-position').textContent=(c?position+1:0)+' / '+filtered.length;
    $('check-case').disabled=!c;
    $('case-insight').replaceChildren();
    box.replaceChildren();
    if(!c){box.append(node('p','这个范围内没有符合条件的片段。可以切换来源书或筛选条件。'));return;}
    const full=data.cases.find(x=>x.number===c.number&&x.size===data.record.parameters.window);
    const excerpt=node('blockquote');
    excerpt.append(node('mark',c.query),node('span',full.query.slice(c.query.length)));
    box.append(node('small','测试段 '+String(c.number).padStart(3,'0')+'　·　高亮为本次输入的 '+size+' 字'),excerpt);
    const list=node('dl');
    const row=(label,text)=>list.append(node('dt',label),node('dd',text));
    row('来源书','《'+c.truth+'》');
    if(c.single)row('只用单字','首选《'+c.single+'》');
    row(modelName,c.top.length?c.top.map(t=>'《'+t+'》').join(' › '):'无有效特征');
    row('原文检索',c.found?'在来源书内找到连续原句':'来源书未找到连续原句，可缩短摘录再核对');
    box.append(list);
    if(c.difference)$('case-insight').append(scoreDetails(c.difference,true));
  }
  function filterCases(number){
    const book=$('case-book').value, filter=$('case-filter').value;
    filtered=data.cases.filter(c=>c.size===size&&(!book||book===c.truth)&&filters[filter][1](c));
    position=Math.max(0,filtered.findIndex(c=>c.number===number));
    drawCase();
  }
  function selectSize(n,filter='all',number){
    size=n;
    for(const b of document.querySelectorAll('.size-switch button'))mark(b,Number(b.dataset.size)===size);
    const choices=Object.entries(filters).filter(([id])=>size===data.record.parameters.window||!['gained','lost'].includes(id));
    $('case-filter').replaceChildren(...choices.map(([id,[label]])=>new Option(label,id)));
    $('case-filter').value=choices.some(([id])=>id===filter)?filter:'all';
    drawLength();filterCases(number);
  }
  function inspect(filter,n,book=''){
    $('case-book').value=book;
    selectSize(n,filter);
    pane('errors',true);
  }
  function draw(){
    methods();
    const r=data.record;
    $('case-book').replaceChildren(new Option('全部来源书',''),...r.labels.map(b=>new Option(b,b)));
    for(const id of ['length-options','case-options']){
      const box=$(id);
      box.replaceChildren();
      for(const {characters:n} of r.length_study){
        const b=action(n+' 字',()=>{
          if(size===n)return;
          // 对照某一窗时切到全部，保证编号不因排名变化而跳走。
          const current=id==='case-options'?filtered[position]?.number:undefined;
          selectSize(n,'all',current);
        });
        b.dataset.size=n;box.append(b);
      }
    }
    selectSize(r.parameters.window);
    pane('performance');
    $('verified').textContent=data.verified===true?'✓ 主实验与随包记录一致':data.verified===false?'主实验与随包记录不同，请核对数据和参数':'未能读取随包记录，请检查 metrics.json';
    $('verified').classList.toggle('warn',data.verified!==true);
  }
  $('inspect-misses').onclick=()=>inspect('outside',size);
  $('prev-case').onclick=()=>{if(position>0){position--;drawCase();}};
  $('next-case').onclick=()=>{if(position+1<filtered.length){position++;drawCase();}};
  $('case-filter').onchange=$('case-book').onchange=()=>filterCases();
  run.onclick=async()=>{
    if(run.disabled)return;
    run.disabled=true;
    run.querySelector('span').textContent='运行中';
    $('exp-output').setAttribute('aria-busy','true');
    status.className='computing';
    status.textContent='正在本机训练并核对留出段。可先使用其他研读工具。';
    $('exp-intro').hidden=true;
    $('exp-output').hidden=true;
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),90000);
    try{
      const response=await fetch('/api/study/experiment',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',signal:controller.signal});
      const result=await response.json();
      if(!response.ok){status.textContent=result.error||'实验请求失败，请重试。';return;}
      if(!result.record?.metrics?.logistic || !result.cases?.length || !result.unigram?.metrics || !result.paired){
        throw Error('实验记录不完整');
      }
      const previous=data;
      try{data=result;draw();}
      catch(error){data=previous;if(data)draw();throw error;}
      status.textContent='';
    }catch(e){
      status.textContent=e.name==='AbortError'?'本次等待超时，请稍后再试。':'未能读取实验结果，请检查本地服务并重试。';
    }finally{
      clearTimeout(timeout);
      status.className='';
      if(data && status.textContent)status.textContent+=' 下方保留上次结果。';
      $('exp-intro').hidden=!!data;
      $('exp-output').hidden=!data;
      $('exp-output').removeAttribute('aria-busy');
      run.disabled=false;
      run.querySelector('span').textContent=data?'重新训练':'开始实验';
    }
  };
}
