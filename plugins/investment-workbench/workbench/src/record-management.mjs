import {assert,hash,id,now,identity} from './core.mjs';
const active=j=>['queued','running'].includes(j.status);
const jobNames={assistant:'投资助手对话',research:'持仓与产品研究',review:'投资复盘',screen_research:'筛选候选研究',extract_positions:'持仓截图识别',extract_trades:'交易凭证识别',extract_screen:'筛选要求识别'};
function deletionPlan(db,kind,targetId){
 assert(['position','job'].includes(kind),'不支持删除此类记录');
 const target=db.get(kind,targetId);assert(target,'记录不存在或已删除');
 const records=[{kind,data:target}];let settingsChange=null;
 if(kind==='position'){
  const trades=db.list('trade').filter(r=>r.positionId===targetId),tradeIds=new Set(trades.map(r=>r.id));
  for(const k of ['trade','rule','task','report','quote_history','review','metrics','quote','take_profit_cycle','take_profit_close','discipline_latch']){
   for(const row of db.list(k))if(row.positionId===targetId||(['metrics','quote'].includes(k)&&row.id===targetId)||(k==='review'&&tradeIds.has(row.tradeId)))records.push({kind:k,data:row});
  }
  const before=db.get('settings','main');
  if(before){const limits=(before.limits||[]).flatMap(l=>l.scope==='position'&&l.key===targetId?[]:l.scope==='strategy'&&l.members?.includes(targetId)?(l.members.length>1?[{...l,members:l.members.filter(x=>x!==targetId)}]:[]):[l]);if(hash(limits)!==hash(before.limits||[]))settingsChange={before,after:{...before,limits}};}
 }else if(target.kind==='assistant'){
  for(const child of db.list('job').filter(j=>j.input?.assistantAction?.jobId===targetId))records.push({kind:'job',data:child});
 }
 assert(!records.some(r=>r.kind==='job'&&active(r.data)),'请先停止正在运行的任务，再删除记录');
 const counts={};for(const r of records)counts[r.kind]=(counts[r.kind]||0)+1;
 return {kind,targetId,name:kind==='position'?target.name:jobNames[target.kind]||'分析记录',account:target.account||'',code:target.code||'',created:target.created||'',counts,settingsChanged:!!settingsChange,records,settingsChange};
}
function idle(db){assert(!db.list('job').some(active),'请先结束正在运行的分析，再删除或恢复记录');}
export function previewDeletion(db,kind,targetId){
 const plan=deletionPlan(db,kind,targetId),{records,settingsChange,...summary}=plan;
 const preview={...summary,id:id(),revision:db.revision(),fingerprint:hash(plan)};
 db.put('deletion_preview',preview);return preview;
}
export function confirmDeletion(db,previewId,confirmed){
 assert(confirmed===true,'请先核对并确认删除');
 return db.atomic(()=>{
  const preview=db.get('deletion_preview',previewId);assert(preview,'删除预览不存在，请重新操作');
  if(preview.deletedRecordId)return {id:preview.deletedRecordId,alreadyApplied:true};
  idle(db);assert(preview.revision===db.revision(),'账本已变化，请重新预览删除');
  const plan=preview.targetIds?batchJobDeletionPlan(db,preview.targetIds):deletionPlan(db,preview.kind,preview.targetId);assert(hash(plan)===preview.fingerprint,'记录已变化，请重新预览删除');
  const deleted={...plan,id:id(),deletedAt:now()};db.put('trash',deleted);
  for(const record of plan.records)db.db.prepare('DELETE FROM records WHERE kind=? AND id=?').run(record.kind,record.data.id);
  if(plan.settingsChange)db.put('settings',plan.settingsChange.after);
  db.put('deletion_preview',{...preview,deletedRecordId:deleted.id});
  db.audit('record_delete',preview.targetId,{trashId:deleted.id,kind:plan.kind,name:plan.name,account:plan.account,counts:plan.counts});
  return {id:deleted.id,name:plan.name,counts:plan.counts};
 });
}
export function restoreDeleted(db,trashId){
 return db.atomic(()=>{
  idle(db);const entry=db.get('trash',trashId);assert(entry,'已删除记录不存在或已经恢复');
  for(const r of entry.records){assert(!db.get(r.kind,r.data.id),'相同记录已存在，不能覆盖恢复');if(r.kind==='position')assert(!db.list('position').some(p=>identity(p)===identity(r.data)),'该账户已有同一产品，不能恢复为重复持仓');}
  if(entry.settingsChange)assert(hash(db.get('settings','main'))===hash(entry.settingsChange.after),'删除后仓位设置已变化，无法直接恢复原限制；请先核对设置');
  for(const r of entry.records)db.put(r.kind,r.data);
  if(entry.settingsChange)db.put('settings',entry.settingsChange.before);
  db.db.prepare('DELETE FROM records WHERE kind=? AND id=?').run('trash',trashId);
  db.audit('record_restore',entry.targetId,{trashId,kind:entry.kind,name:entry.name,counts:entry.counts});
  db.snapshot();return {restored:true,name:entry.name};
 });
}

function batchJobDeletionPlan(db,input){
 assert(Array.isArray(input)&&input.length>0&&input.length<=500,'请选择1至500条历史记录');
 assert(input.every(x=>typeof x==='string'&&x.length>0),'记录标识无效');
 const ids=[...new Set(input)].sort(),seen=new Set(),records=[],selected=[];
 for(const targetId of ids){
  const plan=deletionPlan(db,'job',targetId);
  selected.push({id:targetId,name:plan.name,created:plan.created});
  for(const r of plan.records){const key=r.kind+':'+r.data.id;if(!seen.has(key)){seen.add(key);records.push(r);}}
 }
 return {kind:'job',targetId:'batch:'+hash(ids),targetIds:ids,name:'批量删除 '+ids.length+' 条所选历史记录',account:'',code:'',created:'',selected,
  counts:{job:records.length},settingsChanged:false,settingsChange:null,records};
}
export function previewBatchJobDeletion(db,ids){
 const plan=batchJobDeletionPlan(db,ids),{records,settingsChange,...summary}=plan;
 const preview={...summary,id:id(),revision:db.revision(),fingerprint:hash(plan)};
 db.put('deletion_preview',preview);return preview;
}
