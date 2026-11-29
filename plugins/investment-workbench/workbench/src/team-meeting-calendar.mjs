import {activeProfile} from './local-profile.mjs';
import path from 'node:path';
import {id,now} from './core.mjs';
import {documents,saveDocument,recordEvent} from './team-domain.mjs';

// The research watch identifies the issuer and the existing holding observation.
// Meeting dates and proposals must come from newly checked issuer disclosures.
function meetingWatches(db,items){
 const prior=documents(db,{kind:'issuer_meeting_calendar',limit:500});
 const result=new Map();
 for(const item of items){
  const sources=[...(item.issuerWatches||[]),...prior.filter(doc=>doc.body.observationId===item.id).map(doc=>doc.body)];
  for(const row of sources){
   if(!/^\d{6}$/.test(row.issuer)||!row.name)continue;
   result.set(item.id+'/'+row.issuer,{fund:item.entity,observationKey:item.sourceKey,issuer:row.issuer,name:row.name});
  }
 }
 for(const watch of activeProfile().issuerWatches){
  const target=items.find(o=>o.entity===watch.fund&&o.sourceKey===watch.observationKey);
  if(target)result.set(target.id+'/'+watch.issuer,watch);
 }
 return [...result.values()];
}

export async function readMeetingCalendars(runtime,run,items,asOf,signal){
 const result=[];
 if(run.workflowVersion<6||run.intent!=='holding_check')return result;
 for(const watch of meetingWatches(runtime.db,items)){
  const target=items.find(o=>o.entity===watch.fund&&o.sourceKey===watch.observationKey);
  if(!target)continue;
  const entity=run.id+'/'+target.id+'/'+watch.issuer;
  const previous=documents(runtime.db,{kind:'issuer_meeting_calendar',entity,limit:1})[0];
  if(previous?.body.asOf===asOf&&previous.body.complete){result.push(previous);continue;}
  const taskId=id(),callId=id(),directory=path.join(runtime.directory,run.id,taskId);
  const start=new Date(Date.parse(asOf)-90*86400000).toISOString().slice(0,10);
  const args={code:watch.issuer,start,end:asOf,scope:'meeting_notices'},name='research_company_announcements',began=Date.now();
  const key={observationId:target.id,asOf,issuer:watch.issuer,name:watch.name,start};
  recordEvent(runtime.db,run.id,taskId,'tool_started',{callId,name,arguments:args});
  let tools;
  try{
   tools=await runtime.toolsFactory({directory,sourceAccess:runtime.sourceAccessFor(run.id),signal});
   const response=await tools.handle(name,args);
   const refs=runtime.archiveToolManifest(run,{id:taskId},directory,tools.manifest());
   const meetings=(response.documentsComplete?response.meetings||[]:[]).map(m=>{
    const documentId=refs.get(m.sourceId);
    if(!documentId)throw Error('会议日期缺少对应归档原件');
    return {...m,documentId,issuerName:watch.name};
   });
   const raw=saveDocument(runtime.db,'tool_result',taskId,{callId,name,arguments:args,result:response,directory});
   recordEvent(runtime.db,run.id,taskId,'tool_completed',{callId,name,documentId:raw.id,durationMs:Date.now()-began});
   const complete=response.listingComplete&&response.documentsComplete&&!response.needsReview?.length;
   const calendar=saveDocument(runtime.db,'issuer_meeting_calendar',entity,{...key,complete,meetings,catalogId:refs.get(response.sourceId),toolResultId:raw.id,missing:response.missing,needsReview:response.needsReview,checkedAt:now()});
   result.push(calendar);
  }catch(e){
   signal?.throwIfAborted();
   if(tools)runtime.archiveToolManifest(run,{id:taskId},directory,tools.manifest());
   recordEvent(runtime.db,run.id,taskId,'tool_failed',{callId,name,error:e.message,durationMs:Date.now()-began});
   result.push(saveDocument(runtime.db,'issuer_meeting_calendar',entity,{...key,complete:false,meetings:[],error:e.message,checkedAt:now()}));
  }
 }
 return result;
}

export function retainMeetingNodes(check,calendars){
 const related=calendars.filter(c=>c.body.observationId===check.id);
 if(!related.length)return check;
 const nodes=related.flatMap(c=>c.body.meetings);
 if(check.status==='closed'||!nodes.length)return {...check,meetingNodes:[]};
 const parts=[check.nextEvent||''];
 for(const n of nodes){
  const localDate=Number(n.date.slice(5,7))+'月'+Number(n.date.slice(8))+'日';
  if(!parts.some(t=>(t.includes(n.date)||t.includes(localDate))&&t.includes(n.issuerName.slice(0,2))&&/表决|审议|股东会/.test(t)&&/分配|分红|派息/.test(t)))
   parts.push(n.date+' '+n.issuerName+'股东会审议'+n.agenda+'。');
 }
 if(nodes.length&&!/决议|表决结果/.test(parts.join(' ')))parts.push('会后查表决结果。');
 if(nodes.length&&!/实施公告|核实施和/.test(parts.join(' ')))parts.push('若通过，再核实施公告。');
 if(nodes.length&&!/(?:现金|实际|A股).{0,6}(?:发放|派付|支付)日/.test(parts.join(' ')))parts.push('核对实际发放日。');
 const dates=[check.nextDate,...nodes.map(n=>n.date)].filter(Boolean).sort();
 return {...check,nextDate:dates[0],nextEvent:parts.filter(Boolean).join(' '),meetingNodes:nodes,evidenceIds:[...new Set([...check.evidenceIds,...nodes.map(n=>n.documentId)])]};
}
