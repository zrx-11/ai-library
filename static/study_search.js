'use strict';
function segment(d) {
  const rows=[];
  for (const page of d.pages) {
    for (const para of page.text.replace(/\r\n?/g,'\n').split(/\n\s*\n+/)) {
      const chars=Array.from(para.trim());
      for (let pos=0;pos<chars.length;) {
        let end=Math.min(chars.length,pos+360);
        if (end<chars.length) {
          for(let j=end;j>pos+180;j--) if ('。！？；\n'.includes(chars[j-1])) {end=j;break;}
        }
        const index=rows.length+1;
        const source=d.title+(page.page ? ' · 第 '+page.page+' 页' : '')+' · 第 '+index+' 段';
        rows.push({doc:d.id,index,source,page:page.page,iid:d.iid,text:chars.slice(pos,end).join('')});
        pos=end;
      }
    }
  }
  return rows;
}
const normalize = text=>text.normalize('NFKC').toLowerCase();
function tokens(q) {
  const terms=new Set();
  for(const t of normalize(q).match(/[\p{Script=Han}]+|[a-z0-9]+/gu)||[]) {
    if(/^[a-z0-9]/.test(t)){terms.add(t);continue;}
    const chars=Array.from(t);
    if(chars.length<=2)terms.add(t);
    else for(let i=1;i<chars.length;i++)terms.add(chars[i-1]+chars[i]);
  }
  return [...terms];
}
// BM25 仅用当前范围的段落计算文档频率。没有词项匹配时返回空结果。
function rank(rows,q) {
  const terms=tokens(q);
  if(!terms.length)return [];
  const freq=terms.map(()=>0);
  const data=rows.map(row=>{
    const s=normalize(row.text);
    const tf=terms.map((term,i)=>{
      let n=0,at=0;
      while((at=s.indexOf(term,at))>=0){n++;at+=term.length;}
      if(n)freq[i]++;
      return n;
    });
    return {row,tf,len:s.length};
  });
  const avg=data.reduce((n,r)=>n+r.len,0)/data.length || 1;
  const idf=freq.map(n=>Math.log(1+(rows.length-n+.5)/(n+.5)));
  for(const r of data) {
    const k=1.2*(.25+.75*r.len/avg);
    r.score=r.tf.reduce((n,t,i)=>n+idf[i]*(2.2*t)/(k+t),0);
  }
  return data.filter(r=>r.score>0).sort((a,b)=>b.score-a.score).map(r=>r.row);
}

// 连续命中优先，组内仍按 BM25 排序。部分匹配保留，供用户进一步核查。
function containsPhrase(row,query) {
  return normalize(row.text).includes(normalize(query));
}
function phraseFirst(rows,query) {
  const hit=[],partial=[];
  for(const row of rows)(containsPhrase(row,query)?hit:partial).push(row);
  return hit.concat(partial);
}
// 只给连续的短汉语查询补一次内缺字。拆分点两侧至少各有一字，不跨标点。
// 四字以上即使漏一字仍有原双字词项，可直接对 BM25 候选重排。
function phraseMatcher(query) {
  const term=normalize(query),chars=Array.from(term);
  let gap;
  if(/^\p{Script=Han}{4,24}$/u.test(term)) {
    const variants=[];
    for(let i=1;i<chars.length;i++) {
      variants.push(chars.slice(0,i).join('')+'\\p{Script=Han}'+chars.slice(i).join(''));
    }
    gap=new RegExp(variants.join('|'),'u');
  }
  return row=>{
    const text=normalize(row.text);
    if(term && text.includes(term))return {kind:'full',phrase:term};
    const hit=gap?.exec(text);
    if(hit)return {kind:'gap',phrase:hit[0]};
    return {kind:'partial',phrase:''};
  };
}
function compareRank(rows,query) {
  const match=phraseMatcher(query);
  const bins={full:[],gap:[],partial:[]};
  for(const row of rank(rows,query))bins[match(row).kind].push(row);
  return [...bins.full,...bins.gap,...bins.partial];
}
if(typeof module!=='undefined' && module.exports)
  module.exports={segment,normalize,rank,containsPhrase,phraseFirst,phraseMatcher,compareRank};
