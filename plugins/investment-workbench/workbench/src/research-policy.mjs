import {createHash} from 'node:crypto';
export const researchPolicy=Object.freeze({version:1,collectionMs:300000,totalMs:360000,maxModelCalls:3,maxSearchCalls:24,maxNewFetches:8,noProgressSearches:3});
export const researchNecessityInstruction="证据分级：每个checks和gaps都填写requiredFor（conclusion/buy_execution/optional_precision）及reason。conclusion仅限会改变当前方向的关键事实：标的身份、关键数字的日期与定义、核心盈利或估值依据、实质冲突；必须说明为何会改变建议，不能把全部背景数据列为必需。buy_execution用于用户明确的买入硬条件或实际执行条件，只限制相应标的买入，不冻结方向比较和月度计划。optional_precision用于不会改变当前方向的更精确计算、供应商底层算法重建、全成分穷尽审计等补充，明确不需为此继续研究。可靠已披露读数在口径匹配时可支撑观点，不默认要求独立复算；已经做的计算仍须算对，不能把错误数字降级后使用。用户明确要求的精确筛选或复算不能悄悄改为通过，但只影响对应条件。缺口若会使核心论点站不住，应缩小结论适用范围或改变建议，不能将关键缺口伪装成精度补充。每类都解释其实际决策影响；非必要计算留作可选附录，不占据报告开头，也不自动触发下一轮。";
export const researchBoundaryInstruction='研究以形成可用判断为目标，不以消除所有不确定性为目标。核心事实优先官方或原始披露，可靠第三方读数注明来源与口径；存在会改变方向的实质冲突时不宣称冲突已解决。来源可追溯、日期口径明确、关键依据已读、正反观点已回应，就结束本轮；局部缺项仅保留其具体影响。默认不要求对供应商数据从底层财报独立重建；用户明确要求的独立复算仍单独保留，不偷换口径或判成通过。既有相同原件的读取记录可复用，不为复核而重读。最多两阶段加一次定向修正，不因缺项重开研究。每取得一组实质结论就调用research_checkpoint保存，最迟在第三次取证工具之后保存一次，之后有变化及时更新。时间、搜索或无增量上限触发后立即整理已有结论，不换工具绕过上限。';
export function sourceFingerprint(source){return source?createHash('sha256').update(JSON.stringify([source.id,source.sha256||null,source.sha256?null:source.retrievedAt||null,source.bytes||null,source.url||null])).digest('hex'):null;}
export function readableEvidence(manifest,ledger={}){return new Set(manifest.sources.filter(s=>ledger[s.id]===sourceFingerprint(s)).map(s=>s.id));}
export const checkpointToolSpec={type:'function',name:'research_checkpoint',description:'及时保存已取得的阶段结论，页面立即显示；不代表最终验证或交易许可。必须引用已读原件，复算结论须引用实际计算记录。',inputSchema:{type:'object',properties:{summary:{type:'string'},findings:{type:'array',items:{type:'object',properties:{claim:{type:'string'},asOf:{type:'string'},scope:{type:'string'},kind:{type:'string',enum:['disclosed','calculated','inference']},sourceIds:{type:'array',items:{type:'string'}},calculationIds:{type:'array',items:{type:'string'}}},required:['claim','asOf','scope','kind','sourceIds','calculationIds'],additionalProperties:false}},nextStep:{type:'string'}},required:['summary','findings','nextStep'],additionalProperties:false}};
export function validateCheckpoint(input,manifest,ledger){
 const fail=m=>{throw Error(m);};
 if(!input||typeof input.summary!=='string'||!input.summary.trim()||input.summary.length>1000||typeof input.nextStep!=='string'||input.nextStep.length>1500)fail('阶段摘要或下一步无效');
 if(!Array.isArray(input.findings)||!input.findings.length||input.findings.length>8||JSON.stringify(input).length>14000)fail('每次保存1至8条简洁结论');
 const sourceIds=new Set(manifest.sources.map(s=>s.id)),calculations=new Set(manifest.calculations.map(c=>c.id)),read=readableEvidence(manifest,ledger);
 for(const f of input.findings){
  if(typeof f.claim!=='string'||!f.claim.trim()||typeof f.asOf!=='string'||!f.asOf.trim()||typeof f.scope!=='string'||!f.scope.trim()||!['disclosed','calculated','inference'].includes(f.kind))fail('阶段结论须说明日期、口径与事实类型');
  if(!Array.isArray(f.sourceIds)||!f.sourceIds.length||!f.sourceIds.every(id=>sourceIds.has(id))||!f.sourceIds.some(id=>read.has(id)))fail('阶段结论需要已实际读取的来源');
  if(!Array.isArray(f.calculationIds)||!f.calculationIds.every(id=>calculations.has(id))||(f.kind==='calculated'&&!f.calculationIds.length))fail('复算结论需要真实计算记录');
 }
 return {...structuredClone(input),findings:input.findings.map(f=>({...structuredClone(f),sourceUrls:f.sourceIds.map(id=>manifest.sources.find(s=>s.id===id)?.url).filter(url=>/^https?:\/\//.test(url||''))}))};
}
export function completionAssessment(report){
 const p=report.parsed,items=[...(p.gaps||[]).map(g=>({...g,label:g.topic})),...(p.checks||[]).filter(c=>c.result==='unresolved').map(c=>({...c,label:c.question}))];
 const topics=filter=>[...new Set(items.filter(filter).map(i=>i.label))];
 const remainingTopics=topics(i=>i.requiredFor!=='optional_precision');
 return {status:remainingTopics.length?'usable_with_limits':'usable',basis:'关键依据已有原件读取记录，来源、日期和口径可追溯，已完成正反观点比较；研究完成不等于具体买入条件通过。',remainingTopics,conclusionTopics:topics(i=>i.requiredFor==='conclusion'),executionTopics:topics(i=>i.requiredFor==='buy_execution'),optionalTopics:topics(i=>i.requiredFor==='optional_precision'),qualifiedForTrading:false};
}
export class ResearchBudgetError extends Error{constructor(){super('本轮研究达到投入上限，已有进展已保留');this.code='RESEARCH_BUDGET';}}
