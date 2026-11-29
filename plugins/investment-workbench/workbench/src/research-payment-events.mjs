const datePattern=/(20\d{2})[年\/.-](\d{1,2})[月\/.-](\d{1,2})(?=日|20\d{2}[年\/.-]|[^\d]|$)日?/g;
const dateFrom=m=>m[1]+'-'+m[2].padStart(2,'0')+'-'+m[3].padStart(2,'0');
const validDate=d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
export function parsePaymentAnnouncement(s){const t=s.text.replace(/^\s*\d{1,3}\s*$/gm,'').replace(/\s+/g,'');if(!/(?:权益分派|分红派息|利润分配|现金分红|股息分派)[^。]{0,25}实施公告/.test(t.slice(0,400)))return null;const code=t.slice(0,500).match(/(?:证券|股票)代码[：:]?(\d{6})/)?.[1];if(!code)return null;
 let dates=[],exDates=[],proof=[];const i=t.indexOf('相关日期');
 if(i>=0){const seg=t.slice(i).split(/差异化|一、|[ＢB]股/)[0].slice(0,450);const ds=[...seg.matchAll(datePattern)];if(/现金红利发/.test(seg)&&/股权登记日/.test(seg)&&/[ＡA]股/.test(seg)&&ds.length===3){dates.push(dateFrom(ds[2]));exDates.push(dateFrom(ds[1]));proof.push(seg);}}
 const exp=/(?:现金红利|现金股利|A股股东红利)[^。；]{0,80}?(?:于|为)(20\d{2}年\d{1,2}月\d{1,2}日)[^。；]{0,100}(?:划入|派发|发放)/g;
 for(const m of t.matchAll(exp)){if(/[BＢ]股/.test(t.slice(Math.max(0,m.index-10),m.index)+m[0].slice(0,m[0].indexOf(m[1]))))continue;dates.push(dateFrom([...m[1].matchAll(datePattern)][0]));proof.push(m[0]);}
 for(const m of t.matchAll(/(?:除权日（除息日）|除权除息日(?:期)?|除权（息）日|A股除息日|除息日)(?:为|是)?[：:]?(20\d{2}年\d{1,2}月\d{1,2}日)/g))exDates.push(dateFrom([...m[1].matchAll(datePattern)][0]));
 dates=[...new Set(dates)].filter(validDate);const amounts=[...t.matchAll(/每(10|十|1|一)?股(?:派发(?:(?:20\d{2}年(?:末期|中期|半年度)?)?现金(?:红利|股利|股息))?|现金红利|现金股利|现金股息|派(?:发)?(?:现金)?)[人民币]*([\d.]+)元/g)].map(m=>Number(m[2])/(['10','十'].includes(m[1])?10:1));
 return {id:s.id,code,dates,exDates:[...new Set(exDates)].filter(validDate),amounts:[...new Set(amounts)],proof};}


export async function associatePaymentEvents({reference,sources,read,signal}){
 if(reference?.operation!=='ex_date_reference'||!Array.isArray(reference.events))throw Error('需要已保存的逐笔实施事件参考计算');
 const parsed=[];
 for(const source of sources){signal?.throwIfAborted();if(!['pdf','html','text'].includes(source.kind))continue;
  const doc=await read(source.id),text=doc.text||(doc.pages||[]).map(p=>typeof p==='string'?p:p.text||'').join('\n');
  const p=parsePaymentAnnouncement({id:source.id,text});if(p)parsed.push(p);
 }
 const linked=[],unresolved=[],sourceIds=new Set(reference.sourceIds||[]);
 for(const event of reference.events){
  const candidates=parsed.filter(p=>p.code===event.code&&p.exDates.includes(event.exDate)&&p.dates.length===1&&p.amounts.some(a=>Math.abs(a-event.cashPerShare)<1e-8));
  const dates=[...new Set(candidates.map(p=>p.dates[0]))];
  if(dates.length!==1){unresolved.push({code:event.code,exDate:event.exDate,reportDate:event.reportDate,cashPerShare:event.cashPerShare,reason:dates.length?'公告支付日期冲突':'未匹配代码、除息日、金额和唯一支付日期',candidateSourceIds:parsed.filter(p=>p.code===event.code).map(p=>p.id)});continue;}
  candidates.forEach(c=>sourceIds.add(c.id));linked.push({...event,payDate:dates[0],paymentSourceIds:candidates.map(c=>c.id),paymentEvidence:candidates.map(c=>({sourceId:c.id,normalizedQuotes:c.proof}))});
 }
 return {type:'payment_event_associations',referenceCalculationId:reference.id,referenceStart:reference.start,referenceEnd:reference.end,expectedEvents:reference.events.length,linkedCount:linked.length,unresolvedCount:unresolved.length,linked,unresolved,sourceIds:[...sourceIds],certification:'derived_unreviewed',
  limitations:['日期从实施公告A股现金发放栏或明确划款语句提取，未用除息日代替支付日','只关联已有实施事件集合，不单独证明全窗口不存在遗漏、更正或取消','原参考窗口之外的支付、零支付、观察日权重价格和公司行动须独立补齐；本结果不自动认证实付股息率阈值'],automatic:true};
}
