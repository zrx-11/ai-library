'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const T=require('../static/study_topics.js');
const {compareRank,containsPhrase,phraseMatcher}=require('../static/study_search.js');
const docs=[{id:'a'},{id:'b'},{id:'c'}];
const a={doc:'a',index:1,text:'独立同分布样本',source:'讲义 A · 第 1 段'};
const b={doc:'b',index:3,text:'重叠\n窗口',source:'讲义 B · 第 4 页 · 第 3 段'};
const c={doc:'c',index:1,text:'其他专题资料',source:'讲义 C'};
const start=()=>T.create('t','何时随机划分？',['a','b']);
const pair=()=>T.add(T.add(start(),a,'支持','条件'),b,'限制');

test('Continuous phrases beat dispersed term matches without losing partial results',()=>{
  const x={...a,text:'训练 训练 练样 样本 样本'};
  const y={...b,text:'这里讨论训练样本和划分方法。'.repeat(18)};
  assert.deepEqual(compareRank([x,y,c],'训练样本'),[y,x]);
  assert(!containsPhrase(x,'训练样本'));
  assert(containsPhrase({text:'ＡＩ 判别'},'ai'));
});

test('Cited-only export leaves unrelated annotations out and preserves serials',()=>{
  const t={...pair(),conclusion:'只引用一项〔2〕〔2〕'};
  const md=T.markdown(t,true);
  assert.match(md,/〔2〕 限制/);
  assert.doesNotMatch(md,/讲义 A|条件/);
  assert.throws(()=>T.markdown(pair(),true),/没有可导出的引文/);
});

test('An omitted Han character is a labelled candidate after exact matches, never inferred punctuation',()=>{
  const check=phraseMatcher('一日万里');
  const gap={text:'此马一日行万里。'},full={text:'一日万里'},partial={text:'一日，万里'};
  assert.deepEqual(check(gap),{kind:'gap',phrase:'一日行万里'});
  assert.equal(check(partial).kind,'partial');
  assert.equal(check({text:'一日行走万里'}).kind,'partial');
  assert.equal(phraseMatcher('一日里')(full).kind,'partial');
  assert.equal(phraseMatcher('1234')({text:'12354'}).kind,'partial');
  assert.deepEqual(compareRank([partial,gap,full],'一日万里'),[full,gap,partial]);
});

test('Only selected documents contribute to ranking. Missing and empty scopes are explicit',()=>{
  const out=T.groups(['b','a'],[a,b,c],'重叠',(rows,q)=>{
    assert.deepEqual(rows,[a,b]);
    return rows.filter(r=>r.text.includes(q));
  });
  assert.deepEqual([...out],[['b',[b]],['a',[]]]);
  assert.equal(T.groups([],[a,b,c],'').size,0);
});

test('The same quote in two books and in different locations keeps three addresses',()=>{
  const first={text:'温故而知新',source:'《中庸》 · 随包 TXT 第 59 行',before:'甲',after:'敦厚以崇礼'};
  const second={...first,source:'《论语》 · 随包 TXT 第 65 行',after:'可以为师矣'};
  const third={...first,before:'乙'};
  const t=[first,second,third].reduce((acc,row)=>T.add(acc,row),start());
  assert.equal(T.add(t,{...second,id:'card',memo:'复习私注'}),t);
  assert.equal(t.quotes.length,3);
  assert.doesNotMatch(T.markdown(t),/可以为师矣|敦厚以崇礼|复习私注/);
});

test('Removing a source does not erase quotes, repoint citations or widen the scope',()=>{
  const desk={topics:[pair()],docs,clips:[{id:'test'}]};
  const next=T.removeDoc(desk,'b');
  assert.deepEqual(next.topics[0].scope,['a']);
  assert.equal(next.topics[0].quotes[1].text,b.text);
  assert.deepEqual(next.clips,desk.clips);
  T.validate(next.topics,next.docs);
  assert.deepEqual(desk.topics[0].scope,['a','b']);
});

test('Numbers are never recycled after removal. Missing references block export',()=>{
  const draft={...pair(),conclusion:'可以〔1〕，也有例外〔2〕。',quotes:pair().quotes.slice(1)};
  const updated=T.add(draft,c);
  assert.deepEqual(updated.quotes.map(q=>q.no),[2,3]);
  assert.deepEqual(T.missing(updated),['〔1〕']);
  assert.throws(()=>T.markdown(updated),/〔1〕/);
  assert.match(T.markdown({...updated,conclusion:'例外〔2〕'}),/第 4 页 · 第 3 段/);
});

test('Export contains only the selected question, precise quotation and user annotations',()=>{
  const t=pair();
  const first={...t,conclusion:'我的判断〔1〕〔2〕'};
  const second=T.add(start(),c);
  const md=T.markdown(first);
  assert.match(md,/我的判断〔1〕〔2〕/);
  assert.match(md,/我的批注　条件/);
  assert.match(md,/> 重叠\n> 窗口/);
  assert.match(md,/〔2〕 限制/);
  assert.doesNotMatch(md,/讲义 C|其他专题资料/);
  assert.match(T.markdown(second),/待核对/);
});

test('Literal source text cannot turn into an embedded Markdown image or raw HTML',()=>{
  const t=T.add(T.create('t','题目 / "*?\\ <测试>'),{...a,text:'![图](example.jpg)\r\n<img src="test">\n# 标题'});
  const md=T.markdown(t);
  assert.doesNotMatch(md,/!\[图\]|^> <img|^> # 标题/m);
  assert.doesNotMatch(T.filename(t),/[<>:"/\\|?*]/);
});

test('Restore validates relationships, serials, source snapshots and nested types',()=>{
  const t=pair();
  T.validate(JSON.parse(JSON.stringify([t])),docs);
  for(const patch of [{id:null},{next:2},{scope:['c','c']},{scope:['x']},{title:' '},
    {quotes:[null]},{quotes:[t.quotes[0],{...t.quotes[1],no:1}]},
    {quotes:[t.quotes[0],{...t.quotes[0],no:2}]},{conclusion:32}])
    assert.throws(()=>T.validate([{...t,...patch}],docs),/格式错误/);
  for(const patch of [{no:0},{text:''},{role:'捏造'},{before:'甲'},{index:-1},{note:null}])
    assert.throws(()=>T.validate([{...t,quotes:[{...t.quotes[0],...patch}]}],docs));
  assert.throws(()=>T.validate([t,t],docs));
});
