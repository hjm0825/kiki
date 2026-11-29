import {validateVerificationDates,verificationDateInstruction} from './verification-dates.mjs';
import {researchPolicy,researchBoundaryInstruction,researchNecessityInstruction,checkpointToolSpec,validateCheckpoint,sourceFingerprint,readableEvidence,completionAssessment,ResearchBudgetError} from './research-policy.mjs';
import {decisionResponseSchema,verificationResponseSchema,normalizeVerificationNotes} from './research-response.mjs';
import {createResearchTools} from './research-tools.mjs';
import {buildResearchPrompt,evidenceSummary,evidenceNavigation,draftContext,pageText,contextToolSpec} from './research-context.mjs';
import {validateResearchAdvice} from './research.mjs';
import {indexPageIdentity} from './research-source-adapters.mjs';
const assert=(x,m)=>{if(!x)throw new Error(m);};
class ReportValidationError extends Error{constructor(message){super(message);this.code='RESEARCH_REPORT_VALIDATION';}}

export const decisionInstruction="你是投资研究分析师。任务是用有出处的数据形成有指向性的判断，不能以“可能亏损”“数据未全部核实”代替分析。参考TradingAgents的方法：基本面、市场、新闻、情绪四维研究；正反观点互相回应；最后根据用户的目标、期限、渠道、风险偏好裁决。不是四份互不相关的摘要，不机械平均，不预设必须买或必须不买。\n新的交付要求优先于旧草稿中的“所有项闭合才能出报告”。区分：有来源的披露事实、复算或有标签的推断、影响某个精确阈值的缺项。缺十年PB不抹掉已有PE历史信息；未证明官方股息率等于支付日口径，不妨碍讨论其官方定义下的吸引力，但不能据此宣布实付3.5%/5%条件通过。同口径平台数据可以作为注明来源、方法与日期的参考，不能冒充独立复算。\n不要求重建供应商十年每次成分调整才能使用其公开序列作方向参考。若底层字段语义不清，说明“该字段的历史位置”并降低权重，不能偷换成精确PE定义。不能为给方向编造确定性，也不能因无法保证未来而拒绝比较。\n四维必须各有一次针对性查找，优先复用够新的缓存；不能只读财报就把新闻和情绪填缺失。对新闻查关联行业近期政策或业绩催化，对情绪优先查有日期的ETF净申购、成交强弱等可取得代理并标注是第三方估计或官方数据。确实查找仍不可得才降权，区分“未查”与“查不到”。比较现有宽基时先找同日官方单张中的同口径收益和波动，不能把指数波动直接与账户回撤阈值比较。基本面看盈利、现金流、派息率、行业结构与关键贡献者，抽样不可外推全部；市场看同口径估值位置、价格趋势与成交，已有序列优先，不把低PE绝对值直接等同历史便宜；新闻看有日期的政策、业绩和产业催化及传导链；情绪必须有真实舆情或资金/成交代理，并区分二者，缺样本降权，不编造“市场普遍看好”。\n主要数字引用实际sourceId与日期，正文提供链接。只读决定方向的代表证据，不遍历所有原件。最多补查三项会改变建议的争议，失败来源不再同路径盲试，不穷举100家公司。具体说哪条新证据会改变判断。\n给出一个首选方向，比较至少一个可行替代方向。持有/暂不新增可以是方向，但理由须是估值、盈利、趋势或用户适配上的实质权衡，不能只是核验没完成。说明现在怎么做、下一笔投入怎么考虑、什么条件改变看法；没有明确金额不虚构仓位，不修改规则或记录交易。\n不要重复“仍可能亏损”“未知不算通过不算不合格”等模板。决定建议的风险要具体，例如利润覆盖恶化、估值空间不足、行业集中或信号与持有期限不匹配。研究主张与筛选条件的自动执行资格分开。\n输出JSON外层{summary,data,questions}，data为结构化对象（以提供的输出Schema为准），包含：\n{priorities:[{rank,title,timing,action,evidence,whyFirst,tradeoff,reconsiderWhen}],report:600至1000字的深入分析,verificationNotes:简短来源与口径,metrics:{},candidateRules:[],decision:{stance:积极配置/分批参与/持有/暂不新增/减持/回避之一,horizon:分析期限,conviction:低/中/高,preferenceFit:结合用户已说偏好解释适配,decisiveFactIds:[事实ID],reversalTriggers:[具体可观察条件]},facts:[{id,claim:明确数字或事件,asOf:日期,sourceIds:[真实来源ID],kind:disclosed/calculated/inference}],lenses:[{key:fundamentals/market/news/sentiment,view:判断,weight:该维度的重要性或降权原因,factIds:[事实ID]}],debate:{bull:支持配置的最强理由,bear:反对配置的最强理由,response:直接回应对方的关键证据,verdict:为何选择此方向而非另一方向},gaps:[{topic,cause:missing_data/methodology/tooling/access之一,impact:只阻断什么判断,nextStep:具体处理方案}],review:{checkedFactIds:[本阶段实际重读核对的关键事实ID],corrections:[旧草稿错误或本阶段更正],recommendationChange:为何改变或保持方向}}\npriorities 2至3条；facts 4至8项，有真实来源，不凑数；lenses正好四项。没样本的维度factIds可空，明确降权。决定性事实至少两项。首页直接给方向和实质理由，缺项独立说明，不能占据全文。metrics和candidateRules固定为空，不自动放行精确阈值。";
export const criterionInstruction='逐项核验必须输出checks数组：question,answer,result(met/not_met/unresolved/recorded),evidenceLevel(published/recalculated/inference/unavailable/local_record),scope,factIds,localEvidenceIds,calculationIds,limitation。本地已确认事项用recorded/local_record；本地记录明确未确认的账户事项可用unresolved/unavailable并引用该记录，factIds与calculationIds为空，不视为条件通过。每个结果必须明确适用口径。公开十年读数可确认该来源的十年筛选条件，另列独立复算是否完成，不能合并成全未知，也不能将公开读数冒充独立复算。实付支付日口径、除息日TTM、基金实际分红分别评判。缺项必须先全文检索已有原件，写明具体缺哪一项字段/哪只成分及已尝试的路径，禁止仅写“尚未证实”。已解决的缺项从gaps移除。使用research_search检索PDF正文，不把目录搜索没命中当成没有数据。网页有区间选择而静态抓取未确认状态时，报告为采集工具未读取选择状态，不能声称来源未披露。继承的browser_observation原件如记录明确选中区间和读数可以引用。自动执行权限与研究结论分开：可判定有证据的单项，metrics及candidateRules仍留空。';
export function validateDecisionReport(structured,manifest,{final=false,readSourceIds=null,localEvidence=[],datePolicy=null}={}){
 const raw=structuredClone(structured.parsed||(typeof structured.data==='string'?JSON.parse(structured.data):structured.data));
 assert(raw&&typeof raw==='object'&&!Array.isArray(raw),'研究报告内容无效');
 raw.verificationNotes=normalizeVerificationNotes(raw.verificationNotes);assert(raw.verificationNotes,'缺少独立的核验说明');
 for(const priority of raw.priorities||[]){if(Array.isArray(priority.evidence)){priority.evidence=priority.evidence.map(item=>{assert(typeof item==='string','建议依据必须是文字或事实编号');const fact=raw.facts?.find(f=>f.id===item);if(!fact){assert(!/^F\d+$/i.test(item),'建议引用了不存在的事实');return item;}const links=(fact.sourceIds||[]).map(id=>manifest.sources.find(s=>s.id===id)).filter(s=>/^https?:\/\//.test(s?.url||'')).map(s=>'[原始来源]('+s.url+')').join(' ');return fact.claim+'（'+fact.asOf+'）'+links;}).join('\n');}}
 for(const key of ['report','verificationNotes'])if(typeof raw[key]==='string')raw[key]=raw[key].replace(/\\n/g,'\n');
 const p=validateResearchAdvice(raw);const ids=new Set(manifest.sources.map(s=>s.id));
 assert(['积极配置','分批参与','持有','暂不新增','减持','回避'].includes(p.decision?.stance),'缺少明确研究方向');
 for(const k of ['horizon','preferenceFit'])assert(typeof p.decision[k]==='string'&&p.decision[k].trim(),'方向缺少'+k);
 assert(['低','中','高'].includes(p.decision.conviction),'研究信心无效');
 assert(Array.isArray(p.facts)&&p.facts.length>=2&&p.facts.length<=10,'需要少量明确的关键事实');const facts=new Map();
 for(const f of p.facts){assert(f.id&&!facts.has(f.id)&&f.claim&&f.asOf,'事实缺少标识、内容或日期');assert(['disclosed','calculated','inference'].includes(f.kind),'事实与推断必须区分');assert(Array.isArray(f.sourceIds)&&f.sourceIds.length&&f.sourceIds.every(id=>ids.has(id)),'事实引用了不存在的来源');f.sourceUrls=f.sourceIds.map(id=>manifest.sources.find(s=>s.id===id)?.url).filter(url=>/^https?:\/\//.test(url||''));facts.set(f.id,f);}
 assert(Array.isArray(p.decision.decisiveFactIds)&&p.decision.decisiveFactIds.length>=2&&p.decision.decisiveFactIds.every(id=>facts.has(id)),'方向没有可追溯的关键依据');
 assert(Array.isArray(p.decision.reversalTriggers)&&p.decision.reversalTriggers.length,'缺少改变判断的条件');
 p.checks=p.checks||[];assert(Array.isArray(p.checks),'逐项核验结果无效');
 const localIds=new Set(localEvidence.map(e=>e.id));
 const calculationIds=new Set((manifest.calculations||[]).map(c=>c.id));
 for(const c of p.checks){
  assert(c.question&&c.answer&&c.scope&&typeof c.limitation==='string','逐项核验须说明具体结论和适用口径');
  assert(['met','not_met','unresolved','recorded'].includes(c.result)&&['published','recalculated','inference','unavailable','local_record'].includes(c.evidenceLevel),'逐项核验状态无效');
  assert(Array.isArray(c.factIds)&&c.factIds.every(id=>facts.has(id))&&Array.isArray(c.calculationIds)&&c.calculationIds.every(id=>calculationIds.has(id)),'逐项核验引用不存在的事实或计算');
  c.localEvidenceIds=c.localEvidenceIds||[];
  assert(Array.isArray(c.localEvidenceIds)&&c.localEvidenceIds.every(id=>localIds.has(id)),'本地约定引用不存在或已变化');
  if(c.evidenceLevel==='local_record'){
   assert(c.result==='recorded'&&c.localEvidenceIds.length>0&&!c.factIds.length&&!c.calculationIds.length,'本地设置仅可标记已记录，不得替代市场条件满足或公开复算');
   if(!c.limitation.startsWith('仅确认已保存内容'))c.limitation='仅确认已保存内容，不表示当前触发或买入条件满足。'+c.limitation;
  }else if(c.result==='unresolved'&&c.evidenceLevel==='unavailable'&&c.localEvidenceIds.length){
   assert(!c.factIds.length&&!c.calculationIds.length,'未确认账户事项不能混入公开事实或计算结论');
  }else if(c.result==='unresolved'&&c.evidenceLevel==='inference'&&c.localEvidenceIds.length){
   assert(c.factIds.length>0,'综合未决判断仍须引用实际公开事实，不能仅凭本地约定推断');
  }else{
   assert(c.result!=='recorded'&&!c.localEvidenceIds.length,'公开事实不能用本地约定代替证据');
   assert(c.result==='unresolved'||c.factIds.length>0,'明确阈值结论必须有事实依据');
  }
  assert(c.evidenceLevel!=='unavailable'||c.result==='unresolved','无证据不能判定满足或不满足');
  assert(c.evidenceLevel!=='recalculated'||c.calculationIds.length>0,'独立复算必须引用真实计算记录');
 }
 if(datePolicy)validateVerificationDates(p.checks,p.facts,{required:true,requestedAsOf:datePolicy.requestedAsOf});
 const lenses=p.lenses||[];assert(lenses.length===4&&['fundamentals','market','news','sentiment'].every(key=>lenses.filter(l=>l.key===key).length===1),'缺少四维分析');
 for(const l of lenses)assert(l.view&&l.weight&&Array.isArray(l.factIds)&&l.factIds.every(id=>facts.has(id)),'四维判断缺少依据或权重解释');
 for(const key of ['bull','bear','response','verdict'])assert(typeof p.debate?.[key]==='string'&&p.debate[key].trim(),'缺少多空交锋与裁决：'+key);
 assert(Array.isArray(p.gaps),'缺少具体数据缺口说明');for(const g of p.gaps)assert(g.topic&&g.impact&&g.nextStep&&['missing_data','methodology','tooling','access'].includes(g.cause),'数据缺口未分类');
 for(const item of [...p.gaps,...(p.checks||[])]){if(item.requiredFor!==undefined||item.reason!==undefined)assert(['conclusion','buy_execution','optional_precision'].includes(item.requiredFor)&&typeof item.reason==='string'&&item.reason.trim(),'证据必要性须说明对当前判断或买入条件的实际影响');}
 if(final){assert(Array.isArray(p.review?.checkedFactIds)&&p.decision.decisiveFactIds.every(id=>p.review.checkedFactIds.includes(id)),'最终方向的关键事实尚未复核');assert(Array.isArray(p.review.corrections)&&p.review.recommendationChange,'缺少反方复核后的修订说明');if(readSourceIds)assert(p.decision.decisiveFactIds.every(id=>facts.get(id).sourceIds.some(s=>readSourceIds.has(s))),'关键依据没有实际读取原件，不能声称已复核');}
 p.localEvidence=localEvidence.filter(e=>p.checks.some(c=>c.localEvidenceIds?.includes(e.id)));
 p.metrics={};p.candidateRules=[];p.reportType='directional';p.thresholdStatus=p.checks.length?'per_criterion':'not_assessed';p.autoExecutionEligible=false;
 return {...structured,parsed:p,data:JSON.stringify(p),questions:Array.isArray(structured.questions)?structured.questions.slice(0,2):[]};
}

export function researchContinuation(before,after,previous,current){
 const parsed=r=>r?.parsed||(typeof r?.data==='string'?JSON.parse(r.data):r?.data)||{};
 const old=parsed(previous),now=parsed(current),oldSources=new Set(before.sources.map(s=>s.id)),oldCalculations=new Set(before.calculations.map(c=>c.id));
 const newSourceIds=after.sources.filter(s=>!oldSources.has(s.id)).map(s=>s.id),newCalculationIds=after.calculations.filter(c=>!oldCalculations.has(c.id)).map(c=>c.id);
 const key=s=>s.replace(/\s+/g,'');const unresolved=new Set((old.checks||[]).filter(c=>c.result==='unresolved').map(c=>key(c.question)));
 const resolvedQuestions=(now.checks||[]).filter(c=>c.result!=='unresolved'&&unresolved.has(key(c.question))).map(c=>c.question);
 const gaps=now.gaps||[];
 return {hasPrevious:!!previous,newSourceIds,newCalculationIds,resolvedQuestions,gaps,
  outcome:!previous?'initial':newSourceIds.length||newCalculationIds.length||resolvedQuestions.length?'updated':'no_new_evidence',
  nextStep:gaps.length?'仅在有新的数据来源、处理方法或研究问题时补充研究；已有结论继续保留。':'本次研究已完成，可依据报告讨论下一步安排。'};
}

async function runDecisionResearchWithinBudget({runAI,options,prompt,text,directory,previous=null,baseline=null,followUp=false,policy=researchPolicy,onUpdate=()=>{},onActivity=()=>{},toolFactory=createResearchTools,localEvidence=[],announcementRequest=null,preparationScope=null,datePolicy=null}){
 const tools=await toolFactory({directory,signal:options.signal,onActivity});
 const work={version:1,status:'researching',phase:'四维分析',started:new Date().toISOString(),report:null,stats:{modelCalls:0,toolCalls:0,newFetches:0},thresholdStatus:'not_assessed'};
 work.policy=policy;work.readEvidence={...(previous?.readEvidence||baseline?.readEvidence||{})};work.checkpoints=structuredClone((previous?.checkpoints||baseline?.checkpoints||[]).slice(-20));work.reportVersions=[];
 const startedAt=Date.now(),seenSearchHits=new Set(),requestResults=new Map();let noProgressSearches=0,searchCalls=0;
 const startingManifest=structuredClone(tools.manifest());
 const targeted=Boolean(followUp&&baseline?.report);
 work.mode=targeted?'follow_up':previous?.report?'resume_review':'full';
 const priorReport=baseline?.report||previous?.report;
 let context={},phaseCalls=0,phaseFetches=0,readSourceIds=new Set();
 const update=async()=>{if(work.report)work.continuation=researchContinuation(startingManifest,tools.manifest(),priorReport,work.report);work.thresholdStatus=work.report?.parsed?.thresholdStatus||'not_assessed';const m=tools.manifest();work.sourceCount=m.sources.length;work.calculationCount=m.calculations.length;await onUpdate(structuredClone(work));};
 const handleTool=async(name,args)=>{
  options.signal?.throwIfAborted();work.stats.toolCalls++;
  if(name==='research_checkpoint'){
   const record=validateCheckpoint(args,tools.manifest(),work.readEvidence);
   const duplicate=work.checkpoints.some(c=>JSON.stringify([c.summary,c.findings,c.nextStep])===JSON.stringify([record.summary,record.findings,record.nextStep]));
   if(!duplicate)work.checkpoints=[...work.checkpoints,{...record,at:new Date().toISOString(),status:'stage_record'}];
   await update();return {saved:true,duplicate,count:work.checkpoints.length,note:'阶段进展已保存。结论尚未最终审查，按剩余预算收尾。'};
  }
  // Context paging and reading archived evidence must remain possible at review time.
  const reading=['research_context','research_read','research_content'].includes(name);
  const discovery=['research_search','research_index','research_fetch','research_index_valuation','research_announcements','research_company_announcements','research_bond_announcements'].includes(name);
  if(discovery&&(Date.now()-startedAt>=policy.collectionMs||work.discoveryStop||searchCalls>=policy.maxSearchCalls)){
   work.discoveryStop=work.discoveryStop||(Date.now()-startedAt>=policy.collectionMs?'collection_time':'search_budget');await update();
   return {evidenceBudgetReached:true,reason:work.discoveryStop,instruction:'本轮取证已结束。仍可读取既有原件、保存阶段记录、整理结论；不要再扩搜或换工具绕过上限。缺项保留具体影响，不代表整个研究失败。'};
  }
  if(discovery)searchCalls++;
  if(!reading)phaseCalls++;
  if(name==='research_context'){assert(Object.hasOwn(context,args.section),'上下文分区不存在');return {section:args.section,...pageText(context[args.section],args)};}
  const signature=JSON.stringify([name,Object.entries(args||{}).sort(([a],[b])=>a.localeCompare(b))]);
  if(discovery&&requestResults.has(signature)){noProgressSearches++;if(noProgressSearches>=policy.noProgressSearches)work.discoveryStop='no_new_evidence';await update();return {...requestResults.get(signature),reused:true,instruction:'相同查询已执行，未重复请求来源。请据已有记录收尾或处理其他具体问题。'};}
  if(name==='research_fetch'||name==='research_index_valuation'){
   const cached=tools.manifest().sources.some(s=>s.url===args.url||s.requestedUrl===args.url);
   if(!cached&&(phaseFetches>=(policy.maxPhaseFetches||4)||work.stats.newFetches>=policy.maxNewFetches))return {evidenceBudgetReached:true,instruction:'本阶段新增来源已达到'+(policy.maxPhaseFetches||4)+'份。使用已有证据完成当前阶段，缺失资料单列。'};
   if(!cached){phaseFetches++;work.stats.newFetches++;}
  }
  try{let value=await tools.handle(name,args);options.signal?.throwIfAborted();
   if(discovery)requestResults.set(signature,value);
   if(name==='research_search'){
    const keys=(value.hits||[]).flatMap(h=>(h.excerpts?.length?h.excerpts:[{}]).map(e=>JSON.stringify([h.id,e.page,e.offset,e.text]))),fresh=keys.some(k=>!seenSearchHits.has(k));keys.forEach(k=>seenSearchHits.add(k));noProgressSearches=fresh?0:noProgressSearches+1;
    if(noProgressSearches>=policy.noProgressSearches)work.discoveryStop='no_new_evidence';
   }
   if(name==='research_fetch'&&value.dataset?.type==='index_valuation_series'&&tools.indexValuation){value={...value,automaticAnalysis:await tools.indexValuation({url:args.url,years:/5年|五年/.test(text)&&!/10年|十年/.test(text)?5:10})};}
   if(name==='research_read'&&!value.oversized&&((value.rows?.length||value.pages?.length||value.text?.length)>0)||name==='research_content'&&args.section==='document'&&value.text?.length){readSourceIds.add(args.id);const source=tools.manifest().sources.find(s=>s.id===args.id);if(source)work.readEvidence[args.id]=sourceFingerprint(source);}return value;}finally{await update();}
 };
 const call=async(instruction,draft)=>{
  options.signal?.throwIfAborted();if(work.stats.modelCalls>=policy.maxModelCalls)throw new ResearchBudgetError();
  phaseCalls=0;phaseFetches=0;readSourceIds=new Set();work.stats.modelCalls++;
  context={originalRequest:text,basePrompt:prompt,requirements:(datePolicy?verificationDateInstruction+'本轮核验日期：'+datePolicy.requestedAsOf+'\n':'')+researchBoundaryInstruction+'\n'+researchNecessityInstruction+'\n'+decisionInstruction+criterionInstruction+'本地约定核对使用recorded/local_record，localEvidenceIds引用以下系统提供记录；它只表示已保存，不表示条件满足。公开市场结论仍须factIds，禁止以本地规则代替市场数据。记录：'+JSON.stringify(localEvidence)+'\n公开指数网页优先使用research_index_valuation；research_fetch也会自动保留并复算已支持页面的PE/PB历史序列。先看自动数据整理结果，不能再次说序列未取得。分红资料已归档时调用research_dividend_reference自动合并，只有实际缺少的字段才列缺项。',missing:(priorReport?.parsed?.gaps||previous?.missing||[]).slice(0,6),evidence:{budget:{policy,remainingMs:Math.max(0,policy.totalMs-(Date.now()-startedAt)),discoveryStop:work.discoveryStop||null},navigation:evidenceNavigation(tools.manifest()),savedProgress:work.checkpoints,previouslyReadSourceIds:[...readableEvidence(tools.manifest(),work.readEvidence)],automaticPreparation:(work.automaticPreparation||[]).map(({sourceIds,...record})=>({...record,sourceCount:sourceIds?.length})),...evidenceSummary(tools.manifest())},draft:draftContext(draft)};
  const request=buildResearchPrompt({...context,instruction});work.promptCharacters=request.length;await update();
  return runAI({...options,schema:datePolicy?verificationResponseSchema:decisionResponseSchema,web:!work.discoveryStop&&Date.now()-startedAt<policy.collectionMs,research:true,prompt:request,dynamicTools:[...tools.specs,contextToolSpec,checkpointToolSpec],handleTool,onActivity:stage=>onActivity(work.phase+' · '+stage)});
 };
 let lastValidatedResult;
 const validateResult=async(result,validation={},phase='initial')=>{
  const check=value=>validateDecisionReport(JSON.parse(value.text),tools.manifest(),{...validation,localEvidence,datePolicy});
  try{const value=check(result);lastValidatedResult=result;return value;}
  catch(error){
   work.pendingResult=result;work.pendingPhase=phase;work.validationIssues=[...(work.validationIssues||[]),{phase,message:error.message,at:new Date().toISOString()}];await update();
   if(work.validationRepairCount)throw new ReportValidationError(error.message);
   work.validationRepairCount=1;work.phase='修复报告证据引用';await update();
   let raw;try{raw=JSON.parse(result.text);}catch{raw={summary:'待修复报告',data:result.text};}
   const repaired=await call('现有报告已经取得，禁止重新执行整份研究。仅修复这项结构或引用错误：'+error.message+'。逐项检查：本地已存金额、期限、规则内容及未配置项，使用result=recorded、evidenceLevel=local_record、localEvidenceIds引用系统所给记录，factIds和calculationIds为空；它不表示当前市场条件通过。真正的公开阈值met/not_met必须引用真实factIds；没有证据则如实unresolved并说明具体影响，不能编造引用。其余已核实事实与来源保留。输出完整同一报告结构；如果需要复核，只读取已归档的关键原文，不重新扩搜。',raw);
   work.pendingResult=repaired;await update();options.signal?.throwIfAborted();
   try{const value=check(repaired);lastValidatedResult=repaired;return value;}
   catch(next){work.validationIssues.push({phase,message:next.message,at:new Date().toISOString()});await update();throw new ReportValidationError(next.message);}
  }
 };
 let initial,structured;
 // Deterministic preparation is part of the platform job, before either model pass.
 // Only public source URLs already present in this job/request are considered.
 work.automaticPreparation=[];
 work.phase='自动整理公开数据';await update();
 if(announcementRequest&&tools.announcements){
  try{work.automaticPreparation.push(await tools.announcements(announcementRequest));}
  catch(error){options.signal?.throwIfAborted();work.automaticPreparation.push({type:'fund_announcement_catalog',...announcementRequest,status:'needs_data',reason:error.message});}
  await update();
 }
 if(preparationScope?.valuation!==false&&!previous?.pendingResult&&tools.indexValuation&&(!targeted||/PE|PB|估值|历史序列/i.test(text))){
  const urls=[...new Set([...tools.manifest().sources.filter(s=>s.kind==='html'&&indexPageIdentity(s.url)).map(s=>s.url),...(text.match(/https?:\/\/[^\s<>"，；）]+/g)||[]).filter(indexPageIdentity)])].slice(0,4);
  for(const url of urls){try{onActivity('平台正在自动读取历史序列并复算估值…');work.automaticPreparation.push(await tools.indexValuation({url,years:/5年|五年/.test(text)&&!/10年|十年/.test(text)?5:10}));}catch(error){options.signal?.throwIfAborted();work.automaticPreparation.push({url,status:'needs_data',reason:error.message});}await update();}
 }
 if(preparationScope?.paid!==false&&!previous?.pendingResult&&tools.dividendReference&&!targeted&&/分红|股息|实付/.test(text)){
  const weights=tools.manifest().sources.filter(s=>/\/closeweight\/\d{6}closeweight\.xls/.test(s.url||'')).slice(0,3);
  for(const source of weights){try{const doc=await tools.handle('research_read',{id:source.id,table:0,offset:0,limit:2}),row=doc.rows?.[1],header=doc.rows?.[0],dateIndex=header?.findIndex(h=>/日期Date/.test(h)),raw=dateIndex>=0?String(row?.[dateIndex]):'',end=raw.replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3'),indexCode=source.url.match(/\/(\d{6})closeweight/)[1];
    if(!/^\d{4}-\d{2}-\d{2}$/.test(end))continue;
    work.automaticPreparation.push(await tools.dividendReference({indexCode,start:String(Number(end.slice(0,4))-1)+end.slice(4),end}));
   }catch(error){options.signal?.throwIfAborted();work.automaticPreparation.push({url:source.url,status:'needs_data',reason:error.message});}await update();}
 }
 if(preparationScope?.paid!==false&&tools.paymentEvents&&/支付日|实付/.test(text)){
  const reference=tools.manifest().calculations.filter(c=>c.operation==='ex_date_reference'&&c.events?.length).at(-1);
  if(reference&&tools.companyAnnouncements){for(const code of (reference.noObservedEventCodes||[]).slice(0,3)){try{work.automaticPreparation.push(await tools.companyAnnouncements({code,start:reference.start,end:announcementRequest?.end||reference.end}));}catch(error){options.signal?.throwIfAborted();work.automaticPreparation.push({type:'company_announcement_catalog',code,status:'needs_data',reason:error.message});}await update();}}
  if(reference){try{work.automaticPreparation.push(await tools.paymentEvents({referenceCalculationId:reference.id}));}catch(error){options.signal?.throwIfAborted();work.automaticPreparation.push({type:'payment_event_associations',status:'needs_data',reason:error.message});}await update();}
 }
 const catalogs=tools.manifest().sources.filter(s=>['fund_announcement_catalog','company_announcement_catalog','payment_event_associations','bond_announcement_catalog'].includes(s.dataset?.type)).slice(-16).map(s=>({sourceId:s.id,...s.dataset}));
 if(catalogs.length)work.automaticPreparation.push({type:'available_evidence_catalogs',catalogs,note:'这些是已归档的新目录或逐笔关联。先按sourceId读取目录及所引原文，再决定旧缺口是否解决；目录完整不代表业务判断自动通过。'});
 const preparedTables=tools.manifest().sources.filter(s=>s.kind==='derived_unreviewed'&&s.tables?.length&&!s.dataset).slice(-8).map(s=>({sourceId:s.id,tables:s.tables.map(t=>({index:t.index,name:t.name,rows:t.rows})),sourceCount:s.sourceIds?.length||0}));
 if(preparedTables.length)work.automaticPreparation.push({type:'available_prepared_tables',tables:preparedTables,note:'已整理表格仍须核对原始引文、所属期及完整性，不能把派息覆盖未通过写成资料缺失，也不能把整理成功当作条件通过。'});
 work.phase='四维分析';await update();
 if(targeted){structured=validateDecisionReport(baseline.report,tools.manifest(),{localEvidence});initial=baseline.result;}
 else if(['provisional','ready'].includes(previous?.status)&&previous.report){structured=await validateResult(previous.pendingPhase==='final'&&previous.pendingResult?previous.pendingResult:{text:JSON.stringify(previous.report)},{},'initial');initial=previous.result;}
 else {initial=previous?.pendingPhase==='initial'&&previous.pendingResult?previous.pendingResult:await call('先完成四维方向研究并给出阶段观点。旧草稿仅作资料线索，其“未验收不得出报告”规则已被当前交付要求替代。先用缓存，最多补四份关键原件。阅读关键原文后就输出，不重复核验全体成分；暂缺新闻或情绪样本明确降权。不要继续旧33项审查循环。',previous?.draft);
 work.pendingResult=initial;work.pendingPhase='initial';await update();
 options.signal?.throwIfAborted();structured=await validateResult(initial,{},'initial');initial=lastValidatedResult;}
 delete work.pendingResult;delete work.pendingPhase;
 work.report=structured;work.reportVersions.push({at:new Date().toISOString(),stage:'provisional',report:structured});work.result=initial;work.status='provisional';work.publishedAt=new Date().toISOString();work.phase=targeted?'针对剩余问题补查并更新结论':'反方复核与最终裁决';await update();
 onActivity('阶段观点已可阅读，正在复核决定建议的关键证据…');
 try{
  let final=await call((targeted?'这是已有报告的定向补充。只处理本次用户问题和上一份报告的具体缺口，复用已有四维结论，不重新执行四维查找、不重算已有合格结果。先明确本次能够访问的新来源或新处理方法；同一路径无新信息即停止重复搜索。明确哪些缺项本次解决、哪些需工具开发/授权/数据更新才能推进，不把再次点击研究当成解决方案。若用户只想讨论配置方向，直接比较现有证据支持的方案，不追加全篮子审计等新门槛。最后保留完整报告结构并更新实际变化。\n':'')+'现在作为反方审查并完成最终裁决。针对上一阶段最强配置理由和最强反对理由直接交锋，实际重读决定方向的少量来源；最多补查三项会改变建议的问题。无需重做全套取证。改正事实错误、日期口径混用与情绪臆测，解释为何保持或改变方向。不能因为缺十年PB或无法保证未来分红就禁止形成有依据的判断；逐项根据证据回答条件满足、不满足或具体缺项，不预设全部未认证。输出完整修订的同一报告结构，review.checkedFactIds列实际复核的决定性事实。',structured);
  work.pendingResult=final;work.pendingPhase='final';work.reviewReadSourceIds=[...readSourceIds];await update();
  options.signal?.throwIfAborted();
  try{structured=validateDecisionReport(JSON.parse(final.text),tools.manifest(),{final:true,readSourceIds:readableEvidence(tools.manifest(),work.readEvidence),localEvidence,datePolicy});}
  catch(error){
   if(!/关键依据没有实际读取原件|最终方向的关键事实尚未复核/.test(error.message)){structured=await validateResult(final,{final:true,readSourceIds:readableEvidence(tools.manifest(),work.readEvidence)},'final');final=lastValidatedResult;}
   else {
   // A single focused repair, not another whole research run. Preserve the draft on failure.
   const draft=validateDecisionReport(JSON.parse(final.text),tools.manifest(),{localEvidence,datePolicy});
   const required=draft.parsed.facts.filter(f=>draft.parsed.decision.decisiveFactIds.includes(f.id)).map(f=>({factId:f.id,sourceIds:f.sourceIds}));
   work.phase='补读关键原件并完成本次结论';work.reviewRepairCount=1;await update();
   final=await call('本次报告已写完，仅修复关键依据复核：'+JSON.stringify(required)+'。用research_read或research_content实际阅读支持每项事实的原文，核对后保留或更正结论。不要重新搜索全套资料，不新增研究条件。review.checkedFactIds如实记录。输出完整报告。',draft);
   work.pendingResult=final;work.reviewReadSourceIds=[...readSourceIds];await update();options.signal?.throwIfAborted();
   structured=validateDecisionReport(JSON.parse(final.text),tools.manifest(),{final:true,readSourceIds:readableEvidence(tools.manifest(),work.readEvidence),localEvidence,datePolicy});
   }
  }
  delete work.pendingResult;delete work.pendingPhase;work.report=structured;work.reportVersions.push({at:new Date().toISOString(),stage:'ready',report:structured});work.completion=completionAssessment(structured);work.stopReason='sufficient_evidence';work.result=final;work.status='ready';work.phase='研究建议已完成';work.finished=new Date().toISOString();await update();
  return {result:final,structured,decision:work};
 }catch(error){work.status='provisional';work.error=error.message;work.phase='阶段观点已保存，最终复核未完成';await update();throw error;}
}

// One budget spans preparation, both passes and the single repair. It never resets on progress.
export async function runDecisionResearch(args){
 const policy={...researchPolicy,...args.policy};
 if(!(policy.totalMs>0&&policy.collectionMs>=0&&policy.collectionMs<=policy.totalMs))throw Error('研究预算配置无效');
 const controller=new AbortController(),signal=args.options?.signal?AbortSignal.any([args.options.signal,controller.signal]):controller.signal;
 let latest=null,closed=false,listener;
 const timer=setTimeout(()=>controller.abort(new ResearchBudgetError()),policy.totalMs);
 const aborted=new Promise((_,reject)=>{listener=()=>reject(signal.reason||new Error('任务已取消'));signal.addEventListener('abort',listener,{once:true});if(signal.aborted)listener();});
 try{
  return await Promise.race([runDecisionResearchWithinBudget({...args,policy,options:{...args.options,signal},onActivity:stage=>{if(!closed)args.onActivity?.(stage);},onUpdate:async value=>{if(closed||signal.aborted)return;latest=structuredClone(value);await args.onUpdate?.(value);}}),aborted]);
 }catch(error){
  if(args.options?.signal?.aborted)throw error;
  const budget=controller.signal.aborted||error.code==='RESEARCH_BUDGET',reviewIncomplete=/关键依据没有实际读取原件|最终方向的关键事实尚未复核/.test(error.message);
  const validationIncomplete=error.code==='RESEARCH_REPORT_VALIDATION';
  if(!budget&&!reviewIncomplete&&!validationIncomplete)throw error;
  closed=true;const work={...(latest||{}),policy,status:'limited',stopReason:budget?'budget_reached':validationIncomplete?'validation_limit':'review_limit',phase:'本轮研究已结束，进展已保存',finished:new Date().toISOString(),error:error.message};
  work.report=work.report||args.previous?.report||args.baseline?.report||null;
  work.completion={status:'partial',basis:'已保存实际取得的证据与阶段观点；未完成的判断没有标记为通过。',qualifiedForTrading:false};
  await args.onUpdate?.(structuredClone(work));return {limited:true,result:null,structured:work.report,decision:work};
 }finally{closed=true;clearTimeout(timer);signal.removeEventListener('abort',listener);}
}
