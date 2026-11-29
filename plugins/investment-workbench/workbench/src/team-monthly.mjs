import {assert,today,now} from './core.mjs';
import {document,documents,saveDocument} from './team-domain.mjs';

export const isInvestment=line=>line.allocationKind==='invest'||(!line.allocationKind&&!!line.positionId);
export function resolvedPlan(db,plan){return plan?{...plan,lines:plan.lines.map(l=>({...l,positionId:l.positionId||db.get('team_plan_binding',plan.id+'/'+l.id)?.positionId||null}))}:plan;}
export function resolvedPolicy(db,policy){if(!policy)return policy;const plan=resolvedPlan(db,db.get('plan',policy.planId));return {...policy,positionIds:[...new Set([...(policy.positionIds||[]),...(plan?.lines||[]).filter(isInvestment).map(l=>l.positionId).filter(Boolean)])]};}
export function bindMonthlyReceipts(db,rows){for(const row of rows.filter(r=>r.monthlyPlanId&&r.status==='confirmed')){
 const plan=db.get('plan',row.monthlyPlanId),line=plan.lines.find(l=>l.id===row.planLineId);if(line.positionId)continue;
 const key=plan.id+'/'+line.id,previous=db.get('team_plan_binding',key);assert(!previous||previous.positionId===row.positionId,'定投产品已关联其他账户持仓');if(!previous){const body={id:key,planId:plan.id,lineId:line.id,positionId:row.positionId,tradeId:row.id};const evidence=saveDocument(db,'plan_position_binding',plan.id,body);db.put('team_plan_binding',{...body,evidenceId:evidence.id});}
}}
export function activeMonthlyPlan(db){
 const current=db.get('team_monthly_plan','main');
 const planId=current?.planId||db.get('team_settings','main')?.sourcePlanId;
 const plan=planId&&resolvedPlan(db,db.get('plan',planId));return plan?{...plan,adoption:current||{planId,legacy:true},lines:plan.lines.filter(isInvestment)}:null;
}
export function validateMonthlyResearch(db,plan,input){
 assert(plan.monthlyBudget>0&&plan.investmentDay&&plan.nonTradingDayPolicy,'定投预算、日期及非交易日安排必须明确');
 assert(input.effectiveFrom&&/^\d{4}-\d{2}-\d{2}$/.test(input.effectiveFrom)&&new Date(input.effectiveFrom).toISOString().slice(0,10)===input.effectiveFrom,'计划生效日期无效');
 assert(input.effectiveFrom===today(),'持续计划在确认当天生效；后续扣款日请用定投日期设置');
 assert(plan.lines.length&&plan.lines.every(l=>isInvestment(l)&&l.amount>0&&/^\d{6}$/.test(l.code)),'生效计划仅包含已选投资标的及明确正金额');
 assert(new Set(plan.lines.map(l=>l.code)).size===plan.lines.length,'定投标的不能重复');
 assert(input.reportId&&input.challengeId,'定投计划须关联已完成独立复核的完整报告');
 const baseline=[...documents(db,{kind:'research_baseline',query:input.reportId,limit:100}),...documents(db,{kind:'delta_review',query:input.reportId,limit:100})].find(d=>d.body.reportId===input.reportId&&d.body.challengeId===input.challengeId);
 const report=document(db,input.reportId),challenge=document(db,input.challengeId);
 assert(baseline&&challenge?.body.disposition==='accepted'&&challenge.body.reportId===report?.id,'报告尚未完成独立复核');
 if(baseline.kind==='delta_review'){const active=activeMonthlyPlan(db);assert(active&&baseline.body.previousPlanId===active.id&&plan.parentId===active.id,'局部复核须对应当前有效计划');assert(plan.lines.every(l=>active.lines.some(a=>a.code===l.code)),'新增标的须先完整研究');}
 for(const line of plan.lines)assert(report.body.coverage?.some(c=>c.code===line.code&&c.status==='include'),'定投标的未通过本次研究：'+line.code);
 const proposal=report.body.monthlyProposal;assert(proposal&&proposal.budgetCents===plan.monthlyBudget&&proposal.investmentDay===plan.investmentDay,'预算或日期与已复核方案不同，请先完成影响复核');
 assert(proposal.allocations.filter(l=>l.amountCents>0).length===plan.lines.length&&plan.lines.every(l=>proposal.allocations.some(a=>a.code===l.code&&a.amountCents===l.amount)),'定投配比与已复核方案不同');
 return {reportId:report.id,challengeId:challenge.id,baselineId:baseline.id,effectiveFrom:input.effectiveFrom};
}
export function activateMonthly(db,plan,meta,confirmation){
 const old=db.get('team_monthly_plan','main');
 const inherited=db.get('team_settings','main');if(!old&&inherited?.sourcePlanId&&!documents(db,{kind:'monthly_plan',entity:inherited.sourcePlanId,limit:1}).length)saveDocument(db,'monthly_plan',inherited.sourcePlanId,{planId:inherited.sourcePlanId,legacy:true,effectiveFrom:null,provenance:{kind:'team_settings',record:inherited}});
 const body={planId:plan.id,previousPlanId:old?.planId||db.get('team_settings','main')?.sourcePlanId||plan.parentId||null,...meta,confirmation,adoptedAt:now()};
 const version=saveDocument(db,'monthly_plan',plan.id,body);db.put('team_monthly_plan',{id:'main',...body,versionId:version.id});return version;
}
export function validateMonthlyTrade(db,row){
 if(!row.monthlyPlanId){assert(!row.planLineId&&!row.planPeriod,'定投执行关联缺少计划版本');return row;}
 assert(!row.decisionId,'同笔成交不能同时计入定投与普通决策');
 const plan=db.get('plan',row.monthlyPlanId),adoption=documents(db,{kind:'monthly_plan',entity:row.monthlyPlanId,limit:1})[0];
 const legacy=db.get('team_settings','main')?.sourcePlanId===row.monthlyPlanId;
 assert(plan&&(adoption||legacy),'成交关联的计划未经确认');
 const line=plan.lines.find(l=>l.id===row.planLineId),position=db.get('position',row.positionId);
 assert(line&&isInvestment(line)&&position&&line.code===position.code&&(!line.type||line.type===position.type)&&row.type==='buy','成交与定投标的或方向不匹配');
 assert(/^\d{4}-(0[1-9]|1[0-2])$/.test(row.planPeriod||''),'定投执行月份无效');
 assert((row.date||'').slice(0,7)===row.planPeriod,'执行月份应与申请日期一致');
 assert(!adoption?.body.effectiveFrom||row.date>=adoption.body.effectiveFrom,'订单早于该版本计划生效时间');
 const successor=documents(db,{kind:'monthly_plan',limit:500}).find(d=>d.body.previousPlanId===plan.id&&d.body.effectiveFrom<=row.date);
 const existing=db.list('trade').find(t=>t.positionId===row.positionId&&t.orderRef===row.orderRef&&(t.fillRef||'')===(row.fillRef||'')&&t.monthlyPlanId===row.monthlyPlanId);assert(!successor||existing,'申请日期已有更新计划，请关联当时生效版本');return row;
}
export function monthlyOverview(db){
 const plan=activeMonthlyPlan(db);if(!plan)return null;
 const periods=new Set([today().slice(0,7)]),trades=db.list('trade').filter(t=>t.monthlyPlanId);
 trades.filter(t=>t.monthlyPlanId===plan.id).forEach(t=>periods.add(t.planPeriod));
 const execution=[...periods].sort().reverse().slice(0,24).map(period=>({period,lines:plan.lines.map(line=>{
  const rows=trades.filter(t=>t.monthlyPlanId===plan.id&&t.planLineId===line.id&&t.planPeriod===period);
  const confirmed=rows.filter(t=>t.status==='confirmed').reduce((s,t)=>s+t.amount+t.fee,0);
  return {lineId:line.id,planned:line.amount,confirmed,status:confirmed>=line.amount?'completed':confirmed>0?'partial':rows.some(t=>t.status==='submitted')?'submitted':'unconfirmed',tradeIds:rows.map(t=>t.id)};
 })}));
 let review=documents(db,{kind:'plan_review',entity:plan.id,limit:1})[0]||null;
 const run=review?.body.runId?db.get('team_run',review.body.runId):null;
 if(run?.status==='completed'&&run.finalId){const final=document(db,run.finalId),challenge=run.challengeId?document(db,run.challengeId):null;const accepted=challenge?.body.disposition==='accepted'&&challenge.body.reportId===final?.id;const summary=final?.body.sections?.synthesis?.split(/\n\s*\n/).find(p=>p.trim()&&!p.trim().startsWith('#'))||final?.body.conclusion;if(summary)review={...review,body:{...review.body,conclusion:summary,reviewStatus:accepted?'reviewed':'completed',finalId:final.id,challengeId:accepted?challenge.id:null}};}
 return {plan,review,execution,history:documents(db,{kind:'monthly_plan',limit:50}).map(d=>({id:d.id,...d.body,version:db.get('plan',d.body.planId)?.version,execution:trades.filter(t=>t.monthlyPlanId===d.body.planId).map(t=>({id:t.id,period:t.planPeriod,lineId:t.planLineId,amount:t.amount+t.fee,status:t.status}))}))};
}
