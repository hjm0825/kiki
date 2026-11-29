import {priorRiskPages} from './team-evidence-handoff.mjs';
import {holdingBrief} from './holding-brief.mjs';
import {reviseIndustryBody,revisionSchema,composeHoldingConditions,completedIndustryPatch} from './team-industry-revision.mjs';
import {validateProfessional} from './team-professional-standards.mjs';
import {evidenceLinks} from './team-source-links.mjs';
import {id,now,today,assert,hash} from './core.mjs';
import {document,saveDocument,recordEvent} from './team-domain.mjs';
import {reviewSchema} from './team-research-contract.mjs';
import {captureObservations} from './team-observations.mjs';
const s={type:'string'},ss={type:'array',items:s},obj=p=>({type:'object',properties:p,required:Object.keys(p),additionalProperties:false});
const base={conclusion:s,body:s,evidenceIds:ss,uncertainties:ss};
const researchSchema=obj(base);
const industryResearchSchema=obj({...base,selectedIndustries:ss,changeScope:{type:'string',enum:['initial','unchanged','local','reselect','unknown']}});
export const industrySchema=obj({...base,asOf:s,coverageFrom:s,coverageTo:s,coverageNote:s,selectionReason:s,changeReason:s,alternatives:{type:'array',items:obj({name:s,reason:s,evidenceIds:ss})},industries:{type:'array',items:obj({key:s,name:s,maturity:{type:'string',enum:['early','validating','established']},selectionReason:s,conclusion:s,change:s,tension:s,dominantForce:s,alternativeExplanation:s,evidenceWeight:s,supplyDemand:s,policyTransmission:s,profitDistribution:s,expectations:s,portfolioImpact:s,counterEvidence:s,nextCheck:s,evidenceIds:ss,events:{type:'array',items:obj({date:s,title:s,fact:s,impact:s,timing:s,evidenceIds:ss})},exposures:{type:'array',items:obj({name:s,code:s,kind:{type:'string',enum:['company','fund','index']},relationship:s,evidenceIds:ss})}})}});
// ISO dates compare in digit order. Encode the cutoff without restricting how
// far back a partially covered window may end.
export function coverageDateThrough(asOf){
 const alternatives=[asOf];
 for(let i=0;i<asOf.length;i++){
  const digit=Number(asOf[i]);
  if(!(digit>0))continue;
  const lower=digit===1?'0':'[0-'+(digit-1)+']';
  alternatives.push(asOf.slice(0,i)+lower+asOf.slice(i+1).replace(/\d/g,'[0-9]'));
 }
 return {type:'string',pattern:'^(?:'+alternatives.join('|')+')$'};
}
// Retry the industry author in place if a specific exposure still lacks a verified reference.
// Research, the first holding action and subsequent independent review keep their existing versions.
export async function authorIndustryDraft(runtime,run,task,options){
 try{return await runtime.call(run,task,options);}
 catch(error){
  const paths=error.issues;
  if(options.signal?.aborted||!error.rawDocumentId||!paths?.length||!paths.every(i=>i.path.length===6&&i.path[0]==='industries'&&i.path[2]==='exposures'&&i.path[4]==='evidenceIds'))throw error;
  const correction={rawDocumentId:error.rawDocumentId,issues:paths,instruction:'按原稿逐项改正所列暴露关系的证据编号，核对原件和关系。不能证实的映射撤回，并同步撤回正文中依赖它的断言。其余判断沿用原稿。'};
  recordEvent(runtime.db,run.id,task.id,'industry_citation_redraft',correction);
  return runtime.call(run,{...task,id:id()},{...options,context:{...options.context,citationCorrection:correction}});
 }
}

export function industryOverview(db){const pointer=db.get('team_industry_current','main'),d=pointer?document(db,pointer.reportId):null;const job=db.list('team_industry_job').at(-1);return {report:d?{id:d.id,created:d.created,...d.body}:null,status:job?.status||'never',lastError:job?.error||null,activeRunId:job&&job.status!=='completed'?job.runId:null};}
export function industryDue(db,run){const p=industryOverview(db).report;if(!p||p.asOf!==(run.snapshot.businessDate||today())||run.forceRefresh)return true;const entities=new Set([...p.industries.flatMap(i=>[i.key,i.name,...i.exposures.map(e=>e.code)]),...p.alternatives.map(a=>a.name)]);return db.list('team_observation').some(i=>i.status==='refuted'&&entities.has(i.entity)&&i.lastCheckedAt>p.created);}
export function validateIndustry(db,b,previous,asOf){
 assert(b.asOf===asOf&&b.coverageFrom&&b.coverageFrom<=b.coverageTo&&b.coverageTo<=asOf&&b.coverageNote?.trim(),'行业覆盖日期或说明缺失');for(const k of ['coverageFrom','coverageTo'])assert(/^\d{4}-\d{2}-\d{2}$/.test(b[k])&&!Number.isNaN(Date.parse(b[k])),'行业覆盖日期无效');
 assert(b.industries?.length===3&&new Set(b.industries.map(i=>i.key)).size===3&&new Set(b.industries.map(i=>i.name)).size===3,'重点行业须为三个不同对象');
 const refs=ids=>assert(ids?.length&&ids.every(x=>document(db,x)),'行业判断缺少归档证据');refs(b.evidenceIds);assert(b.conclusion?.trim()&&b.selectionReason?.trim(),'行业选择缺少依据');
 if(!previous)assert(b.alternatives?.length>=2,'首次选择须比较未入选候选');for(const a of b.alternatives||[]){assert(a.name&&a.reason,'候选比较缺理由');refs(a.evidenceIds);}
 if(previous&&previous.industries.map(x=>x.key).sort().join('|')!==b.industries.map(x=>x.key).sort().join('|'))assert(b.changeReason?.trim(),'更换行业必须说明新事实和取舍');
 for(const i of b.industries){for(const k of ['name','key','selectionReason','conclusion','change','tension','dominantForce','alternativeExplanation','evidenceWeight','supplyDemand','policyTransmission','profitDistribution','expectations','portfolioImpact','counterEvidence','nextCheck'])assert(i[k]?.trim(),'行业研究缺少'+k);assert(['early','validating','established'].includes(i.maturity),'行业成熟度无效');refs(i.evidenceIds);for(const e of i.events){assert(/^\d{4}-\d{2}-\d{2}$/.test(e.date)&&e.date<=asOf&&e.fact&&e.impact&&e.timing,'行业事件缺日期/传导/时间');refs(e.evidenceIds);}for(const e of i.exposures){assert(e.name&&e.code&&e.relationship,'行业暴露缺少身份与关系');refs(e.evidenceIds);}}
 return b;
}
export async function ensureIndustryReview(runtime,run,signal,{refresh=false}={}){const db=runtime.db;let job=db.get('team_industry_job',run.id);if(job?.publishedId){const published=document(db,job.publishedId);await captureObservations(runtime,run,[published],signal);if(job.status!=='completed')db.put('team_industry_job',{...job,status:'completed',error:null});return published;}const previous=industryOverview(db).report;if(!job&&!refresh&&!industryDue(db,run)){recordEvent(db,run.id,null,'industry_review_reused',{reportId:previous.id,asOf:previous.asOf});db.put('team_run',{...db.get('team_run',run.id),industryReportId:previous.id});return document(db,previous.id);}
 if(job?.status==='needs_evidence')job={...job,round:0,reportId:null,recoveryAttempt:(job.recoveryAttempt||0)+1};
 job=job||{id:run.id,runId:run.id,started:now(),previousReportId:previous?.id||null};db.put('team_industry_job',{...job,status:'running',error:null});
 const prior=job.previousReportId?document(db,job.previousReportId)?.body:null;const asOf=run.snapshot.businessDate||today();
 const checkHoldings=run.workflowVersion>=6&&run.intent==='holding_check';
 const dates={asOf:{type:'string',enum:[asOf]},coverageTo:coverageDateThrough(asOf)};
 const deliverySchema=obj({...industrySchema.properties,...dates,...(checkHoldings?{actionGaps:{type:'array',items:obj({code:s,question:s,deadline:s,consequence:s,evidenceIds:ss})}}:{})});
 const ctx={previousAction:checkHoldings?document(db,run.actionSummaryId)?.body:null,workflowDelivery:{"observationWriteStage":"after_content_acceptance","reviewScope":"本次独立挑战验收精确行业报告的金融内容、研究取舍和观察承诺质量；不等于整体运行已经结束。","observationResponsibility":"岗位模型只能读证据，不拥有权威观察写入工具。程序在精确稿accepted后保存行业报告，随即等待captureObservations将承诺接续至权威观察记录。","completionRequirement":"观察实际保存与回读、正式页面核验仍是整体交付条件。未执行后置写入前，任何岗位稿不得宣称已保存或整体完成。派生研究表不等于权威观察记录。"},request:run.message,asOf,coverageFrom:prior?.coverageTo||asOf,snapshot:run.snapshot,previous:prior,scopeNote:'选择并持续跟踪三个最值得深入的行业。关注6—12个月产业变化，兼顾长期早期线索。研究价值不等于立即买入。首次至少比较五个候选；不固定旧AI/半导体/电网名单。日常集中重要变化，未运行日期补查重要事件，覆盖不足如实说明。凡用累计销量、出货、装机或合同规模解释本期变化，先核对上一期及更早的同口径公开记录，分别标明资料发布日期与实际发生期间。仅能证实累计值时，写明本期增量未知。把经营归因对应到原件的具体指标，区分需求、利润与交付；为入选和候补方向保留足以改变排序的证据节点，区分合同、实际交付及到账。'};
 const phase=async(key,role,goal,context=ctx,schema=researchSchema,web=true)=>{const old=db.get('team_industry_job',run.id);if(old[key])return document(db,old[key]);const out=await runtime.call(run,{id:id(),type:'industry_'+key,role,goal},{schema,context,signal,web});db.put('team_industry_job',{...db.get('team_industry_job',run.id),[key]:out.id});return out;};
 const supplement=async challenge=>{if(!challenge||challenge.body.disposition==='accepted')return;for(const [index,req] of (challenge.body.requests||[]).entries()){assert(['researcher','strategist','evidence'].includes(req.role)&&req.question&&req.nextPath,'行业退回缺具体取证路径');const j=db.get('team_industry_job',run.id),key=hash([challenge.id,index,j.recoveryAttempt||0]);if(j.supplementRequests?.[key])continue;const out=await runtime.call(run,{id:id(),type:'industry_supplement',role:req.role,goal:'仅补齐这项具体退回，保留已有原件和有效计算；若仍不可得说明实际原因：'+req.question+'；下一路径：'+req.nextPath},{schema:researchSchema,context:{...ctx,report:document(db,challenge.body.reportId),challenge},signal,web:true});const latest=db.get('team_industry_job',run.id);db.put('team_industry_job',{...latest,supplementIds:[...(latest.supplementIds||[]),out.id],supplementRequests:{...latest.supplementRequests,[key]:out.id}});}};
 try{
  const research=await phase('researchId','researcher',prior?'更新三个重点行业，从上次覆盖截止日补查重要事实。比较供需、政策兑现、竞争和利润分配、市场预期；指出新增证据改变什么判断。没有变化不凑新闻；重大新证据才建议换行业并解释被替换者。':'比较至少五个候选行业，提出最值得集中研究的三个及未选理由。完成真实原件研究：供需与产能、竞争、政策具体传导、上下游利润和时滞、预期已反映程度、6—12个月潜力、反例和验证条件。区分早期线索与兑现成熟机会，核实代表公司/指数/基金暴露，不给买入许可。',{...ctx,outputContract:'selectedIndustries列三个实际选择的行业名称。changeScope为initial/unchanged/local/reselect/unknown：日常unchanged需要当前来源核查，缺来源必须unknown，首次initial。'},industryResearchSchema);
  const selected=research.body.selectedIndustries||prior?.industries.map(i=>i.name)||['国内行业6—12个月机会与风险'];
  if(research.body.selectedIndustries)assert(selected.length===3&&new Set(selected).size===3,'研究员须明确三个重点行业');
  const checkRisk=()=>phase('priorId','risk','根据原件和账本独立评估本次行业研究范围的产业变化风险及组合共同冲击。不读研究结论，主动取证；检查政策宣布与实际兑现、产能过剩、利润流向、预期透支、产品暴露的证据薄弱处。',{request:run.message,asOf,snapshot:run.snapshot,targets:selected,scopeNote:ctx.scopeNote,independentPrior:true,currentEvidence:db.db.prepare("SELECT id,body FROM team_documents WHERE kind='source' AND instr(body,?)>0").all(run.id).map(d=>({documentId:d.id,url:JSON.parse(d.body).url}))});
  const reusableStrategy=prior&&research.body.changeScope==='unchanged'&&prior.industries.map(i=>i.name).sort().join('|')===[...selected].sort().join('|')&&prior.strategyId?document(db,prior.strategyId):null;
  const makeStrategy=()=>reusableStrategy||phase('strategyId','strategist','根据研究解释行业机会与现有持仓/计划的重叠和间接影响，比较继续观察与进一步标的研究的条件。只在有充分证据时提出调整研究优先级；不能自动分配预算、采纳或改纪律。',{...ctx,research});
  let risk,strategy;
  if(run.workflowVersion>=6&&runtime.concurrency>1){
   const results=await Promise.allSettled([checkRisk(),makeStrategy()]);
   const failure=results.find(r=>r.status==='rejected');if(failure)throw failure.reason;
   [risk,strategy]=results.map(r=>r.value);
  }else{risk=await checkRisk();strategy=await makeStrategy();}
  if(reusableStrategy){db.put('team_industry_job',{...db.get('team_industry_job',run.id),strategyId:strategy.id,strategyReused:true});recordEvent(db,run.id,null,'industry_strategy_reused',{documentId:strategy.id,reason:'当前核查无实质变化，复用有效组合适配'});}
  let report,challenge;
  for(let round=db.get('team_industry_job',run.id).round||0;round<3;round++){
   const stored=db.get('team_industry_job',run.id);report=stored.reportId?document(db,stored.reportId):null;challenge=stored.challengeId?document(db,stored.challengeId):null;
   if(!report)await supplement(challenge);
   const priorChallenge=challenge||document(db,stored.previousChallengeId||'');
   const baseDraft=priorChallenge?document(db,priorChallenge.body.reportId):null;
   // Supplements can have completed just above; read their committed IDs after dispatch.
   const latestSupplements=(db.get('team_industry_job',run.id).supplementIds||[]).map(x=>document(db,x));
   if(!report){
    if(run.workflowVersion>=6&&baseDraft&&challenge){
     const savedPatch=completedIndustryPatch(db,run.id,baseDraft.id,challenge.id,latestSupplements);
     if(savedPatch)recordEvent(db,run.id,null,'industry_patch_reused',{baseId:baseDraft.id,patchId:savedPatch.id});
     const patch=savedPatch||await runtime.call(run,{id:id(),type:'industry_revision',role:'director',goal:'逐项回应退回意见。在baseReport精确版本上只改必要的原有字符串和对应引文，联动摘要、行业变化和后续观察。已发布的持仓条件由系统按精确版本附入，正文只写本轮增量。path相对于baseReport.body，如/conclusion、/body、/industries/0/change，数组下标从0开始。baseReportId用baseReport.id。需增加或删除对象、改行业名单或无法准确定位时填fullRewrite。完整稿还会独立复审。'},{schema:revisionSchema,context:{asOf,baseReport:baseDraft,challenge,supplements:latestSupplements},signal,web:false});
     try{
      const fields=new Set([...Object.keys(deliverySchema.properties),'professionalChecks']);
      const merged=reviseIndustryBody(baseDraft,patch.body,fields);
      validateIndustry(db,merged,prior,asOf);
      if(merged.professionalChecks)validateProfessional(merged,'director');
      for(const edit of patch.body.citationEdits)assert(edit.evidenceIds.every(ref=>document(db,ref)),'修订引用无效');
      report=saveDocument(db,'industry_draft',run.id,{...merged,authorTaskId:patch.body.authorTaskId,rawDocumentId:patch.body.rawDocumentId,baseReportId:baseDraft.id,revisionDocumentId:patch.id});
      recordEvent(db,run.id,null,'industry_draft_patched',{baseId:baseDraft.id,reportId:report.id,patchId:patch.id,paths:[...patch.body.textEdits,...patch.body.citationEdits].map(e=>e.path)});
     }catch(error){recordEvent(db,run.id,null,'industry_full_revision_required',{baseId:baseDraft.id,patchId:patch.id,reason:error.message});}
    }
    if(!report)report=await authorIndustryDraft(runtime,run,{id:id(),type:'industry_synthesis',role:'director',goal:'向新手交付三个重点行业的深入研判：结论和变化在先，解释竞争力量、主导方及证据权重、具体政策与供需传导、利润分配与时间、预期/价格是否已反映、组合影响、最强反例及后续验证。正文通俗但不浅。industries恰好三个，key沿用稳定名称；首次列至少两个未选候选及原因。事件仅列真正重要的新事实，没有则为空。exposures给经核实身份与关系的代表公司/基金，逐项从实际读取的原件或sourceIndex完整复制证据编号。取不到则为空并说明。changeReason仅更换名单必填。coverageFrom/To写截至输入asOf当日已经公开、实际核查的事实区间。联网检索或补读可晚于asOf。coverageNote分清检索日、披露日和事件日；asOf之后才发布的资料不得用来支撑当时判断。实际覆盖不足如实写明。初次以6—12个月观点建立基线。修订必须回应challenge。查仓的actionGaps只写本轮新证据可能推翻刚交付的具体持仓动作，逐代码写核查条件、时点、会改变哪项操作和证据。既有纪律、行业常规观察及不影响操作的缺口均不重复，通常为空。'},{schema:deliverySchema,context:{...ctx,research,risk,strategy,challenge,baseDraft,supplements:latestSupplements},signal,web:false});validateIndustry(db,report.body,prior,asOf);
    if(checkHoldings){const codes=new Set([...run.snapshot.positions,...(run.snapshot.currentPlan?.lines||[])].map(p=>p.code));for(const g of report.body.actionGaps||[])assert(codes.has(g.code)&&g.question?.trim()&&g.deadline?.trim()&&g.consequence?.trim()&&g.evidenceIds?.length&&g.evidenceIds.every(ref=>document(db,ref)),'行业行动待核项缺少实际持仓、条件或证据');}
    if(checkHoldings&&run.actionSummaryId){
     const discipline=run.disciplineId&&document(db,run.disciplineId);
     const composed=composeHoldingConditions(report,document(db,run.actionSummaryId),run.disciplineId,discipline&&holdingBrief(discipline.body));
     if(composed!==report)report=saveDocument(db,'industry_draft',run.id,{...composed.body,authoredReportId:report.id});
    }
    db.put('team_industry_job',{...db.get('team_industry_job',run.id),reportId:report.id,round,challengeId:null,previousChallengeId:priorChallenge?.id||null});}
   if(!challenge||challenge.body.reportId!==report.id){const out=await runtime.call(run,{id:id(),type:'industry_challenge',role:'risk',goal:'审查精确行业最终稿。holdingConditions是精确稿内由程序从已发行动摘要附入的原文。核对行业正文是否与其冲突，且新增行业证据若会改变操作须逐项升级。已有条件的完整性可直接审该节。先核对全部会改变持仓操作的条件、修订处及其跨段影响、实质反例。priorRiskPages只记录本岗前次实际读过的同版本页段，相同事实和原件可以沿用这些查阅记录；有新证据、不同口径、未读页或结论变化须打开原件核实。对整版独立给出裁决。不能仅凭标题齐全通过；核对来源/日期、候选比较、真实驱动力、竞争解释、已计价预期的依据、产业链利润时滞和反例，以及新手能否读懂。accepted必须已能交付且requests为空。参考workflowDelivery区分本稿内容验收与随后程序负责的观察落盘：检查观察承诺完整、可执行及原观点不覆盖，不要求无写入权限的岗位先完成后置写入；若正文冒称已保存则退回，整体任务仍须等待真实保存和回读后完成。缺项给责任人和具体下一取证路径。'},{schema:reviewSchema,context:{...ctx,prior:risk,research,strategy,report,priorRiskPages:priorRiskPages(db,run.id,priorChallenge||risk),previousChallenge:priorChallenge?.body.reportId!==report.id?priorChallenge:null,supplements:latestSupplements,revision:report.body.revisionDocumentId?document(db,report.body.revisionDocumentId):null},signal,web:true});challenge=saveDocument(db,'challenge',run.id,{...out.body,reportId:report.id,priorId:risk.id});db.put('team_industry_job',{...db.get('team_industry_job',run.id),challengeId:challenge.id});}
   if(challenge.body.disposition==='accepted'){assert(!challenge.body.requests?.length,'行业审查通过仍有未解决问题');break;}
   recordEvent(db,run.id,null,'industry_draft_returned',{reportId:report.id,challengeId:challenge.id,round,requests:(challenge.body.requests||[]).map(r=>({role:r.role,question:r.question,nextPath:r.nextPath}))});
   if(round===2){db.put('team_industry_job',{...db.get('team_industry_job',run.id),status:'needs_evidence',error:challenge.body.conclusion});return null;}

   db.put('team_industry_job',{...db.get('team_industry_job',run.id),reportId:null,round:round+1});
  }
  validateIndustry(db,report.body,prior,asOf);const published=saveDocument(db,'industry_review',run.id,{...report.body,industries:report.body.industries.map(i=>({...i,sources:evidenceLinks(db,[...i.evidenceIds,...i.events.flatMap(e=>e.evidenceIds),...i.exposures.flatMap(e=>e.evidenceIds)])})),sources:evidenceLinks(db,report.body.evidenceIds),reportId:report.id,challengeId:challenge.id,priorId:risk.id,researchId:research.id,strategyId:strategy.id,previousReportId:job.previousReportId,qualityStatus:'reviewed'});
  db.atomic(()=>{db.put('team_industry_current',{id:'main',reportId:published.id,asOf});db.put('team_industry_job',{...db.get('team_industry_job',run.id),status:'completed',publishedId:published.id,completedAt:now()});db.put('team_run',{...db.get('team_run',run.id),industryReportId:published.id});});recordEvent(db,run.id,null,'industry_review_published',{documentId:published.id,keys:published.body.industries.map(i=>i.key)});await captureObservations(runtime,run,[published],signal);return published;
 }catch(e){db.put('team_industry_job',{...db.get('team_industry_job',run.id),status:'failed',error:e.message});recordEvent(db,run.id,null,'industry_review_failed',{error:e.message});throw e;}
}
