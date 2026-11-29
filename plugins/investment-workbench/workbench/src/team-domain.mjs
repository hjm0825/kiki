import {observationOverview} from './team-observations.mjs';
import {industryOverview} from './team-industry.mjs';
import {marketOverview} from './team-market.mjs';
import {currentNews} from './team-news.mjs';
import {isInvestment,activeMonthlyPlan,monthlyOverview,validateMonthlyResearch,activateMonthly,validateMonthlyTrade,bindMonthlyReceipts,resolvedPlan,resolvedPolicy} from './team-monthly.mjs';
import {ensureTeamTables} from './team-schema.mjs';
import {id,now,today,hash,assert,clone,fixed} from './core.mjs';
import {savePlanDraft} from './planning.mjs';
import {saveDisciplinePolicy} from './discipline-review.mjs';
import {currentHoldingBrief,holdingActionGaps} from './holding-brief.mjs';
import {disciplineCards,validateDisciplineText} from './team-discipline.mjs';

const businessKinds=['team_portfolio_roles','position','trade','rule','settings','plan','discipline_policy','discipline_ledger','team_decision','team_discipline','team_settings','team_monthly_plan','team_plan_binding'];
const terminal=new Set(['completed','cancelled']);
export function businessVersion(db){return hash(businessKinds.map(kind=>[kind,db.list(kind)]));}
export function initTeam(db){
 ensureTeamTables(db.db);
 return db;
}
export function saveDocument(db,kind,entity,body){
 assert(typeof kind==='string'&&kind&&typeof entity==='string'&&entity,'文档类型和关联对象不能为空');
 const version=Number(db.db.prepare('SELECT COALESCE(MAX(version),0)+1 v FROM team_documents WHERE kind=? AND entity=?').get(kind,entity).v);
 const doc={id:id(),kind,entity,version,created:now(),body:clone(body),digest:hash(body)};
 db.db.prepare('INSERT INTO team_documents VALUES(?,?,?,?,?,?,?)').run(doc.id,kind,entity,version,doc.created,JSON.stringify(body),doc.digest);
 return doc;
}
export function document(db,docId){const r=db.db.prepare('SELECT * FROM team_documents WHERE id=?').get(docId);return r?{...r,body:JSON.parse(r.body)}:null;}
export function documents(db,{kind,entity,query='',limit=100}={}){
 const rows=db.db.prepare('SELECT * FROM team_documents WHERE (? IS NULL OR kind=?) AND (? IS NULL OR entity=?) AND instr(body,?)>0 ORDER BY rowid DESC LIMIT ?').all(kind||null,kind||null,entity||null,entity||null,String(query),Math.min(500,Math.max(1,Number(limit)||100)));
 return rows.map(r=>({...r,body:JSON.parse(r.body)}));
}
export function recordEvent(db,runId,taskId,kind,data={}){
 // Credentials and private reasoning are never valid event fields.
 const body=JSON.stringify(data,(key,value)=>/token|password|authorization|secret|reasoningContent/i.test(key)&&!/tokens|tokenUsage/i.test(key)?'[redacted]':value);
 const at=now();const r=db.db.prepare('INSERT INTO team_events(run_id,task_id,kind,at,body) VALUES(?,?,?,?,?)').run(runId,taskId||null,kind,at,body);
 return {seq:Number(r.lastInsertRowid),runId,taskId,kind,at};
}
export function events(db,runId){return db.db.prepare('SELECT * FROM team_events WHERE run_id=? ORDER BY seq').all(runId).map(r=>({...r,data:JSON.parse(r.body),body:undefined}));}

function nonempty(value,label){assert(typeof value==='string'&&value.trim(),label+'不能为空');return value.trim();}
function isoDate(value,label){assert(/^\d{4}-\d{2}-\d{2}$/.test(value||'')&&!Number.isNaN(Date.parse(value))&&new Date(value).toISOString().slice(0,10)===value,label+'日期无效');return value;}
function refsAvailable(db,refs){assert(Array.isArray(refs)&&refs.length>0,'至少关联一项事前证据');for(const ref of refs)assert(document(db,ref),'关联文档不存在：'+ref);}

export function saveRecommendation(db,input){
 nonempty(input.conclusion,'建议结论');nonempty(input.uncertainty,'关键不确定性');refsAvailable(db,input.evidenceIds);
 if(input.important!==false||input.reportId&&document(db,input.reportId)?.body.sections){
  const report=document(db,input.reportId),challenge=document(db,input.challengeId);
  assert(report&&challenge&&challenge.kind==='challenge','重要建议需要报告和独立挑战');
  assert(report.body.authorTaskId&&challenge.body.authorTaskId&&report.body.authorTaskId!==challenge.body.authorTaskId,'原作者不能独自审核自己的结论');
  assert(challenge.body.reportId===input.reportId,'挑战不属于当前报告版本');
  if(report.body.sections)assert(challenge.body.disposition==='accepted','正式报告尚未完成独立复核');
 }
 return saveDocument(db,'recommendation',input.entity||id(),{...input,status:'discussing'});
}

function validateDecision(db,input){
 const recommendation=document(db,input.recommendationId);assert(recommendation?.kind==='recommendation','须引用已留档建议');
 assert(['buy','sell','dividend','reinvest','hold'].includes(input.action),'决策动作无效');
 if(input.positionId)assert(db.get('position',input.positionId),'决策持仓不存在');
 else{assert(input.action==='buy'&&/^\d{6}$/.test(input.instrument?.code||'')&&['fund','etf','stock'].includes(input.instrument?.type),'未持有标的须明确代码、类型和买入方向');nonempty(input.instrument.name,'产品名称');}
 const report=document(db,recommendation.body.reportId);if(input.action==='buy'&&report?.body.sections){const code=input.positionId?db.get('position',input.positionId).code:input.instrument.code;assert(report.body.coverage?.some(c=>c.code===code&&c.status==='include'),'本次研究未纳入该标的，不能据此采纳买入');}
 assert(['amount','shares'].includes(input.unit),'决策数量单位无效');
 const quantity=fixed(input.quantity,input.unit==='shares'?6:2);assert(quantity>0||input.action==='hold','决策数量须大于0');
 nonempty(input.rationale,'决策依据');nonempty(input.uncertainty,'关键不确定性');nonempty(input.executionCondition,'执行时间或条件');
 assert(Array.isArray(input.nodes)&&input.nodes.length>0,'需约定复盘验证节点');
 for(const node of input.nodes){assert(['date','price','event'].includes(node.type),'验证节点类型无效');nonempty(node.description,'验证节点说明');if(node.type==='date')isoDate(node.date,'验证节点');if(node.type==='price'){assert(['gte','lte'].includes(node.operator),'价格比较方向无效');assert(Number.isFinite(node.value)&&node.value>0,'价格节点阈值无效');}if(node.type==='event')nonempty(node.eventKey,'公告事件标识');}
 if(input.dueDate)isoDate(input.dueDate,'执行');
 assert(!input.decisionKind||input.decisionKind==='ordinary','持续定投请确认整份月度计划');
 return {...clone(input),decisionKind:'ordinary',quantity,executed:0,status:'pending',reviewStatus:'unchecked',created:now(),recommendationId:recommendation.id};
}


function disciplineMonthlyMeta(db,active,input){
 if(!active?.adoption||active.adoption.legacy)return null;
 let disciplineReportId=active.adoption.disciplineReportId||null,disciplineChallengeId=active.adoption.disciplineChallengeId||null;
 if(input.disciplineReportId||input.disciplineChallengeId){
  const report=document(db,input.disciplineReportId),challenge=document(db,input.disciplineChallengeId);
  assert(report&&challenge?.kind==='challenge'&&challenge.body.reportId===report.id&&challenge.body.disposition==='accepted','纪律报告尚未通过对应独立复核');
  const authorTaskId=report.body.authorTaskId;
  const origin=report.body.rawDocumentId&&document(db,report.body.rawDocumentId);
  const provenance=report.body.provenance;
  const reviewTask=challenge.body.authorTaskId&&db.get('team_task',challenge.body.authorTaskId);
  const reviewedRun=db.list('team_run').find(r=>r.finalId===report.id&&r.challengeId===challenge.id&&r.qualityStatus==='reviewed');
  const conversationDirector=report.kind==='report'&&report.body.role==='director'&&provenance?.author==='当前对话投资总监'&&provenance.conversationId&&reviewedRun?.conversationId===provenance.conversationId&&origin?.kind==='director_revision_original'&&origin.body.provenance?.conversationId===provenance.conversationId&&reviewTask?.role==='risk'&&reviewTask.status==='completed'&&reviewTask.runId===reviewedRun.id;
  assert(challenge.body.authorTaskId&&(authorTaskId&&authorTaskId!==challenge.body.authorTaskId||conversationDirector),'纪律报告须独立复核');
  disciplineReportId=report.id;disciplineChallengeId=challenge.id;
 }
 return {reportId:active.adoption.reportId,challengeId:active.adoption.challengeId,baselineId:active.adoption.baselineId,
  effectiveFrom:today(),disciplineReportId,disciplineChallengeId,disciplineEvidenceIds:input.evidenceIds};
}

export function prepareChange(db,kind,input,{conversationId,messageId,summary,ttlMs=24*60*60*1000}={}){
 nonempty(conversationId,'对话标识');nonempty(messageId,'消息标识');nonempty(summary,'展示给用户的变更摘要');
 let payload;
 if(kind==='new_position_trade'){
  assert(input.trade?.type==='buy'&&input.trade.status==='confirmed','新持仓入账须为已确认买入凭证');
  const positionPreview=db.preview('positions',[{...input.position,shares:'0',value:'0',cost:'0',asOf:input.trade.confirmationDate||input.trade.date}]);
  const position=positionPreview.rows[0];db.db.exec('SAVEPOINT team_prepare_new');
  try{db.put('position',position);const row=linkDecisionRows(db,[{...input.trade,positionId:position.id}])[0];const tradePreview=db.preview('trades',[row]);tradePreview.rows[0]=preserveTradeLinks(db,tradePreview.rows[0],row);payload={positionPreview,tradePreview};}
  finally{db.db.exec('ROLLBACK TO team_prepare_new');db.db.exec('RELEASE team_prepare_new');}
 }else if(['positions','trades','conversion'].includes(kind)){
  if(kind==='conversion'){
   assert(input.rows?.length===2&&input.rows.some(r=>r.type==='sell')&&input.rows.some(r=>r.type==='buy'),'转换须同时提供转出与转入的实际凭证');
   assert(input.rows[0].positionId!==input.rows[1].positionId&&input.rows.every(r=>r.status==='confirmed'),'转换须属于不同持仓且两腿已确认');
  }
  const rows=kind==='positions'?input.rows:linkDecisionRows(db,input.rows);
  payload=db.preview(kind==='positions'?'positions':'trades',rows);
  if(kind!=='positions')payload.rows=payload.rows.map((row,i)=>{
   return preserveTradeLinks(db,row,rows[i]);
  });
 }else if(kind==='decision_adopt')payload=validateDecision(db,input);
 else if(kind==='decision_update'){
  const current=db.get('team_decision',input.id);assert(current&&!terminal.has(current.status),'决策不存在或已结束');
  assert(['pending','deferred','cancelled','submitted','awaiting_receipt'].includes(input.status),'不能无凭证声明已执行');
  nonempty(input.reason,'变更原因');if(input.followUpDate)isoDate(input.followUpDate,'跟进');
  payload={before:current,after:{...current,status:input.status,reason:input.reason,followUpDate:input.followUpDate||null}};
  if(input.replacement){const next=validateDecision(db,{...current,...input.replacement,quantity:input.replacement.quantity??String(current.quantity/10**(current.unit==='shares'?6:2))});assert(next.quantity>=current.executed,'新目标不能低于已经执行量');payload.after={...next,id:current.id,executed:current.executed,status:input.status,reason:input.reason,created:current.created};}
 }else if(kind==='portfolio_roles'){
  nonempty(input.reason,'角色安排理由');refsAvailable(db,input.evidenceIds);const codes=new Set([...db.list('position').map(p=>p.code),...(activeMonthlyPlan(db)?.lines||[]).map(l=>l.code)]);assert(Array.isArray(input.rows)&&input.rows.length&&new Set(input.rows.map(r=>r.code)).size===input.rows.length,'组合角色重复或为空');for(const r of input.rows){assert(codes.has(r.code)&&['core','satellite'].includes(r.role)&&['防守','增长','防守兼增长'].includes(r.attribute),'角色对象或分类无效');nonempty(r.rationale,'组合角色理由');}payload={rows:input.rows.map(r=>({code:r.code,role:r.role,attribute:r.attribute,rationale:r.rationale})),reason:input.reason,evidenceIds:input.evidenceIds};
 }else if(kind==='discipline'||kind==='monthly_plan'){
  nonempty(input.reason,'纪律变更理由');refsAvailable(db,input.evidenceIds);assert(input.plan&&input.policy,'纪律变更须提供同一版本的完整计划与计算参数');
  const originalAtomic=db.atomic;db.db.exec('SAVEPOINT team_validate_discipline');db.atomic=fn=>fn();
  try{const plan=savePlanDraft(db,input.plan),policy=saveDisciplinePolicy(db,{...input.policy,planId:plan.id});validateDisciplineText(plan,policy);const active=activeMonthlyPlan(db);const signature=p=>JSON.stringify({budget:p.monthlyBudget,day:p.investmentDay,lines:p.lines.filter(l=>l.allocationKind==='invest'||!l.allocationKind&&l.positionId).map(l=>[l.code,l.amount]).sort()});const needsResearch=kind==='monthly_plan'||active&&signature(active)!==signature(plan);const monthly=needsResearch?validateMonthlyResearch(db,plan,input):disciplineMonthlyMeta(db,active,input);payload={plan,policy,cards:disciplineCards(plan,policy,input),reason:input.reason,evidenceIds:input.evidenceIds,monthly};}
  finally{db.atomic=originalAtomic;db.db.exec('ROLLBACK TO team_validate_discipline');db.db.exec('RELEASE team_validate_discipline');}
 }else throw new Error('未支持的业务变更类型');
 const proposal={id:id(),kind,payload,summary,conversationId,messageId,baseVersion:businessVersion(db),created:now(),expires:new Date(Date.now()+ttlMs).toISOString(),status:'pending'};
 proposal.digest=hash({kind,payload,summary,baseVersion:proposal.baseVersion,conversationId,messageId});db.put('team_proposal',proposal);return proposal;
}

export function confirmChange(db,proposalId,{digest,conversationId,messageId,userText}={}){
 const p=db.get('team_proposal',proposalId);assert(p,'预览不存在');
 assert(p.digest===digest&&p.conversationId===conversationId,'确认与原对话或变更内容不匹配');nonempty(messageId,'确认消息标识');nonempty(userText,'用户确认原话');
 assert(messageId!==p.messageId,'不能把待确认提案本身作为用户确认');
 if(p.status==='committed')return p.receipt;
 assert(p.status==='pending'&&Date.parse(p.expires)>Date.now(),'预览已过期，请重新核对');assert(p.baseVersion===businessVersion(db),'业务记录已变化，请重新预览');
 // One transaction includes the receipt, business writes and provenance. Nested legacy atomic uses a savepoint.
 return db.atomic(()=>{
  let result;
  if(['positions','trades','conversion','new_position_trade'].includes(p.kind)){
   const preview={...(p.kind==='new_position_trade'?p.payload.tradePreview:p.payload),revision:db.revision()};
   const atomic=db.atomic;db.atomic=fn=>{db.db.exec('SAVEPOINT team_ledger');try{const r=fn();db.db.exec('RELEASE team_ledger');return r;}catch(e){db.db.exec('ROLLBACK TO team_ledger');db.db.exec('RELEASE team_ledger');throw e;}};
   try{
    if(p.kind==='new_position_trade')db.commitPreview({...p.payload.positionPreview,revision:db.revision()},p.id+':position');
    result=db.commitPreview(preview,p.id);
    bindMonthlyReceipts(db,preview.rows);
    const active=activeMonthlyPlan(db),effectivePolicy=resolvedPolicy(db,db.get('discipline_policy','main'));if(active&&effectivePolicy?.planId===active.id)for(const card of disciplineCards(active,effectivePolicy,{reason:'已确认计划与首次真实成交衔接'})){if(!db.get('team_discipline',card.positionId)){const version=saveDocument(db,'discipline',card.positionId,card);db.put('team_discipline',{...card,versionId:version.id});}}
    for(const row of preview.rows.filter(r=>r.decisionId)){const d=db.get('team_decision',row.decisionId);if(!d.positionId){const updated={...d,positionId:row.positionId};const version=saveDocument(db,'decision',d.id,updated);db.put('team_decision',{...updated,versionId:version.id});}}
   }finally{db.atomic=atomic;}
   reconcileDecisions(db);
  }else if(p.kind==='decision_adopt'){
   const decision={...p.payload,id:p.id,adoptedAt:now(),confirmation:{conversationId,messageId,userText}};
   const version=saveDocument(db,'decision',decision.id,decision);db.put('team_decision',{...decision,versionId:version.id});result={decisionId:decision.id};
  }else if(p.kind==='decision_update'){
   const updated={...p.payload.after,updatedAt:now(),confirmation:{conversationId,messageId,userText}};
   const version=saveDocument(db,'decision',updated.id,updated);db.put('team_decision',{...updated,versionId:version.id});result={decisionId:updated.id};
  }else if(p.kind==='portfolio_roles'){
   const roles={id:'main',...p.payload,confirmedAt:now(),confirmation:{conversationId,messageId,userText}};const version=saveDocument(db,'portfolio_roles','main',roles);db.put('team_portfolio_roles',{...roles,versionId:version.id});result={versionId:version.id};
  }else if(p.kind==='discipline'||p.kind==='monthly_plan'){
   const {plan,policy,cards}=p.payload;const monthlyVersion=p.payload.monthly?activateMonthly(db,plan,p.payload.monthly,{conversationId,messageId,userText}):null;db.put('plan',plan);db.put('discipline_policy',policy);
   const versions=[];for(const card of cards){const version=saveDocument(db,'discipline',card.positionId,{...card,confirmation:{conversationId,messageId,userText}});db.put('team_discipline',{...card,versionId:version.id});versions.push(version.id);}
   db.put('team_settings',{id:'main',monthlyBudget:plan.monthlyBudget,reserve:plan.lines.filter(l=>!isInvestment(l)).map(l=>l.amount/100+'元/月：'+l.name+'，仅预留不买。').join('；'),sourcePlanId:plan.id});
   db.audit('discipline_bundle',plan.id,{policy,confirmation:{conversationId,messageId,userText}});result={planId:plan.id,policyVersion:policy.version,versionIds:versions,monthlyVersionId:monthlyVersion?.id||null};
  }
  const receipt={proposalId:p.id,result,confirmedAt:now(),conversationId,messageId,userText,digest};
  saveDocument(db,'confirmation',p.id,receipt);db.put('team_proposal',{...p,status:'committed',receipt});return receipt;
 });
}

export function reconcileDecisions(db){
 for(const d of db.list('team_decision').filter(d=>!terminal.has(d.status))){
  const trades=db.list('trade').filter(t=>t.decisionId===d.id&&t.status==='confirmed');
  const executed=trades.reduce((sum,t)=>sum+(d.unit==='shares'?t.shares:t.type==='buy'?t.amount+t.fee:t.amount-t.fee),0);
  if(executed!==d.executed){const updated={...d,executed,status:executed>=d.quantity?'completed':executed>0?'partial':d.status,updatedAt:now()};const v=saveDocument(db,'decision',d.id,updated);db.put('team_decision',{...updated,versionId:v.id});}
 }
}
function preserveTradeLinks(db,row,input){
 const keys=['decisionId','monthlyPlanId','planLineId','planPeriod'];const previous=db.get('trade',row.id);
 for(const key of keys){if(previous?.[key])assert(!input[key]||previous[key]===input[key],'已有订单的执行关联不同，须单独核对');if(input[key]){assert(!previous||previous[key]===input[key],'已有订单不可静默新增执行关联');row[key]=input[key];}else if(previous?.[key])row[key]=previous[key];}
 return row;
}
export function linkDecisionRows(db,rows){
 return rows.map(row=>{validateMonthlyTrade(db,row);if(!row.decisionId)return row;const d=db.get('team_decision',row.decisionId);assert(d&&!terminal.has(d.status),'成交关联决策不存在或已结束');const p=db.get('position',row.positionId);assert((row.positionId===d.positionId||!d.positionId&&p?.code===d.instrument?.code&&p?.type===d.instrument?.type)&&row.type===d.action,'成交与决策标的或方向不匹配');return row;});
}
export function dueRetrospectives(db,{asOf=today(),prices={},eventKeys=[]}={}){
 const results=[];for(const decision of db.list('team_decision').filter(d=>d.status!=='cancelled'))for(const node of decision.nodes||[]){
  const key=hash({decisionId:decision.id,node});if(db.get('team_review_node',key))continue;
  const triggered=node.type==='date'?node.date<=asOf:node.type==='event'?eventKeys.includes(node.eventKey):prices[decision.positionId]!=null&&(node.operator==='gte'?prices[decision.positionId]>=node.value:prices[decision.positionId]<=node.value);
  if(triggered)results.push({key,decision,node});
 }return results;
}

export function reviewDecisions(db,{asOf=today(),evidenceIds=[],affectedIds=[],assessments=[],reason='新信息需与原依据核对',prices={},eventKeys=[]}={}){
 const results=[];
 for(const d of db.list('team_decision').filter(d=>!terminal.has(d.status))){
  const triggered=d.nodes.filter(n=>n.type==='date'?n.date<=asOf:n.type==='event'?eventKeys.includes(n.eventKey):prices[d.positionId]!=null&&(n.operator==='gte'?prices[d.positionId]>=n.value:prices[d.positionId]<=n.value));
  const assessment=assessments.find(a=>a.decisionId===d.id),affected=affectedIds.includes(d.id)||assessment?.status==='needs_review';
  if(assessment){assert(['valid','needs_review','unknown'].includes(assessment.status),'决策复核状态无效');nonempty(assessment.reason,'复核依据');if(assessment.status==='valid')refsAvailable(db,assessment.evidenceIds);}
  const review={decisionId:d.id,asOf,evidenceIds:assessment?.evidenceIds||evidenceIds,remaining:Math.max(0,d.quantity-d.executed),reviewStatus:affected?'needs_review':assessment?.status==='valid'?'reviewed':d.reviewStatus==='needs_review'?'needs_review':'unchecked',reason:affected?assessment?.reason||reason:assessment?.reason||'尚未完成原依据逐项复核，不把未检出变化视为执行条件通过',notDue:!!d.dueDate&&d.dueDate>asOf,askExecution:d.status!=='deferred'?!!d.dueDate&&d.dueDate<=asOf:!!d.followUpDate&&d.followUpDate<=asOf,triggeredNodes:triggered};
  const v=saveDocument(db,'decision_review',d.id,review);db.put('team_decision',{...d,reviewStatus:review.reviewStatus,reviewDate:asOf,reviewReason:review.reason,reviewId:v.id});results.push(review);
 }
 return results;
}

export function archiveNews(db,input){
 nonempty(input.eventKey,'事件标识');nonempty(input.title,'新闻标题');nonempty(input.fact,'原始事件');nonempty(input.comment,'新闻评论');nonempty(input.transmission,'关联传导');isoDate(input.date,'新闻');
 assert(['direct','indirect','industry'].includes(input.relevance),'新闻相关等级无效');assert(Array.isArray(input.sources)&&input.sources.length,'新闻需要来源');
 for(const source of input.sources){const u=new URL(source.url);assert(['http:','https:'].includes(u.protocol),'新闻来源地址无效');nonempty(source.upstream,'来源上游');assert(source.evidenceId&&document(db,source.evidenceId),'新闻来源需已归档证据');}
 const previous=db.get('team_news',input.eventKey);if(previous?.contentHash===hash(input))return previous;
 const version=saveDocument(db,'news',input.eventKey,{...input,collectedAt:now(),independentUpstreams:[...new Set(input.sources.map(s=>s.upstream))]});
 const item={id:input.eventKey,...input,versionId:version.id,version:version.version,contentHash:hash(input),collectedAt:version.created};db.put('team_news',item);return item;
}
export function newsCoverage(db,{status,sources=[],error=null}){assert(['success','partial','failed'].includes(status),'新闻覆盖状态无效');const old=db.get('team_news_coverage','main');const record={id:'main',status,sources,error,attemptedAt:now(),lastSuccessAt:status==='success'?now():old?.lastSuccessAt||null};saveDocument(db,'news_coverage','main',record);return db.put('team_news_coverage',record);}
// A later published check can answer today's question while the earlier attempt stays interrupted.
function coversInterruptedCheck(db, older, newer) {
 if (older.intent !== 'holding_check' || older.status !== 'interrupted' || !older.actionReportId ||
     newer.intent !== 'holding_check' || newer.status !== 'completed' || !newer.actionReportId ||
     !newer.industryReportId || newer.created <= older.created || older.marketPendingRunId) return false;
 const priorJob = db.get('team_industry_job', older.id);
 const marketJob = db.get('team_market_job', older.id);
 if (!priorJob || priorJob.publishedId || (marketJob && marketJob.status !== 'completed')) return false;
 const scope = run => (run.snapshot?.positions || []).map(p => p.id).sort().join(',');
 if (!scope(older) || scope(older) !== scope(newer) ||
     !older.snapshot?.currentPlan?.id || older.snapshot.currentPlan.id !== newer.snapshot?.currentPlan?.id) return false;
 const published = document(db, newer.industryReportId)?.body;
 const asOf = older.snapshot.businessDate;
 return Boolean(asOf && published?.qualityStatus === 'reviewed' && published.challengeId &&
     priorJob.previousReportId && published.previousReportId === priorJob.previousReportId &&
     published.coverageFrom <= asOf && published.coverageTo >= asOf);
}

function recoveryNotices(db, runs, alerts) {
 const grouped = new Map();
 for (const alert of alerts) {
  if (!grouped.has(alert.runId)) grouped.set(alert.runId, []);
  grouped.get(alert.runId).push(alert);
 }
 return [...grouped].map(([runId, items]) => {
  const run = runs.find(r => r.id === runId);
  const lastAlert = items.reduce((latest, item) => item.created > latest ? item.created : latest, '');
  const later = run && runs.find(r => r.created > lastAlert && coversInterruptedCheck(db, run, r));
  return {runId, intent:run?.intent, created:run?.created || items[0].created, status:run?.status,
   reasons:items.map(item => item.reason), laterCheckDate:later?.snapshot?.businessDate || null};
 });
}

export function teamOverview(db){const snapshot=db.snapshot(),runs=db.list('team_run'),alerts=db.list('team_alert').filter(a=>!a.resolvedAt),dashboard=currentNews(db),monthly=monthlyOverview(db),holdingBrief=currentHoldingBrief(db,snapshot);if(holdingBrief)holdingBrief.actionGaps=holdingActionGaps(dashboard.actionCheck?.actionGaps,snapshot.positions,monthly.plan,db.list('team_discipline'));return {holdingBrief,observations:observationOverview(db),industries:industryOverview(db),market:marketOverview(db),newsDashboard:dashboard,monthly,reports:runs.filter(r=>r.finalId&&['completed','needs_evidence'].includes(r.status)&&!r.receipt).slice(-12).reverse().map(r=>({id:r.id,intent:r.intent,created:r.created,qualityStatus:r.qualityStatus||'legacy',conclusion:document(db,r.finalId)?.body.conclusion||'研究报告'})),revision:snapshot.revision,positions:snapshot.positions,total:snapshot.total,valuationComplete:snapshot.valuationComplete,profitComplete:snapshot.profitComplete,unrealized:snapshot.unrealized,realized:snapshot.realized,dividends:snapshot.dividends,decisions:db.list('team_decision').filter(d=>!terminal.has(d.status)),disciplines:db.list('team_discipline'),alerts,recoveryNotices:recoveryNotices(db,runs,alerts),news:(dashboard.config?.enabled?(dashboard.batch?.sections.flatMap(s=>s.items)||[]):db.list('team_news')).sort((a,b)=>['direct','indirect','industry'].indexOf(a.relevance)-['direct','indirect','industry'].indexOf(b.relevance)||b.date.localeCompare(a.date)),newsCoverage:db.get('team_news_coverage','main')||{status:'never',lastSuccessAt:null},activeRuns:runs.filter(r=>['queued','running','interrupted'].includes(r.status)).map(({id,intent,status,created,deliveryPhase,actionReportId})=>({id,intent,status,created,deliveryPhase,actionReportId}))};}
export function traceDecision(db,decisionId){
 const decision=db.get('team_decision',decisionId);assert(decision,'决策不存在');const recommendation=document(db,decision.recommendationId);const ids=[decision.recommendationId,...(recommendation?.body.evidenceIds||[]),recommendation?.body.reportId,recommendation?.body.challengeId].filter(Boolean);
 const found=ids.map(x=>document(db,x)),missing=ids.filter((_,i)=>!found[i]);
 const trace={decision,versions:documents(db,{kind:'decision',entity:decisionId}),documents:found.filter(Boolean),trades:db.list('trade').filter(t=>t.decisionId===decisionId),reviews:documents(db,{kind:'decision_review',entity:decisionId}),missing};
 if(missing.length)trace.remediation=saveDocument(db,'evidence_gap',decisionId,{missing,impact:'对应判断无法恢复事前依据',cause:'关联文档缺失',remedy:'从原始来源或一致备份找回；无法追回则保留缺失',prevention:'采纳前检查引用完整性，备份后验证恢复',status:'open'});
 return trace;
}
