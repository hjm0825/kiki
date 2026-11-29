import {holdingBrief,holdingActionGaps} from './holding-brief.mjs';
import {id,now,assert,hash} from './core.mjs';
import {document,documents,saveDocument,recordEvent} from './team-domain.mjs';
import {reportSchema,reviewSchema,discoverySchema,changeSchema,validateReport,validateDiscovery} from './team-research-contract.mjs';

export function researchContext(db,targets=[]){
 const covered=new Set(),result=[];for(const d of documents(db,{kind:'research_baseline',limit:100})){const relevant=(d.body.targets||[]).filter(c=>!targets.length||targets.includes(c));if(!relevant.some(c=>!covered.has(c)))continue;result.push(d);for(const c of relevant)covered.add(c);if(result.length>=20||targets.length&&targets.every(c=>covered.has(c)))break;}return result;
}
export function reportBundle(db,ref){
 let run=db.get('team_run',ref);
 if(!run){const d=document(db,ref);assert(d,'报告不存在');run=db.list('team_run').find(r=>r.finalId===ref||r.reportId===ref||r.marketReportId===ref||r.industryReportId===ref||r.id===d.body.runId);if(!run&&d.kind==='recommendation')return reportBundle(db,d.body.finalId||d.body.reportId);if(!run&&['report','role_output'].includes(d.kind))return {runId:null,status:'archived',intent:null,created:d.created,final:d,challenge:documents(db,{kind:'challenge',query:d.id,limit:100}).find(c=>c.body.reportId===d.id)||null,roles:[]};}
 assert(run?.finalId,'尚无交付报告');const requested=document(db,ref);const final=requested&&['market_review','industry_review'].includes(requested.kind)?requested:document(db,run.finalId);
 const linked=[final,run.industryReportId?document(db,run.industryReportId):null,run.marketReportId?document(db,run.marketReportId):null].filter(Boolean).flatMap(d=>[d.body.researchId,d.body.strategyId,d.body.priorId]).filter(Boolean);
 const storedAction=run.actionSummaryId?document(db,run.actionSummaryId)?.body:null;
 const action=storedAction?{...storedAction,actionGaps:holdingActionGaps(storedAction.actionGaps,run.snapshot?.positions,run.snapshot?.currentPlan)}:null;
 const price=run.disciplineId?holdingBrief(document(db,run.disciplineId)?.body):null;
 return {runId:run.id,status:run.status,intent:run.intent,created:run.created,priceBrief:price,holdingAction:action,final,industry:run.industryReportId?document(db,run.industryReportId):final.kind==='industry_review'?final:null,observationProgress:db.get('team_observation_review',run.id)||null,market:run.marketReportId?document(db,run.marketReportId):final.kind==='market_review'?final:null,challenge:final.body.challengeId?document(db,final.body.challengeId):run.challengeId?document(db,run.challengeId):null,roles:db.list('team_task').filter(t=>t.runId===run.id&&t.outputId&&(['worker','supplement','deepening','news_scan','news_editor','report_metadata_repair'].includes(t.type)||String(t.type).startsWith('market_')||String(t.type).startsWith('industry_')||String(t.type).startsWith('observation_'))).map(t=>document(db,t.outputId)).concat(linked.map(x=>document(db,x))).filter((d,i,all)=>d&&all.findIndex(x=>x?.id===d.id)===i)};
}
export async function discover(runtime,run,outputs,signal){
 const saved=runtime.db.list('team_task').filter(t=>t.runId===run.id&&t.role==='director'&&t.status==='completed'&&t.outputId).map(t=>document(runtime.db,t.outputId)).filter(d=>Array.isArray(d?.body.candidates)).sort((a,b)=>b.created.localeCompare(a.created))[0];
 let report=saved||await runtime.call(run,{id:id(),role:'director',goal:'交付轻量候选发现清单。默认3至5个，真实合适的不足则少列，不凑数。核实介绍基本事实，说明特点优缺点差异和优先研究倾向，日期和原件关联。不得给买入金额、准入通过或自动启动完整研究。没有候选就明确原因。不把关键词匹配当指数映射证明。'},{schema:discoverySchema,context:{request:run.message,snapshot:run.snapshot,outputs},signal,web:true});
 try{validateDiscovery(report.body);}catch(error){
  recordEvent(runtime.db,run.id,null,'discovery_returned',{reportId:report.id,error:error.message});
  report=await runtime.call(run,{id:id(),role:'director',goal:'仅修复候选清单的结构校验问题，不重复研究或扩展候选。asOf必须单独写YYYY-MM-DD核验日期；各原件适用日期保留在特点或费用说明。复用已核实事实、引用和原稿，不把资料日期改为当前日期。'},{schema:discoverySchema,context:{request:run.message,previousReport:report,validationError:error.message,outputs},signal});validateDiscovery(report.body);
 }
 const selection=saveDocument(runtime.db,'candidate_set',run.id,{...report.body,runId:run.id,reportId:report.id,status:'awaiting_selection'});
 return {...run,error:null,status:report.body.candidates.length?'awaiting_selection':'completed',finished:now(),finalId:report.id,candidateSetId:selection.id};
}
export function selectCandidates(runtime,{candidateSetId,codes,conversationId,userText,messageId,researchIntent='security'}){
 const set=document(runtime.db,candidateSetId);assert(set?.kind==='candidate_set','候选清单不存在');assert(conversationId&&messageId&&userText?.trim(),'保留实际选择原话与对话');assert(Array.isArray(codes)&&codes.length&&new Set(codes).size===codes.length,'请选择不同的候选');
 assert(['security','dca_create','dca_rebuild'].includes(researchIntent),'选择后的研究类型无效');
 const selected=codes.map(code=>{const c=set.body.candidates.find(c=>c.code===code);assert(c,'所选标的不在该候选版本');return {code:c.code,name:c.name,type:c.type};});
 const previous=documents(runtime.db,{kind:'candidate_selection',entity:candidateSetId,limit:100}).find(d=>d.body.conversationId===conversationId&&d.body.messageId===messageId);
 if(previous){assert(JSON.stringify(previous.body.codes)===JSON.stringify(codes)&&previous.body.researchIntent===researchIntent,'同一消息的选择内容冲突');return runtime.db.get('team_run',previous.body.runId);}
 const run=runtime.create({message:'对用户选定的候选进行完整研究：'+selected.map(c=>c.name+'('+c.code+')').join('、')+'。用户原话：'+userText,conversationId,intent:researchIntent,instruments:selected,sourceCandidateSetId:candidateSetId});
 saveDocument(runtime.db,'candidate_selection',candidateSetId,{codes,selected,researchIntent,conversationId,messageId,userText,runId:run.id,candidateSetId});return run;
}
function acceptedCurrentMarket(db,ref){const report=document(db,ref),challenge=report?.body.challengeId?document(db,report.body.challengeId):null;return report?.kind==='market_review'&&db.get('team_market_current','main')?.reportId===ref&&challenge?.body.disposition==='accepted'&&challenge.body.reportId===report.body.reportId;}
function savedAssessment(runtime,run,phase){
 const tasks=runtime.db.list('team_task').filter(t=>t.runId===run.id&&t.status==='completed'&&t.outputId).reverse();
 for(const task of tasks){const output=document(runtime.db,task.outputId);if(!Array.isArray(output?.body.baselineIds)||!output.body.scope)continue;
  const input=documents(runtime.db,{kind:'role_input',entity:task.id,limit:1})[0];if(input?.body.context?.phase===phase&&input.body.schema?.properties?.baselineIds){const refs=output.body.baselineIds;const valid=refs.every(ref=>document(runtime.db,ref)?.kind==='research_baseline');const repairable=refs.some(ref=>document(runtime.db,ref)?.kind==='research_baseline')&&refs.every(ref=>document(runtime.db,ref)?.kind==='research_baseline'||acceptedCurrentMarket(runtime.db,ref));if(valid||repairable)return output;}
 }return null;
}
export function normalizeAssessmentReferences(runtime,run,assessment){
 const db=runtime.db,refs=assessment.body.baselineIds,invalid=refs.filter(ref=>document(db,ref)?.kind!=='research_baseline');if(!invalid.length)return assessment;
 const baselines=refs.filter(ref=>document(db,ref)?.kind==='research_baseline');
 assert(baselines.length,'复核基线无效');
 for(const ref of invalid)assert(acceptedCurrentMarket(db,ref),'复核基线无效');
 const body={...assessment.body,baselineIds:baselines,evidenceIds:[...new Set([...assessment.body.evidenceIds,...invalid])]};
 const repaired=saveDocument(db,'role_output',assessment.entity,body);
 recordEvent(db,run.id,assessment.body.authorTaskId||null,'assessment_reference_repaired',{category:'format',originalId:assessment.id,documentId:repaired.id,movedToEvidence:invalid,reason:'已验收行情报告仅作为研究证据；research_baseline引用仍须真实有效。金融正文、范围和动作完全保留。'});
 return repaired;
}
export async function assessChanges(runtime,run,outputs,signal,{phase='holdings'}={}){
 const key=phase==='news'?'newsAssessmentId':'changeAssessmentId';const previous=runtime.db.get('team_run',run.id)?.[key];if(previous)return document(runtime.db,previous);
 const baselines=researchContext(runtime.db);
 const ids=baselines.map(b=>b.id);
 const baselineIds=ids.length?{type:'array',items:{type:'string',enum:ids}}:{...changeSchema.properties.baselineIds,maxItems:0};
 const schema={...changeSchema,properties:{...changeSchema.properties,baselineIds}};
 if(run.workflowVersion>=6){
  Object.assign(schema.properties,{industryTrigger:{type:'string',enum:['none','material','due','unknown']},industryReason:{type:'string'}});
  schema.required=[...schema.required,'industryTrigger','industryReason'];
 }
 let assessment=savedAssessment(runtime,run,phase)||await runtime.call(run,{id:id(),role:'director',goal:'baselineIds只能引用输入baselines中kind为research_baseline的文档id；holdingResearchBaseline中的行情reportId只能放evidenceIds，不能放baselineIds。以已验收研究为基线，只判断本轮新信息是否可能改变加仓、减仓、暂停定投、退出等具体行动，或关键持有依据是否出现重大疑点。只有这些情形才能填local/global并明确动作与因果依据；一般波动或普通关注填unchanged。先查全部持仓及计划标的的重大变化，不等待凑满新闻；复用有效原件和计算。unchanged须有当前检查证据；没有基线或关键来源不可得为unknown，不等于无变化。local列真正受影响代码并说明需补研的问题；global仅用于整体配置依据失效。不要因行情日常波动自动全量重研；不改投资计划。核对重点行业观察节点、重大公告和反证。industryTrigger 为 none 须说明查到哪里及为何沿用原行业基线；到披露节点填 due，有实质变化填 material，关键覆盖未知填 unknown。'},{schema,context:{request:run.message,snapshot:run.snapshot,baselines,phase,industryCoverage:run.workflowVersion>=6?{asOf:run.snapshot.industries?.report?.asOf,sectors:run.snapshot.industries?.report?.industries?.map(i=>({name:i.name,nextCheck:i.nextCheck})),observations:run.snapshot.observations?.open.map(i=>({id:i.id,entity:i.entity,title:i.title,nextDate:i.nextDate,nextEvent:i.nextEvent}))}:undefined,previousAction:phase==='news'&&run.actionReportId?document(runtime.db,run.actionReportId):null,outputs:outputs.map(d=>({id:d.id,body:{conclusion:d.body.conclusion,evidenceIds:d.body.evidenceIds,holdingScan:d.body.holdingScan,news:d.body.news?.map(n=>({eventKey:n.eventKey,date:n.date,fact:n.fact,codes:n.codes,sources:n.sources}))}}))},signal,web:true});
 assert(['unchanged','local','global','unknown'].includes(assessment.body.scope),'变化复核范围无效');
 if(run.workflowVersion>=3){
  const b=assessment.body;
  if(['local','global'].includes(b.scope))assert(['action_change','rationale_doubt'].includes(b.actionTrigger)&&b.actionReason?.trim(),'升级补研必须说明可能改变的动作或关键持有依据疑点');
  if(b.scope==='unchanged'){const expected=[...new Set([...(run.snapshot.positions||[]).map(p=>p.code),...(run.snapshot.currentPlan?.lines||[]).filter(l=>l.allocationKind!=='reserve').map(l=>l.code)])];assert(expected.every(c=>b.checkedCodes?.includes(c)),'无变化判断须检查全部持仓及计划标的');assert(b.actionTrigger==='none','存在行动变化信号不得判无变化');}
 }
 if(assessment.body.scope==='unchanged')assert(assessment.body.evidenceIds.length&&assessment.body.baselineIds.length,'无变化结论需要当前证据与研究基线');
 assessment=normalizeAssessmentReferences(runtime,run,assessment);
 for(const ref of assessment.body.baselineIds)assert(document(runtime.db,ref)?.kind==='research_baseline','复核基线无效');
 runtime.db.put('team_run',{...runtime.db.get('team_run',run.id),[key]:assessment.id});
 saveDocument(runtime.db,'plan_review',run.snapshot.currentPlan?.id||run.id,{runId:run.id,assessmentId:assessment.id,phase,...assessment.body,asOf:run.snapshot.businessDate});return assessment;
}
export async function deepen(runtime,run,targets,signal,{phase='holdings'}={}){
 const storedRun=runtime.db.get('team_run',run.id);const batch=storedRun?.newsBatchId?runtime.db.get('team_news_batch',storedRun.newsBatchId):null;
 const currentSourceFacts=(batch?.sections.find(s=>s.id==='holdings')?.items||[]).filter(n=>n.codes.some(c=>targets.includes(c))).map(n=>({eventKey:n.eventKey,date:n.date,fact:n.fact,codes:n.codes,sources:n.sources}));
 const completed=runtime.db.list('team_task').filter(t=>t.runId===run.id&&t.type==='deepening'&&(t.phase||'holdings')===phase&&t.status==='completed');
 const result=[];
 const perform=async role=>{
  let out=completed.find(t=>t.role===role);out=out?document(runtime.db,out.outputId):await runtime.call(run,{id:id(),type:'deepening',phase,role,goal:role==='researcher'?'只对变化影响的指定对象深入研究并评估组合影响；不扩展替代候选。':role==='risk'?'对变化影响对象形成独立初判，基于原件与账本，不读取其他岗位观点。':'根据本轮研究与既有组合提出维持/调整的方案和金额影响，不修改已确认计划。'},{context:{request:run.message,targets,snapshot:run.snapshot,currentSourceFacts,currentEvidence:documents(runtime.db,{kind:'source',limit:20000}).filter(d=>d.body.runId===run.id).map(d=>({documentId:d.id,sourceId:d.body.id,url:d.body.url,retrievedAt:d.body.retrievedAt,kind:d.body.kind})),baselines:role==='risk'?researchContext(runtime.db,targets).map(d=>({id:d.id,asOf:d.body.asOf,targets:d.body.targets,evidenceIds:d.body.evidenceIds})):researchContext(runtime.db,targets),changeAssessment:role==='risk'||!runtime.db.get('team_run',run.id)?.changeAssessmentId?null:document(runtime.db,runtime.db.get('team_run',run.id).changeAssessmentId),independentPrior:role==='risk',scopeNote:'coverage必须且仅覆盖targets。组合中其他未受影响产品只在正文交代既有安排，不填入coverage、不重新作准入裁决。日常检查的局部变化补研。复用已核实原件与有效研究，只更新受影响事实及其组合含义；独立风控从原件核查变化，不读取其他岗位观点。',dependencies:role==='strategist'?result.filter(d=>d.body.role==='researcher'):[]},signal,web:true});result.push(out);return out;
 };
 await perform('researcher');
 // Risk independently reads the same originals; strategy depends only on research.
 if(runtime.concurrency>1){const settled=await Promise.allSettled(['risk','strategist'].map(perform));const failed=settled.find(r=>r.status==='rejected');if(failed)throw failed.reason;}else{await perform('risk');await perform('strategist');}
 return result;
}
export async function completeResearch(runtime,run,outputs,signal,targets,{delta=false}={}){
 const roleSet=new Set(outputs.map(o=>o.body.role));for(const role of (delta?['risk']:['researcher','strategist','risk']))assert(roleSet.has(role),'正式研究缺少实际岗位交付：'+role);
 const prior=outputs.findLast(o=>o.body.role==='risk');
 const newsBatch=runtime.db.get('team_run',run.id)?.newsBatchId?runtime.db.get('team_news_batch',runtime.db.get('team_run',run.id).newsBatchId):null;
 const newsDelivery=newsBatch?{batchId:newsBatch.id,status:newsBatch.status,editorStatus:newsBatch.editorStatus,editorOutputId:newsBatch.editorOutputId,sections:newsBatch.sections.map(s=>({name:s.name,count:s.items.length,target:s.target,status:s.status,note:s.note})),portfolioScan:newsBatch.scan}:null;
 const compactOutputs=()=>outputs.filter(o=>!o.body.edits).map(o=>o.body.news?.length?{id:o.id,kind:o.kind,body:{role:o.body.role,evidenceIds:o.body.evidenceIds,holdingScan:o.body.holdingScan?.filter(r=>targets.includes(r.code)),news:o.body.news.filter(n=>n.codes?.some(c=>targets.includes(c))).map(n=>({eventKey:n.eventKey,date:n.date,fact:n.fact,codes:n.codes,sources:n.sources}))}}:o);
 const context={request:run.message,targets,snapshot:run.snapshot,baselines:researchContext(runtime.db,targets),outputs:compactOutputs(),newsDelivery,reviewMode:delta?'delta':'full',scopeNote:delta?'只调整本次变化，旧研究仍有效时引用基线；研究员和策略师缺席不补造其新交付。':'逐对象完整研究'};
 let stored=runtime.db.get('team_run',run.id);let report=stored.reportId?document(runtime.db,stored.reportId):null;
 let challenge=stored.challengeId?document(runtime.db,stored.challengeId):null;
 if(challenge?.body.reportId!==report?.id)challenge=null;
 let round=stored.repairRound||0;
 while(true){
  if(!report){
   report=await runtime.call(run,{id:id(),role:'director',type:run.intent==='holding_check'?'holding_report':'phase',goal:'完整综合报告。body只写一段交付摘要，完整六部分放sections，不在body重复整篇报告。coverage必须且仅包含targets；checks.codes同样仅能关联targets，涉及全组合背景时说明其对本次对象的影响，组合背景中的其他现有基金只在正文说明沿用安排，不填入coverage。六部分写清本次判断所需的事实、推导与取舍，稳定历史明细引用原稿，避免重复铺陈。必须逐一覆盖targets，分别include/exclude/defer并给归档依据；选定对象不适合直接剔除，不新增替代。六部分完整给出结论、核心矛盾、证据权重与传导、策略推导、风控核查、总监权衡和执行重评条件。定投报告monthlyProposal给budgetCents、investmentDay、逐代码amountCents及理由，金额单位分，未确定日期为0；本次不提出新月度配比时monthlyProposal必须为null，表示不变更；既有配比只在正文作背景，不能填成新提案或零预算对象。checks只记录关联本次产品的投资事实。新闻数量、网页验收和后置复核流程状态放正文交付说明，不作为产品关键准入事实，也不设等待自身复核的循环前置条件。checks记录已核对的关键事实及影响，codes标明关联对象、critical标明是否影响准入。不要以旧结论代替新研究。汇总核对原件、代码、日期、单位、资金不可重复使用及引用；客观不可得硬条件对应对象必须defer。若有可解决疑点，明确在checks记unavailable，供后置审查安排具体补证。'},{schema:reportSchema,context,signal,web:true});
   try{validateReport(report.body,targets);}catch(error){
    const rejected=report;recordEvent(runtime.db,run.id,null,'report_returned',{reportId:rejected.id,error:error.message});
    report=await repairReportFields(runtime,run,rejected,error,targets,outputs,signal);validateReport(report.body,targets);
   }stored={...runtime.db.get('team_run',run.id),reportId:report.id,challengeId:null,repairRound:round};runtime.db.put('team_run',stored);
  }
  if(!challenge){
   const reviewed=await runtime.call(run,{id:id(),role:'risk',goal:'审查这一个报告版本和全部交接原件、员工产物。核验关键计算、事实与引用对应、覆盖及策略、重大反例。已补齐的证据不得继续当旧缺口。accepted仅限报告可正式交付，含有依据的暂不纳入裁决；有可解决问题用revise并给责任岗位、对象、具体问题和下一取证路径；客观缺失则要求改为暂不纳入。不得自行把未完成核验表述为通过。评价总监权衡并保留实质异议。'},{schema:reviewSchema,context:{...context,prior,report,supplements:documents(runtime.db,{kind:'supplement_link',entity:run.id}).map(d=>document(runtime.db,d.body.outputId))},signal,web:true});
   assert(['accepted','revise','blocked'].includes(reviewed.body.disposition),'独立审查未给明确裁决');
   challenge=saveDocument(runtime.db,'challenge',run.id,{...reviewed.body,reportId:report.id,priorId:prior.id});stored={...runtime.db.get('team_run',run.id),challengeId:challenge.id};runtime.db.put('team_run',stored);
  }
  if(challenge.body.disposition==='accepted'){
   assert(!challenge.body.requests?.length,'已通过的审查仍包含待处理问题');
   validateReport(report.body,targets);
   const baseline=saveDocument(runtime.db,delta?'delta_review':'research_baseline',run.id,{runId:run.id,targets,reportId:report.id,challengeId:challenge.id,roleOutputIds:outputs.map(o=>o.id),baselineIds:context.baselines.map(d=>d.id),previousPlanId:run.snapshot.currentPlan?.id||null,evidenceIds:report.body.evidenceIds,asOf:run.snapshot.businessDate,coverage:report.body.coverage,admission:'reviewed'});
   return {...runtime.db.get('team_run',run.id),reportId:report.id,challengeId:challenge.id,finalId:report.id,baselineId:baseline.id,qualityStatus:'reviewed'};
  }
  if(round>=2){
   saveDocument(runtime.db,'research_blocker',run.id,{reportId:report.id,challengeId:challenge.id,reason:challenge.body.conclusion,requests:challenge.body.requests,nextStep:'保留原件与产物，从具体缺项继续；未收口报告不得采纳为投资依据'});
   return {...runtime.db.get('team_run',run.id),status:'needs_evidence',finished:now(),finalId:report.id,qualityStatus:'unresolved'};
  }
  for(const req of challenge.body.requests||[]){
   assert(['researcher','strategist','evidence'].includes(req.role)&&req.question?.trim()&&req.nextPath?.trim(),'补证退回必须有具体问题及路径');assert(req.codes.every(c=>targets.includes(c)),'补证不得扩大候选范围');
   const key=hash({challengeId:challenge.id,request:req});const saved=documents(runtime.db,{kind:'supplement_link',entity:run.id,limit:500}).find(d=>d.body.key===key);
   const output=saved?document(runtime.db,saved.body.outputId):await runtime.call(run,{id:id(),type:'supplement',role:req.role,goal:'仅处理以下明确退回，不重复全套研究：'+req.question+'。下一路径：'+req.nextPath+'。复用已归档原件；若客观不可得说明原因及对是否纳入的影响，不虚构通过。'},{context:{...context,targets:req.codes,report,challenge},signal,web:true});
   if(!outputs.some(o=>o.id===output.id))outputs.push(output);if(!saved)saveDocument(runtime.db,'supplement_link',run.id,{key,outputId:output.id,reportId:report.id,challengeId:challenge.id,request:req});
  }
  context.outputs=compactOutputs();context.previousReport=report;context.challenge=challenge;
  recordEvent(runtime.db,run.id,null,'research_returned',{round:++round,reportId:report.id,challengeId:challenge.id,requests:challenge.body.requests});
  report=null;challenge=null;runtime.db.put('team_run',{...runtime.db.get('team_run',run.id),reportId:null,challengeId:null,repairRound:round});
 }
}

export async function completeDelta(runtime,run,outputs,signal,targets){
 return completeResearch(runtime,run,outputs,signal,targets,{delta:true});
}
export async function repairReportFields(runtime,run,rejected,error,targets,outputs,signal){
 const message=error.message;
 if(/关键准入事实未核实|未准入标的|超过预算/.test(message)){
  const role=/预算|分配/.test(message)?'strategist':'researcher';
  const supplement=await runtime.call(run,{id:id(),type:'supplement',role,goal:'只处理报告中这个实质冲突：'+message+'。保留原件，给出修正及依据；未知硬条件暂不纳入，不更改事实状态来迁就方案。'},{context:{targets,report:rejected,validationError:message},signal,web:role==='researcher'});outputs.push(supplement);
  recordEvent(runtime.db,run.id,null,'substantive_repair',{reportId:rejected.id,outputId:supplement.id,role,error:message});
  const corrected=await runtime.call(run,{id:id(),role:'director',type:run.intent==='holding_check'?'holding_report':'phase',goal:'根据专项补充只修正报告的实质冲突，保留其余已核实内容及证据。关键未知暂不纳入，金额不得超预算；修正后仍须独立审查。'},{schema:reportSchema,context:{targets,report:rejected,supplement,validationError:message},signal,web:false});return corrected;
 }
 const field=/完整报告缺少/.test(message)?'sections':/月度|分配投资金额|未准入/.test(message)?'monthlyProposal':/核查|准入事实/.test(message)?'checks':/覆盖|研究|对象|候选|逐对象/.test(message)?'coverage':null;
 assert(field,'需要实质研究修正，不能机械改写报告：'+message);
 const schema={type:'object',properties:{[field]:reportSchema.properties[field]},required:[field],additionalProperties:false};
 const context={targets,validationError:message,field,previousValue:rejected.body[field],coverage:rejected.body.coverage,relatedFacts:outputs.map(d=>({id:d.id,coverage:d.body.coverage,evidenceIds:d.body.evidenceIds})),instruction:'仅修字段结构，不引入新金融事实、金额、投资动作或新来源；若现有产物不足以补齐，保留缺项并报错，不虚构。'};
 const patch=await runtime.call(run,{id:id(),type:'report_metadata_repair',role:'director',goal:'仅修复一个报告字段：'+field+'。不联网，不重写全文；所有实质判断仍须交独立复核。'},{schema,context,signal,web:false});
 const repaired=saveDocument(runtime.db,'report_revision',run.id,{...rejected.body,[field]:patch.body[field],previousReportId:rejected.id,repairOutputId:patch.id});
 recordEvent(runtime.db,run.id,null,'format_repaired',{field,previousReportId:rejected.id,reportId:repaired.id,outputId:patch.id});return repaired;
}
