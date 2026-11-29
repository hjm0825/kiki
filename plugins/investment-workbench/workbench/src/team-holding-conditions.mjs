import {assert} from './core.mjs';
import {holdingActionGaps} from './holding-brief.mjs';

const text = {type:'string'};
function actionScopes(snapshot) {
 return [...new Set(['组合', ...snapshot.positions.map(p=>p.code), ...(snapshot.currentPlan?.lines||[]).map(p=>p.code)])];
}
export function withHoldingConditions(schema,snapshot,candidates=[]) {
 const ids=candidates.filter(c=>!c.meetingNodes?.length).map(c=>c.observationId);
 const row = {code:{...text,enum:actionScopes(snapshot)}, question:text, deadline:text, consequence:text, evidenceIds:{type:'array',items:text}};
 const fields = {additionalActionGaps:{type:'array',items:{type:'object',properties:row,required:Object.keys(row),additionalProperties:false}},
  observationDeferrals:{type:'array',...(!ids.length?{maxItems:0}:{}),items:{type:'object',properties:{observationId:ids.length?{...text,enum:ids}:text,reason:text},required:['observationId','reason'],additionalProperties:false}}};
 return {...schema,properties:{...schema.properties,...fields},required:[...schema.required,...Object.keys(fields)]};
}

// Read the updated observation, including its latest due date, before composing the exact report.
function observationDeadline(o){
 const event=o.nextEvent||'';
 if(!o.nextDate)return event;
 const local=Number(o.nextDate.slice(5,7))+'月'+Number(o.nextDate.slice(8))+'日';
 if(event.includes(o.nextDate)||event.includes(local))return event;
 return [o.nextDate,event].filter(Boolean).join(' · ');
}
export function conditionCandidates(db, snapshot) {
 const codes = new Set([...snapshot.positions,...(snapshot.currentPlan?.lines||[])].map(p=>p.code));
 return db.list('team_observation').filter(o=>codes.has(o.entity)&&o.status!=='closed').map(o=>({
  observationId:o.id, code:o.entity, title:o.title, question:o.condition, deadline:observationDeadline(o),
  consequence:o.why, ...(o.meetingNodes?.some(n=>n.date>=snapshot.businessDate)?{meetingNodes:o.meetingNodes.filter(n=>n.date>=snapshot.businessDate)}:{}), evidenceIds:[...new Set([o.lastCheckId,o.originId,...(o.evidenceIds||[])].filter(Boolean))]
 }));
}

// Carry the confirmed disposition of a pending contribution with its cutoff branch.
function retainPendingCash(row,snapshot){
 const pending=text=>/截止.{0,16}(?:未核清|无法核清|未能核实|无法核实)/.test(text||'');
 if(!pending(row.question)||/(?:款项|资金|暂停款).{0,8}(?:单列|留存)/.test(row.question+row.consequence))return row;
 const position=snapshot.positions.find(p=>p.code===row.code);
 const rule=position&&(snapshot.disciplines||[]).find(d=>d.positionId===position.id);
 if(!rule?.versionId)return row;
 const sentences=(rule.pause||'').split(/[。！？\n]/).filter(s=>pending(s)&&s.includes('暂停'));
 if(sentences.length!==1)return row;
 const clause=sentences[0].split(/[，；]/).find(c=>/^(?:该笔)?(?:款项|资金|暂停款).{0,8}(?:单列|留存)$/.test(c.trim()));
 return clause?{...row,consequence:row.consequence+' '+clause.trim()+'。',evidenceIds:[...new Set([...(row.evidenceIds||[]),rule.versionId])]}:row;
}

// Quote the active discipline when a channel receipt names the options but omits
// the circumstances that determine which dividend election applies.
function retainDividendHandling(rows,snapshot){
 return snapshot.positions.reduce((current, position) => retainPositionDividend(current,snapshot,position),rows);
}
function retainPositionDividend(rows,snapshot,position){
 const rule=position&&(snapshot.disciplines||[]).find(d=>d.positionId===position.id);
 if(!rule?.versionId)return rows;
 const clauses=(rule.pause||'').split(/[。；！？\n]/).map(s=>s.trim()).filter(Boolean);
 const cash=text=>/(?:理由|用途|存续)[^。；！？]{0,55}现金分红[^。；！？]{0,25}(?:单列|留存)/.test(text);
 const reinvest=text=>/(?:渠道|平台)[^。；！？]{0,15}技术[^。；！？]{0,32}(?:理由正常|理由仍成立|理由未变|持有理由正常)[^。；！？]{0,24}红利再投/.test(text);
 const policies=[cash,reinvest].map(matches=>({matches,clauses:clauses.filter(matches)}));
 if(policies.some(p=>p.clauses.length!==1))return rows;
 const index=rows.findIndex(r=>r.code===position.code&&!r.observationId&&/分红|红利再投/.test(r.question)&&/支付宝|渠道|办理|设置|订单/.test(r.question));
 if(index<0){
  const planned=snapshot.currentPlan?.lines?.some(l=>l.code===position.code&&l.amount>0&&l.allocationKind!=='reserve');
  if(!planned||!rows.some(r=>r.code===position.code&&r.observationId&&/派息|跟踪用途/.test(r.question)))return rows;
  const order=clauses.find(s=>/已受理订单/.test(s)&&/撤销/.test(s));
  if(!order)return rows;
  return [...rows,{code:position.code,question:'渠道的扣款修改截止、订单受理状态及实际分红方式是什么？',deadline:'下期实际扣款修改截止前；分红方式在渠道可办理期限内核对。',consequence:[order,...policies.map(p=>p.clauses[0])].join('。')+'。',evidenceIds:[rule.versionId]}];
 }
 const row=rows[index],missing=policies.filter(p=>!p.matches(row.consequence)).map(p=>p.clauses[0]+'。');
 if(!missing.length)return rows;
 const result=[...rows];
 result[index]={...row,consequence:[row.consequence,...missing].join(' '),evidenceIds:[...new Set([...(row.evidenceIds||[]),rule.versionId])]};
 return result;
}

export function completeHoldingConditions(body, candidates, snapshot) {
 const deferred = new Map();
 const eligible=new Set(candidates.map(c=>c.observationId));
 const known=new Set((snapshot.observations?.open||[]).map(o=>o.id));
 for(const item of body.observationDeferrals||[]) {
  // An older draft can name a real observation already outside the homepage scope.
  if(!eligible.has(item.observationId)&&known.has(item.observationId))continue;
  assert(eligible.has(item.observationId)&&item.reason?.trim(),'延后展示须对应本次观察并说明原因');
  if(deferred.has(item.observationId))continue;
  deferred.set(item.observationId,item.reason);
 }
 for(const c of candidates)if(c.meetingNodes?.length)deferred.delete(c.observationId);
 const selected = candidates.filter(c=>!deferred.has(c.observationId));
 const scopes = new Set(actionScopes(snapshot));
 for(const g of body.additionalActionGaps||[])assert(scopes.has(g.code)&&[g.question,g.deadline,g.consequence].every(t=>t?.trim())&&g.evidenceIds?.length,'持仓操作条件须有标的、触发点、时间、后果及依据');
 const conditions=retainDividendHandling([...selected,...(body.additionalActionGaps||[])].map(g=>retainPendingCash(g,snapshot)),snapshot);
 const actionGaps=holdingActionGaps(conditions,snapshot.positions,snapshot.currentPlan,snapshot.disciplines)
  .map(g=>g.evidenceIds?.length?g:{...g,evidenceIds:[snapshot.evidenceDocumentId].filter(Boolean)});
 const paragraphs=actionGaps.map(g=>'- '+[g.code,g.deadline,g.question,g.consequence].join(' '));
 const {additionalActionGaps, ...report}=body;
 return {...report,observationDeferrals:[...deferred].map(([observationId,reason])=>({observationId,reason})),actionGaps,body:paragraphs.length?[body.body,'### 下一步操作条件',...paragraphs].join('\n\n'):body.body};
}
