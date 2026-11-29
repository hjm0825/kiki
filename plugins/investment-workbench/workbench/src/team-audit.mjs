import {readReuseAudit} from './team-read-audit.mjs';
import {id,now} from './core.mjs';
import {events,recordEvent,saveDocument} from './team-domain.mjs';

export function auditMetrics(db,runId){
 const rows=events(db,runId),run=db.get('team_run',runId),tasks=db.list('team_task').filter(t=>t.runId===runId);
 const first=rows.find(e=>e.kind==='task_completed'&&(e.data.category==='deliverable'||!e.data.category&&['researcher','strategist','risk','evidence','reviewer'].includes(e.data.role))),starts=rows.filter(e=>e.kind==='task_started');
 const usage=rows.filter(e=>e.kind==='model_usage'),threads=new Map(),latestThread=new Map();
 for(const e of rows){if(e.kind==='model_thread')latestThread.set(e.task_id,e.data.threadId);if(e.kind==='model_usage')threads.set(e.task_id+':'+(e.data.threadId||latestThread.get(e.task_id)||'unknown'),{taskId:e.task_id,threadId:e.data.threadId||latestThread.get(e.task_id)||null,usage:e.data.tokenUsage});}
 const usageByTask=new Map();const sum=(a={},b={})=>{const out={...a};for(const [k,v] of Object.entries(b||{})){if(k==='modelContextWindow')out[k]=Math.max(Number(out[k])||0,Number(v)||0);else if(typeof v==='number')out[k]=(typeof out[k]==='number'?out[k]:0)+v;else if(v&&typeof v==='object')out[k]=sum(out[k],v);}return out;};
 for(const {taskId,usage:tokens} of threads.values())if(tokens)usageByTask.set(taskId,sum(usageByTask.get(taskId),tokens));
 const durations=tasks.map(t=>({taskId:t.id,role:t.role,status:t.status,waitMs:t.started?Math.max(0,Date.parse(t.started)-Date.parse(t.created)):null,workMs:t.finished&&t.started?Date.parse(t.finished)-Date.parse(t.started):null,attempts:starts.filter(e=>e.task_id===t.id).length,tokenUsage:usageByTask.get(t.id)||null}));
 const elapsedTo=kind=>{const e=rows.find(e=>e.kind===kind);return e&&run?Date.parse(e.at)-Date.parse(run.created):null;};
 const reads=rows.filter(e=>e.kind==='tool_started'&&['research_read','team_read','research_fetch'].includes(e.data.name));
 const keys=reads.map(e=>JSON.stringify([e.data.name,Object.entries(e.data.arguments||{}).sort(([a],[b])=>a.localeCompare(b))]));
 const industryTasks=new Set(tasks.filter(t=>t.type==='industry_challenge').map(t=>t.id));
 const returned=new Set(rows.filter(e=>e.kind==='industry_draft_returned').map(e=>e.data.challengeId));
 if(industryTasks.size){
  const decisions=db.db.prepare("SELECT id,json_extract(body,'$.authorTaskId') task,json_extract(body,'$.disposition') disposition FROM team_documents WHERE kind='challenge' AND entity=?").all(runId);
  for(const d of decisions)if(industryTasks.has(d.task)&&d.disposition&&d.disposition!=='accepted')returned.add(d.id);
 }
 return {readReuse:readReuseAudit(rows,tasks).counts,readPageCacheHits:rows.filter(e=>e.kind==='tool_completed'&&e.data.pageReused).length,industryDraftReturns:returned.size,priceReadyMs:elapsedTo('holding_price_ready'),priceDeliveredMs:elapsedTo('holding_price_delivered'),failedRuns:rows.filter(e=>e.kind==='run_failed').length,citationRepairs:rows.filter(e=>e.kind==='citation_repaired').length,directedSupplements:tasks.filter(t=>t.type==='industry_supplement'||t.type==='supplement').length,repeatedReadRequests:reads.length-new Set(keys).size,runId,taskType:run?.intent||null,eventCount:rows.length,elapsedMs:run?.finished?Date.parse(run.finished)-Date.parse(run.created):null,firstUsefulResultMs:first&&run?Date.parse(first.at)-Date.parse(run.created):null,tasks:durations,usageByThread:[...threads.values()],reworkCategories:{format:rows.filter(e=>['format_repaired','plan_rejected','discovery_returned'].includes(e.kind)).length,research:rows.filter(e=>e.kind==='research_returned').length+returned.size,expression:rows.filter(e=>e.kind==='news_editor_completed').length,publication:rows.filter(e=>e.kind==='holding_action_revised').length},firstActionMs:(()=>{const e=rows.find(e=>e.kind==='holding_action_published');return e&&run?Date.parse(e.at)-Date.parse(run.created):null;})(),toolCalls:rows.filter(e=>e.kind==='tool_started').length,toolFailures:rows.filter(e=>e.kind==='tool_failed').length,sourceAccessDenied:rows.filter(e=>e.kind==='tool_failed'&&(e.data.accessStatus==='SOURCE_ACCESS_DENIED'||e.data.error?.startsWith('不允许访问本机或内网地址'))).length,sourceAccessSkipped:rows.filter(e=>e.kind==='tool_failed'&&e.data.accessStatus==='SOURCE_ACCESS_SKIPPED').length,rework:Math.max(durations.reduce((sum,t)=>sum+Math.max(0,t.attempts-1),0),rows.filter(e=>e.kind==='run_started'&&e.data.resume).length)+rows.filter(e=>e.kind==='plan_rejected').length+returned.size,missingUsage:durations.filter(t=>!t.tokenUsage).map(t=>t.taskId),monetaryCost:null,costNote:'订阅调用；未取得每次调用实际货币费用，不估算为实测',observationGaps:rows.filter(e=>e.kind==='observation_gap'),optimizationRequested:run?.intent==='optimize'};
}
export function independentAlert(db,runId,reason,details={}){
 const key=runId+':'+reason,existing=db.get('team_alert',key);if(existing&&!existing.resolvedAt)return existing;
 const alert={id:key,runId,reason,details,created:now(),route:'direct_to_user',resolvedAt:null};db.put('team_alert',alert);recordEvent(db,runId,null,'independent_alert',{alertId:key,reason,...details});return alert;
}
export function detectRuntimeIssues(db,runId,{clock=Date.now(),staleMs=12*60*1000}={}){
 const tasks=db.list('team_task').filter(t=>t.runId===runId),issues=[];
 for(const t of tasks){
  if(t.status==='running'&&clock-Date.parse(t.lastActivity||t.started)>staleMs)issues.push({type:'no_progress',taskId:t.id,role:t.role,lastActivity:t.lastActivity||t.started,certainty:'observed',cause:'尚待诊断，不把长耗时直接认定为架构问题'});
  if(t.status==='queued'&&t.dependsOn.some(dep=>!tasks.some(other=>other.id===dep)))issues.push({type:'missing_dependency',taskId:t.id,certainty:'confirmed'});
 }
 const run=db.get('team_run',runId);
 const lastHandoff=Math.max(Date.parse(run?.resumedAt||run?.created)||0,...tasks.map(t=>Date.parse(t.finished||t.lastActivity||t.started)||0));
 if(run?.status==='running'&&!tasks.some(t=>['running','queued'].includes(t.status))&&clock-lastHandoff>staleMs)issues.push({type:'director_handoff',certainty:'observed'});
 return issues;
}
export async function diagnoseRun(db,runId,{reason,invoke,taskId=null}={}){
 const auditId=id(),started=Date.now();recordEvent(db,runId,auditId,'audit_started',{reason,mode:'recovery'});
 const facts={reason,metrics:auditMetrics(db,runId),issues:detectRuntimeIssues(db,runId),tasks:db.list('team_task').filter(t=>t.runId===runId).map(({id,role,status,error,attempts})=>({id,role,status,error,attempts}))};
 independentAlert(db,runId,reason,{taskId});
 try{
  const lastFailure=db.get('team_run',runId)?.error;
  const knownCitation=lastFailure?.startsWith('角色引用未归档证据：') && events(db,runId).filter(e=>e.kind==='run_failed' && e.data.error===lastFailure).length===1;
  const response=knownCitation?{conclusion:'提交稿含未通过校验的证据编号',cause:lastFailure,recovery:'从已归档原稿和失败字段定向补证；无法唯一核实的引文保留待核。',requiresArchitectureChange:false}:invoke?await invoke(facts,auditId):{conclusion:'运行异常已留证；等待从检查点恢复',cause:'缺少独立诊断模型结果',recovery:'保留已完成产物，修复失败节点后继续',requiresArchitectureChange:false};
  const report=saveDocument(db,'runtime_audit',runId,{auditId,mode:'recovery',facts,response});recordEvent(db,runId,auditId,'audit_completed',{reportId:report.id,durationMs:Date.now()-started});return report;
 }catch(e){recordEvent(db,runId,auditId,'audit_failed',{error:e.message,durationMs:Date.now()-started});independentAlert(db,runId,'auditor_failed',{error:e.message});return saveDocument(db,'runtime_audit',runId,{auditId,facts,error:e.message,mode:'recovery',recovery:'审计模型不可用，保留独立告警和检查点，不假装已恢复'});}
}
export function completeAudit(db,runId){const run=db.get('team_run',runId);if(run?.status==='completed'){if(!events(db,runId).some(e=>e.kind==='run_completed'))recordEvent(db,runId,null,'run_completed',{finalId:run.finalId||null,marketReportId:run.marketReportId||null,observedStatus:'completed'});resolveAlerts(db,runId,{finalId:run.finalId||null,marketReportId:run.marketReportId||null,status:'completed'});}const metrics=auditMetrics(db,runId);const report=saveDocument(db,'runtime_metrics',runId,metrics);recordEvent(db,runId,null,'audit_summary',{documentId:report.id,optimization:false});return report;}
export function resolveAlerts(db,runId,evidence){for(const a of db.list('team_alert').filter(a=>a.runId===runId&&!a.resolvedAt)){db.put('team_alert',{...a,resolvedAt:now(),resolutionEvidence:evidence});recordEvent(db,runId,null,'alert_resolved',{alertId:a.id,evidence});}}
