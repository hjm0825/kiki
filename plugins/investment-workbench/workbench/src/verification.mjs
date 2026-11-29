import {verificationDatePolicy,verificationDateInstruction,verificationFreshnessGaps} from './verification-dates.mjs';

import {assert,id,now,hash,today} from './core.mjs';
export const verificationResearchPolicy={version:2,collectionMs:540000,totalMs:720000,maxModelCalls:4,maxSearchCalls:48,maxNewFetches:80,maxPhaseFetches:40,noProgressSearches:4};
export function verificationTargets(s){
 const plan=s.plans?.at(-1),targets=[],seen=new Set();
 for(const p of s.positions||[]){
  seen.add(p.code);
  targets.push({key:'position:'+p.id,code:p.code,name:p.name,positionId:p.id,account:p.account||'',type:'holding',
   requirements:{planLine:plan?.lines?.find(l=>l.positionId===p.id)||null,planReason:plan?.reason||'',schedule:{monthlyBudget:plan?.monthlyBudget,investmentDay:plan?.investmentDay,units:'金额为分'},horizon:plan?.horizon||s.settings?.horizon||'',rules:(s.rules||[]).filter(r=>r.positionId===p.id&&r.status==='active'),policy:s.discipline?.policy||null}});
 }
 for(const l of plan?.lines||[]){
  if(l.positionId||!/^\d{6}$/.test(l.code)||seen.has(l.code))continue;
  seen.add(l.code);targets.push({key:'candidate:'+l.code,code:l.code,name:l.name,positionId:null,type:'candidate',requirements:{planLine:l,planReason:plan.reason||'',schedule:{monthlyBudget:plan.monthlyBudget,investmentDay:plan.investmentDay,units:'金额为分'},horizon:plan.horizon||''}});
 }
 for(const p of s.products||[]){
  if(!/^\d{6}$/.test(p.code)||seen.has(p.code))continue;
  seen.add(p.code);targets.push({key:'candidate:'+p.code,code:p.code,name:p.name,positionId:null,type:'candidate',requirements:{candidate:p,screens:(s.screens||[]).filter(x=>x.status==='confirmed')}});
 }
 return targets;
}
const verificationContext=s=>({targets:verificationTargets(s),positions:(s.positions||[]).map(p=>[p.id,p.asOf,p.shares,p.currentShares,p.value]),trades:s.trades||[]});
export const verificationSignature=s=>hash({datePolicy:verificationDatePolicy,...verificationContext(s)});
export function createVerificationSession(db,s,{keys=null}={}){
 const targets=verificationTargets(s);assert(targets.length,'尚无可核验的持仓或候选');
 assert(keys==null||Array.isArray(keys)&&keys.length&&keys.every(k=>targets.some(t=>t.key===k)),'请选择当前持仓或候选');
 const selected=keys?targets.filter(t=>keys.includes(t.key)):targets;assert(selected.length<=30,'一次最多核验30个标的');
 const session={id:id(),created:now(),datePolicy:{...verificationDatePolicy,requestedAsOf:today()},status:'queued',signature:verificationSignature(s),planId:s.plans?.at(-1)?.id||null,
  targets:selected.map(t=>({...t,status:'queued',attempts:0,jobIds:[],checks:[],gaps:[],facts:[]})),qualifiedForTrading:false};
 db.put('verification_session',session);return session;
}
export function verificationAnnouncementRequest(target,end=today()){
 const manager=/易方达/.test(target?.name||'')?'efunds':/嘉实/.test(target?.name||'')?'jsfund':'auto';
 if(!/^\d{6}$/.test(target?.code||''))return null;
 const start=new Date(Date.parse(end)-60*86400000).toISOString().slice(0,10);
 return {manager,code:target.code,start,end};
}
export function verificationPreparationScope(target){
 const criteria=String(target?.requirements?.planLine?.entryConditions||'');
 return {valuation:/估值|PE|PB/i.test(criteria),paid:/支付日|实付/.test(criteria)};
}
export function verificationLocalEvidence(target,inputs=[]){
 if(!target?.requirements)return [];
 return [{id:'saved_'+hash(target.requirements).slice(0,24),targetKey:target.key,label:'本地已保存的计划与核查设置',scope:'只证明保存内容；不是公开市场证据，也不证明当前买入条件或触发条件成立',value:target.requirements},
 ...inputs.filter(e=>e.targetKey===target.key&&e.code===target.code).map(e=>({id:e.id,targetKey:target.key,label:'用户已确认的本人账户信息',scope:'用户于'+e.asOf+'核对后提供；仅覆盖明确确认的字段和日期，不属于公开市场证据，不自动延长到其他时间或未确认事项',value:{code:e.code,asOf:e.asOf,note:e.note,source:e.source}}))];
}
export function requiredVerificationSections(target){const l=target?.requirements?.planLine||{};return ['产品信息','风险与持有理由',...[ ['entryConditions','买入条件'],['pauseConditions','暂停条件'],['resumeConditions','恢复条件'],['exitConditions','止盈退出'] ].filter(([k])=>String(l[k]||'').trim()).map(([,name])=>name),...(target?.requirements?.rules?.length?['已有指标规则']:[])];}
export function classifyVerificationGap(g){
 const topic=String(g.topic||''),detail=[g.nextStep,g.impact].join(' ');
 if(g.requiredFor==='optional_precision')return {category:'optional',categoryLabel:'可选补充'};
 if(g.cause==='freshness')return {category:'freshness',categoryLabel:'当天数据待确认'};
 if(g.cause==='numeric')return {category:'numeric',categoryLabel:'数值核查待处理'};
 if(/支付宝|本人|私人(?:交易|账户|记录)|账户(?:流水|活动|记录|状态)|定投任务.{0,8}(?:运行|暂停|执行|状态)|交易账户|登录后/.test(topic)||/本人(?:页面|账户|新增记录|任务状态|定投任务|适当性)|私人(?:交易|账户)|获授权.{0,8}账户/.test(detail))return {category:'account',categoryLabel:'账户私有信息'};
 if(g.cause==='tooling')return {category:'collection',categoryLabel:'平台采集受限'};
 if(g.cause==='methodology')return {category:'methodology',categoryLabel:'公开资料关联未完成'};
 if(g.cause==='coverage')return {category:'coverage',categoryLabel:'报告未覆盖此项'};
 return {category:'public',categoryLabel:'公开证据仍缺'};
}
export function verificationAwaitingSourceUpdate(gaps=[]){
 const publicGaps=gaps.filter(g=>!['account','numeric','optional','freshness'].includes(classifyVerificationGap(g).category));
 return publicGaps.length>0&&publicGaps.every(g=>{const step=String(g.nextStep||'');const waiting=/等待[\s\S]{0,100}(?:新|更新|发布|披露|数据|资料|权重|输入|证据)/.test(step);const noRepeat=/(?:没有新|无新|无增量)[\s\S]{0,30}(?:不重复|不再|(?:即|就|则)停止)/.test(step)||/(?:不重复|不再)[\s\S]{0,24}(?:无增量|无新资料|旧路径)/.test(step);return waiting&&noRepeat;});
}
function reclassifyVerificationResult(record){
 if(!Array.isArray(record.gaps))return record;
 const gaps=record.gaps.map(g=>({...g,...classifyVerificationGap(g)}));
 const inputGaps=gaps.filter(g=>g.category==='account'),publicGaps=gaps.filter(g=>!['account','numeric','optional','freshness'].includes(g.category));
 const status=record.status==='blocked'&&!publicGaps.length&&!record.incomplete&&!record.numericGaps?.length&&inputGaps.length?'needs_input':record.status;
 return {...record,gaps,inputGaps,publicGaps,status,awaitingSourceUpdate:!record.incomplete&&verificationAwaitingSourceUpdate(gaps)};
}
export function researchOutcome(job,target=null){
 const report=job.decision?.report||job.structured,p=report?.parsed||{};
 const checks=p.checks||[],missingSections=target&&!['failed','interrupted','cancelled'].includes(job.status)?requiredVerificationSections(target).filter(name=>!checks.some(c=>String(c.question||'').includes('【'+name+'】'))):[];
 const gaps=[...(p.gaps||[]),...verificationFreshnessGaps(checks),...missingSections.map(topic=>({topic:'尚未覆盖核验项目：'+topic,requiredFor:'conclusion',cause:'coverage',impact:'本项未被本次报告逐项覆盖，不能称全部核验完成',nextStep:'复用原件，只补【'+topic+'】核验项，返回对应前缀的checks'}))];
 const relevant=gaps.filter(g=>g.requiredFor!=='optional_precision');
 const personal=g=>classifyVerificationGap(g).category==='account';
 const inputGaps=relevant.filter(personal),freshnessGaps=relevant.filter(g=>g.cause==='freshness'),publicGaps=relevant.filter(g=>!personal(g)&&g.cause!=='freshness');
 const unexplained=checks.filter(c=>c.result==='unresolved'&&c.requiredFor!=='optional_precision'&&!relevant.some(g=>g.cause!=='freshness'));
 const incomplete=job.status==='research_limited'||job.status==='needs_evidence'||!checks.length||unexplained.length>0;
 return {checks,gaps,localEvidence:p.localEvidence||[],facts:p.facts||[],summary:report?.summary||'',decision:p.decision||null,priorities:p.priorities||[],inputGaps,publicGaps,freshnessGaps,incomplete,awaitingSourceUpdate:!incomplete&&verificationAwaitingSourceUpdate(gaps),
  sourceCount:job.decision?.sourceCount||0,calculationCount:job.decision?.calculationCount||0,
  status:['failed','interrupted','cancelled'].includes(job.status)?'failed':publicGaps.length||incomplete?'blocked':inputGaps.length?'needs_input':freshnessGaps.length?'completed_with_pending':'completed',
  error:job.error||null,evidenceJobId:job.decision?.evidenceJobId||job.verification?.evidenceJobId||job.id,qualifiedForTrading:false};
}
export function verificationRequest(target,{previous=null,evidence=[],attempt=1,numeric=null,datePolicy={...verificationDatePolicy,requestedAsOf:today()}}={}){
 const gaps=previous?.publicGaps||[];
 return {kind:'research',researchMode:'decision',contextPage:'rules',positionId:target.positionId,forceNew:true,
  evidenceFromJobId:previous?.jobId||null,followUp:!!previous?.jobId,
  text:'通用全项核验：'+target.code+' '+target.name+'；对象为'+(target.type==='holding'?'已持有产品':'未持有候选')+'。第'+attempt+'步。核验已保存的全部适用条件，不重复询问助手、不重新推荐配置、不擅自新增门槛。\n'+
  verificationDateInstruction+'本轮核验日期：'+datePolicy.requestedAsOf+'\n'+
  '约定原文及指标规则（含历史叙述，历史叙述不是今天事实）：'+JSON.stringify(target.requirements)+'\n'+
  'checks必须覆盖这些项目，每项question以对应【项目名】开头，可同一类拆成多条条件：'+requiredVerificationSections(target).join('、')+'。确实无法获取则仍返回该项的unresolved与原因，不能遗漏。\n'+
  '逐项覆盖：已公布净值/实际日期和数值条件（以系统独立核查为准）；买入资格；暂停与恢复；止盈、止损；投资理由失效及重大公告；需要的估值/分红/盈利证据；渠道可用性。未配置的项写明未配置，不伪造条件。返回checks逐项result、requiredFor、reason、日期、口径和来源；缺项返回gaps，区分数值不满足、公开证据缺失、用户账户输入及可选精度。基础条件和优先档分别判断。不把正常未达标当采集失败。\n'+
  '按原约定区分正向资格与风险触发：买入所需的实付/估值证据必须真实支持；风险复核则检查是否有已披露事实触发原条件，记录实际覆盖渠道和日期，不擅自追加“证明全市场绝对没有事件”的门槛。未来尚未到期的支付、赎回或扣款不要求今天已有完成凭证。已读财报足以显示派息覆盖不获支持时，应据实判断而非继续笼统列为缺资料，也不能为了补齐而强行判断通过。\n'+
  '各项保留最新已公布且可比的数据日期；不要把历史报告自行提出的日期或精度升级为用户新条件，也不得把旧日期数据冒充今天。本人确认的渠道字段和无操作记录已经覆盖的内容不再索取；具体定投任务是否运行仅在本次实际操作判断依赖它时列为账户执行缺项，不作为公开研究必须解决的问题。\n'+
  '本任务为条件核验，不需要额外的资金趋势/情绪轮次。优先读取平台已整理的公开原件目录；不要把摘要没有列出的文件称为不存在。对公开缺项自动检索、下载原件、匹配日期口径、整理计算并复核；需要同日全成分权重或事件表时先检索已有完整表。支付日实付口径不能被除息日参考替代。主要贡献者依据已约定范围，不擅自改为100家公司全部审计。个人渠道信息不冒称可从公开网络获得。\n'+
  (numeric?'系统独立数值核查（来自本轮正式净值与本地已确认流水，优先于模型自行计算；只对应navDate，currentLedgerComplete=false不自动延长到今天）：'+JSON.stringify({status:numeric.status,action:numeric.action,reasons:numeric.reasons,nav:numeric.nav,navDate:numeric.navDate,navSource:numeric.navSource,navUrl:numeric.navUrl,openingDate:numeric.openingDate,openingValue:numeric.openingValue,currentValue:numeric.currentValue,basis:numeric.basis,changePercent:numeric.changePercent,currentLedgerComplete:numeric.currentLedgerComplete,ledgerCoversNav:numeric.ledgerCoversNav,takeProfit:numeric.takeProfit?{status:numeric.takeProfit.status,returnPercent:numeric.takeProfit.returnPercent,action:numeric.takeProfit.action}:null})+'。金额为分。数值计算由平台单独展示，不在研究checks重复生成缺乏公开factIds的账户阈值判断，不因它不是公开网站证据而要求重新补齐。仅对系统reasons中的实际缺项继续说明；已知的净值日结果和未确认的后续账户变化分开。\n':'')+
  (previous?'历史已存核验（原日期不变，已过时项需更新，结论须对照原件复核）：'+JSON.stringify({checks:previous.checks,facts:previous.facts,gaps:previous.gaps})+'\n':'')+
  (gaps.length?'本步仅补这些尚缺的公开证据，保留已完成项；改用原件/替代公开来源或已归档文件，不原样重跑整份研究：'+JSON.stringify(gaps)+'\n':'')+
  (evidence.length?'用户此前提供的资料（按各条source区分已核对自述与未核实输入，保留日期，不扩展至未声明的事实）：'+JSON.stringify(evidence)+'\n':'')+
  '已保存规则、金额、期限以及未配置项，只作设置核对：使用result=recorded、evidenceLevel=local_record并引用系统提供的localEvidenceIds；不伪装成市场条件met，也不要求公开网站证明私人设置。公开事实结论仍必须引用factIds，不用本地记录代替市场证据。\n'+
  '每取得证据调用research_checkpoint。无法获取的公开材料说明具体尝试及阻碍；不得伪造通过。保存结果供后续自动复用，不修改计划、规则或交易，不新增持仓。'};
}
export async function runVerificationSession(db,sessionId,{snapshot,runNumeric,prepareEvidence,startResearch,waitResearch,signal,maxAttempts=3}){
 let session=db.get('verification_session',sessionId);
 const save=()=>{session.updated=now();db.put('verification_session',session);};
 const active=()=>signal?.throwIfAborted();
 session.status='running';save();
 try{
  active();session.numeric=await runNumeric();save();
  for(const target of session.targets){
   active();
   if(verificationSignature(snapshot())!==session.signature){session.status='outdated';session.reason='计划、持仓或核查参数已变化；本轮结果保留，请按当前数据重新核验';save();return session;}
   target.status='preparing';save();
   try{
    target.archive=await prepareEvidence(target);save();
    const compatibleSignatures=new Set([session.signature,hash(verificationContext(snapshot()))]);
    let previous=db.list('verification_result').filter(r=>r.targetKey===target.key&&compatibleSignatures.has(r.signature)).at(-1)||null,priorCount=target.archive?.sources||0;
    const savedJob=db.list('job').filter(j=>j.input?.verificationTargetKey===target.key&&!['queued','running'].includes(j.status)&&(j.decision?.report||j.decision?.pendingResult)&&j.input.verificationSessionId&&compatibleSignatures.has(db.get('verification_session',j.input.verificationSessionId)?.signature)).at(-1);
    if(savedJob&&(!previous?.created||savedJob.created>=previous.created))previous={...researchOutcome(savedJob,target),jobId:savedJob.id};
    if(previous?.jobId&&!db.get('job',previous.jobId))previous={...previous,jobId:null};
    const evidence=db.list('verification_input').filter(e=>e.targetKey===target.key);
    for(const j of db.list('job').filter(j=>j.kind==='research'&&j.input?.text?.includes(target.code)&&j.input.text.includes('用户补充资料（')).slice(-3)){const note=j.input.text.split('用户补充资料（').at(-1).split('：').slice(1).join('：').trim();if(note)evidence.push({note,source:'用户此前提供；未推定核对日期或其余渠道条件',providedAt:j.created});}
    for(let attempt=1;attempt<=maxAttempts;attempt++){
     active();target.attempts=attempt;target.status='running';target.activity=attempt===1?'正在逐项核验':'自动补查剩余公开证据';save();
     const request=verificationRequest(target,{previous,evidence,attempt,datePolicy:session.datePolicy,numeric:session.numeric?.rows?.find(r=>r.positionId===target.positionId)});
     const priorJob=previous?.jobId?db.get('job',previous.jobId):null;
     if(attempt===1&&priorJob?.decision?.pendingResult&&(!priorJob.input?.verificationSessionId||db.get('verification_session',priorJob.input.verificationSessionId)?.datePolicy?.version===session.datePolicy?.version)&&['failed','research_limited','interrupted','cancelled'].includes(priorJob.status)){request.resumeJobId=priorJob.id;request.followUp=false;request.evidenceFromJobId=null;target.activity='恢复已保存报告并修复校验，不重复整份研究';save();}
     const job=await startResearch(request,{sessionId,target,archive:target.archive});
     target.jobIds.push(job.id);target.currentJobId=job.id;save();
     const finished=await waitResearch(job.id,signal);active();
     const outcome=researchOutcome(finished,target);
     const numeric=session.numeric?.rows?.find(r=>r.positionId===target.positionId);
     if(numeric){
      outcome.numeric=numeric;
      const pending=[];
      if(['unknown','triggered_asof'].includes(numeric.status))pending.push(...(numeric.reasons||[]),numeric.action);
      if(['unknown','triggered_asof'].includes(numeric.takeProfit?.status))pending.push(numeric.takeProfit.action);
      pending.push(...(numeric.additionalConditions||[]));
      if(pending.length){const gap={topic:'数值核查尚待处理',cause:'numeric',requiredFor:'conclusion',impact:'不能据此认定全部条件已核实',nextStep:[...new Set(pending.filter(Boolean))].join('；')};outcome.gaps.push(gap);outcome.numericGaps=[gap];if(['completed','completed_with_pending'].includes(outcome.status))outcome.status='blocked';}
     }
     Object.assign(target,outcome,{jobId:job.id,currentJobId:null,activity:outcome.status==='completed_with_pending'?'已按完整数据日期保存；仅当天数据待确认':outcome.status==='completed'?'逐项结果已保存':outcome.status==='needs_input'?'等待账户资料':'本步结果与具体缺项已保存'});
     db.put('verification_result',{...outcome,id:id(),sessionId,targetKey:target.key,code:target.code,name:target.name,signature:session.signature,created:now(),evidenceAsOf:job.created||now(),jobId:job.id,requirements:target.requirements,datePolicy:session.datePolicy});
     save();
     const progress=outcome.sourceCount>priorCount||(previous&&outcome.checks.filter(c=>c.result==='met'||c.result==='not_met').length>previous.checks.filter(c=>c.result==='met'||c.result==='not_met').length);
     const budget=finished.decision?.stopReason==='budget_reached';
     if(attempt===maxAttempts||outcome.awaitingSourceUpdate||outcome.status==='failed'||(!outcome.publicGaps.length&&!outcome.incomplete)||(!progress&&!budget))break;
     priorCount=outcome.sourceCount;previous={...outcome,jobId:job.id};target.status='queued';save();
    }
   }catch(error){
    if(signal?.aborted)throw error;
    target.status='failed';target.error=error.message;target.currentJobId=null;save();
   }
  }
  active();
  session.status=verificationSignature(snapshot())!==session.signature?'outdated':session.targets.some(t=>!['completed','completed_with_pending'].includes(t.status))?'completed_with_gaps':session.targets.some(t=>t.status==='completed_with_pending')?'completed_with_pending':'completed';
  session.finished=now();save();return session;
 }catch(error){session.status=signal?.aborted?'cancelled':'failed';session.error=error.message;session.finished=now();for(const target of session.targets){if(['running','preparing','queued'].includes(target.status)){target.status=session.status;target.currentJobId=null;target.activity=signal?.aborted?'本轮已停止，已完成结果保留':'本轮中断，已完成结果保留';}}save();return session;}
}
export function saveVerificationInput(db,s,input){
 const target=verificationTargets(s).find(t=>t.key===input.targetKey);
 assert(target,'标的已不存在');
 assert(input.confirmed===true,'请确认已在原账户核对所填信息');
 const date=String(input.asOf||''),note=String(input.note||'').trim();
 assert(/^\d{4}-\d{2}-\d{2}$/.test(date)&&Number.isFinite(Date.parse(date))&&new Date(date).toISOString().slice(0,10)===date&&date<=today(),'请输入有效且不晚于今天的核对日期');
 assert(note&&note.length<=6000,'请填写1至6000字的已核对信息');
 const entry={id:id(),targetKey:target.key,code:target.code,asOf:date,note,source:'用户在原账户核对后提供，未经公开来源独立认证',created:now()};
 db.put('verification_input',entry);db.audit('verification_input',entry.id,{targetKey:target.key,asOf:date});return entry;
}
export function verificationState(db,s){
 const inputs=db.list('verification_input'),current=verificationSignature(s);
 const enrich=r=>{const inputDate=inputs.filter(i=>i.targetKey===(r.targetKey||r.key)).map(i=>i.created).sort().at(-1),evidenceAsOf=r.evidenceAsOf||(r.jobId?db.get('job',r.jobId)?.created:null)||r.created;return {...reclassifyVerificationResult(r),accountInputsChanged:!!inputDate&&!!evidenceAsOf&&inputDate>evidenceAsOf};};
 const raw=db.list('verification_session').at(-1)||null,saved=raw?{...raw,targets:raw.targets.map(t=>{const stopped=['cancelled','failed'].includes(raw.status)&&['running','preparing','queued'].includes(t.status);const r=enrich({...t,...(stopped?{status:raw.status,currentJobId:null,activity:'本轮已结束，已完成结果保留'}:{}),created:raw.created});return r.accountInputsChanged&&!['running','queued','preparing'].includes(r.status)?{...r,status:'outdated',activity:'账户补充已保存，等待更新核验结果'}:r;})}:null;
 const latest=saved&&!['running','queued'].includes(saved.status)&&saved.signature!==current?{...saved,status:'outdated',reason:'持仓、计划、核查参数或证据日期策略已变化；历史结果保留，请按当前资料核验'}:saved;
 return {targets:verificationTargets(s),latest,results:db.list('verification_result').slice(-90).map(r=>({...enrich(r),outdated:r.signature!==current})),inputs};
}
