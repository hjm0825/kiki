import {observationPerformance} from './performance.mjs';
import { DatabaseSync } from 'node:sqlite';
import { randomUUID, createHash } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import {ensureTeamTables} from './team-schema.mjs';

export const now=()=>new Date().toISOString();
export const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date());
export const id=()=>randomUUID();
export const hash=o=>createHash('sha256').update(JSON.stringify(o)).digest('hex');
export const clone=o=>JSON.parse(JSON.stringify(o));
export function assert(ok,msg){if(!ok)throw new Error(msg);}
export function fixed(value,places=2){
 const s=String(value??'').trim();assert(/^-?\d+(\.\d+)?$/.test(s),'金额或份额必须是有效数字');
 const neg=s.startsWith('-'),[a,b='']=s.replace('-','').split('.');assert(b.length<=places,'最多支持'+places+'位小数');
 const n=BigInt(a)*10n**BigInt(places)+BigInt(b.padEnd(places,'0'));assert(n<=BigInt(Number.MAX_SAFE_INTEGER),'数字超出可核算范围');return Number(neg?-n:n);
}
export function decimal(n,places=2){return (n/10**places).toFixed(places);}
export function day(value){assert(/^\d{4}-\d{2}-\d{2}$/.test(value||'')&&!Number.isNaN(Date.parse(value)),'日期格式应为YYYY-MM-DD');assert(new Date(value).toISOString().slice(0,10)===value,'日期无效');assert(value<=today(),'日期不能晚于今天');return value;}
function sum(xs){return xs.reduce((a,b)=>a+b,0);}
export const identity=p=>[p.code,p.account||'默认账户',p.shareClass||''].join('|');
export function normalizePosition(p){
 assert(/^\d{6}$/.test(p.code||''),'产品代码应为六位数字');assert(['fund','etf','stock'].includes(p.type),'请选择基金、ETF或A股');assert(String(p.name||'').trim(),'请填写产品名称');
 assert(!p.indexVerified||String(p.indexId||'').trim(),'确认指数归属前请填写代码；明确不跟踪指数时填写NONE');
 const shares=fixed(p.shares,6),value=fixed(p.value);assert(shares>=0&&value>=0,'起点份额与市值不能为负');
 const cost=p.cost==null||p.cost===''?null:fixed(p.cost);assert(cost==null||cost>=0,'成本不能为负');
 return {id:p.id||id(),code:p.code,name:p.name.trim(),type:p.type,account:p.account||'默认账户',shareClass:p.shareClass||'',indexId:p.indexId||'',indexVerified:p.indexVerified===true,source:p.source||'用户核对',sourceIds:p.sourceIds||[],sourceScreenId:p.sourceScreenId||null,asOf:day(p.asOf),shares,value,cost,platformProfit:p.platformProfit==null||p.platformProfit===''?null:fixed(p.platformProfit)};
}
export function normalizeTrade(t){
 assert(t.positionId,'请选择持仓');assert(['buy','sell','dividend','reinvest'].includes(t.type),'交易类型无效');assert(['submitted','confirmed','cancelled'].includes(t.status),'交易状态无效');
 const amount=fixed(t.amount),fee=fixed(t.fee||0),shares=t.type==='dividend'?0:fixed(t.shares,6);assert(amount>=0&&fee>=0&&shares>=0,'金额、费用和份额不能为负');assert(!['sell','dividend','reinvest'].includes(t.type)||amount>=fee,'费用不能大于该笔金额');assert(t.type==='dividend'||shares>0,'买卖份额必须大于0');
 assert(t.status!=='confirmed'||(t.fee!=null&&t.fee!==''),'确认成交前请核对费用，已核实无费用请填写0');
 assert(String(t.orderRef||'').trim(),'请填写订单号；无平台订单号时填写可区分该笔交易的凭证编号');
 if(t.status==='confirmed'&&t.confirmationDate)assert(t.confirmationDate>=t.date,'确认日期不能早于申请日期');
 return {id:t.id||id(),positionId:t.positionId,type:t.type,status:t.status,amount,fee,shares,date:day(t.date),confirmationDate:t.status==='confirmed'?day(t.confirmationDate||t.date):null,unitPrice:t.unitPrice==null||t.unitPrice===''?null:fixed(t.unitPrice,6),netAmount:t.type==='buy'?amount+fee:t.type==='reinvest'?0:amount-fee,sourceIds:t.sourceIds||(t.sourceId?[t.sourceId]:[]),orderRef:t.orderRef.trim(),fillRef:String(t.fillRef||'').trim(),reason:t.reason||'',reasonTiming:t.reasonTiming==='pre'?'pre':'post',takeProfitCycleId:t.takeProfitCycleId||null,taskId:t.taskId||null,sourceId:t.sourceId||null,ruleVersion:t.ruleVersion||null};
}
export function calculatePosition(p,trades=[],quote=null){
 let shares=p.shares,cost=p.cost,realized=cost==null?null:0,dividends=0,netInvested=p.cost,flows=0;
 for(const t of trades.filter(t=>t.status==='confirmed').sort((a,b)=>(a.confirmationDate||a.date).localeCompare(b.confirmationDate||b.date)||(a.created||'').localeCompare(b.created||''))){
  assert((t.confirmationDate||t.date)>=p.asOf,'交易日期早于已确认持仓起点，请先核对历史');
  if(t.type==='buy'){shares+=t.shares; if(cost!=null)cost+=t.amount+t.fee;if(netInvested!=null)netInvested+=t.amount+t.fee;flows++;}
  if(t.type==='sell'){
   assert(t.shares<=shares,'卖出份额超过已记录持仓；请核对起点和成交记录');
   if(cost!=null){const removed=t.shares===shares?cost:Number((BigInt(cost)*BigInt(t.shares)+BigInt(Math.floor(shares/2)))/BigInt(shares));cost-=removed;realized+=t.amount-t.fee-removed;}
   shares-=t.shares;if(netInvested!=null)netInvested-=t.amount-t.fee;flows++;
  }
  if(t.type==='reinvest'){shares+=t.shares;if(cost!=null)cost+=t.amount-t.fee;dividends+=t.amount-t.fee;flows++;}
  if(t.type==='dividend'){dividends+=t.amount-t.fee;if(netInvested!=null)netInvested-=t.amount-t.fee;}
 }
 for(const n of [shares,cost,realized,dividends,netInvested])assert(n==null||Number.isSafeInteger(n),'累计金额或份额超出精确计算范围');
 let value=null,valueDate=null,valueSource=null;
 if(quote&&quote.kind==='official'&&quote.asOf>=p.asOf&&quote.asOf>=trades.filter(t=>t.status==='confirmed').reduce((a,t)=>(t.confirmationDate||t.date)>a?(t.confirmationDate||t.date):a,p.asOf)) {value=Number((BigInt(shares)*BigInt(fixed(String(quote.nav),6))+5000000000n)/10000000000n);assert(Number.isSafeInteger(value),'估值超出精确计算范围');valueDate=quote.asOf;valueSource=quote.source;}
 else if(flows===0){value=p.value;valueDate=p.asOf;valueSource=p.source;}
 const result={...p,currentShares:shares,remainingCost:cost,marketValue:value,valueDate,valueSource,unrealized:value==null||cost==null?null:value-cost,realized,dividends,profitRate:value==null||cost==null||cost===0?null:(value-cost)/cost*100,quote:quote||null};
 return {...result,observation:observationPerformance(result,trades)};
}

export class Store {
 constructor(file){mkdirSync(path.dirname(file),{recursive:true});this.file=file;this.db=new DatabaseSync(file);this.db.exec('PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;');
 this.db.exec('CREATE TABLE IF NOT EXISTS records(kind TEXT NOT NULL,id TEXT NOT NULL,data TEXT NOT NULL,PRIMARY KEY(kind,id)); CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,entity TEXT NOT NULL,at TEXT NOT NULL,data TEXT NOT NULL); CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);');
 this.db.prepare('INSERT OR IGNORE INTO metadata VALUES(?,?)').run('revision','0');this.db.prepare('INSERT OR IGNORE INTO metadata VALUES(?,?)').run('schema','1');
 }
 get(kind,id){const r=this.db.prepare('SELECT data FROM records WHERE kind=? AND id=?').get(kind,id);return r?JSON.parse(r.data):null;}
 list(kind){return this.db.prepare('SELECT data FROM records WHERE kind=? ORDER BY rowid').all(kind).map(r=>JSON.parse(r.data));}
 put(kind,obj){this.db.prepare('INSERT INTO records VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data').run(kind,obj.id,JSON.stringify(obj));return obj;}
 revision(){return Number(this.db.prepare('SELECT value FROM metadata WHERE key=?').get('revision').value);}
 audit(kind,entity,data){this.db.prepare('INSERT INTO events(kind,entity,at,data) VALUES(?,?,?,?)').run(kind,entity,now(),JSON.stringify(data));}
 atomic(fn){this.db.exec('BEGIN IMMEDIATE');try{const r=fn();this.db.prepare('UPDATE metadata SET value=CAST(value AS INTEGER)+1 WHERE key=?').run('revision');this.db.exec('COMMIT');return r;}catch(e){this.db.exec('ROLLBACK');throw e;}}
 snapshot(){const trades=this.list('trade');const positions=this.list('position').map(p=>calculatePosition(p,trades.filter(t=>t.positionId===p.id),this.get('quote',p.id)));const known=positions.filter(p=>p.marketValue!=null);return {revision:this.revision(),positions,trades,rules:this.list('rule'),plans:this.list('plan'),tasks:this.list('task'),screens:this.list('screen'),reports:this.list('report'),reviews:this.list('review'),screenResults:this.list('screen_result'),jobs:this.list('job'),deletedRecords:this.list('trash').map(({id,kind,name,account,code,deletedAt,counts})=>({id,kind,name,account,code,deletedAt,counts})),settings:this.get('settings','main')||{id:'main',goals:'长期积累资产',horizon:'',budget:null,limits:[],preferencesConfirmed:false},total:sum(known.map(p=>p.marketValue)),valuationComplete:known.length===positions.length,profitComplete:positions.length>0&&positions.every(p=>p.unrealized!=null&&p.realized!=null),unrealized:sum(positions.map(p=>p.unrealized||0)),realized:sum(positions.map(p=>p.realized||0)),dividends:sum(positions.map(p=>p.dividends||0))};}
 validateCycleTrade(t){if(!t.takeProfitCycleId)return;const cycle=this.get('take_profit_cycle',t.takeProfitCycleId),p=this.get('position',t.positionId);assert(cycle&&cycle.positionId===t.positionId&&t.type==='sell','关联止盈轮次必须属于该持仓的卖出');assert(p&&cycle.openingKey===hash([p.id,p.asOf,p.value,p.shares]),'持仓起点已变，请复核止盈记录');assert((t.confirmationDate||t.date)>=cycle.triggerDate,'成交早于止盈触发日期');}
 preview(kind,rows){assert(['positions','trades'].includes(kind),'预览类型无效');assert(Array.isArray(rows)&&rows.length>0&&rows.length<=100,'每批应为1—100条记录');const state=this.snapshot();const seen=new Set();const changes=[];
 for(const row of rows){if(kind==='positions'){const p=normalizePosition({...row,id:id()});assert(!seen.has(identity(p)),'本批出现重复产品，请合并核对');seen.add(identity(p));const exists=this.list('position').find(x=>identity(x)===identity(p));assert(!exists,'该账户已录入此产品，无需重复新增。补充原始收益或成本请到“持仓与流水→更正起点”；后续买卖请记交易。');changes.push(p);}else{const t=normalizeTrade({...row,id:id()}),p=this.get('position',t.positionId);assert(p,'持仓不存在');this.validateCycleTrade(t);assert(!seen.has(t.positionId+'|'+t.orderRef+'|'+t.fillRef),'本批订单重复');seen.add(t.positionId+'|'+t.orderRef+'|'+t.fillRef);const prev=this.list('trade').find(x=>x.positionId===t.positionId&&x.orderRef===t.orderRef&&((x.fillRef||'')===t.fillRef||x.status==='submitted'));if(prev){t.id=prev.id;if(prev.status==='confirmed'){assert(hash([prev.type,prev.amount,prev.fee,prev.shares,prev.date,prev.confirmationDate||prev.date,prev.unitPrice??null,prev.takeProfitCycleId||null])===hash([t.type,t.amount,t.fee,t.shares,t.date,t.confirmationDate||t.date,t.unitPrice??null,t.takeProfitCycleId||null]),'已确认订单信息冲突，请通过更正流程处理');assert(t.status==='confirmed','已确认成交不能直接撤销');t.duplicate=true;}else assert(prev.type===t.type,'同一订单的交易类型不能改变');}t.created=prev?.created||now();const trades=[...state.trades.filter(x=>x.id!==t.id),...changes.filter(x=>x.positionId===t.positionId&&!x.duplicate),t];calculatePosition(p,trades.filter(x=>x.positionId===p.id));changes.push(t);}}
 return {kind,rows:changes,revision:state.revision,duplicates:changes.filter(x=>x.duplicate).length};}
 correctionPreview(kind,entityId,input,reason){assert(String(reason||'').trim(),'更正必须填写原因');const old=this.get(kind,entityId);assert(old,'原始记录不存在');let next;if(kind==='trade'){next={...normalizeTrade({...input,id:entityId}),created:old.created,correctedAt:now(),correctionReason:reason};this.validateCycleTrade(next);assert(!this.list('trade').some(t=>t.id!==entityId&&t.positionId===next.positionId&&t.orderRef===next.orderRef&&(t.fillRef||'')===(next.fillRef||'')),'更正后与其他订单重复');const p=this.get('position',next.positionId);assert(p,'持仓不存在');calculatePosition(p,[...this.list('trade').filter(t=>t.id!==entityId&&t.positionId===next.positionId),next]);if(old.positionId!==next.positionId)calculatePosition(this.get('position',old.positionId),this.list('trade').filter(t=>t.id!==entityId&&t.positionId===old.positionId));}else{assert(kind==='position','更正类型无效');next={...normalizePosition({...input,id:entityId}),correctedAt:now(),correctionReason:reason};assert(!this.list('position').some(p=>p.id!==entityId&&identity(p)===identity(next)),'更正后与其他持仓重复');calculatePosition(next,this.list('trade').filter(t=>t.positionId===entityId));}return {kind:kind==='position'?'position_correction':'trade_correction',rows:[next],before:old,revision:this.revision(),duplicates:0,reason};}
 commitPreview(preview,requestId){return this.atomic(()=>{assert(requestId,'缺少提交标识');const payloadHash=hash(preview);const prior=this.get('request',requestId);if(prior){assert(prior.hash===payloadHash,'相同请求标识不能用于不同内容');return prior.result;}assert(preview.revision===this.revision(),'数据已变化，请重新预览');let added=0;for(const row of preview.rows){if(row.duplicate)continue;const kind=['positions','position_correction'].includes(preview.kind)?'position':'trade';const p={...row};delete p.duplicate;if(kind==='trade'){this.validateCycleTrade(p);const endOfDay=new Date((p.confirmationDate||p.date)+'T23:59:59+08:00').toISOString();const active=this.list('rule').filter(r=>r.positionId===p.positionId&&r.effectiveAt&&r.effectiveAt<=endOfDay).sort((a,b)=>a.effectiveAt.localeCompare(b.effectiveAt)).at(-1);p.ruleVersion=active?.id||null;if(p.taskId){const task=this.get('task',p.taskId);assert(task&&task.positionId===p.positionId,'关联建议不属于此持仓');p.taskRuleVersion=task.ruleVersion;p.deviation=task.status==='blocked'||(task.unit==='shares'?p.type!=='sell':p.type!=='buy')||(p.status==='confirmed'&&(task.unit==='shares'?p.shares:p.amount+p.fee)>Math.max(0,task.target-task.executed));p.disciplineCheck=p.deviation?'deviation':'linked';}else{p.disciplineCheck='unlinked';}}
 this.audit(kind,row.id,{before:this.get(kind,row.id),after:p});this.put(kind,p);if(kind==='position'&&p.sourceScreenId&&preview.kind==='positions'){const screen=this.get('screen',p.sourceScreenId);assert(screen,'来源筛选方案不存在');this.put('rule',{id:id(),positionId:p.id,version:1,status:'draft',created:now(),reason:'选标目标：'+screen.goal,sourceScreenId:screen.id,entryCriteria:clone(screen.criteria),coverage:{},rules:(screen.timingConditions||[]).length?[{id:id(),name:'由选标方案继承的买入条件（动作待配置）',type:'buy',mode:screen.timingMode||'all',conditions:clone(screen.timingConditions),action:{kind:'none'},repeat:'once',after:''}]:[]});}added++;}
 this.reconcileTasks();const result={added,duplicates:preview.duplicates};this.put('request',{id:requestId,hash:payloadHash,result});return result;});}
 reconcileTasks(){for(const task of this.list('task')){const trades=this.list('trade').filter(t=>t.taskId===task.id&&t.status==='confirmed'&&(task.unit==='shares'?t.type==='sell':t.type==='buy'));const executed=sum(trades.map(t=>task.unit==='shares'?t.shares:t.amount+t.fee));this.put('task',{...task,executed,status:task.target!=null&&executed>=task.target?'completed':task.blocked?.length?'blocked':executed>0?'partial':'pending'});}}
 saveRule(input,activate=false){return this.atomic(()=>{assert(this.get('position',input.positionId),'持仓不存在');const conditions=input.rules||[];assert(Array.isArray(conditions),'规则列表无效');const providedIds=conditions.filter(r=>r.id).map(r=>r.id);assert(new Set(providedIds).size===providedIds.length,'同一规则卡不能包含重复的规则标识');for(const r of conditions){assert(r.name&&['buy','dca','pause','take_profit','stop_loss','risk_exit','hold'].includes(r.type),'规则名称或类型无效');assert(['all','any'].includes(r.mode),'请选择全部满足或任一满足');assert(Array.isArray(r.conditions)&&r.conditions.length>0,'每条规则需要明确条件');for(const c of r.conditions){assert(c.metric&&['gt','gte','lt','lte','eq'].includes(c.op),'指标或比较方式无效');assert(c.value!==undefined&&c.value!==null&&c.value!=='','条件阈值不能为空');assert(c.maxAgeDays!==null&&c.maxAgeDays!==''&&Number.isFinite(Number(c.maxAgeDays))&&Number(c.maxAgeDays)>=0,'每个条件需要数据有效期');}assert(['none','buy_amount','sell_percent','sell_shares','exit'].includes(r.action?.kind),'动作无效');assert(r.action.kind==='none'||(['buy','dca'].includes(r.type)?r.action.kind==='buy_amount':['take_profit','stop_loss','risk_exit'].includes(r.type)&&['sell_percent','sell_shares','exit'].includes(r.action.kind)),'规则类型与买卖动作不一致');if(['buy_amount','sell_percent','sell_shares'].includes(r.action.kind)){assert(Number.isFinite(Number(r.action.value))&&Number(r.action.value)>0,'动作数量必须大于0');fixed(r.action.value,r.action.kind==='buy_amount'?2:6);if(r.action.kind==='sell_percent')assert(Number(r.action.value)<=100,'卖出比例不能超过100%');}assert(['once','monthly','weekly'].includes(r.repeat),'执行周期无效');if(r.repeat!=='once')assert(r.type==='dca'&&r.action.kind==='buy_amount','按期执行仅用于定投买入');}
 const prev=this.list('rule').filter(r=>r.positionId===input.positionId);const card={id:id(),positionId:input.positionId,version:prev.length+1,status:activate?'active':'draft',created:now(),reason:input.reason||'',sourceScreenId:input.sourceScreenId||null,sourceJobId:input.sourceJobId||null,entryCriteria:input.sourceScreenId?clone(this.get('screen',input.sourceScreenId)?.criteria||[]):[],coverage:input.coverage||{},rules:conditions.map((r,i)=>({...r,id:r.id||id()}))};
 if(activate){assert(input.confirmed===true,'需要明确采纳规则版本');assert(card.reason.trim(),'请填写持有理由');for(const r of prev.filter(r=>r.status==='active'))this.put('rule',{...r,status:'superseded'});card.effectiveAt=now();}
 this.put('rule',card);this.audit('rule',card.id,{action:activate?'activate':'draft',version:card.version});return card;});}
 saveSettings(input){return this.atomic(()=>{const budget=input.budget==null||input.budget===''?null:fixed(input.budget);assert(budget==null||budget>=0,'投入额度不能为负');const limits=input.limits||[];for(const l of limits){assert(['position','index','strategy'].includes(l.scope),'仓位限制范围无效');assert(Number(l.maxPercent)>0&&Number(l.maxPercent)<=100,'仓位上限必须为0—100之间');assert(l.key,'请指定限制对象');if(l.scope==='position')assert(this.get('position',l.key),'请选择有效持仓');if(l.scope==='strategy')assert(Array.isArray(l.members)&&l.members.length&&l.members.every(member=>this.get('position',member)),'策略组需要明确的现有持仓成员');}if(input.valuationMaxAgeDays!=null)assert(Number.isFinite(Number(input.valuationMaxAgeDays))&&Number(input.valuationMaxAgeDays)>=0,'组合估值有效期必须是非负天数');const old=this.get('settings','main');const baseline=budget===old?.budget&&!input.resetBudget?old.budgetBaselineTradeIds:this.list('trade').filter(t=>t.status==='confirmed').map(t=>t.id);const s={...input,id:'main',budget,limits,budgetBaselineTradeIds:baseline||[],updated:now()};this.put('settings',s);this.audit('settings','main',s);return s;});}
 exportData(){const hasTeam=!!this.db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='team_documents'").get();return {format:'investment-workbench',version:1,exported:now(),revision:this.revision(),records:this.db.prepare('SELECT * FROM records').all(),events:this.db.prepare('SELECT * FROM events').all(),...(hasTeam?{team:{version:1,documents:this.db.prepare('SELECT * FROM team_documents').all(),events:this.db.prepare('SELECT * FROM team_events').all()}}:{})};}
 restoreData(data){assert(data.format==='investment-workbench'&&data.version===1,'备份格式或版本不支持');assert(Array.isArray(data.records)&&Array.isArray(data.events),'备份内容不完整');return this.atomic(()=>{ensureTeamTables(this.db);this.db.exec('DROP TRIGGER IF EXISTS team_documents_immutable_delete; DROP TRIGGER IF EXISTS team_events_immutable_delete; DELETE FROM team_documents; DELETE FROM team_events;');if(data.team){assert(data.team.version===1&&Array.isArray(data.team.documents)&&Array.isArray(data.team.events),'团队备份不完整');for(const d of data.team.documents){assert(hash(JSON.parse(d.body))===d.digest,'团队文档校验失败');this.db.prepare('INSERT INTO team_documents VALUES(?,?,?,?,?,?,?)').run(d.id,d.kind,d.entity,d.version,d.created,d.body,d.digest);}for(const e of data.team.events)this.db.prepare('INSERT INTO team_events VALUES(?,?,?,?,?,?)').run(e.seq,e.run_id,e.task_id,e.kind,e.at,e.body);}else assert(!data.records.some(r=>r.kind.startsWith('team_')),'团队记录缺少不可变文档备份');ensureTeamTables(this.db);this.db.exec('DELETE FROM records; DELETE FROM events;');const seen=new Set();for(const r of data.records){assert(!seen.has(r.kind+'|'+r.id),'备份含重复记录');seen.add(r.kind+'|'+r.id);const obj=JSON.parse(r.data);assert(typeof r.kind==='string'&&obj.id===r.id,'备份记录不合法');if(r.kind==='source')assert(/^[a-f0-9-]+\.(png|jpg|webp)$/.test(obj.filename||''),'备份凭证路径不合法');this.put(r.kind,obj);}for(const e of data.events)this.db.prepare('INSERT INTO events(seq,kind,entity,at,data) VALUES(?,?,?,?,?)').run(e.seq,e.kind,e.entity,e.at,e.data);for(const trade of this.list('trade'))assert(this.get('position',trade.positionId),'备份交易缺少关联持仓');this.snapshot();this.audit('restore','main',{exported:data.exported});return {restored:data.records.length};});}
 close(){this.db.close();}
}

export function conditionState(c,metrics,asOf=today()){
 const m=metrics[c.metric];if(!m||m.value==null||m.value==='')return {state:'unknown',reason:'缺少数据',condition:c};
 const definedMetrics=['pe_percentile','pb_percentile','dividend_yield','drawdown','profit_giveback','risk_event'];
 if(definedMetrics.includes(c.metric)&&(!c.definition?.trim()||m.definition!==c.definition))return {state:'unknown',reason:'指标口径或事件证据标准未明确，或数据与规则口径不一致',condition:c,metric:m};
 if(['drawdown','profit_giveback'].includes(c.metric)&&(m.amount==null||!Number.isFinite(Number(m.amount))))return {state:'unknown',reason:'尚未核对该回撤/回吐对应金额',condition:c,metric:m};

 if(m.kind!=='official'&&m.kind!=='verified')return {state:'unknown',reason:m.kind==='estimate'?'盘中估算仅作预警':'数据尚未核实',condition:c,metric:m};
 if(!/^\d{4}-\d{2}-\d{2}$/.test(m.asOf||'')||!Number.isFinite(Date.parse(m.asOf))||new Date(m.asOf).toISOString().slice(0,10)!==m.asOf||m.asOf>asOf)return {state:'unknown',reason:'数据日期未明确或超前',condition:c,metric:m};
 if(c.maxAgeDays==null||c.maxAgeDays===''||Number(c.maxAgeDays)<0||!Number.isFinite(Number(c.maxAgeDays))||(Date.parse(asOf)-Date.parse(m.asOf))/86400000>Number(c.maxAgeDays))return {state:'unknown',reason:'数据已过期',condition:c,metric:m};
 if(c.source&&m.source!==c.source)return {state:'unknown',reason:'数据来源与规则不一致',condition:c,metric:m};
 let pass=false;const v=m.value,x=c.value;if(c.op==='eq')pass=String(v)===String(x);else {if(!Number.isFinite(Number(v))||!Number.isFinite(Number(x)))return {state:'unknown',reason:'指标类型不匹配',condition:c,metric:m};pass={gt:Number(v)>Number(x),gte:Number(v)>=Number(x),lt:Number(v)<Number(x),lte:Number(v)<=Number(x)}[c.op];}
 return {state:pass?'met':'unmet',reason:pass?'满足条件':'未满足',condition:c,metric:m};
}
export function combine(states,mode){if(mode==='any'){if(states.includes('met'))return 'met';if(states.includes('unknown'))return 'unknown';return 'unmet';}if(states.includes('unmet'))return 'unmet';if(states.includes('unknown')||!states.length)return 'unknown';return 'met';}
export function evaluateCard(card,metrics,state,p){
 if(!card)return {checks:[],status:'unknown',missing:['尚无已生效规则'],suggestions:[]};
 const missing=['holding','buy','take_profit','stop_loss','risk_exit','position'].filter(k=>!['defined','not_applicable'].includes(card.coverage?.[k]?.status)||!card.coverage[k].reason);
 const checks=card.rules.map(r=>{const conditions=r.conditions.map(c=>conditionState(c,metrics));return {...r,conditionsResult:conditions,state:combine(conditions.map(c=>c.state),r.mode)};});
 const risk=checks.some(r=>r.state==='met'&&['stop_loss','risk_exit'].includes(r.type));const paused=checks.some(r=>r.state==='met'&&r.type==='pause');
 const suggestions=[];
 for(const r of checks.filter(r=>r.state==='met'&&r.action.kind!=='none')){
  const action=r.action;let blocked=[],target=null,unit='cents';const existing=state.tasks.find(t=>t.id===hash([p.id,r.id,periodKey(r.repeat)]));if(!r.after?.trim())blocked.push('执行后安排尚未明确');if(existing&&hash(existing.action)!==hash(action))blocked.push('已有本档动作与修改后数量不同，请明确开启新执行周期后采用新动作');
  if(action.kind.startsWith('sell')||action.kind==='exit'){unit='shares';target=action.kind==='exit'?p.currentShares:action.kind==='sell_shares'?fixed(action.value,6):Number(BigInt(p.currentShares)*BigInt(fixed(action.value,6))/100000000n);if(existing)target=existing.target;if(Math.max(0,target-(existing?.executed||0))>p.currentShares)blocked.push('计划剩余卖出超过持仓份额');}
  if(action.kind==='buy_amount'){
   target=existing?.target??fixed(action.value);const remaining=Math.max(0,target-(existing?.executed||0));if(missing.length)blocked.push('规则卡缺项：'+missing.join('、'));if(risk||paused)blocked.push('风险退出或暂停买入条件已触发');if(checks.some(x=>['risk_exit','stop_loss','pause'].includes(x.type)&&x.state==='unknown'))blocked.push('风险或禁买条件存在未知数据');if(checks.some(x=>x.state==='met'&&['take_profit'].includes(x.type)))blocked.push('止盈与新增买入同时触发，冲突安排尚未明确');if(!state.settings.preferencesConfirmed)blocked.push('尚未确认投资偏好与金额场景');const spent=state.trades.filter(t=>t.status==='confirmed'&&t.type==='buy'&&!(state.settings.budgetBaselineTradeIds||[]).includes(t.id)).reduce((n,t)=>n+t.amount+t.fee,0);if(state.settings.budget==null||remaining>state.settings.budget-spent)blocked.push('超过明确提供的新增投入额度或额度未填写');
   if(!state.valuationComplete||state.total<=0)blocked.push('组合市值不完整，无法检查仓位');if(state.settings.valuationMaxAgeDays==null||state.positions.some(x=>!x.valueDate||(Date.parse(today())-Date.parse(x.valueDate))/86400000>state.settings.valuationMaxAgeDays))blocked.push('组合估值时效尚未配置或已有市值过期');
   for(const l of state.settings.limits||[]){const matches=x=>l.scope==='position'?x.id===l.key:l.scope==='index'?x.indexVerified&&x.indexId===l.key:l.members.includes(x.id);if(l.scope==='index'&&!p.indexVerified){blocked.push('指数归属尚未核实');continue;}if(matches(p)&&state.total>0){const exposure=sum(state.positions.filter(matches).map(x=>x.marketValue||0));if((exposure+remaining)/(state.total+remaining)*100>Number(l.maxPercent))blocked.push('突破'+l.scope+'仓位上限 '+l.maxPercent+'%');}}
   if(!(state.settings.limits||[]).length)blocked.push('尚未配置组合仓位约束');
  }
  if(target==null||target<=0)blocked.push('没有可执行数量');
  suggestions.push({executed:existing?.executed||0,remaining:Math.max(0,target-(existing?.executed||0)),ruleId:r.id,name:r.name,type:r.type,repeat:r.repeat,action,target,unit,blocked,status:blocked.length?'blocked':'pending'});
 }
 return {checks,status:missing.length||checks.some(r=>r.state==='unknown')?'incomplete':'checked',missing,suggestions};
}
export function periodKey(repeat,asOf=today()) {if(repeat==='monthly')return asOf.slice(0,7);if(repeat==='weekly'){const d=new Date(asOf+'T00:00:00Z');d.setUTCDate(d.getUTCDate()-((d.getUTCDay()+6)%7));return d.toISOString().slice(0,10);}return 'once';}

export function reconcileConstraints(store,state=store.snapshot()){
 const tasks=store.list('task');
 const spent=state.trades.filter(t=>t.status==='confirmed'&&t.type==='buy'&&!(state.settings.budgetBaselineTradeIds||[]).includes(t.id)).reduce((n,t)=>n+t.amount+t.fee,0);
 let budgetRemaining=state.settings.budget==null?0:Math.max(0,state.settings.budget-spent);
 const reserved=new Map(),sold=new Map();
 const activeRisk=tasks.some(t=>t.status!=='completed'&&['risk_exit','stop_loss'].includes(t.type)&&!(t.baseBlocked||t.blocked||[]).length);
 const priority=t=>({risk_exit:0,stop_loss:1,take_profit:2,buy:3,dca:4}[t.type]??5);
 for(const t of tasks.filter(t=>t.status!=='completed').sort((a,b)=>priority(a)-priority(b)||a.created.localeCompare(b.created)||a.id.localeCompare(b.id))){
  const blocked=[...(t.baseBlocked||t.blocked||[])],p=state.positions.find(p=>p.id===t.positionId),remaining=Math.max(0,t.target-t.executed);
  if(!p)blocked.push('关联持仓不存在');
  if(t.unit==='shares'&&p){
   if((sold.get(p.id)||0)+remaining>p.currentShares)blocked.push('优先退出动作已占用份额，本动作与其他卖出冲突');
   if(!blocked.length)sold.set(p.id,(sold.get(p.id)||0)+remaining);
  }
  if(t.unit==='cents'&&p){
   if(activeRisk)blocked.push('组合有已触发的风险退出，新增买入暂停');
   if(remaining>budgetRemaining)blocked.push('其他待办已占用投入额度，合计超过剩余额度');
   for(const l of state.settings.limits||[]){
    const matches=x=>l.scope==='position'?x.id===l.key:l.scope==='index'?x.indexVerified&&x.indexId===l.key:(l.members||[]).includes(x.id);
    if(l.scope==='index'&&state.positions.some(x=>x.type!=='stock'&&!x.indexVerified&&x.currentShares>0)){blocked.push('组合存在指数归属未核实的持仓，无法确认同指数总敞口');continue;}
    if(matches(p)&&state.total>0){
     const already=state.positions.filter(matches).reduce((n,x)=>n+(reserved.get(x.id)||0),0);
     const exposure=state.positions.filter(matches).reduce((n,x)=>n+(x.marketValue||0),0);
     if((exposure+already+remaining)/(state.total+already+remaining)*100>Number(l.maxPercent))blocked.push('合计待买入突破'+l.scope+'仓位上限 '+l.maxPercent+'%');
    }
   }
   if(!blocked.length){budgetRemaining-=remaining;reserved.set(p.id,(reserved.get(p.id)||0)+remaining);}
  }
  store.put('task',{...t,blocked:[...new Set(blocked)],status:blocked.length?'blocked':t.executed>0?'partial':'pending'});
 }
}
export function checkPosition(store,positionId,persist=true){
 const state=store.snapshot(),p=state.positions.find(p=>p.id===positionId);assert(p,'持仓不存在');
 const card=state.rules.filter(r=>r.positionId===p.id&&r.status==='active').at(-1);
 const rawMetrics=store.get('metrics',p.id)?.values||{},metrics={...rawMetrics};
 if(p.quote?.kind==='official')metrics.price={value:p.quote.nav,asOf:p.quote.asOf,source:p.quote.source,sourceUrl:p.quote.url,kind:'official'};
 if(p.unrealized!=null)metrics.profit_amount={value:p.unrealized/100,asOf:p.valueDate,source:'账本：持有浮盈金额',kind:'official'};
 if(state.valuationComplete&&state.total>0){const asOf=state.positions.map(x=>x.valueDate).sort()[0];metrics.position_weight={value:p.marketValue/state.total*100,asOf,source:'账本：投资持仓总额为分母',kind:'official'};if(p.indexVerified&&p.indexId&&!state.positions.some(x=>x.type!=='stock'&&!x.indexVerified))metrics.index_weight={value:state.positions.filter(x=>x.indexId===p.indexId&&x.indexVerified).reduce((n,x)=>n+x.marketValue,0)/state.total*100,asOf,source:'账本：已核实同指数产品合计',kind:'official'};}
 if(p.profitRate!=null)metrics.profit_rate={value:p.profitRate,asOf:p.valueDate,source:'账本：移动加权成本，持有浮盈率',kind:'official'};
 const evaluation=evaluateCard(card,metrics,state,p);evaluation.estimateWarnings=(card?.rules||[]).flatMap(r=>r.conditions.filter(c=>rawMetrics[c.metric]?.kind==='estimate').map(c=>({rule:r.name,metric:c.metric,value:rawMetrics[c.metric].value,asOf:rawMetrics[c.metric].asOf,state:conditionState(c,{[c.metric]:{...rawMetrics[c.metric],kind:'verified'}}).state,note:'盘中估算仅作预警；正式纪律仍依据正式数据，不生成成交或执行动作'})));
 const result={id:id(),positionId:p.id,created:now(),ruleVersion:card?.id||null,holdingSnapshot:p,settingsSnapshot:state.settings,metrics,evaluation};
 if(persist)store.atomic(()=>{
  const seen=new Set();
  for(const s of evaluation.suggestions){
   const period=periodKey(s.repeat),taskId=hash([p.id,s.ruleId,period]);seen.add(taskId);
   const existing=store.get('task',taskId);
   if(existing?.status==='completed'){s.status='completed';s.executed=existing.executed;s.remaining=0;continue;}
   store.put('task',{...(existing||{}),...s,id:taskId,positionId:p.id,ruleVersion:existing?.ruleVersion||card.id,checkedRuleVersion:card.id,created:existing?.created||now(),lastCheck:now(),period,baseBlocked:[...s.blocked],executed:existing?.executed||0});
  }
  for(const task of store.list('task').filter(t=>t.positionId===p.id&&t.status!=='completed'&&!seen.has(t.id))){
   const check=evaluation.checks.find(r=>r.id===task.ruleId);
   const reason=(task.checkedRuleVersion||task.ruleVersion)!==card?.id?'规则版本已变化，请按新版本检查':task.period&&task.period!==periodKey(task.repeat)?'本期已结束，错过的定投不自动补投':check?.state==='unknown'?'当前数据不足，不能沿用旧建议':'当前条件不再满足';
   store.put('task',{...task,status:'blocked',lastCheck:now(),baseBlocked:[reason],blocked:[reason]});
  }
  reconcileConstraints(store,state);
  for(const s of evaluation.suggestions){const task=store.get('task',hash([p.id,s.ruleId,periodKey(s.repeat)]));if(task){s.blocked=task.blocked;s.status=task.status;s.executed=task.executed;s.remaining=Math.max(0,task.target-task.executed);}}
  store.put('report',result);
 });return result;
}

export function evaluateScreen(screen,candidates,portfolio=null){return candidates.map(product=>{const checks=(screen.criteria||[]).map(c=>({...conditionState(c,product.metrics||{}),hard:c.hard!==false}));const hard=checks.filter(c=>c.hard);const state=hard.some(c=>c.state==='unmet')?'unmet':hard.some(c=>c.state==='unknown')||!hard.length?'unknown':'qualified';const prefs=checks.filter(c=>!c.hard);return {product,checks,status:state,preferenceMet:prefs.filter(c=>c.state==='met').length,preferenceKnown:prefs.filter(c=>c.state!=='unknown').length,buyChecks:(screen.timingConditions||[]).map(c=>conditionState(c,product.metrics||{})),buyStatus:(screen.timingConditions||[]).length?combine(screen.timingConditions.map(c=>conditionState(c,product.metrics||{}).state),screen.timingMode||'all'):'not_evaluated',portfolioNote:portfolio?candidateExposure(product,portfolio):'尚未检查组合'};}).sort((a,b)=>({qualified:0,unknown:1,unmet:2}[a.status]-{qualified:0,unknown:1,unmet:2}[b.status])||b.preferenceMet-a.preferenceMet);}

export function candidateExposure(product,state){
 const same=state.positions.filter(p=>p.code===product.code);
 const index=product.metrics?.index_id;
 const mapped=index&&['official','verified'].includes(index.kind);
 const peers=mapped?state.positions.filter(p=>p.indexVerified&&p.indexId===index.value):[];
 const total=state.total;
 return '已有同产品 '+same.length+' 项持仓；'+(mapped?'同指数已登记市值 ¥ '+decimal(peers.reduce((n,p)=>n+(p.marketValue||0),0))+(total>0?'，占投资持仓 '+(peers.reduce((n,p)=>n+(p.marketValue||0),0)/total*100).toFixed(1)+'%':''):'指数归属待核实，无法合并重复配置')+'。'+(!state.valuationComplete?'部分市值未知。':'')+'实际买入须在规则卡中继续检查金额、投入额度与组合上限。';
}
