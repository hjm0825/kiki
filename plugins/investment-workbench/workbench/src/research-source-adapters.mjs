// Decode public, server-rendered data without executing publisher JavaScript.
export const SOURCE_ADAPTER_VERSION=1;
export function indexPageIdentity(url){
 let u;try{u=new URL(url);}catch{return null;}
 const m=u.pathname.match(/^\/index\/(CSI|SSE|SZSE)\/(\d{6})\/?$/);
 return ['www.etf.run','etf.run'].includes(u.hostname)&&m?{market:m[1],code:m[2]}:null;
}
export function extractIndexSeries(html,url){
 const identity=indexPageIdentity(url);if(!identity)return null;
 const chunks=[];
 for(const m of html.matchAll(/self\.__next_f\.push\((\[1,"(?:[^"\\]|\\.)*"\])\)/g)){
  try{chunks.push(JSON.parse(m[1])[1]);}catch{}
 }
 const candidates=[];
 function visit(value,depth=0){
  if(!value||typeof value!=='object'||depth>30)return;
  if(value.indexInfo&&value.compressedIndexDaily)candidates.push(value);
  if(Array.isArray(value)&&value.length>100)return;
  for(const v of Object.values(value))visit(v,depth+1);
 }
 for(const line of chunks.join('').split('\n')){
  try{visit(JSON.parse(line.slice(line.indexOf(':')+1)));}catch{}
 }
 const panel=candidates.find(p=>p.indexInfo.code===identity.code&&p.indexInfo.market===identity.market);
 if(!panel)return {adapterVersion:SOURCE_ADAPTER_VERSION,adapterError:'公开页面未返回可识别的指数序列；没有推测字段或绕过登录。'};
 const series=panel.compressedIndexDaily,cols=series.fieldNames;
 const required=['date','equalWeightedPeTtm','equalWeightedPbTtm','year10PePercentile','year10PbPercentile'];
 if(!Array.isArray(cols)||!required.every(k=>cols.includes(k))||!Array.isArray(series.values)||!series.values.length||series.values.some(r=>!Array.isArray(r)||r.length!==cols.length))return {adapterVersion:SOURCE_ADAPTER_VERSION,adapterError:'公开历史序列结构变化，拒绝按列位置猜测PE/PB。'};
 const dateIndex=cols.indexOf('date'),seen=new Set();
 for(const row of series.values){const date=row[dateIndex];if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||seen.has(date))return {adapterVersion:SOURCE_ADAPTER_VERSION,adapterError:'公开历史序列日期缺失或重复。'};seen.add(date);}
 const rows=[...series.values].sort((a,b)=>a[dateIndex].localeCompare(b[dateIndex]));
 const last=rows.at(-1),latest=Object.fromEntries(cols.map((k,i)=>[k,last[i]]));
 return {adapterVersion:SOURCE_ADAPTER_VERSION,identity,tables:[{name:'公开等权PE/PB历史序列',rows:[cols,...rows]}],dataset:{
  type:'index_valuation_series',...identity,asOf:latest.date,table:0,fields:cols,latest,
  latestDividendYield:panel.latestDividendYield||null,
  method:'来源字段明示equalWeightedPeTtm/equalWeightedPbTtm。平台可复算该供应方每日序列的历史分位；不等于从全体公司原始财报重建供应方估值。',
  publishedPercentileScale:1,seriesRows:rows.length
 }};
}
