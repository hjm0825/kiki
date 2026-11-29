// Search archived original text, not just the six-row catalogue preview.
export async function searchResearchDocuments({sources,read,query,offset=0,limit=8,signal}){
 if(typeof query!=='string'||!query.trim()||query.length>200)throw Error('请填写1至200字的检索词');
 if(!Number.isInteger(offset)||offset<0||!Number.isInteger(limit)||limit<1)throw Error('检索分页无效');
 const terms=query.toLowerCase().trim().split(/\s+/),hits=[];
 for(const source of sources){signal?.throwIfAborted();let doc;try{doc=await read(source.id);}catch{continue;}
  const sections=doc.pages?.map(p=>({page:p.page,text:p.text}))||[{page:null,text:doc.text||JSON.stringify(doc.tables||[])}];
  const combined=sections.map(p=>p.text||'').join('\n').toLowerCase();
  if(!terms.every(t=>(source.url||'').toLowerCase().includes(t)||combined.includes(t)))continue;
  let excerpts=[];
  for(const section of sections){const text=section.text||'',lower=text.toLowerCase();for(const term of terms){const at=lower.indexOf(term);if(at>=0){excerpts.push({page:section.page,offset:Math.max(0,at-180),text:text.slice(Math.max(0,at-180),at+500)});break;}}if(excerpts.length===2)break;}
  hits.push({id:source.id,url:source.url,kind:source.kind,retrievedAt:source.retrievedAt,excerpts});
 }
 const count=Math.min(limit,8);return {query,total:hits.length,offset,nextOffset:offset+count<hits.length?offset+count:null,hits:hits.slice(offset,offset+count),note:'全文命中片段；需读取相关原页核对完整语境，检索不到不等于没有该事实。'};
}
