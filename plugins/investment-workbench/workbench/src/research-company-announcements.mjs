const check=(ok,msg)=>{if(!ok)throw Error(msg);};
const validDate=d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
const meetingSubject=title=>/股东(?:大)?会/.test(title);
const meetingNotice=title=>meetingSubject(title)&&/召开|通知|取消|变更|延期|更正|补充|增[加补]|提案|决议/.test(title);

export function matchesCatalogNotice(original,entry,code){
 const first=String(original.pages?.[0]?.text||original.text||'').replace(/\s+/g,'');
 const title=entry.title.replace(/^[^：:]{1,20}[：:]/,'').replace(/\s+/g,'');
 return title.length>=6&&first.includes(title)&&first.match(/(?:证券|股票)代码[：:]?(\d{6})(?!\d)/)?.[1]===code;
}

export function dividendMeeting(entry,code,original,asOf){
 if(!meetingNotice(entry.title)||!/召开|通知/.test(entry.title)||/取消|延期|更正|变更/.test(entry.title))return null;
 const pages=(original.pages?.length?original.pages:[original.text]).map((p,i)=>({page:p?.page||i+1,text:String(p?.text||p||'').replace(/\s+/g,'')}));
 if(pages[0].text.match(/(?:证券|股票)代码[：:]?(\d{6})(?!\d)/)?.[1]!==code)return null;
 const times=pages.flatMap(p=>[...p.text.matchAll(/(?:现场会议(?:召开)?(?:时间|日期)|会议召开(?:日期|时间))[：:](20\d{2})年(\d{1,2})月(\d{1,2})日/g)].map(m=>({date:m[1]+'-'+m[2].padStart(2,'0')+'-'+m[3].padStart(2,'0'),page:p.page,quote:m[0]})));
 if(!times.length||new Set(times.map(t=>t.date)).size!==1||!validDate(times[0].date)||times[0].date<asOf)return null;
 const agenda=pages.find(p=>/审议事项|提案编码|议案名称/.test(p.text)&&/利润分配|现金分红|派息/.test(p.text));
 if(!agenda)return null;
 const subject=agenda.text.match(/(?:20\d{2}年(?:度|中期|半年度|前三季度)?|关于[^。；]{0,20})(?:利润分配|现金分红|派息)(?:预案|方案|议案)/)?.[0];
 if(!subject)return null;
 return {issuerCode:code,date:times[0].date,agenda:subject,noticeId:entry.id,noticeDate:entry.date,title:entry.title,url:entry.url,sourceId:entry.sourceId,datePage:times[0].page,dateQuote:times[0].quote,agendaPage:agenda.page,agendaQuote:subject};
}
export async function collectCompanyAnnouncements({code,start,end,scope='relevant',fetchJson,fetchDocument,signal,onActivity=()=>{}}){
 check(['relevant','corporate_actions','meeting_notices'].includes(scope),'公司公告附件范围无效');
 check(/^\d{6}$/.test(code)&&validDate(start)&&validDate(end)&&start<=end,'公司公告代码或日期无效');
 const urlFor=page=>'https://np-anotice-stock.eastmoney.com/api/security/ann?'+new URLSearchParams({sr:'-1',page_size:'100',page_index:String(page),ann_type:'A',client_source:'web',stock_list:code,begin_time:start,end_time:end});
 const read=async page=>{const fetched=await fetchJson(urlFor(page),{refresh:true}),v=fetched.value;check(v.success===1&&v.data&&Array.isArray(v.data.list),'公司公告目录接口未成功');const total=Number(v.data.total_hits);check(Number.isSafeInteger(total)&&total>=0&&total<=5000,'公司公告总数无效或超出单次范围');const rows=v.data.list;check(rows.length===Math.max(0,Math.min(100,total-(page-1)*100)),'公司公告页条数不足');
  for(const r of rows){const d=String(r.notice_date).slice(0,10);check(/^AN\d+$/.test(r.art_code)&&r.title&&validDate(d)&&d>=start&&d<=end&&r.codes?.some(c=>c.stock_code===code),'公司公告标识、日期或产品筛选不符');}return {total,rows,sourceId:fetched.sourceId};};
 let total=null;const entries=[],pages=[],seen=new Set();
 for(let page=1;;page++){signal?.throwIfAborted();onActivity('正在归档'+code+'公告目录第'+page+'页…');const p=await read(page);if(total===null)total=p.total;else check(p.total===total,'公司公告总数在采集期间变化');for(const r of p.rows){check(!seen.has(r.art_code),'公司公告跨页重复');seen.add(r.art_code);entries.push({id:r.art_code,date:r.notice_date.slice(0,10),title:r.title});}pages.push({page,sourceId:p.sourceId,count:p.rows.length});if(entries.length===total)break;}
 const last=await read(1);check(last.total===total&&JSON.stringify(last.rows.map(r=>[r.art_code,r.notice_date.slice(0,10),r.title]))===JSON.stringify(entries.slice(0,100).map(r=>[r.id,r.date,r.title])),'公司公告首尾复核不一致');
 const corporateAction=title=>/分红|派息|权益分派|股息|利润分配|送股|转增|拆股|缩股|配股|股本|股份变动|股票.{0,16}(?:注销|上市)|回购|註銷|回購|注册资本|股权变动|权益变动|持股|证券变动|證券變動|翌日披露|H股.{0,4}公告|月[报報]表|股份.{0,16}(?:注销|上市)|(?:注销|新增|发行).{0,16}股份|限售|行权|转股|吸收合并|分立|重组|终止上市|退市|停牌|复牌|更正|补充公告/.test(title);
 const researchDisclosure=title=>/(?:年度|半年度|季度)报告|取消|赎回.{0,12}(?:资本债|债券)|(?:资本债|债券).{0,12}赎回|重大合同|(?:签订|签署).{0,16}(?:合同|订单)|投资者关系活动记录表|业绩说明会.{0,12}(?:实录|纪要|问答)/.test(title);
 const relevant=entries.filter(r=>scope==='meeting_notices'?meetingNotice(r.title):corporateAction(r.title)||meetingNotice(r.title)||(scope==='relevant'&&researchDisclosure(r.title))),documents=[],missing=[];
 for(const r of relevant){
  signal?.throwIfAborted();
  try{
   let detail;
   try{detail=await fetchJson('https://np-cnotice-stock.eastmoney.com/api/content/ann?'+new URLSearchParams({art_code:r.id,client_source:'web'}));}
   catch(error){
    signal?.throwIfAborted();
    if(scope!=='meeting_notices'||!/(?:ECONNRESET|ETIMEDOUT|socket hang up|timed? ?out|超时|HTTP 50[234])/i.test([error.code,error.message].join(' ')))throw error;
    const url='https://pdf.dfcfw.com/pdf/H2_'+r.id+'_1.pdf';
    const doc=await fetchDocument(url,{entry:r,code});
    documents.push({...r,sourceId:doc.id,url,access:'catalog_pdf',detailError:error.message});
    continue;
   }
   check(detail.value.success===1&&detail.value.data?.art_code===r.id,'公告正文身份未匹配');
   const url=detail.value.data.attach_url;
   check(url&&/^https:\/\/(?:pdf\.dfcfw\.com|static\.cninfo\.com\.cn|(?:static\.)?sse\.com\.cn)\//.test(url),'公告正文未提供支持的原始附件地址');
   const doc=await fetchDocument(url);
   documents.push({...r,detailSourceId:detail.sourceId,sourceId:doc.id,url});
  }catch(error){signal?.throwIfAborted();missing.push({...r,error:error.message});}
 }
 return {type:'company_announcement_catalog',attachmentScope:scope,code,start,end,total,uniqueCount:entries.length,pages,consistencySourceId:last.sourceId,listingComplete:true,documentsComplete:!missing.length,documents,missing,entries,scope:'东方财富转载的该A股公司公告目录及发行人原始附件，按代码/日期筛选并核对全部分页；只表示该渠道窗口覆盖，附件仅按所列范围选取，完整目录并不等于全部正文均已审阅，也不自动证明零支付或没有风险事件。'};
}
