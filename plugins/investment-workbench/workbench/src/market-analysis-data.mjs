import {assert,today} from './core.mjs';
const fmt=d=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(d);
export function addMonths(date,n=3){assert(/^\d{4}-\d{2}-\d{2}$/.test(date),'日期无效');const [y,m,d]=date.split('-').map(Number);const last=new Date(Date.UTC(y,m-1+n+1,0)).getUTCDate();return new Date(Date.UTC(y,m-1+n,Math.min(d,last))).toISOString().slice(0,10);}
export const marketBenchmarks=[{symbol:'sh000001',name:'上证指数',kind:'index'},{symbol:'sh000300',name:'沪深300',kind:'index'},{symbol:'sh000905',name:'中证500',kind:'index'},{symbol:'sz399006',name:'创业板指',kind:'index'},{symbol:'sh000688',name:'科创50',kind:'index'},{symbol:'sz159819',name:'人工智能ETF（行业代理）',kind:'sector',sector:'人工智能'},{symbol:'sh512480',name:'半导体ETF（行业代理）',kind:'sector',sector:'半导体'},{symbol:'sz159611',name:'电力ETF（行业代理）',kind:'sector',sector:'电力与电网设备'}];
export function parseMarketSeries(payload,spec,{asOf=today(),clock=new Date()}={}){const data=payload.data?.[spec.symbol];assert(data,'日线对象不匹配');const raw=data.qfqday||data.day;assert(Array.isArray(raw)&&raw.length>=2,'日线缺失');const time=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',hour12:false}).format(clock);const rows=raw.map(r=>({date:r[0],open:Number(r[1]),close:Number(r[2]),high:Number(r[3]),low:Number(r[4]),volume:Number(r[5])})).filter(r=>/^\d{4}-\d{2}-\d{2}$/.test(r.date)&&r.date<=asOf&&(r.date<fmt(clock)||time>='15:15')&&[r.open,r.close,r.high,r.low,r.volume].every(Number.isFinite)&&r.close>0&&r.volume>=0).sort((a,b)=>a.date.localeCompare(b.date));assert(rows.length>=2&&new Set(rows.map(r=>r.date)).size===rows.length,'日线不足或日期重复');return {...spec,providerName:data.qt?.[spec.symbol]?.[1]||spec.name,priceBasis:data.qfqday?'供应商前复权收盘价':'未复权收盘价',volumeUnit:'供应商原单位（仅同序列比较）',rows,asOf:rows.at(-1).date};}
export function technicalSummary(rows){const last=rows.at(-1);const mean=n=>rows.length>=n?rows.slice(-n).reduce((s,r)=>s+r.close,0)/n:null;const changes=rows.slice(1).map((r,i)=>Math.log(r.close/rows[i].close));const recent=changes.slice(-20),avg=recent.reduce((s,x)=>s+x,0)/recent.length;const vol=recent.length>=20?Math.sqrt(recent.reduce((s,x)=>s+(x-avg)**2,0)/(recent.length-1))*Math.sqrt(252)*100:null;return {asOf:last.date,close:last.close,ma20:mean(20),ma60:mean(60),change20:rows.length>20?(last.close/rows.at(-21).close-1)*100:null,change60:rows.length>60?(last.close/rows.at(-61).close-1)*100:null,volatility20Annualized:vol,note:'量价指标是计算观察，不是买卖信号；指数表现不能代表全部个股上涨广度。'};}
export async function fetchMarketData({asOf=today(),fetcher=fetch,signal,specs=marketBenchmarks}={}){
 const from=addMonths(asOf,-12),series=[],errors=[];let cursor=0;
 await Promise.all(Array.from({length:2},async()=>{while(cursor<specs.length){
  const spec=specs[cursor++],url='https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param='+spec.symbol+',day,'+from+','+asOf+',640,qfq';
  for(let attempt=1;attempt<=2;attempt++){
   if(signal?.aborted)throw signal.reason||new Error('行情请求已取消');
   try{
    const r=await fetcher(url,{signal:signal?AbortSignal.any([signal,AbortSignal.timeout(20000)]):AbortSignal.timeout(20000),headers:{'User-Agent':'Mozilla/5.0','Referer':'https://gu.qq.com/'}});
    assert(r.ok,'HTTP '+r.status);const raw=await r.json(),s=parseMarketSeries(raw,spec,{asOf});
    series.push({...s,url,source:'腾讯行情',upstream:'tencent',retrievedAt:new Date().toISOString(),attempts:attempt,technical:technicalSummary(s.rows),raw});break;
   }catch(e){
    if(signal?.aborted)throw e;
    if(attempt===2)errors.push({symbol:spec.symbol,name:spec.name,error:e.message,attempts:attempt});
   }
  }
 }}));
 return {asOf,from,series:series.sort((a,b)=>specs.findIndex(s=>s.symbol===a.symbol)-specs.findIndex(s=>s.symbol===b.symbol)),errors,coverage:'代表性指数与ETF代理，不是全市场成分广度；ETF价格可能受折溢价及分红调整影响。'};
}
