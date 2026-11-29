import {document} from './team-domain.mjs';

const shortText={type:'string'};
export const anchorSchema={type:'array',items:{type:'object',properties:{sourceId:shortText,quote:shortText},required:['sourceId','quote'],additionalProperties:false}};
export function locatePassage(original,quote){
 if(typeof quote!=='string'||quote.trim().length<6||quote.length>240)return null;
 const pages=original.pages?.length?original.pages:[original.text];
 const content=page=>typeof page==='string'?page:page?.text;
 const number=(page,index)=>Number.isInteger(page?.page)?page.page:index+1;
 for(const [index,page] of pages.entries()){
  const text=content(page);
  if(typeof text!=='string')continue;
  const at=text.indexOf(quote);
  if(at>=0){
   const offset=Math.max(0,at-100);
   return {page:original.pages?.length?number(page,index):null,offset,excerpt:text.slice(offset,at+quote.length+100)};
  }
  // PDF extraction stores pages separately; join only actual adjacent pages with one newline.
  const next=pages[index+1],following=content(next);
  if(!original.pages||typeof following!=='string'||number(next,index+1)!==number(page,index)+1||!quote.includes('\n'))continue;
  const start=Math.max(0,text.length-quote.length-100);
  const joined=text.slice(start)+'\n'+following.slice(0,quote.length+100);
  const found=joined.indexOf(quote),boundary=text.length-start;
  if(found>=0&&found<boundary&&found+quote.length>boundary+1){
   const lo=Math.max(0,found-100);
   return {page:number(page,index),endPage:number(next,index+1),offset:start+lo,excerpt:joined.slice(lo,found+quote.length+100)};
  }
 }
 return null;
}

// Only cite a passage after re-opening the selected immutable original.
export async function verifyHandoff(db,anchors,refs,readSource){
 const passages=[],seen=new Set();
 for(const a of (Array.isArray(anchors)?anchors:[]).slice(0,12)){
  if(typeof a?.sourceId!=='string')continue;
  const source=document(db,refs.get(a.sourceId)||a.sourceId);
  if(source?.kind!=='source'||!source.body.directory||!source.body.sha256)continue;
  const key=source.id+'|'+a.quote;
  if(seen.has(key))continue;
  try{
   const hit=locatePassage(await readSource(source.body.directory,source.body.id),a.quote);
   if(hit){seen.add(key);passages.push({documentId:source.id,url:source.body.url,sha256:source.body.sha256,...hit});}
  }catch{/* A missing archive cannot support a quotation. The evidence gap stays open. */}
 }
 return passages;
}

export function evidenceGuide(db,context){
 const ids=new Set(),passages=new Map();
 function visit(value){
  if(!value||typeof value!=='object')return;
  if(Array.isArray(value)){for(const item of value)visit(item);return;}
  for(const ref of Array.isArray(value.evidenceIds)?value.evidenceIds:[])if(typeof ref==='string')ids.add(ref);
  // Only accept handoffs from an archived role output, never an arbitrary input object.
  if(value.kind==='role_output'&&value.id){
   const saved=document(db,value.id);
   if(saved?.kind==='role_output')for(const p of saved.body.verifiedPassages||[])passages.set(p.documentId+'|'+p.offset+'|'+p.page,p);
  }
  for(const [key,child] of Object.entries(value)){
   if(!['snapshot','evidenceIds','verifiedPassages','schema','sources','sourceIndex'].includes(key))visit(child);
  }
 }
 visit(context);
 const get=db.db.prepare("SELECT kind,json_extract(body,'$.url') url,json_extract(body,'$.retrievedAt') retrievedAt,json_extract(body,'$.kind') format FROM team_documents WHERE id=? AND kind IN ('source','calculation')");
 const sources=[];
 for(const id of ids){const item=get.get(id);if(item)sources.push({id,...item});if(sources.length===60)break;}
 return {sources,passages:[...passages.values()].slice(0,24)};
}

// team_read paginates a JSON serialization; a copied PDF line break is escaped on the wire.
export function readContainsExcerpt(reads,id,excerpt){
 if(!excerpt?.trim())return false;
 const encoded=JSON.stringify(excerpt).slice(1,-1);
 const pages=reads.filter(r=>r.documentId===id&&typeof r.text==='string').sort((a,b)=>(a.offset||0)-(b.offset||0));
 let start=0,text='';
 for(const page of pages){
  const offset=page.offset||0,overlap=start+text.length-offset;
  if(!text||overlap<0){start=offset;text=page.text;}
  else if(overlap<page.text.length)text+=page.text.slice(overlap);
  if(text.includes(encoded)||text.includes(excerpt))return true;
 }
 return false;
}

export class ReadPageCache {
 constructor(limit=160){this.limit=limit;this.pages=new Map();}
 async read(args,independent,load){
  const key=JSON.stringify([independent,args.id,args.sourceId||'',Number(args.offset)||0]);
  if(this.pages.has(key)){const value=this.pages.get(key);this.pages.delete(key);this.pages.set(key,value);return {value:structuredClone(value),reused:true};}
  const value=await load();
  // Memoize only the bounded, authorized page returned by team_read.
  if(typeof value?.text==='string'&&value.documentId===args.id){
   this.pages.set(key,structuredClone(value));
   if(this.pages.size>this.limit)this.pages.delete(this.pages.keys().next().value);
  }
  return {value,reused:false};
 }
}

export function priorRiskPages(db,runId,prior){
 const taskId=prior?.body.authorTaskId,task=taskId&&db.get('team_task',taskId);
 if(task?.role!=='risk'||task.runId!==runId||task.status!=='completed')return [];
 const rows=db.db.prepare(`SELECT DISTINCT original.id AS documentId, original.digest AS documentDigest,
    COALESCE(json_extract(tool.body,'$.result.offset'),0) AS offset,
    length(json_extract(tool.body,'$.result.text')) AS characters,
    json_extract(tool.body,'$.result.total') AS totalCharacters
   FROM team_events event JOIN team_documents tool ON tool.id=json_extract(event.body,'$.documentId')
   JOIN team_documents original ON original.id=json_extract(tool.body,'$.result.documentId')
   WHERE event.run_id=? AND event.task_id=? AND event.kind='tool_completed'
    AND tool.kind='tool_result' AND json_extract(tool.body,'$.name')='team_read'
    AND original.kind IN ('source','calculation') AND length(json_extract(tool.body,'$.result.text'))>0
   ORDER BY original.id,offset LIMIT 300`).all(runId,taskId);
 return rows;
}
