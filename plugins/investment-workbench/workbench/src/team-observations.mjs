import {readMeetingCalendars,retainMeetingNodes} from './team-meeting-calendar.mjs';
import {factSnapshot} from './team-context.mjs';
import {evidenceLinks} from './team-source-links.mjs';
import {id,hash,now,today,assert} from './core.mjs';
import {document,saveDocument,recordEvent} from './team-domain.mjs';
const s={type:'string'},ss={type:'array',items:s},obj=p=>({type:'object',properties:p,required:Object.keys(p),additionalProperties:false});
export const observationSchema=obj({key:s,entity:s,title:s,thesis:s,why:s,condition:s,nextDate:s,nextEvent:s,evidenceIds:ss});
const checkSchema=obj({conclusion:s,checks:{type:'array',items:obj({id:s,status:{type:'string',enum:['waiting','unchanged','unavailable','supported','refuted','closed']},finding:s,reason:s,nextDate:s,nextEvent:s,condition:s,evidenceIds:ss})}});
// Identifiers in an observation draft come from the exact input of this capture.
// Keep the long document IDs in the saved input and evidence ledger, and let the
// writer select the corresponding numbers alongside the cited passages.
export function prepareObservationCapture(context, hasDocument) {
 const numbers=new Map(),missing=new Set();
 function numberFor(id) {
  if(typeof id!=='string'||!id||missing.has(id))return null;
  if(numbers.has(id))return numbers.get(id);
  if(!hasDocument(id)){missing.add(id);return null;}
  const number=numbers.size+1;
  numbers.set(id,number);
  return number;
 }
 function annotate(value) {
  if(!value||typeof value!=='object')return value;
  if(Array.isArray(value))return value.map(annotate);
  const result={};
  for(const [key,child] of Object.entries(value)){
   if(key==='id'||key.endsWith('Id'))numberFor(child);
   if(key.endsWith('Ids')&&Array.isArray(child))child.forEach(numberFor);
   result[key]=annotate(child);
  }
  if(Array.isArray(value.evidenceIds))result.evidenceRefs=value.evidenceIds.map(numberFor).filter(n=>n!==null);
  return result;
 }
 const input=annotate(context);
 const ids=[...numbers.keys()];
 const reportIds=context.reports.map(r=>r.id);
 assert(reportIds.length&&reportIds.every(id=>numbers.has(id)),'观察来源报告须已归档');
 const {evidenceIds,...fields}=observationSchema.properties;
 const item=obj({...fields,evidenceRefs:{type:'array',items:{type:'integer',minimum:1,maximum:ids.length}},
  sourceReportId:{type:'string',enum:reportIds},conditionChangeReason:s});
 return {context:{...input,captureEvidence:ids},schema:obj({items:{type:'array',items:item}})};
}

export function bindObservationCapture(output,context) {
 const ids=context.captureEvidence,reports=new Set(context.reports.map(r=>r.id));
 assert(Array.isArray(output.items)&&Array.isArray(ids),'观察归档缺少清单');
 return {...output,items:output.items.map(({evidenceRefs,...item})=>{
  assert(reports.has(item.sourceReportId),'观察来源报告不在实际交付中');
  assert(!Object.hasOwn(item,'evidenceIds')&&Array.isArray(evidenceRefs)&&
   evidenceRefs.every(n=>Number.isSafeInteger(n)&&n>=1&&n<=ids.length),'归档观察须选择当次目录中的证据序号');
  return {...item,evidenceIds:evidenceRefs.map(n=>ids[n-1])};
 })};
}
const dateOK=v=>v===''||/^\d{4}-\d{2}-\d{2}$/.test(v)&&!Number.isNaN(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
const normalized=v=>String(v).normalize('NFKC').toLowerCase().replace(/[\s，。；、：:,.!?！？_-]+/g,'');
const evidenceOK=(db,refs,required=false)=>assert(Array.isArray(refs)&&(!required||refs.length)&&refs.every(x=>document(db,x)),'观察证据未归档');
// A check may cite its own record while comparing the current ledger to its prior finding.
// Only the immutable prior check supplied to this role can represent that historical statement.
export function bindObservationHistory(checks,inputs,snapshotId,lookup){
 const changes=[];
 for(const [index,c] of (checks||[]).entries()){
  const refs=c.evidenceIds||[];
  if(!['unavailable','waiting'].includes(c.status)||!refs.includes(c.id)||!snapshotId||!refs.includes(snapshotId))continue;
  const priorId=inputs?.find(i=>i.id===c.id)?.lastCheckId;
  const doc=priorId&&lookup(priorId);
  if(doc?.kind!=='observation_check'||doc.entity!==c.id)continue;
  c.evidenceIds=refs.map((r,i)=>{
   if(r!==c.id)return r;
   changes.push({index,position:i,observationId:c.id,documentId:doc.id});return doc.id;
  });
 }
 return changes;
}
export function observationOverview(db){const items=db.list('team_observation').map(i=>({...i,sources:evidenceLinks(db,i.evidenceIds),history:db.db.prepare("SELECT body FROM team_documents WHERE entity=? AND kind IN ('observation_check','observation_condition_change') ORDER BY rowid DESC LIMIT 10").all(i.id).map(r=>JSON.parse(r.body))})).sort((a,b)=>(a.nextDate||'9999').localeCompare(b.nextDate||'9999')||b.updatedAt.localeCompare(a.updatedAt));return {open:items.filter(i=>i.status!=='closed'),closed:items.filter(i=>i.status==='closed'),lastReview:db.list('team_observation_review').at(-1)||null};}
export function addObservation(db,input,{runId,reportId}){
 assert(document(db,reportId),'观察必须关联原报告');for(const k of ['key','entity','title','thesis','why','condition'])assert(input[k]?.trim(),'观察缺少'+k);assert(dateOK(input.nextDate)&&!!(input.nextDate||input.nextEvent?.trim()),'观察须有有效下次日期或事件');evidenceOK(db,input.evidenceIds);
 const key=hash([normalized(input.entity),normalized(input.key)]);const existing=db.list('team_observation').find(i=>i.key===key||normalized(i.entity)===normalized(input.entity)&&normalized(i.title)===normalized(input.title));
 if(existing){const linkKey=hash([existing.id,reportId]);if(!db.get('team_observation_link',linkKey)){const linked=saveDocument(db,'observation_link',existing.id,{runId,reportId});db.put('team_observation_link',{id:linkKey,documentId:linked.id});}return existing;}
 const item={...input,id:id(),key,sourceKey:input.key,reportId,runId,status:'waiting',created:now(),updatedAt:now(),lastCheckedAt:null,finding:'等待首次核查',reason:'',original:{thesis:input.thesis,condition:input.condition,nextDate:input.nextDate,nextEvent:input.nextEvent}};
 const origin=saveDocument(db,'observation_origin',item.id,item);item.originId=origin.id;db.put('team_observation',item);recordEvent(db,runId,null,'observation_created',{id:item.id,reportId});return item;
}
export function reviseObservationCondition(db,old,input,{runId,reportId}){
 assert(old&&old.status!=='closed'&&input.conditionChangeReason?.trim(),'修订观察条件须保留具体原因，结案事项另行重开');assert(document(db,reportId),'条件修订须关联实际报告');assert(input.condition?.trim()&&dateOK(input.nextDate)&&(input.nextDate||input.nextEvent?.trim()),'修订后须保留验证条件和下一节点');evidenceOK(db,input.evidenceIds,true);
 if(old.condition===input.condition&&old.nextDate===input.nextDate&&old.nextEvent===input.nextEvent)return old;
 const changedAt=now();const ev=saveDocument(db,'observation_condition_change',old.id,{event:'condition_change',runId,reportId,previousCondition:old.condition,condition:input.condition,previousNextDate:old.nextDate,previousNextEvent:old.nextEvent,nextDate:input.nextDate,nextEvent:input.nextEvent,reason:input.conditionChangeReason,evidenceIds:input.evidenceIds,changedAt,status:'waiting',finding:'验证条件已修订，等待按新口径核查'});
 const next={...old,condition:input.condition,nextDate:input.nextDate,nextEvent:input.nextEvent,status:'waiting',finding:'验证条件已修订，等待按新口径核查',reason:input.conditionChangeReason,evidenceIds:input.evidenceIds,lastConditionChangeId:ev.id,lastCheckDate:null,updatedAt:changedAt};db.put('team_observation',next);recordEvent(db,runId,null,'observation_condition_changed',{id:old.id,documentId:ev.id,reportId});return next;
}
export function updateObservation(db,change,{runId,reviewId,asOf=today()}){
 const old=db.get('team_observation',change.id);assert(old&&old.status!=='closed','观察不存在或已经结案，重开须另行记录');assert(['waiting','unchanged','unavailable','supported','refuted','closed'].includes(change.status),'观察状态无效');assert(change.finding?.trim()&&change.reason?.trim(),'观察核查须说明发现和理由');assert(dateOK(change.nextDate),'下次日期无效');
 evidenceOK(db,change.evidenceIds,['unchanged','supported','refuted','closed'].includes(change.status));
 assert(change.status==='closed'||change.nextDate||change.nextEvent?.trim(),'未结案观察须保留下次节点');assert(change.status!=='closed'||!['waiting','unavailable'].includes(change.reason),'不能把等待或来源失败当结案理由');
 const event=saveDocument(db,'observation_check',old.id,{...change,runId,reviewId,asOf,previousStatus:old.status,previousCondition:old.condition,checkedAt:now()});
 const item={...old,status:change.status,finding:change.finding,reason:change.reason,nextDate:change.nextDate,nextEvent:change.nextEvent,...(change.meetingNodes?{meetingNodes:change.meetingNodes}:{}),condition:change.condition?.trim()||old.condition,evidenceIds:change.evidenceIds,lastCheckedAt:now(),lastCheckDate:asOf,lastReviewId:reviewId,lastCheckId:event.id,updatedAt:now(),closedAt:change.status==='closed'?now():null};db.put('team_observation',item);recordEvent(db,runId,null,'observation_checked',{id:item.id,status:item.status,documentId:event.id});return item;
}
export function reopenObservation(db,{id:observationId,reason,userText,conversationId,messageId}){const old=db.get('team_observation',observationId);assert(old&&reason?.trim()&&userText?.trim()&&conversationId&&messageId,'重开须保留理由与实际对话');const key=hash([conversationId,messageId,observationId]);if(db.get('team_observation_reopen',key))return old;assert(old.status==='closed','仅能重开已结案观察');return db.atomic(()=>{const ev=saveDocument(db,'observation_reopened',old.id,{reason,userText,conversationId,messageId});const next={...old,status:'waiting',closedAt:null,finding:'已重开：'+reason,updatedAt:now(),lastCheckDate:null};db.put('team_observation',next);db.put('team_observation_reopen',{id:key,documentId:ev.id});return next;});}
export function relevantObservations(db,run){const asOf=run.snapshot.businessDate||today(),targets=[...(run.targets||[]),...(run.instruments||[]).map(x=>x.code)];const open=db.list('team_observation').filter(i=>i.status!=='closed').sort((a,b)=>(a.nextDate||'9999').localeCompare(b.nextDate||'9999'));
 if(run.workflowVersion>=6 && (run.intent||run.requestedIntent)==='holding_check'){
  const codes=new Set([...(run.snapshot.positions||[]).map(p=>p.code),...targets,...(run.snapshot.currentPlan?.lines||[]).map(l=>l.code)]);
  return open.filter(i=>(i.lastCheckDate!==asOf||run.forceRefresh) && (run.forceRefresh || i.status==='refuted' ||
   (i.nextDate && i.nextDate<=asOf) || [...codes].some(code=>code && i.entity.includes(code)) ||
   (!i.nextDate && i.nextEvent)));
 }
 return open.filter(i=>(!i.nextDate||i.nextDate<=asOf||targets.some(t=>i.entity.includes(t))||['holding_check','market_review','industry_watch','portfolio','review'].includes(run.intent||run.requestedIntent))&&(i.lastCheckDate!==asOf||run.forceRefresh));}
function scopedChecks(ids) {
 const row=checkSchema.properties.checks.items;
 return obj({conclusion:s,checks:{type:'array',items:obj({...row.properties,id:{type:'string',enum:ids}})}});
}
function priorObservationDraft(db,run,inputs,asOf){
 const task=db.list('team_task').findLast(t=>t.runId===run.id&&t.type==='observation_review'&&t.status==='completed'&&t.outputId);
 if(!task)return null;
 const draft=document(db,task.outputId);
 const raw=draft?.body.rawDocumentId&&document(db,draft.body.rawDocumentId);
 const context=raw?.body.inputDocumentId&&document(db,raw.body.inputDocumentId)?.body.context;
 if(!Array.isArray(context?.observations)||context.asOf!==asOf||hash(context.observations)!==hash(inputs))return null;
 if(hash(context.snapshot||{})!==hash(factSnapshot(run.snapshot)))return null;
 return draft;
}
export async function reviewObservations(runtime,run,signal){
 const db=runtime.db,saved=db.get('team_observation_review',run.id);if(saved)return saved;
 const items=relevantObservations(db,run);if(!items.length)return null;
 const asOf=run.snapshot.businessDate||today(),ids=items.map(i=>i.id);
 const inputs=items.map(({id,entity,title,thesis,why,condition,nextDate,nextEvent,status,finding,reason,lastCheckDate,lastCheckId,originId,evidenceIds})=>({id,entity,title,thesis,why,condition,nextDate,nextEvent,status,finding,reason,lastCheckDate,lastCheckId,originId,evidenceIds}));
 recordEvent(db,run.id,null,'observation_scope',{selectedIds:ids,openCount:db.list('team_observation').filter(i=>i.status!=='closed').length,asOf});
 const calendars=await readMeetingCalendars(runtime,run,items,asOf,signal);
 const context={request:run.message,asOf,observations:inputs,snapshot:run.snapshot,...(calendars.length?{issuerCalendars:calendars.map(c=>c.body),calendarInstruction:'对照发行人会议原件核对日期和议案，将相关节点保留到相应持仓观察。会议只是表决节点；获批、实施和实际派付分别核实。目录不全时标明未覆盖。'}:{})};
 let output=priorObservationDraft(db,run,inputs,asOf)||await runtime.call(run,{id:id(),type:'observation_review',role:'researcher',goal:'核查本次清单。先用既有依据与新披露核对变化，未到节点注明等待；重点持仓出现反证、到期或点名才深入。旧核查可用lastCheckId和originId查阅。使用来源原件及实际披露日期。不得要求用户替你找公开数据。状态waiting=尚未到披露节点；unchanged=已查当前来源但没有新的可用事实；unavailable=来源获取失败或覆盖未知；supported/refuted=新增事实支持/推翻原观点（不自动结案）；closed仅问题已有答案或不再相关，有具体证据和理由。未知不当无变化；日期过期不自动结案。原观点不可改写；condition仅在确需改变验证条件时填写并解释理由，否则保持原条件。每项必须回应，nextDate或nextEvent保留具体核查时点、待核对象和提前触发的情形。已经列在condition和why中的暂停、卖出和款项处置结果不用在nextEvent中重述。'},{schema:scopedChecks(ids),context,signal,web:true});
 const checks=output.body.checks;
 const retained=checks.filter(c=>ids.includes(c.id)&&checks.filter(other=>other.id===c.id).length===1);
 if(retained.length!==items.length||checks.length!==items.length){
  assert(run.workflowVersion>=6,'观察核查遗漏或扩展对象');
  const missing=ids.filter(ref=>!retained.some(c=>c.id===ref));
  let patch=null;
  if(missing.length){
   patch=await runtime.call(run,{id:id(),type:'observation_scope_repair',role:'researcher',goal:'仅复核列出的缺失观察。原稿中未匹配行只作线索，根据原问题和已归档证据核实；不能根据编号相似替换。每个输入编号恰好输出一次，给出取证边界及下个节点。'},{schema:scopedChecks(missing),context:{asOf,observations:inputs.filter(i=>missing.includes(i.id)),unmatched:checks.filter(c=>!retained.includes(c)),snapshot:run.snapshot},signal,web:true});
   assert(patch.body.checks.length===missing.length&&missing.every(ref=>patch.body.checks.filter(c=>c.id===ref).length===1),'定向补核观察仍未覆盖指定对象');
  }
  const fixed=[...retained,...(patch?.body.checks||[])];
  const originalId=output.id;
  output=saveDocument(db,'observation_review_repaired',run.id,{conclusion:'已逐项核对 '+ids.length+' 项观察。',checks:ids.map(ref=>fixed.find(c=>c.id===ref)),originalId,patchId:patch?.id||null});
  recordEvent(db,run.id,null,'observation_scope_repaired',{originalId,documentId:output.id,retained:retained.length,checkedIds:missing});
 }
 if(output.body.checks.some(c=>c.status==='closed'))output=await runtime.call(run,{id:id(),type:'observation_closure',role:'director',goal:'核对研究员提出的结案：只有问题已有答案或已不再相关，并且有具体证据与理由才closed；等待披露和抓取失败不得结案。保留其他核查的真实结论。逐项输出，不增加对象或新事实。'},{schema:scopedChecks(ids),context:{observations:inputs,research:output},signal,web:false});
 assert(output.body.checks.length===ids.length&&ids.every(ref=>output.body.checks.filter(c=>c.id===ref).length===1),'观察核查遗漏或扩展对象');
 if(calendars.length)output=saveDocument(db,'observation_calendar_review',run.id,{...output.body,inputReviewId:output.id,originalId:output.body.originalId||output.id,calendarIds:calendars.map(c=>c.id),checks:output.body.checks.map(c=>retainMeetingNodes(c,calendars))});
 return db.atomic(()=>{for(const c of output.body.checks)updateObservation(db,c,{runId:run.id,reviewId:output.id,asOf});const review={id:run.id,reportId:output.id,conclusion:output.body.conclusion,checkedIds:ids,created:now()};db.put('team_observation_review',review);return review;});
}

export async function captureObservations(runtime,run,reports,signal){const db=runtime.db;const docs=reports.filter(Boolean);if(!docs.length)return;const key=hash([run.id,docs.map(d=>d.id)]);const saved=db.get('team_observation_capture',key);if(saved?.schemaVersion===2)return;
 const progress=run.workflowVersion>=5&&db.get('team_observation_review',run.id);
 const lookup=db.db.prepare('SELECT 1 FROM team_documents WHERE id=?');
 const {schema,context}=prepareObservationCapture({asOf:run.snapshot.businessDate,reports:docs,existing:observationOverview(db),
  ...(progress?{observationProgress:document(db,progress.reportId)?.body}:{})},ref=>lookup.get(ref));
 const out=await runtime.call(run,{id:id(),type:'observation_capture',role:'director',goal:'从本次实际交付提取会实质影响判断的后续观察承诺，sourceReportId必须为承诺所在的输入报告id，不能发明额外待办。evidenceRefs 必须选择与该观察内容相符的输入证据序号；优先沿用对应条目旁的 evidenceRefs，captureEvidence 从 1 起逐项列出完整文档编号以供查核。重点保留正文中的后续观察、hypotheses和nextSignals。与已有问题相同则沿用其entity和sourceKey；不因措辞改变重复建项。不把等待用户采纳/交易执行当研究观察。key使用长期稳定的可观测问题名；entity使用代码、market或稳定行业名；thesis为此刻原观点，condition具体描述区分支持/推翻的证据，why说明会改变什么判断；nextDate为真实适合核查的YYYY-MM-DD或空，nextEvent写披露/事件节点，至少一项。conditionChangeReason通常为空：同一问题沿用旧condition和节点。只有本报告实质修正验证口径或节点时才写明具体原因并提供归档依据，不因换词就修订；不得改原观点或通过改条件伪装预测成功。已结案项目不在此自动重开。没有关键承诺则items=[]。'},{schema,context,signal,web:false});
 db.atomic(()=>{for(const item of out.body.items){assert(docs.some(d=>d.id===item.sourceReportId),'观察来源报告不在实际交付中');const existing=addObservation(db,item,{runId:run.id,reportId:item.sourceReportId});if(existing.reportId!==item.sourceReportId&&existing.status!=='closed'&&item.conditionChangeReason?.trim())reviseObservationCondition(db,existing,item,{runId:run.id,reportId:item.sourceReportId});}db.put('team_observation_capture',{id:key,runId:run.id,schemaVersion:2,previousOutputId:saved?.outputId||null,outputId:out.id,reportIds:docs.map(d=>d.id),created:now()});});
}

export async function bootstrapObservations(runtime,run,signal){if(runtime.db.get('team_observation_migration','v5'))return;const pointer=runtime.db.get('team_market_current','main'),previous=pointer?document(runtime.db,pointer.reportId):null;if(previous&&(previous.body.hypotheses?.length||previous.body.nextSignals?.length))await captureObservations(runtime,run,[previous],signal);runtime.db.put('team_observation_migration',{id:'v5',created:now(),sourceReportId:previous?.id||null,note:'从升级前最后已发布行情接续研究承诺，非补造事前记录'});}
