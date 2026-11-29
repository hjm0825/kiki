import {holdingActionGaps} from './holding-brief.mjs';
import {addObservation} from './team-observations.mjs';
import {id,now,assert} from './core.mjs';
import {document,documents,saveDocument,recordEvent} from './team-domain.mjs';
import {assessChanges,deepen,completeResearch} from './team-research-workflow.mjs';
import {refreshHoldingNews,editNewsComments} from './team-news.mjs';
const s={type:'string'};
export const actionSchema={type:'object',properties:{headline:s,risk:{type:'string',enum:['none','material','unknown']},opportunity:{type:'string',enum:['none','material','unknown']},decision:{type:'string',enum:['maintain','change','unknown']},action:s,basis:s,evidenceIds:{type:'array',items:s}},required:['headline','risk','opportunity','decision','action','basis','evidenceIds'],additionalProperties:false};
export async function publishAction(runtime,run,report,signal,{revision=false}={}){
 const stored=runtime.db.get('team_run',run.id);
 const existing=documents(runtime.db,{kind:'holding_action_summary',entity:run.id,limit:50}).find(d=>d.body.finalId===report.id);if(existing)return existing;
 const assessment=document(runtime.db,stored.newsAssessmentId||stored.changeAssessmentId);
 const gapSchema={type:'object',properties:{code:s,question:s,deadline:s,consequence:s},required:['code','question','deadline','consequence'],additionalProperties:false};
 const fromReport=Array.isArray(report.body.actionGaps);
 const schema=run.workflowVersion>=6&&!fromReport?{...actionSchema,properties:{...actionSchema.properties,actionGaps:{type:'array',items:gapSchema}},required:[...actionSchema.required,'actionGaps']}:actionSchema;
 const output=await runtime.call(run,{id:id(),type:'action_delivery',role:'director',goal:'将已完成持仓报告压缩为网页行动判断：只判断是否有需要立即改变持仓或定投的重大风险/机遇，无则分别写none。有明确调整才change；无法完成关键核查写unknown。headline一句结论，action一句当前动作，basis一至两句具体依据；不写一般风险清单，不新增事实、数字或建议。actionGaps仅列原报告中会具体改变下一次动作的待核项，给标的代码、何时核对、影响哪个动作；普通研究问题不进首屏，无则空数组。阶段报告已可交付；新版仅按触发条件继续行情研判，旧任务继续其新闻批次。'},{schema,context:{report,assessment,revision,challenge:stored.challengeId?document(runtime.db,stored.challengeId):null},signal});
 const b=run.workflowVersion>=6?{...output.body,actionGaps:holdingActionGaps(fromReport?report.body.actionGaps:output.body.actionGaps,run.snapshot?.positions,run.snapshot?.currentPlan)}:output.body;assert(['none','material','unknown'].includes(b.risk)&&['none','material','unknown'].includes(b.opportunity)&&['maintain','change','unknown'].includes(b.decision),'行动摘要裁决无效');for(const k of ['headline','action','basis'])assert(b[k]?.trim(),'行动摘要缺少'+k);
 if(assessment?.body.scope==='unknown')assert(b.decision==='unknown','关键复核未知不得发布维持/调整的确定裁决');
 if(b.decision==='maintain')assert(b.risk==='none'&&b.opportunity==='none','重大行动信号不能同时判无需调整');
 if(b.decision==='change'){const challenge=document(runtime.db,stored.challengeId);assert(challenge?.body.reportId===report.id&&challenge.body.disposition==='accepted','调整建议须完成当前报告独立复核');}
 const prior=documents(runtime.db,{kind:'holding_action_summary',entity:run.id,limit:1})[0];
 const summary=saveDocument(runtime.db,'holding_action_summary',run.id,{...b,runId:run.id,finalId:report.id,evidenceIds:[...new Set([report.id,...b.evidenceIds])],summaryOutputId:output.id,revision,previousSummaryId:prior?.id||null,phase:'holdings_delivered'});
 runtime.db.put('team_run',{...stored,actionReportId:report.id,actionChallengeId:stored.challengeId||null,actionSummaryId:summary.id,actionPublishedAt:now(),deliveryPhase:'holdings_delivered'});
 recordEvent(runtime.db,run.id,null,revision?'holding_action_revised':'holding_action_published',{documentId:summary.id,reportId:report.id,headline:b.headline,action:b.action,basis:b.basis,remaining:run.workflowVersion>=4?'market_if_due':'news'});return summary;
}
// A reviewed late fact can invalidate an earlier all-clear before the next trade.
export function recordIndustryActionGap(db,run,industry){
 const gaps=industry.body.actionGaps;
 if(!gaps?.length||!run.actionReportId||run.actionIndustryId===industry.id)return;
 db.atomic(()=>{
  const summary=saveDocument(db,'holding_action_summary',run.id,{
   runId:run.id,finalId:run.actionReportId,industryId:industry.id,previousSummaryId:run.actionSummaryId,
   decision:'unknown',risk:'unknown',opportunity:'unknown',headline:'行业复核发现会影响下一步操作的新证据',
   action:'先核对'+[...new Set(gaps.map(g=>g.code))].join('、')+'的行动条件。',basis:gaps.map(g=>g.consequence).join(' '),
   actionGaps:holdingActionGaps([...((run.actionSummaryId&&document(db,run.actionSummaryId))?.body.actionGaps||[]),...gaps]),evidenceIds:[...new Set([run.actionReportId,industry.id,...gaps.flatMap(g=>g.evidenceIds)])],revision:true
  });
  for(const gap of gaps)addObservation(db,{key:gap.question,entity:gap.code,title:gap.question,thesis:gap.consequence,why:gap.consequence,condition:gap.question,nextDate:'',nextEvent:gap.deadline,evidenceIds:gap.evidenceIds},{runId:run.id,reportId:industry.id});
  db.put('team_run',{...run,actionSummaryId:summary.id,actionIndustryId:industry.id});
  recordEvent(db,run.id,null,'holding_action_revised',{documentId:summary.id,reportId:run.actionReportId,industryId:industry.id,decision:'unknown'});
 });
}
export async function finishHoldingNews(runtime,run,outputs,report,signal){
 await publishAction(runtime,run,report,signal);
 let stored=runtime.db.get('team_run',run.id);runtime.db.put('team_run',{...stored,deliveryPhase:'news_collecting'});
 outputs.push(...await refreshHoldingNews(runtime,stored,signal));
 const collected=runtime.db.get('team_news_batch',stored.newsBatchId);
 if(collected.sections.some(s=>s.status!=='complete')&&!stored.newsSupplementAttempted){runtime.db.put('team_run',{...runtime.db.get('team_run',run.id),newsSupplementAttempted:true});outputs.push(...await refreshHoldingNews(runtime,stored,signal,{retryPartial:true}));}
 const edited=await editNewsComments(runtime,stored,signal);if(edited)outputs.push(edited);
 stored=runtime.db.get('team_run',run.id);
 const assessment=await assessChanges(runtime,stored,outputs,signal,{phase:'news'});outputs.push(assessment);
 if(['local','global'].includes(assessment.body.scope)&&!stored.newsResearchComplete){
  if(!stored.newsResearchStarted){
   saveDocument(runtime.db,'holding_action_summary',run.id,{runId:run.id,finalId:stored.actionReportId,risk:'unknown',opportunity:'unknown',decision:'unknown',headline:'发现可能改变行动的新情况，正在重点复核',action:'等待本次重点复核结论。',basis:assessment.body.reason,evidenceIds:[stored.actionReportId,assessment.id],revision:true});
   recordEvent(runtime.db,run.id,null,'holding_action_review_started',{assessmentId:assessment.id,previousReportId:stored.actionReportId,reason:assessment.body.reason});
   runtime.db.put('team_run',{...runtime.db.get('team_run',run.id),newsResearchStarted:true,previousActionReportId:stored.actionReportId,reportId:null,challengeId:null,repairRound:0});
  }
  const targets=assessment.body.scope==='local'?assessment.body.codes:[...new Set([...run.snapshot.positions.map(p=>p.code),...(run.snapshot.currentPlan?.lines||[]).filter(l=>l.allocationKind!=='reserve').map(l=>l.code)])];
  const allowed=new Set([...run.snapshot.positions.map(p=>p.code),...(run.snapshot.currentPlan?.lines||[]).map(l=>l.code)]);assert(targets.length&&targets.every(c=>allowed.has(c)),'新闻变化研究范围无效');
  outputs.push(...await deepen(runtime,stored,targets,signal,{phase:'news'}));
  stored=await completeResearch(runtime,runtime.db.get('team_run',run.id),outputs,signal,targets);runtime.db.put('team_run',stored);
  if(stored.status==='needs_evidence'){
   saveDocument(runtime.db,'holding_action_summary',run.id,{runId:run.id,finalId:stored.actionReportId,risk:'unknown',opportunity:'unknown',decision:'unknown',headline:'新闻发现可能改变行动的新情况，正在补充核验',action:'查看本次对话的复核进展。',basis:assessment.body.reason,evidenceIds:[stored.actionReportId,assessment.id],revision:true});
   return stored;
  }
  report=document(runtime.db,stored.finalId);await publishAction(runtime,stored,report,signal,{revision:true});runtime.db.put('team_run',{...runtime.db.get('team_run',run.id),newsResearchComplete:true});
 }else if(assessment.body.scope==='unknown'){
  report=assessment; // The final conversational/plan review must retain the unresolved late fact, not the earlier all-clear.
  saveDocument(runtime.db,'holding_action_summary',run.id,{runId:run.id,finalId:stored.actionReportId,risk:'unknown',opportunity:'unknown',decision:'unknown',headline:'后续消息的关键影响尚待核实',action:'按本次对话列明的缺项继续复核。',basis:assessment.body.reason,evidenceIds:[stored.actionReportId,assessment.id],revision:true});
  recordEvent(runtime.db,run.id,null,'holding_action_revised',{reportId:stored.actionReportId,assessmentId:assessment.id,decision:'unknown',reason:assessment.body.reason});
 }
 runtime.db.put('team_run',{...runtime.db.get('team_run',run.id),deliveryPhase:runtime.db.get('team_news_batch',stored.newsBatchId)?.status==='complete'?'news_reviewed':'news_partial',newsRemaining:runtime.db.get('team_news_batch',stored.newsBatchId)?.sections.filter(s=>s.items.length<s.target).map(s=>({sectionId:s.id,missing:s.target-s.items.length,note:s.note}))||[]});
 return {...runtime.db.get('team_run',run.id),reportId:report.id,finalId:report.id};
}
