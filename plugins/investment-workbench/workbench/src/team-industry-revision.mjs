import {document} from './team-domain.mjs';
import {assert} from './core.mjs';
const str={type:'string'},strs={type:'array',items:str};
const obj=properties=>({type:'object',properties,required:Object.keys(properties),additionalProperties:false});
export const revisionSchema=obj({baseReportId:str,fullRewrite:{type:'boolean'},reason:str,textEdits:{type:'array',items:obj({path:str,text:str})},citationEdits:{type:'array',items:obj({path:str,evidenceIds:strs})}});

export function reviseIndustryBody(base,patch,allowed){
 assert(base?.id&&base.id===patch.baseReportId,'修订所据的报告版本不符');
 assert(!patch.fullRewrite&&patch.textEdits.length+patch.citationEdits.length>0,'本次需要完整修订');
 const result=structuredClone(base.body),seen=new Set();
 const edit=(path,value,citations)=>{
  const parts=path.split('/');assert(parts.shift()==='','行业修订路径须从根开始');
  // Accept pointers relative to the financial body or to the enclosing immutable document.
  if(parts[0]==='body'&&parts.length>1)parts.shift();
  const canonical=parts.join('/');assert(allowed.has(parts[0])&&!seen.has(canonical),'行业修订字段或重复路径无效');seen.add(canonical);
  const last=parts.pop();
  let target=result;
  for(const key of parts){assert(target&&typeof target==='object'&&Object.hasOwn(target,key),'行业修订路径不存在');target=target[key];}
  assert(target&&typeof target==='object'&&Object.hasOwn(target,last),'行业修订字段不存在');
  if(citations)assert(last==='evidenceIds'&&Array.isArray(target[last])&&Array.isArray(value),'引文修订路径无效');
  else assert(!['key','code','kind','name','date','status','maturity','asOf','coverageFrom','coverageTo'].includes(last)&&typeof target[last]==='string'&&typeof value==='string'&&value.trim()&&!parts.includes('evidenceIds'),'正文修订路径无效');
  target[last]=value;
 };
 for(const e of patch.textEdits)edit(e.path,e.text,false);
 for(const e of patch.citationEdits)edit(e.path,e.evidenceIds,true);
 return result;
}

// The industry reviewer receives the same dated conditions that the account report published.
export function composeHoldingConditions(report,action,disciplineId,brief){
 if(!action?.id||!action.body?.action||!Array.isArray(action.body.actionGaps))return report;
 const previous=report.body.holdingConditions;
 const conditions={sourceId:action.id,disciplineId:disciplineId||null,action:action.body.action,
  basis:action.body.basis,actionGaps:structuredClone(action.body.actionGaps),nearest:brief?.nearest||null};
 const lines=['','', '### 本轮行业复审前已发布的持仓条件','',conditions.action,'',conditions.basis];
 for(const g of conditions.actionGaps)lines.push('','- '+[g.code,g.question,g.deadline,g.consequence].filter(Boolean).join(' '));
 const appendix=lines.join('\n');
 if(previous?.sourceId===action.id&&previous.disciplineId===conditions.disciplineId&&report.body.body.endsWith(appendix))return report;
 const text=previous?.appendix&&report.body.body.endsWith(previous.appendix)?report.body.body.slice(0,-previous.appendix.length):report.body.body;
 return {...report,body:{...report.body,body:text+appendix,holdingConditions:{...conditions,appendix}}};
}

// A complete patch is immutable. Reuse it only for the same rejected draft and the same supplements.
export function completedIndustryPatch(db,runId,baseId,challengeId,supplements){
 const candidates=db.db.prepare(`SELECT output.id,output.body,raw.body AS rawBody
   FROM records task JOIN team_documents output ON output.id=json_extract(task.data,'$.outputId')
   JOIN team_documents raw ON raw.id=json_extract(output.body,'$.rawDocumentId')
   WHERE task.kind='team_task' AND json_extract(task.data,'$.runId')=? AND json_extract(task.data,'$.type')='industry_revision'
   AND json_extract(task.data,'$.status')='completed' AND json_extract(output.body,'$.baseReportId')=? ORDER BY output.rowid DESC`).all(runId,baseId);
 for(const row of candidates){
  const input=document(db,JSON.parse(row.rawBody).inputDocumentId);
  const ctx=input?.body.context;
  if(ctx?.baseReport?.id!==baseId||ctx.challenge?.id!==challengeId)continue;
  if(JSON.stringify((ctx.supplements||[]).map(d=>d.id))!==JSON.stringify(supplements.map(d=>d.id)))continue;
  return document(db,row.id);
 }
 return null;
}
