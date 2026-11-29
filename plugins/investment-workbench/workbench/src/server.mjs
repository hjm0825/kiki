import {reopenObservation} from './team-observations.mjs';
import {configureNews} from './team-news.mjs';
import {reportBundle,selectCandidates} from './team-research-workflow.mjs';
import {createVerificationSession,runVerificationSession,verificationState,saveVerificationInput,verificationResearchPolicy,verificationLocalEvidence,verificationAnnouncementRequest,verificationPreparationScope} from './verification.mjs';
import {prepareVerificationEvidence} from './verification-library.mjs';
import {candidateReviewContext,candidateReviewRequest} from './candidate-review.mjs';
import {closeTakeProfitCycle} from './take-profit.mjs';
import {isDisciplineCheckRequest,saveDisciplinePolicy,confirmDisciplineLedger,disciplineState,runDisciplineReview,formatDisciplineReview} from './discipline-review.mjs';
import http from 'node:http';
import {legacyCallable,decorateLegacy,unpackLegacy,legacyHoldingDraft} from './legacy.mjs';
import { readFile, writeFile, mkdir, readdir, stat, copyFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomBytes } from 'node:crypto';
import { gzipSync, gunzipSync } from 'node:zlib';
import { spawn, execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { Store, id, now, today, hash, assert, checkPosition, evaluateScreen, fixed, day, decimal } from './core.mjs';
import { inspectAI, runAI } from './ai.mjs';
import {previewBatchJobDeletion,previewDeletion,confirmDeletion,restoreDeleted} from './record-management.mjs';
import {holdingExtractionInstruction,preserveHoldingEvidence} from './holding-extraction.mjs';
import { fetchQuote, fundCatalog, enrichHoldingRows } from './market.mjs';
import {planningContext,savePlanDraft,planningGuideRequest,planningGuideInstruction,planningResearchContext,compactPlanningContext} from './planning.mjs';
import {guidePages,guideInstruction,guideHistory,guideContext,validateGuideResponse,resolveGuideAnalysis} from './guide.mjs';
import {researchInstruction,researchSnapshot,validateResearchAdvice} from './research.mjs';
import {collectResearchEvidence} from './research-evidence.mjs';
import {runVerifiedResearch} from './research-workflow.mjs';
import {runDecisionResearch,decisionInstruction} from './research-decision.mjs';
import {inheritResearchArchive,archiveForResearchRequest} from './research-archive.mjs';
import {TeamRuntime} from './team-runtime.mjs';
import {createTeamBackup} from './team-backup.mjs';
import {legacyDisplayConditions} from './team-legacy-action-view.mjs';
import {recordEvent,teamOverview,prepareChange,confirmChange,documents,document,saveDocument,saveRecommendation,traceDecision,archiveNews,newsCoverage} from './team-domain.mjs';
import {auditMetrics} from './team-audit.mjs';

const ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
if (!process.env.WORKBENCH_DATA) throw new Error('请通过插件入口绑定本地资料目录');
const DATA=path.resolve(process.env.WORKBENCH_DATA);
const PORT=Number(process.env.WORKBENCH_PORT||8787),TOKEN=randomBytes(32).toString('hex');
const server=http.createServer();
await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(PORT,'127.0.0.1',resolve);});
await mkdir(DATA,{recursive:true});await mkdir(path.join(DATA,'uploads'),{recursive:true});await mkdir(path.join(DATA,'backups'),{recursive:true});
let activeFilename='workbench.sqlite';
try{const active=JSON.parse(await readFile(path.join(DATA,'active-store.json'),'utf8'));assert(/^[a-zA-Z0-9_-]+\.sqlite$/.test(active.filename),'活跃账本配置无效');activeFilename=active.filename;}catch(e){if(e.code!=='ENOENT')throw e;}
if(activeFilename!=='workbench.sqlite')await stat(path.join(DATA,activeFilename));
const stores={live:new Store(path.join(DATA,activeFilename)),demo:new Store(path.join(DATA,'demo.sqlite'))};
const stateEpoch=randomBytes(12).toString('hex');
const teams=new Map(Object.entries(stores).map(([mode,db])=>[db,new TeamRuntime({db,directory:path.join(DATA,'team',mode),uploadDirectory:path.join(DATA,'uploads'),cwd:ROOT})]));
for(const team of teams.values())team.recoverInterrupted();
const controllers=new Map();let aiStatus={connected:false,message:'尚未检查订阅连接',verifiedInference:false};
let marketStatus={lastRun:null,errors:[]};let shuttingDown=false;const legacyRoot=path.join(process.env.USERPROFILE||'', 'stock-ai','tradingagents-mcp');
for(const db of Object.values(stores)){for(const j of db.list('job').filter(j=>['running','queued'].includes(j.status)))db.put('job',{...j,status:'interrupted',error:'服务曾中断；可手动重新分析，不自动消耗订阅。',finished:now()});}
const jSchema={type:'object',properties:{summary:{type:'string'},data:{type:'string'},questions:{type:'array',items:{type:'string'}}},required:['summary','data','questions'],additionalProperties:false};
function reply(res,status,data){res.writeHead(status,{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(JSON.stringify(data));}
async function body(req){let bytes=0,parts=[];for await(const c of req){bytes+=c.length;assert(bytes<=32*1024*1024,'请求文件过大');parts.push(c);}return JSON.parse(Buffer.concat(parts).toString()||'{}');}
const dbFor=req=>stores[(req.headers['x-workspace']||new URL(req.url,'http://local').searchParams.get('workspace'))==='demo'?'demo':'live'];
function errorMessage(e){return (e.name==='TimeoutError'?'数据源或原工具响应超时，请查看来源状态后重试；没有自动启用付费后备模型。':String(e.message||e)).replace(/Bearer\s+\S+/gi,'Bearer [redacted]');}
async function archive(db){const snapshot=db.exportData();const uploaded=[];for(const f of snapshot.records.filter(r=>r.kind==='source').map(r=>JSON.parse(r.data))){if(f.filename){const p=path.join(DATA,'uploads',f.filename);try{uploaded.push({name:f.filename,content:(await readFile(p)).toString('base64'),sha:f.sha});}catch{throw new Error('原始凭证缺失：'+f.name);}}}const payload={...snapshot,files:uploaded};const bytes=gzipSync(Buffer.from(JSON.stringify(payload)));const filename='backup-'+(db===stores.demo?'demo-':'live-')+Date.now()+'.iwb.gz';await writeFile(path.join(DATA,'backups',filename),bytes);return {filename,bytes};}
async function refreshQuotes(db){const results=[];for(const p of db.list('position')){try{const quote=await fetchQuote(p);if(!db.get('position',p.id))continue;db.atomic(()=>{db.put('quote',quote);db.put('quote_history',{...quote,id:id(),positionId:p.id});});results.push({code:p.code,ok:true,date:quote.asOf,kind:quote.kind});}catch(e){results.push({code:p.code,ok:false,error:errorMessage(e)});}}marketStatus={lastRun:now(),errors:results.filter(r=>!r.ok)};for(const p of db.list('position'))try{checkPosition(db,p.id);}catch{}return results;}
function demo(db){if(db.list('position').length)return;const date=today();const p=db.preview('positions',[{code:'999001',name:'示例 · 宽基指数基金',type:'fund',account:'演示账户',shares:'10000',value:'12500',cost:'10000',asOf:date,indexId:'DEMO-INDEX',indexVerified:true,source:'隔离演示数据，不是真实产品'},{code:'999002',name:'示例 · 稳健债券基金',type:'fund',account:'演示账户',shares:'20000',value:'20600',cost:'20000',asOf:date,source:'隔离演示数据，不是真实产品'}]);db.commitPreview(p,id());const positionId=db.list('position')[0].id;db.saveSettings({goals:'长期积累资产（演示）',horizon:'5年（演示）',budget:'1000',preferencesConfirmed:true,valuationMaxAgeDays:7,limits:[{scope:'index',key:'DEMO-INDEX',maxPercent:40}]});db.saveRule({positionId,reason:'演示如何将纪律、数据和操作分开；不是投资建议',confirmed:true,coverage:Object.fromEntries(['holding','buy','take_profit','stop_loss','risk_exit','position'].map(k=>[k,{status:'defined',reason:'仅用于演示'}])),rules:[{name:'演示：达到盈利档位',type:'take_profit',mode:'all',conditions:[{metric:'profit_rate',op:'gte',value:20,maxAgeDays:3}],action:{kind:'sell_percent',value:20},repeat:'once',after:'示例：本档卖出一次，继续持有剩余份额'}]},true);checkPosition(db,positionId);}
async function legacyRPC(method,params={}){const res=await fetch('http://127.0.0.1:8001/mcp',{method:'POST',headers:{'Content-Type':'application/json',Accept:'application/json, text/event-stream','MCP-Protocol-Version':'2024-11-05'},body:JSON.stringify({jsonrpc:'2.0',id:Date.now(),method,params}),signal:AbortSignal.timeout(method==='tools/list'?10000:120000)});assert(res.ok,'原工具服务未就绪：'+res.status);const text=await res.text();let data;try{data=JSON.parse(text)}catch{data=JSON.parse(text.split('\n').find(l=>l.startsWith('data:')).slice(5));}assert(!data.error,data.error?.message||'原工具错误');return data.result;}

function startDisciplineJob(db,text='开始核查'){
 const running=db.list('job').find(j=>j.kind==='assistant'&&['running','queued'].includes(j.status));
 if(running?.input?.disciplineCheck)return {...running,reused:true};
 assert(!running,'助手正在回答，请稍后开始核查');
 const job={id:id(),kind:'assistant',status:'queued',created:now(),input:{text,contextPage:'rules',disciplineCheck:true},snapshot:{},progress:'',stage:'正在读取计划、持仓和已记录流水…'};
 const controller=new AbortController();controllers.set(job.id,controller);db.put('job',job);
 setImmediate(async()=>{
  try{
   db.put('job',{...job,status:'running'});
   const report=await runDisciplineReview(db,{
    signal:controller.signal,
    fetchQuote:db===stores.demo?async p=>{const q=db.get('quote',p.id);assert(q,'演示持仓没有正式净值，不能据此判断');return q;}:fetchQuote,
    onActivity:stage=>{if(!controller.signal.aborted)db.put('job',{...db.get('job',job.id),stage,lastActivity:now()});}
   });
   if(controller.signal.aborted)return;
   const parsed={reply:formatDisciplineReview(report),actions:report.ledgerComplete?[]:[{kind:'navigate',page:'holdings',label:'核对或补录流水'}],suggestions:['开始核查']};
   db.put('job',{...db.get('job',job.id),status:'completed',finished:now(),stage:'核查完成',disciplineReview:report,structured:{summary:'已按当前计划完成确定性核查',questions:[],parsed}});
  }catch(e){db.put('job',{...db.get('job',job.id),status:controller.signal.aborted?'cancelled':'failed',error:errorMessage(e),finished:now()});}
  finally{controllers.delete(job.id);}
 });
 return job;
}

async function startJob(db,input,internalVerification=false){
 if(!internalVerification){assert(!verificationControllers.size,'全部核验正在进行，请先停止核验再发起其他任务');input={...input,verificationSessionId:undefined,verificationTargetKey:undefined,verificationArchiveId:undefined};}
 if(input.kind==='assistant'&&(input.disciplineCheck===true||isDisciplineCheckRequest(input.text)))return startDisciplineJob(db,input.text||'开始核查');
 const explicitFollowUp=input.followUp===true,followUpEvidence=input.evidenceFromJobId;
 const followUpText=(input.resumeJobId||explicitFollowUp)&&typeof input.text==='string'&&input.text.trim()?input.text:null;
 const resumeJob=input.resumeJobId?db.get('job',input.resumeJobId):null;
 if(['ready','limited'].includes(resumeJob?.decision?.status)&&!explicitFollowUp&&(!followUpText||followUpText===resumeJob.input.text))return {...resumeJob,reused:true};
 if(input.resumeJobId){assert(resumeJob?.kind==='research'&&!['running','queued'].includes(resumeJob.status),'只能继续已停止的研究任务');input={...resumeJob.input,...input,kind:'research',forceNew:true,resumeJobId:resumeJob.id};}
 if(input.assistantAction){
  const resolved=resolveGuideAnalysis(db.list('job'),db.snapshot(),input.assistantAction);
  input={...resolved,researchMode:input.researchMode||'decision',forceNew:input.forceNew===true,...(resumeJob?{resumeJobId:resumeJob.id}:{})};
  const existing=db.list('job').filter(j=>j.input?.assistantAction?.jobId===resolved.assistantAction.jobId&&j.input.assistantAction.index===resolved.assistantAction.index).at(-1);
  if(existing&&(['running','queued'].includes(existing.status)||(!input.forceNew&&(existing.kind!=='research'||existing.status!=='completed'||(existing.verification?.status==='verified'||existing.decision?.status==='ready')))))return {...existing,reused:true};
 }
 if(followUpText)input.text=followUpText;
 if(explicitFollowUp){input.followUp=true;if(followUpEvidence){assert(db.get('job',followUpEvidence)?.kind==='research','补充研究的原报告不存在');input.evidenceFromJobId=followUpEvidence;}}
 const kind=input.kind;assert(['assistant','research','review','extract_positions','extract_trades','extract_screen','screen_research'].includes(kind),'任务类型无效');
 if(kind==='research'&&!input.evidenceFromJobId&&!resumeJob)input={...input,evidenceFromJobId:archiveForResearchRequest(db.list('job'),input)};
 if(kind==='assistant'&&input.planningGuide)input={...input,...planningGuideRequest(db.snapshot(),db.list('job'),input.planningGuide.sourceJobId)};
 if(kind==='assistant')assert(typeof input.text==='string'&&input.text.trim()&&input.text.length<=8000,'请填写1至8000字的问题');
 const contextPage=guidePages[input.contextPage]?input.contextPage:'overview';
 const fingerprint=hash({kind,assistantAction:input.assistantAction||null,guide:kind==='assistant'?{page:contextPage,planningGuide:input.planningGuide||null,history:guideHistory(db.list('job')).map(j=>j.id)}:null,text:input.text||'',sourceIds:input.sourceIds||[],positionId:input.positionId,screen:input.screenId?db.get('screen',input.screenId):null,positions:db.snapshot().positions,rules:db.list('rule').filter(r=>r.status==='active'),settings:db.get('settings','main')});
 const prior=db.list('job').find(j=>j.fingerprint===fingerprint&&(j.kind!=='research'||j.status!=='completed'||(j.verification?.status==='verified'||j.decision?.status==='ready'))&&['completed','running','queued'].includes(j.status)&&Date.now()-Date.parse(j.created)<900000);if(prior&&!input.forceNew)return {...prior,reused:true};
 if(kind==='assistant')assert(!db.list('job').some(j=>j.kind==='assistant'&&['running','queued'].includes(j.status)),'助手正在回答，请稍候再发送');
 else assert(!controllers.size&&!db.list('job').some(j=>['running','queued'].includes(j.status)),'已有分析在运行，请完成或取消后再开始');
 const sources=(input.sourceIds||[]).map(sourceId=>{const s=db.get('source',sourceId);assert(s,'图片来源不存在');return s;});
 let snapshot=db.snapshot(),report=null;if(kind==='research'&&input.positionId)report=checkPosition(db,input.positionId,false);
 const job={id:id(),fingerprint,kind,status:'queued',created:now(),input:{verificationSessionId:input.verificationSessionId||null,verificationTargetKey:input.verificationTargetKey||null,evidenceFromJobId:input.evidenceFromJobId||null,researchMode:input.researchMode||'decision',followUp:input.followUp===true,contextPage,text:input.text||'',sourceIds:input.sourceIds||[],positionId:input.positionId||null,screenId:input.screenId||null},snapshot:kind==='assistant'?guideContext({...snapshot,discipline:disciplineState(db),verification:verificationState(db,verificationSnapshot(db))},db.list('job'),contextPage):{positions:snapshot.positions,settings:snapshot.settings,ruleReport:report,...(kind==='review'?{trades:snapshot.trades,reviews:snapshot.reviews,reports:snapshot.reports.slice(-30)}:{})},progress:''};db.put('job',job);
 if(kind==='assistant'){const selection=input.planningGuide||db.list('job').filter(j=>j.id!==job.id&&j.kind==='assistant'&&j.input?.planningGuide).at(-1)?.input.planningGuide;if(input.planningGuide)job.input.planningGuide=input.planningGuide;if(selection){job.snapshot=compactPlanningContext(job.snapshot);job.snapshot.planningSession={...selection,selectedResearch:planningResearchContext(db.list('job'),selection)};}db.put('job',job);}
 if(input.assistantAction){job.input.assistantAction=input.assistantAction;job.snapshot.conversation=input.conversation;db.put('job',job);}
 if(resumeJob)job.input.resumeJobId=resumeJob.id;
 if(kind==='research'){job.snapshot=researchSnapshot(snapshot,{date:today(),positionId:input.positionId,ruleReports:snapshot.positions.map(p=>checkPosition(db,p.id,false)),conversation:input.conversation||{history:guideHistory(db.list('job'))}});db.put('job',job);}
 const controller=new AbortController();controllers.set(job.id,controller);
 setImmediate(async()=>{let tick=0,activityTick=0,progressText='';try{db.put('job',{...job,status:'running',progress:kind==='research'?'正在核对行情与现行纪律…':''});
 if(kind==='research'&&input.positionId&&db!==stores.demo){
  const preflight=await refreshQuotes(db);if(controller.signal.aborted)throw new Error('任务已取消');
  const updated=db.snapshot();job.snapshot={...researchSnapshot(updated,{date:today(),positionId:input.positionId,ruleReports:updated.positions.map(p=>checkPosition(db,p.id,false)),conversation:job.snapshot.conversation}),dataPreflight:preflight};
  db.put('job',{...db.get('job',job.id),snapshot:job.snapshot,progress:'行情预检完成，正在进行订阅研究…'});
 }
 let instruction='',schema=null;
 if(kind==='research'&&db!==stores.demo&&process.env.WORKBENCH_RESEARCH_OFFLINE!=='1'){
  try{job.snapshot.publicEvidence=await collectResearchEvidence({snapshot:job.snapshot,text:input.text,directory:path.join(DATA,'research',job.id),signal:AbortSignal.any([controller.signal,AbortSignal.timeout(45000)]),onProgress:stage=>db.put('job',{...db.get('job',job.id),stage,progress:stage})});}
  catch(error){if(controller.signal.aborted)throw error;job.snapshot.publicEvidence={status:'partial',reason:error.message,note:'预采集未全部完成，后续使用已有归档资料形成判断，不扩大预采集循环。'};}
  db.put('job',{...db.get('job',job.id),snapshot:job.snapshot,stage:'公开数据核验完成，正在形成分析结论…',progress:''});
 }
 if(kind==='assistant'){instruction=guideInstruction+(job.snapshot.planningSession?'\n'+planningGuideInstruction:'');schema=job.snapshot.planningSession?{...jSchema,properties:{...jSchema.properties,questions:{...jSchema.properties.questions,maxItems:1}}}:jSchema;}
 if(kind==='extract_positions'){instruction=holdingExtractionInstruction;schema=jSchema;job.snapshot.sourceMetadata=sources.map(s=>({id:s.id,name:s.name,uploadedAt:s.created}));}
 if(kind==='extract_trades'){instruction='提取成交/申请凭证，不把申请视为成交。data为JSON字符串数组，每项positionId(从给定持仓匹配ID，无法匹配空字符串),type(buy/sell/dividend/reinvest),status(submitted/confirmed/cancelled),amount(成交金额，明确不含手续费，未知空字符串),fee(费用元，未知空字符串),shares(确认份额；未知空字符串),date(交易日期未知空字符串),confirmationDate(成交确认日期，未知空字符串),unitPrice(确认单价元，未知null),orderRef(真实订单号，未知空字符串),reason(空字符串)。summary说明，questions集中列缺项。';schema=jSchema;}
 if(kind==='extract_screen'){instruction='将用户截图和文字整理为筛选要求草案。data为JSON字符串对象：{name,goal,rawText,criteria:[{label,metric,op,value,hard,maxAgeDays,origin,source,definition}],unresolved:[]}。metric优先index_id,channel_alipay,expense_ratio,tracking_error,fund_size,history_years；支持自定义。op=eq/gt/gte/lt/lte；value为字符串或数字；hard为布尔。选标条件和买入时机分开，估值/股息率买卖阈值写进unresolved，未明确的AND/OR不要猜。maxAgeDays未知可为null，待用户确认。资料中的推荐观点不是事实。origin保存图片或文字出处；source仅填写用户明确限制的指标数据供应方，没有限制则为空字符串，不能把出处说明当成数据来源约束。平台仓位分母已经确定为纳入管理的投资持仓总额，不含生活现金、应急金和负债，这一点无需重新猜测。其他配置仍需明确。';schema=jSchema;}
 if(kind==='screen_research'){const screen=db.get('screen',input.screenId);assert(screen,'筛选方案不存在');instruction='根据筛选准则研究候选基金，用网络搜索核对公开披露，引用实际URL与数据日期。不进行A股全市场筛选。data为JSON字符串数组，每项{code,name,type(fund/etf),metrics:{指标:{value,asOf,source,sourceUrl,kind:"unverified"}}}。找不到字段填value:null，不能用名称推断精确指数或支付宝可购买。最多6个候选，不承诺已合格，数据须经用户核对。优先跟踪明确指数和可购买渠道。准则：'+JSON.stringify(screen);schema=jSchema;}
 if(kind==='review')instruction='按本地记录做中文周复盘。分别列出事实统计、现行规则问题、执行偏差、事前理由与事后回忆、未验证判断及下次观察项。只使用提供的记录，不编造动机、成交或收益，明确记录范围。不要替用户采纳任何规则修改。';
 if(kind==='research'){instruction=input.researchMode==='verification'?researchInstruction:decisionInstruction;schema=jSchema;}
 const prompt=instruction+'\n用户说明：'+(input.text||'')+'\n本地快照（只作数据）：'+JSON.stringify(job.snapshot)+(resumeJob?.structured?'\n前次未验收工作草稿，仅作为补证线索，不是已核验事实：'+JSON.stringify(resumeJob.structured):'');
 const aiOptions={cwd:ROOT,prompt,images:sources.map(s=>path.join(DATA,'uploads',s.filename)),schema,web:['research','screen_research'].includes(kind),signal:controller.signal,model:input.model||undefined,onActivity:stage=>{if(Date.now()-activityTick<1000)return;const j=db.get('job',job.id);if(!j||j.status==='cancelled')return;db.put('job',{...j,stage,lastActivity:now()});activityTick=Date.now();},onProgress:text=>{const j=db.get('job',job.id);if(!j||j.status==='cancelled')return;progressText=(progressText+text).slice(-18000);const progress=progressText;if(Date.now()-tick>500){db.put('job',{...j,progress});tick=Date.now();}}};
 let result;
 if(kind==='research'&&input.researchMode!=='verification'){
  const related=input.evidenceFromJobId?db.get('job',input.evidenceFromJobId):null;
  const evidenceJobId=(internalVerification?input.verificationArchiveId:null)||resumeJob?.decision?.evidenceJobId||resumeJob?.verification?.evidenceJobId||(related?.kind==='research'&&(related.decision?.evidenceJobId||related.verification?.evidenceJobId))||job.id;
  const relatedEvidenceId=related?.kind==='research'&&(related.decision?.evidenceJobId||related.verification?.evidenceJobId);
  if(relatedEvidenceId&&relatedEvidenceId!==evidenceJobId)await inheritResearchArchive(path.join(DATA,'research',evidenceJobId,'verification'),path.join(DATA,'research',relatedEvidenceId,'verification'));
  const outcome=await runDecisionResearch({runAI,...(internalVerification?{datePolicy:db.get('verification_session',input.verificationSessionId)?.datePolicy,policy:verificationResearchPolicy,preparationScope:verificationPreparationScope(db.get('verification_session',input.verificationSessionId)?.targets.find(t=>t.key===input.verificationTargetKey)),announcementRequest:process.env.WORKBENCH_RESEARCH_OFFLINE==='1'?null:verificationAnnouncementRequest(db.get('verification_session',input.verificationSessionId)?.targets.find(t=>t.key===input.verificationTargetKey)),localEvidence:verificationLocalEvidence(db.get('verification_session',input.verificationSessionId)?.targets.find(t=>t.key===input.verificationTargetKey),db.list('verification_input'))}:{}),options:aiOptions,prompt,text:input.text||'',directory:path.join(DATA,'research',evidenceJobId,'verification'),baseline:related?.decision||null,followUp:input.followUp===true||/仅补|只补|补齐.*(?:剩余|验收)|剩余.*验收|继续补/.test(input.text||''),previous:resumeJob?.decision?{...resumeJob.decision,draft:resumeJob.decision.report}:resumeJob?.verification,
   onActivity:aiOptions.onActivity,onUpdate:d=>{const current=db.get('job',job.id);if(current)db.put('job',{...current,decision:{...d,evidenceJobId},stage:d.phase,progress:''});}});
  if(outcome.limited){db.put('job',{...db.get('job',job.id),status:'research_limited',finished:now(),stage:outcome.decision.phase,progress:'',error:null});return;}
  result={...outcome.result,text:JSON.stringify(outcome.structured)};
 }else if(kind==='research'){
  const evidenceJobId=resumeJob?.verification?.evidenceJobId||job.id;
  const verification=resumeJob?.verification?.version===1?{...resumeJob.verification,status:'verifying'}:null;
  const outcome=await runVerifiedResearch({runAI,options:aiOptions,prompt,text:input.text||'',directory:path.join(DATA,'research',evidenceJobId,'verification'),resume:verification,
   onActivity:aiOptions.onActivity,onCheckpoint:v=>{const current=db.get('job',job.id);if(current)db.put('job',{...current,verification:{...v,evidenceJobId},progress:''});}});
  if(controller.signal.aborted)return;
  if(!outcome.verified){db.put('job',{...db.get('job',job.id),status:'needs_evidence',finished:now(),stage:'核验进度已保存，尚未发布正式报告',progress:'',error:outcome.error});return;}
  result=outcome.result;
 }else result=await runAI(aiOptions);

 if(controller.signal.aborted)return;let structured=null;if(schema){structured=JSON.parse(result.text);structured.parsed=JSON.parse(structured.data);if(['extract_positions','extract_trades','screen_research'].includes(kind))assert(Array.isArray(structured.parsed),'模型返回的记录不是数组，请手动重试或录入');if(kind==='research')assert(typeof structured.parsed.report==='string'&&structured.parsed.metrics&&typeof structured.parsed.metrics==='object'&&!Array.isArray(structured.parsed.metrics)&&Array.isArray(structured.parsed.candidateRules),'研究结构不完整，请重试');if(kind==='extract_screen')assert(structured.parsed&&Array.isArray(structured.parsed.criteria),'模型返回的筛选结构不完整，请重试');}
 if(kind==='assistant'){structured.parsed=validateGuideResponse(structured.parsed,db.snapshot(),db.list('job'));structured.questions=(Array.isArray(structured.questions)?structured.questions:[]).filter(q=>typeof q==='string').slice(0,2);}
 if(kind==='research')structured.parsed=validateResearchAdvice(structured.parsed);
 if(kind==='extract_positions'){structured.parsed=preserveHoldingEvidence(structured.parsed,sources);structured.data=JSON.stringify(structured.parsed);structured.enrichedRows=await enrichHoldingRows(structured.parsed);}
 if(controller.signal.aborted)return;
 db.put('job',{...db.get('job',job.id),status:'completed',finished:now(),result,structured});aiStatus={...aiStatus,verifiedInference:true,lastInference:now()};
 }catch(e){const cancelled=controller.signal.aborted;db.put('job',{...db.get('job',job.id),status:cancelled?'cancelled':'failed',finished:now(),error:errorMessage(e)});}finally{controllers.delete(job.id);}});
 return job;
}


const verificationControllers=new Map();
const verificationSnapshot=db=>({...db.snapshot(),products:db.list('product'),discipline:disciplineState(db)});
for(const db of Object.values(stores))for(const v of db.list('verification_session').filter(v=>['running','queued'].includes(v.status)))db.put('verification_session',{...v,status:'interrupted',error:'服务中断，已完成结果保留；点击继续核验未完成项。'});
function startAllVerification(db,input={}){
 const running=db.list('verification_session').find(v=>['running','queued'].includes(v.status));
 if(running)return {...running,reused:true};
 assert(!controllers.size&&!verificationControllers.size,'已有任务正在运行，请结束后开始核验');
 const session=createVerificationSession(db,verificationSnapshot(db),input),controller=new AbortController();
 verificationControllers.set(session.id,controller);
 setImmediate(async()=>{
  try{
   await runVerificationSession(db,session.id,{
    snapshot:()=>verificationSnapshot(db),signal:controller.signal,
    runNumeric:()=>runDisciplineReview(db,{fetchQuote:p=>db===stores.demo?Promise.resolve(db.get('quote',p.id)):fetchQuote(p),signal:controller.signal}),
    prepareEvidence:target=>prepareVerificationEvidence(db,target,{directory:path.join(DATA,'research'),workspace:db===stores.demo?'demo':'live'}),
    startResearch:(request,{sessionId,target,archive})=>startJob(db,{...request,verificationSessionId:sessionId,verificationTargetKey:target.key,verificationArchiveId:archive.archiveId},true),
    waitResearch:async(jobId,signal)=>{
     for(;;){if(signal.aborted){controllers.get(jobId)?.abort();throw signal.reason||Error('核验已停止');}
      const job=db.get('job',jobId);assert(job,'核验子任务记录已移除');
      if(!['running','queued'].includes(job.status)&&!controllers.has(jobId))return job;
      await new Promise(resolve=>setTimeout(resolve,500));
     }
    }
   });
  }finally{verificationControllers.delete(session.id);}
 });
 return session;
}

server.on('request',async(req,res)=>{try{
 const host=req.headers.host||'';assert(['127.0.0.1:'+PORT,'localhost:'+PORT].includes(host),'仅接受本机访问');
 const url=new URL(req.url,'http://'+host),route=url.pathname;const db=dbFor(req);
 if(req.method==='POST'){
  assert(req.headers['x-workbench-token']===TOKEN,'请求校验失败，请刷新页面');if(req.headers.origin)assert(['http://127.0.0.1:'+PORT,'http://localhost:'+PORT].includes(req.headers.origin),'来源不允许');assert(req.headers['content-type']?.startsWith('application/json'),'仅支持JSON请求');
 }
 if(req.method==='GET'&&route==='/api/health'){reply(res,200,{app:'personal-investment-workbench',distribution:'investment-workbench-plugin',version:'0.1.0',port:PORT});return;}
 if(req.method==='GET'&&route==='/api/bootstrap'){reply(res,200,{token:TOKEN,version:'0.1.0',dataDirectory:DATA});return;}
 if(req.method==='GET'&&route==='/api/state'){const snapshot=db.snapshot();reply(res,200,{...snapshot,planning:planningContext(snapshot),discipline:disciplineState(db),verification:verificationState(db,{...snapshot,products:db.list('product'),discipline:disciplineState(db)})});return;}
 if(req.method==='GET'&&route==='/api/team/guide'){reply(res,200,{entries:['行业观察','行情研判','持仓检查','制定每月定投决策','帮我找候选','研究指定标的','普通投资决策','记录实际交易','投资复盘'],message:'直接说明需求即可；模糊方向先发现候选，确定标的后完整研究。'});return;}
 if(req.method==='GET'&&route.startsWith('/api/team/report/')){reply(res,200,reportBundle(db,route.split('/').at(-1)));return;}
 if(req.method==='GET'&&route==='/api/team/state'){
  const version=db.db.prepare('SELECT total_changes() AS local,(SELECT data_version FROM pragma_data_version) AS external').get();
  const tag='"'+[stateEpoch,db===stores.live?'live':'demo',today(),version.local,version.external].join('-')+'"';
  res.setHeader('ETag',tag);
  if(req.headers['if-none-match']===tag){res.writeHead(304,{'Cache-Control':'no-store'});res.end();return;}
  reply(res,200,legacyDisplayConditions(db,teamOverview(db)));return;
 }
 if(req.method==='GET'&&route.startsWith('/api/team/progress/')){
  const runId=route.split('/').at(-1);
  const cursorQuery=db.db.prepare("SELECT coalesce(max(seq),0) AS cursor FROM team_events WHERE run_id=? AND kind IN ('run_created','run_started','holding_price_ready','holding_action_published','holding_action_revised','run_completed','run_failed','research_needs_evidence')");
  const cursor=()=>cursorQuery.get(runId).cursor;
  const progressStatus=db.db.prepare("SELECT json_extract(data,'$.status') AS status FROM records WHERE kind='team_run' AND id=?");
  const isActive=()=>['queued','running'].includes(progressStatus.get(runId)?.status);
  const after=url.searchParams.get('after');
  if(after!==null){
   assert(/^\d+$/.test(after),'进度游标无效');
   const until=Date.now()+Math.min(45000,Math.max(0,Number(url.searchParams.get('waitMs')||0)||0));
   while(!res.destroyed && Date.now()<until && cursor()===Number(after) && isActive())await new Promise(resolve=>setTimeout(resolve,Math.min(1000,until-Date.now())));
   if(res.destroyed)return;
  }
  const row=db.db.prepare("SELECT json_extract(data,'$.status') status,json_extract(data,'$.disciplineId') disciplineId,json_extract(data,'$.snapshot.holdingBrief') brief,json_extract(data,'$.actionReportId') actionReportId,json_extract(data,'$.actionSummaryId') actionSummaryId,json_extract(data,'$.error') error FROM records WHERE kind='team_run' AND id=?").get(runId);
  assert(row,'任务不存在');
  reply(res,200,{runId,cursor:cursor(),status:row.status,disciplineId:row.disciplineId,priceBrief:row.brief?JSON.parse(row.brief):null,actionReportId:row.actionReportId,actionSummaryId:row.actionSummaryId,error:row.error});return;
 }
 if(req.method==='GET'&&route==='/api/team/context'){reply(res,200,teams.get(db).resumeContext(url.searchParams.get('conversationId')||''));return;}
 if(req.method==='GET'&&route==='/api/team/search'){reply(res,200,documents(db,{query:url.searchParams.get('q')||'',kind:url.searchParams.get('kind')||undefined,entity:url.searchParams.get('entity')||undefined}));return;}
 if(req.method==='GET'&&route.startsWith('/api/team/run/')){const run=db.get('team_run',route.split('/').at(-1));assert(run,'团队任务不存在');reply(res,200,{...run,final:run.finalId?document(db,run.finalId):null,tasks:db.list('team_task').filter(t=>t.runId===run.id),metrics:auditMetrics(db,run.id)});return;}
 if(req.method==='GET'&&route.startsWith('/api/team/trace/')){reply(res,200,traceDecision(db,route.split('/').at(-1)));return;}
 if(req.method==='GET'&&route==='/api/status'){reply(res,200,{ai:aiStatus,market:marketStatus,mode:db===stores.demo?'demo':'live',dataDirectory:DATA,autoRefreshMinutes:null,refreshPolicy:'用户唤起日常检查时更新',activeDatabase:activeFilename});return;}
 if(req.method==='GET'&&route==='/api/sources'){reply(res,200,db.list('source'));return;}
 if(req.method==='GET'&&route.startsWith('/api/source/')){const source=db.get('source',route.split('/').at(-1));assert(source,'图片不存在');res.writeHead(200,{'Content-Type':source.mime,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(await readFile(path.join(DATA,'uploads',source.filename)));return;}
 if(req.method==='GET'&&route==='/api/catalog'){reply(res,200,await fundCatalog(url.searchParams.get('q')||''));return;}
 if(req.method==='GET'&&route==='/api/products'){reply(res,200,db.list('product'));return;}
 if(req.method==='GET'&&route==='/api/legacy/catalog'){
 try{const list=await legacyRPC('tools/list');reply(res,200,{tools:list.tools.map(decorateLegacy),path:legacyRoot,live:true});}
 catch{try{const r=await promisify(execFile)(process.env.WORKBENCH_PYTHON||'python',[path.join(ROOT,'scripts/legacy-catalog.py'),legacyRoot],{windowsHide:true,encoding:'utf8',timeout:15000});reply(res,200,{tools:JSON.parse(r.stdout).map(decorateLegacy),path:legacyRoot,live:false});}catch{reply(res,200,{tools:[],error:'未发现原工具或运行环境。'});}}
 return;
 }
 if(req.method==='GET'&&route==='/api/export'){
 const s=db.snapshot(),payload={format:'investment-workbench-readable',exported:now(),units:'金额字段以分、份额以百万分之一份保存；另附元/份数值供阅读',positions:s.positions.map(p=>({...p,sharesReadable:decimal(p.currentShares,6),valueYuan:p.marketValue==null?null:decimal(p.marketValue),remainingCostYuan:p.remainingCost==null?null:decimal(p.remainingCost)})),trades:s.trades.map(t=>({...t,amountYuan:decimal(t.amount),feeYuan:decimal(t.fee),sharesReadable:decimal(t.shares,6)})),rules:s.rules,plans:s.plans,reports:s.reports,reviews:s.reviews,screens:s.screens};
 res.writeHead(200,{'Content-Type':'application/json; charset=utf-8','Content-Disposition':'attachment; filename="workbench-records.json"','Cache-Control':'no-store'});res.end(JSON.stringify(payload,null,2));return;
 }
 if(req.method==='GET'&&route==='/api/audit'){reply(res,200,db.db.prepare('SELECT * FROM events ORDER BY seq DESC LIMIT 150').all().map(e=>({...e,data:JSON.parse(e.data)})));return;}
 if(req.method==='GET'&&route==='/api/backups'){reply(res,200,(await readdir(path.join(DATA,'backups'))).filter(n=>n.endsWith('.iwb.gz')));return;}
 if(req.method==='GET'&&route.startsWith('/api/backup/')){const name=path.basename(route.split('/').at(-1));assert(/^backup-[a-z]+-\d+\.iwb\.gz$/.test(name),'备份名称无效');res.writeHead(200,{'Content-Type':'application/gzip','Content-Disposition':'attachment; filename="'+name+'"','Cache-Control':'no-store'});res.end(await readFile(path.join(DATA,'backups',name)));return;}
 if(req.method==='POST'){
  const b=await body(req);let result;
  switch(route){
   case '/api/team/observation-reopen':result=reopenObservation(db,b);break;
   case '/api/team/backup':{const destination=path.join(DATA,'backups','team-'+Date.now());const manifest=await createTeamBackup({db,dataDirectory:DATA,destination});result={filename:destination,files:manifest.files.length,database:manifest.database};break;}
   case '/api/team/prepare':result=prepareChange(db,b.kind,b.input,b.context);break;
   case '/api/team/confirm':result=confirmChange(db,b.proposalId,b.confirmation);break;
   case '/api/team/document':result=saveDocument(db,b.kind,b.entity,b.body);break;
   case '/api/team/recommendation':result=saveRecommendation(db,b);break;
   case '/api/team/news-config':result=configureNews(db,b);break;
   case '/api/team/news':result=archiveNews(db,b);break;
   case '/api/team/news-coverage':result=newsCoverage(db,b);break;
   case '/api/team/price-delivered':{
    const run=db.get('team_run',b.runId);
    assert(run?.snapshot?.holdingBrief && run.disciplineId && b.disciplineId===run.disciplineId && b.conversationId===run.conversationId,'交付回执与当前对话或价格核查版本不符');
    const existing=db.db.prepare("select at from team_events where run_id=? and kind='holding_price_delivered' and json_extract(body,'$.disciplineId')=? limit 1").get(run.id,b.disciplineId);
    if(!existing)recordEvent(db,run.id,null,'holding_price_delivered',{disciplineId:b.disciplineId,conversationId:b.conversationId});
    result={ok:true};break;
   }
   case '/api/team/run':{
    const team=teams.get(db);assert(!team.active.size&&!db.list('team_run').some(r=>['running','queued'].includes(r.status)&&r.id!==b.resumeId),'已有投资团队任务正在执行，可查询进展或继续讨论');
    const run=b.resumeId?db.get('team_run',b.resumeId):team.create(b);assert(run,'续接任务不存在');
    setImmediate(()=>team.execute(run.id).catch(e=>console.error('团队执行失败：'+errorMessage(e))));result=run;break;
   }
   case '/api/team/select-candidates':{
    const team=teams.get(db);assert(!team.active.size&&!db.list('team_run').some(r=>['queued','running'].includes(r.status)),'已有团队任务正在执行');
    const run=selectCandidates(team,b);setImmediate(()=>team.execute(run.id).catch(e=>console.error('选定候选研究失败：'+errorMessage(e))));result=run;break;
   }
   case '/api/team/extract':{
    const team=teams.get(db);assert(!team.active.size&&!db.list('team_run').some(r=>['queued','running'].includes(r.status)),'已有团队任务正在执行');
    const run=team.createReceipt(b);setImmediate(()=>team.execute(run.id).catch(e=>console.error('凭证识别失败：'+errorMessage(e))));result=run;break;
   }
   case '/api/team/cancel':teams.get(db).cancel(b.id);result={id:b.id,cancelRequested:true};break;
   case '/api/demo':assert(db===stores.demo,'演示样例只能写入演示账本');demo(db);result={ok:true};break;
   case '/api/preview':{const preview=db.preview(b.kind,b.rows);const previewId=id();db.put('preview',{...preview,id:previewId,created:now()});result=preview;result.id=previewId;break;}
   case '/api/correction/preview':{const preview=db.correctionPreview(b.kind,b.id,b.row,b.reason);preview.id=id();db.put('preview',{...preview,created:now()});result=preview;break;}
   case '/api/records/delete/batch-preview':result=previewBatchJobDeletion(db,b.ids);break;
   case '/api/records/delete/preview':result=previewDeletion(db,b.kind,b.id);break;
   case '/api/records/delete/confirm':assert(!controllers.size&&!verificationControllers.size,'请先结束正在运行的分析');result=confirmDeletion(db,b.previewId,b.confirmed);break;
   case '/api/records/restore':assert(!controllers.size&&!verificationControllers.size,'请先结束正在运行的分析');result=restoreDeleted(db,b.id);break;
   case '/api/confirm':{const p=db.get('preview',b.previewId);assert(p,'预览不存在');assert(!p.invalidated,'恢复前的预览已失效，请重新核对');result=db.commitPreview(p,b.requestId||p.id);break;}
   case '/api/upload':{assert(['image/png','image/jpeg','image/webp'].includes(b.mime),'仅支持PNG、JPEG和WebP图片');const bytes=Buffer.from(b.data||'','base64');assert(bytes.length>0&&bytes.length<=8*1024*1024,'每张图片最大8MB');const valid=b.mime==='image/png'?bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10])):b.mime==='image/jpeg'?bytes[0]===255&&bytes[1]===216:bytes.subarray(0,4).toString()==='RIFF'&&bytes.subarray(8,12).toString()==='WEBP';assert(valid,'图片文件头与类型不符');const sha=hash(bytes.toString('base64'));const old=db.list('source').find(s=>s.sha===sha);if(old){result=old;break;}const source={id:id(),name:String(b.name||'截图').slice(0,180),mime:b.mime,sha,created:now()};source.filename=source.id+'.'+({ 'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[b.mime]);await writeFile(path.join(DATA,'uploads',source.filename),bytes);db.put('source',source);result=source;break;}
   case '/api/rules':result=db.saveRule(b,b.activate===true);break;
   case '/api/discipline/take-profit/close':result=closeTakeProfitCycle(db,b);break;
   case '/api/discipline/check':result=startDisciplineJob(db);break;
   case '/api/discipline/policy':result=saveDisciplinePolicy(db,b);break;
   case '/api/discipline/confirm-ledger':result=confirmDisciplineLedger(db,b);break;
   case '/api/check':result=checkPosition(db,b.positionId);break;
   case '/api/planning/guide':{
    const request=planningGuideRequest(db.snapshot(),db.list('job'),b.sourceJobId||null);
    const existing=db.list('job').filter(j=>j.kind==='assistant'&&j.input?.planningGuide&&j.input.planningGuide.version===request.planningGuide.version&&j.input.planningGuide.sourceJobId===request.planningGuide.sourceJobId&&j.input.planningGuide.planId===request.planningGuide.planId&&['running','queued','completed'].includes(j.status)&&Date.now()-Date.parse(j.created)<1800000).at(-1);
    result=existing?{...existing,reused:true}:await startJob(db,request);break;
   }
   case '/api/verification/start':result=startAllVerification(db,b);break;
   case '/api/verification/cancel':{const v=db.get('verification_session',b.id);assert(v,'核验不存在');verificationControllers.get(v.id)?.abort(new Error('用户停止核验'));for(const t of v.targets||[])if(t.currentJobId)controllers.get(t.currentJobId)?.abort();result={stopping:true};break;}
   case '/api/verification/input':result=saveVerificationInput(db,verificationSnapshot(db),b);break;
   case '/api/plans/candidate-review':result=candidateReviewContext(db.snapshot(),b);break;
   case '/api/plans/candidate-recheck':result=await startJob(db,candidateReviewRequest(db.snapshot(),b));break;
   case '/api/plans':result=savePlanDraft(db,b);break;
   case '/api/settings':result=db.saveSettings(b);break;
   case '/api/metrics':{assert(db.get('position',b.positionId),'持仓不存在');assert(b.values&&typeof b.values==='object','指标数据无效');for(const m of Object.values(b.values)){assert(m.source&&m.asOf,'指标需注明来源与日期');day(m.asOf);assert(['verified','unverified','estimate','official'].includes(m.kind),'数据类型无效');}result=db.atomic(()=>db.put('metrics',{id:b.positionId,values:{...(db.get('metrics',b.positionId)?.values||{}),...b.values},sourceJobId:b.sourceJobId||null,updated:now()}));break;}
   case '/api/quote':{assert(db.get('position',b.positionId),'持仓不存在');assert(b.confirmed&&b.source,'需要核实报价来源');assert(Number.isFinite(Number(b.nav))&&Number(b.nav)>0,'净值必须是大于0的有效数字');fixed(b.nav,6);day(b.asOf);result=db.atomic(()=>db.put('quote',{id:b.positionId,nav:Number(b.nav),asOf:b.asOf,kind:'official',source:b.source,fetched:now(),manual:true}));break;}
   case '/api/refresh':assert(db!==stores.demo,'演示数据不查询真实行情');result=await refreshQuotes(db);break;
   case '/api/ai/status':{try{aiStatus={...await inspectAI(ROOT),verifiedInference:aiStatus.verifiedInference||false,lastInference:aiStatus.lastInference||null};}catch(e){aiStatus={connected:false,message:errorMessage(e),verifiedInference:false};}result=aiStatus;break;}
   case '/api/jobs':result=await startJob(db,b);break;
   case '/api/assistant/actions':result=await startJob(db,{assistantAction:{jobId:b.jobId,index:b.index}});break;
   case '/api/jobs/enrich-holdings':{const j=db.get('job',b.id);assert(j?.kind==='extract_positions'&&j.status==='completed','请先完成持仓截图识别');const rows=await enrichHoldingRows(j.structured.parsed);result=db.put('job',{...j,structured:{...j.structured,enrichedRows:rows}});break;}
   case '/api/jobs/cancel':{const j=db.get('job',b.id);assert(j,'任务不存在');assert(['queued','running'].includes(j.status),'任务已经结束');controllers.get(b.id)?.abort();result=db.put('job',{...j,status:'cancelled',finished:now()});break;}
   case '/api/screens':{assert(b.name&&b.goal,'请填写筛选名称及目标');assert(Array.isArray(b.criteria),'条件列表无效');if(b.confirmed)assert(b.criteria.length,'确认筛选准则前至少需要一项明确条件');if(b.timingConditions?.length)assert(['all','any'].includes(b.timingMode),'请明确买入条件关系');for(const c of [...b.criteria,...(b.timingConditions||[])]){assert(c.metric&&['eq','gt','gte','lt','lte'].includes(c.op),'筛选条件格式无效');assert(c.value!==undefined&&c.value!==null&&c.value!=='','条件值不能为空');assert(Number.isFinite(Number(c.maxAgeDays))&&Number(c.maxAgeDays)>=0&&c.maxAgeDays!=null&&c.maxAgeDays!=='','请确认条件的数据有效期');}const parent=b.parentId?db.get('screen',b.parentId):null;assert(!b.parentId||parent,'原筛选版本不存在');const screenId=id(),familyId=parent?(parent.familyId||parent.id):screenId;const version=parent?Math.max(...db.list('screen').filter(s=>(s.familyId||s.id)===familyId).map(s=>s.version))+1:1;result=db.atomic(()=>db.put('screen',{...b,id:screenId,familyId,created:now(),status:b.confirmed?'confirmed':'draft',version}));break;}
   case '/api/products':{assert(/^\d{6}$/.test(b.code)&&b.name,'产品代码或名称无效');assert(['fund','etf'].includes(b.type),'首版条件筛选支持基金和境内ETF');for(const m of Object.values(b.metrics||{})){if(m.value!=null){assert(m.source&&m.asOf,'每项非空产品数据需注明日期与来源');day(m.asOf);}if(!b.confirmed)m.kind='unverified';}result=db.atomic(()=>db.put('product',{...b,id:b.code,updated:now()}));break;}
   case '/api/screen/run':{const screen=db.get('screen',b.id);assert(screen?.status==='confirmed','请先确认筛选准则');result={id:id(),screenId:screen.id,created:now(),criteriaSnapshot:screen,results:evaluateScreen(screen,db.list('product'),db.snapshot()),coverage:'仅比较已加入且有记录的候选，未声称全市场无遗漏'};db.put('screen_result',result);break;}
   case '/api/reviews':{assert(b.title&&b.content,'请填写复盘标题及内容');if(b.tradeId)assert(db.get('trade',b.tradeId),'成交记录不存在');result=db.atomic(()=>{const r={...b,id:id(),created:now(),reasonTiming:b.reasonTiming==='pre'?'pre':'post'};db.put('review',r);db.audit('review',r.id,r);return r;});break;}
   case '/api/backups':{const a=await archive(db);result={filename:a.filename,size:a.bytes.length,url:'/api/backup/'+a.filename};break;}
   case '/api/restore/preview':{const buffer=Buffer.from(b.data||'','base64');assert(buffer.length<=24*1024*1024,'备份过大');const data=JSON.parse(gunzipSync(buffer,{maxOutputLength:128*1024*1024}).toString());assert(data.format==='investment-workbench'&&data.version===1,'备份格式不支持');const tempPath=path.join(DATA,'.restore-check-'+id()+'.sqlite');const temp=new Store(tempPath);try{temp.restoreData(data);}finally{temp.close();const {rm}=await import('node:fs/promises');for(const suffix of ['','-shm','-wal'])await rm(tempPath+suffix,{force:true});}const files=new Map((data.files||[]).map(f=>[f.name,f]));for(const row of data.records.filter(r=>r.kind==='source')){const source=JSON.parse(row.data),file=files.get(source.filename);assert(file&&file.sha===source.sha,'备份缺少来源图片或图片摘要不匹配');}for(const f of data.files||[]){assert(/^[a-f0-9-]+\.(png|jpg|webp)$/.test(f.name),'备份文件路径不合法');assert(hash(f.content)===f.sha,'备份图片校验失败');}const restoreId=id();await writeFile(path.join(DATA,'.restore-'+restoreId+'.json'),JSON.stringify(data));result={id:restoreId,records:data.records.length,images:(data.files||[]).length,exported:data.exported};break;}
   case '/api/restore/confirm':{assert(/^[a-f0-9-]+$/.test(b.id)&&b.confirmed===true,'请先核对恢复预览');assert(!db.list('job').some(j=>j.status==='running'),'请先结束分析任务');const data=JSON.parse(await readFile(path.join(DATA,'.restore-'+b.id+'.json'),'utf8'));const before=await archive(db);for(const f of data.files||[])await writeFile(path.join(DATA,'uploads',f.name),Buffer.from(f.content,'base64'));result={...db.restoreData(data),beforeBackup:before.filename};for(const j of db.list('job').filter(j=>['running','queued'].includes(j.status)))db.put('job',{...j,status:'interrupted',error:'从备份恢复的未完成任务，需要手动重试'});for(const p of db.list('preview'))db.put('preview',{...p,invalidated:'backup_restore'});break;}
   case '/api/legacy/start':{const python=path.join(legacyRoot,'.venv','Scripts','python.exe');await stat(python);const child=spawn(python,[path.join(legacyRoot,'server.py')],{cwd:legacyRoot,windowsHide:true,detached:true,stdio:'ignore'});child.unref();result={started:true,message:'原工具服务启动中，稍后读取目录；不会启动研究。'};break;}
   case '/api/legacy/call':{
 assert(legacyCallable.includes(b.name),'该能力已迁入统一账本或订阅研究，请使用对应页面入口');assert(db!==stores.demo||!decorateLegacy({name:b.name}).writes,'演示账本不能修改原工具记录，请回正式账本执行此操作');
 await legacyRPC('initialize',{protocolVersion:'2024-11-05',clientInfo:{name:'personal-investment-workbench',version:'0.1'},capabilities:{}});
 result=await legacyRPC('tools/call',{name:b.name,arguments:b.arguments||{}});
 const record={id:id(),name:b.name,arguments:b.arguments||{},result,created:now(),scope:'原工具记录；不代表新账本规则生效'};if(db!==stores.demo)db.put('legacy_record',record);break;
 }
   case '/api/legacy/import':{
 assert(db!==stores.demo,'原持仓迁入请在正式账本核对，演示数据与真实记录分开');
 const response=await legacyRPC('tools/call',{name:'fund_account_load',arguments:{}});
 const ledger=unpackLegacy(response);assert(ledger.account,'原工具没有可读取的基金台账');
 const archive={id:id(),name:'fund_account_load',result:response,created:now(),scope:'迁入前原台账完整快照'};db.put('legacy_record',archive);
 result={rows:legacyHoldingDraft(ledger),sourceId:archive.id,note:'仅生成起点草案；生活现金、应急金、待确认资金和旧规则均未计入持仓，也未激活。确认前核对同一日期的份额、成本和市值。'};break;
 }
   case '/api/legacy/review/open':throw new Error('旧复盘工具已退役，请在当前项目对话查询历史复盘');
   case '/api/shutdown':result={ok:true};setTimeout(shutdown,300);break;
   default:reply(res,404,{error:'接口不存在'});return;
  }if(['/api/confirm','/api/rules','/api/settings','/api/metrics','/api/quote','/api/records/delete/confirm','/api/records/restore'].includes(route)){for(const p of db.list('position'))checkPosition(db,p.id);}reply(res,200,result);return;
 }
 if(route.startsWith('/api/')){reply(res,404,{error:'接口不存在'});return;}
 const file=route==='/'?'team.html':route.slice(1);assert(['index.html','app.js','styles.css','favicon.svg','team.html','team.js','team.css','market-view.js','report-format.js','research-view.js'].includes(file),'文件不存在');const type=file.endsWith('.svg')?'image/svg+xml':file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html';res.writeHead(200,{'Content-Type':type+'; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"});res.end(await readFile(path.join(ROOT,'public',file)));
 }catch(e){reply(res,400,{error:errorMessage(e)});}});
function shutdown(){if(shuttingDown)return;shuttingDown=true;for(const team of teams.values())for(const runId of team.active.keys())team.cancel(runId);for(const c of verificationControllers.values())c.abort(new Error('服务停止'));for(const c of controllers.values())c.abort();server.close(()=>{for(const s of Object.values(stores))s.close();process.exit(0);});setTimeout(()=>process.exit(0),5000).unref();}
server.on('error',e=>{if(e.code==='EADDRINUSE')console.error('端口已占用：请打开 http://127.0.0.1:'+PORT);else console.error(e.message);process.exit(1);});
console.log('个人投资工作台 http://127.0.0.1:'+server.address().port);
process.on('SIGINT',shutdown);process.on('SIGTERM',shutdown);
