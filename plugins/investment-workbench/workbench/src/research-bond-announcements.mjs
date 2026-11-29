const assert=(v,m)=>{if(!v)throw Error(m);};
const dateOk=s=>/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const publicUrl=url=>{const u=new URL(url);assert(u.protocol==='https:'&&u.hostname==='www.chinabond.com.cn'&&!u.port&&!u.username&&!u.password,'债券原件必须来自中债网公开域名');return u.href;};
export const bondListingHomepage='https://www.chinabond.com.cn/xxpl/ywzc_fxyfxdh/fxyfxdh_zqzl/zqzl_jrzq/';
export const bondListingEndpoint='https://www.chinabond.com.cn/cbiw/trs/getContentByConditions';
export function bondListingRequest({start,end,pageNum,pageSize}){return {parentChnlName:'zqzl_jrzq',excludeParentChnlNames:[],childChnlDesc:'',jrzqChnlName:'',hasAppendix:true,siteName:'chinaBond',pageSize,pageNum,queryParam:{keywords:'',startDate:start,endDate:end,reportType:'',reportYear:'',ratingAgency:''}};}
export function normalizeBondPage(value,{start,end,pageNum,pageSize}){
 const p=value?.data;assert(value?.success===true&&p&&Array.isArray(p.list),'中债网未成功返回债券列表');
 assert(Number.isSafeInteger(p.total)&&p.total>=0&&p.total<=20000,'债券目录分页参数或总数无效');
 // The site's UI uses its requested page and total: API PageInfo stays at pageNum/pages=1.
 // Verify real coverage using per-page row count, unique IDs, total and a final first-page recheck.
 const entries=p.list.map(r=>{const id=String(r.docid),date=String(r.shengXiaoShiJian).slice(0,10);assert(/^\d+$/.test(id)&&r.docTitle&&dateOk(date)&&date>=start&&date<=end,'债券公告日期筛选或标识无效');const url=publicUrl(r.docPubUrl);const restricted=!!r.quanXianMa;
 const attachments=restricted?[]:String(r.appendixIds||'').split('*').filter(Boolean).map(a=>{const parts=a.split('=');assert(parts.length>=2&&parts[1],'债券附件元数据无效');return {url:publicUrl(new URL(parts[1],url).href),name:parts.slice(2).join('=')};});
 return {id,date,title:r.docTitle,url,restricted,attachments,hasContent:!!r.docContent};});
 assert(entries.length===Math.min(pageSize,Math.max(0,p.total-(pageNum-1)*pageSize)),'债券目录分页条数不足');return {total:p.total,entries};
}
export async function collectBondAnnouncements({start,end,issuers,pageSize=50,maxPages=100,postPage,fetchDocument,signal,onActivity=()=>{}}){
 assert(dateOk(start)&&dateOk(end)&&start<=end,'债券公告日期窗口无效');assert(Array.isArray(issuers)&&issuers.length>0&&issuers.length<=20&&issuers.every(s=>typeof s==='string'&&s.trim().length>=4&&s.length<=60),'发行人名称无效');assert(Number.isInteger(pageSize)&&pageSize>=1&&pageSize<=100,'债券目录页大小无效');
 const entries=[],pages=[],seen=new Set();let total=null,first=null;
 for(let pageNum=1;;pageNum++){signal?.throwIfAborted();assert(pageNum<=maxPages,'债券目录分页尚未完成');onActivity('正在采集中债网金融债券公告目录第'+pageNum+'页…');const request=bondListingRequest({start,end,pageNum,pageSize});const response=await postPage(bondListingEndpoint,request,{referer:bondListingHomepage});const p=normalizeBondPage(response.value,{start,end,pageNum,pageSize});if(total===null){total=p.total;first=p;}else assert(total===p.total,'债券目录总数在采集中变化');for(const e of p.entries){assert(!seen.has(e.id),'债券目录分页重复');seen.add(e.id);entries.push(e);}pages.push({pageNum,sourceId:response.sourceId,count:p.entries.length});if(entries.length>=total)break;}
 const again=await postPage(bondListingEndpoint,bondListingRequest({start,end,pageNum:1,pageSize}),{referer:bondListingHomepage});assert(JSON.stringify(normalizeBondPage(again.value,{start,end,pageNum:1,pageSize}))===JSON.stringify(first),'债券目录首尾复核不一致');
 const attachmentParameterChecks=[];
 for(const variant of [false,null]){
  const compared=[],variantPages=[];let variantFirst=null;
  for(let pageNum=1;pageNum<=pages.length;pageNum++){
   signal?.throwIfAborted();onActivity('正在复核附件参数不改变目录范围（'+(variant===null?'省略':String(variant))+'）第'+pageNum+'页…');
   const request=bondListingRequest({start,end,pageNum,pageSize});if(variant===null)delete request.hasAppendix;else request.hasAppendix=variant;
   const response=await postPage(bondListingEndpoint,request,{referer:bondListingHomepage}),p=normalizeBondPage(response.value,{start,end,pageNum,pageSize});
   assert(p.total===total,'附件参数对照返回不同目录总数，尚不能确认完整范围');if(!variantFirst)variantFirst=p;compared.push(...p.entries);variantPages.push({pageNum,sourceId:response.sourceId,count:p.entries.length});
  }
  const identity=list=>list.map(e=>({id:e.id,date:e.date,title:e.title,url:e.url}));
  assert(JSON.stringify(identity(compared))===JSON.stringify(identity(entries)),'附件参数对照返回不同公告集合，尚不能确认完整范围');
  const request=bondListingRequest({start,end,pageNum:1,pageSize});if(variant===null)delete request.hasAppendix;else request.hasAppendix=variant;
  const repeated=await postPage(bondListingEndpoint,request,{referer:bondListingHomepage});assert(JSON.stringify(normalizeBondPage(repeated.value,{start,end,pageNum:1,pageSize}))===JSON.stringify(variantFirst),'附件参数对照首尾目录不一致');
  attachmentParameterChecks.push({hasAppendix:variant===null?'omitted':variant,total,identicalEntries:true,pages:variantPages,consistencySourceId:repeated.sourceId});
 }
 const selected=entries.filter(e=>issuers.some(s=>e.title.replace(/\s/g,'').includes(s.replace(/\s/g,'')))),documents=[],missing=[];
 for(const e of selected){signal?.throwIfAborted();if(e.restricted){missing.push({id:e.id,title:e.title,reason:'原件标记为需权限访问，未读取'});continue;}const urls=[...new Set([...(e.hasContent||!e.attachments.length?[e.url]:[]),...e.attachments.map(a=>a.url)])];for(const url of urls){try{const doc=await fetchDocument(url);documents.push({...e,documentUrl:url,sourceId:doc.id});}catch(error){signal?.throwIfAborted();missing.push({id:e.id,title:e.title,url,reason:error.message});}}}
 return {type:'bond_announcement_catalog',start,end,issuers,total,pages,attachmentParameterChecks,consistencySourceId:again.sourceId,listingComplete:true,selectedCount:selected.length,documentsComplete:missing.length===0,entries,documents,missing,scope:'覆盖中债网金融债券分类、指定日期窗口的目录；hasAppendix=true、false和省略三种请求完整分页的公告标识、日期、标题、链接一致，排除该参数在本次查询中筛除无附件条目的疑点；正文范围为标题匹配所列发行人的公告。需逐文映射债券代码与事件性质，不据目录完整自动排除所有市场事件。'};
}
