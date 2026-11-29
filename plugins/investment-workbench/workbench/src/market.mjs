import { today, assert,day } from './core.mjs';
const headers={Referer:'https://fundf10.eastmoney.com/','User-Agent':'Mozilla/5.0 PersonalInvestmentWorkbench/0.1'};
let catalogCache=null;
async function catalogRows(){
 if(!catalogCache||Date.now()-catalogCache.time>86400000){const res=await fetch('https://fund.eastmoney.com/js/fundcode_search.js',{headers,signal:AbortSignal.timeout(20000)});assert(res.ok,'基金目录暂时无法连接');const text=await res.text();const a=text.indexOf('['),b=text.lastIndexOf(']');assert(a>=0&&b>a,'基金目录格式变化');catalogCache={time:Date.now(),data:JSON.parse(text.slice(a,b+1))};}
 return catalogCache.data;
}
export async function fundCatalog(query=''){
 const rows=await catalogRows();
 const q=query.trim().toLowerCase();return {source:'东方财富基金目录',sourceUrl:'https://fund.eastmoney.com/js/fundcode_search.js',asOf:today(),coverage:'公开基金目录；名称匹配仅用于发现候选，不证明指数映射或支付宝可购买',products:rows.filter(x=>q&&(x[0].includes(q)||x[2].toLowerCase().includes(q))).slice(0,80).map(catalogProduct)};
}
const catalogProduct=x=>({id:x[0],code:x[0],name:x[2],type:/ETF/.test(x[2])&&!/联接/.test(x[2])?'etf':'fund',category:x[3],metrics:{}});
export const normalizedFundName=name=>String(name||'').normalize('NFKC').replace(/\s+/g,'').toUpperCase();
export function matchFundProducts(row,products){
 const name=normalizedFundName(row.name);
 if(!name)return {status:'unknown',candidates:[]};
 let candidates=products.filter(p=>normalizedFundName(p.name)===name),method='exact';
 if(!candidates.length){
  // Platform abbreviations sometimes omit 发起式. Never remove A/C/Y,
  // 增强, currency, hedging or index names: these distinguish products.
  const short=name.replace(/发起式/g,'');
  candidates=products.filter(p=>normalizedFundName(p.name).replace(/发起式/g,'')===short);method='abbreviation';
 }
 if(row.code){
  const byCode=products.filter(p=>p.code===row.code);
  if(byCode.length===1&&candidates.some(p=>p.code===row.code))return {status:method,product:byCode[0],candidates:byCode};
  return {status:'conflict',candidates:[...new Map([...byCode,...candidates].map(p=>[p.code,p])).values()]};
 }
 return {status:candidates.length===1?method:candidates.length?'ambiguous':'unknown',product:candidates.length===1?candidates[0]:null,candidates};
}
export async function enrichHoldingRows(rows){
 let products;try{products=(await catalogRows()).map(catalogProduct);}catch(error){return rows.map(row=>({...row,productMatch:{status:'unavailable',message:'公开产品资料暂不可用：'+error.message}}));}
 return rows.map(row=>{
  if(row.type==='stock')return row;
  const match=matchFundProducts(row,products),productMatch={...match,source:'东方财富基金目录',sourceUrl:'https://fund.eastmoney.com/js/fundcode_search.js',asOf:today()};
  if(!match.product)return {...row,productMatch};
  const p=match.product;
  return {...row,code:p.code,name:p.name,type:p.type,shareClass:row.shareClass||p.name.match(/([A-Z])$/)?.[1]||'',originalName:row.originalName||row.name,productMatch};
 });
}
export function parseFundHistoryScript(text,code){
 const identity=text.match(/var\s+fS_code\s*=\s*"(\d{6})"\s*;/);assert(identity?.[1]===code,'备用净值产品身份不匹配');
 const match=text.match(/var\s+Data_netWorthTrend\s*=\s*(\[[\s\S]*?\])\s*;/);assert(match,'备用净值结构变化');
 const rows=JSON.parse(match[1]);assert(Array.isArray(rows)&&rows.length,'备用净值为空');
 const row=rows.filter(r=>Number.isFinite(r.x)&&Number.isFinite(r.y)&&r.y>0).sort((a,b)=>a.x-b.x).at(-1);assert(row,'备用净值不可用');
 const asOf=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date(row.x));day(asOf);return {nav:row.y,asOf,rawRow:row};
}
export async function fetchQuote(position,{fetcher=fetch}={}){
 assert(/^\d{6}$/.test(position.code),'代码无效');
 if(position.type==='fund'){
  let url='https://api.fund.eastmoney.com/f10/lsjz?fundCode='+position.code+'&pageIndex=1&pageSize=1',fallbackReason=null,quote;
  try{const res=await fetcher(url,{headers,signal:AbortSignal.timeout(15000)});assert(res.ok,'净值接口返回异常');const json=await res.json(),row=json.Data?.LSJZList?.[0];assert(row&&Number.isFinite(Number(row.DWJZ))&&Number(row.DWJZ)>0,'没有可用的已公布单位净值');quote={nav:Number(row.DWJZ),asOf:day(row.FSRQ),rawRow:row};}
  catch(error){fallbackReason=error.message;url='https://fund.eastmoney.com/pingzhongdata/'+position.code+'.js';const res=await fetcher(url,{headers,signal:AbortSignal.timeout(15000)});assert(res.ok,'备用净值接口不可用');quote=parseFundHistoryScript(await res.text(),position.code);}
  return {id:position.id,...quote,kind:'official',source:'东方财富：已公布单位净值'+(fallbackReason?'（历史序列备用路径）':''),url,fallbackReason,upstream:'eastmoney',independentSourceCount:1,fetched:new Date().toISOString(),note:'主备路径为同一数据供应方，不冒充独立多源；单位净值不是复权净值，不直接用于跨分红回撤计算'};
 }

 if(position.type==='stock'&&/^(4|8|92)/.test(position.code))throw new Error('该交易所的自动收盘数据尚未核实，可手动录入正式收盘价并注明来源');
 const market=/^[569]/.test(position.code)?'1':'0';
 const primary='https://push2his.eastmoney.com/api/qt/stock/kline/get?secid='+market+'.'+position.code+'&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61&klt=101&fqt=0&end=20500101&lmt=5';
 let url=primary,series,source='东方财富：完整交易日未复权收盘价',fallbackReason=null;
 try{
  const res=await fetcher(url,{headers,signal:AbortSignal.timeout(10000)});assert(res.ok,'日线接口返回异常');const json=await res.json();assert(json.data?.code===position.code,'日线产品身份无法核实');
  series=(json.data?.klines||[]).map(line=>{const v=line.split(',');return {date:v[0],close:Number(v[2])};});assert(series.length,'没有日线');
 }catch(error){
  fallbackReason=error.message;
  url='https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_kdata=/CN_MarketDataService.getKLineData?symbol='+(market==='1'?'sh':'sz')+position.code+'&scale=240&ma=no&datalen=5';
  const res=await fetcher(url,{headers,signal:AbortSignal.timeout(15000)});assert(res.ok,'备用日线接口不可用');
  const text=await res.text(),match=text.match(/var\s+_kdata\s*=\s*\((\[.*\])\)\s*;/s);assert(match,'备用日线格式变化');
  series=JSON.parse(match[1]).map(r=>({date:r.day.slice(0,10),close:Number(r.close)}));source='新浪财经：完整交易日未复权收盘价（备用来源）';
 }
 const hm=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date());
 const row=series.filter(r=>Number.isFinite(r.close)&&r.close>0&&(r.date<today()||(r.date===today()&&hm>='15:15'))).sort((a,b)=>a.date.localeCompare(b.date)).at(-1);assert(row,'尚无可核实的完整日线收盘记录');
 return {id:position.id,nav:row.close,asOf:row.date,kind:'official',source,url,fallbackReason,fetched:new Date().toISOString(),note:'未复权收盘价，不直接用于跨除权分红的回撤计算；来源为行情供应商，非交易所直连'};
}
