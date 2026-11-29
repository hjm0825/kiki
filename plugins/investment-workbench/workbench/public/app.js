function verificationEvidenceDateHTML(c){const d=c.evidenceDate;if(!d)return '';if(d.status==='not_applicable')return '';return '<p><strong>实际完整数据日期：'+esc(d.asOf||'尚无完整数据')+'</strong> · 核验日期：'+esc(d.requestedAsOf)+'</p>'+(d.status==='latest_complete'?'<p class="notice">当天数据待确认：'+esc(d.pendingReason)+'；上方结论仅适用于 '+esc(d.asOf)+'。</p>':d.status==='unavailable'?'<p>'+esc(d.pendingReason)+'</p>':'');}
function verificationContinuationKeys(session){return session?.status==='outdated'?null:(session?.targets||[]).filter(t=>(!['completed','completed_with_pending','needs_input'].includes(t.status)&&!(['blocked','cancelled'].includes(t.status)&&t.awaitingSourceUpdate))||t.accountInputsChanged).map(t=>t.key);}
function verificationGapsHTML(gaps=[]){
 const groups=[['freshness','当天数据待确认 · 其余项目正常核验'],['public','公开证据待补齐'],['account','账户核对项 · 以各项适用时点为准'],['numeric','数值核查待处理'],['optional','可选补充 · 不影响本轮收尾'],['unclassified','阶段报告待复核项']];
 return groups.map(([key,title])=>{const items=gaps.filter(g=>{const category=g.category||(g.requiredFor==='optional_precision'?'optional':g.cause==='numeric'?'numeric':g.cause==='freshness'?'freshness':'unclassified');return key==='public'?!['account','numeric','optional','freshness','unclassified'].includes(category):category===key;});return items.length?'<h3>'+title+'</h3>'+items.map(g=>'<section class="rule-block"><strong>'+esc(g.topic)+'</strong><p>'+esc(g.impact)+'</p><p>'+esc(g.nextStep)+'</p></section>').join(''):'';}).join('');
}
function verificationNumericForm(key){
 if(['queued','running'].includes(state.verification?.latest?.status))throw new Error('请完成或停止本轮后核对并继续');
 const report=state.verification?.latest?.numeric,workspace=mode;
 if(!report)throw new Error('缺少数值核查记录，请重新核验');
 modal('核对实际流水与设置','<p>请先在原交易平台核对：截至 '+esc(state.discipline?.today||date())+' 的投入、赎回、分红、红利再投和待确认申请是否都已录入。</p><p>有遗漏请先到“持仓与流水”补录；缺正式净值需等待数据，规则不一致需核对设置。确认流水不会替代这些缺项，也不会自动延长历史确认。</p>'+button('查看持仓与流水','verification-open-holdings')+'<label class="check-label"><input type="checkbox" name="confirmed" required>我已核对实际账户，所有流水和待确认申请均已录入。</label>',async f=>{
  if(mode!==workspace)throw new Error('账本已切换，请重新核对');
  if(f.confirmed!=='on')throw new Error('请先核对实际账户');
  await api('/discipline/confirm-ledger',{signature:report.signature,through:state.discipline?.today||date()});
  await startVerification([key]);
 },{submit:'保存核对结果并继续'});
}


function verificationPanel(){
 const v=state.verification||{},session=v.latest,targets=v.targets||[];
 const labels={not_started:'尚未核验',queued:'排队中',preparing:'整理已存原件',running:'核验与自动补证中',completed:'核验已完成',completed_with_pending:'已按完整日期核验；当天数据部分待确认',completed_with_gaps:'本次结束，仍有具体缺项',blocked:'公开证据仍有缺项',needs_input:'公开证据已齐，账户项待核对',failed:'核验失败',cancelled:'已停止',interrupted:'已中断',outdated:'资料已变化'};
 const active=session&&['queued','running'].includes(session.status);
 const continuation=verificationContinuationKeys(session),onlyAccount=session?.status==='completed_with_gaps'&&session.targets.every(t=>['completed','needs_input'].includes(t.status))&&session.targets.every(t=>!t.incomplete&&!t.publicGaps?.length&&!t.numericGaps?.length);
 const sessionLabel=onlyAccount?'公开核验完成；另有账户核对项':labels[session?.status]||session?.status;
 const displayed=targets.map(target=>{const running=session?.targets?.find(t=>t.key===target.key),result=(v.results||[]).filter(r=>r.targetKey===target.key).at(-1);if(running&&running.status!=='cancelled')return running;return {...result,...target,status:result?.outdated?'outdated':result?.status||running?.status||'not_started',savedAfterStop:running?.status==='cancelled'&&!!result,activity:result?(running?.status==='cancelled'?'后续补查已停止；已保存结果：':'上次核验：')+dt(result.created):running?.activity||'尚未核验',attempts:null};});
 return panel('统一核验 · 持仓与候选','<p>一次检查全部适用条件，逐项采用最新公开且完整的数据日期并标清。缺少当天数据仅将该项当天状态列为待确认，其余项目继续核验并保存。本人核对过的账户条件在此补充，无需再转问助手。</p>'+
 '<div class="actions">'+button('一键核验全部','verification-start','','primary')+(active?button('停止本轮','verification-cancel',session.id):session&&(continuation===null||continuation.length)?button('继续可自动补查项','verification-continue',session.id):'')+'</div>'+
 (session?'<p>'+badge(sessionLabel,active?'':session.status==='completed'?'':'warn')+' · '+dt(session.created)+' · '+session.targets.filter(t=>!['queued','preparing','running'].includes(t.status)).length+' / '+session.targets.length+' 项已处理</p>'+
 table(['标的','进度','证据与缺项','操作'],displayed.map(t=>[esc(t.name)+'<div class="asset-code">'+esc(t.code)+'</div>',esc((t.savedAfterStop?'已保存结果：':'')+(t.status==='blocked'&&t.awaitingSourceUpdate?'等待外部资料更新':labels[t.status]||t.status))+'<div class="asset-code">'+esc(t.status==='needs_input'?'公开核验已保存；账户项见详情':t.activity||'')+(t.attempts==null?'':' · 第'+t.attempts+'步')+'</div>',(t.archive?'已接入 '+t.archive.sources+' 份保留原件；':'')+(t.checks?.length||0)+' 项结论'+(t.error?'<p>'+esc(t.error)+'</p>':'')+(t.gaps?.length?'<p>'+esc(t.gaps.filter(g=>g.requiredFor!=='optional_precision').map(g=>(g.categoryLabel?'【'+g.categoryLabel+'】':'')+g.topic).join('；'))+'</p>':''),button('查看逐项结果','verification-detail',t.key)+(!active&&t.numericGaps?.length?button('核对流水与设置','verification-numeric',t.key):'')+(!active&&t.inputGaps?.length?button('补充账户信息','verification-input',t.key):'')]))+(session.reason?'<p>'+esc(session.reason)+'</p>':''):
 '<p>当前范围：'+targets.filter(t=>t.type==='holding').length+' 只持仓、'+targets.filter(t=>t.type==='candidate').length+' 个候选。</p>')+
 '<p class="disclosure">核验完成表示已逐项处理，不等于所有条件满足。结果保留来源、日期和缺项，不自动改交易规则或下单。</p>');
}
async function startVerification(keys=null){
 const v=await api('/verification/start',{keys});
 if($('#dialog').open)close();
 await load(false);navigate('analysis');
 toast(v.reused?'当前已有核验任务，正在显示进度':'统一核验已启动，会自动逐项补查并保存');
}
function verificationTarget(key){
 return state.verification?.latest?.targets?.find(t=>t.key===key)||state.verification?.targets?.find(t=>t.key===key);
}
function verificationDetail(key){
 const target=verificationTarget(key);if(!target)throw new Error('该核验对象已不存在');
 const latest=(state.verification.results||[]).filter(r=>r.targetKey===key).at(-1),job=(state.jobs||[]).find(j=>j.id===target.currentJobId),draft=job?.decision?.report;
 const result=draft?{...draft.parsed,summary:draft.summary,numeric:state.verification.latest?.numeric?.rows?.find(r=>r.positionId===target.positionId)}:latest||target;
 const checks=result.checks||[],gaps=result.gaps||[];
 modal(target.name+' · 逐项核验',(target.status==='cancelled'&&latest?'<p class="notice">后续补查已停止。下方保留已经完成并保存的报告，不表示原报告被撤销。</p>':'')+(draft?'<p class="notice">本轮阶段结果已经保存，正在继续复核；以下尚非本轮最终结论。</p>':target.currentJobId?'<p class="notice">本轮仍在处理；以下显示上次保存结果，不能当作本轮状态。</p>':'')+'<p>结果时间：'+dt(draft?job.decision.publishedAt||job.created:latest?.created)+'；来源与日期以各项为准。</p>'+
 (result.awaitingSourceUpdate?'<p class="notice">本轮可取得的材料已处理，仍有列明的外部输入未取得。没有新输入时不会自动重复相同研究；取得新资料后可重新核验。此状态不表示条件通过。</p>':'')+
 (result.incomplete?'<p class="notice">本轮复核尚未完成，以下保留阶段或历史结论。已保存的账户补充不会丢失；旧缺项需要经过本轮复核更新，不能把旧报告当作再次要求填写。</p>':'')+
 (result.accountInputsChanged?'<p class="notice">新账户确认已保存。以下报告生成时尚未包含该补充，账户缺项是旧结论；更新核验时会使用已存信息，无需重复填写。</p>':'')+
 (result.outdated?'<p class="notice">保存此结果后持仓或约定有变化，请重新核验；下面保留历史日期与结论。</p>':'')+
 (result.numeric?'<section class="notice"><strong>数值核查与操作步骤</strong><p>正式净值：'+esc(result.numeric.nav)+'；日期：'+esc(result.numeric.navDate)+'；观察期收益：'+(result.numeric.changePercent==null?'待核实':result.numeric.changePercent.toFixed(2)+'%')+'</p><p>'+esc(result.numeric.action)+'</p><p>'+esc(result.numeric.takeProfit?.action||'')+'</p>'+'</section>':'')+
 (result.summary?'<div class="report">'+esc(result.summary)+'</div>':'<p>正在整理证据，已保存的结果会自动出现。</p>')+
 (result.decision?'<section class="rule-block"><h3>本次判断</h3><p>'+esc(result.decision.stance)+' · '+esc(result.decision.horizon)+'</p></section>':'')+
 ((result.priorities||[]).length?'<h3>接下来的操作</h3>'+result.priorities.map(p=>'<section class="rule-block"><strong>'+esc(p.title)+'</strong><p>'+esc(p.action)+'</p><p>何时重新判断：'+esc(p.reconsiderWhen)+'</p></section>').join(''):'')+
 table(['条件','结论','依据日期 / 口径与局限'],checks.map(c=>[esc(c.question),esc(({met:'满足',not_met:'不满足',unresolved:'待核实',recorded:'已记录'})[c.result]||c.result)+'<p>'+esc(c.answer)+'</p>',verificationEvidenceDateHTML(c)+esc(c.scope)+(c.evidenceLevel==='local_record'?'<p>依据：本地保存的约定或本人确认信息，以所列日期和范围为准。</p>':'')+'<p>'+esc(c.limitation)+'</p>']))+
 verificationGapsHTML(gaps)+
 '<h3>已保存的事实与来源</h3>'+table(['事实','日期','来源'],(result.facts||[]).map(f=>[esc(f.claim),esc(f.asOf),(f.sourceUrls||[]).filter(url=>/^https?:\/\//.test(url)).map(url=>'<a href="'+esc(url)+'" target="_blank" rel="noopener">原始来源</a>').join(' · ')]))+
 (target.numericGaps?.length?button('核对流水与设置','verification-numeric',key):'')+
 (result.inputGaps?.length?button('补充账户信息并继续','verification-input',key,'primary'):'')+
 button('只核验这个标的','verification-start',key),null,{wide:true});
}
function verificationInputForm(key){
 if(['queued','running'].includes(state.verification?.latest?.status))throw new Error('本轮仍在核验，请完成或停止后补充资料并继续');
 const target=verificationTarget(key);if(!target)throw new Error('该对象已不存在');
 const old=(state.verification.inputs||[]).filter(e=>e.targetKey===key).at(-1),workspace=mode;
 modal(target.name+' · 补充账户信息','<p>只填写你已在原账户核对的信息，例如申购状态、最低金额、限额、实际费率。未核对的内容保留未知。</p>'+
 field('核对日期','asOf',date(),{type:'date',required:true})+field('已核对的信息','note',old?.note||'',{area:true,required:true})+
 '<label class="check-label"><input type="checkbox" name="confirmed" required>已在原账户核对以上信息；此保存不代表下单。</label>',async f=>{
  if(mode!==workspace)throw new Error('账本已切换，请重新打开该对象');
  await api('/verification/input',{targetKey:key,asOf:f.asOf,note:f.note,confirmed:f.confirmed==='on'});
  await startVerification([key]);
 },{submit:'保存并继续核验'});
}

async function candidateReviewForm(arg){
 const [planId,lineIndex]=String(arg).split(':'),workspace=mode;
 const c=await api('/plans/candidate-review',{planId,lineIndex:Number(lineIndex)});
 const checks=c.previous?.checks||[];
 const historical=checks.length?'<details class="rule-block"><summary>查看上次逐项结果 · '+dt(c.previous.finished||c.previous.created)+'（不是本次实时核验）</summary><p class="disclosure">报告包含优先档与参考指标，不是每项都属于买入门槛；以本页已保存条件为准。</p>'+
 table(['核验项','历史结论','日期 / 口径与限制'],checks.map(x=>[esc(x.question),esc(({met:'满足',not_met:'不满足',unresolved:'待核实',unknown:'待核实',recorded:'已记录'})[x.result]||x.result)+'<p>'+esc(x.answer)+'</p>',esc(x.scope)+'<p>'+esc(x.limitation)+'</p>']))+
 button('查看上次完整报告','job-result',c.previous.id)+'</details>':'<p class="notice">没有可用的同候选历史结果，本次将按保存的条件重新取证。</p>';
 modal(c.name+' · 核验买入条件','<div class="notice">“未达标”和“缺证据”要分开：未达标需要等待条件变化；缺证据需要补齐后再判断。反复核验不会自动把条件改成满足。</div><h3>已保存的买入条件</h3><div class="report">'+esc(c.entryConditions)+'</div><p class="disclosure">'+esc(c.note)+'</p>'+historical+
 '<p>本次会更新日期敏感的数据，复用已有证据并补查缺项。支付宝实时申购条件须在产品页核对，平台不能代替你读取登录后的账户。</p>'+
 field('新的资料链接或渠道信息（可留空）','additionalEvidence','',{area:true})+
 '<p class="disclosure">点击后启动研究，结果保存在“研究分析”。不会放宽条件、增加持仓或下单。</p>',async f=>{
  if(mode!==workspace)throw new Error('账本已切换，请重新打开候选');
  const job=await api('/plans/candidate-recheck',{planId:c.planId,lineIndex:c.lineIndex,additionalEvidence:f.additionalEvidence||''});
  close();await load();navigate('analysis');if(job.status==='completed')jobResult(job);
  toast(job.reused?'已找到对应的近期核验任务':'已开始按保存条件重新核验');
 },{wide:true,submit:'开始重新核验'});
}

const jobSelections=new Map(),takeProfitDisclosure={};
function historySelection(){
 if(!jobSelections.has(mode))jobSelections.set(mode,new Set());
 return jobSelections.get(mode);
}
function canSelectHistoryJob(job){
 return !['running','queued'].includes(job.status)&&!(state.jobs||[]).some(j=>j.input?.assistantAction?.jobId===job.id&&['running','queued'].includes(j.status));
}
function historySelectionToolbar(){
 const selected=historySelection(),eligible=(state.jobs||[]).filter(canSelectHistoryJob);
 for(const id of selected)if(!eligible.some(j=>j.id===id))selected.delete(id);
 return '<div class="history-toolbar actions">'+button('全选可删除记录','jobs-select-all')+button('取消选择','jobs-select-none')+'<span id="jobs-selected-count">已选 '+selected.size+' 条</span>'+button('删除所选记录','jobs-delete-selected','','danger small')+'<span class="disclosure">每批最多500条；运行中的任务不可选。删除后可恢复。</span></div>';
}
function updateHistorySelection(){
 const selected=historySelection();
 $$('[data-action="job-select"]').forEach(el=>{el.checked=selected.has(el.dataset.id);});
 const count=$('#jobs-selected-count');if(count)count.textContent='已选 '+selected.size+' 条';
}
async function deleteSelectedJobs(){
 const selected=historySelection(),ids=[...selected],workspace=mode;
 if(!ids.length)throw new Error('请先勾选要删除的历史记录');
 const preview=await api('/records/delete/batch-preview',{ids});
 modal('批量删除前核对','<p>已选 '+preview.targetIds.length+' 条，包含关联研究后共移除 '+preview.counts.job+' 条历史记录。</p><div class="notice">将从历史列表和助手上下文移除这些记录，已保存的计划、持仓、交易和核查设置保留。可在“已删除记录”整批恢复。</div>'+
 table(['所选记录','时间'],preview.selected.map(j=>[esc(j.name),dt(j.created)])),async()=>{
  if(mode!==workspace)throw new Error('账本已切换，请重新选择记录');
  await api('/records/delete/confirm',{previewId:preview.id,confirmed:true});
  selected.clear();close();await load();toast('所选记录已删除，可在已删除记录中整批恢复');
 },{wide:true,submit:'确认删除这批记录'});
}

function planLineDisciplineHTML(line,plan,index){
 const fields=['entryConditions','pauseConditions','resumeConditions','exitConditions','notes'];
 const hasTerms=fields.some(k=>String(line[k]||'').trim());
 const summary=String(line.exitConditions||line.entryConditions||line.notes||'').trim();
 return '<div class="plan-line-summary">'+badge(hasTerms?(line.positionId?'计划约定已保存':'候选约定已保存'):'尚未填写约定',hasTerms?'':'neutral')+
 (!line.positionId?'<div class="asset-code">尚未持有；已存约定不代表满足买入条件</div>':'')+
 (summary?'<p>'+esc(summary.length>110?summary.slice(0,110)+'…':summary)+'</p>':'<p>可补充买入、暂停与退出安排，未确定项可以留空。</p>')+
 button(hasTerms?'查看已存约定':'查看 / 补充约定','plan-line-details',plan.id+':'+index,'subtle small')+
 (line.positionId?button('额外规则草案','plan-rule',plan.id+':'+index,'subtle small'):line.code&&line.entryConditions?button('全项核验','verification-start','candidate:'+line.code,'subtle small')+button('历史买入核验','candidate-review',plan.id+':'+index,'subtle small'):'')+'</div>';
}
function planLineDetails(arg){
 const [planId,index]=String(arg).split(':'),plan=(state.plans||[]).find(p=>p.id===planId),line=plan?.lines?.[Number(index)];
 if(!line)throw new Error('该计划条目不存在，请刷新页面');
 const labels=[['entryConditions','买入前的条件'],['pauseConditions','暂停条件'],['resumeConditions','恢复条件'],['exitConditions','止盈 / 退出安排'],['notes','补充说明']];
 modal((line.name||line.code||'计划条目')+' · 已保存约定',
 '<p>来自计划 v'+esc(plan.version)+'；保存时间：'+dt(plan.created)+'；每月安排：'+(line.amount==null?'待定':'¥ '+money(line.amount))+'。</p>'+
 (!line.positionId?'<div class="notice">此项仍为候选安排，尚未建立持仓。是否可以买入须单独核验；查看或编辑约定不会新增持仓。</div>':'')+
 labels.map(([k,label])=>'<section class="rule-block"><h3>'+label+'</h3><div class="report">'+esc(line[k]||'尚未填写')+'</div></section>').join('')+
 button('编辑当前月度计划','plan-edit','','primary'),null,{wide:true});
}

function configuredChecks(){
 const configuration=state.discipline?.configuration;
 if(configuration)return configuration;
 return {rows:(state.positions||[]).map(p=>({positionId:p.id,status:'not_configured',missing:['尚未读取核查设置状态']})),total:(state.positions||[]).length,configuredCount:0};
}
function holdingDisciplineHTML(p){
 const row=configuredChecks().rows.find(r=>r.positionId===p.id);
 const advanced=(state.rules||[]).some(r=>r.positionId===p.id&&r.status==='active');
 if(row?.status==='configured')return badge('核查已配置')+'<div class="asset-code">'+(row.takeProfitConfigured?'止损 · 循环止盈':'止损')+'</div>'+(advanced?'<div class="asset-code">另有高级规则卡</div>':'');
 return badge(row?.status==='needs_review'?'核查设置待核对':advanced?'已有高级规则':'核查未配置',row?.status==='needs_review'?'warn':'neutral')+'<div class="asset-code">'+esc(row?.missing?.join('；')||'可到交易纪律设置')+'</div>';
}
function setupProgressHTML(){
 const p=state.positions||[],plan=(state.plans||[]).at(-1),config=configuredChecks(),preferences=state.settings||{};
 const has=p.length>0,complete=has&&config.configuredCount===p.length;
 const missing=[];
 if(plan){
  if(plan.monthlyBudget==null)missing.push('每月预算');
  if(plan.investmentDay==null)missing.push('计划日');
  if(plan.lines?.some(l=>l.amount==null))missing.push('部分分配金额');
  if(plan.unallocated!=null&&plan.unallocated!==0)missing.push('未分配余额');
 }
 const entries=[
 ['01','持仓起点',has?'已保存 '+p.length+' 只持仓的起点记录。':'先核对产品、份额、市值与日期。',has?'已保存':'未建立','holdings'],
 ['02','月度投入计划',plan?('每月 '+(plan.monthlyBudget==null?'待定':money(plan.monthlyBudget)+' 元')+'；'+(plan.investmentDay==null?'计划日待定':'每月 '+plan.investmentDay+' 日')+'。'+(plan.horizon?'期限：'+plan.horizon+'。':'')+(missing.length?'具体待补：'+missing.join('、')+'。':'金额与日期已保存。')):'尚未保存月度计划，可按已有讨论填写。',plan?(missing.length?'已保存，部分待补':'已保存'):'未保存','plan'],
 ['03','止损 / 止盈核查设置','已配置 '+config.configuredCount+' / '+p.length+' 只持仓。'+(complete?'可直接开始核查；投资理由等文字条件仍需另行核验。':config.rows.filter(r=>r.status!=='configured').map(r=>(p.find(x=>x.id===r.positionId)?.name||'持仓')+'：'+r.missing.join('、')).join('；')),complete?'已配置':config.configuredCount?'部分已配置':'未配置','rules']
 ];
 const other=[];
 if(!preferences.riskTolerance)other.push('风险承受说明');
 if(!preferences.limits?.length)other.push('组合仓位上限');
 return '<div class="checklist">'+entries.map(([n,h,detail,status,target])=>'<div class="checklist-item"><span class="step-number">'+(['已保存','已配置'].includes(status)?'✓':n)+'</span><div><h3>'+h+'</h3><p>'+esc(detail)+'</p>'+button('查看 / 编辑',target==='plan'?'plan-edit':'nav',target==='plan'?'':target,'subtle small')+'</div>'+badge(status,['已保存','已配置'].includes(status)?'':'neutral')+'</div>').join('')+'</div>'+
 (other.length?'<p class="fine-note">其他偏好尚未单独设置：'+esc(other.join('、'))+'。不影响已保存的月度计划和数值核查；需要相应限制时再补充。</p>':'')+
 '<p class="fine-note">高级规则卡：'+(state.rules||[]).filter(r=>r.status==='active').length+' 张启用，'+(state.rules||[]).filter(r=>r.status==='draft').length+' 张草案。用于额外指标规则，不是上述核查的必做步骤。</p>';
}

function observationProfitHTML(p){
 const o=p.observation;
 if(o?.returnPercent==null)return '<span class="muted">待核实</span>';
 return '<span class="'+(o.profit>0?'positive':o.profit<0?'negative':'muted')+'">'+(o.profit>0?'+':'')+money(o.profit)+'<br>'+(o.returnPercent>0?'+':'')+o.returnPercent.toFixed(2)+'%</span><div class="asset-code">'+esc(o.startDate)+' → '+esc(o.asOf)+'</div><div class="asset-code">含确认赎回与现金分红；非历史成本收益率</div>';
}
function takeProfitControls(){
 const items=state.discipline?.takeProfit||[];
 const body=items.map(t=>'<div class="notice"><strong>'+esc(t.name)+' · 循环止盈</strong><p>每轮达到 '+esc(t.rule.thresholdPercent)+'% 处理 '+esc(t.rule.sellPercent)+'% 份额；实际确认后重设本轮起点。</p>'+
 (t.rule.incompatible?'<p>计划条件与核查设置不一致，请核对。</p>':t.status==='ready'?'<p>第 '+t.number+' 轮；起点 '+esc(t.baseline.date)+'，¥ '+money(t.baseline.value)+'；本地记录收益 '+(t.returnPercent==null?'待核实':t.returnPercent.toFixed(2)+'%')+'。正式结论请点击核查。</p>':t.status==='pending'?'<p>第 '+t.number+' 轮目标 '+num(t.cycle.targetShares/1e6)+' 份，已确认 '+num(t.execution.executed/1e6)+' 份。'+esc(t.execution.reason)+'</p>'+button('录入本轮实际成交','take-profit-trade',t.cycle.id)+(t.execution.canClose?button('按实际成交结束本轮','take-profit-close',t.cycle.id):''):'<p>'+esc(t.reason)+'</p>')+'</div>').join('');
 return items.length?'<details class="take-profit-details" data-take-profit-details '+(takeProfitDisclosure[mode]?'open':'')+'><summary>循环止盈详情 · '+items.length+' 只基金'+(items.some(t=>t.status==='pending')?' · 有待核对成交':'')+'</summary>'+body+'</details>':'';
}
function takeProfitClose(cycleId){
 const t=state.discipline?.takeProfit?.find(t=>t.cycle?.id===cycleId);
 if(!t?.execution?.canClose)throw new Error('请先补齐本轮真实确认成交和净值');
 const e=t.execution;
 modal('按实际成交结束本轮','<p>原目标 '+num(t.cycle.targetShares/1e6)+' 份；已确认 '+num(e.executed/1e6)+' 份。请确认原平台已无本轮待确认申请，不再继续执行差额。</p><p>新起点：'+esc(e.basis.date)+'，确认净值 '+num(e.basis.nav/1e6)+' × 剩余 '+num(e.basis.shares/1e6)+' 份＝¥ '+money(e.basis.value)+'。原止损起点保留。</p>',async()=>{await api('/discipline/take-profit/close',{cycleId,signature:e.signature,confirmed:true});close();await load();toast('本轮按真实成交结束，可重新核查下一轮');},{submit:'确认实际成交已结束'});
}
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>n==null?'—':(n/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const num=n=>Number(n).toLocaleString('zh-CN',{maximumFractionDigits:4});
const dt=s=>s?new Date(s).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}).replace(/:\d\d$/,''):'—';
const date=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date());
const button=(label,action,arg='',kind='secondary small')=>'<button type="button" class="button '+kind+'" data-action="'+action+'" data-id="'+esc(arg)+'">'+label+'</button>';
const badge=(label,kind='')=>'<span class="badge '+kind+'">'+esc(label)+'</span>';
const statusLabels={research_limited:'本轮结束 · 进展已保存',review_pending:'阶段观点已保存 · 复核未完成',needs_evidence:'核验待继续',legacy_unchecked:'历史报告·未验收',active:'已生效',draft:'待确认',superseded:'历史版本',pending:'待执行',partial:'部分完成',completed:'已完成',blocked:'已拦截',qualified:'选标合格',unmet:'未满足',unknown:'待核实',met:'已满足',running:'分析中',queued:'排队中',failed:'失败',cancelled:'已取消',interrupted:'已中断',submitted:'申请中',confirmed:'已确认',incomplete:'规则待完善',checked:'检查完成'};
const tag=s=>badge(statusLabels[s]||s,['blocked','unmet','failed'].includes(s)?'danger':['unknown','draft','incomplete','partial','needs_evidence','legacy_unchecked','review_pending','research_limited'].includes(s)?'warn':['superseded','cancelled'].includes(s)?'neutral':'');
const title=(name,subtitle,actions='',eyebrow='PERSONAL INVESTMENT WORKSPACE')=>'<div class="page-heading"><div><div class="eyebrow">'+eyebrow+'</div><h1>'+name+'</h1><p>'+subtitle+'</p></div><div class="heading-actions">'+actions+'</div></div>';
const panel=(name,body,action='',subtitle='')=>'<section class="panel"><div class="panel-title"><div><h2>'+name+'</h2>'+(subtitle?'<p>'+subtitle+'</p>':'')+'</div>'+action+'</div>'+body+'</section>';
const empty=(heading,text,action='')=>'<div class="empty-state"><div class="empty-icon">◇</div><h3>'+heading+'</h3><p>'+text+'</p>'+action+'</div>';
const field=(label,name,value='',opts={})=>'<label class="field"><span>'+label+'</span>'+(opts.area?'<textarea aria-label="'+esc(label)+'" name="'+name+'" class="'+(opts.json?'json-editor':'')+'" '+(opts.required?'required':'')+'>'+esc(value)+'</textarea>':'<input aria-label="'+esc(label)+'" class="input" name="'+name+'" value="'+esc(value)+'" type="'+(opts.type||'text')+'" '+(opts.required?'required ':'')+(opts.placeholder?'placeholder="'+esc(opts.placeholder)+'" ':'')+(opts.step?'step="'+opts.step+'" ':'')+'>')+(opts.help?'<div class="field-help">'+opts.help+'</div>':'')+'</label>';
const select=(label,name,options,value='')=>'<label class="field"><span>'+label+'</span><select aria-label="'+esc(label)+'" name="'+name+'">'+options.map(o=>'<option value="'+esc(o[0])+'" '+(String(o[0])===String(value)?'selected':'')+'>'+esc(o[1])+'</option>').join('')+'</select></label>';
const table=(heads,rows)=>'<div class="table-wrap"><table><thead><tr>'+heads.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const asset=p=>'<div class="asset-cell"><div class="asset-symbol">'+({fund:'基',etf:'ETF',stock:'股'}[p.type]||'基')+'</div><div><div class="asset-name">'+esc(p.name)+'</div><div class="asset-code">'+esc(p.code)+' · '+esc(p.account||p.category||'候选产品')+'</div></div></div>';
function safeReport(text){
 const inline=value=>esc(value).replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,'<a href="$2" target="_blank" rel="noopener noreferrer">$1 ↗</a>').replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>').replace(/`([^`\n]+)`/g,'<code>$1</code>');
 return String(text||'').split(/\r?\n/).map(line=>{const h=line.match(/^(#{1,4})\s+(.+)$/);return h?'<h'+(Math.min(h[1].length+1,4))+'>'+inline(h[2])+'</h'+Math.min(h[1].length+1,4)+'>':inline(line);}).join('\n');
}
const views=[['overview','投资总览','M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z'],['assistant','投资助手','M4 4h16v12H9l-5 4z M8 8h8 M8 12h5'],['holdings','持仓与流水','M3 7h18v14H3z M7 7V3h10v4 M3 12h18'],['rules','交易纪律','M12 3l8 3v6c0 5-8 9-8 9S4 17 4 12V6z M8 12l3 3 5-6'],['screens','标的筛选','M3 4h18l-7 8v7l-4 2v-9z'],['analysis','研究分析','M4 3v18h17 M8 15l4-5 4 3 4-7'],['reviews','投资复盘','M5 3h14v18H5z M9 7h6 M9 11h6 M9 15h4'],['settings','设置与维护','M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M17 17l2 2 M5 19l2-2 M17 7l2-2']];
let assistantDraft='',assistantContext='overview';
let token='',mode=localStorage.getItem('iwb-mode')||'live',state=null,view='overview',screenResult=null,catalogResults=null,products=[],sources=[],sysStatus={},polling=false;
async function api(path,body){const response=await fetch('/api'+path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json','X-Workbench-Token':token,'X-Workspace':mode},body:body===undefined?undefined:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw new Error(data.error||'请求失败');return data;}
function toast(text){const el=$('#toast');el.textContent=text;el.classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.classList.remove('show'),4500);}
async function load(renderPage=true){[state,products,sources,sysStatus]=await Promise.all([api('/state'),api('/products'),api('/sources'),api('/status')]);if(!screenResult&&state.screenResults?.length)screenResult=state.screenResults.at(-1);if(renderPage)render();refreshResearchDialog();$('#footer-status').textContent=(mode==='demo'?'演示账本':'正式账本')+' · 已连接本机服务';}
function navigate(next){if(next==='assistant'&&view!=='assistant')assistantContext=view;view=views.some(v=>v[0]===next)?next:'overview';location.hash=view;render();}
function render(){if(!state)return;$('#breadcrumb').textContent=views.find(v=>v[0]===view)[1];$('#navigation').innerHTML=views.map(([key,name,svg])=>'<button class="nav-button '+(view===key?'active':'')+'" data-view="'+key+'"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="'+svg+'"/></svg><span>'+name+'</span></button>').join('');$('#demo-banner').hidden=mode!=='demo';$('#mode-toggle').textContent=mode==='demo'?'演示账本 · 切换':'正式账本 · 切换';if(view==='assistant'&&$('#assistant-transcript')){refreshAssistant();return;}if(['overview','holdings'].includes(view))portfolioRenderKey=portfolioViewKey();$('#main').innerHTML=({overview:overview,assistant:assistantPage,holdings:holdings,rules:rules,screens:screens,analysis:analysis,reviews:reviews,settings:settings}[view])();if(view==='assistant'){liveHTML.set($('#assistant-transcript'),assistantMessages());focusLatestAssistant();}}
function headingTasks(){return state.tasks.filter(t=>t.status!=='completed');}
function tasksHtml(tasks){return tasks.length?tasks.slice().reverse().slice(0,8).map(t=>{const p=state.positions.find(p=>p.id===t.positionId);return '<div class="task-row"><div><h3>'+esc(t.name)+' '+tag(t.status)+'</h3><p>'+esc(p?.name||'持仓')+' · '+(t.unit==='shares'?num(Math.max(0,t.target-t.executed)/1e6)+'份待执行':'¥ '+money(Math.max(0,t.target-t.executed)))+'</p>'+(t.blocked.length?'<p>'+esc(t.blocked.join('；'))+'</p>':'')+'</div>'+button('查看与记录','task',t.id)+'</div>';}).join(''):empty('暂无待处理动作','触发事项会在这里显示，分析与查看不会被当作已经成交。');}
function profitPresentation(positions){
 const known=positions.filter(p=>Number.isFinite(p.unrealized));
 if(positions.length&&known.length===positions.length)return {label:'持有浮盈 / 亏损',amount:known.reduce((n,p)=>n+p.unrealized,0),note:'按已记录的剩余成本计算',detail:'与平台历史累计收益分别记录'};
 const snapshots=positions.filter(p=>Number.isFinite(p.platformProfit)&&p.asOf),dates=[...new Set(snapshots.map(p=>p.asOf))];
 if(snapshots.length===positions.length&&positions.length&&dates.length===1)return {label:'平台持有收益（截图）',amount:snapshots.reduce((n,p)=>n+p.platformProfit,0),note:'截图数据日期：'+dates[0],detail:'已保存的截图收益；不会随行情或交易自动更新'};
 return {label:'持有收益',amount:null,note:snapshots.length===positions.length&&snapshots.length?'截图日期不一致，请查看各持仓收益':snapshots.length?'已保存 '+snapshots.length+'/'+positions.length+' 项截图收益，明细见下方':'尚未录入持有收益或完整成本',detail:'缺项不按零计入，账本浮盈与截图收益不混加'};
}
function holdingProfitHTML(p){
 const book=Number.isFinite(p.unrealized),amount=book?p.unrealized:p.platformProfit;
 if(!Number.isFinite(amount))return '<span class="muted">—</span><div class="asset-code">收益尚未录入</div>';
 return '<span class="'+(amount>0?'positive':amount<0?'negative':'muted')+'">'+(amount>0?'+':'')+money(amount)+'</span><div class="asset-code">'+esc((book?'账本计算 · ':'平台截图 · ')+(book?p.valueDate||'':p.asOf||'日期待核对'))+'</div>';
}

function portfolioValuationDescription(){
 const positions=state?.positions||[];
 if(!positions.length)return '尚未建立持仓起点。';
 if(!state.valuationComplete)return '部分持仓缺少可用市值，总额待核实；不会把缺项当作零。';
 const dates=[...new Set(positions.map(p=>p.valueDate).filter(Boolean))].sort();
 const dated=positions.every(p=>p.valueDate);
 const dateText=!dated?'部分估值日期待核对':dates.length===1?'估值日期：'+dates[0]:'估值日期：'+dates[0]+' 至 '+dates.at(-1)+'（各持仓日期不同）';
 const allQuotes=positions.every(p=>p.quote?.kind==='official'&&p.quote.asOf===p.valueDate);
 return dateText+'。'+(allQuotes?'按已记录份额与已公布净值／收盘价自动计算。':'包含尚未取得更新行情的起点快照，明细以各持仓日期为准。');
}
function portfolioSummaryHTML(){
 return panel('纳入工作台的持仓总市值','<p class="metric-value">¥ '+(!state.positions.length?'—':state.valuationComplete?money(state.total):'待核实')+'</p><p>'+esc(portfolioValuationDescription())+'</p><p class="fine-note">原始起点保留；确认买入、赎回与红利再投后更新份额。账外现金、赎回款和预留资金不计入持仓市值。</p>');
}
let portfolioRefreshInFlight=null;
function refreshPortfolio(){
 if(portfolioRefreshInFlight)return portfolioRefreshInFlight;
 portfolioRefreshInFlight=(async()=>{
  if(mode==='demo'){await load();toast('演示账本已更新显示，不请求真实行情');return;}
  toast('正在查询已公布行情并更新持仓总市值…');
  const bootstrap=await api('/bootstrap');token=bootstrap.token;
  const results=await api('/refresh',{});
  await load();
  const failed=results.filter(r=>!r.ok).length;
  toast('持仓市值已重新计算：'+results.filter(r=>r.ok).length+'项行情更新'+(failed?'，'+failed+'项刷新失败，保留原数据日期':'；以页面标注的估值日期为准'));
 })().finally(()=>{portfolioRefreshInFlight=null;});
 return portfolioRefreshInFlight;
}
async function refreshPageData(){
 if(['overview','holdings'].includes(view))return refreshPortfolio();
 await load();toast('已刷新本地记录');
}
let portfolioRenderKey=null;
function portfolioViewKey(){return JSON.stringify([mode,view,state?.positions,state?.total,state?.valuationComplete,state?.trades,state?.tasks,state?.rules,state?.plans,state?.settings,state?.discipline?.configuration,state?.discipline?.policy]);}
function syncPortfolioView(){
 if(!['overview','holdings'].includes(view)||$('#dialog').open)return;
 const key=portfolioViewKey();
 if(key===portfolioRenderKey)return;
 render();portfolioRenderKey=key;
}

function overview(){const p=state.positions,has=p.length>0;const total=!has?'—':state.valuationComplete?money(state.total):'待核实';const profit=profitPresentation(p);const current=state.rules.filter(r=>r.status==='active').length;const chartGroups=[['fund','基金','#52785e'],['etf','ETF','#a4b995'],['stock','A股','#dbca9f']];let offset=0;const circles=chartGroups.map(([type,label,color])=>{const val=p.filter(x=>x.type===type).reduce((n,x)=>n+(x.marketValue||0),0);const length=state.total?val/state.total*314.159:0;const c='<circle cx="60" cy="60" r="50" fill="none" stroke="'+color+'" stroke-width="12" stroke-dasharray="'+length+' 314.159" stroke-dashoffset="'+(-offset)+'"/>';offset+=length;return c;}).join('');
 return title('投资总览','看清资产的当下，也记得每一笔投资的初衷。',button('↗ 录入持仓','holding-new','','primary')+button('刷新行情','refresh-quotes'))+
 '<div class="metrics-grid"><section class="hero-card"><div class="hero-top"><span>纳入工作台的持仓总市值</span><span>'+badge(has?'已确认持仓':'等待建立起点')+'</span></div><div class="hero-total"><small>¥</small>'+total+'</div><div class="hero-bottom"><span>'+esc(portfolioValuationDescription())+'</span></div><div class="hero-bottom"><span>持有产品<b>'+p.length+' 个</b></span><span>已配置核查<b>'+configuredChecks().configuredCount+' / '+p.length+' 只</b></span><span>'+(state.valuationComplete?'已记录持仓市值':'部分市值待核实')+'</span></div></section><section class="metric-card"><div class="metric-label">'+esc(profit.label)+'</div><div class="metric-value '+(profit.amount==null?'muted':profit.amount>0?'positive':profit.amount<0?'negative':'muted')+'">'+(profit.amount>0?'+':'')+money(profit.amount)+'</div><div class="metric-note">'+esc(profit.note)+'</div><div class="fine-note">'+esc(profit.detail)+'</div></section><section class="metric-card"><div class="metric-label">当前待处理</div><div class="metric-value">'+headingTasks().length+' <small class="muted">项</small></div><div class="metric-note">'+state.tasks.filter(t=>t.status==='blocked').length+' 项被纪律或数据条件拦截</div><div class="fine-note">正式净值确认 · 盘中仅作预警</div></section></div>'+
 '<div class="two-column"><div>'+panel('我的持仓',has?table(['产品','持仓市值','持有收益','核查设置'],p.slice(0,6).map(x=>[asset(x),'<span class="mono">¥ '+money(x.marketValue)+'</span><div class="asset-code">'+esc(x.valueDate||'待刷新')+'</div>',holdingProfitHTML(x),holdingDisciplineHTML(x)])):empty('从一张持仓截图开始','上传截图，核对产品、份额与日期，再建立正式持仓起点。',button('上传持仓截图','extract','extract_positions','primary')),button('全部持仓 →','nav','holdings','subtle'))+'</div><div>'+panel('资产分布','<div class="allocation"><div class="donut"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" fill="none" stroke="#edf1e9" stroke-width="12"/>'+circles+'</svg><div class="donut-center"><strong>'+p.length+'</strong><span>持有产品</span></div></div><div class="legend">'+chartGroups.map(([type,label])=>'<div class="legend-row"><span>'+label+'</span><b>'+ (state.total?(p.filter(x=>x.type===type).reduce((n,x)=>n+(x.marketValue||0),0)/state.total*100).toFixed(1):'0')+'%</b></div>').join('')+'</div></div><p class="fine-note">分母为投资持仓总额，不包含生活现金与应急金。</p>')+'</div></div>'+
 '<div class="two-column">'+panel('交易纪律 · 待处理',tasksHtml(headingTasks()),button('查看规则 →','nav','rules','subtle'))+panel('计划与核查进度',setupProgressHTML(),button('查看核查设置 →','discipline-policy','','subtle'))+'</div>';
}
function holdings(){return title('持仓与流水','保留原始凭证，让每个数字都有来处。',button('上传截图','extract','extract_positions')+button('录入持仓','holding-new','','primary'))+portfolioSummaryHTML()+panel('持仓明细',state.positions.length?table(['产品 / 账户','份额','市值 / 数据日期','剩余成本','持有收益 / 已实现','起点以来盈亏 / 收益率','操作'],state.positions.map(p=>[asset(p),num(p.currentShares/1e6),money(p.marketValue)+'<div class="asset-code">'+(state.valuationComplete&&state.total>0?(p.marketValue/state.total*100).toFixed(1)+'% · ':'')+esc(p.valueDate||'待核实')+'</div>',money(p.remainingCost),holdingProfitHTML(p)+(Number.isFinite(p.profitRate)?'<div class="asset-code">持有浮盈率：'+p.profitRate.toFixed(2)+'%</div>':'<div class="asset-code">历史成本未知，持有浮盈率待核实</div>')+'<div class="asset-code">账本已实现：'+money(p.realized)+'</div>',observationProfitHTML(p),'<div class="actions">'+button('全项核验','verification-start','position:'+p.id)+button('交易','trade-new',p.id)+button('净值','quote-edit',p.id)+button('纪律','rule-new',p.id)+button('更正起点','holding-correct',p.id)+button('来源','holding-source',p.id)+button('删除','holding-delete',p.id)+'</div>'])):empty('正式账本还没有持仓','示例金额不会自动成为你的资产。你可以先体验演示账本，再核对真实起点。',button('切换演示','mode-demo')),
 button('刷新行情','refresh-quotes'))+panel('交易流水',state.trades.length?table(['日期 / 订单','产品','方向','成交金额 / 费用','份额','状态','原因'],state.trades.slice().reverse().map(t=>[esc(t.date)+'<div class="asset-code">'+esc(t.orderRef)+'</div>',esc(state.positions.find(p=>p.id===t.positionId)?.name),{buy:'买入',sell:'卖出',dividend:'现金分红',reinvest:'红利再投资'}[t.type],money(t.amount)+' / '+money(t.fee),num(t.shares/1e6),tag(t.status)+(t.status==='submitted'?button('确认成交','trade-confirm',t.id):'')+button('更正','trade-correct',t.id)+button('依据','trade-source',t.id),(t.deviation?badge('执行偏差','warn')+' ':'')+esc(t.reason||'未填写')+'<div class="asset-code">'+(t.reasonTiming==='pre'?'事前理由':'事后记录')+'</div>'])):empty('暂无已记录交易','交易申请和确认成交分别记录；重复上传不会重复计入。'),button('上传交易凭证','extract','extract_trades'))+deletedRecordsHTML('position');
}


function disciplinePanel(){
 const d=state.discipline||{},p=d.policy,latest=d.latest;
 return panel('按规则核查',(p?'<div class="notice green"><strong>核查设置已保存 · 可开始核查</strong><p>保存时间：'+dt(p.created)+'。无需再次激活高级规则卡；这不代表开启自动监控或交易。</p></div>':'<div class="notice">尚未保存核查设置，请点击“查看 / 保存核查设置”。</div>')+'<p>点击后查询最新已公布净值，核对本地投入、赎回和分红，逐只列出结果与操作步骤。</p>'+
  (p?'<p>依据计划草案：单只亏损超过 '+esc(p.lossThresholdPercent)+'% 时，首次处理 '+esc(p.sellPercent)+'% 份额并暂停该只定投。'+esc(p.reviewSchedule||'按需检查')+'；不自动提醒或交易。</p>':'<p>先设置与计划一致的核查参数；未配置的条件不会被猜测为已满足。</p>')+
  '<p class="disclosure">平台不能直接读取支付宝流水。没有核齐期间实际交易时，会先列出缺项。投资理由失效与候选买入资格仍需单独核验。</p>'+
  button('开始按规则核查','discipline-check','','primary')+button('查看 / 保存核查设置','discipline-policy')+takeProfitControls()+
  (latest?button('查看上次核查','discipline-latest')+'<p class="fine-note">上次：'+dt(latest.created)+'；以报告内逐只净值日期为准。</p>':''));
}
function disciplinePolicyForm(){
 const plan=(state.plans||[]).at(-1),p=state.discipline?.policy;
 if(!plan)throw new Error('请先保存包含持仓的计划草案');
 modal('核查设置 · 核对后保存',(p?'<div class="notice green">当前参数已保存。没有修改时可以直接关闭并开始核查；修改后点击下方“保存核查设置”。</div>':'')+'<p>将计划中的约定变成明确的计算条件。每只使用账本已保存起点；红利预留不作为持仓。止损首次触发后不连续减半；循环止盈按独立轮次计算。</p>'+
 field('单只亏损严格超过（%）','lossThresholdPercent',p?.lossThresholdPercent??10)+
 field('首次处理当时份额（%）','sellPercent',p?.sellPercent??50)+
 field('净值日期最长距今（自然日；超过则待核）','maxNavAgeDays',p?.maxNavAgeDays??7)+
 field('检查安排（只记录，不自动提醒）','reviewSchedule',p?.reviewSchedule||'周五晚上')+
 '<h3>各持仓循环止盈（留空表示不配置）</h3>'+state.positions.filter(x=>plan.lines.some(l=>l.positionId===x.id)).map(x=>{const r=p?.takeProfitRules?.find(r=>r.positionId===x.id);return '<div class="field-grid">'+field(x.name+' · 止盈阈值（%）','tpThreshold_'+x.id,r?.thresholdPercent??'')+field('每轮卖出份额（%）','tpSell_'+x.id,r?.sellPercent??50)+'</div>';}).join('')+
 '<p>本核查口径：起点市值＋确认买入总支出－现金分红；红利再投不重复计入外部投入。第一次触发会固定份额，重复核查不会再减半。保存不改变月度金额、计划日或正式规则。</p>',
 async f=>{const takeProfitRules=state.positions.filter(x=>String(f['tpThreshold_'+x.id]||'').trim()).map(x=>({positionId:x.id,thresholdPercent:f['tpThreshold_'+x.id],sellPercent:f['tpSell_'+x.id]}));await api('/discipline/policy',{...f,takeProfitRules,planId:plan.id});close();await load();toast('核查设置已保存，可直接开始核查');},{submit:'保存核查设置'});
}
async function beginDisciplineCheck(){
 const job=await api('/discipline/check',{});
 if($('#dialog').open)close();
 await load(false);navigate('assistant');focusLatestAssistant();
 toast(job.reused?'正在查看本次核查':'已开始查询正式净值并核查');
}
function disciplineConfirmLedger(jobId){
 const report=state.jobs.find(j=>j.id===jobId)?.disciplineReview;
 if(!report)throw new Error('核查记录不存在，请重新开始核查');
 modal('核对期间实际流水','<p>请先查看原交易平台：从各只起点到 '+esc(state.discipline?.today||date())+'，所有实际投入、赎回、现金分红、红利再投以及待确认申请，是否已完整录入本地账本？</p>'+
 '<p>确实没有发生的可以保持无记录；有遗漏时先到“持仓与流水”补录。此按钮代表你核实实际账户，并非平台自动读取了支付宝。</p>',
 async()=>{await api('/discipline/confirm-ledger',{signature:report.signature,through:state.discipline?.today||date()});await beginDisciplineCheck();},
 {submit:'已核齐并全部录入，重新核查'});
}

function planningPanel(compact=false){
 const context=state.planning||{},plan=(state.plans||[]).at(-1),budget=plan?.monthlyBudget??(context.budgetEvidence?Number(context.budgetEvidence.monthlyBudgetYuan)*100:null);
 if(compact)return '<div class="notice"><div class="panel-title"><div><strong>计划可以继续推进</strong><p>每月预算：'+(budget==null?'待定':'¥ '+money(budget))+' · '+(plan?'已有草案 v'+plan.version:'尚未保存草案')+'。候选核验不阻挡计划起草。</p></div>'+button('让 GPT 带我制定','plan-guide','','primary small')+button(plan?'编辑草案':'自行填写','plan-edit')+'</div></div>';
 return panel((plan?'每月投入计划 · 已保存':'每月投入计划 · 可以先起草'),'<p>候选标的尚待核验，也可以先安排每月预算、分配和交易纪律。研究缺口只限制对应买入，不阻挡保存草案。</p>'+table(['每月预算','计划进度','核查设置'],[[budget==null?'待明确':'¥ '+money(budget)+(plan?'':' · 来自你此前的表述，尚未保存'),plan?'已保存计划草案 v'+plan.version+' · '+plan.lines.length+' 项安排':'尚无草案',configuredChecks().configuredCount+' / '+(state.positions||[]).length+' 只持仓已配置数值核查']])+button('让 GPT 带我制定','plan-guide','','primary')+button(plan?'编辑月度计划':'自行填写草案','plan-edit')+(plan?table(['标的 / 类别','每月计划金额','已保存的计划约定'],plan.lines.map((l,i)=>[esc(l.name||l.code||'待分配'),l.amount==null?'待定':'¥ '+money(l.amount),planLineDisciplineHTML(l,plan,i)]))+'<p>尚未分配：'+(plan.unallocated==null?'预算待定':'¥ '+money(plan.unallocated))+'</p>':'')+'<p class="fine-note">草案可以留空待定项；保存后不会增加持仓、生成买入任务或重置本期额度。</p>');
}
let planLineSerial=0;
function planLineHTML(line={},index){
 const n='planline'+index;
 return '<section class="rule-block" data-plan-line="'+n+'"><div class="panel-title"><h3>标的与安排</h3>'+button('移除此项','plan-line-remove')+'</div><input type="hidden" name="'+n+'.positionId" value="'+esc(line.positionId||'')+'"><div class="field-grid">'+field('标的代码（未确定可空）',n+'.code',line.code||'')+field('标的名称 / 资产类别',n+'.name',line.name||'')+field('每月计划金额（元，可暂空）',n+'.amountYuan',line.amount==null?'':line.amount/100)+'</div><div class="field-grid">'+field('买入前需满足什么',n+'.entryConditions',line.entryConditions||'',{area:true})+field('什么时候暂停投入',n+'.pauseConditions',line.pauseConditions||'',{area:true})+field('什么时候恢复投入',n+'.resumeConditions',line.resumeConditions||'',{area:true})+field('止盈 / 退出安排',n+'.exitConditions',line.exitConditions||'',{area:true})+'</div>'+field('补充说明 / 尚待决定的内容',n+'.notes',line.notes||'',{area:true})+'</section>';
}
function planForm(sourceJobId=null,candidate=null){
 const context=state.planning||{},saved=(state.plans||[]).at(-1),seed=context.budgetEvidence;
 const rows=(saved?.lines||state.positions.map(p=>({positionId:p.id,code:p.code,name:p.name}))).map(l=>({...l}));
 for(const line of candidate?.lines||[]){const index=rows.findIndex(l=>line.positionId?l.positionId===line.positionId:line.code&&l.code===line.code);const next={...(index>=0?rows[index]:{}),...line,amount:Object.hasOwn(line,'amountYuan')?(line.amountYuan==null||line.amountYuan===''?null:Number(line.amountYuan)*100):(index>=0?rows[index].amount:null)};if(index>=0)rows[index]=next;else rows.push(next);}
 const seedValue=candidate?.monthlyBudgetYuan??(saved?.monthlyBudget==null?(saved?'':seed?.monthlyBudgetYuan||''):saved.monthlyBudget/100);planLineSerial=rows.length;
 modal('月度计划与交易纪律草案',
 (candidate?'<div class="notice">已带入助手整理的建议草案。请查看本次分配与条件；保存只记录草案，原版本仍保留。</div>':'')+'<div class="notice green">先把可以决定的内容保存下来。候选研究、每月安排和规则起草可以并行；未填写的内容继续保留待定。</div>'+
 (!saved&&seed&&candidate?.monthlyBudgetYuan==null?'<p>已带入你此前说的每月投入：<strong>¥ '+esc(seed.monthlyBudgetYuan)+'</strong>。原话：“'+esc(seed.quote)+'”。可以直接修改，不需要重新回答同一问题。</p>':'')+
 '<div class="field-grid">'+field('每月可新增投入总额（元）','monthlyBudgetYuan',seedValue)+field('每月计划日（1—31，可暂空）','investmentDay',candidate?.investmentDay??saved?.investmentDay??'',{type:'number',step:'1'})+field('遇非交易日如何安排','nonTradingDayPolicy',candidate?.nonTradingDayPolicy??saved?.nonTradingDayPolicy??'')+field('计划期限','horizon',candidate?.horizon??saved?.horizon??state.settings.horizon??'')+'</div>'+field('配置目的与分配思路','reason',candidate?.reason??saved?.reason??'',{area:true})+
 '<div id="plan-lines">'+rows.map(planLineHTML).join('')+'</div>'+button('＋ 添加候选或待分配资金','plan-line-add')+
 '<p class="disclosure">这里保存的是计划和纪律文字草案。已有持仓可继续到对应规则卡配置指标；新候选无需先录入虚假持仓。实际买入前仍按该标的的条件核验。</p>',async f=>{
  const lines=$$('[data-plan-line]').map(el=>{const n=el.dataset.planLine;return Object.fromEntries(['positionId','code','name','amountYuan','entryConditions','pauseConditions','resumeConditions','exitConditions','notes'].map(k=>[k,f[n+'.'+k]]));});
  await api('/plans',{parentId:saved?.id||null,monthlyBudgetYuan:f.monthlyBudgetYuan,investmentDay:f.investmentDay,nonTradingDayPolicy:f.nonTradingDayPolicy,horizon:f.horizon,reason:f.reason,lines,sourceJobId:sourceJobId||saved?.sourceJobId||null});close();await load();toast('月度计划草案已保存，可继续制定各持仓规则');
 },{wide:true,submit:'保存草案'});
}
function researchProgressHTML(job){
 const d=job.decision;if(!d)return '';
 const completed=d.completion?.status==='usable'||d.completion?.status==='usable_with_limits';
 const policy=d.policy?'<p class="fine-note">本轮取证到 '+d.policy.collectionMs/60000+' 分钟开始收尾，研究引擎总投入上限 '+d.policy.totalMs/60000+' 分钟；已保存的进展可继续使用。</p>':'';
 const latest=d.checkpoints?.at(-1),latestHTML=latest?'<div class="notice"><strong>最新已保存的阶段结论：'+esc(latest.summary)+'</strong>'+latest.findings.slice(0,2).map(f=>'<p>'+esc(f.claim)+'<br>'+esc(f.asOf)+' · '+esc(f.scope)+'</p>').join('')+'<p class="fine-note">阶段记录已保存，最终审查状态见本轮结果。</p></div>':'';
 const progress=(d.checkpoints||[]).length?'<details class="research-progress-records"><summary>查看已保存的阶段结论（'+d.checkpoints.length+'次）</summary>'+d.checkpoints.map(c=>'<section class="rule-block"><h3>'+esc(c.summary)+'</h3><p>'+esc(dt(c.at))+' · 阶段记录</p>'+c.findings.map(f=>'<p>'+esc(f.claim)+'<br>'+esc(f.asOf)+' · '+esc(f.scope)+' '+(f.sourceUrls||[]).map(url=>safeReport('[来源]('+url+')')).join(' ')+'</p>').join('')+'<p>'+esc(c.nextStep)+'</p></section>').join('')+'</details>':'';
 return (completed?'<div class="notice green"><strong>本轮研究已达到可用标准，停止继续扩搜。</strong><p>'+esc(d.completion.basis)+'</p>'+(d.completion.remainingTopics?.length?'<p>剩余问题仅保留各自影响：'+d.completion.remainingTopics.map(esc).join('；')+'</p>':'')+'</div>':'')+policy+latestHTML+progress+(d.reportVersions?.length?'<details><summary>查看结论修订记录（'+d.reportVersions.length+'次）</summary>'+d.reportVersions.map(v=>'<p>'+esc(dt(v.at))+' · '+esc(v.stage==='ready'?'最终结论':'阶段观点')+'：'+esc(v.report.summary)+'</p>').join('')+'</details>':'');
}
function researchFailureHTML(job){
 if(job.status==='research_limited')return '<div class="notice"><strong>本轮已按投入上限结束，已有进展已保存。</strong><p>'+esc(job.decision?.stopReason==='review_limit'?'有限次数的最终复核未完成；已有观点保留，未证实的项目没有判成通过。':'取证与分析达到本轮预算，不再自动重跑。')+'可以继续制定计划；有新资料或新问题时再补充研究。</p></div>';
 if(job.decision?.report&&!['running','queued','completed'].includes(job.status))return '<div class="notice"><strong>最终证据复核未完成，阶段观点已保留。</strong><p>这不阻挡月度计划和纪律起草；受影响的买入条件继续等待证据。</p><details><summary>查看本次复核中断原因</summary><p>'+esc(jobError(job.error||'任务已中断'))+'</p></details></div>';
 return job.error?'<div class="notice error">'+esc(jobError(job.error))+'</div>':'';
}

function rules(){const cards=state.positions.map(p=>{const all=state.rules.filter(r=>r.positionId===p.id),active=all.filter(r=>r.status==='active').at(-1);return '<div class="screen-card"><div class="asset-symbol">律</div><div><h3>'+esc(p.name)+' '+tag(active?'active':'draft')+'</h3><p>'+esc(active?.reason||(state.discipline?.policy?.positionIds?.includes(p.id)?'该持仓已纳入上方核查设置。需要额外指标规则时，可在此编辑。':'尚未配置高级规则卡，可按需编辑。'))+'</p><div class="chip-row">'+(active?active.rules.map(r=>'<span class="chip">'+esc(r.name)+'</span>').join(''):'<span class="chip">定投</span><span class="chip">买入 / 加仓</span><span class="chip">止盈 / 止损</span><span class="chip">风险退出</span>')+'</div><p>'+all.length+' 个版本 · '+(active?'生效版本 v'+active.version:all.length?'高级规则草案已保存':'尚未配置高级规则')+'</p></div><div class="actions">'+button('编辑草案','rule-new',p.id)+button('检查纪律','check',p.id,'primary small')+button('历史','rule-history',p.id)+'</div></div>';}).join('');return title('交易纪律','先确定行动的理由，再等待条件发生。',button('查看 / 保存核查设置','discipline-policy','','primary')+button('数据与事件','metrics-edit'))+verificationPanel()+planningPanel()+disciplinePanel()+panel('高级规则卡（可选）',cards?'<p class="disclosure">这里用于额外的指标规则。上方已保存的止损和循环止盈核查可独立使用，无需再建规则卡或重复激活。</p>'+cards:empty('先建立持仓，再制定纪律','每个持仓独立配置，规则可明确不适用，但不会默认为已经齐全。',button('建立持仓','holding-new','','primary')))+exposurePanel()+panel('触发事项',tasksHtml(state.tasks),'<span>反复分析不会重复生成同一笔待办</span>')+panel('检查记录',state.reports.length?table(['时间','持仓','规则版本','结果',''],state.reports.slice().reverse().slice(0,12).map(r=>[dt(r.created),esc(state.positions.find(p=>p.id===r.positionId)?.name),esc(state.rules.find(x=>x.id===r.ruleVersion)?.version||'—'),tag(r.evaluation.status),button('详情','report',r.id)])):empty('尚未检查纪律','检查在本机计算，不消耗模型额度。'));
}

function exposurePanel(){
 const limits=state.settings.limits||[];if(!limits.length)return panel('组合约束',empty('尚未配置仓位上限','在设置中明确单产品、同指数或策略组的限制。',button('配置限制','settings-edit')));
 const rows=limits.map(l=>{
  const members=state.positions.filter(p=>l.scope==='position'?p.id===l.key:l.scope==='index'?p.indexVerified&&p.indexId===l.key:(l.members||[]).includes(p.id));
  const value=members.reduce((n,p)=>n+(p.marketValue||0),0),complete=state.valuationComplete&&state.total>0&&(l.scope!=='index'||!state.positions.some(p=>p.type!=='stock'&&!p.indexVerified&&p.currentShares>0));
  const pct=complete?value/state.total*100:null;
  return [esc(({position:'单产品',index:'同指数',strategy:'策略组'}[l.scope])+' · '+(l.scope==='position'?members[0]?.name||'待核对':l.key)),members.map(p=>esc(p.name)+' '+(state.total?(p.marketValue/state.total*100).toFixed(1)+'%':'未知')).join('<br>'),money(value),pct==null?'待核实':pct.toFixed(1)+'%',esc(l.maxPercent)+'%',tag(pct==null?'unknown':pct>l.maxPercent?'blocked':'met')];
 });return panel('组合约束 · 以投资持仓总额为分母',table(['限制对象','成员及各自占比','合计市值','合计占比','上限','结果'],rows),button('修改限制','settings-edit'));
}

function screens(){const results=screenResult?panel('逐项比较结果', '<p class="disclosure">'+esc(screenResult.coverage)+'</p>'+screenResult.results.map(r=>'<div class="rule-block"><div class="panel-title"><h2>'+esc(r.product.name)+' <small>'+esc(r.product.code)+'</small></h2>'+tag(r.status)+'</div>'+table(['条件','当前数据','判断','依据'],r.checks.map(c=>[esc(c.condition.label||c.condition.metric)+(c.hard?' · 必须满足':' · 偏好'),esc(c.metric?.value??'未知'),tag(c.state),esc(c.reason)+'<div class="asset-code">'+esc(c.metric?.source||'')+' '+esc(c.metric?.asOf||'')+'</div>']))+'<div class="notice">买入条件：'+esc({met:'已满足已配置条件；仍需核对买入金额与组合限制',unmet:'尚未满足，继续保留候选',unknown:'待核实',not_evaluated:'尚未配置'}[r.buyStatus])+'</div>'+((r.buyChecks||[]).length?table(['买入条件','当前值','结果'],r.buyChecks.map(c=>[esc(c.condition.label||metricNames[c.condition.metric]||c.condition.metric),esc(c.metric?.value??'未知'),tag(c.state)+' '+esc(c.reason)])):'')+'<p class="fine-note">'+esc(r.portfolioNote||'')+'</p><div class="actions">'+button('核对产品数据','product-edit',r.product.id)+button('建立持仓草案','candidate-holding',r.product.id)+'</div></div>').join('')):'';
 return title('标的筛选','把你的要求说清楚，让每个候选有据可查。',button('从图片整理要求','extract','extract_screen')+button('新建筛选','screen-new','','primary'))+
 '<div class="notice green">首版支持国内公募基金与境内ETF筛选。A股保留持仓与个股研究；全市场股票筛选后续加入。</div>'+panel('我的筛选方案',state.screens.length?state.screens.slice().reverse().map(s=>'<div class="screen-card"><div class="asset-symbol">选</div><div><h3>'+esc(s.name)+' '+tag(s.status)+'</h3><p>'+esc(s.goal)+' · v'+s.version+'</p><div class="chip-row">'+s.criteria.map(c=>'<span class="chip">'+esc(c.label||c.metric)+(c.hard?' · 硬条件':' · 偏好')+'</span>').join('')+'</div></div><div class="actions">'+button('修改','screen-edit',s.id)+button('AI寻找候选','screen-research',s.id)+button('比较候选','screen-run',s.id,'primary small')+'</div></div>').join(''):empty('将你的选择要求保存下来','可直接输入要求，也可以上传截图。系统整理后，由你核对歧义与条件。',button('载入本次红利要求','screen-template','','primary')))+
 panel('发现候选产品','<div class="search-row"><input class="input" id="catalog-query" placeholder="基金代码或名称，例如：中证红利"><button class="button secondary" type="button" data-action="catalog-search">搜索目录</button>'+button('手工添加','product-new')+'</div><p class="disclosure">目录仅帮助发现产品。精确指数、费用和支付宝购买状态分别核实，不从名称推断。</p><div id="catalog-results">'+catalogHTML()+'</div>')+
 panel('已加入的候选',products.length?table(['产品','已记录指标','核实状态','操作'],products.map(p=>[asset(p),Object.keys(p.metrics||{}).length+' 项',badge(Object.values(p.metrics||{}).some(m=>m.kind==='unverified')?'有待核实数据':'查看逐项来源','neutral'),button('编辑与核对','product-edit',p.id)])):empty('暂无候选','从目录加入产品，或用AI按已确认准则寻找候选。'))+results;
}
function catalogHTML(){if(!catalogResults)return '';return '<p class="disclosure">'+esc(catalogResults.source)+' · '+esc(catalogResults.asOf)+' · '+catalogResults.products.length+' 个名称匹配结果</p>'+catalogResults.products.map(p=>'<div class="list-choice">'+asset(p)+'<div class="actions">'+button('加入并核对','catalog-add',p.id)+'</div></div>').join('');}
function jobError(message){if(/workspace routing discovery timed out/i.test(message||''))return '分析服务连接超时，暂时未能完成回答。你的消息已保留，请稍后点击“重试这条消息”或“重试”。';if(/Input exceeds the maximum length/i.test(message||''))return '此前单次请求包含的资料过多，超过服务输入上限。原件和核验进度已保存；更新后可继续核验。';return /spawn codex ENOENT/.test(message||'')?'当时未找到 Codex 识图程序。图片已保存在本机；修复连接后可直接重试，无需重新上传。':message;}

const isAssistantAnalysis=a=>a.kind==='run_analysis'||(a.kind==='navigate'&&a.page==='analysis');
function assistantActionButton(a,j,index){
 if(a.kind==='open_discipline_settings')return button(esc(a.label||'查看 / 保存核查设置'),'discipline-policy','','primary small');
 if(a.kind==='run_check')return button(esc(a.label||'开始核查'),'discipline-check','','primary small');
 if(!isAssistantAnalysis(a))return button(esc(a.label),'assistant-action',j.id+':'+index);
 const run=state.jobs.filter(r=>r.input?.assistantAction?.jobId===j.id&&r.input.assistantAction.index===index).at(-1);
 if(run)return button(run.status==='completed'?'查看分析结果':['running','queued'].includes(run.status)?'查看分析进度':'查看分析任务','job-result',run.id);
 const busy=state.jobs.some(r=>['running','queued'].includes(r.status));
 return '<button type="button" class="button primary small" data-action="assistant-action" data-id="'+esc(j.id+':'+index)+'" '+(busy?'disabled':'')+'>'+esc(a.kind==='run_analysis'?a.label:'开始分析 · '+(a.label||'当前研究').replace(/^去研究分析/,''))+'</button>';
}

function continuationHTML(job){
 const c=job.decision?.continuation;if(!c?.hasPrevious)return '';
 return '<div class="notice"><strong>本次补充研究的变化：</strong>'+esc(c.outcome==='no_new_evidence'?'没有取得新原件、复算记录或同题已解决结果。':'新增 '+c.newSourceIds.length+' 份原件、'+c.newCalculationIds.length+' 项复算；同题已解决 '+c.resolvedQuestions.length+' 项。')+'<p>'+esc(c.nextStep)+'</p></div>';
}
function researchReady(job){return job.decision?.status==='ready'||job.verification?.status==='verified';}
function decisionHTML(job){
 const d=job.decision,p=d?.report?.parsed;if(!d)return '';
 return '<div class="notice '+(d.status==='ready'?'green':'')+'">'+esc(d.status==='ready'?'研究建议已完成 · 已复核关键依据':p?(['running','queued'].includes(job.status)?'阶段观点 · 正在完成反方复核':'阶段观点已保存 · 最终复核未完成'):d.phase||'正在形成四维观点')+'</div>'+(p?'<div class="rule-block"><h2>'+esc(p.decision.stance)+'</h2><p>'+esc(d.report.summary)+'</p><p>'+esc(p.decision.horizon)+' · 研究信心：'+esc(p.decision.conviction)+'</p><p><strong>与你的偏好是否相符：</strong>'+esc(p.decision.preferenceFit)+'</p></div>':'');
}
function criterionChecksHTML(checks=[]){
 if(!checks.length)return '';
 const level={published:'来源读数已确认',recalculated:'已有复算记录',inference:'分析判断',unavailable:'缺少数据'};
 const resolved=checks.filter(c=>c.result!=='unresolved'),pending=checks.filter(c=>c.result==='unresolved'&&c.requiredFor!=='optional_precision'),optional=checks.filter(c=>c.result==='unresolved'&&c.requiredFor==='optional_precision');
 const row=c=>'<section class="rule-block"><h3>'+esc(c.question)+'</h3><p><strong>'+esc(c.answer)+'</strong></p><p>'+esc(level[c.evidenceLevel])+' · '+esc(c.scope)+(c.requiredFor?' · '+esc({conclusion:'影响当前判断',buy_execution:'具体买入条件',optional_precision:'可选精度补充'}[c.requiredFor]):'')+'</p>'+(c.limitation?'<p class="disclosure">'+esc(c.limitation)+'</p>':'')+'</section>';
 return '<h3>你的条件逐项怎么判断</h3><div class="research-checks">'+resolved.map(row).join('')+'</div>'+(pending.length?'<details class="research-checks-pending"><summary>查看影响判断或买入条件的缺项（'+pending.length+'项）</summary>'+pending.map(row).join('')+'</details>':'')+(optional.length?'<details><summary>可选计算补充 · 不需继续研究（'+optional.length+'项）</summary>'+optional.map(row).join('')+'</details>':'');
}

function researchGapsHTML(gaps=[]){
 const groups=[['conclusion','影响当前判断'],['buy_execution','具体买入条件'],['optional_precision','可选精度补充 · 不影响本轮收尾'],[null,'历史缺项及其影响']];
 return groups.map(([key,label])=>{const items=gaps.filter(g=>(g.requiredFor||null)===key);return items.length?'<details><summary>'+label+'（'+items.length+'项）</summary>'+items.map(g=>'<p><strong>'+esc(g.topic)+'</strong><br>'+esc(g.impact)+(g.reason?'<br>为什么需要：'+esc(g.reason):'')+'<br>'+(key==='optional_precision'?'如需更精确：':'后续处理：')+esc(g.nextStep)+'</p>').join('')+'</details>':'';}).join('');
}
function decisionDetailHTML(p){
 if(!p.decision)return '';
 const names={fundamentals:'基本面',market:'市场与估值',news:'新闻与催化',sentiment:'情绪与资金'};
 return criterionChecksHTML(p.checks)+'<h3>四个方面如何影响判断</h3><div class="research-lenses">'+p.lenses.map(l=>'<section class="rule-block"><h3>'+names[l.key]+'</h3><div>'+safeReport(l.view)+'</div><p class="disclosure">'+esc(l.weight)+'</p></section>').join('')+'</div><section class="rule-block"><h3>多空交锋与裁决</h3>'+[['bull','支持配置'],['bear','反对配置'],['response','回应关键分歧'],['verdict','最终取舍']].map(([key,label])=>'<p><strong>'+label+'：</strong>'+esc(p.debate[key])+'</p>').join('')+'</section><h3>什么变化会改变建议</h3><ul>'+p.decision.reversalTriggers.map(s=>'<li>'+esc(s)+'</li>').join('')+'</ul>'+researchGapsHTML(p.gaps)+'<details><summary>关键事实与复核修订</summary>'+p.facts.map(f=>'<p>'+esc(f.id)+' · '+esc(f.asOf)+' · '+esc(f.claim)+' '+(f.sourceUrls||[]).map(url=>safeReport('[原始来源]('+url+')')).join(' ')+'</p>').join('')+'<p>'+esc(p.review?.recommendationChange||'正在复核')+'</p>'+(p.review?.corrections||[]).map(c=>'<p>'+esc(c)+'</p>').join('')+'</details>';
}

function researchJobStatus(job){if(job.kind==='research'&&job.decision?.report&&['failed','interrupted','cancelled'].includes(job.status))return 'review_pending';return job.kind==='research'&&job.status==='completed'&&!researchReady(job)?'legacy_unchecked':job.status;}
function verificationHTML(job){
 if(job.decision)return decisionHTML(job)+researchProgressHTML(job);
 const v=job.verification;if(!v)return job.kind==='research'?'<div class="notice">这份历史报告生成时尚无逐项验收。已有结论不能视为全部核验通过，请重新研究。</div>':'';
 const sources=v.evidence?.sources||[],calculations=v.evidence?.calculations||[];
 return '<div class="notice '+(v.status==='verified'?'green':'')+'">'+(v.status==='verified'?'必需研究项已通过本次证据与复算审查。':'正在核验或等待继续取证；尚未发布正式报告。')+' 已执行 '+(v.round||0)+' 轮，读取 '+sources.length+' 份原件，完成 '+calculations.length+' 项复算。</div>'+(v.missing?.length?'<h3>继续核验的具体事项</h3>'+v.missing.map(m=>'<div class="rule-block"><strong>'+esc(m.question||m.id)+'</strong><p>'+esc(m.reason)+'</p><p>'+esc(m.nextAction)+'</p></div>').join(''):'')+((v.requirements||[]).length?'<details><summary>查看本次研究验收范围</summary><ul>'+v.requirements.map(r=>'<li>'+esc(r.question)+'</li>').join('')+'</ul></details>':'');
}
function researchAdviceHTML(job){
 const parsed=(job.decision?.report||job.structured)?.parsed||{},priorities=parsed.priorities||[];
 if(!priorities.length)return '<div class="chat-reply report">'+safeReport(parsed.report||job.structured?.summary||'')+'</div>';
 return continuationHTML(job)+'<div class="research-priorities">'+priorities.map(p=>'<section class="research-priority"><div class="priority-heading"><span class="priority-rank">'+esc(p.rank)+'</span><h3>'+esc(p.title)+'</h3></div><p class="priority-timing">'+esc(p.timing)+'</p><p class="priority-action">'+esc(p.action)+'</p><div class="priority-evidence"><strong>数据依据</strong><div>'+safeReport(p.evidence)+'</div></div><p><strong>为什么排这里：</strong>'+esc(p.whyFirst)+'</p><details><summary>收益代价与调整条件</summary><p>'+esc(p.tradeoff)+'</p><p><strong>何时调整：</strong>'+esc(p.reconsiderWhen)+'</p></details></section>').join('')+'</div>'+
  decisionDetailHTML(parsed)+'<details class="research-details"><summary>展开深入分析</summary><div class="report">'+safeReport(parsed.report)+'</div></details>'+
  (parsed.verificationNotes?'<details class="research-verification"><summary>查看数据来源、核验过程与口径</summary><div class="report">'+safeReport(parsed.verificationNotes)+'</div></details>':'');
}
function researchReportText(job){
 if(job.kind==='research'&&!researchReady(job))return '此研究尚未完成，阶段观点可在页面阅读。';
 const structured=job.decision?.report||job.structured;const parsed=structured?.parsed;if(!parsed)return job.result?.text||job.error||'尚未完成';
 if(!parsed.priorities?.length)return parsed.report||job.result?.text||'';
 return structured.summary+'\n\n'+(parsed.checks||[]).map(c=>c.question+'：'+c.answer+'\n口径：'+c.scope+'\n'+c.limitation).join('\n\n')+'\n\n'+(parsed.decision?'方向：'+parsed.decision.stance+'；期限：'+parsed.decision.horizon+'；信心：'+parsed.decision.conviction+'\n\n'+parsed.lenses.map(l=>({fundamentals:'基本面',market:'市场与估值',news:'新闻与催化',sentiment:'情绪与资金'}[l.key]||l.key)+'：'+l.view+'（'+l.weight+'）').join('\n\n')+'\n\n多空交锋：'+Object.values(parsed.debate).join('\n\n')+'\n\n改变建议的条件：'+parsed.decision.reversalTriggers.join('；')+'\n\n':'')+parsed.priorities.map(p=>'## '+p.rank+'. '+p.title+'\n\n'+p.timing+'\n\n'+p.action+'\n\n数据依据：'+p.evidence+'\n\n优先原因：'+p.whyFirst+'\n\n收益代价：'+p.tradeoff+'\n\n何时调整：'+p.reconsiderWhen).join('\n\n')+'\n\n'+parsed.report+'\n\n## 核验说明\n\n'+parsed.verificationNotes+(parsed.decision?'\n\n## 数据缺口及影响\n\n'+parsed.gaps.map(g=>g.topic+'：'+g.impact+'；下一步：'+g.nextStep).join('\n\n')+'\n\n## 关键事实与复核修订\n\n'+parsed.facts.map(f=>f.id+' · '+f.asOf+'：'+f.claim+' '+(f.sourceUrls||[]).map(url=>'[原始来源]('+url+')').join(' ')).join('\n\n')+'\n\n'+(parsed.review?.corrections||[]).join('\n')+'\n'+(parsed.review?.recommendationChange||''):'');
}
function assistantAnalysisHTML(parent){
 return state.jobs.filter(j=>j.input?.assistantAction?.jobId===parent.id).map((j,index,jobs)=>{
  const waiting=['running','queued'].includes(j.status),report=j.structured?.parsed?.report||(!j.structured?j.result?.text:'');
  const content='<section class="rule-block assistant-analysis" data-job-id="'+esc(j.id)+'"><div class="panel-title"><h3>'+esc({research:'持仓与产品研究',review:'投资复盘',screen_research:'筛选候选研究'}[j.kind]||'分析任务')+'</h3>'+tag(researchJobStatus(j))+'</div>'+
   (waiting?'<div class="chat-thinking"><span class="status-dot"></span>'+esc(j.stage||(j.progress?'正在核对资料并生成分析报告…':'正在启动分析…'))+'</div>'+(j.decision?.report?verificationHTML(j)+researchAdviceHTML(j):'')+button('停止分析','job-cancel',j.id):
    j.status==='completed'?verificationHTML(j)+'<p>'+esc(j.structured?.summary||'分析已完成')+'</p>'+(j.kind==='research'?researchAdviceHTML(j):report?'<div class="chat-reply">'+safeReport(report)+'</div>':'')+((j.structured?.questions||[]).length?'<div class="notice">需要你补充：'+j.structured.questions.map(esc).join('；')+'</div>':'')+button('查看完整结果','job-result',j.id)+(j.kind!=='research'||researchReady(j)?button('导出报告','job-export',j.id):'')+(j.kind==='research'?button('补充新的研究问题','job-rerun',j.id):''):
    verificationHTML(j)+(j.decision?.report?researchAdviceHTML(j):'')+(j.decision?.report||j.status==='research_limited'?researchFailureHTML(j):'<div class="notice error">'+esc(jobError(j.error||'分析已中断'))+'</div>')+(j.status==='research_limited'?button('有新资料时补充研究','job-rerun',j.id):button(j.decision?.report?'完成本次研究':j.verification?'用已有资料形成研究建议':'重试分析','job-retry',j.id)))+(j.kind==='research'&&j.decision?.report?button('先制定月度计划与纪律','plan-guide',j.id):'')+(waiting?'':button('删除记录','job-delete',j.id))+'</section>';
  return index<jobs.length-1&&!waiting?'<details class="research-history"><summary>查看此前研究 · '+esc(dt(j.created))+'</summary>'+content+'</details>':content;
 }).join('');
}
function focusLatestAssistant(){
 const box=$('#assistant-transcript');if(!box)return;
 const turn=box.querySelector('.chat-turn:last-child');
 const target=turn?[...turn.querySelectorAll('.assistant-analysis')].at(-1)||turn:null;
 if(target)box.scrollTop+=target.getBoundingClientRect().top-box.getBoundingClientRect().top-10;
 else box.scrollTop=box.scrollHeight;
}

function assistantRecovery(job,jobs){
 if(!['failed','interrupted'].includes(job.status))return null;
 // Legacy retries have no parent ID. Only match consecutive identical questions,
 // with identical attachments and context; never mark an unrelated answer recovered.
 const signature=j=>JSON.stringify([j.input?.text,j.input?.sourceIds||[],j.input?.contextPage||'overview',j.input?.positionId||null,j.input?.screenId||null,j.input?.planningGuide||null,j.input?.evidenceFromJobId||null]);
 const key=signature(job);
 for(const candidate of jobs.slice(jobs.findIndex(j=>j.id===job.id)+1)){
  if(signature(candidate)!==key)return null;
  if(candidate.status==='completed'&&candidate.structured?.parsed?.reply)return candidate;
 }
 return null;
}
let lastStatePoll=0;
async function pollWorkbench(now=Date.now()){
 const active=state?.jobs.some(j=>['running','queued'].includes(j.status))||['queued','running'].includes(state?.verification?.latest?.status);
 if(polling||!state||(!active&&(!['assistant','overview','holdings'].includes(view)||now-lastStatePoll<15000)))return;
 polling=true;lastStatePoll=now;
 try{
  const bootstrap=await api('/bootstrap');token=bootstrap.token;
  await load(!$('#dialog').open&&(view==='analysis'||view==='rules'&&active));
  if(!$('#dialog').open){refreshAssistant();syncPortfolioView();}
 }catch{}finally{polling=false;}
}

function assistantMessages(){
 const jobs=state.jobs.filter(j=>j.kind==='assistant');
 return jobs.map(j=>{
  const answer=j.structured?.parsed,waiting=['running','queued'].includes(j.status),recovered=assistantRecovery(j,jobs);
  return '<article class="chat-turn" data-turn-id="'+esc(j.id)+'"><div class="chat-message chat-user"><div class="chat-role">你 <small>'+dt(j.created)+'</small></div><div>'+esc(j.input.text)+'</div></div><div class="chat-message chat-assistant"><div class="chat-role"><span class="assistant-orb">知</span>投资助手 '+(waiting?tag(researchJobStatus(j)):'')+'</div>'+
   (answer?'<div class="chat-reply">'+safeReport(answer.reply)+'</div>'+((j.structured.questions||[]).length?'<div class="chat-question">'+j.structured.questions.map(q=>'<p>'+esc(q)+'</p>').join('')+'</div>':'')+'<div class="actions">'+answer.actions.map((a,i)=>assistantActionButton(a,j,i)).join('')+'</div>'+(j.disciplineReview&&(!j.disciplineReview.ledgerComplete||j.disciplineReview.rows?.some(r=>r.status==='triggered_asof'||r.takeProfit?.status==='triggered_asof'))?button('流水已核齐，重新核查','discipline-confirm',j.id):'')+(j.disciplineReview?takeProfitControls():'')+assistantAnalysisHTML(j)+((j.id===jobs.at(-1)?.id)?'<div class="chat-suggestions">'+answer.suggestions.map(s=>button(esc(s),'assistant-suggest',s,'subtle small')).join('')+'</div>':''):
   recovered?'<div class="notice green">相同问题后来已成功回答（'+dt(recovered.finished||recovered.created)+'）。</div>'+button('查看后续回答','assistant-recovery',recovered.id)+'<details><summary>查看原失败记录</summary><p>'+esc(jobError(j.error||'回答已中断'))+'</p></details>':waiting?'<div class="chat-thinking"><span class="status-dot"></span>'+esc(j.stage||'正在结合当前账本整理回答…')+'</div>'+button('停止回答','job-cancel',j.id):'<div class="notice error">'+esc(jobError(j.error||'回答已中断'))+'</div>'+button('重试这条消息','job-retry',j.id))+'</div></article>';
 }).join('');
}
function assistantPage(){
 const pending=state.jobs.find(j=>j.kind==='assistant'&&['running','queued'].includes(j.status)),pageName=views.find(v=>v[0]===assistantContext)?.[1]||'投资总览';
 return title('投资助手','不必先学会填表，从一句话开始。',button('检查订阅连接','ai-status'),'YOUR INVESTMENT GUIDE')+
 planningPanel(true)+disciplinePanel()+'<div class="assistant-layout"><section class="panel assistant-chat"><div class="assistant-welcome"><span class="assistant-orb large">知</span><div><h2>我陪你一步步完成</h2><p>可以问怎么用、字段是什么意思，也可以让我把你的想法整理成设置或规则草稿。</p></div></div><div class="chat-starters">'+[
  '我是新手，请看我现在的进度，只带我做下一步。','我上传的持仓还缺什么？怎么补最省事？','先问我几个简单的问题，帮我设置投资目标。','我不知道怎么写交易纪律，请一步步带我制定。'
 ].map(q=>button(q,'assistant-suggest',q,'secondary small')).join('')+'</div><div id="assistant-transcript" class="chat-transcript" aria-live="polite">'+assistantMessages()+'</div><div class="chat-compose"><label for="assistant-input">直接说你的问题</label><textarea id="assistant-input" aria-label="和投资助手对话" rows="3" maxlength="8000" placeholder="例如：这些字段我看不懂，你先告诉我第一步该做什么。">'+esc(assistantDraft)+'</textarea><div id="assistant-send-error" role="alert"></div><div class="chat-compose-bottom"><small>Enter发送 · Shift+Enter换行</small><button class="button primary" id="assistant-send" data-action="assistant-send" '+(pending?'disabled':'')+'>发送</button></div><p class="fine-note">发送时会把当前账本摘要、截图识别结果与最近12轮对话交给你的 ChatGPT 订阅模型；对话保存在本机。</p></div></section><aside class="assistant-side"><section class="panel"><h2>研究与计划并行推进</h2><p>当前上下文：'+esc(pageName)+'</p><div class="guide-step">① 看清已有持仓和缺项</div><div class="guide-step">② 聊清目标、期限与投入</div><div class="guide-step">③ 为持仓制定交易纪律</div><div class="guide-step">④ 按纪律分析与复盘</div><p class="fine-note">助手生成的设置和规则会先打开核对表单，由你保存后应用。</p>'+button('继续查看当前页面','nav',assistantContext==='assistant'?'overview':assistantContext)+'</section></aside></div>';
}

// Polling updates preserve the reader's position and expanded evidence.
const liveHTML=new WeakMap();
function liveKeys(box,selector){
 const counts=new Map();return [...box.querySelectorAll(selector)].map(el=>{
  const owner=el.closest('[data-job-id]')?.dataset.jobId||el.closest('[data-turn-id]')?.dataset.turnId||'';
  const text=(el.tagName==='DETAILS'?el.querySelector('summary')?.textContent:el.textContent)||'';
  const base=owner+'|'+el.tagName+'|'+text.trim().slice(0,160),n=counts.get(base)||0;counts.set(base,n+1);return {el,key:base+'|'+n};
 });
}
function preserveLiveView(box,replace,{followBottom=false}={}){
 const top=box.scrollTop,atBottom=box.scrollHeight-top-box.clientHeight<=12;
 const details=new Map(liveKeys(box,'details').map(({el,key})=>[key,el.open]));
 const edge=box.getBoundingClientRect().top;
 const anchor=liveKeys(box,'h2,h3,p,summary').find(({el})=>el.getClientRects().length&&el.getBoundingClientRect().top>=edge&&el.getBoundingClientRect().top<edge+box.clientHeight);
 const offset=anchor?.el.getBoundingClientRect().top;
 replace();
 for(const {el,key} of liveKeys(box,'details'))if(details.has(key))el.open=details.get(key);
 box.scrollTop=top;
 if(followBottom&&atBottom)box.scrollTop=box.scrollHeight;
 else if(anchor){const next=liveKeys(box,'h2,h3,p,summary').find(x=>x.key===anchor.key);if(next)box.scrollTop+=next.el.getBoundingClientRect().top-offset;}
}
function updateLiveHTML(box,html,options){
 if(liveHTML.get(box)===html)return false;
 preserveLiveView(box,()=>{box.innerHTML=html;},options);liveHTML.set(box,html);return true;
}

function refreshAssistant(){
 if(view!=='assistant'||!$('#assistant-transcript'))return;
 const box=$('#assistant-transcript');
 updateLiveHTML(box,assistantMessages(),{followBottom:true});
 $('#assistant-send').disabled=state.jobs.some(j=>j.kind==='assistant'&&['running','queued'].includes(j.status));
}
async function sendAssistant(){
 const input=$('#assistant-input'),text=input.value.trim();if(!text)return;
 $('#assistant-send').disabled=true;$('#assistant-send-error').textContent='';
 try{await api('/jobs',{kind:'assistant',text,contextPage:assistantContext});assistantDraft='';input.value='';await load(false);refreshAssistant();$('#assistant-transcript').scrollTop=$('#assistant-transcript').scrollHeight;}
 catch(e){$('#assistant-send-error').textContent=e.message;$('#assistant-send').disabled=false;}
}

function deletedRecordsHTML(kind){
 const rows=(state.deletedRecords||[]).filter(r=>r.kind===kind);
 return rows.length?panel('已删除记录',table(['记录','账户','删除时间','操作'],rows.slice().reverse().map(r=>[esc(r.name)+(r.code?' · '+esc(r.code):''),esc(r.account||'—'),dt(r.deletedAt),button('恢复','record-restore',r.id)]))+'<p class="disclosure">删除的记录已移出当前列表和持仓统计，可在这里恢复。</p>'):'';
}
async function deleteRecord(kind,id){
 const p=await api('/records/delete/preview',{kind,id});
 const labels={position:'持仓',trade:'交易流水',rule:'纪律规则',task:'待办',report:'纪律检查',quote:'净值',quote_history:'净值历史',review:'复盘记录',metrics:'指标',job:'分析或对话记录'};
 modal('删除前核对','<h3>'+esc(p.name)+'</h3>'+(p.code?'<p>代码：'+esc(p.code)+' · 账户：<strong>'+esc(p.account||'默认账户')+'</strong></p>':'')+(p.created?'<p>'+dt(p.created)+'</p>':'')+
 '<div class="notice">'+(kind==='position'?'删除后，该持仓及下列关联记录会从当前账本移除，持仓总额随之更新。这是清理账本记录，不会产生卖出或赎回。':'删除后，这些记录不再出现在历史列表和助手上下文中。已采纳的持仓、规则与指标保留。')+'原始截图保留，可在“已删除记录”中恢复。</div>'+
 table(['将移除的记录','数量'],Object.entries(p.counts).map(([key,value])=>[esc(labels[key]||key),String(value)]))+(p.settingsChanged?'<div class="notice">仓位限制中对该持仓的引用也会移除。</div>':''),async()=>{
  await api('/records/delete/confirm',{previewId:p.id,confirmed:true});close();await load();toast('记录已删除，可在“已删除记录”恢复');
 },{submit:'确认删除'});
}
function jobsHTML(){return state.jobs.length?historySelectionToolbar()+state.jobs.slice().reverse().map(j=>'<div class="job-item"><div class="job-top"><div><h3>'+('<input type="checkbox" class="job-select" data-action="job-select" data-id="'+esc(j.id)+'" aria-label="选择历史记录 '+esc(j.id)+'" '+(historySelection().has(j.id)?'checked ':'')+(!canSelectHistoryJob(j)?'disabled ':'')+'> ')+({assistant:'投资助手对话',research:'产品与持仓研究',review:'投资复盘分析',extract_positions:'持仓截图识别',extract_trades:'交易凭证识别',extract_screen:'筛选要求整理',screen_research:'筛选候选研究'}[j.kind])+' '+tag(researchJobStatus(j))+'</h3><p>'+dt(j.created)+'</p></div><div class="actions">'+(['running','queued'].includes(j.status)?button('查看进度','job-result',j.id)+button('取消','job-cancel',j.id):button('查看','job-result',j.id)+button('删除记录','job-delete',j.id)+(['failed','interrupted','cancelled','needs_evidence'].includes(j.status)?button(j.verification?'用已有资料形成研究建议':'重试','job-retry',j.id):''))+'</div></div>'+(j.error?'<div class="notice error">'+esc(jobError(j.error))+'</div>':'')+(['running','queued'].includes(j.status)?'<div class="progress-line"></div><p>'+esc(j.stage||'正在启动分析…')+'</p>'+(j.decision?.report?'<div class="notice green"><strong>阶段观点已可阅读：</strong>'+esc(j.decision.report.summary)+'</div>':'')+(j.verification?'<p class="disclosure">第 '+j.verification.round+' 轮 · 已读取 '+(j.verification.evidence?.sources?.length||0)+' 份原件 · '+(j.verification.evidence?.calculations?.length||0)+' 项复算</p>':''):'')+'</div>').join(''):empty('暂无研究任务','深度研究由你点击启动；额度不足时暂停，不切换额外收费接口。');}
function analysis(){return title('研究分析','把研究判断与现行纪律放在一起，清楚地看见分歧。',button('检查订阅连接','ai-status'))+verificationPanel()+'<div class="notice green"><strong>普通研究：有进展就保存，有充分依据就收尾。</strong><p>默认研究先核对来源、日期和口径，再比较正反观点。取证到5分钟开始收尾，研究引擎6分钟停止；连续3次检索没有新线索就停止扩搜。阶段结论和修订记录会保留，缺项只影响对应判断。</p></div>'+panel('发起一次研究',select('分析对象','analysis-position',[['','未持有产品 / 自由研究'],...state.positions.map(p=>[p.id,p.name+' · '+p.code])])+field('你想了解什么？','analysis-text','',{area:true,placeholder:'例如：检查该持仓的基本面与估值变化，并逐项对照我的现行规则。'})+'<div class="actions">'+button('开始订阅研究','research-start','','primary')+'<span class="disclosure">仅在点击后调用模型，结果不自动修改规则或记录成交。</span></div>')+panel('任务与历史报告',jobsHTML())+deletedRecordsHTML('job');}
function reviews(){const week=state.trades.filter(t=>Date.now()-Date.parse(t.date)<7*86400000&&t.status==='confirmed');return title('投资复盘','记录当时的理由，也允许对自己的判断重新思考。',button('导出复盘','reviews-export')+button('AI复盘','review-research')+button('写一条复盘','review-new','','primary'))+'<div class="equal-columns">'+panel('最近七天', '<div class="metric-label">已确认成交</div><div class="metric-value">'+week.length+' <small class="muted">笔</small></div><p class="disclosure">基于已记录的交易统计，不推断未提供的操作。</p>')+panel('复盘原则','<div class="checklist"><div class="checklist-item"><span class="check-icon">✓</span><div><h3>规则问题与执行偏差分开</h3><p>实际成交照常记录，不改写过去的纪律。</p></div></div><div class="checklist-item"><span class="check-icon">↗</span><div><h3>事实、推测与事后回忆分开</h3><p>证据不足时，留下待核实的问题。</p></div></div></div>')+'</div>'+'<div class="search-row"><input class="input" id="review-search" placeholder="查找复盘标题、内容或日期"></div>'+panel('我的记录',state.reviews.length?state.reviews.slice().reverse().map(r=>'<article class="review-card"><h3>'+esc(r.title)+' '+badge(r.reasonTiming==='pre'?'事前记录':'事后回忆','neutral')+'</h3><p>'+esc(r.content)+'</p><small>'+dt(r.created)+(r.tradeId?' · 已关联成交':'')+'</small></article>').join(''):empty('给未来的自己留一句话','这次做了什么，为什么这样做，有哪些证据仍然缺失？'));
}
function settings(){const a=sysStatus.ai||{};return title('设置与维护','让资产记录长期可用，也让运行状态清晰可见。')+'<div class="equal-columns">'+panel('投资目标与组合限制','<p>'+esc(state.settings.goals||'尚未填写')+'</p><p class="disclosure">持有期限：'+esc(state.settings.horizon||'待确认')+'<br>本次明确投入额度：¥ '+money(state.settings.budget)+'<br>仓位限制：'+(state.settings.limits?.length||0)+' 项</p>'+tag(state.settings.preferencesConfirmed?'active':'draft'),button('核对与编辑','settings-edit'))+panel('ChatGPT订阅连接','<p>'+badge(a.connected?'已识别订阅登录':'尚未连接',a.connected?'':'warn')+'</p><p class="disclosure">当前连接：'+(a.connected?'ChatGPT订阅':'等待登录')+'<br>模型实测：'+(a.verifiedInference?'已成功完成一次调用':'尚未在当前服务中验证')+'<br>额度用尽暂停，不自动使用付费后备模型。</p>'+(a.message?'<div class="notice">'+esc(a.message)+'</div>':''),button('检查连接','ai-status'))+'</div>'+panel('完整备份与恢复','<p class="disclosure">备份包含本地账本、规则版本、图片凭证、研究报告及复盘。恢复前先预览，并自动保存当前账本备份。凭据不打包。</p><div class="actions">'+button('创建并下载备份','backup-create','','primary')+button('从文件恢复','backup-restore')+button('查看本机备份','backup-list')+button('查看更正与版本记录','audit')+'<a class="button secondary small" href="/api/export?workspace='+mode+'" download>导出可读记录</a>'+'</div><p class="config-detail">本地数据目录：'+esc(sysStatus.dataDirectory||'')+'</p>')+panel('行情与本机运行','<p class="disclosure">运行中每15分钟刷新已登记持仓行情并检查规则。退出或关机停止，深度AI研究仍由你点击启动。</p><p class="disclosure">最近刷新：'+dt(sysStatus.market?.lastRun)+'</p>'+(sysStatus.market?.errors||[]).map(e=>'<div class="notice">'+esc(e.code+'：'+e.error)+'</div>').join('')+'<div class="actions">'+button('刷新行情','refresh-quotes')+button('退出工作台服务','shutdown','','danger small')+'</div>')+panel('原有工具与资料','<p class="disclosure">保留原工具目录与已有报告入口。旧账本写入不在兼容查询里执行，避免两套账本悄悄分叉。</p><div class="actions">'+button('Tradingagents能力目录','legacy-list')+button('读取旧持仓为核对草案','legacy-import')+button('启动原工具服务','legacy-start')+button('原复盘工具','legacy-review')+'</div>');}

let dialogHandler=null;

let researchDialog=null;
function researchSignature(job){return JSON.stringify([job.status,job.decision?.status,job.decision?.phase,job.decision?.report?.data,job.decision?.checkpoints,job.decision?.completion]);}
function showDecisionModal(job){
 const waiting=['running','queued'].includes(job.status),hasReport=Boolean(job.decision?.report),hasProgress=hasReport||job.decision?.checkpoints?.length;
 modal('研究建议',verificationHTML(job)+(hasReport?researchAdviceHTML(job):(waiting?'<p>正在形成观点，阶段结论保存后会显示在这里。</p>':'<p>本轮尚未形成完整报告，已取得的阶段结论保留在上方。</p>'))+researchFailureHTML(job)+'<div class="actions">'+(hasProgress?button('先制定月度计划与纪律','plan-guide',job.id,'primary'):'' )+(waiting?button('停止分析','job-cancel',job.id):researchReady(job)||job.status==='research_limited'?button('补充新的研究问题','job-rerun',job.id):button('完成本次研究','job-retry',job.id))+(researchReady(job)?button('导出报告','job-export',job.id):'')+(!waiting?button('删除记录','job-delete',job.id):'')+'</div>',null,{wide:true});
 researchDialog={id:job.id,signature:researchSignature(job)};
}
function refreshResearchDialog(){
 if(!researchDialog||!$('#dialog').open)return;const job=state.jobs.find(j=>j.id===researchDialog.id);if(!job||researchSignature(job)===researchDialog.signature)return;
 const body=$('#dialog-body');preserveLiveView(body,()=>showDecisionModal(job));
}

function modal(name,html,handler=null,{wide=false,submit='保存'}={}){researchDialog=null;const d=$('#dialog');d.classList.toggle('wide',wide);$('#dialog-title').textContent=name;$('#dialog-body').innerHTML=html;$('#dialog-error').textContent='';$('#dialog-submit').textContent=submit;$('#dialog-submit').hidden=!handler;$('#dialog-submit').disabled=false;dialogHandler=handler;if(!d.open)d.showModal();}
function close(){ $('#dialog').close();dialogHandler=null;researchDialog=null; }
function formObject(form){return Object.fromEntries(new FormData(form));}
$('#dialog-form').addEventListener('submit',async e=>{e.preventDefault();if(!dialogHandler)return;const f=e.currentTarget,h=dialogHandler;$('#dialog-submit').disabled=true;$('#dialog-error').textContent='';try{await h(formObject(f),f);}catch(err){$('#dialog-error').textContent=err.message;}finally{$('#dialog-submit').disabled=false;}});
function holdingEvidenceHTML(r){
 const notes=[];
 if(r.costPrice!=null&&r.costPrice!=='')notes.push('图中持仓成本价：'+r.costPrice+' 元/份');
 if(r.platformProfit!=null&&r.platformProfit!=='')notes.push('图中持有收益：'+r.platformProfit+' 元'+(r.platformProfitRate!=null?'（'+r.platformProfitRate+'%）':''));
 if(r.cumulativeProfit!=null&&r.cumulativeProfit!=='')notes.push('图中累计收益：'+r.cumulativeProfit+' 元');
 if(r.navDateText)notes.push('图中净值日期：'+r.navDateText+(r.nav!=null?'，单位净值 '+r.nav+' 元/份':''));
 if(r.dateCandidate)notes.push('候选日期：'+r.dateCandidate.value+'；'+r.dateCandidate.basis);
 if(r.costEstimate)notes.push('成本价 × 份额约 '+r.costEstimate.valueYuan+' 元；'+r.costEstimate.basis);
 if(r.platformCostEstimate)notes.push('市值 − 持有收益参考成本 '+r.platformCostEstimate.valueYuan+' 元；'+r.platformCostEstimate.basis);
 return notes.length?'<div class="notice">'+notes.map(esc).join('<br>')+'</div>':'';
}
let pendingHoldingImport=null;
function matchingHoldings(row){
 return state.positions.filter(p=>row.code&&p.code===row.code&&(!row.account||p.account===row.account)&&(!row.shareClass||!p.shareClass||p.shareClass===row.shareClass));
}
function continueHoldingImport(rows,sourceIds=[]){
 const matches=rows.map(row=>matchingHoldings(row));
 if(!matches.some(xs=>xs.length)){holdingForm(rows,sourceIds);return;}
 pendingHoldingImport={rows:rows.filter((r,i)=>!matches[i].length),sourceIds};
 const entries=rows.map((r,i)=>[esc(r.name||r.code),esc(r.platformProfit??'未识别')+' 元',matches[i].length?matches[i].map(p=>esc(p.account)+'：'+holdingProfitHTML(p)).join('<br>'):'尚未录入',matches[i].length?matches[i].map(p=>button('查看/更正 '+esc(p.account)+' 持仓','holding-correct',p.id)).join(' '):'可作为新持仓录入']);
 modal('对照已录入持仓','<div class="notice green">已找到相同产品的持仓。下方分别显示截图与账本中保存的收益；已录入的持仓无需再次新增。需要改动时，使用对应账户的“查看/更正”入口。</div>'+table(['产品','截图持有收益','已保存的持有收益','操作'],entries)+(pendingHoldingImport.rows.length?button('继续录入未匹配持仓','holding-import-unmatched','','primary'):'')+button('查看持仓与流水','nav','holdings'),null,{wide:true});
}
function holdingForm(rows=[{}],sourceIds=[],options={}){
 const fields=rows.map((r,i)=>{
  const n='r'+i,match=r.productMatch;
  const matchNote=match?.status==='exact'?'已按公开目录匹配产品代码与类型':match?.status==='abbreviation'?'已匹配唯一名称候选：原图简称“'+r.originalName+'”，请核对下方正式名称':match?.status==='ambiguous'?'存在多个匹配产品，请选择实际持有的一项':match?.status==='conflict'?'截图代码与产品名称不一致，请核对':match?.message||'';
  return '<div class="row-editor"><h3>持仓 '+(i+1)+' · '+esc(r.name||'待填写产品')+'</h3>'+(matchNote?'<p class="fine-note">'+esc(matchNote)+(match.sourceUrl?' · <a href="'+esc(match.sourceUrl)+'" target="_blank" rel="noopener">资料来源 ↗</a>':'')+'</p>':'')+
   holdingEvidenceHTML(r)+'<div class="field-grid three">'+field('持有份额',n+'.shares',r.shares??'',{required:true,help:r.shares?'':'图中未显示时，可补传持仓详情截图'})+field('当前市值（元）',n+'.value',r.value??'',{required:true})+field('核对日期',n+'.asOf',r.asOf||r.dateCandidate?.value||(sourceIds.length?'':date()),{type:'date',required:true,help:r.dateCandidate?.basis||''})+field('平台展示的持有收益（元）',n+'.platformProfit',r.platformProfit??'')+'</div>'+
   '<details '+(!r.code||!r.name||['ambiguous','conflict'].includes(match?.status)?'open':'')+'><summary>产品资料 · '+esc(r.code||'待匹配')+'（已填内容可展开修改）</summary>'+((match?.candidates?.length>1)?select('匹配产品',n+'.candidate',[['','请选择'],...match.candidates.map(p=>[p.code,p.name+' · '+p.code])],''):'')+'<div class="field-grid three">'+field('产品代码',n+'.code',r.code||'',{required:true})+field('产品名称',n+'.name',r.name||'',{required:true})+select('类型',n+'.type',[['fund','场外基金'],['etf','境内ETF'],['stock','A股']],r.type||'fund')+field('份额类别',n+'.shareClass',r.shareClass||'')+field('账户 / 渠道',n+'.account',r.account||'',{help:'可留空，使用默认账户'})+'</div></details>'+
   '<details><summary>可选资料 · 成本、指数与来源（暂不清楚可以跳过）</summary><div class="field-grid three">'+field('剩余持仓成本（元）',n+'.cost',r.cost??'',{help:'未知可留空，之后补充；不影响保存已知市值'})+field('跟踪指数代码',n+'.indexId',r.indexId||'',{placeholder:'未知可留空'})+field('证据来源',n+'.source',r.source||(sourceIds.length?'持仓截图':'用户核对'))+select('来源筛选方案',n+'.sourceScreenId',[['','无 / 原有持仓'],...state.screens.filter(s=>s.status==='confirmed').map(s=>[s.id,s.name])],r.sourceScreenId||'')+'</div><label class="check-label"><input type="checkbox" name="'+n+'.indexVerified" '+(r.indexVerified?'checked':'')+'>我已核实上述指数归属</label></details></div>';
 }).join('');
 const shared=rows.length>1?'<details open><summary>同一批截图的信息，只填一次</summary><div class="field-grid">'+field('这批截图的日期','batchAsOf','',{type:'date',help:'请使用截图对应日期，不是上传日期'})+field('这批截图的账户 / 渠道','batchAccount','',{help:'可留空；如支付宝、某证券账户'})+'</div>'+button('应用到全部持仓','holding-apply-common')+'</details>':'';
 modal(options.correctionId?'更正已确认的持仓起点':'核对自动整理的持仓',(options.correctionId?field('更正原因','correctionReason','',{required:true}):'')+'<div class="notice">已识别和匹配的内容已填好。入账只需补齐未显示的份额与日期，再核对金额；成本、指数和筛选方案均可跳过。也可以先关闭，识别结果会保留。已有持仓的变化请录入交易。</div>'+shared+fields,async f=>{
  const clean=rows.map((_,i)=>Object.fromEntries(Object.entries(f).filter(([k])=>k.startsWith('r'+i+'.')).map(([k,v])=>[k.split('.')[1],v]))).map(r=>({...r,indexVerified:r.indexVerified==='on',sourceIds}));
  const p=options.correctionId?await api('/correction/preview',{kind:'position',id:options.correctionId,row:clean[0],reason:f.correctionReason}):await api('/preview',{kind:'positions',rows:clean});confirmImport(p);
 },{wide:true,submit:'预览变化'});
 for(const [i,r] of rows.entries()){
  const picker=$('[name="r'+i+'.candidate"]');if(picker)picker.onchange=()=>{const p=r.productMatch.candidates.find(p=>p.code===picker.value);if(!p)return;for(const key of ['code','name','type'])$('[name="r'+i+'.'+key+'"]').value=p[key];$('[name="r'+i+'.shareClass"]').value=p.name.match(/([A-Z])$/)?.[1]||'';};
 }
}
function confirmImport(p){const isPosition=['positions','position_correction'].includes(p.kind);modal('入账前，最后核对一次','<div class="notice green">'+p.rows.length+' 条记录，其中 '+p.duplicates+' 条已处理。只有点击确认才会写入正式记录。</div>'+table(isPosition?['产品','日期','份额','市值','成本']:['订单','方向','日期','金额','状态'],p.rows.map(r=>isPosition?[esc(r.name)+'<div class="asset-code">'+esc(r.code)+'</div>',esc(r.asOf),num(r.shares/1e6),money(r.value),money(r.cost)]:[esc(r.orderRef)+(r.duplicate?' · 已处理':''),{buy:'买入',sell:'卖出',dividend:'分红',reinvest:'红利再投资'}[r.type],esc(r.date),money(r.amount),tag(r.status)])),async()=>{await api('/confirm',{previewId:p.id,requestId:p.id});close();await load();toast('已确认入账');},{wide:true,submit:'确认入账'});}
function tradeForm(positionId,initial={},sourceIds=[],options={}){if(!state.positions.length){toast('请先核对持仓起点');return;}const t=initial;modal(options.correctionId?'更正交易凭证':'记录交易 · 申请与成交分开',(options.correctionId?field('更正原因','correctionReason','',{required:true}):'')+'<div class="notice">成交金额填写不含费用的金额。买入总支出＝成交金额＋费用；卖出到账＝成交金额－费用。已发生的操作即使偏离纪律也照常记录。</div><div class="field-grid">'+select('持仓','positionId',state.positions.map(p=>[p.id,p.name+' · '+p.code]),t.positionId||positionId)+select('交易方向','type',[['buy','买入'],['sell','卖出'],['dividend','现金分红'],['reinvest','红利再投资']],t.type||'buy')+select('状态','status',[['submitted','申请中'],['confirmed','已确认成交'],['cancelled','已撤销']],t.status||'confirmed')+field('申请 / 交易日期','date',t.date??date(),{type:'date',required:true})+field('确认日期（已成交时）','confirmationDate',t.confirmationDate||t.date||date(),{type:'date'})+field('确认单价 / 净值（元，可留空）','unitPrice',t.unitPrice==null?'':String(t.unitPrice/1e6))+field('不含费用的成交金额（元）','amount',t.amount??'',{required:true})+field('费用（元）','fee',t.fee??'0',{required:true})+field('实际确认份额','shares',t.shares??'',{help:'现金分红填0；红利再投填写新增份额',required:true})+field('订单号 / 凭证编号','orderRef',t.orderRef||'',{required:true})+field('分笔成交编号（同订单多笔时）','fillRef',t.fillRef||'',{help:'不同成交填写不同编号；同一成交重复录入会去重'})+select('理由记录时点','reasonTiming',[['post','事后记录'],['pre','事前已有理由']],t.reasonTiming||'post')+select('关联建议（可留空）','taskId',[['','不关联'],...state.tasks.filter(x=>x.status!=='completed').map(x=>[x.id,x.name])],t.taskId||'')+select('关联循环止盈轮次（卖出时）','takeProfitCycleId',[['','不关联'],...(state.discipline?.takeProfit||[]).flatMap(x=>(x.history||[]).filter(c=>!c.execution.complete||c.id===t.takeProfitCycleId).map(c=>[c.id,x.name+' · 第'+c.number+'轮']))],t.takeProfitCycleId||'')+'</div>'+field('当时为什么这样做？','reason',t.reason||'',{area:true}),async f=>{const row={...f,sourceIds:sourceIds.length?sourceIds:(initial.sourceIds||[]),sourceId:sourceIds[0]||initial.sourceId||null};const p=options.correctionId?await api('/correction/preview',{kind:'trade',id:options.correctionId,row,reason:f.correctionReason}):await api('/preview',{kind:'trades',rows:[row]});confirmImport(p);},{wide:true,submit:'预览变化'});}
function previewTrades(rows,sourceIds=[]){modal('逐笔核对，一次确认本批交易','<div class="notice">未知字段保留为空。请选择对应持仓并核对日期、申请/成交状态、费用与订单号。</div>'+rows.map((t,i)=>{const n='batch'+i;return '<div class="row-editor"><h3>交易 '+(i+1)+'</h3><div class="field-grid three">'+select('对应持仓',n+'.positionId',[['','请选择持仓'],...state.positions.map(p=>[p.id,p.name])],t.positionId||'')+select('方向',n+'.type',[['buy','买入'],['sell','卖出'],['dividend','现金分红'],['reinvest','红利再投资']],t.type||'buy')+select('状态',n+'.status',[['submitted','申请中'],['confirmed','已确认'],['cancelled','已撤销']],t.status||'submitted')+field('日期',n+'.date',t.date||'',{type:'date',required:true})+field('不含费用金额（元）',n+'.amount',t.amount??'',{required:true})+field('费用（元）',n+'.fee',t.fee??'',{required:true})+field('份额',n+'.shares',t.shares??'',{required:true})+field('订单号 / 凭证编号',n+'.orderRef',t.orderRef||'',{required:true})+field('操作理由',n+'.reason',t.reason||'')+'</div></div>';}).join(''),async f=>{const parsed=rows.map((_,i)=>{const n='batch'+i;return {...Object.fromEntries(Object.entries(f).filter(([k])=>k.startsWith(n+'.')).map(([k,v])=>[k.slice(n.length+1),v])),sourceIds,sourceId:sourceIds[0]||null,reasonTiming:'post'};});const p=await api('/preview',{kind:'trades',rows:parsed});confirmImport(p);},{wide:true,submit:'预览整批变化'});}

const metricNames={price:'正式净值 / 收盘价（元）',profit_amount:'持有浮盈金额（元）',position_weight:'单产品仓位（%）',index_weight:'同指数合计仓位（%）',profit_rate:'持有浮盈率（%）',pe_percentile:'PE历史百分位（%）',pb_percentile:'PB历史百分位（%）',dividend_yield:'指数股息率（%）',drawdown:'高点回撤（%）',profit_giveback:'利润回吐（%）',risk_event:'已核实风险事件',index_id:'跟踪指数代码',channel_alipay:'支付宝可购买',expense_ratio:'费率（%）',tracking_error:'跟踪误差（%）',fund_size:'规模（亿元）',history_years:'成立年数'};
const ops=[['gte','≥'],['gt','>'],['lte','≤'],['lt','<'],['eq','等于']];
const coverage=[['holding','持有安排'],['buy','买入 / 加仓'],['take_profit','止盈'],['stop_loss','止损'],['risk_exit','风险退出'],['position','仓位限制']];
function conditionEditor(prefix,c={}){return '<div class="rule-condition" data-condition="'+prefix+'"><input class="input" name="'+prefix+'.metric" list="metric-list" placeholder="指标标识" value="'+esc(c.metric||'')+'" required><select name="'+prefix+'.op">'+ops.map(o=>'<option value="'+o[0]+'" '+(o[0]===c.op?'selected':'')+'>'+o[1]+'</option>').join('')+'</select><input class="input" name="'+prefix+'.value" placeholder="阈值" value="'+esc(c.value??'')+'" required><input class="input" type="number" min="0" name="'+prefix+'.maxAgeDays" title="数据有效天数" placeholder="有效天数" value="'+esc(c.maxAgeDays??'')+'" required><button type="button" class="item-delete" data-action="remove-condition" aria-label="删除条件">×</button></div><div class="field-help">来源约束（可选）：<input class="input" name="'+prefix+'.source" value="'+esc(c.source||'')+'" placeholder="留空表示接受已核实且未过期的数据来源">'+field('指标口径 / 事件证据标准',prefix+'.definition',c.definition||'',{area:true,help:'PE/PB注明对象、算法与历史窗口；股息率注明对象及期间；事件注明事实、影响范围与持续时间；回撤/回吐注明序列、窗口、基数、现金流/分红/费用和重置安排。与数据记录使用同一口径。'})+'</div>';}
function metricList(){return '<datalist id="metric-list">'+Object.entries(metricNames).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</datalist>';}
function ruleBlock(r={},i){const pref='rule'+i;return '<div class="rule-block" data-rule="'+pref+'"><div class="panel-title"><h2>规则 '+(i+1)+'</h2><button type="button" class="item-delete" data-action="remove-rule" aria-label="删除规则">×</button></div><input type="hidden" name="'+pref+'.id" value="'+esc(r.id||'')+'"><div class="field-grid">'+field('规则名称',pref+'.name',r.name||'',{required:true})+select('规则类型',pref+'.type',[['buy','买入 / 加仓'],['dca','定投'],['pause','暂停买入'],['take_profit','止盈'],['stop_loss','止损'],['risk_exit','风险退出'],['hold','持有检查']],r.type||'buy')+select('条件关系',pref+'.mode',[['all','全部满足'],['any','任一满足']],r.mode||'all')+select('执行周期',pref+'.repeat',[['once','本档仅执行一次'],['monthly','每月一期'],['weekly','每周一期']],r.repeat||'once')+'</div><div class="section-label">指标 / 比较方式 / 阈值 / 数据有效天数</div><div class="condition-list">'+(r.conditions?.length?r.conditions:[{}]).map((c,j)=>conditionEditor(pref+'c'+j,c)).join('')+'</div>'+button('＋ 增加条件','add-condition',pref,'subtle')+'<div class="field-grid">'+select('满足后建议',pref+'.actionKind',[['none','仅提示 / 不交易'],['buy_amount','按金额买入'],['sell_percent','卖出当前剩余份额的比例'],['sell_shares','卖出固定份额'],['exit','退出全部已登记份额']],r.action?.kind||'none')+field('数量（元 / % / 份，按动作）',pref+'.actionValue',r.action?.value??'')+'</div>'+field('执行后安排与恢复条件说明',pref+'.after',r.after||'',{placeholder:'未明确的恢复条件不会自动补猜'})+'</div>';}
function ruleForm(positionId,candidate=null){if(!state.positions.length){toast('请先建立持仓');return;}const p=state.positions.find(p=>p.id===positionId)||state.positions[0];const previous=state.rules.filter(r=>r.positionId===p.id).at(-1);const prev=candidate?{...previous,rules:candidate.rules,reason:candidate.reason||previous?.reason,sourceJobId:candidate.sourceJobId,coverage:candidate.coverage||previous?.coverage}:previous;modal('持仓规则卡 · '+p.name,metricList()+'<div class="notice">编辑生成新版本，旧版本和历史分析保留。具体数值由你确认；没有设置的指标不会被默认满足。</div>'+(prev?.entryCriteria?.length?'<div class="notice green">入选时条件：'+prev.entryCriteria.map(c=>esc(c.label||c.metric)).join('、')+'。这些是选标依据，只有下面明确配置的持续条件才用于退出判断。</div>':'')+field('为什么持有这个产品？','reason',prev?.reason||'',{area:true,required:true})+'<div class="section-label">规则完整性：明确配置或说明不采用的原因</div><div class="coverage-grid">'+coverage.map(([key,label])=>'<div class="coverage-item"><span>'+label+'</span>'+select('状态','coverage.'+key+'.status',[['pending','待制定'],['defined','已有明确安排'],['not_applicable','不采用此项']],prev?.coverage?.[key]?.status||'pending')+field('安排 / 不采用的原因','coverage.'+key+'.reason',prev?.coverage?.[key]?.reason||'')+'</div>').join('')+'</div><div id="rule-list">'+(prev?.rules||[]).map(ruleBlock).join('')+'</div>'+button('＋ 添加一条规则','add-rule','','secondary')+'<label class="check-label"><input type="checkbox" name="newCycle">明确开启新的执行周期（重置各档次数；否则保留已有待办进度）</label><label class="check-label"><input type="checkbox" name="activate">我已核对本版本，采纳并立即生效（不勾选则保存草案）</label>',async f=>{const rules=$$('[data-rule]').map(el=>{const pref=el.dataset.rule;return {id:f.newCycle==='on'?undefined:f[pref+'.id']||undefined,name:f[pref+'.name'],type:f[pref+'.type'],mode:f[pref+'.mode'],repeat:f[pref+'.repeat'],after:f[pref+'.after'],conditions:[...el.querySelectorAll('[data-condition]')].map(c=>{const n=c.dataset.condition;return {metric:f[n+'.metric'],op:f[n+'.op'],value:f[n+'.value'],maxAgeDays:Number(f[n+'.maxAgeDays']),source:f[n+'.source']||'',definition:f[n+'.definition']||''};}),action:{kind:f[pref+'.actionKind'],value:f[pref+'.actionValue']}};});const card={positionId:p.id,reason:f.reason,sourceScreenId:prev?.sourceScreenId,sourceJobId:prev?.sourceJobId,coverage:Object.fromEntries(coverage.map(([k])=>[k,{status:f['coverage.'+k+'.status'],reason:f['coverage.'+k+'.reason']}])),rules,activate:f.activate==='on',confirmed:f.activate==='on'};await api('/rules',card);close();await load();toast(card.activate?'新规则版本已生效':'规则草案已保存');},{wide:true,submit:'保存规则版本'});}
function renderReport(r){const e=r.evaluation;return '<div class="notice '+(e.status==='checked'?'green':'')+'">'+esc(statusLabels[e.status])+' · '+dt(r.created)+(e.missing.length?' · 缺项：'+esc(e.missing.join('、')):'')+'</div>'+(e.estimateWarnings||[]).map(w=>'<div class="notice">估算预警：'+esc(metricNames[w.metric]||w.metric)+' = '+esc(w.value)+' · '+esc(w.state==='met'?'估算触及阈值':w.state==='unmet'?'估算尚未触及阈值':'估算口径或日期待核对')+'。'+esc(w.note)+'</div>').join('')+e.checks.map(c=>'<div class="rule-block"><div class="panel-title"><h2>'+esc(c.name)+'</h2>'+tag(c.state)+'</div>'+table(['指标','阈值','当前值','结果 / 来源'],c.conditionsResult.map(x=>[esc(metricNames[x.condition.metric]||x.condition.metric),esc(ops.find(o=>o[0]===x.condition.op)?.[1]+' '+x.condition.value),esc(x.metric?.value??'未知')+(x.metric?.amount!=null?'<div>对应金额 ¥ '+num(x.metric.amount)+'</div>':''),tag(x.state)+' '+esc(x.reason)+'<div class="asset-code">'+esc(x.metric?.asOf||'')+' '+esc(x.metric?.source||'')+'</div><div class="fine-note">'+esc(x.condition.definition||'')+'</div>']))+'</div>').join('')+(e.suggestions.length?'<div class="section-label">按现行纪律的建议</div>'+e.suggestions.map(s=>'<div class="notice '+(s.blocked.length?'':'green')+'">'+esc(s.name)+'：'+(s.unit==='shares'?num((s.remaining??s.target)/1e6)+'份剩余':'¥ '+money(s.remaining??s.target))+' · '+esc(s.status==='completed'?'本周期已完成，不重复执行':s.blocked.length?s.blocked.join('；'):'条件满足，待实际执行与凭证确认')+'</div>').join(''):'<p class="disclosure">本次没有形成可执行动作。</p>');}
function screenForm(initial={}){const criteria=initial.criteria||[];modal('筛选要求 · 先确认条件',metricList()+field('方案名称','name',initial.name||'',{required:true})+field('主目标','goal',initial.goal||'长期积累资产，关注总回报',{required:true})+field('原始要求 / 来源说明','rawText',initial.rawText||'',{area:true})+'<div class="notice">选标要求与买入时机分开。低估、股息率等买卖阈值先保留在说明中，不能自动变成产品入选条件。</div><div id="criteria-list">'+criteria.map((c,i)=>criterionBlock(c,i)).join('')+'</div>'+button('＋ 添加筛选条件','add-criterion')+'<div class="section-label">独立的买入条件（可先留空，后续再制定）</div>'+select('买入条件关系','timingMode',[['all','全部满足'],['any','任一满足']],initial.timingMode||'all')+'<div id="timing-list">'+(initial.timingConditions||[]).map((c,i)=>conditionEditor('timing'+i,c)).join('')+'</div>'+button('＋ 添加买入条件','add-timing')+field('仍需明确的事项','unresolved',(initial.unresolved||[]).join('\n'),{area:true})+'<label class="check-label"><input type="checkbox" name="confirmed" '+(initial.status==='confirmed'?'checked':'')+'>我已核对条件、比较关系与数据有效期，确认此筛选准则</label>',async f=>{const cs=$$('[data-criterion]').map(el=>{const n=el.dataset.criterion;return {origin:criteria.find(c=>(c.label||'')===f[n+'.label'])?.origin||'',label:f[n+'.label'],metric:f[n+'.metric'],op:f[n+'.op'],value:f[n+'.value'],maxAgeDays:Number(f[n+'.maxAgeDays']),hard:f[n+'.hard']==='on',source:f[n+'.source']||'',definition:f[n+'.definition']||''};});await api('/screens',{parentId:initial.id||null,name:f.name,goal:f.goal,rawText:f.rawText,unresolved:f.unresolved.split('\n').filter(Boolean),criteria:cs,timingMode:f.timingMode,timingConditions:[...$('#timing-list').querySelectorAll('[data-condition]')].map(el=>{const n=el.dataset.condition;return {metric:f[n+'.metric'],op:f[n+'.op'],value:f[n+'.value'],maxAgeDays:Number(f[n+'.maxAgeDays']),source:f[n+'.source']||'',definition:f[n+'.definition']||''};}),confirmed:f.confirmed==='on',sourceIds:initial.sourceIds||[]});close();await load();toast('筛选方案已保存为新版本');},{wide:true,submit:'保存筛选方案'});}
function criterionBlock(c={},i){const n='criterion'+i;return '<div class="rule-block" data-criterion="'+n+'"><div class="field-grid">'+field('条件名称',n+'.label',c.label||'',{required:true})+'<label class="check-label"><input name="'+n+'.hard" type="checkbox" '+(c.hard!==false?'checked':'')+'>必须满足的硬条件</label></div>'+conditionEditor(n,c)+(c.origin?'<p class="fine-note">要求出处：'+esc(c.origin)+'</p>':'')+'</div>';}
function productForm(initial={}){const p=initial;const metrics=p.metrics||{};modal('候选产品 · 核对数据来源',metricList()+'<div class="field-grid">'+field('产品代码','code',p.code||'',{required:true})+field('产品名称','name',p.name||'',{required:true})+select('产品类型','type',[['fund','场外基金'],['etf','境内ETF']],p.type||'fund')+'</div><div class="notice">每个指标都保留日期与来源。请查看资料后再勾选核实；AI提取的数据默认待核实。</div><div id="product-metrics">'+Object.entries(metrics).map(([key,m],i)=>productMetric(key,m,i)).join('')+'</div>'+button('＋ 添加产品指标','add-product-metric')+'<label class="check-label"><input type="checkbox" name="confirmed">我已核对勾选为“已核实”的数据及来源</label>',async f=>{const values={};for(const el of $$('[data-product-metric]')){const n=el.dataset.productMetric;values[f[n+'.metric']]={value:f[n+'.value']===''?null:f[n+'.value'],asOf:f[n+'.asOf'],source:f[n+'.source'],sourceUrl:f[n+'.sourceUrl'],definition:f[n+'.definition']||'',amount:f[n+'.amount']===''?null:Number(f[n+'.amount']),kind:f[n+'.kind']==='estimate'?'estimate':f[n+'.verified']==='on'&&f.confirmed==='on'?'verified':'unverified'};}await api('/products',{code:f.code,name:f.name,type:f.type,metrics:values,confirmed:f.confirmed==='on'});close();await load();toast('候选数据已保存');},{wide:true,submit:'保存候选数据'});}
function productMetric(key='',m={},i){const n='pm'+i;return '<div class="row-editor" data-product-metric="'+n+'"><div class="field-grid three">'+field('指标标识',n+'.metric',key,{required:true,placeholder:'例如 index_id'})+field('值',n+'.value',m.value??'',{help:'未知留空；是/否使用 true 或 false'})+field('数据日期',n+'.asOf',m.asOf||'',{type:'date'})+field('来源名称',n+'.source',m.source||'')+select('数据类型',n+'.kind',[['unverified','正式数据 / 事件（仍需勾选核实）'],['estimate','盘中估算：仅作预警']],m.kind==='estimate'?'estimate':'unverified')+field('来源链接',n+'.sourceUrl',m.sourceUrl||'')+field('指标口径 / 事件证据标准',n+'.definition',m.definition||'',{area:true,help:'与对应规则的口径说明一致；未知时保持待核实'})+field('回撤 / 回吐对应金额（元）',n+'.amount',m.amount??'',{help:'只用于高点回撤与利润回吐，其他指标留空'})+'</div><label class="check-label"><input type="checkbox" name="'+n+'.verified" '+(['verified','official'].includes(m.kind)?'checked':'')+'>此项已经核实</label></div>';}


function settingsForm(draft=null){
 const s=draft?{...state.settings,...draft,...(draft.budgetYuan!=null?{budget:Math.round(Number(draft.budgetYuan)*100)}:{}),preferencesConfirmed:false}:state.settings;
 modal(draft?'核对助手整理的设置草稿':'核对投资偏好与仓位限制',(draft?'<div class="notice">这是对话整理的草稿，尚未保存。请检查补充内容后再保存；确认勾选与额度重置由你选择。</div>':'')+'<div class="notice green">当前已记录市值：¥ '+money(state.total)+'。'+(state.valuationComplete?'':'部分市值仍待核实。')+'比例的分母为投资持仓总额。</div><div class="field-grid">'+
 field('主目标','goals',s.goals||'长期积累资产',{required:true})+field('准备持有多久','horizon',s.horizon||'',{required:true})+field('组合市值有效天数','valuationMaxAgeDays',s.valuationMaxAgeDays??'',{type:'number',step:'1',required:true,help:'超过此日历天数的市值先刷新核对，再允许买入建议'})+
 field('本次明确可新增投入（元）','budget',s.budget==null?'':String(s.budget/100),{help:'同一额度会扣除后续已成交买入；未填写则不能执行买入建议'})+
 field('可接受的亏损 / 回撤金额说明','riskTolerance',s.riskTolerance||'')+'</div>'+
 '<label class="check-label"><input type="checkbox" name="resetBudget">将此金额作为新一期投入额度（重新开始扣减）</label>'+
 '<div class="section-label">用实际金额核对承受程度</div>'+select('模拟范围','scenario-position',[['','整个投资组合'],...state.positions.map(p=>[p.id,p.name])])+
 field('假设下跌比例（%，仅作情景演示）','scenario-percent',s.scenario?.percent??10,{type:'number',step:'1'})+'<div id="risk-scenario" class="notice"></div>'+
 field('如果持续出现这一变化，我的安排是','scenario-response',s.scenario?.response||'',{area:true})+
 field('不接受的操作与其他安排','restrictions',s.restrictions||'',{area:true})+'<div class="section-label">仓位约束</div><div id="limit-list">'+(s.limits||[]).map(limitBlock).join('')+'</div>'+
 button('＋ 添加限制','add-limit')+'<label class="check-label"><input type="checkbox" name="preferencesConfirmed" '+(s.preferencesConfirmed?'checked':'')+'>我已结合当前持仓金额核对以上偏好</label>',
 async f=>{
  const limits=$$('[data-limit]').map(el=>{const n=el.dataset.limit,scope=f[n+'.scope'];return {scope,key:scope==='position'?f[n+'.position']:scope==='index'?f[n+'.index']:f[n+'.strategy'],maxPercent:Number(f[n+'.maxPercent']),members:[...el.querySelectorAll('[data-member]:checked')].map(x=>x.value)};});
  const selected=state.positions.find(p=>p.id===f['scenario-position']),value=selected?selected.marketValue:state.valuationComplete?state.total:null;
  await api('/settings',{goals:f.goals,horizon:f.horizon,valuationMaxAgeDays:Number(f.valuationMaxAgeDays),budget:f.budget,resetBudget:f.resetBudget==='on',riskTolerance:f.riskTolerance,restrictions:f.restrictions,preferencesConfirmed:f.preferencesConfirmed==='on',limits,
   scenario:{positionId:selected?.id||null,percent:Number(f['scenario-percent']),value,response:f['scenario-response'],at:new Date().toISOString()},
   baseline:{total:state.total,at:new Date().toISOString()}});
  close();await load();toast('投资偏好与限制已保存');
 },{wide:true});
 updateScenario();$$('[data-limit]').forEach(updateLimit);
}
function updateScenario(){const out=$('#risk-scenario');if(!out)return;const chosen=$('[name="scenario-position"]').value,p=state.positions.find(p=>p.id===chosen),value=p?p.marketValue:state.valuationComplete?state.total:null,percent=Number($('[name="scenario-percent"]').value);out.textContent=value==null?'该范围市值不完整，先核对数据后再确认金额情景。':percent<0||percent>100?'请输入0至100之间的下跌比例。':'以当前记录为基准，假设下跌 '+percent+'%，对应变化 −¥ '+money(Math.round(value*percent/100))+'，变化后约 ¥ '+money(Math.round(value*(1-percent/100)))+'。这只是情景演示。';}
function limitBlock(l={},i){const n='limit'+i;return '<div class="rule-block" data-limit="'+n+'"><div class="actions">'+button('移除此限制','remove-limit')+'</div><div class="field-grid">'+
 select('限制范围',n+'.scope',[['position','单只持仓'],['index','同指数合计'],['strategy','自定义策略组']],l.scope||'index')+
 '<div data-limit-part="position">'+select('选择持仓',n+'.position',state.positions.map(p=>[p.id,p.name+' · '+p.code]),l.scope==='position'?l.key:'')+'</div>'+
 '<div data-limit-part="index">'+field('指数代码',n+'.index',l.scope==='index'?l.key:'',{placeholder:'例如 000922，以核实后的指数映射归并'})+'</div>'+
 '<div data-limit-part="strategy">'+field('策略组名称',n+'.strategy',l.scope==='strategy'?l.key:'')+'</div>'+
 field('仓位上限（%）',n+'.maxPercent',l.maxPercent??'',{type:'number',step:'0.1',required:true})+'</div>'+
 '<div data-limit-part="strategy"><p>勾选属于这个策略组的持仓</p>'+state.positions.map(p=>'<label class="check-label"><input type="checkbox" data-member value="'+esc(p.id)+'" '+((l.members||[]).includes(p.id)?'checked':'')+'>'+esc(p.name)+' · '+esc(p.code)+'</label>').join('')+'</div></div>';}
function updateLimit(el){const scope=el.querySelector('select').value;el.querySelectorAll('[data-limit-part]').forEach(x=>x.hidden=x.dataset.limitPart!==scope);}
document.addEventListener('toggle',e=>{if(e.target.matches?.('[data-take-profit-details]'))takeProfitDisclosure[mode]=e.target.open;},true);
document.addEventListener('input',e=>{if(e.target.name?.startsWith('scenario-'))updateScenario();});
document.addEventListener('change',e=>{if(e.target.name?.startsWith('scenario-'))updateScenario();const el=e.target.closest('[data-limit]');if(el)updateLimit(el);});
async function extract(kind,existingSourceIds=[]){let sourceIds=[...existingSourceIds];modal(kind==='extract_screen'?'图片或文字 → 筛选要求':'上传截图，提取待核对记录','<label class="upload-zone"><strong>＋ 选择图片，支持一次上传多张</strong><small>PNG / JPEG / WebP，每张不超过8MB</small><input type="file" id="upload-input" accept="image/png,image/jpeg,image/webp" multiple></label><div id="uploaded-sources" class="source-list">'+sourceIds.map(id=>'<span class="source-tag">✓ '+esc(sources.find(s=>s.id===id)?.name||'原始截图')+'</span>').join('')+'</div>'+field('补充说明','text','',{area:true,placeholder:kind==='extract_screen'?'例如：长期积累资产，跟踪中证红利，优先支付宝可购买。':'可说明截图日期、账户或需要注意的字段。'})+'<div class="notice">点击开始后使用你的ChatGPT订阅识别。识别结果只形成待核对内容，不会自动入账或让规则生效。</div>',async f=>{if(!sourceIds.length&&!f.text.trim())throw new Error('请上传图片或填写说明');await api('/jobs',{kind,text:f.text,sourceIds});close();await load();navigate('analysis');toast('任务已开始，可在分析页查看');},{submit:'开始整理'});$('#upload-input').onchange=async e=>{const files=[...e.target.files];$('#dialog-submit').disabled=true;try{for(const file of files){const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=reject;reader.readAsDataURL(file);});const s=await api('/upload',{name:file.name,mime:file.type,data});sourceIds.push(s.id);$('#uploaded-sources').insertAdjacentHTML('beforeend','<span class="source-tag">✓ '+esc(s.name)+'</span>');}toast('图片已保存在本机');}catch(err){$('#dialog-error').textContent=err.message;}finally{$('#dialog-submit').disabled=false;}};}
function jobResult(job){if(!job)return;
 if(job.kind==='research'&&job.decision){showDecisionModal(job);return;}
 if(job.kind==='research'&&job.status!=='completed'){modal('研究进度',verificationHTML(job)+(job.decision?.report?researchAdviceHTML(job):'')+(job.error?'<p>'+esc(jobError(job.error))+'</p>':'')+(!['running','queued'].includes(job.status)?button('继续研究','job-retry',job.id,'primary'):'<p>'+esc(job.stage||'正在核验…')+'</p>'),null,{wide:true});return;}
if(job.kind==='assistant'){navigate('assistant');return;}let body='<p class="disclosure">'+dt(job.created)+' · '+esc(job.result?.model||'')+'</p>';body+='<div class="source-list">'+(job.input.sourceIds||[]).map(sourceId=>{const src=sources.find(s=>s.id===sourceId);return '<a href="/api/source/'+encodeURIComponent(sourceId)+'?workspace='+mode+'" target="_blank" rel="noopener" class="source-tag">'+esc(src?.name||'原始图片')+' ↗</a>';}).join('')+'</div>';body+=verificationHTML(job);if(job.error)body+='<div class="notice error">'+esc(jobError(job.error))+'</div>';if(job.structured){body+=(job.structured.enrichedRows?'<div class="notice green">公开产品资料已自动匹配。下方截图提取说明保留原始识别情况，补全结果见表格；简称匹配仍请核对。</div>':'');body+='<p>'+esc(job.structured.summary)+'</p>'+(job.structured.questions.length?'<div class="notice">'+(job.kind==='research'?'需要你补充':'待核对')+'：<br>'+job.structured.questions.map(esc).join('<br>')+'</div>':'')+renderExtraction(job)+(job.kind!=='research'||(job.input.positionId&&Object.keys(job.structured.parsed.metrics||{}).length)?button('使用结果并核对','use-job',job.id,'primary'):'')+(job.kind==='extract_positions'?button('补充详情截图','job-add-details',job.id):'');}else body+='<div class="report">'+safeReport(job.result?.text||job.progress||'等待任务输出')+'</div>';body+='<div class="actions">'+(job.kind!=='research'||researchReady(job)?button('导出报告','job-export',job.id):'')+(!['running','queued'].includes(job.status)?button('删除记录','job-delete',job.id):'')+'</div>';modal('分析结果',body,null,{wide:true});}

function renderExtraction(job){
 const p=job.kind==='extract_positions'?(job.structured.enrichedRows||job.structured.parsed):job.structured.parsed;let body='';
 if(job.kind==='research')return researchAdviceHTML(job)+(Object.keys(p.metrics||{}).length?'<h3>可用于纪律检查的数据</h3>'+table(['指标','值 / 日期','来源','状态'],Object.entries(p.metrics).map(([k,m])=>[esc(metricNames[k]||k),esc(m.value??'未知')+' · '+esc(m.asOf||'未知'),esc(m.source||'未知'),badge('待核对','warn')]))+'<p class="disclosure">核对后会产生新的纪律检查记录；本次研究快照保持原样。</p>':'')+(p.candidateRules?.length?button('查看规则修改候选','job-rule-candidate',job.id):'')+button('补充新的研究问题','job-rerun',job.id);

 if(job.kind==='extract_screen')body='<div class="notice green">'+esc(p.goal)+'</div><div class="report">'+esc(p.rawText)+'</div>'+table(['整理的条件','比较要求','类型'],p.criteria.map(c=>[esc(c.label||c.metric),esc(c.op)+' '+esc(c.value),c.hard?'必须满足':'偏好']))+(p.unresolved?.length?'<h3>集中待核对事项</h3><ul>'+p.unresolved.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>':'');
 else if(job.kind==='extract_positions')body=p.map(r=>'<h3>'+esc(r.name||r.code||'持仓')+'</h3>'+holdingEvidenceHTML(r)).join('')+table(['产品','代码','类型','已确认数据日期'],p.map(r=>[esc(r.name||'待核对'),esc(r.code||'待核对'),esc({fund:'场外基金',etf:'境内ETF',stock:'A股'}[r.type]||'待核对'),esc(r.asOf||'待核对')]));
 else if(Array.isArray(p))body=table(job.kind==='extract_trades'?['订单','方向','日期','金额（元）','状态']:['产品','代码','类型','日期'],p.map(r=>job.kind==='extract_trades'?[esc(r.orderRef||'待核对'),esc({buy:'买入',sell:'卖出',dividend:'分红',reinvest:'红利再投'}[r.type]||'待核对'),esc(r.date||'待核对'),esc(r.amount??'待核对'),tag(r.status)]:[esc(r.name||'待核对'),esc(r.code||'待核对'),esc({fund:'场外基金',etf:'境内ETF',stock:'A股'}[r.type]||'待核对'),esc(r.asOf||'待核对')]));
 return body+'<details><summary>查看原始提取字段</summary><pre class="json-preview">'+esc(JSON.stringify(p,null,2))+'</pre></details>';
}

function metricsForm(initial={},positionId=null,sourceJobId=null){if(!state.positions.length){toast('请先建立持仓');return;}modal('录入已核实的指标或事件',select('持仓','positionId',state.positions.map(p=>[p.id,p.name]),positionId||'')+metricList()+'<div class="notice">例如risk_event=true仅用于你已经核实且符合规则证据标准的事件。不确定的数据保留未核实状态。</div><div id="product-metrics">'+(Object.keys(initial).length?Object.entries(initial).map(([key,m],i)=>productMetric(key,{...m,kind:'unverified'},i)).join(''):productMetric('',{},0))+'</div>'+button('＋ 添加指标','add-product-metric'),async f=>{const values={};for(const el of $$('[data-product-metric]')){const n=el.dataset.productMetric;values[f[n+'.metric']]={value:f[n+'.value']===''?null:f[n+'.value'],asOf:f[n+'.asOf'],source:f[n+'.source'],sourceUrl:f[n+'.sourceUrl'],definition:f[n+'.definition']||'',amount:f[n+'.amount']===''?null:Number(f[n+'.amount']),kind:f[n+'.kind']==='estimate'?'estimate':f[n+'.verified']==='on'?'verified':'unverified'};}await api('/metrics',{positionId:f.positionId,values,sourceJobId});const report=await api('/check',{positionId:f.positionId});await load();modal('按核对后的数据重算纪律',renderReport(report),null,{wide:true});toast('证据已保存，并重新检查现行纪律');},{wide:true});}
async function action(name,arg,el){
 switch(name){
  case 'nav':if($('#dialog').open)close();navigate(arg);break;
  case 'holding-delete':await deleteRecord('position',arg);break;
  case 'job-select':{const selected=historySelection();if(el.checked){if(selected.size>=500){el.checked=false;throw new Error('每批最多选择500条');}selected.add(arg);}else selected.delete(arg);updateHistorySelection();break;}
  case 'jobs-select-all':{const selected=historySelection();selected.clear();state.jobs.filter(canSelectHistoryJob).slice(0,500).forEach(j=>selected.add(j.id));updateHistorySelection();break;}
  case 'jobs-select-none':historySelection().clear();updateHistorySelection();break;
  case 'jobs-delete-selected':await deleteSelectedJobs();break;
  case 'job-delete':await deleteRecord('job',arg);break;
  case 'record-restore':await api('/records/restore',{id:arg});close();await load();toast('记录已恢复');break;
  case 'holding-apply-common':{const d=$('[name="batchAsOf"]').value,a=$('[name="batchAccount"]').value;if(!d&&!a){toast('填写日期或账户后再应用');break;}for(const input of $$('#dialog-body input')){if(d&&/^r\d+\.asOf$/.test(input.name))input.value=d;if(a&&/^r\d+\.account$/.test(input.name))input.value=a;}$('#dialog-error').textContent='';toast('已应用到本批持仓');break;}
  case 'assistant-open':navigate('assistant');break;
  case 'assistant-send':await sendAssistant();break;
  case 'assistant-suggest':if(view!=='assistant')navigate('assistant');assistantDraft=arg;$('#assistant-input').value=arg;$('#assistant-input').focus();break;
  case 'assistant-action':{const [jobId,index]=arg.split(':'),j=state.jobs.find(j=>j.id===jobId),a=j?.structured?.parsed?.actions?.[Number(index)];if(!a)throw new Error('对话操作不存在');
   if(isAssistantAnalysis(a)){const started=await api('/assistant/actions',{jobId,index:Number(index)});await load(false);refreshAssistant();toast(started.reused?'已显示这次分析任务':'分析已启动，结果会显示在当前对话中');break;}
   if(a.kind==='open_discipline_settings')disciplinePolicyForm();
   if(a.kind==='navigate')navigate(a.page);
   if(a.kind==='upload_holdings')await extract('extract_positions');
   if(a.kind==='continue_import')await action('use-job',a.jobId,el);
   if(a.kind==='plan_draft')planForm(a.jobId||null,a.patch);
   if(a.kind==='settings_draft')settingsForm(a.patch);
   if(a.kind==='rule_draft'){if(!state.positions.some(p=>p.id===a.positionId))throw new Error('该持仓已不存在，请重新讨论');const previous=state.rules.filter(r=>r.positionId===a.positionId).at(-1);ruleForm(a.positionId,{reason:a.patch.reason,rules:[...(previous?.rules||[]),...a.patch.rules],sourceJobId:j.id});}
   break;}
  case 'holding-import-unmatched':{if(pendingHoldingImport)continueHoldingImport(pendingHoldingImport.rows,pendingHoldingImport.sourceIds);break;}
  case 'holding-new':holdingForm();break;
  case 'mode-demo':await switchMode('demo');break;
  case 'holding-source':{const p=state.positions.find(p=>p.id===arg);modal('持仓起点来源','<p>'+esc(p.source)+'</p><p>起点日期：'+esc(p.asOf)+'</p>'+table(['口径','金额（元）'],[['起点市值',money(p.value)],['核对的剩余成本',money(p.cost)],['平台展示的持有收益（起点日）',money(p.platformProfit)],['工具当前持有浮盈',money(p.unrealized)]])+'<p class="disclosure">平台收益保留截图口径；日期或成本口径不同不能直接相减对账，未知成本不会反推。</p>'+(p.sourceIds||[]).map(sourceId=>'<a class="button secondary" href="/api/source/'+encodeURIComponent(sourceId)+'?workspace='+mode+'" target="_blank" rel="noopener">查看原始图片 ↗</a>').join(''));break;}
  case 'trade-source':{const t=state.trades.find(t=>t.id===arg);modal('交易依据与当时纪律',table(['项目','记录'],[['订单',esc(t.orderRef)+(t.fillRef?' / '+esc(t.fillRef):'')],['申请/交易日期',esc(t.date)],['确认日期',esc(t.confirmationDate||'未确认')],['不含费金额 / 费用',money(t.amount)+' / '+money(t.fee)],['净支出或收回',money(t.netAmount)],['当时规则版本',esc(state.rules.find(r=>r.id===t.ruleVersion)?.version||'尚无可关联版本')],['操作理由',esc(t.reason||'未记录')],['纪律关联',t.deviation?'已记录执行偏差':t.taskId?'已关联建议':'未关联建议，未推定符合纪律']])+(t.sourceIds?.length?t.sourceIds:t.sourceId?[t.sourceId]:[]).map((sourceId,i)=>'<a class="button secondary" href="/api/source/'+encodeURIComponent(sourceId)+'?workspace='+mode+'" target="_blank" rel="noopener">查看原始凭证 '+(i+1)+' ↗</a>').join(''));break;}
  case 'trade-new':tradeForm(arg);break;
  case 'holding-correct':{const p=state.positions.find(p=>p.id===arg);holdingForm([{...p,shares:String(p.shares/1e6),value:String(p.value/100),cost:p.cost==null?'':String(p.cost/100),platformProfit:p.platformProfit==null?'':String(p.platformProfit/100)}],p.sourceIds||[],{correctionId:p.id});break;}
  case 'trade-correct':{const t=state.trades.find(t=>t.id===arg);tradeForm(t.positionId,{...t,amount:String(t.amount/100),fee:String(t.fee/100),shares:String(t.shares/1e6)},[],{correctionId:t.id});break;}
  case 'trade-confirm':{const t=state.trades.find(t=>t.id===arg);tradeForm(t.positionId,{...t,status:'confirmed',amount:String(t.amount/100),fee:String(t.fee/100),shares:String(t.shares/1e6)});break;}
  case 'extracted-trade':{const p=window.pendingTradeRows;tradeForm(p.rows[Number(arg)].positionId,p.rows[Number(arg)],p.sourceIds);break;}
  case 'extract':await extract(arg);break;
  case 'plan-rule':{const [planId,index]=arg.split(':'),p=(state.plans||[]).find(p=>p.id===planId),line=p?.lines[Number(index)];if(!line?.positionId||!state.positions.some(p=>p.id===line.positionId))throw new Error('该标的尚无对应持仓；可继续编辑计划草案');const previous=state.rules.filter(r=>r.positionId===line.positionId).at(-1),coverage={...previous?.coverage};for(const [key,reason] of [['holding',[line.amount==null?'':'每月计划 '+line.amount/100+' 元',line.pauseConditions&&'暂停：'+line.pauseConditions,line.resumeConditions&&'恢复：'+line.resumeConditions].filter(Boolean).join('；')],['buy',line.entryConditions],['risk_exit',line.exitConditions]])if(reason)coverage[key]={status:'pending',reason};ruleForm(line.positionId,{reason:p.reason||previous?.reason||'',rules:previous?.rules||[],coverage,sourceJobId:p.sourceJobId});break;}
  case 'discipline-check':await beginDisciplineCheck();break;
  case 'take-profit-trade':{const t=state.discipline?.takeProfit?.find(x=>x.cycle?.id===arg);if(t)tradeForm(t.positionId,{type:'sell',takeProfitCycleId:arg});break;}
  case 'take-profit-close':takeProfitClose(arg);break;
  case 'discipline-policy':disciplinePolicyForm();break;
  case 'discipline-confirm':disciplineConfirmLedger(arg);break;
  case 'discipline-latest':{const j=state.jobs.filter(j=>j.disciplineReview).at(-1);if(j){navigate('assistant');const turn=$$('[data-turn-id]').find(el=>el.dataset.turnId===j.id);turn?.scrollIntoView({behavior:'smooth',block:'start'});}break;}
  case 'plan-guide':{try{const started=await api('/planning/guide',{sourceJobId:arg||null});if($('#dialog').open)close();await load(false);navigate('assistant');focusLatestAssistant();toast(started.reused?'已回到这次计划讨论，可直接继续回答':'GPT 正在结合已有资料带你制定计划');}finally{if(el)el.disabled=false;}break;}
  case 'verification-start':await startVerification(arg?[arg]:null);break;
  case 'verification-cancel':await api('/verification/cancel',{id:arg});await load();toast('已请求停止，已完成结果保留');break;
  case 'verification-continue':{const keys=verificationContinuationKeys(state.verification?.latest);if(keys!==null&&!keys.length){toast('公开核验已完成；账户项请按详情中的适用时点核对');break;}await startVerification(keys);break;}
  case 'verification-detail':verificationDetail(arg);break;
  case 'verification-input':verificationInputForm(arg);break;
  case 'verification-numeric':verificationNumericForm(arg);break;
  case 'verification-open-holdings':close();navigate('holdings');break;
  case 'candidate-review':await candidateReviewForm(arg);break;
  case 'plan-line-details':planLineDetails(arg);break;
  case 'plan-edit':planForm(arg||null);break;
  case 'plan-line-add':$('#plan-lines').insertAdjacentHTML('beforeend',planLineHTML({},planLineSerial++));break;
  case 'plan-line-remove':el.closest('[data-plan-line]').remove();break;
  case 'rule-new':ruleForm(arg);break;
  case 'add-rule':$('#rule-list').insertAdjacentHTML('beforeend',ruleBlock({},Date.now()));break;
  case 'remove-rule':el.closest('[data-rule]').remove();break;
  case 'add-condition':{const parent=$$('[data-rule]').find(x=>x.dataset.rule===arg);parent.querySelector('.condition-list').insertAdjacentHTML('beforeend',conditionEditor(arg+'c'+Date.now()));break;}
  case 'remove-condition':{const criterion=el.closest('[data-criterion]');if(criterion){criterion.remove();break;}const row=el.closest('[data-condition]');if(row.nextElementSibling?.classList.contains('field-help'))row.nextElementSibling.remove();row.remove();break;}
  case 'rule-history':{const rs=state.rules.filter(r=>r.positionId===arg).reverse();modal('规则版本历史',rs.length?rs.map(r=>'<div class="rule-block"><h3>v'+r.version+' '+tag(r.status)+'</h3><p>'+esc(r.reason)+'</p><p class="disclosure">'+dt(r.effectiveAt||r.created)+'</p>'+r.rules.map(x=>'<div class="chip">'+esc(x.name)+' · '+esc(x.conditions.map(c=>(metricNames[c.metric]||c.metric)+' '+c.op+' '+c.value).join(x.mode==='all'?' 且 ':' 或 '))+'</div>').join('')+'</div>').join(''):empty('暂无规则版本','保存草案后，版本历史会显示在这里。'),null,{wide:true});break;}
  case 'check':{const r=await api('/check',{positionId:arg});await load();modal('现行纪律检查',renderReport(r),null,{wide:true});break;}
  case 'report':{modal('历史纪律检查',renderReport(state.reports.find(r=>r.id===arg)),null,{wide:true});break;}
  case 'task':{const t=state.tasks.find(t=>t.id===arg);modal('待处理事项','<h3>'+esc(t.name)+' '+tag(t.status)+'</h3><p>原计划：'+(t.unit==='shares'?num(t.target/1e6)+'份':'¥ '+money(t.target))+'</p><p>已确认执行：'+(t.unit==='shares'?num(t.executed/1e6)+'份':'¥ '+money(t.executed))+'</p><div class="notice">'+esc(t.blocked.length?t.blocked.join('；'):'请在原交易平台自行操作，实际成交后记录凭证。')+'</div>'+button('记录实际操作','task-trade',t.id,'primary'),null);break;}
  case 'task-trade':{const t=state.tasks.find(t=>t.id===arg);tradeForm(t.positionId,{taskId:t.id,type:t.unit==='shares'?'sell':'buy'});break;}
  case 'metrics-edit':metricsForm();break;
  case 'job-rule-candidate':{const j=state.jobs.find(j=>j.id===arg);if(!j.input.positionId){toast('请先关联持仓');break;}ruleForm(j.input.positionId,{rules:j.structured.parsed.candidateRules||[],sourceJobId:j.id});break;}
  case 'quote-edit':{const p=state.positions.find(p=>p.id===arg);modal('核实正式净值 / 收盘价','<p>'+esc(p.name)+'</p>'+field('正式单位净值 / 收盘价（元）','nav','',{required:true})+field('数据日期','asOf',date(),{type:'date',required:true})+field('来源 / 公告链接','source','',{required:true})+'<label class="check-label"><input type="checkbox" name="confirmed" required>我已核实这是正式公布的数据</label>',async f=>{await api('/quote',{positionId:arg,...f,confirmed:f.confirmed==='on'});close();await load();toast('正式报价已保存');});break;}
  case 'refresh-quotes':await refreshPortfolio();break;
  case 'screen-template':screenForm({name:'中证红利 · 长期积累',goal:'长期积累资产，关注总回报；新手投资者',rawText:'示例筛选条件。优先支付宝可购买，估值与股息率另作买入时机判断。',criteria:[{label:'跟踪中证红利指数',metric:'index_id',op:'eq',value:'000922',hard:true,maxAgeDays:null},{label:'支付宝可购买',metric:'channel_alipay',op:'eq',value:'true',hard:false,maxAgeDays:null}],unresolved:['请确认各项数据有效期','PE/PB百分位的统计窗口与条件组合尚待配置','目标仓位由用户另行确认']});break;
  case 'screen-new':screenForm();break;
  case 'add-timing':$('#timing-list').insertAdjacentHTML('beforeend',conditionEditor('timing'+Date.now()));break;
  case 'screen-edit':screenForm(state.screens.find(s=>s.id===arg));break;
  case 'add-criterion':$('#criteria-list').insertAdjacentHTML('beforeend',criterionBlock({},Date.now()));break;
  case 'product-new':productForm();break;
  case 'product-edit':productForm(products.find(p=>p.id===arg));break;
  case 'add-product-metric':$('#product-metrics').insertAdjacentHTML('beforeend',productMetric('',{},Date.now()));break;
  case 'catalog-search':{const q=$('#catalog-query').value.trim();if(!q){toast('请输入产品名称或代码');break;}catalogResults=await api('/catalog?q='+encodeURIComponent(q));$('#catalog-results').innerHTML=catalogHTML();break;}
  case 'catalog-add':productForm(catalogResults.products.find(p=>p.id===arg));break;
  case 'screen-run':screenResult=await api('/screen/run',{id:arg});render();toast('候选比较已完成');break;
  case 'screen-research':{const s=state.screens.find(s=>s.id===arg);if(s.status!=='confirmed'){toast('请先确认筛选准则');break;}await api('/jobs',{kind:'screen_research',screenId:arg,text:'按已确认准则寻找候选，核对来源，未知如实保留。'});await load();navigate('analysis');break;}
  case 'candidate-holding':{const p=products.find(p=>p.id===arg);holdingForm([{code:p.code,name:p.name,type:p.type,indexId:p.metrics?.index_id?.value||'',indexVerified:['official','verified'].includes(p.metrics?.index_id?.kind),source:'筛选候选：'+p.name,sourceScreenId:screenResult?.screenId||null}]);break;}
  case 'research-start':{await api('/jobs',{kind:'research',positionId:$('[name="analysis-position"]').value||null,text:$('[name="analysis-text"]').value});await load();toast('订阅研究已开始');break;}
  case 'ai-status':{toast('正在检查官方订阅连接…');const a=await api('/ai/status',{});await load();if(a.connected)toast('已识别ChatGPT订阅登录');else modal('订阅连接状态','<div class="notice">'+esc(a.message||'未识别ChatGPT登录，请先在本机Codex登录。')+'</div>');break;}
  case 'assistant-recovery':{const j=state.jobs.find(j=>j.id===arg);if(!j||j.kind!=='assistant')throw new Error('回答不存在');navigate('assistant');const turn=$$('[data-turn-id]').find(el=>el.dataset.turnId===arg);turn?.scrollIntoView({behavior:'smooth',block:'start'});break;}
  case 'job-retry':{const j=state.jobs.find(j=>j.id===arg);if(!j)throw new Error('任务不存在');if(researchReady(j)||j.status==='research_limited'){jobResult(j);return;}const result=await api('/jobs',{...j.input,kind:j.kind,forceNew:true,...(j.kind==='research'?{resumeJobId:j.id}:{})});if($('#dialog').open)close();await load();toast(result.reused?'已打开已有任务':'已重新启动任务，请稍候');break;}
  case 'job-rerun':{const j=state.jobs.find(j=>j.id===arg);if(j?.kind!=='research')throw new Error('研究任务不存在');modal('补充新的研究问题','<p>已有研究结论会保留。请写明这次新增的问题、资料链接或希望比较的方案；平台会围绕补充内容研究。</p>'+field('本次新增问题','followUp','',{area:true,required:true}),async f=>{const text=f.followUp.trim();if(!text)throw new Error('请填写本次新增问题');await api('/jobs',{kind:'research',text,evidenceFromJobId:j.id,followUp:true,positionId:j.input.positionId,assistantAction:j.input.assistantAction,forceNew:true});close();await load();toast('已启动补充研究，原报告仍保留');},{submit:'开始补充研究'});break;}
  case 'job-add-details':{const j=state.jobs.find(j=>j.id===arg);await extract('extract_positions',j.input.sourceIds);break;}
  case 'job-cancel':await api('/jobs/cancel',{id:arg});await load();toast('任务已取消');break;
  case 'job-result':jobResult(state.jobs.find(j=>j.id===arg));break;
  case 'use-job':{const j=state.jobs.find(j=>j.id===arg),p=j.structured.parsed;if(j.kind==='research'){if(!j.input.positionId){toast('未持有产品的研究不写入持仓指标');break;}if(!Object.keys(p.metrics||{}).length){toast('本次没有可供核对的指标数据');break;}metricsForm(p.metrics,j.input.positionId,j.id);}if(j.kind==='extract_positions'){let rows=j.structured.enrichedRows;if(!rows){toast('正在自动匹配公开产品资料…');const enriched=await api('/jobs/enrich-holdings',{id:j.id});j.structured=enriched.structured;rows=j.structured.enrichedRows;}continueHoldingImport(rows||p,j.input.sourceIds);}if(j.kind==='extract_trades')previewTrades(p,j.input.sourceIds);if(j.kind==='extract_screen')screenForm({...p,criteria:(p.criteria||[]).map(c=>({...c,origin:c.origin||c.source||'',source:c.origin?c.source||'':''})),sourceIds:j.input.sourceIds});if(j.kind==='screen_research'){window.researchedProducts=p;modal('核对AI研究候选','<div class="notice">候选数据尚未核实。逐个检查来源后再加入比较，不自动列为合格。</div>'+p.map((x,i)=>'<div class="list-choice">'+asset(x)+'<div class="actions">'+button('核对候选','researched-product',String(i))+'</div></div>').join(''),null,{wide:true});}break;}
  case 'researched-product':productForm(window.researchedProducts[Number(arg)]);break;
  case 'job-export':{const j=state.jobs.find(j=>j.id===arg);if(j.kind==='research'&&!researchReady(j)){toast('最终研究建议尚未完成，阶段观点可在页面阅读');break;}downloadText('研究报告-'+j.id+'.md','# '+(j.kind==='review'?'投资复盘':'研究记录')+'\n\n时间：'+j.created+'\n\n'+researchReportText(j)+(j.verification?'\n\n## 可追溯核验记录\n\n'+JSON.stringify({requirements:j.verification.requirements,audit:j.verification.rounds?.at(-1)?.audit,evidence:j.verification.evidence},null,2):'')+(j.decision?'':'\n\n## 本次输入与快照\n\n'+JSON.stringify({input:j.input,snapshot:j.snapshot},null,2)));break;}
  case 'reviews-export':downloadText('投资复盘-'+date()+'.md',state.reviews.map(r=>'# '+r.title+'\n\n'+r.created+' · '+(r.reasonTiming==='pre'?'事前记录':'事后回忆')+'\n\n'+r.content).join('\n\n---\n\n'));break;
  case 'review-research':await api('/jobs',{kind:'review',text:'根据已记录的成交、理由与纪律检查做本周复盘，明确未覆盖的部分。'});await load();navigate('analysis');break;
  case 'review-new':modal('记录一次复盘',field('标题','title','',{required:true})+select('关联已确认成交','tradeId',[['','本次为观察 / 不关联'],...state.trades.filter(t=>t.status==='confirmed').map(t=>[t.id,t.date+' · '+t.orderRef])])+select('记录时点','reasonTiming',[['post','事后回忆'],['pre','事前记录']])+field('事实、判断与下一次行动','content','',{area:true,required:true,placeholder:'发生了什么？与预期有什么不同？哪些只是推测？下一次如何行动？'}),async f=>{await api('/reviews',f);close();await load();toast('复盘已保存');});break;
  case 'settings-edit':settingsForm();break;
  case 'add-limit':$('#limit-list').insertAdjacentHTML('beforeend',limitBlock({},Date.now()));$$('[data-limit]').forEach(updateLimit);break;
  case 'remove-limit':el.closest('[data-limit]').remove();break;
  case 'backup-create':{const b=await api('/backups',{});toast('完整备份已创建');const a=document.createElement('a');a.href=b.url;a.download=b.filename;a.click();break;}
  case 'audit':{const events=await api('/audit');modal('更正与版本记录',events.map(e=>'<details class="rule-block"><summary>'+dt(e.at)+' · '+esc(e.kind)+'</summary><pre class="json-preview">'+esc(JSON.stringify(e.data,null,2))+'</pre></details>').join('')||empty('暂无记录','确认入账、规则生效与更正会留下可追溯记录。'),null,{wide:true});break;}
  case 'backup-list':{const files=await api('/backups');modal('本机备份',files.length?files.reverse().map(n=>'<div class="list-choice"><span>'+esc(n)+'</span><div class="actions"><a class="button secondary small" href="/api/backup/'+encodeURIComponent(n)+'" download>下载</a></div></div>').join(''):empty('暂无备份','可先创建一份完整备份。'),null,{wide:true});break;}
  case 'backup-restore':{modal('从完整备份恢复','<div class="notice">恢复会替换当前'+(mode==='demo'?'演示':'正式')+'账本。系统先验证文件并展示预览，确认前不会替换数据。</div><input class="input" id="restore-file" type="file" accept=".gz,.iwb.gz">',async()=>{const file=$('#restore-file').files[0];if(!file)throw new Error('请选择备份文件');const data=await new Promise((resolve,reject)=>{const rd=new FileReader();rd.onload=()=>resolve(String(rd.result).split(',')[1]);rd.onerror=reject;rd.readAsDataURL(file);});const r=await api('/restore/preview',{data});modal('确认恢复预览','<p>备份时间：'+dt(r.exported)+'</p><p>'+r.records+'条记录，'+r.images+'张原图。</p><div class="notice">恢复前会自动备份当前账本。请确认这是你想恢复的文件。</div>',async()=>{await api('/restore/confirm',{id:r.id,confirmed:true});close();await load();toast('备份已恢复，原账本已另行备份');},{submit:'确认恢复'});},{submit:'验证并预览'});break;}
  case 'legacy-list':{const r=await api('/legacy/catalog');modal('Tradingagents · 原工具能力','<p class="disclosure">'+(r.live?'已连接原服务，目录来自实际注册接口。':'原服务未连接，当前显示代码目录，可先启动原工具服务。')+' 原固定规则结果仅供对照，不替代新账本现行纪律。研究使用订阅；账本更新进入统一持仓页。</p>'+ (r.tools||[]).map(t=>'<details class="rule-block"><summary>'+esc(t.label||t.name)+'</summary><p class="disclosure">'+esc(t.description||'原有工具')+'</p>'+(t.mode==='call'?button(t.writes?'打开操作表单':'读取 / 计算','legacy-call',t.name):t.mode==='research'?button('打开订阅研究','nav','analysis'):t.mode==='holdings'?button('打开持仓与流水','nav','holdings'):badge('尚不可用','warn'))+'</details>').join('')+(r.error?'<div class="notice">'+esc(r.error)+'</div>':''),null,{wide:true});break;}
  case 'legacy-import':{const r=await api('/legacy/import',{});holdingForm(r.rows);toast(r.note);break;}
  case 'legacy-start':{const r=await api('/legacy/start',{});toast(r.message);break;}
  case 'legacy-call':{modal('原工具操作 · '+arg,field('工具参数（JSON）','arguments','{}',{area:true,json:true})+'<p class="disclosure">这是原工具的独立记录和口径。不会调用原付费研究引擎、不会修改新账本；策略保存/复核、原任务取消仅在你提交本表单后执行。返回结果和参数会归档到本机备份。</p>',async f=>{const r=await api('/legacy/call',{name:arg,arguments:JSON.parse(f.arguments)});modal('原工具返回结果','<pre class="json-preview">'+esc(JSON.stringify(r,null,2))+'</pre>',null,{wide:true});},{submit:'执行本次操作'});break;}
  case 'legacy-review':{modal('历史复盘','<p>旧工具已退役，请在当前项目对话查询历史复盘。</p>');break;}
  case 'shutdown':modal('退出本机工作台','<p>退出后行情刷新与规则检查停止。数据已保存在本机，下次双击启动即可继续。</p>',async()=>{await api('/shutdown',{});close();$('#main').innerHTML=empty('工作台已退出','数据保存在本机。需要继续时，请双击“启动工作台”。');$('#footer-status').textContent='服务已停止';},{submit:'退出服务'});break;
 }
}
function downloadText(filename,text){const url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
document.addEventListener('input',e=>{if(e.target.id==='assistant-input')assistantDraft=e.target.value;if(e.target.id==='review-search'){const q=e.target.value.trim().toLowerCase();$$('.review-card').forEach(el=>el.hidden=!el.textContent.toLowerCase().includes(q));}});
async function switchMode(next){assistantDraft='';assistantContext='overview';mode=next;localStorage.setItem('iwb-mode',mode);screenResult=null;catalogResults=null;if(mode==='demo')await api('/demo',{});await load();toast(mode==='demo'?'已打开独立演示账本':'已回到正式账本');}
document.addEventListener('click',async e=>{const closeEl=e.target.closest('[data-close]');if(closeEl){close();return;}const nav=e.target.closest('[data-view]');if(nav){navigate(nav.dataset.view);return;}const el=e.target.closest('[data-action]');if(!el)return;const previous=el.disabled;el.disabled=true;try{await action(el.dataset.action,el.dataset.id,el);}catch(err){if($('#dialog').open)$('#dialog-error').textContent=err.message;else toast(err.message);}finally{el.disabled=previous;if(el.id==='assistant-send'&&state?.jobs.some(j=>j.kind==='assistant'&&['running','queued'].includes(j.status)))el.disabled=true;}});
document.addEventListener('keydown',e=>{if(e.target.id==='assistant-input'&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!$('#assistant-send').disabled)sendAssistant();}});
$('#mode-toggle').onclick=()=>switchMode(mode==='demo'?'live':'demo').catch(e=>toast(e.message));
$('#refresh-state').onclick=()=>refreshPageData().catch(e=>toast(e.message));
window.addEventListener('hashchange',()=>{view=location.hash.slice(1)||'overview';if(!views.some(x=>x[0]===view))view='overview';render();});
$('#clock-label').textContent=new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long'}).format(new Date());
try{const bootstrap=await api('/bootstrap');token=bootstrap.token;if(mode==='demo')await api('/demo',{});view=location.hash.slice(1)||'overview';if(!views.some(x=>x[0]===view))view='overview';await load();const linkedJob=new URLSearchParams(location.search).get('job');if(linkedJob){const record=state.jobs.find(j=>j.id===linkedJob);if(record)jobResult(record);}}catch(e){$('#main').innerHTML=empty('暂时无法连接工作台',esc(e.message));}
setInterval(()=>pollWorkbench(),2500);
window.addEventListener('focus',()=>{lastStatePoll=0;pollWorkbench();});
