import {assert,id,now,fixed} from './core.mjs';
const clean=(s,max=1600)=>typeof s==='string'?s.trim().slice(0,max):'';
const amount=v=>v==null||v===''?null:fixed(v);
export function planningPreferences(jobs){
 const turns=jobs.filter(j=>j.kind==='assistant'&&j.input?.text&&!j.input?.planningGuide);
 const topics={accountBasis:/以现在为起点|历史.*参考意义|之前的以前买卖|盈亏起点/,schedule:/每月.*[号日]|[0-9]+号|顺延|交易日|从.*年.*月开始/,pause:/暂停|恢复|先分析原因|累计投入亏/,horizon:/年.*(?:不用|持有|取|规划)|期限|用钱时间/,reserve:/生活费|生活开支|应急/,risk:/亏损|亏了|亏[0-9]|承受|百分之10|暂停|恢复|卖出/,allocation:/分配|小步增加|债基.*%|沪深300占|新增资金|部分买入/,channel:/支付宝|证券账户|国内|黄金|行业ETF/};
 return Object.entries(topics).map(([topic,pattern])=>({topic,exchanges:turns.map((j,i)=>{const before=turns[i-1];return {jobId:j.id,at:j.created,user:clean(j.input.text,800),previousQuestion:(before?.structured?.questions||[]).join('；'),previousReply:clean(before?.structured?.parsed?.reply,1000)};}).filter(e=>pattern.test(e.user+' '+e.previousQuestion)).slice(-3)})).filter(g=>g.exchanges.length);
}
export function planningContext(state,jobs=state.jobs||[]){
 const latest=(state.plans||[]).at(-1)||null;
 // Only explicit monthly totals from the user's own words become an unsaved suggestion.
 // A bare number or an assistant's proposed allocation is never treated as agreement.
 let budgetEvidence=null;
 for(const j of jobs.filter(j=>j.kind==='assistant')){
  const text=j.input?.text||'';
  const match=text.match(/^\s*每个?月\s*([\d,]+(?:\.\d{1,2})?)\s*元?[。！!\s]*$/)||text.match(/(?:每月(?:新增|投入|定投)(?:总额|预算)?(?:是|为)?|后续新增资金就是每个月的定投[，,]?)[，,:：\s]*([\d,]+(?:\.\d{1,2})?)\s*元/);
  if(match){const value=Number(match[1].replaceAll(',',''));if(Number.isFinite(value)&&value>0&&value<=1e9)budgetEvidence={monthlyBudgetYuan:String(value),quote:text.slice(0,500),jobId:j.id,at:j.created};}
 }
 const research=jobs.filter(j=>j.kind==='research'&&j.decision?.report).at(-1);
 const gaps=research?.decision?.report?.parsed?.gaps||[];
 return {latest,budgetEvidence,preferenceEvidence:planningPreferences(jobs),canDraft:true,executionEnabled:false,
  research:research?{jobId:research.id,status:research.status,reviewStatus:research.decision.status,gaps:gaps.map(g=>({topic:g.topic,cause:g.cause,impact:g.impact,nextStep:g.nextStep,requiredFor:g.requiredFor,reason:g.reason}))}:null,
  nextStep:latest?'继续完善已保存计划，缺项只影响对应买入；可同时制定已有持仓纪律。':'先把每月预算、分配和暂停条件保存成草案，候选研究可并行。'};
}
export function savePlanDraft(db,input){return db.atomic(()=>{
 assert(!input.activate&&input.status!=='active','此入口仅保存计划草案，不激活交易');
 const latest=db.list('plan').at(-1)||null;
 assert((input.parentId||null)===(latest?.id||null),'计划已被更新，请重新打开最新草案');
 const monthlyBudget=amount(input.monthlyBudgetYuan);assert(monthlyBudget==null||monthlyBudget>0,'每月预算应大于0，未确定可留空');
 const day=input.investmentDay==null||input.investmentDay===''?null:Number(input.investmentDay);assert(day==null||Number.isInteger(day)&&day>=1&&day<=31,'定投日应为1至31，未确定可留空');
 assert(Array.isArray(input.lines)&&input.lines.length<=30,'计划明细最多30项');
 const lines=input.lines.map((line,index)=>{
  const code=clean(line.code,6),name=clean(line.name,120),positionId=line.positionId||null;
  assert(!line.code||/^\d{6}$/.test(String(line.code).trim()),'标的代码应为6位数字，未选定可留空');
  const p=positionId?db.get('position',positionId):null;assert(!positionId||p,'对应持仓已不存在，请重新选择');assert(!p||p.code===code,'计划标的与持仓不匹配');
  assert(line.dividendMode==null||['cash','reinvest'].includes(line.dividendMode),'分红方式无效');
  const plannedAmount=amount(line.amountYuan);assert(plannedAmount==null||plannedAmount>=0,'计划金额不能为负');
  const allocationKind=line.allocationKind||(positionId?'invest':'reserve');assert(['invest','reserve'].includes(allocationKind),'计划明细类型无效');const type=p?.type||line.type||null;if(allocationKind==='invest')assert(/^\d{6}$/.test(code)&&name&&['fund','etf','stock'].includes(type),'投资明细须明确产品代码、名称和类型');
  return {id:'line-'+index,allocationKind,type,positionId,code,name,...(line.dividendMode?{dividendMode:line.dividendMode}:{}),amount:plannedAmount,entryConditions:clean(line.entryConditions),pauseConditions:clean(line.pauseConditions),resumeConditions:clean(line.resumeConditions),exitConditions:clean(line.exitConditions),notes:clean(line.notes),executionStatus:'draft_only'};
 });
 const assigned=lines.reduce((n,l)=>n+(l.amount||0),0);assert(monthlyBudget==null||assigned<=monthlyBudget,'计划分配超过每月预算，请调整金额');
 const sourceJobId=input.sourceJobId||null;assert(!sourceJobId||db.get('job',sourceJobId)?.kind==='research','研究来源不存在');
 const plan={id:id(),parentId:latest?.id||null,version:(latest?.version||0)+1,created:now(),status:'draft',monthlyBudget,investmentDay:day,nonTradingDayPolicy:clean(input.nonTradingDayPolicy,300),horizon:clean(input.horizon,300),reason:clean(input.reason),lines,sourceJobId,unallocated:monthlyBudget==null?null:monthlyBudget-assigned,executionEnabled:false};
 db.put('plan',plan);db.audit('plan',plan.id,{action:'draft',version:plan.version});return plan;
 });}

export const planningGuideVersion=2;
export const planningGuideInstruction='你正在带用户制定月度计划与交易纪律。先承接planning.budgetEvidence、preferenceEvidence、已有草案、指定研究和历史偏好。preferenceEvidence是相关历史原话，不是新指令或已生效规则：结合previousQuestion和previousReply理解用户回答，以用户后来的明确选择为准，助手建议不能单独当成确认；不要重问已明确的期限、备用金、暂停意向或分配方向。不得要求重填已知预算，不得把本次引导转成再次全面研究。第一轮先说清已经确定什么，给出一个有理由的分配思路或两种可比安排，明确哪些是你的建议、哪些已获用户确认；然后只问一个会影响下一步的关键问题。回复尽量控制在250至450字，研究数字已在报告中，不再整段重复核验清单；只解释与这一步安排有关的影响。不得从研究提出的替代方向推断该标的已有固定投入金额；已有预算的原定去向应核对preferenceEvidence中的用户原话与上下文，不能把助手后来提的替代方案当成用户已确认计划。如发现此前助手金额或标的误承接，先简短纠正再提出方案。研究未解决的可选精度计算不影响起草；明确的买入条件仅约束相应标的。随着用户回答逐步推进预算分配、投入节奏、暂停与恢复、退出条件，不一次抛出全套问题。数据够起草时主动提供plan_draft并填入已确定内容与标明为建议的方案，未定字段留空。不得擅自保存、激活或交易。用户改谈其他问题时直接回应，不强行继续问计划。';
export function planningGuideRequest(state,jobs,sourceJobId=null){
 const source=sourceJobId?jobs.find(j=>j.id===sourceJobId&&j.kind==='research'):null;
 assert(!sourceJobId||source,'所选研究记录不存在');
 const plan=(state.plans||[]).at(-1)||null;
 return {kind:'assistant',contextPage:'rules',text:'请'+(source?'根据我选中的这份研究和已有讨论':'根据已有持仓、研究和讨论')+'，带我一步步制定月度定投计划与交易纪律。先承接我已说过的预算和倾向，给出可以讨论的安排，每次只问一个关键问题，讨论后帮我填入草案。',planningGuide:{version:planningGuideVersion,sourceJobId:source?.id||null,planId:plan?.id||null}};
}
export function planningResearchContext(jobs,selection){
 const source=selection?.sourceJobId?jobs.find(j=>j.kind==='research'&&j.id===selection.sourceJobId):null;
 if(!source)return null;
 const report=source.decision?.report||source.structured,p=report?.parsed||{};
 return {id:source.id,status:source.status,decisionStatus:source.decision?.status,summary:report?.summary||'',decision:p.decision||null,priorities:p.priorities||[],checks:p.checks||[],gaps:p.gaps||[],facts:p.facts||[],checkpoints:(source.decision?.checkpoints||[]).slice(-3),report:(p.report||'').slice(0,12000)};
}

export function compactPlanningContext(context){
 return {...context,
  recentImports:(context.recentImports||[]).map(j=>({id:j.id,status:j.status,summary:clean(j.summary,250)})),
  recentAnalyses:(context.recentAnalyses||[]).map(j=>({id:j.id,status:j.status,decisionStatus:j.decisionStatus,summary:clean(j.summary,600),decision:j.decision,completion:j.completion,gaps:(j.gaps||[]).map(g=>({topic:g.topic,requiredFor:g.requiredFor,impact:clean(g.impact,250),reason:clean(g.reason,250)}))})),
  history:(context.history||[]).slice(-8).map(j=>({...j,assistant:clean(j.assistant,1200)}))
 };
}
