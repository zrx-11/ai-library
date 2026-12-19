'use strict';
// 专题与卡片互不依赖。这里的纯函数同时用于浏览器和 Node 回归测试。
const StudyTopics = (() => {
  const roles = ['待核对','支持','限制','反例'];
  const identifier = id => typeof id==='string' && /^[a-zA-Z0-9_-]{1,80}$/.test(id);
  const positive = n => Number.isSafeInteger(n) && n>0;
  const content = s => typeof s==='string' && !!s.trim();
  const bounded = (s,n) => typeof s==='string' && s.length<=n;
  const unique = xs => new Set(xs).size===xs.length;

  function create(id,title,scope=[]) {
    return {id,title,scope,quotes:[],next:1,conclusion:''};
  }
  function identity(row) {
    // 相同句子可以出自不同书，同一书里也可以出现多次。
    return JSON.stringify([row.doc,row.index,row.source,row.text,row.before,row.after]);
  }
  function find(topic,row) {
    const key=identity(row);
    return topic.quotes.find(q=>identity(q)===key);
  }
  function add(topic,row,role=roles[0],note='') {
    if(find(topic,row))return topic;
    const {doc,index,source,text,before,after}=row;
    const quote={no:topic.next,source,text,role,note};
    if(doc)Object.assign(quote,{doc,index});
    if(before!==undefined)Object.assign(quote,{before,after});
    return {...topic,next:topic.next+1,quotes:[...topic.quotes,quote]};
  }
  function validQuote(q) {
    return q && positive(q.no) && content(q.text) && content(q.source) &&
      roles.includes(q.role) && bounded(q.note,1500) &&
      ((q.doc===undefined && q.index===undefined) || (identifier(q.doc) && positive(q.index))) &&
      ((q.before===undefined && q.after===undefined) ||
       (typeof q.before==='string' && typeof q.after==='string'));
  }
  function validate(topics,docs) {
    const ids=new Set(docs.map(d=>d.id));
    // 移除材料会清理检索范围，但引文保留独立快照，允许 doc 已经不存在。
    if(!Array.isArray(topics) || !topics.every(t=>
      t && identifier(t.id) && content(t.title) && bounded(t.title,160) &&
      bounded(t.conclusion,6000) && Array.isArray(t.scope) && unique(t.scope) &&
      t.scope.every(id=>ids.has(id)) && Array.isArray(t.quotes) && positive(t.next) &&
      t.quotes.every(q=>validQuote(q) && q.no<t.next) &&
      unique(t.quotes.map(q=>q.no)) && unique(t.quotes.map(identity))) ||
      !unique(topics.map(t=>t.id))) {
      throw Error('专题或引文格式错误，请检查备份。');
    }
    return topics;
  }
  function removeDoc(desk,id) {
    return {...desk,docs:desk.docs.filter(d=>d.id!==id),
      topics:desk.topics.map(t=>({...t,scope:t.scope.filter(x=>x!==id)}))};
  }
  // 先限定语料，再排相关性。各份材料独立翻阅，零命中也保留一列。
  function groups(scope,rows,query,rank) {
    const result=new Map(scope.map(id=>[id,[]]));
    const selected=rows.filter(r=>result.has(r.doc));
    for(const row of query ? rank(selected,query) : selected)result.get(row.doc).push(row);
    return result;
  }
  const mark = no => '〔'+no+'〕';
  function missing(topic) {
    const available=new Set(topic.quotes.map(q=>mark(q.no)));
    return [...new Set(topic.conclusion.match(/〔[0-9]+〕/g)||[])].filter(m=>!available.has(m));
  }
  function cited(topic) {
    const used=new Set(topic.conclusion.match(/〔[0-9]+〕/g)||[]);
    return topic.quotes.filter(q=>used.has(mark(q.no)));
  }

  // 将材料中的图片、链接和 HTML 当作普通文字，保留引文分行。
  function plain(s) {
    return s.replace(/\r\n?/g,'\n').replace(/([\\[\]*_~<>|&])/g,'\\$1')
      .replaceAll(String.fromCharCode(96),'\\'+String.fromCharCode(96))
      .replace(/^(\s*)(#{1,6}|[-+=]|\d+[.)])(?=\s|$)/gm,(_,space,token)=>
        space+token.slice(0,-1)+'\\'+token.slice(-1));
  }
  function markdown(topic,onlyCited=false) {
    const lost=missing(topic);
    if(lost.length)throw Error('结论中的 '+lost.join('、')+' 没有对应引文，请先修改结论。');
    const quotes=onlyCited?cited(topic):topic.quotes;
    if(!quotes.length)throw Error('没有可导出的引文。');
    const out=['# '+plain(topic.title.replace(/[\r\n]+/g,' ')),'## 我的结论',
      plain(topic.conclusion)||'（尚未填写）','## 引文与出处'];
    for(const q of quotes) {
      out.push('### '+mark(q.no)+' '+q.role,
        '出处　'+plain(q.source.replace(/[\r\n]+/g,' ')),
        plain(q.text).split('\n').map(line=>'> '+line).join('\n'));
      if(q.note)out.push('我的批注　'+plain(q.note));
    }
    return out.join('\n\n')+'\n';
  }
  function filename(topic) {
    const title=topic.title.replace(/[<>:"/\\|?*\u0000-\u001f]/g,' ').trim();
    return '知枢对读-'+Array.from(title).slice(0,52).join('')+'.md';
  }
  return {roles,create,find,add,validate,removeDoc,groups,mark,missing,cited,markdown,filename};
})();
if(typeof module!=='undefined' && module.exports)module.exports=StudyTopics;
