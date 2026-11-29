import {activeProfile} from './local-profile.mjs';
import {ledgerSignature} from './discipline-review.mjs';
import {today} from './core.mjs';

const triggered = new Set(['triggered','triggered_asof','first_trigger_recorded','pending']);

export function holdingBrief(review) {
 if (!review?.rows?.length) return null;
 const boundaries = [], blockers = [], actions = [], fundamental = [];
 for (const row of review.rows) {
  const label = row.code + ' ' + row.name;
  const profit = row.takeProfit;
  if (triggered.has(row.status)) actions.push(label + ' · ' + row.action);
  if (triggered.has(profit?.status)) actions.push(label + ' · ' + profit.action);
  if (row.formal?.ruleVersion) blockers.push(label + ' · 另有已启用规则，请核对规则卡。');
  const reasons=[...(row.reasons || []),...(row.additionalConditions || [])];
  if (!['not_triggered','fundamental_review'].includes(row.status) && !triggered.has(row.status) && !reasons.length) reasons.push('原核查缺少有效的纪律结论，请更新。');
  if (profit?.status === 'unknown') reasons.push(profit.action || '止盈条件待核实');
  if (reasons.length) {
   blockers.push(label + ' · ' + [...new Set(reasons)].join('；'));
   continue;
  }
  if (row.lossMode === 'fundamental') fundamental.push(row.code);
  if (!review.currentLedgerComplete || !(row.currentValue > 0)) continue;
  const add = (kind,basis,threshold,sellPercent) => {
   if (!(basis > 0 && threshold > 0)) return;
   const loss = kind === '止损';
   const distance = loss ? row.currentValue - basis * (1-threshold/100) : basis * (1+threshold/100) - row.currentValue;
   boundaries.push({code:row.code,name:row.name,kind,navDate:row.navDate,threshold,sellPercent,
    gapCents:Math.max(0,Math.round(distance)),gapPercent:Math.max(0,distance/row.currentValue*100)});
  };
  if (row.status === 'not_triggered') add('止损',row.basis,review.policy?.lossThresholdPercent,review.policy?.sellPercent);
  if (profit?.status === 'not_triggered') add('止盈',profit.basis,profit.rule.thresholdPercent,profit.rule.sellPercent);
 }
 if (!review.currentLedgerComplete) blockers.unshift(review.ledgerConfirmedThrough===review.date?'已记录的持仓或流水发生变化，请重新核对。':'流水确认截至'+(review.ledgerConfirmedThrough || '未知')+'，请核对之后的买卖、分红和待确认订单。');
 boundaries.sort((a,b)=>a.gapPercent-b.gapPercent);
 const headline = actions.length ? '已到纪律处理或订单复核节点' : blockers.length ? '价格纪律仍有待核事项' : '价格纪律已核实，本次没有触发买卖条件';
 const nearest=boundaries[0] || null;
 let next='';
 if (nearest) {
  const loss=nearest.kind==='止损';
  next=nearest.code+' '+nearest.name+'最接近'+nearest.kind+'线。份额和流水不变时，市值再'+(loss?'跌':'涨')+'约 '+(nearest.gapCents/100).toFixed(2)+' 元（'+nearest.gapPercent.toFixed(2)+'%）到达边界。'+(loss?'亏损严格超过':'本轮收益达到')+nearest.threshold+'% 时，按约定复核'+(loss?'首次处理':'本轮处理')+'当时份额的 '+nearest.sellPercent+'%'+(loss?'，并暂停该项定投':'')+'。下一份正式净值优先核对。';
 }
 const valuations=review.rows.map(r=>({code:r.code,name:r.name,nav:r.nav,navDate:r.navDate,currentValue:r.currentValue,lossMode:r.lossMode,status:r.status,changePercent:r.changePercent,takeProfit:r.takeProfit?.status}));
 return {valuations,reviewId:review.id,date:review.date,navDates:[...new Set(review.rows.map(r=>r.navDate).filter(Boolean))],headline,actions,blockers,nearest,next,fundamental,
  text:[headline,...actions,...blockers,next,fundamental.length?fundamental.join('、')+' 按持有理由复核，无固定跌幅止损。':''].filter(Boolean).join('\n')};
}

// Do not reuse a price decision after changes in orders, policy, ledger confirmation or valuation.
export function currentHoldingBrief(db,snapshot) {
 const entry=db.db.prepare("SELECT data FROM records WHERE kind='discipline_review' ORDER BY rowid DESC LIMIT 1").get();
 if (!entry) return null;
 const review=JSON.parse(entry.data);
 if (review.date!==today() || review.signature!==ledgerSignature(snapshot) ||
     review.planId!==snapshot.plans.at(-1)?.id || review.policy?.version!==db.get('discipline_policy','main')?.version ||
     review.ledgerConfirmedThrough!==db.get('discipline_ledger','main')?.through ||
     !snapshot.positions.every(p=>review.rows.some(r=>r.positionId===p.id && r.navDate===p.quote?.asOf && r.nav===p.quote?.nav && r.currentValue===p.marketValue))) return null;
 return holdingBrief(review);
}

function isChannelCheck(row){
 const question=row.question||'';
 return /限额|限购|限大额|限制大额|大额申购.{0,18}(?:限|受理)|原额受理|按原额.{0,12}扣款|(?:定投|扣款|申购).{0,12}(?:能否|是否).{0,12}(?:受理|限制)|(?:渠道|支付宝).{0,18}(?:受理|扣款失败)/.test(question);
}
function coversChannel(row,code){
 if(row.code===code)return isChannelCheck(row);
 if(row.code!=='组合')return false;
 // A portfolio order check can explicitly cover a named fund alongside other orders.
 return (row.question||'').split(/[，。；！？]|以及/).some(clause=>clause.includes(code)&&(isChannelCheck({question:clause})||/元.{0,10}(?:能否|是否).{0,5}受理/.test(clause)));
}
function generatedChannelRow(row){
 return row.kind==='channel_limit_fallback'||(/^渠道限额能否覆盖原定投 [\d,.]+ 元？$/.test(row.question)&&['核对渠道实际受理金额，决定能否按原额扣款。','核对渠道实际受理金额，决定能否按原额扣款。 限额不足时不拆单。'].includes(row.consequence));
}
// The channel limit qualifies the next order, including when the quote generated the row.
function retainNoSplit(row,noSplitCodes){
 const code=noSplitCodes.find(target=>coversChannel(row,target));
 if(!code||!(/限额|限购|限大额|大额申购|实际可扣额度|受理.{0,10}(?:金额|原额|额度)|[\d,]+元是否可受理/.test(row.question)||generatedChannelRow(row)))return row;
 if(/(?:不(?:得|可|能|应)?|禁止|避免)拆单/.test([row.question,row.deadline,row.consequence].join(' ')))return row;
 const instruction=row.code==='组合'?code+' 限额不足时不拆单。':'限额不足时不拆单。';
 return {...row,consequence:[row.consequence,instruction].filter(Boolean).join(' ')};
}

const unresolvedCutoff=text=>/(?:截止|最迟)[^。；！？]{0,22}(?:未核清|未能核清|无法核清|无法核实|未能核实|仍待核实)/.test(text||'');
// A writer may put the same unresolved deadline in a separate row. Only fold
// that row into the original observation when its trigger and order amount match.
function foldCutoffDetail(rows,owner){
 const ownerText=owner.question+' '+owner.consequence;
 let merged=owner;
 const retained=[];
 for(const row of rows){
  const question=row.question||'';
  const trigger=question.split(/[？?。]/,1)[0];
  const timing=row.deadline||'';
  const condition=row.consequence||'';
  if(row===owner||row.observationId||row.code!==owner.code||/渠道|订单|撤销|现金分红|红利再投|已证实|已确认受损/.test(trigger)||
     !/派息|用途|关键威胁/.test(trigger)||!/(?:截止|最迟)[^。？；]{0,24}(?:未核清|未能核清|无法核清|无法核实|无法排除|未能排除)/.test(trigger)||
     !/^(?:若|如果|如)?[^。，；]{0,25}(?:截止|最迟)[^。，；]{0,18}未核清[，,]/.test(condition)){
   retained.push(row);continue;
  }
  const [decision,...effects]=condition.slice(condition.search(/[，,]/)+1).split(/[，。；]/).map(s=>s.trim()).filter(Boolean);
  const amount=decision?.match(/^(?:建议|只|仅|先|用户|讨论|按原纪律)*暂停(?:当期|本期|下一期|下期)?(?:新增|投入|定投|扣款)([\d,]+)元$/);
  if(!amount||!ownerText.includes(amount[1]+'元')||!/暂停/.test(ownerText)){
   retained.push(row);continue;
  }
  const details=question.slice(trigger.length).replace(/^[？?。]\s*/,'').trim();
  const next=timing.split(/[。；]/).map(s=>s.trim()).filter(Boolean).filter(s=>{
   if(/^(?:下一期|下期|下一)?(?:实际)?扣款(?:实际)?修改截止(?:前|时)?$/.test(s))return !/扣款实际修改截止|实际扣款修改截止/.test(merged.deadline);
   if(/可信重大威胁.{0,8}(?:即|则)提前(?:复核|核查)?$/.test(s))return !/可信重大威胁.{0,8}提前/.test(merged.deadline);
   return !merged.deadline.includes(s);
  });
  const extra=effects.filter(s=>{
   if(/^(?:款项|资金|暂停款)(?:单列|单列留存|留存)$/.test(s))return !/(?:款项|资金|暂停款).{0,5}(?:单列|留存)/.test(ownerText);
   if(/^(?:存量不自动卖出|不自动卖出存量|不动存量)$/.test(s))return !/(?:存量.{0,4}不.{0,3}卖|不.{0,4}卖.{0,2}存量)/.test(ownerText);
   return !merged.consequence.includes(s);
  });
  merged={...merged,question:[merged.question,...(details&&!merged.question.includes(details)?[details]:[])].join(' '),
   deadline:[merged.deadline,...next.map(s=>s+'。')].join(' '),consequence:[merged.consequence,...extra.map(s=>s+'。')].join(' '),
   evidenceIds:[...new Set([...(merged.evidenceIds||[]),...(row.evidenceIds||[])])]};
 }
 return retained.map(r=>r===owner?merged:r);
}

function consolidatePendingPause(rows){
 const codes=[...new Set(rows.map(row=>row.code).filter(code=>code&&code!=='组合'))];
 return codes.reduce((current,code)=>consolidatePositionPause(current,code),rows);
}
function consolidatePositionPause(rows,code){
 const candidates=rows.filter(r=>r.code===code&&/派息|支付能力/.test(r.question)&&/用途|跟踪/.test(r.question)&&unresolvedCutoff(r.question)&&/暂停/.test(r.question+r.consequence));
 let owner=candidates.find(r=>r.observationId)||candidates[0];
 if(!owner)return rows;
 if(owner.observationId){
  rows=foldCutoffDetail(rows,owner);
  owner=rows.find(r=>r.observationId===owner.observationId);
 }
 const ownerText=owner.question+' '+owner.consequence;
 const ownerRefs=new Set(owner.evidenceIds||[]);
 const result=rows.map(row=>{
  if(row===owner||row.code!==owner.code||!/支付宝|渠道|订单|分红设置|分红方式/.test(row.question))return row;
  // Remove only a complete repeat of the cutoff decision. Preserve other branches,
  // question and deadline verbatim, including technical failures and accepted orders.
  const pieces=(row.consequence||'').match(/[^。；;！？\n]+[。；;！？\n]*/g)||[];
  let removed=false;
  const rest=pieces.map(piece=>{
   const text=piece.trim().replace(/[。；;！？]+$/,'');
   const [condition,decision,...effects]=text.split(/，|,(?!\d{3}(?:\D|$))/);
   if(!unresolvedCutoff(condition)||!/威胁|派息|用途/.test(condition)||!/核清|核实/.test(condition)||!decision)return piece;
   if(/订单|渠道|已受理|撤销|除非|不应|无需|不必|提前|[0-9]月[0-9]|T[+-]/.test(condition))return piece;
   // A different amount, an explicit exception or an unrecognized action is not interchangeable.
   const pause=decision.split(owner.code).join('').trim().match(/^(?:(?:按原纪律|建议|用户|讨论|只|仅|先))*暂停(?:该只|本期|当期|下一期|下期|的|新增|投入|定投|扣款|这笔|该笔|受影响的|\s)*(?:([\d,]+)\s*元)?(?:投入|定投)?(?:并(?:将款项|将资金|把款项|把资金)?(?:单列留存|单列|留存))?$/);
   if(!pause||pause[1]&&!ownerText.replace(/,/g,'').includes(pause[1].replace(/,/g,'')+'元'))return piece;
   const cash=/(?:单列|留存)/.test(ownerText),stock=/(?:不.{0,4}卖.{0,2}存量|存量.{0,5}不.{0,3}卖)/.test(ownerText);
   if(/单列|留存/.test(decision)&&!cash)return piece;
   const extra=effects.filter(effect=>!(cash&&/^(?:该笔)?(?:款项|资金|暂停款)?(?:单列留存|单列|留存)$/.test(effect.trim()))&&!(stock&&/^(?:不动存量|不自动卖出?存量|存量不自动卖出?|存量不动)$/.test(effect.trim())));
   removed=true;
   return extra.length?'按上述派息与用途条件办理时，'+extra.join('，')+(piece.match(/[。；;！？]+$/)?.[0]||'。'):'';
  });
  if(!removed)return row;
  for(const ref of row.evidenceIds||[])ownerRefs.add(ref);
  return {...row,consequence:rest.join('').trim()||'按渠道实际显示的订单和办理状态核对。'};
 });
 if(ownerRefs.size!==(owner.evidenceIds||[]).length)result[rows.indexOf(owner)]={...owner,evidenceIds:[...ownerRefs]};
 return result;
}
export function holdingActionGaps(existing,positions=[],plan,disciplines=[]){
 const noSplitCodes=activeProfile().noSplitCodes.concat(positions.filter(position=>disciplines.some(rule=>rule.positionId===position.id&&/不拆单|不得拆单|禁止拆单/.test(JSON.stringify(rule)))).map(position=>position.code));
 const gaps=[...(existing||[])];
 // Drop only the generic fallback when the same fund has a specific check.
 // Keep the authored text, deadline, receipt conditions and both sets of evidence.
 for(const fallback of gaps.filter(generatedChannelRow)){
  const detail=gaps.find(g=>!generatedChannelRow(g)&&coversChannel(g,fallback.code));
  if(!detail)continue;
  const refs=[...new Set([...(detail.evidenceIds||[]),...(fallback.evidenceIds||[])])];
  if(refs.length)gaps[gaps.indexOf(detail)]={...detail,evidenceIds:refs};
  gaps.splice(gaps.indexOf(fallback),1);
 }
 for(const p of positions){
  if(!/限制大额|限大额|限购/.test(p.quote?.rawRow?.SGZT||''))continue;
  const line=plan?.lines?.find(l=>l.code===p.code&&l.amount>0&&l.allocationKind!=='reserve');
  if(!line||gaps.some(g=>(g.code===p.code&&generatedChannelRow(g))||coversChannel(g,p.code)))continue;
  const yuan=(line.amount/100).toLocaleString('zh-CN',{maximumFractionDigits:2});
  gaps.push({kind:'channel_limit_fallback',code:p.code,question:'渠道限额能否覆盖原定投 '+yuan+' 元？',deadline:'下一次扣款前',consequence:'核对渠道实际受理金额，决定能否按原额扣款。'});
 }
 return consolidatePendingPause(gaps.map(row=>retainNoSplit(row,noSplitCodes)));
}
