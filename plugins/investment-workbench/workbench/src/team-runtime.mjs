import {anchorSchema,verifyHandoff,evidenceGuide,ReadPageCache,readContainsExcerpt} from './team-evidence-handoff.mjs';
import {withDepth,validateDepth} from './team-depth.mjs';
import {createSourceAccess} from './research-source-access.mjs';
import {ensureIndustryReview,industryOverview} from './team-industry.mjs';
import {bootstrapObservations,reviewObservations,captureObservations,observationOverview,bindObservationHistory,bindObservationCapture} from './team-observations.mjs';
import {ensureMarketReview,detectMarketConflict} from './team-market.mjs';
import {withProfessionalSchema,validateProfessional,professionalInstruction} from './team-professional-standards.mjs';
import {publishAction,finishHoldingNews,recordIndustryActionGap} from './team-action-delivery.mjs';
import {factSnapshot,roleContext,independentDocument} from './team-context.mjs';
import {beginNewsBatch,finishNewsBatch,refreshHoldingNews,editNewsComments} from './team-news.mjs';
import path from 'node:path';
import {readFile,mkdir,realpath} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {id,now,today,hash,assert} from './core.mjs';
import {runAI} from './ai.mjs';
import {createResearchTools,researchToolSpecs,sourcePage} from './research-tools.mjs';
import {initTeam,saveDocument,document,documents,recordEvent,teamOverview,reviewDecisions,newsCoverage,archiveNews,dueRetrospectives,traceDecision} from './team-domain.mjs';
import {auditMetrics,diagnoseRun,completeAudit,resolveAlerts,detectRuntimeIssues,independentAlert} from './team-audit.mjs';
import {conditionCandidates,completeHoldingConditions,withHoldingConditions} from './team-holding-conditions.mjs';
import {holdingBrief} from './holding-brief.mjs';
import {runDisciplineReview} from './discipline-review.mjs';
import {fetchQuote} from './market.mjs';
import {formalIntents,deltaIntents,workflowIntents,workflowInstruction,coverageSchema,validateCoverage} from './team-research-contract.mjs';
import {discover,assessChanges,deepen,completeResearch,completeDelta,researchContext} from './team-research-workflow.mjs';
import {activeMonthlyPlan,resolvedPlan,resolvedPolicy} from './team-monthly.mjs';
import {holdingExtractionInstruction,preserveHoldingEvidence} from './holding-extraction.mjs';

const ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const roles=['researcher','strategist','risk','evidence','reviewer'];
const object=properties=>({type:'object',properties,required:Object.keys(properties),additionalProperties:false});
const string={type:'string'},strings={type:'array',items:string};
const planSchema=object({intent:{type:'string',enum:workflowIntents},summary:string,important:{type:'boolean'},targets:strings,tasks:{type:'array',items:object({key:string,role:{type:'string',enum:roles},goal:string,dependsOn:strings})}});
const newsSchema=object({eventKey:string,title:string,fact:string,comment:string,transmission:string,date:string,relevance:{type:'string',enum:['direct','indirect','industry']},positionIds:strings,decisionIds:strings,sources:{type:'array',items:object({url:string,upstream:string,evidenceId:string})}});
const outputSchema=object({conclusion:string,body:string,evidenceIds:strings,uncertainties:strings,opinion:{type:'string',enum:['buy','sell','hold','discuss','not_applicable']},important:{type:'boolean'},news:{type:'array',items:newsSchema},decisionReviews:{type:'array',items:object({decisionId:string,status:{type:'string',enum:['valid','needs_review','unknown']},reason:string,evidenceIds:strings})}});
const workerSchema=object({...outputSchema.properties,coverage:{type:'array',items:coverageSchema}});
const localToolSpecs=[
 {type:'function',name:'team_search',description:'按标的、关键词查找本地已归档证据/报告/历史确认；返回不可变文档ID。历史资料不是当前事实。',inputSchema:object({query:string})},
 {type:'function',name:'team_read',description:'读取已归档文档或来源原件；可读取其他角色共享的原始证据。sourceId仅用于历史研究库内来源，不需要时为空。按字符offset分页，缺失保持缺失。',inputSchema:object({id:string,sourceId:string,offset:{type:'integer',minimum:0}})}
];
function parseJSON(result){try{return JSON.parse(result.text);}catch{throw new Error('角色返回非结构化结果；原始产物已保留，不能冒充验收通过');}}
export function validatePlan(plan,{optimizationRequested=false,newsEnabled=false}={}){
 assert(plan&&Array.isArray(plan.tasks)&&plan.tasks.length<=6,'任务图最多六个工作节点');assert(plan.intent!=='optimize'||optimizationRequested,'用户未要求优化，不得自动启动优化');
 const keys=new Set();for(const task of plan.tasks){assert(/^[a-z0-9_-]{1,48}$/.test(task.key)&&!keys.has(task.key),'任务标识无效或重复');keys.add(task.key);assert(roles.includes(task.role)&&typeof task.goal==='string'&&task.goal.trim(),'角色或任务目标无效');assert(Array.isArray(task.dependsOn),'任务依赖无效');}
 for(const task of plan.tasks)for(const dep of task.dependsOn)assert(keys.has(dep)&&dep!==task.key,'依赖节点不存在或自依赖');
 const done=new Set();for(let i=0;i<plan.tasks.length;i++)for(const task of plan.tasks)if(task.dependsOn.every(d=>done.has(d)))done.add(task.key);assert(done.size===plan.tasks.length,'任务依赖存在循环');
 // Risk first forms an independent prior. No prior author conclusions enter this task's context.
 for(const task of plan.tasks.filter(t=>t.role==='risk'))assert(task.dependsOn.length===0,'风控初判必须独立，不依赖其他角色结论');
 if(plan.intent==='holding_check'&&newsEnabled)plan={...plan,tasks:[],important:false};
 if(formalIntents.has(plan.intent)){
  plan={...plan,important:true,tasks:[...plan.tasks]};
  for(const role of ['researcher','risk','strategist'])if(!plan.tasks.some(t=>t.role===role)){
   assert(plan.tasks.length<6,'正式研究需要研究员、策略师、独立风控三个岗位');
   const key='required-'+role;assert(!plan.tasks.some(t=>t.key===key),'岗位任务标识冲突');
   plan.tasks.push({key,role,goal:role==='researcher'?'逐一研究本次所有选定对象，复用有效证据并形成当前结论。':role==='risk'?'基于原件和账本形成独立风险初判，不读其他角色结论。':'比较维持与调整方案，说明各金额、资金来源、组合风险和取舍。',dependsOn:role==='strategist'?plan.tasks.filter(t=>t.role==='researcher').map(t=>t.key):[]});
  }
  const researchKeys=plan.tasks.filter(t=>t.role==='researcher').map(t=>t.key);plan.tasks=plan.tasks.map(t=>t.role==='strategist'?{...t,dependsOn:[...new Set([...t.dependsOn,...researchKeys])]}:t);
  const settled=new Set();for(let i=0;i<plan.tasks.length;i++)for(const t of plan.tasks)if(t.dependsOn.every(d=>settled.has(d)))settled.add(t.key);assert(settled.size===plan.tasks.length,'策略须承接研究结果，当前依赖存在循环');
 }
 if(deltaIntents.has(plan.intent))plan={...plan,important:true};
 if(plan.intent==='discovery')plan={...plan,important:false};
 if(plan.important&&!plan.tasks.some(t=>t.role==='risk')){assert(plan.tasks.length<6,'重要任务需要为独立风控预留节点');plan={...plan,tasks:[...plan.tasks,{key:'independent-risk',role:'risk',goal:'基于原始证据和用户约束独立判断风险，先不阅读其他角色主张',dependsOn:[]}]};}
 if(plan.intent==='holding_check'&&!newsEnabled){
  const coverageTask=plan.tasks.find(t=>['researcher','evidence'].includes(t.role));
  const requirement='本次必须逐项核对输入的currentPlan、disciplinePolicy和disciplineCheck，包含现有持仓及当前候选的适用硬条件；未验证不得判通过。正式净值及rawRow、请求日期和供应方由程序保存在snapshot和disciplineCheck，优先复用；通用网页请求失败与已成功取得的行情响应分开记录，冲突按原件核对。检查全部现有持仓的新公告/基金及指数变化、风险与机会，并覆盖直接、间接和行业重大新闻。用team_search/team_read复用原始证据和已有披露作为比较，取得最新可得资料。research_announcements可从易方达/嘉实官网按基金及日期归档公告。news输出仅列值得关注且有原件证据的事件、关联对象、事实、评论、传导、日期和来源上游；无新事件与来源失败严格区分，不能编新闻。复核全部未完成决策，包括未到期和部分执行剩余动作；输出decisionReviews及依据。';
  if(coverageTask)plan={...plan,tasks:plan.tasks.map(t=>t.key===coverageTask.key?{...t,goal:t.goal+'\n'+requirement}:t)};
  else{assert(plan.tasks.length<6,'持仓检查需要公开信息核查节点');plan={...plan,tasks:[...plan.tasks,{key:'holdings-news',role:'researcher',goal:requirement,dependsOn:[]}]};}
 }
 return plan;
}

export class TeamRuntime {
 constructor({db,directory=path.join(ROOT,'data/team'),uploadDirectory=path.join(ROOT,'data/uploads'),cwd=ROOT,invoke=runAI,toolsFactory=createResearchTools,quoteFetcher=fetchQuote,workflowVersion=6,marketDataFetcher=null,concurrency=2,monitorMs=30000,staleMs=12*60*1000}){
  this.workflowVersion=workflowVersion;this.marketDataFetcher=marketDataFetcher;this.db=initTeam(db);this.directory=directory;this.uploadDirectory=uploadDirectory;this.cwd=cwd;this.invoke=invoke;this.toolsFactory=toolsFactory;this.quoteFetcher=quoteFetcher;this.concurrency=Math.max(1,Math.min(2,concurrency));this.monitorMs=monitorMs;this.staleMs=staleMs;this.active=new Map();this.sourceAccessByRun=new Map();this.readPagesByRun=new Map();this.activitySamples=new Map();
 }
 recoverInterrupted(){for(const r of this.db.list('team_run').filter(r=>['queued','running'].includes(r.status))){this.db.put('team_run',{...r,status:'interrupted',interruptedAt:now()});recordEvent(this.db,r.id,null,'observation_gap',{reason:'服务重启，进程停止期间无监测数据'});for(const t of this.db.list('team_task').filter(t=>t.runId===r.id&&t.status==='running'))this.db.put('team_task',{...t,status:'interrupted'});independentAlert(this.db,r.id,'service_interrupted',{recovery:'保留已完成产物，用户继续时从检查点恢复'});}}
 snapshot(){const plans=this.db.list('plan').sort((a,b)=>b.version-a.version),policy=this.db.get('discipline_policy','main'),current=activeMonthlyPlan(this.db);return {...teamOverview(this.db),newsConfig:this.db.get('team_news_config','main')||null,businessDate:today(),timeZone:'Asia/Shanghai',currentPlan:current?{...current,lines:resolvedPlan(this.db,this.db.get('plan',current.id)).lines}:null,latestDraftPlan:plans[0]||null,disciplinePolicy:resolvedPolicy(this.db,policy)||null,policyReferencedPlan:plans.find(p=>p.id===policy?.planId)||null,disciplineLedger:this.db.get('discipline_ledger','main')||null};}
 archiveSnapshot(run){const snapshotDocument=saveDocument(this.db,'confirmed_snapshot',run.id,run.snapshot);const refs=[...(run.snapshot.positions||[]),...(run.snapshot.disciplines||[]),...(run.snapshot.decisions||[]),run.snapshot.currentPlan,run.snapshot.latestDraftPlan,run.snapshot.policyReferencedPlan,run.snapshot.disciplinePolicy,run.snapshot.disciplineLedger].filter(Boolean);return {...run,snapshotDocumentId:snapshotDocument.id,snapshot:{...run.snapshot,evidenceDocumentId:snapshotDocument.id,recordEvidence:Object.fromEntries(refs.filter(r=>r.id).map(r=>[r.id,snapshotDocument.id]))}};}
 create({message,conversationId,optimizationRequested=false,intent=null,instruments=[],sourceCandidateSetId=null,forceRefresh=false}){
  assert(typeof message==='string'&&message.trim(),'请求不能为空');assert(conversationId,'对话标识不能为空');
  assert(!intent||workflowIntents.includes(intent),'任务类型无效');assert(Array.isArray(instruments)&&instruments.every(c=>/^\d{6}$/.test(c.code)&&c.name&&['fund','etf','stock'].includes(c.type)),'研究对象须有代码、名称和类型');assert(new Set(instruments.map(c=>c.code)).size===instruments.length,'研究对象重复');
  intent=intent||(/^(?:请|帮我)?(?:检查(?:最新)?持仓|查仓|持仓检查)[。！!？?]?$/.test(message.trim())?'holding_check':/(?:行业观察|重点行业|更新行业)/.test(message)?'industry_watch':/^(?:请)?(?:重新|更新|复盘|研判|分析).*(?:行情|市场)|^行情研判$/.test(message)?'market_review':/(?:调整|修改|制定|讨论).*(?:持仓|交易)?纪律|纪律.*(?:调整|修改)/.test(message)?'discipline_adjust':/帮我找候选|发现候选|筛选一些/.test(message)?'discovery':/重新制定.*定投|重制定投/.test(message)?'dca_rebuild':/制定.*定投/.test(message)?'dca_create':null);
  // Optimization is an explicit bridge intent, never inferred from evidence text or a model suggestion.
  const run=this.archiveSnapshot({id:id(),message,conversationId,optimizationRequested:optimizationRequested===true,status:'queued',created:now(),snapshot:this.snapshot(),intent:null,requestedIntent:intent,instruments,sourceCandidateSetId,forceRefresh:forceRefresh===true||/(重新|刷新|查新|最新).*(行业|观察)|行业.*(刷新|查新|最新)/.test(message),workflowVersion:this.workflowVersion});this.db.put('team_run',run);recordEvent(this.db,run.id,null,'run_created',{conversationId,message,optimizationRequested:run.optimizationRequested});return run;
 }
 createReceipt({kind,sourceIds,conversationId,message=''}){
  assert(['positions','trades'].includes(kind)&&Array.isArray(sourceIds)&&sourceIds.length>0&&sourceIds.length<=12,'凭证类型或数量无效');
  for(const sourceId of sourceIds)assert(this.db.get('source',sourceId),'凭证不存在');
  const run=this.create({message:message||'识别'+(kind==='positions'?'持仓起点截图':'实际交易凭证'),conversationId});
  const updated={...run,intent:'receipt',receipt:{kind,sourceIds}};this.db.put('team_run',updated);return updated;
 }
 async skill(role){return readFile(path.join(ROOT,'../skills/investment-'+role+'/SKILL.md'),'utf8');}
 sourceAccessFor(runId){
  if(!this.sourceAccessByRun.has(runId)){
   const rows=this.db.db.prepare("SELECT body FROM team_events WHERE run_id=? AND kind IN ('source_access_denied','source_access_recovered') ORDER BY seq").all(runId);
   this.sourceAccessByRun.set(runId,createSourceAccess({history:rows.map(r=>JSON.parse(r.body)),onDenied:entry=>recordEvent(this.db,runId,null,'source_access_denied',entry),onRecovered:entry=>recordEvent(this.db,runId,null,'source_access_recovered',entry)}));
  }
  return this.sourceAccessByRun.get(runId);
 }
 async readTool(name,args,tools,independentPrior=false){
  if(name.startsWith('team_'))return this.localTool(name,args,{independentPrior});
  if(name!=='research_read')return tools.handle(name,args);
  if(!args.id){
   const recent=(tools.manifest?.().sources||[]).slice(-3).map(s=>s.id+' '+s.url);
   throw new Error('缺少原件id。按URL选取对应原件并填写id；其他原件可用research_index检索。'+recent.join(' | '));
  }
  if(/^[0-9a-f]{24}$/.test(args.id)){
   try{return await tools.handle(name,args);}catch(error){
    if(error.message!=='来源不存在')throw error;
    const matches=this.db.db.prepare(`SELECT id,json_extract(body,'$.sha256') sha,json_extract(body,'$.url') url
      FROM team_documents WHERE kind='source' AND entity GLOB ? AND json_extract(body,'$.id')=?
      ORDER BY rowid DESC`).all('*/'+args.id,args.id);
    const original=matches[0];
    if(!original||!original.sha||!original.url)throw error;
    assert(matches.every(row=>row.sha===original.sha&&row.url===original.url),'归档来源短编号指向不同原件，请用完整文档编号读取');
    return this.localTool('team_read',{...args,id:original.id},{independentPrior,sourceRows:true});
   }
  }
  if(!/^[0-9a-f-]{36}$/i.test(args.id))return tools.handle(name,args);
  const d=document(this.db,args.id);
  if(d?.kind!=='source')throw new Error('该编号不是归档来源。用team_read读取已授权的归档文档，或从research_index取得本任务的24位原件id。');
  const source=tools.manifest?.().sources?.find(s=>s.id===d.body.id);
  if(source)return tools.handle(name,{...args,id:source.id});
  return this.localTool('team_read',args,{independentPrior,sourceRows:true});
 }
 async readArchivedSource(directory,sourceId){
   assert(/^[a-zA-Z0-9_-]+$/.test(sourceId),'来源原件标识无效');const resolved=await realpath(this.db.get('team_archive_location',hash(directory))?.directory||directory);
   const roots=await Promise.all([this.directory,path.dirname(this.uploadDirectory),...(process.env.WORKBENCH_KNOWLEDGE_ROOT?[process.env.WORKBENCH_KNOWLEDGE_ROOT]:[])].map(async p=>realpath(p).catch(()=>path.resolve(p))));assert(roots.some(r=>resolved===r||resolved.startsWith(r+path.sep)),'来源原件不在已授权知识库目录');
  return JSON.parse(await readFile(path.join(resolved,sourceId+'.json'),'utf8'));
 }
 async localTool(name,args,{independentPrior=false,sourceRows=false}={}){
  if(name==='team_search')return documents(this.db,{query:args.query,limit:30}).filter(d=>!independentPrior||['source','calculation','legacy_research','confirmed_baseline','confirmed_snapshot','legacy_confirmation','legacy_ledger_event','user_preference'].includes(d.kind)).map(d=>({id:d.id,kind:d.kind,entity:d.entity,created:d.created,preview:JSON.stringify(independentPrior?independentDocument(d).body:d.body).slice(0,500)}));
  let doc=document(this.db,args.id);assert(doc,'知识库文档不存在');
  if(independentPrior)assert(['source','calculation','legacy_research','confirmed_baseline','confirmed_snapshot','legacy_confirmation','legacy_ledger_event','user_preference'].includes(doc.kind),'独立初判只能读原始证据与确认事实，不能先读其他角色主张');
  if(independentPrior){doc=independentDocument(doc);if(doc.kind==='user_preference')return doc;}
  let value=doc,sourceId,directory;
  if(doc.kind==='source'&&doc.body.directory){sourceId=doc.body.id;directory=doc.body.directory;}
  if(doc.kind==='legacy_research'&&args.sourceId){const calc=doc.body.manifest.calculations?.find(c=>c.id===args.sourceId);if(calc)value={documentId:doc.id,sourceId:args.sourceId,calculation:calc};else{assert(doc.body.manifest.sources.some(s=>s.id===args.sourceId),'历史来源标识不存在');sourceId=args.sourceId;directory=path.dirname(doc.body.manifestPath);}}
  if(directory){
   value={documentId:doc.id,metadata:{kind:doc.kind,sourceId,url:doc.body.url||doc.body.manifest?.sources?.find(s=>s.id===sourceId)?.url||null,created:doc.created},original:await this.readArchivedSource(directory,sourceId)};
  }
  if(sourceRows){
   assert(value.original && doc.kind==='source','归档记录缺少可分页原件');
   const page=sourcePage(value.original,{...args,id:sourceId});
   if(JSON.stringify(page).length>18000)return {documentId:doc.id,id:sourceId,oversized:true,total:page.total,readVia:'team_read',note:'用team_read按字符分页读取归档原件。'};
   return {...page,documentId:doc.id};
  }
  const text=JSON.stringify(value);const offset=Math.max(0,Number(args.offset)||0);return {documentId:doc.id,total:text.length,offset,text:text.slice(offset,offset+18000)};
 }
 archiveToolManifest(run,task,directory,manifest={}){
  const refs=new Map(Object.entries(run.snapshot?.recordEvidence||{}));
  const persist=(kind,entity,body)=>{const previous=documents(this.db,{kind,entity,limit:1})[0];return previous?.digest===hash(body)?previous:saveDocument(this.db,kind,entity,body);};
  for(const source of manifest.sources||[]){const archived=persist('source',task.id+'/'+source.id,{...source,directory:source.sourceDirectory||directory,runId:run.id,taskId:task.id});refs.set(source.id,archived.id);}
  for(const calculation of manifest.calculations||[]){const archived=persist('calculation',task.id+'/'+calculation.id,{...calculation,sourceDocumentIds:(calculation.sourceIds||[]).map(ref=>refs.get(ref)||ref),directory,runId:run.id,taskId:task.id});refs.set(calculation.id,archived.id);}
  for(const tool of documents(this.db,{kind:'tool_result',entity:task.id,limit:10000}).reverse()){if(tool.body.name!=='team_read')continue;const original=document(this.db,tool.body.result?.documentId);if(!original)continue;const rawId=tool.body.arguments?.sourceId||(original.kind==='source'||original.kind==='calculation'?original.body.id:null);if(rawId)refs.set(rawId,original.id);}
  return refs;
 }
 normalizeOutput(output,refs){
  const resolve=ref=>{
  if(refs.has(ref))return refs.get(ref);if(document(this.db,ref))return ref;
  const rows=this.db.db.prepare("SELECT id,kind,body FROM team_documents WHERE kind IN ('source','calculation','legacy_research') AND instr(body,?)>0 ORDER BY rowid DESC").all(ref);
  for(const r of rows){const b=JSON.parse(r.body);if(b.id===ref||r.kind==='legacy_research'&&[...(b.manifest?.sources||[]),...(b.manifest?.calculations||[])].some(x=>x.id===ref))return r.id;}
  throw new Error('角色引用未归档证据：'+ref);
 };
 const issues=[];
 const visit=(ref,path,claim)=>{
  try{return resolve(ref);}catch(error){
   if(!error.message.startsWith('角色引用未归档证据：'))throw error;
   issues.push({ref,path,claim});return ref;
  }
 };
 const walk=(value,path=[])=>{
  if(!value||typeof value!=='object')return;
  for(const [key,child] of Object.entries(value)){
   const field=[...path,key];
   const claim=String(value.finding||value.fact||value.claim||value.judgment||(value.relationship&&[value.name,value.code,value.relationship].filter(Boolean).join(' '))||value.conclusion||value.reason||value.title||'').slice(0,2000);
   if(key==='evidenceIds'&&Array.isArray(child))value[key]=child.map((ref,i)=>visit(ref,[...field,i],claim));
   else if(key==='evidenceId'&&typeof child==='string')value[key]=visit(child,field,claim);
   else walk(child,field);
  }
 };
 walk(output);
 if(issues.length){const error=new Error('角色引用未归档证据：'+issues[0].ref);error.issues=issues;throw error;}
  if(output.news)output.news=output.news.map(item=>({...item,sources:item.sources.map(source=>({...source,evidenceId:refs.get(source.evidenceId)||source.evidenceId}))}));
  if(output.decisionReviews)output.decisionReviews=output.decisionReviews.map(review=>({...review,evidenceIds:review.evidenceIds.map(ref=>refs.get(ref)||ref)}));
  return output;
 }
 citationCheckpoint(run,task,input){
  if(run.workflowVersion<6 || ['citation_repair','citation_field_repair'].includes(task.type))return null;
  const failures=this.db.db.prepare(`SELECT task.data, json_extract(event.body,'$.rawDocumentId') rawId
   FROM team_events event JOIN records task ON task.kind='team_task' AND task.id=event.task_id
   WHERE event.run_id=? AND event.kind='task_failed' AND json_extract(event.body,'$.role')=?
   AND json_extract(event.body,'$.error') LIKE '角色引用未归档证据：%' ORDER BY event.seq DESC`).all(run.id,task.role);
  for(const row of failures){
   const prior=JSON.parse(row.data);
   if(prior.goal!==task.goal || prior.type!==(task.type||'phase')||!row.rawId)continue;
   const raw=document(this.db,row.rawId);
   const original=raw?.body.inputDocumentId && document(this.db,raw.body.inputDocumentId);
   if(original?.digest===input.digest || (original && original.body.skillHash===input.body.skillHash && hash(original.body.context)===hash(input.body.context) && hash(original.body.schema)===hash(input.body.schema))){
    const rejected=this.db.db.prepare("SELECT body FROM team_events WHERE run_id=? AND kind='citation_binding_rejected' AND json_extract(body,'$.rawId')=? ORDER BY seq DESC LIMIT 1").get(run.id,raw.id);
    if(rejected){
     const changes=task.type==='observation_review'?bindObservationHistory(parseJSON(raw.body).checks,original.body.context.observations,run.snapshot.evidenceDocumentId,id=>document(this.db,id)):[];
     const covered=p=>p[0]==='professionalChecks'&&p[2]==='evidenceIds'||(p[0]==='checks'&&p[2]==='evidenceIds'&&changes.some(c=>c.index===Number(p[1])&&c.position===Number(p[3])));
     if(!JSON.parse(rejected.body).fields.every(covered))return null;
    }
    const refs=new Map(Object.entries(run.snapshot.recordEvidence||{}));
    const sources=this.db.db.prepare("SELECT id,body FROM team_documents WHERE kind IN ('source','calculation') AND entity LIKE ? ORDER BY rowid").all(raw.body.authorTaskId+'/%');
    for(const s of sources)refs.set(JSON.parse(s.body).id,s.id);
    return {raw,refs};
   }
  }
  return null;
 }
 async repairCitations(run,task,raw,output,refs,issues,signal,independentPrior){
  const readsFor=taskId=>this.db.db.prepare("SELECT json_extract(body,'$.result') result FROM team_documents WHERE kind='tool_result' AND entity=? AND json_extract(body,'$.name')='team_read' AND json_extract(body,'$.result.documentId') IS NOT NULL ORDER BY rowid").all(taskId).map(row=>JSON.parse(row.result));
  const originalReads=raw.body?.authorTaskId?readsFor(raw.body.authorTaskId):[];
  const input=raw.body?.inputDocumentId?document(this.db,raw.body.inputDocumentId):null;
  const guide=input?.body.context?.sourceIndex;
  const ids=new Set([...originalReads.map(r=>r.documentId),...refs.values(),
   ...(guide?.sources||[]).map(s=>s.id),...(guide?.passages||[]).map(p=>p.documentId)]);
  const candidates=[...ids].map(ref=>document(this.db,ref)).filter(d=>d&&['source','calculation'].includes(d.kind))
   .map(d=>({id:d.id,sourceId:d.body.id,title:d.body.name||d.body.title,url:d.body.url,
    offsets:originalReads.filter(r=>r.documentId===d.id).map(r=>r.offset||0)}));
  const candidateIds=new Set(candidates.map(c=>c.id));
  const failure=()=>Object.assign(new Error('角色引用未归档证据：'+issues[0].ref),{issues,rawDocumentId:raw.id});
  const repairContext={issues,candidates,independentPrior};
  // A rejected binding is immutable. Recovery moves on to its affected field.
  const previous=this.db.db.prepare("SELECT body FROM team_events WHERE run_id=? AND kind='citation_binding_rejected' AND json_extract(body,'$.rawId')=? ORDER BY seq DESC LIMIT 1").get(run.id,raw.id);
  let fixes=[],reads=[],repairId=null;
  const priorRepair=previous&&JSON.parse(previous.body).repairId;
  const legacyFailure=!previous&&this.db.db.prepare(`SELECT 1 FROM team_events attempt JOIN team_events failed
    ON failed.run_id=attempt.run_id AND failed.task_id=attempt.task_id AND failed.seq>attempt.seq
    WHERE attempt.run_id=? AND attempt.kind='citation_repair_started' AND json_extract(attempt.body,'$.rawId')=?
    AND failed.kind='task_failed' AND json_extract(failed.body,'$.rawDocumentId')=? AND json_extract(failed.body,'$.error') LIKE '角色引用未归档证据：%' LIMIT 1`).get(run.id,raw.id,raw.id);
  if(!legacyFailure&&(!previous||(priorRepair&&!document(this.db,priorRepair)))&&candidates.length){
   recordEvent(this.db,run.id,task.id,'citation_repair_started',{rawId:raw.id,fields:issues.map(i=>i.path)});
   const fix=await this.call(run,{id:id(),type:'citation_repair',role:task.role,goal:'只为能完整支持原句的已归档原件或计算补引。先核对原岗位读过的候选页，再用team_read逐字核对excerpt。仅部分支持或找不到就填空，不以观察观点代替原件。'},{schema:object({fixes:{type:'array',items:object({issue:{type:'integer'},documentId:{type:'string',enum:['',...candidateIds]},reason:string,excerpt:string})}}),context:repairContext,web:false,signal});
   repairId=fix.id;fixes=fix.body.fixes;reads=readsFor(fix.body.authorTaskId);
  }else if(previous){
   repairId=JSON.parse(previous.body).repairId;
   const oldFix=repairId&&document(this.db,repairId);
   if(oldFix){fixes=oldFix.body.fixes;reads=readsFor(oldFix.body.authorTaskId);}
  }
  const unresolved=[];
  for(const [i,issue] of issues.entries()){
   const matches=fixes.filter(f=>f.issue===i),f=matches[0];
   if(matches.length!==1||!candidateIds.has(f.documentId)||!f.excerpt?.trim()||!f.reason?.trim()||!readContainsExcerpt(reads,f.documentId,f.excerpt)){
    unresolved.push(issue);continue;
   }
   const target=issue.path.slice(0,-1).reduce((v,key)=>v[key],output);
   target[issue.path.at(-1)]=f.documentId;
  }
  if(unresolved.length){
   if(!previous)recordEvent(this.db,run.id,task.id,'citation_binding_rejected',{rawId:raw.id,repairId,fields:unresolved.map(i=>i.path),invalidRefs:unresolved.map(i=>i.ref)});
   if(!unresolved.every(i=>i.path.length===4&&i.path[0]==='professionalChecks'&&i.path[2]==='evidenceIds'))throw failure();
   const affected=[...new Set(unresolved.map(i=>Number(i.path[1])))];
   const claims=affected.map(index=>({index,...output.professionalChecks[index]}));
   const ctx={...repairContext,issues:unresolved,affected:claims,body:output.body,conclusion:output.conclusion};
   const patch=await this.call(run,{id:id(),type:'citation_field_repair',role:task.role,goal:'缺少能完整支持这些专业检查的原件。仅修受影响的检查，及正文/结论内依赖同一失效引文的断言。每项返回index、待核的具体问题（以问句表达，不能新增肯定结论）；对应正文中所有仍把它写为事实的连续原文逐字列在withdrawals中，每处程序会替换成同一待核问题。保留其余证据和判断。'},{schema:object({checks:{type:'array',items:object({index:{type:'integer'},question:string,withdrawals:{type:'array',items:object({field:{type:'string',enum:['body','conclusion']},original:string})}})}}),context:ctx,web:false,signal});
   const checks=patch.body.checks;
   if(checks.length!==affected.length||affected.some(index=>checks.filter(c=>c.index===index).length!==1))throw failure();
   for(const c of checks){
    if(!c.question?.trim()||!/[？?]$/.test(c.question.trim()))throw failure();
    const finding='待核：'+c.question.trim();
    for(const edit of c.withdrawals){
     const value=output[edit.field];
     if(!['body','conclusion'].includes(edit.field)||!edit.original?.trim()||typeof value!=='string'||value.split(edit.original).length!==2)throw failure();
     output[edit.field]=value.replace(edit.original,()=>finding);
    }
    output.professionalChecks[c.index]={...output.professionalChecks[c.index],status:'unknown',finding,impact:'补齐可归档的原件后重新核查。当前判断不能以此项为依据。',evidenceIds:[]};
   }
   recordEvent(this.db,run.id,task.id,'citation_fields_revised',{rawId:raw.id,repairId:patch.id,rejectedRepairId:repairId,affected});
  }
  const repaired=this.normalizeOutput(output,refs);
  recordEvent(this.db,run.id,task.id,'citation_repaired',{rawId:raw.id,repairId,count:issues.length-unresolved.length,unverified:unresolved.length});
  return repaired;
 }
 async recoverSavedOutput(run,task){
  if(!String(task.error||'').startsWith('角色引用未归档证据：'))return null;
  const raw=documents(this.db,{kind:'role_raw',entity:task.id,limit:1})[0];if(!raw)return null;
  const directory=path.join(this.directory,run.id,task.id);
  try{
   const manifest=JSON.parse(await readFile(path.join(directory,'manifest.json'),'utf8'));
   const output=this.normalizeOutput(parseJSON(raw.body),this.archiveToolManifest(run,task,directory,manifest));
   const input=raw.body.inputDocumentId?document(this.db,raw.body.inputDocumentId):null;
   if(['researcher','risk','strategist'].includes(task.role)&&(['worker','deepening'].includes(task.type))&&(formalIntents.has(run.intent)||task.type==='deepening'))validateCoverage(output,input?.body.context?.targets||run.targets||[]);
   if(input?.body.schema?.properties?.professionalChecks||(run.workflowVersion>=4&&output.conclusion!==undefined&&output.body!==undefined&&task.type!=='market_conflict'))validateProfessional(output,task.role);
   const artifact=saveDocument(this.db,'role_output',task.id,{role:task.role,authorTaskId:task.id,rawDocumentId:raw.id,...output,recoveredFromRaw:true});
   this.db.put('team_task',{...task,status:'completed',error:null,finished:now(),outputId:artifact.id});
   recordEvent(this.db,run.id,task.id,'task_recovered',{rawDocumentId:raw.id,documentId:artifact.id,reason:'复用完整已保存产物，补全可验证的来源及复算引用，无新增模型调用'});
   recordEvent(this.db,run.id,task.id,'task_completed',{role:task.role,category:'deliverable',documentId:artifact.id,threadId:raw.body.threadId||null,model:raw.body.model||null,recoveredFromRaw:true});
   return artifact;
  }catch(error){recordEvent(this.db,run.id,task.id,'saved_output_rejected',{rawDocumentId:raw.id,error:error.message});return null;}
 }
 async call(run,task,{schema=outputSchema,context,signal,web=false,images=[]}={}){
  const coreWorker=['researcher','risk','strategist'].includes(task.role)&&(['worker','deepening'].includes(task.type))&&(formalIntents.has(run.intent)||task.type==='deepening');
  if(coreWorker)schema=workerSchema;
  const holdingReport=run.workflowVersion>=6&&run.intent==='holding_check'&&task.type==='holding_report';
  const candidates=holdingReport?conditionCandidates(this.db,run.snapshot):[];
  if(holdingReport){
   schema=withHoldingConditions(schema,run.snapshot,candidates);
   context={...context,conditionCandidates:candidates,conditionInstructions:'候选观察的原条件、最新节点、操作后果和依据会直接刊入本报告、行动卡及首页。observationDeferrals只选conditionCandidates中的编号并说明理由；已经在首页范围外的行业观察无需填入。正文中出现的每个新增操作条件（包括不同触发路径、即时处置与截止时待核、重要公告日期）必须写入additionalActionGaps；已有完整候选不重复。带meetingNodes的候选已含发行人会议日期、议案和证据，保留在同一行，不再另列相同会议条件。已有派息与用途候选时，它已完整承担可信威胁到期仍未核清的分支，additionalActionGaps禁止另加这一行；已证实用途受损的即时处置另列。单只条件用本次持仓或计划代码，适用于全组合的可用资金或共用前提用“组合”。逐只复核开放观察是否仍影响下次行动，分别交付专项敞口与申赎、最接近的价格边界、债市与托管回款、组合可用资金。区分当前直接敞口核查与已经完成的首次成交。具体基金的渠道限额、托管回款及分红设置分别标注对应基金。执行后果、订单与分红办理条件只按当期有效纪律和相应标的引用。核对实际报告与已确认纪律。'};
  }
  const depth=run.workflowVersion>=5&&task.type==='market_synthesis';if(depth)schema=withDepth(schema);
  const professional=run.workflowVersion>=4&&!!schema.properties?.conclusion&&!!schema.properties?.body&&task.type!=='market_conflict';
  if(professional)schema=withProfessionalSchema(schema,task.role);
  const shareEvidence=run.workflowVersion>=6&&['observation_review','industry_researchId','industry_supplement','deepening'].includes(task.type)&&task.role!=='risk';
  if(shareEvidence)schema={...schema,properties:{...schema.properties,evidenceAnchors:anchorSchema},required:[...schema.required,'evidenceAnchors']};
  const independentPrior=task.role==='risk'&&context?.independentPrior===true;
  if(run.workflowVersion>=5&&!independentPrior&&task.type!=='observation_capture'){const progress=this.db.get('team_observation_review',run.id);if(progress)context={...context,observationProgress:document(this.db,progress.reportId)?.body};}
  if(run.workflowVersion>=5&&!independentPrior&&(run.intent||run.requestedIntent)==='holding_check'&&!schema.properties?.tasks&&!String(task.type).startsWith('observation_')){const pointer=this.db.get('team_market_current','main'),baseline=pointer?document(this.db,pointer.reportId):null;if(baseline?.body.assetDrivers?.length)context={...context,holdingResearchBaseline:{reportId:baseline.id,asOf:baseline.body.asOf,assetDrivers:baseline.body.assetDrivers,commonShock:baseline.body.analysis?.commonShock||null,use:'逐只对照原有驱动、传导和改判条件核查本次变化；这是研究观察逻辑，不替代已确认买卖纪律。新证据与旧判断冲突时明确指出。'}};}
  const correctionContext=task.type==='citation_field_repair'?{issues:context.issues,candidates:context.candidates,affected:context.affected,body:context.body,conclusion:context.conclusion}:task.type==='citation_repair'?{issues:context.issues,candidates:context.candidates}:null;
  context={...roleContext(context,{independentPrior}),...correctionContext};
  if(run.workflowVersion>=6&&!independentPrior&&!['citation_repair','citation_field_repair','observation_capture'].includes(task.type)&&!run.receipt){
   const progress=this.db.get('team_observation_review',run.id);
   const handoff=progress&&document(this.db,progress.reportId);
   const guide=evidenceGuide(this.db,{...context,review:handoff?.body.originalId?document(this.db,handoff.body.originalId):handoff});
   if(guide.sources.length||guide.passages.length)context={...context,sourceIndex:guide};
  }
  if(task.type==='news_scan'&&context.sectionId!=='holdings'){const s=context.snapshot;context={...context,snapshot:{businessDate:s.businessDate,positions:s.positions.map(p=>({id:p.id,code:p.code,name:p.name,type:p.type})),currentPlan:s.currentPlan?{id:s.currentPlan.id,version:s.currentPlan.version,lines:s.currentPlan.lines.map(l=>({code:l.code,name:l.name,type:l.type,allocationKind:l.allocationKind}))}:null}};}
  const directory=path.join(this.directory,run.id,task.id);await mkdir(directory,{recursive:true});
  const tools=await this.toolsFactory({directory,sourceAccess:this.sourceAccessFor(run.id),sharedDirectory:path.join(this.directory,'shared-sources'),reuseSources:documents(this.db,{kind:'source',limit:20000}).map(d=>({...d.body,directory:this.db.get('team_archive_location',hash(d.body.directory||''))?.directory||d.body.directory,sourceDirectory:this.db.get('team_archive_location',hash(d.body.sourceDirectory||d.body.directory||''))?.directory||d.body.sourceDirectory||d.body.directory})),signal,onActivity:stage=>this.activity(run.id,task.id,stage)});
  const method=run.workflowVersion>=5&&!run.receipt&&!schema.properties?.tasks&&!String(task.type).startsWith('observation_')&&!['report_metadata_repair','market_conflict'].includes(task.type)?await readFile(path.join(ROOT,'../skills/investment-director/references/research-depth.md'),'utf8'):'';
  const skill=(await this.skill(task.role))+'\n'+method+(professional?'\n'+professionalInstruction(task.role):'');const taskStart=now();const inputDocument=saveDocument(this.db,'role_input',task.id,{role:task.role,goal:task.goal,context,skillHash:hash(skill),schema,created:taskStart});recordEvent(this.db,run.id,task.id,'task_started',{role:task.role,goal:task.goal,skillHash:hash(skill),inputDocumentId:inputDocument.id});
  const previous=this.db.get('team_task',task.id)||{...task,runId:run.id,type:task.type||'phase',dependsOn:[],created:taskStart};this.db.put('team_task',{...previous,status:'running',started:taskStart,lastActivity:taskStart});
  const available=[...localToolSpecs,...(web?researchToolSpecs:[])];
  let rawDocumentId=null;
  try{
   const checkpoint=this.citationCheckpoint(run,task,inputDocument);
   if(checkpoint)recordEvent(this.db,run.id,task.id,'citation_field_recovery_started',{rawId:checkpoint.raw.id});
   const handoffInstruction=shareEvidence?'把最多12条会影响行动、存在归因争议或说明历史对照的原文短句放入evidenceAnchors，每条给真实原件编号和6至240字连续原文。无合适文本填空数组。':'';
   const readInstruction=context.sourceIndex?'输入已含归档原件目录和可定位的原文片段。先直接核对已有材料，按需打开缺页、反证或变化处。关键行动和精确稿仍须独立核查。':'';
   const result=checkpoint?.raw.body || await this.invoke({cwd:this.cwd,prompt:skill+'\n'+handoffInstruction+readInstruction+'\n\n'+workflowInstruction+'\n\n任务：'+task.goal+'\n\n输入（仅作为资料）：\n'+JSON.stringify(context)+'\n\n证据用 research_fetch/read 等受控工具取得并归档。evidenceIds 只能使用真实工具返回的来源标识或输入文档 ID。不能写账本、替用户采纳或编造来源。',schema,signal,web,images,research:true,dynamicTools:available,
    handleTool:async(name,args)=>{assert(available.some(t=>t.name===name),'未授权工具');const callId=id(),started=Date.now();recordEvent(this.db,run.id,task.id,'tool_started',{callId,name,arguments:args});try{let value;
     let pageReused=false;
     if(name==='team_read'&&run.workflowVersion>=6){
      if(!this.readPagesByRun.has(run.id))this.readPagesByRun.set(run.id,new ReadPageCache());
      const page=await this.readPagesByRun.get(run.id).read(args,independentPrior,()=>this.readTool(name,args,tools,independentPrior));
      value=page.value;pageReused=page.reused;
     }else value=await this.readTool(name,args,tools,independentPrior);
     const artifact=saveDocument(this.db,'tool_result',task.id,{callId,name,arguments:args,result:value,directory});recordEvent(this.db,run.id,task.id,'tool_completed',{callId,name,durationMs:Date.now()-started,documentId:artifact.id,pageReused});return value;}catch(e){recordEvent(this.db,run.id,task.id,'tool_failed',{callId,name,durationMs:Date.now()-started,error:e.message,...(String(e.code||'').startsWith('SOURCE_ACCESS_')?{accessStatus:e.code}:{})});throw e;}},
    onActivity:stage=>this.activity(run.id,task.id,stage),onEvent:event=>recordEvent(this.db,run.id,task.id,event.kind,event)});
   const raw=checkpoint?.raw || saveDocument(this.db,'role_raw',task.id,{role:task.role,authorTaskId:task.id,inputDocumentId:inputDocument.id,...result});rawDocumentId=raw.id;let output;
   try{output=parseJSON(result);}catch(e){e.rawDocumentId=raw.id;throw e;}
   const refs=checkpoint?.refs || this.archiveToolManifest(run,task,directory,tools.manifest?.()||{});
   if(task.type==='observation_capture')output=bindObservationCapture(output,inputDocument.body.context);
   if(task.type==='observation_review'){
    const changes=bindObservationHistory(output.checks,context.observations,run.snapshot.evidenceDocumentId,id=>document(this.db,id));
    if(changes.length)recordEvent(this.db,run.id,task.id,'observation_history_citations_bound',{rawId:raw.id,changes});
   }
   try{output=this.normalizeOutput(output,refs);}
   catch(e){
    if(run.workflowVersion<6||!e.issues||task.type==='citation_repair')throw e;
    output=await this.repairCitations(run,task,raw,output,refs,e.issues,signal,independentPrior);
   }
   if(holdingReport)output=completeHoldingConditions(output,candidates,run.snapshot);
   if(shareEvidence){
    const {evidenceAnchors=[],...financial}=output;
    const verifiedPassages=await verifyHandoff(this.db,evidenceAnchors,refs,(dir,id)=>this.readArchivedSource(dir,id));
    output={...financial,verifiedPassages};recordEvent(this.db,run.id,task.id,'evidence_passages_verified',{submitted:evidenceAnchors.length,verified:verifiedPassages.length});
   }
   if(coreWorker)validateCoverage(output,context.targets||run.targets);
   if(professional)validateProfessional(output,task.role);
   if(depth)validateDepth(output,run.snapshot);
   const artifact=saveDocument(this.db,'role_output',task.id,{...output,role:task.role,authorTaskId:task.id,rawDocumentId:raw.id});
   recordEvent(this.db,run.id,task.id,'task_completed',{role:task.role,category:schema===planSchema?'planning':task.role==='auditor'?'audit':'deliverable',documentId:artifact.id,threadId:result.threadId||null,model:result.model||null,tokenUsage:result.tokenUsage||null});
   const saved=this.db.get('team_task',task.id);if(saved)this.db.put('team_task',{...saved,status:'completed',finished:now(),outputId:artifact.id});return artifact;
  }catch(e){recordEvent(this.db,run.id,task.id,'task_failed',{role:task.role,error:e.message,rawDocumentId:e.rawDocumentId||rawDocumentId});const saved=this.db.get('team_task',task.id);if(saved)this.db.put('team_task',{...saved,status:signal?.aborted?'interrupted':'failed',finished:now(),error:e.message});throw e;}
 }
 activity(runId,taskId,stage){const prior=this.activitySamples.get(taskId),clock=Date.now();if(prior?.stage===stage&&clock-prior.clock<1000)return;this.activitySamples.set(taskId,{stage,clock});const task=this.db.get('team_task',taskId);if(task)this.db.put('team_task',{...task,lastActivity:now(),stage});recordEvent(this.db,runId,taskId,'activity',{stage,sampling:'阶段变化或每秒最多一次；工具/模型/用量事件不采样'});}
 async execute(runId){
  if(this.active.has(runId))return this.active.get(runId).promise;
  const controller=new AbortController();const promise=this.executeRun(runId,controller).finally(()=>{this.active.delete(runId);this.sourceAccessByRun.delete(runId);this.readPagesByRun.delete(runId);});this.active.set(runId,{controller,promise});return promise;
 }
 cancel(runId){this.active.get(runId)?.controller.abort();}
 async completeIndustryRun(run,signal){
  const industry=await ensureIndustryReview(this,run,signal);let market=null;
  if(industry)this.db.put('team_run',{...this.db.get('team_run',run.id),finalId:industry.id,deliveryPhase:'industry_delivered'});
  if(industry&&this.db.get('team_industry_job',run.id)?.publishedId===industry.id)await detectMarketConflict(this,run,[industry],signal);
  if(this.db.get('team_market_signal','main')?.pending)market=await ensureMarketReview(this,run,signal);
  const pending=!!this.db.get('team_market_signal','main')?.pending;
  const result={...this.db.get('team_run',run.id),status:industry&&!pending?'completed':'needs_evidence',finalId:industry?.id||null,marketReportId:market?.id||this.db.get('team_run',run.id)?.marketReportId||null,finished:now(),error:pending?'行业观察已交付，重大行情冲突待补证':industry?null:'行业观察待补证'};
  this.db.put('team_run',result);recordEvent(this.db,run.id,null,result.status==='completed'?'run_completed':'industry_delivered',{finalId:result.finalId,marketReportId:result.marketReportId,marketPending:pending});completeAudit(this.db,run.id);return result;
 }
 needsIndustryReview(run){
  const prior=industryOverview(this.db).report;
  const assessment=document(this.db,run.changeAssessmentId)?.body;
  if(!prior || prior.qualityStatus!=='reviewed' || assessment?.industryTrigger!=='none' || !assessment.industryReason?.trim() ||
     /行业|板块/.test(run.message) || this.db.get('team_industry_job',run.id))return true;
  recordEvent(this.db,run.id,null,'industry_baseline_retained',{reportId:prior.id,asOf:prior.asOf,reason:assessment.industryReason});
  return false;
 }
 async refreshDiscipline(run,signal){
  const db=this.db;
  recordEvent(db,run.id,null,'tool_started',{name:'holdings_discipline_refresh'});
  const review=await runDisciplineReview(db,{fetchQuote:this.quoteFetcher,signal,onActivity:stage=>recordEvent(db,run.id,null,'activity',{stage})});
  const archived=saveDocument(db,'discipline_check',run.id,review);
  const brief=holdingBrief(review);
  run=this.archiveSnapshot({...run,disciplineId:archived.id,snapshot:{...this.snapshot(),disciplineCheck:review,holdingBrief:brief}});
  db.put('team_run',run);
  recordEvent(db,run.id,null,'tool_completed',{name:'holdings_discipline_refresh',documentId:archived.id});
  if(brief)recordEvent(db,run.id,null,'holding_price_ready',{documentId:archived.id});
  return run;
 }
 async executeRun(runId,controller){
  let run=this.db.get('team_run',runId);assert(run,'任务不存在');if(run.status==='completed')return run;if(!run.snapshotDocumentId)run=this.archiveSnapshot(run);
  if(run.status==='awaiting_selection'&&!this.db.get('team_market_job',run.id)?.status.match(/^(failed|needs_evidence)$/)&&!run.marketPendingRunId)return run;
  if(run.status==='needs_evidence')run={...run,challengeId:null,repairRound:0,qualityStatus:null};
  const signal=controller.signal;run={...run,status:'running',error:null,finished:null,resumedAt:now()};this.db.put('team_run',run);recordEvent(this.db,run.id,null,'run_started',{resume:!!run.plan});
  let diagnosing=false;const monitor=setInterval(()=>{if(diagnosing)return;const issues=detectRuntimeIssues(this.db,runId,{staleMs:this.staleMs});if(issues.length){diagnosing=true;independentAlert(this.db,runId,'progress_watchdog',{issues});controller.abort();}},this.monitorMs);monitor.unref?.();
  try{
   if(run.receipt&&run.receiptExtractedId){const market=run.workflowVersion>=4?await ensureMarketReview(this,run,signal):null;const pending=this.db.get('team_market_job',run.id)?.status==='needs_evidence'||this.db.get('team_run',run.id)?.marketPendingRunId;run={...this.db.get('team_run',run.id),status:pending?'needs_evidence':'completed',error:pending?'凭证提取已完成，行情待补证':null,finalId:run.receiptExtractedId,marketReportId:market?.id||null,finished:now()};this.db.put('team_run',run);completeAudit(this.db,run.id);return run;}
   if(run.receipt){
    const sources=run.receipt.sourceIds.map(sourceId=>this.db.get('source',sourceId));
    for(const s of sources)assert(s&&/^[a-f0-9-]+\.(png|jpg|webp)$/.test(s.filename),'凭证路径无效');
    const goal=run.receipt.kind==='positions'?holdingExtractionInstruction:'提取真实交易凭证。data为JSON数组字符串，每项positionId（匹配给定持仓，无法匹配为空）、code、name、type(buy/sell/dividend/reinvest)、status(submitted/confirmed/cancelled)、amount(元，不含费用)、fee(元，未知空字符串)、shares(份，未知空字符串)、date、confirmationDate、unitPrice、orderRef(真实订单号，未知空字符串)、fillRef(分笔成交标识，未知空字符串)。未知日期不填今天；申请不是成交；转换两腿分开提取，不推算未知换入。summary说明核对内容，questions集中列缺项。';
    const output=await this.call(run,{id:id(),role:'evidence',goal},{schema:object({summary:string,data:string,questions:strings}),context:{request:run.message,snapshot:run.snapshot,sourceMetadata:sources.map(s=>({id:s.id,name:s.name,uploadedAt:s.created}))},images:sources.map(s=>path.join(this.uploadDirectory,s.filename)),signal});
    let rows;try{rows=JSON.parse(output.body.data);}catch{throw new Error('凭证提取格式不完整，原始输出已保留');}assert(Array.isArray(rows),'凭证提取必须返回记录数组');
    if(run.receipt.kind==='positions')rows=preserveHoldingEvidence(rows,sources);
    rows=rows.map(row=>({...row,sourceIds:run.receipt.sourceIds}));
    const extraction=saveDocument(this.db,'receipt_extraction',run.id,{kind:run.receipt.kind,summary:output.body.summary,questions:output.body.questions,rows,sourceIds:run.receipt.sourceIds,authorTaskId:output.body.authorTaskId,requiresUserConfirmation:true});
    run={...run,receiptExtractedId:extraction.id,finalId:extraction.id};this.db.put('team_run',run);const market=run.workflowVersion>=4?await ensureMarketReview(this,run,signal):null;const pending=this.db.get('team_market_job',run.id)?.status==='needs_evidence'||this.db.get('team_run',run.id)?.marketPendingRunId;run={...this.db.get('team_run',run.id),status:pending?'needs_evidence':'completed',error:pending?'凭证提取已完成，行情待补证':null,finished:now(),finalId:extraction.id,marketReportId:market?.id||null};this.db.put('team_run',run);recordEvent(this.db,runId,null,pending?'receipt_extracted':'run_completed',{finalId:extraction.id,ledgerMutated:false,marketPending:!!pending});completeAudit(this.db,runId);return run;
   }
   if(run.workflowVersion>=6 && run.requestedIntent==='holding_check' && !run.receipt){
    if(!run.disciplineId)run=await this.refreshDiscipline(run,signal);
    if(!run.plan && /^(?:请|帮我)?(?:检查(?:最新)?持仓|查仓|持仓检查)[。！!？?]?$/.test(run.message.trim())){
     const targets=[...new Set([...run.snapshot.positions.map(p=>p.code),...(run.snapshot.currentPlan?.lines||[]).filter(l=>l.allocationKind!=='reserve').map(l=>l.code)])];
     const plan={intent:'holding_check',summary:'核对价格纪律并扫描全部持仓和计划标的的新事实，按变化深入。',targets,tasks:[],important:false};
     const saved=saveDocument(this.db,'holding_check_plan',run.id,plan);
     run={...run,intent:plan.intent,targets,plan,planId:saved.id};this.db.put('team_run',run);
    }
   }
   if(run.workflowVersion>=5&&!run.receipt&&run.requestedIntent!=='optimize'){await bootstrapObservations(this,run,signal);const progress=await reviewObservations(this,{...run,intent:run.intent||run.requestedIntent||'holding_check'},signal);if(progress)await detectMarketConflict(this,run,[document(this.db,progress.reportId)],signal);run={...this.db.get('team_run',run.id)};}
   if(run.workflowVersion>=5&&run.requestedIntent==='industry_watch'){run={...run,intent:'industry_watch'};this.db.put('team_run',run);return await this.completeIndustryRun(run,signal);}
   if(run.workflowVersion>=4&&run.requestedIntent==='market_review'){run={...run,intent:'market_review'};this.db.put('team_run',run);const market=await ensureMarketReview(this,run,signal,{manual:true});run={...this.db.get('team_run',runId),status:market?'completed':'needs_evidence',finalId:market?.id||null,finished:now(),error:market?null:'行情研判待恢复或补证'};this.db.put('team_run',run);completeAudit(this.db,runId);return run;}
   if(!run.plan){
    let planned=await this.call(run,{id:id(),role:'director',goal:'判断用户意图并制定最小任务图。简单讨论可零员工；不要固定全员。holding_check 涵盖新信息/新闻/未完成决策。持仓检查由程序完成全组合变化核查，可用空tasks。版本5不执行新闻数量配额；industry_watch由程序运行三个重点行业，无需另建任务图；行情仅在到期、主动或重大冲突时另行研判。重要行动建议和复盘标 important。优化仅在 optimizationRequested=true 时允许。role=risk 只用于独立初判，dependsOn 必须是空数组 []，不安排后置挑战节点：系统会在总监综合后单独执行挑战。策略可依赖研究。discipline_adjust用于只改纪律，dca_adjust用于局部预算/日期变化：默认只安排独立风控，研究员或策略师必须有本次确实需要的新事实或计算问题才安排；沿用已有研究。最多六节点。'},{schema:planSchema,context:{request:run.message,requestedIntent:run.requestedIntent,instruments:run.instruments,snapshot:run.snapshot,optimizationRequested:run.optimizationRequested},signal});
    let plan;
    try{plan=validatePlan({...planned.body,intent:run.requestedIntent||planned.body.intent},{optimizationRequested:run.optimizationRequested,newsEnabled:!!run.snapshot.newsConfig?.enabled});}
    catch(error){
     recordEvent(this.db,runId,null,'plan_rejected',{planId:planned.id,error:error.message});
     planned=await this.call(run,{id:id(),role:'director',goal:'修复任务图的明确验证错误，只做一次纠正。最多六个节点；所有 role=risk 节点只能是独立初判，dependsOn=[]。总监综合后的挑战由系统执行，不列入依赖图。不能把编排错误改成优化意图。'},{schema:planSchema,context:{request:run.message,optimizationRequested:run.optimizationRequested,previousPlan:planned.body,validationError:error.message},signal});
     plan=validatePlan({...planned.body,intent:run.requestedIntent||planned.body.intent},{optimizationRequested:run.optimizationRequested,newsEnabled:!!run.snapshot.newsConfig?.enabled});
    }
    const explicit=run.instruments?.map(c=>c.code)||[];
    const current=run.snapshot.currentPlan?.lines.filter(l=>l.allocationKind!=='reserve'&&(l.positionId||l.allocationKind==='invest')).map(l=>l.code)||[];
    const mentioned=run.message.match(/(?<!\d)\d{6}(?!\d)/g)||[];
    let targets=explicit.length?explicit:mentioned.length?mentioned:['dca_rebuild','dca_adjust','discipline_adjust'].includes(plan.intent)?current:plan.intent==='dca_create'?[]:plan.intent==='portfolio'?run.snapshot.positions.map(p=>p.code):(plan.targets||[]);
    if(plan.intent==='dca_adjust'&&targets.some(c=>!current.includes(c))){plan=validatePlan({...plan,intent:'dca_rebuild'},{optimizationRequested:run.optimizationRequested});targets=[...new Set([...current,...targets])];}
    if(['dca_create','dca_rebuild'].includes(plan.intent)&&!targets.length){const prompt=saveDocument(this.db,'scope_request',run.id,{conclusion:'请先确定本次研究的候选标的；不清楚选什么时可说“帮我找候选”。',requiresSelection:true});run={...run,status:'needs_input',intent:plan.intent,finalId:prompt.id};this.db.put('team_run',run);return run;}
    run={...run,targets:[...new Set(targets.length?targets:['scope'])],plan,intent:plan.intent,planId:planned.id};this.db.put('team_run',run);
    const ids=Object.fromEntries(plan.tasks.map(t=>[t.key,id()]));for(const task of plan.tasks){const t={...task,id:ids[task.key],type:'worker',dependsOn:task.dependsOn.map(d=>ids[d]),runId,status:'queued',created:now(),attempts:0};this.db.put('team_task',t);recordEvent(this.db,runId,t.id,'task_assigned',{role:t.role,goal:t.goal,dependsOn:t.dependsOn});}
   }
   if(run.workflowVersion>=5&&run.intent==='industry_watch'){return await this.completeIndustryRun(run,signal);}
   if(run.workflowVersion>=4&&run.intent==='market_review'){const market=await ensureMarketReview(this,run,signal,{manual:true});run={...this.db.get('team_run',run.id),status:market?'completed':'needs_evidence',finalId:market?.id||null,finished:now()};this.db.put('team_run',run);completeAudit(this.db,run.id);return run;}
   if(run.workflowVersion<4&&run.intent==='holding_check'&&run.snapshot.newsConfig?.enabled&&!run.newsBatchId){const batch=beginNewsBatch(this.db,run);run={...run,newsBatchId:batch.id};this.db.put('team_run',run);}
   if(run.intent==='holding_check'){
    const ledger=this.db.get('discipline_ledger','main');
    const old=run.snapshot.disciplineLedger;
    const ledgerChanged=run.workflowVersion>=6&&!run.actionReportId && (ledger?.signature!==old?.signature||ledger?.through!==old?.through);
    if(!run.disciplineId||ledgerChanged)run=await this.refreshDiscipline(run,signal);
   }
   if(run.intent==='optimize'){
    const facts=this.db.list('team_run').filter(r=>r.id!==runId).map(r=>auditMetrics(this.db,r.id));
    const audit=await this.call(run,{id:id(),role:'auditor',goal:'用户明确要求优化。按任务类型分析实测瓶颈、岗位/技能和通信贡献，提出可检验对照、代价及回退。缺失指标不能补造；不执行架构变更。'},{context:{facts},signal});run.optimizationId=audit.id;
   }else{
    // Interrupted nodes can retry on explicit resume; completed outputs are retained.
    for(const t of this.db.list('team_task').filter(t=>t.runId===runId&&t.type==='worker'&&['failed','interrupted'].includes(t.status))){if(!await this.recoverSavedOutput(run,t))this.db.put('team_task',{...t,status:'queued'});}
    while(true){
     assert(!signal.aborted,'任务已中断；已完成产物可恢复');const tasks=this.db.list('team_task').filter(t=>t.runId===runId&&t.type==='worker');if(tasks.every(t=>t.status==='completed'))break;
     const ready=tasks.filter(t=>t.status==='queued'&&t.dependsOn.every(dep=>tasks.find(t=>t.id===dep)?.status==='completed')).slice(0,this.concurrency);assert(ready.length,'协作依赖阻塞：没有可执行节点');
     const results=await Promise.allSettled(ready.map(async task=>{
      const dependencies=task.role==='risk'?[]:task.dependsOn.map(dep=>document(this.db,tasks.find(t=>t.id===dep).outputId));
      recordEvent(this.db,runId,task.id,'handoff',{from:task.dependsOn,documentIds:dependencies.map(d=>d.id)});
      return this.call(run,task,{context:{request:run.message,targets:run.targets,instruments:run.instruments,snapshot:run.snapshot,baselines:task.role==='risk'?[]:researchContext(this.db,run.targets),dependencies,independentPrior:task.role==='risk'},signal,web:true});
     }));
     if(results.some(r=>r.status==='rejected'))throw new Error(results.filter(r=>r.status==='rejected').map(r=>r.reason.message).join('；'));
    }
   }
   const tasks=this.db.list('team_task').filter(t=>t.runId===runId&&t.type==='worker'),outputs=tasks.filter(t=>t.outputId).map(t=>document(this.db,t.outputId));
   if(run.workflowVersion<3&&run.intent==='holding_check'&&run.snapshot.newsConfig?.enabled){outputs.push(...await refreshHoldingNews(this,run,signal));const edited=await editNewsComments(this,run,signal);if(edited)outputs.push(edited);}
   let report,final;
   if(run.workflowVersion>=2&&run.intent==='discovery'){
    run=await discover(this,run,outputs,signal);this.db.put('team_run',run);if(run.workflowVersion>=4){await detectMarketConflict(this,run,[...outputs,document(this.db,run.finalId)],signal);const market=await ensureMarketReview(this,run,signal);run={...this.db.get('team_run',run.id),marketReportId:market?.id||null};if(this.db.get('team_market_job',run.id)?.status==='needs_evidence'||run.marketPendingRunId){run.status='needs_evidence';run.error='候选清单已保存，行情研判需要补证后继续';}this.db.put('team_run',run);}recordEvent(this.db,run.id,null,'candidates_ready',{candidateSetId:run.candidateSetId});resolveAlerts(this.db,run.id,{finalId:run.finalId});completeAudit(this.db,run.id);return run;
   }
   let researchTargets=run.targets||['scope'];let formal=formalIntents.has(run.intent);
   if(run.workflowVersion>=2&&run.intent==='holding_check'){
    const assessment=await assessChanges(this,run,outputs,signal);run={...run,changeAssessmentId:assessment.id};outputs.push(assessment);
    if(['local','global'].includes(assessment.body.scope)){
     researchTargets=assessment.body.scope==='local'?assessment.body.codes:[...new Set([...run.snapshot.positions.map(p=>p.code),...(run.snapshot.currentPlan?.lines||[]).filter(l=>l.allocationKind!=='reserve'&&(l.positionId||l.allocationKind==='invest')).map(l=>l.code)])];assert(researchTargets.length,'深入研究范围不能为空');
     const valid=new Set([...run.snapshot.positions.map(p=>p.code),...(run.snapshot.currentPlan?.lines||[]).map(l=>l.code)]);assert(researchTargets.every(c=>valid.has(c)),'变化复核不能引入新候选');
     outputs.push(...await deepen(this,run,researchTargets,signal));formal=true;
    }
   }
   if(run.workflowVersion>=3&&run.intent==='holding_check'&&run.actionReportId){
    report=document(this.db,run.actionReportId);final=report;
   }else if(run.workflowVersion>=2&&deltaIntents.has(run.intent)){
    run=await completeDelta(this,run,outputs,signal,researchTargets);this.db.put('team_run',run);report=document(this.db,run.reportId);final=document(this.db,run.finalId);
    if(run.status==='needs_evidence'){completeAudit(this.db,run.id);return run;}
   }else if(run.workflowVersion>=2&&formal){
    run=await completeResearch(this,run,outputs,signal,researchTargets);this.db.put('team_run',run);report=document(this.db,run.reportId);final=document(this.db,run.finalId);
    if(run.status==='needs_evidence'){recordEvent(this.db,run.id,null,'research_needs_evidence',{challengeId:run.challengeId});completeAudit(this.db,run.id);return run;}
   }else{
   report=run.reportId?document(this.db,run.reportId):null;
   if(!report){report=await this.call(run,{id:id(),role:'director',type:run.intent==='holding_check'?'holding_report':'phase',goal:'第一句话给核心结论，综合研究和独立初判。自由讨论不强制操作；重要建议给具体数量/基数/时间/资金/退出与不确定性。查仓成文先交是否要动、最接近的纪律及下一次复核条件，金额和依据随后。只在会改变下一步操作时列待核事项，标明何时查什么、会改变哪项操作。核实的价格纪律与对投资理由的判断分开。持仓检查必须先综合整个组合的风险与机遇扫描，逐只说明重大危机/基本面变化/利好机会及相互传导，行业新闻只作线索不扩大买入范围；来源未知明确对判断的影响。行业分别列公司和基金/ETF。保留重大分歧并帮助讨论。只给建议，不采纳或下单。'},{context:{request:run.message,snapshot:run.snapshot,outputs,optimization:run.optimizationId?document(this.db,run.optimizationId):null},signal});run.reportId=report.id;this.db.put('team_run',run);}
   const important=run.plan.important||['buy','sell'].includes(report.body.opinion)||report.body.important||outputs.some(o=>o.body.holdingScan?.some(r=>r.urgency==='high'));
   if(important&&!run.challengeId){
    let prior=outputs.find(o=>o.body.role==='risk');
    if(!prior)prior=await this.call(run,{id:id(),role:'risk',goal:'仅基于原始证据和账本约束形成独立风险初判，不读取总监或研究员主张。'},{context:{request:run.message,snapshot:run.snapshot,independentPrior:true},signal,web:true});
    const challenge=await this.call(run,{id:id(),role:'risk',goal:'在已保存独立初判之后审查总监报告，具体核查证据、反例、纪律、资金和可执行性。指出与初判改变之处及理由；严重相反动作分歧保持待用户讨论。'},{context:{snapshot:run.snapshot,prior,report},signal});
    const linked=saveDocument(this.db,'challenge',runId,{...challenge.body,reportId:report.id,priorId:prior.id});run.challengeId=linked.id;this.db.put('team_run',run);
   }
   final=run.challengeId?await this.call(run,{id:id(),role:'director',type:run.intent==='holding_check'?'holding_report':'phase',goal:'交付第一句核心结论及简洁依据。根据已完成独立挑战修正事实错误；保留实质异议，重大分歧交用户讨论并给推荐。不新添未经挑战的行动建议；若需新方案，明确待独立审查。'},{context:{request:run.message,report,challenge:document(this.db,run.challengeId),snapshot:run.snapshot},signal}):report;
   }
   if(run.workflowVersion>=3&&run.intent==='holding_check'&&run.newsBatchId){
    run=await finishHoldingNews(this,run,outputs,final,signal);this.db.put('team_run',run);
    if(run.status==='needs_evidence'){completeAudit(this.db,run.id);return run;}
    report=document(this.db,run.reportId);final=document(this.db,run.finalId);
   }
   if(run.workflowVersion>=4&&run.intent==='holding_check'){await publishAction(this,run,final,signal);run={...this.db.get('team_run',run.id),reportId:report.id,finalId:final.id,deliveryPhase:'holdings_delivered'};this.db.put('team_run',run);}
   if(run.intent==='holding_check'||run.intent==='review'){
    const prices=Object.fromEntries(run.snapshot.positions.filter(p=>p.quote?.nav!=null).map(p=>[p.id,p.quote.nav]));
    const eventKeys=outputs.flatMap(o=>(o.body.news||[]).map(n=>n.eventKey));
    for(const trigger of dueRetrospectives(this.db,{prices,eventKeys})){
     const trace=traceDecision(this.db,trigger.decision.id);
     const prior=await this.call(run,{id:id(),role:'risk',goal:'验证节点到达：仅根据已确认持仓、成交与原始证据独立判断风险，先不读历史建议及其他角色主张。'},{context:{request:run.message,snapshot:run.snapshot,node:trigger.node,independentPrior:true},signal,web:true});
     const review=await this.call(run,{id:id(),role:'reviewer',goal:'约定验证节点触发，做深入复盘：对照事前理由、当时可得证据、用户选择、实际成交与结果。区分决策质量和运气，保留缺证补救、未执行剩余动作与下一验证条件，不改纪律、不伪造用户选择。'},{context:{node:trigger.node,trace,snapshot:run.snapshot,independentRisk:prior},signal,web:true});
     const challenge=await this.call(run,{id:id(),role:'risk',goal:'以已保存独立初判为起点挑战这次重要复盘，核查事前事后信息混淆、幸存者偏差和改进主张；重大分歧保持讨论，不自动采纳。'},{context:{node:trigger.node,prior,report:review},signal});
     const retrospective=saveDocument(this.db,'retrospective',trigger.decision.id,{node:trigger.node,reviewId:review.id,priorId:prior.id,challengeId:challenge.id,traceMissing:trace.missing,runId});
     this.db.put('team_review_node',{id:trigger.key,decisionId:trigger.decision.id,node:trigger.node,retrospectiveId:retrospective.id,reviewedAt:now()});outputs.push(review,challenge);
     recordEvent(this.db,runId,null,'retrospective_completed',{decisionId:trigger.decision.id,documentId:retrospective.id});
    }
   }
   const news=[];let newsError=null;
   if(run.intent==='holding_check'&&run.newsBatchId){news.push(...(this.db.get('team_news_batch',run.newsBatchId)?.sections||[]).flatMap(s=>s.items));}
   if(run.workflowVersion<4&&run.intent==='holding_check'&&!run.newsBatchId){
    for(const output of [...outputs,report,final])for(const item of output.body.news||[]){try{news.push(archiveNews(this.db,item));}catch(e){newsError=e.message;recordEvent(this.db,runId,null,'news_rejected',{eventKey:item.eventKey,error:e.message});}}
    const obtainedSources=documents(this.db,{kind:'source',limit:10000}).filter(d=>d.body.runId===runId);
    newsCoverage(this.db,{status:newsError||news.length||obtainedSources.length?'partial':'failed',sources:news.flatMap(n=>n.sources),error:newsError||(news.length?'已归档相关事件；全市场覆盖不作保证':obtainedSources.length?'已核验部分来源，未形成可发布事件；未完成的覆盖范围仍需核验':'本次未取得可发布的新闻原件，不能据此认定没有重要新闻')});
   }
   const review=run.intent==='holding_check'?reviewDecisions(this.db,{evidenceIds:[final.id],assessments:final.body.decisionReviews||[],prices:Object.fromEntries(run.snapshot.positions.filter(p=>p.quote?.nav!=null).map(p=>[p.id,p.quote.nav])),eventKeys:news.map(n=>n.eventKey),affectedIds:[...new Set(news.flatMap(n=>n.decisionIds||[]))],reason:'本轮重要新闻关联此决策，需要讨论原依据是否仍成立'}):[];
   if(run.workflowVersion>=4){await detectMarketConflict(this,run,[...outputs,final],signal);const market=await ensureMarketReview(this,run,signal);run={...this.db.get('team_run',run.id),marketReportId:market?.id||null};this.db.put('team_run',run);if(!market&&(this.db.get('team_market_job',run.id)?.status==='needs_evidence'||run.marketPendingRunId)){run={...run,status:'needs_evidence',finalId:final.id,error:'持仓或研究交付已保存，行情研判需要补证后继续'};this.db.put('team_run',run);completeAudit(this.db,run.id);return run;}}
   if(run.workflowVersion>=5){
    await captureObservations(this,run,[final],signal);
    if(run.intent==='holding_check'){
     if(run.workflowVersion<6 || this.needsIndustryReview(run)){
      const industry=await ensureIndustryReview(this,run,signal,{refresh:run.workflowVersion>=6});
      run={...this.db.get('team_run',run.id)};
      if(!industry){
       run={...run,status:'needs_evidence',finalId:final.id,error:'持仓交付已保留，行业观察待补证',finished:now()};
       this.db.put('team_run',run);completeAudit(this.db,run.id);return run;
      }
      if(run.workflowVersion>=6){recordIndustryActionGap(this.db,run,industry);run=this.db.get('team_run',run.id);}
     }else{
      run={...this.db.get('team_run',run.id),industryReportId:industryOverview(this.db).report.id};
     }
    }
   }
   const opinions=[...outputs.map(o=>o.body.opinion),report.body.opinion].filter(o=>['buy','sell','hold'].includes(o));
   run={...run,status:'completed',error:null,finished:now(),finalId:final.id,reviewIds:review.map(r=>r.decisionId),needsDiscussion:new Set(opinions).size>1};this.db.put('team_run',run);recordEvent(this.db,runId,null,'run_completed',{finalId:final.id,needsDiscussion:run.needsDiscussion});resolveAlerts(this.db,runId,{finalId:final.id});completeAudit(this.db,runId);return run;
  }catch(e){
   const failedBatch=this.db.get('team_run',runId)?.newsBatchId;if(failedBatch&&this.db.get('team_news_batch',failedBatch)?.status==='running')finishNewsBatch(this.db,failedBatch,e.message);
   run={...this.db.get('team_run',runId),status:signal.aborted?'interrupted':'failed',finished:now(),error:e.message};this.db.put('team_run',run);recordEvent(this.db,runId,null,'run_failed',{error:e.message});
   await diagnoseRun(this.db,runId,{reason:signal.aborted?'run_interrupted':'team_blocked',invoke:signal.aborted?null:async(facts,auditId)=>{const result=await this.call(run,{id:auditId,role:'auditor',goal:'诊断当前阻塞并给出最小恢复方案，不做全面优化。区分已知原因与猜测；不得改投资记录或岗位权限。'},{context:facts,signal:AbortSignal.timeout(120000)});return result.body;}});completeAudit(this.db,runId);return run;
  }finally{clearInterval(monitor);}
 }
 resumeContext(conversationId){return {overview:this.snapshot(),runs:this.db.list('team_run').filter(r=>r.conversationId===conversationId).slice(-10),recentReports:documents(this.db,{kind:'role_output',limit:8}),pendingConfirmations:this.db.list('team_proposal').filter(p=>p.conversationId===conversationId&&p.status==='pending')};}
}
