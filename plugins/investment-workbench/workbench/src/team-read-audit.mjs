export function readReuseAudit(events,tasks){
 const roles=new Map(tasks.map(t=>[t.id,t.role])),previous=new Map(),pending=new Map(),details=[];
 for(const event of events){
  const data=event.data||{},call=data.callId;
  if(event.kind==='tool_completed'||event.kind==='tool_failed'){
   const prior=pending.get(call);
   if(prior){prior.outcome=event.kind==='tool_completed'?'ok':'failed';pending.delete(call);}
   continue;
  }
  if(event.kind!=='tool_started'||!['team_read','research_read','research_fetch'].includes(data.name))continue;
  const key=JSON.stringify([data.name,Object.entries(data.arguments||{}).sort(([a],[b])=>a.localeCompare(b))]);
  const history=previous.get(key)||[],row={seq:event.seq,task:event.task_id,outcome:'pending'};
  if(history.length){
   const successes=history.filter(p=>p.outcome==='ok');
   let category;
   if(!successes.length)category=history.some(p=>p.outcome==='pending')?'in_flight':'retry_after_failure';
   else if(successes.some(p=>p.task===row.task))category='within_task';
   else if(roles.get(row.task)==='risk')category='independent_read';
   else if(data.name==='research_fetch')category='check_freshness';
   else category='shared_page';
   details.push({seq:event.seq,previousSeq:history.at(-1).seq,taskId:row.task,name:data.name,category,row});
  }
  history.push(row);previous.set(key,history);if(call)pending.set(call,row);
 }
 const counts={};
 for(const d of details){
  if(d.row.outcome==='failed'&&!['retry_after_failure','in_flight'].includes(d.category))d.category='failed_read';
  d.outcome=d.row.outcome;delete d.row;
  counts[d.category]=(counts[d.category]||0)+1;
 }
 return {counts,details};
}
