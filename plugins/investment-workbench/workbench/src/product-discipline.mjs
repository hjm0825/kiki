import {assert} from './core.mjs';

// Match product identity, including not-yet-held monthly investments.
export function fundamentalLossRule(policy,line){
 return !!line&&(policy?.productRules||[]).find(r=>r.code===line.code&&r.type===(line.type||'fund')&&r.lossMode==='fundamental')||null;
}
export function normalizeProductRules(input,plan){
 assert(Array.isArray(input),'单标的纪律必须为数组');
 const seen=new Set();
 return input.map(r=>{
  assert(/^\d{6}$/.test(r.code)&&['fund','etf','stock'].includes(r.type)&&r.lossMode==='fundamental','单标的纪律参数无效');
  const key=r.type+'/'+r.code;assert(!seen.has(key),'单标的纪律重复');seen.add(key);
  assert(plan.lines.some(l=>l.code===r.code&&(l.type||'fund')===r.type&&(l.positionId||l.allocationKind==='invest')),'单标的纪律对象不在投资计划内');
  return {code:r.code,type:r.type,lossMode:r.lossMode};
 });
}
export function matchesFundamentalText(line){
 return /不设固定跌幅止损/.test(line?.exitConditions||'')&&
  /不因价格下跌自动卖出或暂停定投/.test(line?.exitConditions||'');
}
