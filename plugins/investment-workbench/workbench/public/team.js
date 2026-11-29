import {observationSection,renderIndustries} from './research-view.js';
import {renderMarket,portfolioRoles} from './market-view.js';
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>n==null?'待核对':new Intl.NumberFormat('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}).format(n/100);
const pct=n=>n==null?'—':n.toFixed(2)+'%';
const signed=n=>n==null?'待核对':(n>0?'+':'')+money(n);
const tone=n=>n==null?'':n>0?'positive':n<0?'negative':'';
const date=n=>n?esc(String(n).length>10&&!Number.isNaN(Date.parse(n))?new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date(n)):String(n).slice(0,10)):'尚未更新';
let state=null;
const main=document.querySelector('#main');
function notices(history = false) {
 const reasons = {team_blocked:'任务执行受阻',auditor_failed:'故障诊断未完成',run_interrupted:'执行中断',service_interrupted:'服务重启时中断',progress_watchdog:'任务进度待核实'};
 const labels = {holding_check:'持仓检查',industry_watch:'行业观察',market_review:'行情研判'};
 const items = (state.recoveryNotices || []).filter(item => Boolean(item.laterCheckDate) === history);
 if (!items.length) return '';
 const rows = items.map(item => {
  const title = date(item.created) + ' ' + (labels[item.intent] || '投资任务');
  const causes = item.reasons.map(r => reasons[r] || '执行异常待核实').join('、');
  if (history) return '<p><b>'+title+'</b> · '+causes+'。旧任务的行业补证中断，'+date(item.laterCheckDate)+' 的查仓及行业报告已发布。</p>';
  const action = ['running','queued'].includes(item.status) ? '任务已在继续，可在对话中查看进度。' : '可在对话中查看原因并继续此任务。';
  return '<div class="notice" role="status"><b>'+title+'</b> · '+causes+'。'+action+'</div>';
 });
 return history ? '<details class="panel"><summary>以往任务中断记录（'+items.length+'）</summary>'+rows.join('')+'</details>' : rows.join('');
}
function conditionRows(gaps=[]){
 return gaps.map(g=>'<p class="action-condition"><b>'+esc(g.code)+' '+esc(g.deadline)+'</b> · '+esc(g.question)+' '+esc(g.consequence)+'</p>').join('');
}
function priceSection(){
 const brief=state.holdingBrief;
 if(!brief)return '<section class="price-brief"><h2>价格纪律待核实</h2><p>在对话中检查最新持仓，核对净值、流水和当前规则。</p></section>';
 const gaps=brief.actionGaps||[];
 const published=state.newsDashboard?.actionCheck?.actionGaps||[];
 const deadlines=conditionRows(gaps.filter(g=>!published.some(p=>p.code===g.code&&p.question===g.question&&p.deadline===g.deadline&&p.consequence===g.consequence)));
 return '<section class="price-brief"><div class="price-lead"><h2>'+esc(brief.headline)+'</h2><span class="subtle">净值 '+esc(brief.navDates.join('、'))+'</span></div>'+
  [...brief.actions,...brief.blockers].map(t=>'<p>'+esc(t)+'</p>').join('')+
  (brief.next?'<p><b>优先复核</b> '+esc(brief.next)+'</p>':'')+deadlines+'</section>';
}
function overview(){
 const ps=state.positions,dates=[...new Set(ps.map(p=>p.valueDate).filter(Boolean))].sort();
 const observationKnown=ps.length>0&&dates.length===1&&ps.every(p=>p.observation?.profit!=null);
 const observationProfit=observationKnown?ps.reduce((sum,p)=>sum+p.observation.profit,0):null;
 main.innerHTML=`${notices()}<div class="page-heading"><div><div class="eyebrow">MY INVESTMENTS</div><h1>投资概览</h1></div><span class="subtle">依据已确认持仓与正式净值 · ${date(dates.at(-1))}</span></div>
 ${priceSection()}${portfolioScanSection()}
 <section class="hero" aria-label="投资持仓总额"><div><div class="hero-label">投资持仓总额${state.valuationComplete?'':' · 仅可估值部分'}</div><div class="total"><small>¥ </small>${money(state.total)}</div><div class="hero-note">${ps.length} 只持仓${dates.length>1?' · 各产品净值日期不同':''} · 不含账外现金</div></div><div class="hero-right"><div><div class="metric-label">观测期盈亏</div><div class="metric-value">${signed(observationProfit)}</div><div class="hero-note">${dates.length>1?'净值日期不同，暂不汇总':'从已确认观测起点计算'}</div></div></div></section>
 <div class="section-head"><h2>当前持仓</h2><span class="subtle">金额：元 · 份额按已确认记录</span></div><section class="panel table-wrap">${ps.length?`<table><thead><tr><th>投资产品</th><th>持仓市值</th><th>持有份额</th><th>观测期盈亏</th><th>占比</th><th>单位净值 / 日期</th></tr></thead><tbody>${ps.map(p=>`<tr><td><div class="product-name">${esc(p.name)}</div><div class="code">${esc(p.code)} · ${esc(p.account)}</div></td><td>${money(p.marketValue)}</td><td>${(p.currentShares/1e6).toLocaleString('zh-CN',{maximumFractionDigits:6})}</td><td class="${tone(p.observation?.profit)}">${signed(p.observation?.profit)}<div class="cell-sub">${pct(p.observation?.returnPercent)}</div></td><td>${state.total&&p.marketValue!=null?pct(p.marketValue/state.total*100):'—'}</td><td>${p.quote?.kind==='official'&&p.quote.asOf===p.valueDate?esc(p.quote.nav):'观测起点'}<div class="cell-sub">${date(p.valueDate)}</div></td></tr>`).join('')}</tbody></table>`:'<p class="empty">尚无已确认持仓。在项目对话中提供起点截图，核对后即可建立记录。</p>'}</section>
 ${observationSection(state)}
 ${portfolioRoles(state)}
 ${monthlySection()}
 <div class="section-head"><h2>普通投资决策 <span class="pill neutral">${state.decisions.length}</span></h2><span class="subtle">仅展示已采纳事项，实际成交另行确认</span></div>${state.decisions.length?`<div class="cards">${state.decisions.map(decisionCard).join('')}</div>`:'<section class="panel"><p class="empty">当前没有已采纳的待执行决策。讨论中的建议会保留，采纳后才进入这里。</p></section>'}
 <div class="section-head"><h2>持仓与计划标的纪律</h2><span class="subtle">现有持仓及计划新增标的 · 以已确认约定为准</span></div><div class="cards">${ps.map(p=>disciplineCard(p,state.disciplines.find(d=>d.positionId===p.id))).join('')}${plannedDisciplineCards()}</div>${notices(true)}`;
}
function decisionCard(d){const p=state.positions.find(p=>p.id===d.positionId);const statuses={pending:'待执行',partial:'部分执行',submitted:'已提交待成交',awaiting_receipt:'已执行待凭证',deferred:'延期'};return `<article class="card"><div class="card-top"><h3>${esc(p?.name||d.instrument?.name||d.instrument?.code||d.positionId)}</h3><span class="pill ${d.reviewStatus==='needs_review'?'warn':''}">${d.reviewStatus==='needs_review'?'需复核':esc(statuses[d.status]||d.status)}</span></div><div class="decision-action">${esc({buy:'买入',sell:'卖出',hold:'持有',dividend:'现金分红',reinvest:'红利再投资'}[d.action])} ${d.unit==='shares'?(d.quantity/1e6).toLocaleString('zh-CN')+' 份':money(d.quantity)+' 元'}</div><p class="subtle">${esc(d.executionCondition)}</p><p class="subtle">依据：${esc(d.rationale)}</p><p class="subtle">关键不确定性：${esc(d.uncertainty)}</p>${d.executed?`<p class="subtle">剩余 ${d.unit==='shares'?(Math.max(0,d.quantity-d.executed)/1e6)+' 份':money(Math.max(0,d.quantity-d.executed))+' 元'}</p>`:''}<p class="subtle">下一验证：${esc(d.nodes?.[0]?.description||'待核对')}</p>${d.reviewStatus==='needs_review'?`<p class="notice">${esc(d.reviewReason)}</p>`:''}</article>`;}
function disciplineCard(p,d){return `<article class="card"><div class="card-top"><h3>${esc(p.name)}</h3><span class="pill neutral">${d?'已确认约定':'待核对'}</span></div><div class="code">${esc(p.code)}</div>${d?`<div class="discipline-line"><b>安排</b><p>${esc(d.holding)}</p></div><details class="discipline-conditions"><summary>买入、暂停、恢复与卖出条件</summary>${['buy','pause','resume','sell'].map((k,i)=>`<div class="discipline-line"><b>${['买入','暂停','恢复','卖出'][i]}</b><p>${esc(d[k])}</p></div>`).join('')}</details>`:'<p class="subtle">尚未迁入权威纪律卡，不能据此判定买入条件通过。</p>'}${d?.dividendMode?`<div class="discipline-line"><b>分红</b><p>${d.dividendMode==='reinvest'?'红利再投资；以平台实际确认份额入账':'现金分红'}</p></div>`:''}${d?.details?`<details><summary>约定口径与来源</summary><p>${esc(d.details)}</p></details>`:''}</article>`;}
function safeLink(url){try{const u=new URL(url);return ['https:','http:'].includes(u.protocol)?esc(u.href):null;}catch{return null;}}
function legacyNews(){const coverage=state.newsCoverage;main.innerHTML=`${notices()}<div class="page-heading"><div><div class="eyebrow">EVENTS & PERSPECTIVES</div><h1>重要新闻</h1></div><span class="subtle">最近采集尝试 · ${date(coverage.attemptedAt)}</span></div>${coverage.status!=='success'?`<div class="notice">${coverage.status==='never'?'尚未完成新闻采集。':'本次新闻覆盖受限。'}${esc(coverage.error||'在对话中检查持仓时同步更新。')}<br><span class="subtle">上次完整采集：${date(coverage.lastSuccessAt)}；来源缺失不等于没有重要新闻。</span></div>`:''}${[['direct','直接相关'],['indirect','间接相关'],['industry','行业重大事件']].map(([key,label])=>{const items=state.news.filter(n=>n.relevance===key);return `<div class="section-head"><h2>${label}</h2><span class="subtle">${items.length} 条已归档事件</span></div><section class="news-list">${items.length?items.map(n=>`<article class="news-item"><div class="news-date">${date(n.date)}<br>评论版本 ${n.version}</div><div><h3>${esc(n.title)}</h3><p>${esc(n.fact)}</p><p class="subtle">关联：${esc(n.transmission)}</p><p class="news-comment">研判：${esc(n.comment)}</p><div class="sources">${n.sources.map(s=>safeLink(s.url)?`<a href="${safeLink(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.upstream)} ↗</a>`:'').join('')}</div></div></article>`).join(''):'<div class="panel"><p class="empty">该分类暂无已核实并归档的事件。</p></div>'}</section>`;}).join('')}`;}
function render(){if(!state)return;const page=location.hash==='#news'?'news':location.hash==='#industries'?'industries':'overview';document.querySelectorAll('[data-page]').forEach(a=>{a.classList.toggle('active',a.dataset.page===page);if(a.dataset.page===page)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});document.title='知行 · '+(page==='news'?'行情研判':page==='industries'?'行业观察':'投资概览');page==='news'?news():page==='industries'?renderIndustries(main,state):overview();if(location.hash==='#observations')document.querySelector('#observations')?.scrollIntoView({block:'start'});}
let refreshing=null, refreshSequence=0, renderedState='',stateTag=null;
function disclosureKey(el){
 const owner=el.closest('article,.card,.observation-item,.section-head,.action-check');
 const title=owner?.querySelector('h3,h2,.product-name,.action-verdict')?.textContent || '';
 return title+'|'+(el.querySelector(':scope > summary')?.textContent || '');
}
async function refresh({force=false}={}){
 if(refreshing&&!force)return refreshing.promise;
 if(refreshing)refreshing.cancel();
 const sequence=++refreshSequence,controller=new AbortController();
 let cancel;const cancelled=new Promise((_,reject)=>{cancel=()=>{controller.abort();reject(Error('同步已取消'));};});
 const button=document.querySelector('#refresh');button.disabled=true;
 const timer=setTimeout(cancel,10000);
 const promise=(async()=>{try{
  const next=await Promise.race([(async()=>{const res=await fetch('/api/team/state',{cache:'no-store',signal:controller.signal,headers:stateTag?{'If-None-Match':stateTag}:{}});if(res.status===304)return null;if(!res.ok)throw Error('读取失败');return {data:await res.json(),tag:res.headers?.get?.('ETag')||null};})(),cancelled]);
  if(sequence!==refreshSequence)return;
  if(!next){document.querySelector('#sync-label').textContent='已同步 · 无新变化';return;}
  const serialized=JSON.stringify(next.data);state=next.data;stateTag=next.tag;
  document.querySelector('#sync-label').textContent='已同步 '+new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'});
  if(serialized!==renderedState){
   const opened=new Set([...document.querySelectorAll('#main details[open]')].map(disclosureKey));
   render();
   for(const el of document.querySelectorAll('#main details'))if(opened.has(disclosureKey(el)))el.open=true;
   renderedState=serialized;
  }
 }catch{if(sequence!==refreshSequence)return;document.querySelector('#sync-label').textContent=state?'同步未完成 · 显示上次记录':'本机连接中断';if(!state)main.innerHTML='<div class="notice" role="alert">暂时无法读取本地记录。请启动工作台后刷新；已有资料仍保存在本机。</div>';
 }finally{clearTimeout(timer);if(sequence===refreshSequence){refreshing=null;button.disabled=false;}}})();
 refreshing={promise,cancel};return promise;
}
document.querySelector('#refresh').addEventListener('click',()=>refresh({force:true}));
window.addEventListener('hashchange',()=>{render();refresh({force:true});});
window.addEventListener('focus',()=>refresh({force:true}));
window.addEventListener('pageshow',()=>refresh({force:true}));
window.addEventListener('online',()=>refresh({force:true}));
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh({force:true});});
refresh();setInterval(()=>{if(!document.hidden)refresh();},3000);

function monthlySection(){
 const m=state.monthly;const header='<div class="section-head"><h2>每月定投决策</h2><span class="subtle">持续计划 · 按月跟进实际执行</span></div>';
 if(!m)return header+'<section class="panel"><p class="empty">尚无已确认的月度计划。在对话中说“制定每月定投决策”即可开始。</p></section>';
 const p=m.plan,current=m.execution[0],statuses={completed:'已确认完成',partial:'已确认部分',submitted:'已提交待确认',unconfirmed:'尚未确认执行'};
 return header+'<section class="card monthly-card"><div class="card-top"><h3>每月预算 '+money(p.monthlyBudget)+' 元</h3><span class="pill">已确认 · 版本 '+esc(p.version)+'</span></div><p class="subtle">每月 '+esc(p.investmentDay)+' 日 · '+esc(p.nonTradingDayPolicy)+'</p><div class="table-wrap"><table><thead><tr><th>定投标的</th><th>每月金额</th><th>本月已确认</th><th>执行状态</th></tr></thead><tbody>'+p.lines.map(l=>{const e=current?.lines.find(e=>e.lineId===l.id);return '<tr><td><div class="product-name">'+esc(l.name)+'</div><div class="code">'+esc(l.code)+'</div></td><td>'+money(l.amount)+'</td><td>'+money(e?.confirmed||0)+'</td><td>'+esc(statuses[e?.status]||'尚未确认执行')+'</td></tr>';}).join('')+'</tbody></table></div><p class="subtle">已安排 '+money(p.lines.reduce((s,l)=>s+l.amount,0))+' 元/月 · '+esc(current?.period||'')+' 的执行以实际凭证为准</p><p class="subtle">最近复核：'+(m.review?esc(m.review.body.conclusion)+'（'+date(m.review.created)+'）':'尚无本版计划的复核记录')+'</p>'+(m.execution.length>1?'<details><summary>各月执行记录</summary>'+m.execution.slice(1).map(e=>'<p>'+esc(e.period)+' · 已确认 '+money(e.lines.reduce((s,l)=>s+l.confirmed,0))+' 元</p>').join('')+'</details>':'')+(m.history.length>1?'<details><summary>以往计划版本与执行</summary>'+m.history.filter(h=>h.planId!==p.id).map(h=>'<div class="plan-history"><p>版本 '+esc(h.version)+' · '+date(h.effectiveFrom)+' 生效</p>'+h.execution.map(t=>'<p class="subtle">'+esc(t.period)+' · '+money(t.amount)+' 元 · '+esc({confirmed:'已确认',submitted:'待确认',cancelled:'已取消'}[t.status]||t.status)+'</p>').join('')+'</div>').join('')+'</details>':'')+'</section>';
}
function plannedDisciplineCards(){
 return (state.monthly?.plan.lines||[]).filter(l=>!state.positions.some(p=>p.id===l.positionId||p.code===l.code&&p.type===(l.type||'fund'))).map(l=>{
 const p=state.monthly.plan;
 return '<article class="card planned-discipline"><div class="card-top"><h3>'+esc(l.name)+'</h3><span class="pill neutral">计划内约定 · 待首次买入</span></div><div class="code">'+esc(l.code)+'</div><p class="subtle">首次买入前在对话中核对纪律；观察起点按实际成交建立。</p>'+[
 ['安排','每月'+money(l.amount)+'元，'+p.investmentDay+'日；'+p.nonTradingDayPolicy],['买入',l.entryConditions],['暂停',l.pauseConditions],['恢复',l.resumeConditions],...(l.dividendMode?[['分红',l.dividendMode==='reinvest'?'红利再投资；以平台实际确认份额入账':'现金分红']]:[]),['卖出',l.exitConditions]
 ].map(([label,value],index)=>(index===1?'<details class="discipline-conditions"><summary>买入、暂停、恢复与卖出条件</summary>':'')+'<div class="discipline-line"><b>'+label+'</b><p>'+esc(value||'待讨论确认')+'</p></div>').join('')+'</details>'+(l.notes?'<details><summary>约定口径与来源</summary><p>'+esc(l.notes)+'</p></details>':'')+'</article>';
 }).join('');
}


function portfolioScanSection(){
 const dashboard=state.newsDashboard,batch=dashboard?.batch,check=dashboard?.actionCheck;if(!check&&!dashboard?.config?.enabled)return '';
 const title='<div class="section-head"><h2>重大风险与机遇</h2><span class="subtle">'+(check?.created?date(check.created):batch?date(batch.created):'尚未检查')+'</span></div>';
 if(!check)return title+'<section class="action-check"><p class="action-verdict">'+(batch?.status==='running'?'正在检查是否需要调整持仓':'行动判断待核实')+'</p><p class="subtle">'+(batch?'总监完成判断后更新本轮结论。':'发起持仓检查后更新。')+'</p></section>';
 const label={none:'无',material:'有',unknown:'待核实'};
 const flags='<div class="action-flags"><span>重大风险 <b>'+esc(label[check.risk])+'</b></span><span>重大机遇 <b>'+esc(label[check.opportunity])+'</b></span></div>';
 const verdict={maintain:'无需调整',change:'建议调整',unknown:'待核实'}[check.decision];
 return title+'<section class="action-check"><div class="action-check-top"><p class="action-verdict">'+esc(check.action)+'</p><span class="pill '+(check.decision==='change'?'warn':'neutral')+'">'+esc(verdict)+'</span></div><details'+(check.decision==='change'?' open':'')+'><summary>'+(check.decision==='unknown'?'待核依据':'判断依据')+'</summary><p>'+esc(check.headline)+'</p>'+flags+'<p>'+esc(check.basis)+'</p></details>'+conditionRows(check.actionGaps)+'</section>';
}
function newsCards(items){const directions={risk:'风险',opportunity:'机遇',mixed:'影响分化',neutral:'跟踪'};return items.map(n=>'<article class="news-item"><div class="news-date">'+date(n.date)+'<br>'+esc(directions[n.direction]||'研判')+'</div><div><h3>'+esc(n.title)+'</h3><p>'+esc(n.fact)+'</p><p class="subtle">关联：'+esc(n.transmission)+'</p><p class="news-comment">对你的影响与关注：'+esc(n.comment)+'</p><div class="sources">'+n.sources.map(s=>safeLink(s.url)?'<a href="'+safeLink(s.url)+'" target="_blank" rel="noopener noreferrer">'+esc(s.upstream)+' ↗</a>':'').join('')+'</div></div></article>').join('');}
function news(){renderMarket(main,state.market);}
