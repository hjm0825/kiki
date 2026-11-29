import {assert,today} from './core.mjs';
export const formalIntents=new Set(['security','industry','portfolio','dca_create','dca_rebuild']);
export const deltaIntents=new Set(['dca_adjust','discipline_adjust']);
export const workflowIntents=['industry_watch','market_review','discussion','holding_check','security','industry','portfolio','review','optimize','discovery','dca_create','dca_rebuild','dca_adjust','discipline_adjust'];
const s={type:'string'},ss={type:'array',items:s};
const obj=p=>({type:'object',properties:p,required:Object.keys(p),additionalProperties:false});
export const sections=['conclusion','analysis','strategy','risk','synthesis','execution'];
export const sectionLabels={conclusion:'结论与建议',analysis:'核心矛盾、证据与传导',strategy:'策略方案与金额推导',risk:'风控核查与异议',synthesis:'总监权衡',execution:'执行与重新评估条件'};
export const coverageSchema=obj({code:s,status:{type:'string',enum:['include','exclude','defer']},reason:s,evidenceIds:ss});
export const reportSchema=obj({conclusion:s,body:s,sections:obj(Object.fromEntries(sections.map(k=>[k,s]))),monthlyProposal:{anyOf:[{type:'null'},obj({budgetCents:{type:'integer',minimum:0},investmentDay:{type:'integer',minimum:0,maximum:31},allocations:{type:'array',items:obj({code:s,amountCents:{type:'integer',minimum:0}})},reason:s})]},coverage:{type:'array',items:coverageSchema},checks:{type:'array',items:obj({claim:s,codes:ss,critical:{type:'boolean'},evidenceIds:ss,result:{type:'string',enum:['verified','unavailable','resolved']},impact:s})},evidenceIds:ss,uncertainties:ss,opinion:{type:'string',enum:['buy','sell','hold','discuss','not_applicable']},important:{type:'boolean'}});
export const reviewSchema=obj({conclusion:s,body:s,evidenceIds:ss,uncertainties:ss,opinion:{type:'string',enum:['discuss','not_applicable']},important:{type:'boolean'},disposition:{type:'string',enum:['accepted','revise','blocked']},requests:{type:'array',items:obj({role:{type:'string',enum:['researcher','strategist','evidence']},codes:ss,question:s,nextPath:s})}});
export const discoverySchema=obj({conclusion:s,body:s,scope:s,candidates:{type:'array',items:obj({code:s,name:s,type:{type:'string',enum:['fund','etf','stock']},features:s,advantages:s,risks:s,differences:s,suitability:s,feesAndAccess:s,priorityReason:s,asOf:{type:'string',pattern:'^\\d{4}-\\d{2}-\\d{2}$',description:'核验日期，严格YYYY-MM-DD；各来源适用日期另写入features或feesAndAccess，不在本字段拼接说明'},evidenceIds:ss,unverified:ss})},evidenceIds:ss,uncertainties:ss,opinion:{type:'string',enum:['discuss','not_applicable']},important:{type:'boolean'}});
export const changeSchema=obj({conclusion:s,body:s,evidenceIds:ss,uncertainties:ss,opinion:{type:'string',enum:['discuss','hold','not_applicable']},important:{type:'boolean'},scope:{type:'string',enum:['unchanged','local','global','unknown']},codes:ss,reason:s,baselineIds:ss,checkedCodes:ss,actionTrigger:{type:'string',enum:['none','action_change','rationale_doubt','unknown']},actionReason:s});
export const workflowInstruction='2026-11-10升级：industry_watch用于三个重点行业的选择与持续更新，工作流5每日首次更新，工作流6先核当前事实，查仓按节点、反证、重要变化或主动请求更新行业；同日复用有效结果；明确查新则刷新。未结观察由程序读取并主动核查，不依靠聊天记忆。研究须解释竞争力量、主导判断及证据权重、具体政策传导和预期差，PE/PB只是辅助。总监对新手讲清结论、变化、影响和原因。此增量优先于旧新闻配额和一般关注仅内部保存口径。 用户已确认2026-11-08工作流：discovery为模糊方向候选发现，轻量介绍基本事实、差异及优先研究倾向，不给买入金额或准入通过；用户选择后才正式研究。dca_create/dca_rebuild须逐只研究给定候选，dca_adjust按变动影响复核。discipline_adjust仅调整纪律，由总监复用有效研究拟稿，独立风控检查新增风险和执行漏洞；研究员/策略师仅补具体新事实或计算。dca_adjust按影响复核资金、比例、风险和日期，不默认全量重研。security/industry/portfolio及新建或重制定投正式研究必须有研究员、策略师、独立风控实际产物。有效原件和未变化计算可复用，更新适用日期并形成当前结论。研究不适合直接剔除，不自动补找替代、不为用满预算强行买入。持仓检查只在新事实可能改变加仓、减仓、暂停、退出等动作或关键持有依据有重大疑点时升级；普通波动与一般关注事项不升级。先交持仓行动判断，不按新闻条数采集。行情研判距上次成功三个自然月到期后首次使用、主动要求或发现重大冲突时执行；普通查仓不重做。后发现行动变化要明确修订。持仓检查用已验收研究基线和新公告消息形成变化清单，不默认全量重研；局部变化只深入受影响对象及组合，整体依据失效才全量。总监自主补证核算、解决错引，实质修正重新挑战。关键准入事实客观不可得则暂不纳入，不能带未核实硬条件给可买结论。正式交付完整六部分报告，不压缩为结论摘要。起点之前成本不再追问，收益使用已确认观测起点及之后真实流水。所有建议未采纳前不改变计划或成交。';
export function validateReport(body,targets){
 for(const k of sections)assert(typeof body.sections?.[k]==='string'&&body.sections[k].trim(),'完整报告缺少：'+sectionLabels[k]);
 assert(Array.isArray(body.coverage),'报告缺少逐对象研究结论');
 const keys=body.coverage.map(c=>c.code);assert(new Set(keys).size===keys.length,'研究覆盖对象重复');
 for(const code of targets)assert(keys.includes(code),'未完整研究选定对象：'+code);
 assert(keys.every(code=>targets.includes(code)),'不得自动扩展本次研究候选');
 for(const c of body.coverage){assert(['include','exclude','defer'].includes(c.status)&&c.reason?.trim(),'逐对象结论无效');assert(Array.isArray(c.evidenceIds)&&c.evidenceIds.length,'逐对象结论必须有归档依据');}
 assert(body.checks?.length,'缺少关键事实核查记录');
 for(const c of body.checks){assert(['verified','unavailable','resolved'].includes(c.result)&&c.claim?.trim()&&c.impact?.trim()&&c.evidenceIds?.length,'关键事实核查缺少依据或影响');assert(Array.isArray(c.codes)&&c.codes.length&&c.codes.every(code=>targets.includes(code)),'核查记录须关联本次对象');if(c.critical&&c.result==='unavailable')for(const code of c.codes)assert(body.coverage.find(v=>v.code===code)?.status!=='include','关键准入事实未核实的对象须暂不纳入：'+code);}
 if(body.monthlyProposal){const p=body.monthlyProposal;assert(Number.isSafeInteger(p.budgetCents)&&p.budgetCents>=0,'月度预算单位须为分');assert(Array.isArray(p.allocations)&&new Set(p.allocations.map(l=>l.code)).size===p.allocations.length,'月度建议明细重复');for(const l of p.allocations){assert(Number.isSafeInteger(l.amountCents)&&l.amountCents>=0,'月度金额单位须为分');assert(body.coverage.some(c=>c.code===l.code&&(l.amountCents===0||c.status==='include')),'未准入标的不能分配投资金额');}assert(p.allocations.reduce((s,l)=>s+l.amountCents,0)<=p.budgetCents,'月度建议超过预算');}
 return body;
}
export function validateDiscovery(body){
 assert(body.scope?.trim()&&Array.isArray(body.candidates),'候选范围或数量无效');
 const seen=new Set();for(const c of body.candidates){assert(/^\d{6}$/.test(c.code)&&!seen.has(c.code),'候选代码无效或重复');seen.add(c.code);for(const key of ['name','features','advantages','risks','differences','suitability','priorityReason','feesAndAccess'])assert(c[key]?.trim(),'候选介绍缺少'+key);assert(/^\d{4}-\d{2}-\d{2}$/.test(c.asOf)&&!Number.isNaN(Date.parse(c.asOf))&&new Date(c.asOf).toISOString().slice(0,10)===c.asOf&&c.asOf<=today()&&c.evidenceIds?.length,'候选基本事实须关联有效日期与证据');}
 return body;
}

export function validateCoverage(body,targets){
 assert(Array.isArray(body.coverage),'核心岗位缺少逐对象研究交付');
 for(const code of targets)assert(body.coverage.some(c=>c.code===code&&c.reason?.trim()&&c.evidenceIds?.length),'核心岗位未覆盖：'+code);
 assert(body.coverage.every(c=>targets.includes(c.code)),'核心岗位不得扩展候选范围');return body;
}
