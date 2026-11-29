// One decision per exact public GET per run. The downloader still authorizes every real request.
export const accessDenied = '不允许访问本机或内网地址';
const deniedTTL = 90 * 60 * 1000;

function sourceHint(host) {
 if (['web.ifzq.gtimg.cn','quotes.sina.cn','cn.investing.com'].includes(host)) return '中证指数日行情用 research_index_prices 核对指数代码和日期。个股、ETF 成交价和基金净值须分别查相应原件。';
 if (/federalregister|govinfo|bis\.gov/.test(host)) return '核查已归档的发布机关正式文件编号、生效日与适用条款。缺正文时标明覆盖不足。';
 if (['roadshow.sseinfo.com','www.amec-inc.com','reportify.cn','www.xingyuntech.com.cn','www.hkexnews.hk'].includes(host)) return '按发行人代码和窗口用 research_company_announcements 查公告附件。参会通知、新闻转述不足以核实问答原文。';
 if (['pic.bankofchina.com','www.cnfin.com','search.cnfin.com','bigquant.com','liyiheng.cloud'].includes(host)) return '债券兑付用 research_bond_announcements 或发行人公告；收益率、资金利率另查中债或货币交易中心同日同口径记录。到账仍须账户证据。';
 if (['www.99fund.com','e.gtfund.com','f.chinaamc.com','www.hongdianfund.com'].includes(host)) return '从已确认基金代码和真实管理人查公告或产品资料。仅嘉实、易方达适用 research_announcements；指数说明不能替代ETF成交价或渠道限额。';
 return '从 team_search 查找发行人、主管机关或交易所的同一事实，核对日期、对象与正文；没有等价证据时留作待核。';
}

export function createSourceAccess({history=[],onDenied=()=>{},onRecovered=()=>{},now=Date.now}={}) {
 const seen=new Map();
 for(const item of history){if(item.recovered)seen.delete(item.url);else seen.set(item.url,item.at);}
 const checking=new Map();
 return async function request(url,load,{refresh=false}={}){
  const parsed=new URL(url);
  parsed.hash='';
  const key=parsed.href;
  const previous=checking.get(key);
  if(previous)await previous.catch(()=>{});
  const at=seen.get(key);
  if(!refresh && at!=null && now()-at<deniedTTL){
   const err=new Error('本轮已记录该网址访问受限，此次未再次连接。'+sourceHint(parsed.hostname));
   err.code='SOURCE_ACCESS_SKIPPED';throw err;
  }
  const attempt=(async()=>{
   try {const result=await load();if(seen.delete(key))onRecovered({url:key,at:now(),recovered:true});return result;}
   catch(err){
    if(!err.message?.startsWith(accessDenied))throw err;
    const at=now();seen.set(key,at);onDenied({url:key,at});
    const failure=new Error(err.message+'。'+sourceHint(parsed.hostname),{cause:err});
    failure.code='SOURCE_ACCESS_DENIED';throw failure;
   }
  })();
  checking.set(key,attempt);
  try{return await attempt;}finally{if(checking.get(key)===attempt)checking.delete(key);}
 };
}

export function indexPriceUrl(code,start,end) {
 const validDate=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&!Number.isNaN(Date.parse(value))&&new Date(value).toISOString().slice(0,10)===value;
 if(typeof code!=='string'||!/^\d{6}$/.test(code)||!validDate(start)||!validDate(end)||start>end)throw Error('指数代码或起止日期无效');
 // The provider sometimes repeats the first real bar on the requested start date.
 const earlier=new Date(start+'T00:00:00Z');earlier.setUTCDate(earlier.getUTCDate()-14);
 const url=new URL('https://www.csindex.com.cn/csindex-home/perf/index-perf');
 url.search=new URLSearchParams({indexCode:code,startDate:earlier.toISOString().slice(0,10).replaceAll('-',''),endDate:end.replaceAll('-','')});
 return url.href;
}

export function validateIndexPrices(text,code,start,end){
 const payload=JSON.parse(text);
 const rows=payload.data;
 if(String(payload.code)!=='200'||!Array.isArray(rows)||!rows.length)throw Error('中证指数未返回该代码和窗口的行情');
 const startDay=start.replaceAll('-',''),endDay=end.replaceAll('-','');
 const fetchStart=new URL(indexPriceUrl(code,start,end)).searchParams.get('startDate');
 const dates=new Set(),bars=[];
 for(const r of rows){
  const day=String(r.tradeDate),iso=day.slice(0,4)+'-'+day.slice(4,6)+'-'+day.slice(6),time=Date.parse(iso);
  if(r.indexCode!==code||!/^\d{8}$/.test(day)||!Number.isFinite(time)||new Date(time).toISOString().slice(0,10)!==iso||day<fetchStart||day>endDay||dates.has(day)||typeof r.close!=='number'||!Number.isFinite(r.close)||r.close<=0)throw Error('指数行情代码、日期或收盘值校验未通过');
  dates.add(day);
  if(day>=startDay)bars.push({date:day,close:r.close});
 }
 bars.sort((a,b)=>a.date.localeCompare(b.date));
 if(!bars.length)throw Error('请求窗口内没有指数行情，不能用窗口外收盘值填充');
 return {indexCode:code,requestedStart:start,requestedEnd:end,firstDate:bars[0].date,lastDate:bars.at(-1).date,lastClose:bars.at(-1).close,rows:bars.length,note:'原件查询起日提前14天以隔离起始日填充值；仅采用请求窗口内返回的日期。缺日须核交易日历，不含基金净值、ETF成交或复权个股价格。'};
}
