// Collect the actual public listing protocol, preserving every page and request.
// Completeness refers to this source/window, never all possible market events.
const assert=(ok,message)=>{if(!ok)throw Error(message);};
const validDate=s=>/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const hostIs=(url,domain)=>{const u=new URL(url);return u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&(u.hostname===domain||u.hostname.endsWith('.'+domain));};
export function efundsListingConfig(html){
 const api=html.match(/var\s+frontAppContext\s*=\s*['"]([^'"]+)['"]/)?.[1];
 const site=html.match(/var\s+siteID\s*=\s*['"]?(\d+)/)?.[1];
 const current=html.match(/var\s+currentCatalogInnerCode\s*=\s*['"](\d+)['"]/)?.[1];
 const cats=[...html.matchAll(/name="category"[\s\S]*?data-value="(\d+)"/g)].map(m=>m[1]);
 assert(api&&hostIs(api,'efunds.com.cn')&&site&&current&&cats.length,'易方达官网列表配置未匹配，不能把网页空壳当成零公告');
 return {url:new URL('front/cache/information',api).href,siteID:site,catalogInnerCode:[...new Set([...cats,current])].join(',')};
}
export function jsfundProduct(html,code){
 assert(new RegExp('<title>[^<]*'+code+'[^<]*</title>','i').test(html),'嘉实公告页产品代码不匹配');
 const id=html.match(/<input[^>]+id="product_id"[^>]+value="(\d+)"/)?.[1];
 assert(id,'嘉实官网未返回产品标识');return id;
}
export function normalizeAnnouncementPage(manager,value,{pageIndex,pageSize,productId,start,end}){
 let data,total,page;
 if(manager==='efunds'){
  assert(value.status===1&&value.data&&Array.isArray(value.data.data),'易方达公告接口未成功返回列表');
  data=value.data.data;total=value.data.total;page=value.data.pageIndex;
  assert(page===pageIndex&&value.data.pageSize===pageSize,'易方达公告分页参数未生效');
 }else{
  assert(String(value.error_no)==='0'&&Array.isArray(value.results)&&value.results[0]&&Array.isArray(value.results[0].data),'嘉实公告接口未成功返回列表');
  const p=value.results[0];data=p.data;total=p.totalRows;page=p.currentPage;
  assert(page===pageIndex&&p.numPerPage===pageSize,'嘉实公告分页参数未生效');
  assert(p.totalPages===Math.ceil(total/pageSize),'嘉实公告总页数不一致');
 }
 assert(Number.isSafeInteger(total)&&total>=0&&total<=10000,'公告总数无效或超出单次采集范围');
 const entries=data.map(r=>{
  const id=String(manager==='efunds'?r.id:r.ad_id),date=String(manager==='efunds'?(r.prop1||r.publishDate||r.addTime):r.pub_date).slice(0,10);
  assert(/^\d+$/.test(id)&&r.title&&validDate(date)&&date>=start&&date<=end,'公告标识、日期无效或日期筛选未生效');
  if(manager==='jsfund')assert(String(r.product_id)===String(productId),'公告所属产品与请求不一致');
  const rawUrl=manager==='efunds'?r.url:r.attachment_url;assert(typeof rawUrl==='string'&&rawUrl.trim(),'公告缺少正文地址');
  const url=new URL(rawUrl,manager==='efunds'?'https://www.efunds.com.cn/':'https://www.jsfund.cn/').href;
  assert(hostIs(url,manager==='efunds'?'efunds.com.cn':'jsfund.cn'),'公告正文链接未指向基金管理人公开域名');
  return {id,date,title:r.title,url,codes:manager==='efunds'?String(r.code||'').split(',').map(x=>x.trim()).filter(Boolean):[],productId:manager==='jsfund'?String(r.product_id):null};
 });
 const index=manager==='efunds'?pageIndex:pageIndex-1;
 assert(entries.length===Math.max(0,Math.min(pageSize,total-index*pageSize)),'公告页返回条数不足，不能声称分页已完整');
 return {total,entries};
}
export async function collectFundAnnouncements({manager,code,start,end,pageSize=50,maxPages=100,signal,getPage,postPage,archiveDocument,onActivity=()=>{}}){
 assert(['efunds','jsfund'].includes(manager)&&/^\d{6}$/.test(code),'公告管理人或基金代码无效');
 assert(validDate(start)&&validDate(end)&&start<=end&&(Date.parse(end)-Date.parse(start))/86400000<=400,'公告日期窗口须有效且不超过400天');
 assert(Number.isInteger(pageSize)&&pageSize>=1&&pageSize<=50,'公告每页数量无效');
 const landing=manager==='efunds'?'https://www.efunds.com.cn/lm/xxpl/':'https://www.jsfund.cn/main/fund/'+code+'/fundAnn.shtml';
 const home=await getPage(landing);signal?.throwIfAborted();
 const config=manager==='efunds'?efundsListingConfig(home.text):{url:'https://www.jsfund.cn/servlet/json',productId:jsfundProduct(home.text,code)};
 const firstIndex=manager==='efunds'?0:1,pages=[],all=[],seen=new Set();let total=null;
 const params=index=>manager==='efunds'?{siteID:config.siteID,catalogInnerCode:config.catalogInnerCode,allCatalog:'true',startDate:start,endDate:end,pageSize:String(pageSize),pageIndex:String(index),query:''}:{funcNo:'741015',product_id:config.productId,curtpage:String(index),numperpage:String(pageSize),keyword:'',start_date:start,end_date:end,select_time:'',type:''};
 const read=async(index,refresh=false)=>{signal?.throwIfAborted();const request=params(index),r=await postPage(config.url,request,{refresh,referer:landing});const p=normalizeAnnouncementPage(manager,r.value,{pageIndex:index,pageSize,productId:config.productId,start,end});return {...p,sourceId:r.sourceId,request};};
 for(let offset=0;;offset++){
  assert(offset<maxPages,'公告分页尚未取完，不能标记完整');onActivity('正在归档'+manager+'官方公告第'+(offset+1)+'页…');
  const p=await read(firstIndex+offset,true);
  if(total===null)total=p.total;else assert(total===p.total,'公告列表在采集期间变化，需重新采集一致窗口');
  for(const row of p.entries){assert(!seen.has(row.id),'公告分页重复，不能标记完整');seen.add(row.id);all.push(row);}
  pages.push({pageIndex:firstIndex+offset,sourceId:p.sourceId,count:p.entries.length,request:p.request});
  if(all.length===total)break;
 }
 const final=await read(firstIndex,true);assert(final.total===total&&JSON.stringify(final.entries)===JSON.stringify(all.slice(0,pageSize)),'公告列表首尾复核不一致，不能标记完整');
 const selected=all.filter(r=>manager==='jsfund'||r.codes.includes(code)||!r.codes.length).map(r=>({...r,selection:manager==='jsfund'||r.codes.includes(code)?'product_match':'company_scope_requires_review'}));
 const documents=[],missing=[];
 for(const row of selected){signal?.throwIfAborted();onActivity('正在归档公告正文：'+row.title);
  try{const doc=await archiveDocument(row.url);documents.push({...row,sourceId:doc.id});}catch(error){signal?.throwIfAborted();missing.push({...row,error:error.message});}
 }
 return {version:1,manager,code,start,end,retrievedAt:new Date().toISOString(),scope:'所列基金管理人官网指定日期窗口；不等于上市公司、债券发行人或所有市场事件均已排查',homepageSourceId:home.sourceId,endpoint:config.url,total,uniqueCount:seen.size,pages,consistencySourceId:final.sourceId,listingComplete:true,selectedCount:selected.length,companyScopeCount:selected.filter(r=>r.selection==='company_scope_requires_review').length,documentsComplete:missing.length===0,documents,missing,entries:all,note:'基金代码按官网code/product_id字段关联；未指定基金代码的公司公告仍纳入正文复核。目录和正文已取得不等于已经完成事件性质或投资理由判断。'};
}
