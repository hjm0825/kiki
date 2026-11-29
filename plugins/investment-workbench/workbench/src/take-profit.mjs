import {assert,id,now,hash} from './core.mjs';

export const openingKey=p=>hash([p.id,p.asOf,p.value,p.shares]);
const financial=t=>({id:t.id,type:t.type,status:t.status,positionId:t.positionId,shares:t.shares,amount:t.amount,fee:t.fee,
 date:t.date,confirmationDate:t.confirmationDate,unitPrice:t.unitPrice??null,takeProfitCycleId:t.takeProfitCycleId||null});
const tradeDate=t=>t.confirmationDate||t.date;
const valueAt=(shares,nav)=>Number((BigInt(shares)*BigInt(nav)+5000000000n)/10000000000n);
export function takeProfitRule(policy,plan,p){
 const rule=policy?.takeProfitRules?.find(r=>r.positionId===p.id);
 if(!rule)return null;
 if(policy.planId===plan?.id)return rule;
 const line=plan?.lines.find(l=>l.positionId===p.id),text=String(line?.exitConditions||'').replace(/\s/g,'');
 const numeric=[...text.matchAll(/(?:收益|再)达到或超过(\d+(?:\.\d+)?)%时(?:再次)?卖出当时(?:所持)?份额(?:的)?(\d+(?:\.\d+)?)%/g)];
 const basis=text.match(/以(\d{4})年(\d{1,2})月(\d{1,2})日(\d+(?:\.\d+)?)元为观察起点/);
 const date=basis?basis[1]+'-'+basis[2].padStart(2,'0')+'-'+basis[3].padStart(2,'0'):null;
 if(!basis||date!==p.asOf||Math.round(Number(basis[4])*100)!==p.value||!numeric.length||
  numeric.some(m=>Number(m[1])!==rule.thresholdPercent||Number(m[2])!==rule.sellPercent)||
  !/每次止盈实际确认后.*确认净值乘剩余份额.*新的止盈观察起点/.test(text)||
  !/重新起算下一轮/.test(text)||/不再.*止盈|取消.*止盈/.test(text))return {...rule,incompatible:true};
 return rule;
}
export function normalizeTakeProfitRules(input,positions,positionIds){
 assert(Array.isArray(input)&&input.length<=30,'循环止盈设置格式无效');
 const seen=new Set();
 return input.map(r=>{
  assert(positionIds.includes(r.positionId)&&positions.some(p=>p.id===r.positionId),'止盈设置只适用于计划内已持有产品');
  assert(!seen.has(r.positionId),'同一持仓止盈设置重复');seen.add(r.positionId);
  const threshold=Number(r.thresholdPercent),sell=Number(r.sellPercent);
  assert(Number.isFinite(threshold)&&threshold>0&&threshold<=1000&&Math.abs(threshold*100-Math.round(threshold*100))<1e-8,'止盈阈值应大于0且最多两位小数');
  assert(Number.isFinite(sell)&&sell>0&&sell<=100&&Math.abs(sell*100-Math.round(sell*100))<1e-8,'止盈份额比例应大于0且不超过100，最多两位小数');
  return {positionId:r.positionId,thresholdPercent:threshold,sellPercent:sell,resetOnConfirmed:true};
 });
}
export function executionSignature(db,cycle){
 const p=db.get('position',cycle.positionId);
 return hash([p?openingKey(p):null,db.list('trade').filter(t=>t.positionId===cycle.positionId).map(financial)]);
}
function settlement(db,cycle,p,trades,{force=false}={}){
 const linked=trades.filter(t=>t.takeProfitCycleId===cycle.id&&t.status!=='cancelled');
 const confirmed=linked.filter(t=>t.status==='confirmed'&&t.type==='sell');
 const executed=confirmed.reduce((n,t)=>n+t.shares,0);
 const signature=executionSignature(db,cycle),manual=db.get('take_profit_close',cycle.id);
 const result={executed,remaining:Math.max(0,cycle.targetShares-executed),signature,complete:false,canClose:false};
 if(linked.some(t=>t.status==='submitted'))return {...result,reason:'本轮还有待确认申请，不能重设止盈起点'};
 if(!confirmed.length)return {...result,reason:'尚无本轮已确认卖出成交'};
 if(confirmed.some(t=>tradeDate(t)<cycle.triggerDate))return {...result,reason:'关联成交早于本轮触发日期'};
 const lastDate=confirmed.map(tradeDate).sort().at(-1),last=confirmed.filter(t=>tradeDate(t)===lastDate);
 if(last.some(t=>!Number.isSafeInteger(t.unitPrice)||t.unitPrice<=0)||new Set(last.map(t=>t.unitPrice)).size!==1)
  return {...result,reason:'最后确认日的成交净值缺失或冲突，请补齐真实确认净值，不能用当前净值代替'};
 const before=trades.filter(t=>t.status==='confirmed'&&tradeDate(t)<=lastDate);
 if(before.some(t=>t.type==='sell'&&!t.takeProfitCycleId))return {...result,reason:'期间有未关联用途的赎回，请先核对其所属止盈轮次或其他退出安排'};
 let shares=p.shares;
 for(const t of before){if(['buy','reinvest'].includes(t.type))shares+=t.shares;else if(t.type==='sell')shares-=t.shares;}
 if(!Number.isSafeInteger(shares)||shares<0)return {...result,reason:'剩余份额无法核实'};
 const nav=last[0].unitPrice,value=valueAt(shares,nav);
 if(!Number.isSafeInteger(value))return {...result,reason:'确认后市值超出计算范围'};
 const proof=hash([openingKey(p),cycle.id,before.map(financial),nav,shares]);
 const basis={date:lastDate,value,shares,nav,excludedTradeIds:before.map(t=>t.id),settlementHash:proof};
 const enough=executed>=cycle.targetShares,manualValid=manual?.settlementHash===proof;
 return {...result,canClose:true,basis,complete:enough||manualValid||force,reason:enough||manualValid||force?null:'本轮部分成交，未确认部分不触发下一轮',manual:!!manualValid};
}
export function closeTakeProfitCycle(db,{cycleId,signature,confirmed}){
 assert(confirmed===true,'需要确认本轮实际成交已结束');
 const cycle=db.get('take_profit_cycle',cycleId);assert(cycle,'止盈轮次不存在');
 assert(signature===executionSignature(db,cycle),'流水已变化，请刷新后核对实际成交');
 const p=db.get('position',cycle.positionId);assert(p&&openingKey(p)===cycle.openingKey,'持仓起点已更正，先复核止盈历史');
 const result=settlement(db,cycle,p,db.list('trade').filter(t=>t.positionId===p.id),{force:true});
 assert(result.canClose,result.reason||'缺少实际成交依据');
 db.atomic(()=>{db.put('take_profit_close',{id:cycle.id,positionId:cycle.positionId,signature,settlementHash:result.basis.settlementHash,confirmedAt:now(),executed:result.executed,target:cycle.targetShares,reason:'用户确认本轮实际成交结束，按实际剩余份额重新起算；保留与原目标差异'});db.audit('take_profit_close',cycle.id,{executed:result.executed,target:cycle.targetShares});});
 return result;
}
export function takeProfitCycleState(db,p,snapshot,rule){
 const trades=snapshot.trades.filter(t=>t.positionId===p.id),key=openingKey(p);
 const cycles=db.list('take_profit_cycle').filter(c=>c.positionId===p.id).sort((a,b)=>a.number-b.number);
 let baseline={date:p.asOf,value:p.value,shares:p.shares,excludedTradeIds:[],settlementHash:null},parent=null;
 const history=[];
 for(const cycle of cycles){
  if(cycle.openingKey!==key)return {status:'unknown',reason:'持仓起点与已有止盈记录不同，请先复核历史轮次',history,baseline};
  if(cycle.parentId!==(parent?.id||null)||cycle.parentSettlementHash!==baseline.settlementHash)
   return {status:'unknown',reason:'前轮成交或基准已更正，与后续轮次不一致，请先复核周期记录',history,baseline};
  if((cycle.triggerTrades||[]).some(old=>!trades.some(t=>t.id===old.id&&hash(financial(t))===hash(old))))
   return {status:'unknown',reason:'触发时的历史流水已更正或移除，请复核原目标，不能自动重复卖出',history,baseline};
  const settled=settlement(db,cycle,p,trades);
  history.push({...cycle,execution:settled});
  if(!settled.complete&&cycle!==cycles.at(-1))return {status:'unknown',reason:'前轮成交已更正，须复核后续轮次',history,baseline};
  if(!settled.complete)return {status:'pending',cycle,execution:settled,baseline,history,number:cycle.number};
  baseline=settled.basis;parent=cycle;
 }
 const included=trades.filter(t=>t.status==='confirmed'&&!baseline.excludedTradeIds.includes(t.id));
 const otherSell=included.some(t=>t.type==='sell');
 const inputs=included.filter(t=>t.type==='buy').reduce((n,t)=>n+t.amount+t.fee,0);
 const dividends=included.filter(t=>t.type==='dividend').reduce((n,t)=>n+t.amount-t.fee,0);
 const basis=baseline.value+inputs-dividends;
 const change=p.marketValue!=null&&basis>0?p.marketValue-basis:null;
 const rate=change!=null?change/basis*100:null;
 const reason=otherSell?'本轮有未关联的赎回，请先核对用途，不能自行重置止盈基准':
  included.some(t=>tradeDate(t)<baseline.date)?'补入了早于本轮起点的历史交易，请复核轮次':
  baseline.shares===0?'本轮成交后已无剩余份额，后续新投入需另设起点':
  !Number.isSafeInteger(basis)||basis<=0?'本轮观察本金非正数或不可计算':
  !p.valueDate||p.marketValue==null||p.valueDate<baseline.date?'当前估值早于本轮确认起点，等待相应正式净值':null;
 return {status:reason?'unknown':'ready',reason,baseline,basis,change,returnPercent:rate,number:cycles.length+1,parentId:parent?.id||null,history};
}
export function evaluateTakeProfit(db,p,snapshot,policy,plan,row,{allowTrigger=false,timestamp=now()}={}){
 const configured=policy?.takeProfitRules?.find(r=>r.positionId===p.id),rule=takeProfitRule(policy,plan,p);
 if(!configured)return {status:'not_configured',action:'本持仓未配置循环止盈'};
 const state=takeProfitCycleState(db,p,snapshot,rule);
 if(rule?.incompatible)return {...state,rule,status:'unknown',action:'计划中的止盈条件已改变或无法对应，请核对循环止盈设置'};
 if(state.status==='unknown')return {...state,rule,action:state.reason};
 if(state.status==='pending')return {...state,rule,status:'pending',targetShares:state.cycle.targetShares,
  action:'第'+state.number+'轮目标已固定为'+(state.cycle.targetShares/1e6).toFixed(6)+'份，已确认'+(state.execution.executed/1e6).toFixed(6)+'份。'+state.execution.reason+'；不因重复核查再卖一半。实际成交关联本轮后，按最后确认净值与剩余份额自动起算下一轮；若实际成交已结束但存在份额差异，可核对后结束本轮。'};
 const reasons=(row.reasons||[]).filter(r=>!r.includes('首次止损')&&!r.includes('起点之后已有赎回')&&!(row.saleProceeds>0&&r.includes('观察本金未知')));
 if(row.status==='triggered'||row.status==='first_trigger_recorded')reasons.push('独立止损已触发或已记录，先复核退出与停投安排，不叠加新的止盈卖出');
 if(reasons.length)return {...state,rule,status:'unknown',action:reasons.join('；')};
 const reached=state.change!=null&&BigInt(state.change)*100000000n>=BigInt(state.basis)*BigInt(Math.round(rule.thresholdPercent*1e6));
 if(!reached)return {...state,rule,status:'not_triggered',action:'第'+state.number+'轮收益未达到'+rule.thresholdPercent+'%，不因止盈条件卖出；原定投与独立停投约定保留'};
 if(!row.currentLedgerComplete||!allowTrigger)return {...state,rule,status:'triggered_asof',action:'截至所用净值已达到第'+state.number+'轮止盈线；先核齐当前流水，再通过“开始核查”固定本轮份额，不能把历史判断当作已成交'};
 const targetShares=Number(BigInt(p.currentShares)*BigInt(Math.round(rule.sellPercent*1e6))/100000000n);
 const cycle={id:id(),positionId:p.id,openingKey:openingKey(p),number:state.number,parentId:state.parentId,
  parentSettlementHash:state.baseline.settlementHash,triggerDate:p.valueDate,created:timestamp,targetShares,sharesAtTrigger:p.currentShares,
  thresholdPercent:rule.thresholdPercent,sellPercent:rule.sellPercent,baseline:state.baseline,
  triggerTrades:snapshot.trades.filter(t=>t.positionId===p.id&&t.status==='confirmed').map(financial)};
 return {...state,rule,status:'triggered',cycle,newCycle:cycle,targetShares,
  action:'第'+state.number+'轮止盈达到'+rule.thresholdPercent+'%，本轮固定处理'+(targetShares/1e6).toFixed(6)+'份（当时份额的'+rule.sellPercent+'%）。在原交易平台核对允许精度后操作，实际成交录入并关联本轮；确认前不重置起点。止盈本身不暂停原定投，独立停投条件仍有效'};
}
export function takeProfitOverview(db,snapshot,policy,plan){
 return snapshot.positions.map(p=>{
  const rule=takeProfitRule(policy,plan,p);if(!rule)return null;
  return {positionId:p.id,name:p.name,rule,...takeProfitCycleState(db,p,snapshot,rule)};
 }).filter(Boolean);
}
