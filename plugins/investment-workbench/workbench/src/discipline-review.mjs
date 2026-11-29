import {normalizeProductRules,fundamentalLossRule,matchesFundamentalText} from './product-discipline.mjs';
import {resolvedPlan,resolvedPolicy} from './team-monthly.mjs';
import {normalizeTakeProfitRules,evaluateTakeProfit,takeProfitOverview,takeProfitCycleState,takeProfitRule} from './take-profit.mjs';
import {assert,id,now,today,hash,checkPosition,fixed} from './core.mjs';

export function isDisciplineCheckRequest(text){
 const s=String(text||'').trim().replace(/[。！!，,？?\s]+$/g,'');
 if(/(?:不要|不必|暂不|取消|停止|如何|怎么|能不能|能否|可以吗|是什么|为什么)/.test(s))return false;
 return /^(?:(?:请|帮我|现在|立即|麻烦|一下|按(?:现有|当前|约定的?|我的)?(?:计划|规则|纪律)(?:和(?:纪律|规则))?)[，,\s]*)*(?:开始|进行|执行|做一次|做|重新)?(?:核查|核对|检查)(?:(?:一下|一次)|(?:我的|现有|当前|本周)?(?:持仓|计划|规则|纪律)|(?:按(?:规则|纪律)))? *$/.test(s);
}
export const ledgerSignature=s=>hash(s.positions.map(p=>({id:p.id,asOf:p.asOf,value:p.value,shares:p.shares})).concat(s.trades));
export function saveDisciplinePolicy(db,input){
 const plan=db.list('plan').at(-1);
 assert(plan&&input.planId===plan.id,'计划已变化，请重新打开核查设置');
 const loss=fixed(input.lossThresholdPercent,6)/1e6,sell=fixed(input.sellPercent,6)/1e6,age=Number(input.maxNavAgeDays);
 assert(Number.isFinite(loss)&&loss>0&&loss<100,'亏损阈值应大于0且小于100');
 assert(Number.isFinite(sell)&&sell>0&&sell<=100,'首次卖出比例应大于0且不超过100');
 assert(Number.isInteger(age)&&age>=1&&age<=30,'净值最长允许距今1至30天');
 const positionIds=[...new Set(plan.lines.map(l=>l.positionId).filter(Boolean))];
 assert(positionIds.length||plan.lines.some(l=>l.allocationKind==='invest'&&l.code),'计划还没有投资标的');
 const productRules=normalizeProductRules(input.productRules??db.get('discipline_policy','main')?.productRules??[],plan);
 const policy={productRules,id:'main',version:id(),planId:plan.id,positionIds,lossThresholdPercent:loss,sellPercent:sell,maxNavAgeDays:age,
  takeProfitRules:normalizeTakeProfitRules(input.takeProfitRules??db.get('discipline_policy','main')?.takeProfitRules??[],db.list('position'),positionIds),basis:'opening_plus_buys_minus_cash_dividends',firstOnly:true,pauseOnTrigger:true,reviewSchedule:String(input.reviewSchedule||'').slice(0,80),draftOnly:true,created:now()};
 db.atomic(()=>{db.put('discipline_policy',policy);db.audit('discipline_policy','main',{action:'save',policy});});
 return policy;
}
export function confirmDisciplineLedger(db,{signature,through,sourceJobId=null}){
 const s=db.snapshot();assert(signature===ledgerSignature(s),'持仓或流水已改变，请先重新核查');
 assert(through===today(),'请核对截至今天的投入、赎回、分红及待确认订单');
 const prior=sourceJobId?db.get('job',sourceJobId):null;
 if(sourceJobId){assert(prior?.kind==='assistant'&&/^没有投入、赎回或分红[。！!]?$/u.test(prior.input?.text||''),'历史确认必须来自用户明确的无资金变动原话');assert(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date(prior.created))===through,'不能将旧日期的流水确认延长到今天');assert(!s.trades.length,'账本已有流水，不能沿用无交易确认');const known=prior.snapshot?.portfolio?.positions||[];assert(known.length===s.positions.length&&s.positions.every(p=>known.some(x=>x.id===p.id&&x.shares===p.currentShares/1e6)),'持仓范围已变化，请重新核对流水');}
 const confirmation={id:'main',signature,through,sourceJobId,confirmedAt:prior?.created||now(),note:'用户确认截至该日的实际流水与待确认订单均已核齐并录入；不代表平台读取了交易账户'};
 db.atomic(()=>{db.put('discipline_ledger',confirmation);db.audit('discipline_ledger','main',confirmation);});
 return confirmation;
}

export function disciplineConfiguration(snapshot,policy){
 const plan=snapshot.plans?.at(-1);
 const rows=snapshot.positions.map(p=>{
  const included=!!policy?.positionIds?.includes(p.id);
  const lossConfigured=matchesCurrentLossClause(policy,plan,p);
  const rule=takeProfitRule(policy,plan,p);
  const takeProfitRequested=/(?:收益|再)达到或超过\s*\d+(?:\.\d+)?%/.test(plan?.lines?.find(l=>l.positionId===p.id)?.exitConditions||'');
  const takeProfitConfigured=!!rule&&!rule.incompatible;
  const missing=[];
  if(!included)missing.push('尚未保存该持仓的核查设置');
  else if(!lossConfigured)missing.push('当前计划的止损条件与已保存设置需要核对');
  if(rule?.incompatible)missing.push('当前计划的循环止盈条件与已保存设置需要核对');
  else if(takeProfitRequested&&!takeProfitConfigured)missing.push('计划中的循环止盈尚未配置核查参数');
  return {positionId:p.id,lossConfigured,takeProfitConfigured,takeProfitRequested,status:missing.length?(included?'needs_review':'not_configured'):'configured',missing};
 });
 return {rows,total:rows.length,configuredCount:rows.filter(r=>r.status==='configured').length,scope:'仅表示数值核查参数已保存且与当前计划对应，不代表已核齐最新流水或全部文字条件，也不代表自动执行'};
}

export function disciplineState(db){
 const raw=db.snapshot(),snapshot={...raw,plans:raw.plans.map(p=>resolvedPlan(db,p))},policy=resolvedPolicy(db,db.get('discipline_policy','main'));
 return {configuration:disciplineConfiguration(snapshot,policy),takeProfit:takeProfitOverview(db,snapshot,policy,snapshot.plans.at(-1)),policy,ledger:db.get('discipline_ledger','main'),latest:db.list('discipline_review').at(-1)||null,signature:ledgerSignature(snapshot),today:today()};
}

const currency=n=>n==null?'未知':(n/100).toFixed(2)+'元';
const validInt=n=>Number.isSafeInteger(n)&&n>=0;


function matchesCurrentLossClause(policy,plan,p){
 if(!policy||!plan||!policy.positionIds.includes(p.id))return false;
 const configuredLine=plan.lines.find(l=>l.positionId===p.id);
 if(fundamentalLossRule(policy,configuredLine))return policy.planId===plan.id&&matchesFundamentalText(configuredLine);
 if(/不设固定跌幅止损/.test(configuredLine?.exitConditions||''))return false;
 if(policy.planId===plan.id)return true;
 // Recognize only this supported, explicit first-loss clause. A different or
 // ambiguous threshold/basis requires review; do not infer rules from general prose.
 const line=plan.lines.find(l=>l.positionId===p.id);
 if(!line)return false;
 const text=String(line.exitConditions||'').replace(/\s/g,'');
 if(/(?:取消|不采用|不再采用)[^。；]*止损|不暂停|不再停投/.test(text))return false;
 const base=text.match(/以(\d{4})年(\d{1,2})月(\d{1,2})日(\d+(?:\.\d+)?)元为观察起点/);
 const matches=[...text.matchAll(/(?:^|[，；：。])(?:单只)?亏损(?:严格)?超过(\d+(?:\.\d+)?)%时首次卖出当时(?:所持)?份额(?:的)?(\d+(?:\.\d+)?)%/g)];
 if(!base||matches.length!==1)return false;
 const rule=matches[0],asOf=base[1]+'-'+base[2].padStart(2,'0')+'-'+base[3].padStart(2,'0');
 const pause=/首次止损时同步暂停|同步暂停该基金定投/.test(text+' '+line.pauseConditions);
 const once=/不[^。；]{0,30}连续减半/.test(text+' '+line.notes);
 return asOf===p.asOf&&Math.round(Number(base[4])*100)===p.value&&Number(rule[1])===policy.lossThresholdPercent&&Number(rule[2])===policy.sellPercent&&pause&&once;
}

export function evaluateDiscipline(db,quoteResults,{date=today(),timestamp=now()}={}){
 const raw=db.snapshot(),s={...raw,plans:raw.plans.map(p=>resolvedPlan(db,p))},policy=resolvedPolicy(db,db.get('discipline_policy','main')),plan=s.plans.at(-1),confirmation=db.get('discipline_ledger','main');
 const signature=ledgerSignature(s),currentLedgerComplete=confirmation?.through===date&&confirmation.signature===signature;
 const rows=[],newLatches=[],newCycles=[];
 for(const p of s.positions){
  const line=plan?.lines.find(l=>l.positionId===p.id),trades=s.trades.filter(t=>t.positionId===p.id&&t.status!=='cancelled');
  const confirmed=trades.filter(t=>t.status==='confirmed');
  const buys=confirmed.filter(t=>t.type==='buy').reduce((n,t)=>n+t.amount+t.fee,0);
  const dividends=confirmed.filter(t=>t.type==='dividend').reduce((n,t)=>n+t.amount-t.fee,0);
  const sells=confirmed.filter(t=>t.type==='sell');
  const reinvest=confirmed.filter(t=>t.type==='reinvest').reduce((n,t)=>n+t.amount-t.fee,0);
  const linkedSales=sells.length&&sells.every(t=>{const c=t.takeProfitCycleId?db.get('take_profit_cycle',t.takeProfitCycleId):null;return c?.positionId===p.id;})&&takeProfitCycleState(db,p,s,{}).status!=='unknown';
  const saleProceeds=linkedSales?sells.reduce((n,t)=>n+t.amount-t.fee,0):0;
  const basis=p.value+buys-dividends-saleProceeds;
  const latchKey=hash([p.id,p.asOf,p.value,p.shares]),latch=db.get('discipline_latch',latchKey);
  const quoteResult=quoteResults.find(r=>r.positionId===p.id),quote=p.quote;
  const reasons=[];
  const lossPolicyMatches=matchesCurrentLossClause(policy,plan,p),fundamentalOnly=!!fundamentalLossRule(policy,line);
  const ledgerCoversNav=!!(confirmation?.signature===signature&&quote?.asOf&&confirmation.through>=quote.asOf&&confirmation.through<=date);
  if(!lossPolicyMatches)reasons.push(policy?'当前计划的首次止损条件与核查参数不一致或无法自动对应；请核对核查设置，已存持仓资料未丢失':'尚未配置可计算的首次止损参数，已存持仓资料无需重填');
  if(!ledgerCoversNav)reasons.push(confirmation?.signature!==signature?'持仓或流水自上次确认后发生变化，请核对新增或更正部分':'流水已确认至'+(confirmation?.through||'未知')+'，尚未覆盖本次净值日期'+(quote?.asOf||'未知')+'；只需补核新增期间');
  if(!quoteResult?.ok)reasons.push('本次净值刷新失败，不能把缓存当作本次最新数据');
  if(!quote||quote.kind!=='official'||!Number.isFinite(quote.nav)||quote.nav<=0)reasons.push('缺少已公布的正式净值');
  if(!quote?.asOf||quote.asOf>date||quote.asOf<p.asOf)reasons.push('净值日期无效或早于观察起点');
  const age=quote?.asOf?Math.floor((Date.parse(date)-Date.parse(quote.asOf))/86400000):null;
  if(policy&&age>policy.maxNavAgeDays)reasons.push('净值日期超出核查设置的时效范围');
  if(p.marketValue==null||p.valueDate!==quote?.asOf)reasons.push('份额与净值日期不匹配，无法使用当前估值');
  if(!validInt(p.value)||!Number.isSafeInteger(basis)||basis<=0)reasons.push('观察本金未知、非正数或超出计算范围');
  if(!Number.isSafeInteger(p.currentShares)||p.currentShares<=0)reasons.push('当前没有可核查的持有份额');
  if(trades.some(t=>t.status==='submitted'))reasons.push('有待确认申请，请先核对订单状态');
  if(confirmed.some(t=>(t.confirmationDate||t.date)>quote?.asOf))reasons.push('存在净值日期之后的流水，等待对应正式净值');
  if(sells.length&&!latch&&!linkedSales)reasons.push('起点之后已有赎回，剩余持仓基准及是否已执行首次止损需重新核对');
  const change=p.marketValue==null||!Number.isSafeInteger(basis)||basis<=0?null:p.marketValue-basis;
  const changePercent=change==null?null:change/basis*100;
  let status='unknown',action='先解决上述缺项，再判断操作。',targetShares=null,firstTrigger=null;
  if(fundamentalOnly&&lossPolicyMatches){
   status='fundamental_review';
   action='该标的未设固定跌幅止损；价格下跌本身不产生卖出或停投。按分红能力及长期持有理由另行复核；若存在缺项，补证后再判断是否继续投入。'+(latch?'历史触发记录仍保留，已取消价格止损不再沿用其处理份额。':'');
  }else if(latch){
   status='first_trigger_recorded';targetShares=latch.targetShares;firstTrigger=latch;
   action='首次触发已记录，原目标为'+(latch.targetShares/1e6).toFixed(6)+'份；先核对该次申请与成交，不再按剩余份额重新减半。暂停状态需核对交易平台，恢复须复核后手动决定。';
   if(sells.length)action+='已有赎回记录，剩余基准与再次止损条件仍待明确，不生成第二次卖出建议。';
  }else if(!reasons.length){
   // Decimal percentage comparison avoids a floating point boundary at exactly -10%.
   const pct=Math.round(policy.lossThresholdPercent*1000000);
   const triggered=BigInt(change)*100000000n < -BigInt(basis)*BigInt(pct);
   if(triggered&&!currentLedgerComplete){
    status='triggered_asof';action='截至'+quote.asOf+'的净值已触及该项亏损线；现有确认仅覆盖至'+confirmation.through+'。先核对其后新增交易和当前订单，再形成首次处理份额，本次不锁定份额或生成卖出步骤。';
   }else if(triggered){
    status='triggered';
    targetShares=Number(BigInt(p.currentShares)*BigInt(Math.round(policy.sellPercent*1000000))/100000000n);
    firstTrigger={id:latchKey,positionId:p.id,created:timestamp,policyVersion:policy.version,planId:plan.id,navDate:quote.asOf,nav:quote.nav,sharesAtTrigger:p.currentShares,targetShares,openingDate:p.asOf,openingValue:p.value};
    newLatches.push(firstTrigger);
    action='按计划草案首次触发：到原交易平台核对并申请赎回该只约'+(targetShares/1e6).toFixed(6)+'份（首次触发时份额的'+policy.sellPercent+'%，按平台允许精度核对），同步暂停该只定投；不要连带其他基金。确认成交后录入流水，不将申请当作成交。';
   }else{
    status='not_triggered';action='截至'+quote.asOf+'未触及该项亏损条件，不据此提出卖出或停投。'+(!currentLedgerComplete?'这不代表已核实'+date+'的实际账户；净值日之后若有交易或订单，应补录后再决定操作。':'')+'其他买入条件及投资理由需分别核对。';
   }
  }
  const row={lossMode:fundamentalOnly?'fundamental':'fixed_loss',lossPolicyMatches,ledgerCoversNav,currentLedgerComplete,additionalConditions:[],saleProceeds,positionId:p.id,code:p.code,name:p.name,status,action,reasons,openingDate:p.asOf,openingValue:p.value,currentValue:p.marketValue,
   nav:quote?.nav??null,navDate:quote?.asOf||null,navSource:quote?.source||null,navUrl:quote?.url||null,navFetched:quote?.fetched||null,navAgeDays:age,
   buys,dividends,reinvest,sells:sells.length,pending:trades.filter(t=>t.status==='submitted').length,basis,change,changePercent,targetShares,firstTrigger,monthlyAmount:line?.amount??null,
   formal:checkPosition(db,p.id,false)};
  row.takeProfit=evaluateTakeProfit(db,p,s,policy,plan,row,{allowTrigger:true,timestamp});
  if(row.takeProfit.newCycle)newCycles.push(row.takeProfit.newCycle);
  if(!policy?.takeProfitRules?.some(r=>r.positionId===p.id)&&/(?:收益达到或超过|再达到或超过)\s*\d+(?:\.\d+)?%/.test(line?.exitConditions||''))row.additionalConditions.push('计划中有循环止盈，但核查设置未配置该持仓；请核对设置，持仓资料无需重填');
  rows.push(row);
 }
 return {id:id(),created:timestamp,date,signature,policy,planId:plan?.id||null,planVersion:plan?.version??null,ledgerComplete:rows.length>0&&rows.every(r=>r.ledgerCoversNav),currentLedgerComplete,ledgerConfirmedThrough:confirmation?.through||null,
  draftOnly:true,rows,newLatches,newCycles,reserves:(plan?.lines||[]).filter(l=>l.allocationKind==='reserve'||!l.allocationKind&&!l.positionId).map(l=>({code:l.code,name:l.name,amount:l.amount,entryConditions:l.entryConditions})),
  limitations:['核查结构化止损、循环止盈条件及已有正式规则；投资理由是否失效、候选买入资格等文字条件仍需另行核验。','本平台不能直接读取支付宝交易或执行赎回；实际成交可能延后，不能保证亏损止于阈值。']};
}
export function formatDisciplineReview(report){
 const labels={fundamental_review:'按持有理由复核，无固定跌幅止损',triggered_asof:'截至净值日触发，待核当前账户',unknown:'暂不能判断',not_triggered:'未触发',triggered:'首次触发',first_trigger_recorded:'首次触发已记录'};
 const parts=['本次数值核查完成（不代表所有文字条件已自动核查）：依据计划草案'+(report.planVersion?' v'+report.planVersion:'')+'，不激活正式规则，不自动交易。',
  '检查日期：'+report.date+'。流水已确认至：'+(report.ledgerConfirmedThrough||'尚未确认')+'。'+(report.ledgerComplete?'已覆盖本次所用净值日期，已确认的历史资料无需重填。':'具体待核期间见下方；金额仅基于本地记录，已确认的历史资料不会因跨日丢失。')+(!report.currentLedgerComplete?'当前检查日的后续账户变化尚未确认，不能把旧确认延长到今天。':''),
  '口径：观察本金＝已保存起点市值＋确认买入总支出－现金分红；红利再投不重复计入外部投入。已关联止盈赎回按净收回调整原止损本金，原始止损起点不重置；其他赎回须核对剩余基准。循环止盈使用独立轮次起点。',
  !report.rows.length?'尚无已登记持仓，请先建立持仓起点。':'以下逐只核查：',
  report.policy?'本次已接入的默认价格条件（单标的例外见逐只结果）：单只亏损严格超过'+report.policy.lossThresholdPercent+'%，首次处理'+report.policy.sellPercent+'%份额并暂停对应定投；不会连续减半。':'尚未设置可计算的核查条件。'];
 for(const r of report.rows){
  parts.push('**'+r.name+'（'+r.code+'）：'+labels[r.status]+'**\n'+
   '已公布净值：'+(r.nav??'未知')+'；净值日期：'+(r.navDate||'未知')+'；来源：'+(r.navSource||'未知')+'。'+(r.navDate&&r.navDate!==report.date?'尚非检查当天净值，判断只对应上述净值日期。':'')+'\n'+
   '起点 '+r.openingDate+'：'+currency(r.openingValue)+'；当前市值：'+currency(r.currentValue)+'；确认买入：'+currency(r.buys)+'；现金分红：'+currency(r.dividends)+'；红利再投：'+currency(r.reinvest)+'。\n'+
   (r.sells&&!r.saleProceeds?'期间已有'+r.sells+'笔赎回，请核对剩余基准。':r.changePercent==null?'观察期变化暂不可计算。':'按本地已记录流水计算，观察期变化 '+currency(r.change)+'（'+r.changePercent.toFixed(2)+'%）。')+'\n'+
   (r.additionalConditions?.length?'设置待核：'+r.additionalConditions.join('；')+'。\n':'')+
   (r.reasons.length?'待核项：'+r.reasons.join('；')+'。\n':'')+r.action+
   (r.formal.ruleVersion?'\n另有正式规则：'+r.formal.evaluation.status+'；请在交易纪律页查看各项条件和阻挡原因。':report.policy?'\n未配置额外的高级规则卡；以上按已保存核查设置计算，无需为此重复激活。':'\n尚未保存核查设置，请先配置与计划一致的核查参数。'));
 }
 for(const r of report.rows){const t=r.takeProfit;if(!t||t.status==='not_configured')continue;
  parts.push('**'+r.name+' · 循环止盈**\n'+(t.baseline?'本轮起点 '+t.baseline.date+'：'+currency(t.baseline.value)+'；':'')+(t.returnPercent==null?'':'第'+t.number+'轮收益 '+t.returnPercent.toFixed(2)+'%（阈值 '+t.rule.thresholdPercent+'%）。')+'\n'+t.action);
 }
 for(const r of report.rows.filter(r=>r.formal.ruleVersion)){
  const evaluation=r.formal.evaluation;
  parts.push('**'+r.name+'的正式规则逐项结果**\n'+evaluation.checks.map(c=>c.name+'：'+({met:'满足',unmet:'不满足',unknown:'数据待核'}[c.state]||c.state)+(c.conditionsResult?.length?'（'+c.conditionsResult.map(x=>x.reason).join('；')+'）':'')).join('\n')+(evaluation.missing.length?'\n规则卡缺项：'+evaluation.missing.join('、'):'')+'\n正式规则的执行数量及阻挡原因请在交易纪律页核对，本次不生成交易。');
 }
 for(const r of report.reserves)parts.push(r.name+'：每月'+currency(r.amount)+'仍按原计划预留，本次核查不放行候选买入。');
 parts.push(...report.limitations);
 return parts.join('\n\n');
}
export async function runDisciplineReview(db,{fetchQuote,signal,onActivity=()=>{},date=today()}){
 const results=await Promise.all(db.list('position').map(async p=>{
  if(signal?.aborted)throw new Error('任务已取消');
  try{
   onActivity('正在查询'+p.name+'的已公布净值…');
   const quote=await fetchQuote(p);
   if(signal?.aborted)throw new Error('任务已取消');
   assert(quote.id===p.id&&quote.kind==='official','行情不是该持仓的正式净值');
   assert(/^\d{4}-\d{2}-\d{2}$/.test(quote.asOf)&&!Number.isNaN(Date.parse(quote.asOf))&&new Date(quote.asOf).toISOString().slice(0,10)===quote.asOf&&quote.asOf<=date,'行情日期无效');
   assert(Number.isFinite(quote.nav)&&quote.nav>0,'行情净值无效');
   if(!db.get('position',p.id))return {positionId:p.id,ok:false,error:'持仓已移除'};
   db.atomic(()=>{db.put('quote',quote);db.put('quote_history',{...quote,id:id(),positionId:p.id});});
   return {positionId:p.id,ok:true};
  }catch(e){return {positionId:p.id,ok:false,error:e.message};}
 }));
 if(signal?.aborted)throw new Error('任务已取消');
 const report=evaluateDiscipline(db,results,{date});
 db.atomic(()=>{for(const cycle of report.newCycles)db.put('take_profit_cycle',cycle);for(const latch of report.newLatches)db.put('discipline_latch',latch);db.put('discipline_review',{...report,newLatches:undefined,newCycles:undefined});});
 return report;
}
