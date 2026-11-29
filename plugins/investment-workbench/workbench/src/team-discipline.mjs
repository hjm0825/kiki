import {fundamentalLossRule,matchesFundamentalText} from './product-discipline.mjs';
import {assert} from './core.mjs';

export function disciplineCards(plan,policy,{evidenceIds=[],reason='用户确认的纪律版本'}={}){
 assert(plan&&policy&&policy.planId===plan.id,'计划与纪律参数版本不一致');
 return plan.lines.filter(l=>l.positionId).map(line=>{
  const takeProfit=policy.takeProfitRules?.find(r=>r.positionId===line.positionId),fundamentalOnly=!!fundamentalLossRule(policy,line);
  return {id:line.positionId,positionId:line.positionId,holding:'每月'+line.amount/100+'元，'+plan.investmentDay+'日安排；'+plan.nonTradingDayPolicy+'。',buy:line.entryConditions||'买入条件待核对',dividendMode:line.dividendMode||null,pause:fundamentalOnly?line.pauseConditions:'观测口径亏损严格超过'+policy.lossThresholdPercent+'%，首次卖出当时份额'+policy.sellPercent+'%并停投；投资理由确认失效先停投。',resume:line.resumeConditions||'恢复条件待核对',sell:fundamentalOnly?line.exitConditions:'首次亏损 >'+policy.lossThresholdPercent+'% → 卖出当时份额'+policy.sellPercent+'%，不连续减半。'+(takeProfit?'止盈收益 ≥'+takeProfit.thresholdPercent+'% → 卖出当时份额'+takeProfit.sellPercent+'%；确认成交后以剩余市值重置下一轮止盈基准。':'未设置循环止盈线。'),details:line.exitConditions+'\n'+line.notes,reason,evidenceIds,planId:plan.id,policyVersion:policy.version};
 });
}
export function validateDisciplineText(plan,policy){
 for(const line of plan.lines.filter(l=>l.positionId||l.allocationKind==='invest')){
  assert(Number.isSafeInteger(line.amount)&&line.amount>=0,'月度金额必须明确');
  const text=line.exitConditions||'';
  const fundamentalOnly=!!fundamentalLossRule(policy,line);
  if(fundamentalOnly){
   assert(matchesFundamentalText(line),'须明确不设固定跌幅止损且价格下跌本身不触发卖出停投');
   assert(line.pauseConditions&&line.resumeConditions,'按持有理由复核仍须明确暂停与恢复条件');
   assert(!/亏损(?:严格)?超过\s*\d+(?:\.\d+)?%时首次卖出/.test(text),'单标的无价格止损与卖出条款冲突');
  }
  const losses=[...text.matchAll(/亏损(?:严格)?超过\s*(\d+(?:\.\d+)?)%/g)];
  if(!fundamentalOnly)assert(losses.length&&losses.every(m=>Number(m[1])===policy.lossThresholdPercent),'文字止损阈值与计算参数不一致');
  const sales=[...text.matchAll(/首次卖出当时(?:所持)?份额(?:的)?\s*(\d+(?:\.\d+)?)%/g)];
  if(!fundamentalOnly)assert(sales.length&&sales.every(m=>Number(m[1])===policy.sellPercent),'文字首次卖出比例与计算参数不一致');
  if(!fundamentalOnly)assert(/不[^。；]{0,30}连续减半/.test(text+' '+line.notes),'需要明确首次执行限制，不得连续减半');
  const tp=policy.takeProfitRules?.find(r=>r.positionId===line.positionId),thresholds=[...text.matchAll(/(?:收益|再)达到或超过\s*(\d+(?:\.\d+)?)%/g)];
  assert(tp?thresholds.length&&thresholds.every(m=>Number(m[1])===tp.thresholdPercent):!thresholds.length,'文字循环止盈与计算参数不一致');
 }
}
