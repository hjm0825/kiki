// Role inputs are projections of authoritative facts, never recursive runtime snapshots.
const pick=(value,keys)=>Object.fromEntries(keys.filter(k=>value?.[k]!==undefined).map(k=>[k,value[k]]));
const omitted=new Set(['reports','activeRuns','snapshot','newsDashboard','latestDraftPlan','policyReferencedPlan','review','reviews','history','adoption','conclusion','opinion','report','reportId','finalId','challenge','challengeId','researchSummary','draft','draftOnly']);
function facts(value){if(Array.isArray(value))return value.map(facts);if(!value||typeof value!=='object')return value;return Object.fromEntries(Object.entries(value).filter(([k])=>!omitted.has(k)).map(([k,v])=>[k,facts(v)]));}
export function factSnapshot(snapshot={}){
 const base=pick(snapshot,['businessDate','timeZone','revision','positions','total','valuationComplete','profitComplete','unrealized','realized','dividends','disciplines','disciplinePolicy','disciplineLedger','disciplineCheck','holdingBrief','evidenceDocumentId','recordEvidence']);
 base.positions=(snapshot.positions||[]).map(p=>facts(pick(p,['id','code','name','type','account','shareClass','indexId','indexVerified','source','sourceIds','sourceScreenId','asOf','shares','value','cost','platformProfit','quote','marketValue','unrealized','profitRate','observation','weight','valuationStatus'])));
 base.disciplines=(snapshot.disciplines||[]).map(p=>facts(pick(p,['id','positionId','code','hold','buy','pause','resume','sell','dividendMode','sourceIds','version','updatedAt'])));
 const originalPlan=snapshot.currentPlan||snapshot.monthly?.plan;
 const plan=originalPlan?{...originalPlan,lines:(originalPlan.lines||[]).map(l=>pick(l,['id','allocationKind','type','positionId','code','name','amount','entryConditions','pauseConditions','resumeConditions','exitConditions','notes','executionStatus','dividendMode']))}:null;
 return {...facts(base),currentPlan:plan?{...facts(pick(plan,['id','version','monthlyBudget','investmentDay','nonTradingDayPolicy','lines','executionEnabled','effectiveFrom','confirmedAt','status'])),status:'confirmed_effective',state:'confirmed_effective'}:null,decisions:(snapshot.decisions||[]).map(d=>facts(pick(d,['id','status','instrument','positionId','code','action','quantity','unit','executed','remaining','executionCondition','nodes','adoptedAt','created','userText']))),monthly:snapshot.monthly?{execution:facts(snapshot.monthly.execution||[])}:null};
}
export function roleContext(context={}, {independentPrior=false}={}){
 if(independentPrior){
  const safe=pick(context,['request','targets','instruments','scopeNote','asOf','node','independentPrior','marketData']);
  return {...safe,snapshot:factSnapshot(context.snapshot),dependencies:[],baselines:(context.baselines||[]).map(d=>({id:d.id,asOf:d.body?.asOf||d.asOf,targets:d.body?.targets||d.targets,evidenceIds:d.body?.evidenceIds||d.evidenceIds||[]})),currentEvidence:(context.currentEvidence||[]).map(d=>pick(d,['documentId','sourceId','url','retrievedAt','kind'])),currentSourceFacts:(context.currentSourceFacts||[]).map(n=>pick(n,['eventKey','date','fact','codes','sources']))};
 }
 return {...context,...(context.snapshot?{snapshot:factSnapshot(context.snapshot)}:{})};
}
export function independentDocument(doc){
 if(doc.kind==='confirmed_snapshot')return {...doc,body:factSnapshot(doc.body)};
 if(doc.kind==='user_preference')return {...doc,body:pick(doc.body,['userText','context','code'])};
 if(doc.kind==='legacy_research')return {...doc,body:{manifestPath:doc.body.manifestPath,manifest:pick(doc.body.manifest,['sources','calculations'])}};
 if(doc.kind==='confirmed_baseline')return {...doc,body:factSnapshot(doc.body)};
 if(['legacy_confirmation','legacy_ledger_event'].includes(doc.kind))return {...doc,body:facts(pick(doc.body,['id','at','date','userText','conversationId','messageId','rows','positions','trades','plan','policy']))};
 return doc;
}
