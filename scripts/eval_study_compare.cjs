'use strict';
// 固定三份材料、三个展示位的短语查找实验。直接导入浏览器使用的切段与检索实现。
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {segment,normalize,rank,containsPhrase,phraseFirst,compareRank}=require('../static/study_search.js');
const {groups}=require('../static/study_topics.js');
const folder=path.resolve(__dirname,'../classics/books');
const books=fs.readdirSync(folder).filter(s=>s.endsWith('.txt')).sort();
const rowsByBook=new Map(),terms=new Map();
for(const name of books) {
  const text=fs.readFileSync(path.join(folder,name),'utf8').replace(/^\uFEFF/,'')
    .replace(/\r\n?/g,'\n').split('\n').filter(line=>!/^\s*[#○〔]/.test(line)).join('\n').slice(0,500000);
  const rows=segment({id:name,title:name,pages:[{page:0,text}]});
  rowsByBook.set(name,rows);
  const seen=new Set();
  for(const row of rows)for(const word of normalize(row.text).match(/[\u4e00-\u9fff]{5,}/g)||[])
    for(let i=0;i+5<=word.length;i++)seen.add(word.slice(i,i+5));
  for(const term of seen) {
    if(!terms.has(term))terms.set(term,[]);
    terms.get(term).push(name);
  }
}
const queries=[...terms].filter(([,titles])=>titles.length===2).map(([q])=>q).sort();
assert.ok(queries.length>0 && books.length>=3);
const methods=['flat','grouped','phrase','groupedPhrase','compare'];
const empty=()=>Object.fromEntries(methods.map(m=>[m,{covered:0,both:0,shown:0}]));
const results=empty(),omitted=empty(),secondOmitted=empty();
let shortenedAlsoPresent=0;
const examples=[];
function evaluate(rows,scope,q,original,totals) {
  const firsts=ranker=>[...groups(scope,rows,q,ranker).values()].map(rs=>rs[0]).filter(Boolean);
  const sorted=rank(rows,q);
  const outputs={
    flat:sorted.slice(0,3),
    grouped:firsts(()=>sorted),
    phrase:phraseFirst(sorted,q).slice(0,3),
    groupedPhrase:firsts(()=>phraseFirst(sorted,q)),
    compare:firsts(compareRank)
  };
  const scores={};
  for(const [name,shown] of Object.entries(outputs)) {
    const n=new Set(shown.filter(r=>containsPhrase(r,original)).map(r=>r.doc)).size;
    totals[name].shown+=shown.length;
    totals[name].covered+=n;
    if(n===2)totals[name].both++;
    scores[name]=n;
  }
  return {scores,flat:outputs.flat.map(r=>r.source)};
}
for(const [i,q] of queries.entries()) {
  const [a,b]=terms.get(q);
  const others=books.filter(x=>x!==a && x!==b);
  const scope=[a,b,others[i%others.length]].sort();
  const rows=scope.flatMap(id=>rowsByBook.get(id));
  const {scores,flat}=evaluate(rows,scope,q,q,results);
  // 保持真值为原五字串，只在检索时漏掉正中的一个字。
  const short=q.slice(0,2)+q.slice(3);
  if(rows.some(r=>containsPhrase(r,short)))shortenedAlsoPresent++;
  const noisy=evaluate(rows,scope,short,q,omitted);
  const second=evaluate(rows,scope,q[0]+q.slice(2),q,secondOmitted);
  if(process.argv.includes('--cases'))console.log(JSON.stringify({q,scope,scores,short,noisy:noisy.scores,second:second.scores}));
  if(examples.length<3 && scores.flat<2 && scores.groupedPhrase===2)
    examples.push({q,scope,scores,flat});
}
const summary={books:books.length,queries:queries.length,targets:2*queries.length,
  results,omitted,secondOmitted,shortenedAlsoPresent,examples};
console.log(JSON.stringify(summary,null,2));
