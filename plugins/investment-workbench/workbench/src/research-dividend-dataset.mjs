const ensure=(ok,message)=>{if(!ok)throw Error(message);};
const day=value=>String(value||'').replace(/^(\d{4})(\d{2})(\d{2})$/,'$1-$2-$3').slice(0,10);
export async function assembleDividendReference({indexCode,start,end,sources,read,signal}){
 ensure(/^\d{6}$/.test(indexCode)&&/^\d{4}-\d{2}-\d{2}$/.test(start)&&/^\d{4}-\d{2}-\d{2}$/.test(end)&&start<end,'指数与日期范围无效');
 const weightSources=sources.filter(s=>new RegExp('/closeweight/'+indexCode+'closeweight\\.xls(?:$|[?])').test(s.url||''));
 let weights,weightSource;
 for(const s of weightSources){const doc=await read(s.id);for(const t of doc.tables||[]){
  const headers=t.rows[0]||[],code=headers.findIndex(h=>/Constituent Code/.test(h)),date=headers.findIndex(h=>/日期Date/.test(h)),weight=headers.findIndex(h=>/权重.*%/.test(h)),name=headers.findIndex(h=>/成份券名称/.test(h));
  if([code,date,weight].some(i=>i<0))continue;
  const rows=t.rows.slice(1).filter(r=>day(r[date])===end);if(!rows.length)continue;
  weights=rows.map(r=>({code:String(r[code]).padStart(6,'0'),name:r[name]||'',weightPercent:Number(r[weight])}));weightSource=s;break;
 }if(weights)break;}
 ensure(weights,'缺少观察日'+end+'的'+indexCode+'官方成分权重表');
 ensure(new Set(weights.map(r=>r.code)).size===weights.length&&weights.every(r=>r.weightPercent>0),'成分重复或权重无效');
 ensure(Math.abs(weights.reduce((a,r)=>a+r.weightPercent,0)-100)<0.1,'成分权重总和不完整');
 const codes=new Set(weights.map(r=>r.code)),prices=new Map(),events=new Map(),conflicts=[],provenance=new Set([weightSource.id]);
 for(const s of sources){
  signal?.throwIfAborted();
  if(!/push2his\.eastmoney\.com\/api\/qt\/stock\/kline\/get|reportName=RPT_SHAREBONUS_DET/.test(s.url||''))continue;
  const doc=await read(s.id);let raw;try{raw=JSON.parse(doc.text);}catch{continue;}
  if(s.url.includes('push2his.')){
   const url=new URL(s.url);if(url.searchParams.get('fqt')!=='0'||url.searchParams.get('klt')!=='101')continue;
   const code=String(raw.data?.code||'');if(!codes.has(code))continue;
   const row=raw.data?.klines?.find(line=>line.split(',')[0]===end)?.split(',');if(!row)continue;
   const price=Number(row[2]);ensure(price>0,'价格无效：'+code);
   if(prices.has(code)&&prices.get(code).price!==price)conflicts.push('价格冲突：'+code);
   prices.set(code,{price,sourceId:s.id});
  }else if(Array.isArray(raw.result?.data)){
   for(const e of raw.result.data){const code=e.SECURITY_CODE,date=day(e.EX_DIVIDEND_DATE);
    if(!codes.has(code)||date<=start||date>end||e.ASSIGN_PROGRESS!=='实施分配'||!(e.PRETAX_BONUS_RMB>0))continue;
    const key=[code,e.REPORT_DATE,date].join('|'),event={code,exDate:date,cashPerShare:e.PRETAX_BONUS_RMB/10,reportDate:e.REPORT_DATE,bonusShares:e.BONUS_IT_RATIO||0,sourceId:s.id};
    if(events.has(key)&&events.get(key).cashPerShare!==event.cashPerShare)conflicts.push('分红金额冲突：'+code+' '+date);
    else if(!events.has(key))events.set(key,event);
   }
  }
 }
 ensure(!conflicts.length,conflicts.join('；'));
 ensure(events.size,'没有窗口内可用的实施分红事件，不能据此将股息认定为零');
 const missingPrices=weights.filter(r=>!prices.has(r.code)).map(r=>r.code);
 ensure(!missingPrices.length,'缺少同日不复权价格：'+missingPrices.join(','));
 const rows=weights.map(r=>{const price=prices.get(r.code);provenance.add(price.sourceId);const list=[...events.values()].filter(e=>e.code===r.code);for(const e of list)provenance.add(e.sourceId);const cash=list.reduce((a,e)=>a+e.cashPerShare,0);return {...r,price:price.price,cashPerShare:cash,eventCount:list.length,contributionPercentagePoints:r.weightPercent*cash/price.price};});
 return {operation:'ex_date_reference',indexCode,start,end,window:'(start,end]',constituents:rows.length,eventCount:events.size,yieldPercent:rows.reduce((s,r)=>s+r.contributionPercentagePoints,0),rows,events:[...events.values()],sourceIds:[...provenance],
  noObservedEventCodes:rows.filter(r=>!r.eventCount).map(r=>r.code),corporateActionCodes:[...new Set([...events.values()].filter(e=>e.bonusShares>0).map(e=>e.code))],
  method:'权重百分数 × 窗口内实施分配的每10股税前现金/10 ÷ 同日不复权收盘价，逐股合计；重复来源去重，金额冲突拒绝计算。',
  certification:'reference_only',limitations:['事件以除息日筛选，尚未关联现金发放日','未发现事件不能认定全窗口零支付','尚未认证事件完整性和全部公司行动调整'],automatic:true};
}
