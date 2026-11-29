import {id,now,today,assert,hash} from './core.mjs';
import {document,documents,saveDocument,archiveNews,recordEvent} from './team-domain.mjs';
const str={type:'string'},strings={type:'array',items:str};
const obj=p=>({type:'object',properties:p,required:Object.keys(p),additionalProperties:false});
export const newsItemSchema=obj({eventKey:str,title:str,fact:str,comment:str,transmission:str,date:str,relevance:{type:'string',enum:['direct','indirect','industry']},codes:strings,positionIds:strings,decisionIds:strings,direction:{type:'string',enum:['risk','opportunity','mixed','neutral']},importance:{type:'integer',minimum:1,maximum:5},sources:{type:'array',items:obj({url:str,upstream:str,evidenceId:str})}});
const scanRow=obj({code:str,status:{type:'string',enum:['risk','opportunity','mixed','unchanged','unknown']},urgency:{type:'string',enum:['high','medium','low','unknown']},finding:str,impact:str,action:str,evidenceIds:strings});
export const newsScanSchema=obj({conclusion:str,body:str,evidenceIds:strings,uncertainties:strings,opinion:{type:'string',enum:['discuss','not_applicable']},important:{type:'boolean'},news:{type:'array',items:newsItemSchema},coverageNote:str,portfolioConclusion:str,portfolioRisk:str,portfolioOpportunity:str,holdingScan:{type:'array',items:scanRow}});
export function configureNews(db,input){
 assert(input.userText?.trim()&&input.conversationId,'新闻偏好须保留用户原话和对话');
 assert(Array.isArray(input.sectors)&&input.sectors.length>=1&&input.sectors.length<=12,'行业列表无效');
 const seen=new Set();const sectors=input.sectors.map(s=>{assert(/^[a-z0-9_-]{1,48}$/.test(s.id)&&!seen.has(s.id)&&s.name?.trim()&&s.scope?.trim(),'行业标识、名称或范围无效');seen.add(s.id);return {id:s.id,name:s.name,scope:s.scope,reason:s.reason||''};});
 const config={id:'main',enabled:true,holdingTarget:20,sectorTarget:10,lookbackDays:7,maxLookbackDays:30,sectors,selectedAt:now(),selectionEvidenceIds:input.evidenceIds||[],conversationId:input.conversationId,userText:input.userText};
 for(const ref of config.selectionEvidenceIds)assert(document(db,ref),'行业选择证据不存在');saveDocument(db,'news_preferences','main',config);return db.put('team_news_config',config);
}
export function beginNewsBatch(db,run){
 const config=run.snapshot.newsConfig||db.get('team_news_config','main');if(!config?.enabled)return null;
 if(run.newsBatchId)return db.get('team_news_batch',run.newsBatchId);
 const codes=[...new Set([...run.snapshot.positions.map(p=>p.code),...(run.snapshot.currentPlan?.lines||[]).filter(l=>l.allocationKind!=='reserve').map(l=>l.code)])];
 const batch={id:id(),runId:run.id,created:now(),asOf:run.snapshot.businessDate||today(),status:'running',config,codes,sections:[{id:'holdings',name:'持仓相关消息',target:20,status:'pending',items:[],note:''},...config.sectors.map(s=>({id:s.id,name:s.name,target:10,status:'pending',items:[],note:''}))],scan:null,errors:[]};
 db.put('team_news_batch',batch);db.put('team_news_current',{id:'main',batchId:batch.id});db.put('team_run',{...db.get('team_run',run.id),newsBatchId:batch.id});recordEvent(db,run.id,null,'news_batch_started',{batchId:batch.id,codes,sectors:config.sectors});return batch;
}
export function holdingActionSummary(db,batch){
 if(!batch)return null;const run=db.get('team_run',batch.runId);const visibleReportId=run?.actionReportId||(run?.status==='completed'?run.finalId:null);if(!visibleReportId)return null;
 const summary=documents(db,{kind:'holding_action_summary',entity:run.id,limit:5}).find(d=>d.body.finalId===visibleReportId);if(!summary)return null;const b=summary.body;
 if(!['none','material','unknown'].includes(b.risk)||!['none','material','unknown'].includes(b.opportunity)||!['maintain','change','unknown'].includes(b.decision)||!['headline','action','basis'].every(k=>typeof b[k]==='string'&&b[k].trim())||!b.evidenceIds?.includes(visibleReportId)||!b.evidenceIds.every(ref=>document(db,ref)))return null;
 if(b.decision==='change'){const challenge=(run.actionChallengeId||run.challengeId)?document(db,run.actionChallengeId||run.challengeId):null;if(challenge?.body.disposition!=='accepted'||challenge.body.reportId!==visibleReportId)return null;}
 return {...b,documentId:summary.id,created:summary.created};
}
export function currentNews(db){const config=db.get('team_news_config','main')||null;const pointer=db.get('team_news_current','main');const candidate=pointer?db.get('team_news_batch',pointer.batchId):null;const batch=candidate?.config.selectedAt===config?.selectedAt?candidate:null;const latest=db.list('team_run').filter(r=>r.workflowVersion>=4&&(r.intent==='holding_check'||r.intent==='market_review'&&r.status==='completed'&&holdingActionSummary(db,{runId:r.id}))).sort((a,b)=>b.created.localeCompare(a.created))[0];return {config,batch,actionCheck:holdingActionSummary(db,latest?{runId:latest.id}:batch)};}
export function publishNewsSection(db,batchId,sectionId,output){
 const batch=db.get('team_news_batch',batchId);assert(batch,'新闻批次不存在');const section=batch.sections.find(s=>s.id===sectionId);assert(section,'新闻栏目不存在');
 const cutoff=new Date(batch.asOf+'T00:00:00Z');cutoff.setUTCDate(cutoff.getUTCDate()-batch.config.maxLookbackDays);const from=cutoff.toISOString().slice(0,10);
 const candidates=[...(output.body.news||[])].sort((a,b)=>(b.importance||1)-(a.importance||1)||b.date.localeCompare(a.date));const items=[],errors=[],seen=new Set();
 for(const item of candidates){try{
  assert(/^\d{4}-\d{2}-\d{2}$/.test(item.date)&&item.date>=from&&item.date<=batch.asOf,'消息日期超出本批窗口');
  assert(item.codes?.every(c=>batch.codes.includes(c)),'消息关联了本轮范围外产品');
  if(sectionId==='holdings')assert(item.codes?.length&&['direct','indirect'].includes(item.relevance),'持仓消息须有具体关联及传导');
  else assert(item.relevance==='industry','行业消息须归入行业栏目');
  const eventKey=item.eventKey.trim(),titleKey=item.title.replace(/[\s，。？！、：；,.!?;:]/g,'').toLowerCase();
  if(seen.has(eventKey)||seen.has(titleKey))continue;seen.add(eventKey);seen.add(titleKey);
  const archived=archiveNews(db,{...item,sectionId,sector:sectionId==='holdings'?null:section.name});items.push(archived);
 }catch(e){errors.push({eventKey:item.eventKey,error:e.message});}}
 // The latest batch owns its own immutable item snapshots; historical news heads never leak in.
 const updated={...section,items:items.slice(0,section.target),status:errors.length||items.length<section.target?'partial':'complete',note:output.body.coverageNote||'',errors,outputId:output.id,checkedAt:now()};
 let scan=batch.scan;
 if(sectionId==='holdings'){
  const rows=output.body.holdingScan||[];const keys=rows.map(r=>r.code);const valid=keys.length===batch.codes.length&&new Set(keys).size===keys.length&&batch.codes.every(c=>keys.includes(c))&&rows.every(r=>r.evidenceIds?.length&&r.evidenceIds.every(ref=>document(db,ref)));
  scan={status:valid?'checked':'incomplete',checkedAt:now(),runId:batch.runId,outputId:output.id,conclusion:output.body.portfolioConclusion||output.body.conclusion,risk:output.body.portfolioRisk||'',opportunity:output.body.portfolioOpportunity||'',rows:valid?rows:batch.codes.map(code=>{const row=rows.find(r=>r.code===code);return row?.evidenceIds?.length&&row.evidenceIds.every(ref=>document(db,ref))?row:{code,status:'unknown',urgency:'unknown',finding:'本轮缺少该产品有效检查证据',impact:'需要补齐对应持仓的风险与机遇检查',action:'补查公开披露',evidenceIds:[]};}),note:'本轮研究扫描；重大行动建议仍需独立复核及用户确认。'};
 }
 const next={...batch,editorStatus:null,sections:batch.sections.map(s=>s.id===sectionId?updated:s),scan};db.put('team_news_batch',next);recordEvent(db,batch.runId,null,'news_section_published',{batchId,sectionId,count:updated.items.length,status:updated.status});return next;
}
export function finishNewsBatch(db,batchId,error=null){
 let b=db.get('team_news_batch',batchId);if(!b)return null;
 // One event appears once: holdings take priority, then configured industry order.
 const seen=new Set();const sections=b.sections.map(s=>{const items=s.items.filter(n=>{const k=n.eventKey;const title=n.title.replace(/\s/g,'');if(seen.has(k)||seen.has(title))return false;seen.add(k);seen.add(title);return true;});return {...s,items,status:s.status==='pending'?'failed':items.length<s.target||s.errors?.length?'partial':s.status};});
 const count=sections.reduce((s,g)=>s+g.items.length,0);const status=error&&!count?'failed':sections.every(s=>s.status==='complete')&&b.scan?.status==='checked'?'complete':'partial';
 b={...b,sections,status,finished:now(),errors:error?[...b.errors,String(error)]:b.errors};db.put('team_news_batch',b);const archived=saveDocument(db,'news_batch',b.runId,b);recordEvent(db,b.runId,null,'news_batch_finished',{batchId:b.id,documentId:archived.id,status,count});return b;
}
export async function refreshHoldingNews(runtime,run,signal,{retryPartial=false}={}){
 const batch=beginNewsBatch(runtime.db,run);if(!batch)return [];
 const outputs=[];const jobs=batch.sections.map(section=>({section,sector:batch.config.sectors.find(s=>s.id===section.id)}));
 let cursor=0;await Promise.all(Array.from({length:Math.min(runtime.concurrency,jobs.length)},async()=>{while(cursor<jobs.length){const {section,sector}=jobs[cursor++];
  const done=runtime.db.get('team_news_batch',batch.id).sections.find(s=>s.id===section.id);if(done.outputId&&(!retryPartial||done.status==='complete')){outputs.push(document(runtime.db,done.outputId));continue;}
  try{
   const scope=sector?'行业“'+sector.name+'”：'+sector.scope:'全部已有持仓及计划新增标的';
   const goal=(retryPartial?'本栏目尚缺'+Math.max(0,section.target-done.items.length)+'条。保留已有事件，只补独立新事件；不得重复下载旧原件或重做已有内容。':'')+'对'+scope+'重新查询当前消息。目标'+section.target+'条独立、可信、重要事件，优先近7日，不足可扩展至30日并标明日期。不要把同一事件拆成多条、重复转载或旧稿凑数。评论避免用不能、不等于、不把、不将作为收尾；直接写影响和下一步。事实必须取回正文或原公告核对标题/事件日期并归档；搜索结果是线索。每条写发生了什么、对用户或行业的明确倾向影响、下一关注动作，推测直接说可能。news的codes仅选输入代码；持仓栏目须具体关联基金/指数/宏观传导，行业栏目用industry且可无持仓关联。eventKey用稳定事件身份，不把本站网址当独立事件。AI行业重点应用/算力运营，芯片制造及存储归半导体，电源电网归电力，避免三行业重复。全球市场或科技股普跌普涨及宏观政策统一归持仓栏目；行业栏目优先独立的经营、订单、产品、产业政策事件，避免将同一行情改题重复。coverageNote用面向用户的一两句话说明查了什么、范围和不足；工具错误和换源过程放body留档，不塞进网页评论。不能把来源失败写成无新闻。'+(sector?'holdingScan填空数组，portfolio字段留空；行业机会只作为研究线索，不建议直接买入。':'必须逐一检查codes，holdingScan每只一行，分别给风险/机会/无重大变化/未知以及紧迫性、依据、影响、动作。基金检查底层信用/盈利/派息、指数或基金用途变化、流动性和申赎；组合汇总共同冲击、集中与重叠风险及利好机会。重大危机优先报告，不以没触发价格线判安全。区分仅计划标的和实际持仓。portfolioConclusion/risk/opportunity必须概括整个组合。不要为凑新闻扩展正式研究或变更金额。');
   const output=await runtime.call(run,{id:id(),type:'news_scan',role:'researcher',goal},{schema:newsScanSchema,context:{request:run.message,scope,targets:batch.codes,snapshot:run.snapshot,asOf:batch.asOf,preferredLookbackDays:7,maxLookbackDays:30,sectionId:section.id,targetCount:section.target,existingEvents:done.items.map(n=>({eventKey:n.eventKey,title:n.title,date:n.date})),missingCount:Math.max(0,section.target-done.items.length)},signal,web:true});
   const combined=retryPartial?{...output,body:{...output.body,news:[...done.items,...(output.body.news||[])],holdingScan:output.body.holdingScan?.length?output.body.holdingScan:runtime.db.get('team_news_batch',batch.id).scan?.rows||[]}}:output;publishNewsSection(runtime.db,batch.id,section.id,combined);outputs.push(output);
  }catch(e){const current=runtime.db.get('team_news_batch',batch.id);runtime.db.put('team_news_batch',{...current,sections:current.sections.map(s=>s.id===section.id?{...s,status:'failed',note:e.message}:s)});recordEvent(runtime.db,run.id,null,'news_section_failed',{sectionId:section.id,error:e.message});if(signal?.aborted)throw e;}
 }}));
 finishNewsBatch(runtime.db,batch.id);return outputs;
}

const defensive=/不能|不(?:等于|代表|保证|据此|把|将|构成)|不足以(?:证明|支持)|并非.*(?:保证|依据)/;
export function newsNeedingEdit(batch){return batch.sections.flatMap(s=>s.items).filter(n=>defensive.test(n.title+' '+n.comment+' '+n.transmission));}
export const newsEditSchema=obj({conclusion:str,body:str,evidenceIds:strings,uncertainties:strings,opinion:{type:'string',enum:['not_applicable']},important:{type:'boolean'},edits:{type:'array',items:obj({eventKey:str,title:str,comment:str,transmission:str,direction:{type:'string',enum:['risk','opportunity','mixed','neutral']}})},scanEdits:obj({conclusion:str,risk:str,opportunity:str,rows:{type:'array',items:obj({code:str,finding:str,impact:str,action:str})}})});
export function applyNewsEdits(db,batchId,output){
 const batch=db.get('team_news_batch',batchId);assert(batch,'新闻批次不存在');const byKey=new Map(batch.sections.flatMap(s=>s.items).map(n=>[n.eventKey,n]));const edits=new Map();
 for(const e of output.body.edits||[]){assert(byKey.has(e.eventKey)&&!edits.has(e.eventKey),'编辑对象无效或重复');assert(e.title?.trim()&&e.comment?.trim()&&e.transmission?.trim(),'新闻编辑不能留空');assert(!defensive.test(e.title+' '+e.comment+' '+e.transmission),'新闻评论仍为防御式表达');edits.set(e.eventKey,e);}
 for(const n of newsNeedingEdit(batch))assert(edits.has(n.eventKey),'未修正已发现的防御式评论');
 const sections=batch.sections.map(s=>({...s,items:s.items.map(n=>{const e=edits.get(n.eventKey);if(!e)return n;const {id,versionId,version,contentHash,collectedAt,...original}=n;return archiveNews(db,{...original,...e,editorOutputId:output.id});})}));
 let scan=batch.scan;const se=output.body.scanEdits;if(se&&scan){assert(se.rows.length===scan.rows.length&&new Set(se.rows.map(r=>r.code)).size===scan.rows.length&&se.rows.every(r=>scan.rows.some(s=>s.code===r.code)),'组合编辑须逐只覆盖');for(const s of [se,...se.rows])for(const [k,v] of Object.entries(s))if(k!=='rows'&&k!=='code')assert(typeof v==='string'&&v.trim()&&!defensive.test(v),'组合编辑须给出有用结论');scan={...scan,conclusion:se.conclusion,risk:se.risk,opportunity:se.opportunity,rows:scan.rows.map(r=>({...r,...se.rows.find(s=>s.code===r.code)})),editorOutputId:output.id};}
 const next={...batch,sections,scan,editorOutputId:output.id,editorStatus:'reviewed',editorVersion:2,editedAt:now()};db.put('team_news_batch',next);saveDocument(db,'news_batch_revision',batch.runId,next);recordEvent(db,batch.runId,null,'news_editor_completed',{batchId,outputId:output.id,edited:edits.size});return next;
}
export async function editNewsComments(runtime,run,signal){
 const batch=runtime.db.get('team_news_batch',run.newsBatchId);if(!batch||(batch.editorStatus==='reviewed'&&batch.editorVersion===2))return null;const items=newsNeedingEdit(batch);const scanNeedsEdit=batch.scan&&defensive.test(JSON.stringify(batch.scan));if(!items.length&&!scanNeedsEdit){runtime.db.put('team_news_batch',{...batch,editorStatus:'reviewed',editorVersion:2,editedAt:now()});return null;}
 const output=await runtime.call(run,{id:id(),type:'news_editor',role:'director',goal:'只修正输入新闻的标题、评论和传导表达，逐条返回edits。用户要求清楚倾向和可用信息，删除“不能将/不等于/不代表/不保证/不据此”等防御式句子。先写对其持仓或该行业偏有利、偏不利、影响较小或待核敞口的具体意义，再写关注动作；有分化就讲清谁受益谁承压，缺事实直接指出需要核实的敞口，不捏造确定性。保留原始事实、日期、来源和投资纪律，不引入新数字或新买卖金额。此处是新闻编辑，不重跑研究，资料取自已经归档原件。尽量每条一至两句。不得省略输入事件，不能用空话替换缺口。scanEdits逐只改写组合摘要与扫描行，保留原始事实与具体缺口，用直接结论、影响和下一步替代防御句。仅改表达，事实数字和判断强弱不变。'},{schema:newsEditSchema,context:{items,portfolio:batch.scan,currentPlan:run.snapshot.currentPlan,asOf:batch.asOf},signal,web:false});
 applyNewsEdits(runtime.db,batch.id,output);return output;
}
