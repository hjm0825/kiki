import {document} from './team-domain.mjs';
import {holdingActionGaps} from './holding-brief.mjs';

// Older immutable reports carry these conditions in prose. Project only their own
// statements and snapshot. Never amend the report or fetch a newer observation here.
export function legacyDisplayConditions(db, state) {
 const card=state.newsDashboard?.actionCheck;
 if(!card?.finalId)return state;
 if(card.actionGaps)card.actionGaps=holdingActionGaps(card.actionGaps);
 if(card.industryId||card.revision)return state;
 const run=db.get('team_run',card.runId);
 if(run?.intent!=='holding_check')return state;
 const report=document(db,card.finalId);
 if(!report||Array.isArray(report.body.actionGaps))return state;
 const positions=run.snapshot?.positions||[],plan=run.snapshot?.currentPlan;
 const valid=new Set([...positions,...(plan?.lines||[])].map(p=>p.code));
 const gaps=[...(card.actionGaps||[])];
 const append=(quote,codes,refs)=>{
  if(!quote?.trim()||!codes.length||gaps.some(g=>g.question===quote))return;
  gaps.push({code:codes.join('、'),question:quote,deadline:'该次报告',consequence:'',evidenceIds:[report.id,...refs]});
 };
 const codesIn=text=>[...new Set((text.match(/\b\d{6}\b/g)||[]).filter(code=>valid.has(code)))];
 for(const check of report.body.professionalChecks||[]){
  if(check.key==='reassessment')append(check.finding,codesIn(check.finding),check.evidenceIds||[]);
 }
 // Keep entire sentences including the exception or conjunction after a semicolon.
 for(const paragraph of String(report.body.body||'').split(/\r?\n/)){
  let scope=codesIn(paragraph);
  for(const part of paragraph.match(/[^。！？]+[。！？]?/g)||[]){
   const sentence=part.replace(/^\s*[|*-]+\s*|\s*\|\s*$/g,'').trim();
   const named=codesIn(sentence);
   if(named.length)scope=named;
   if(/若|只[有在]|一旦|下期前|下次.{0,10}前|修改截止前/.test(sentence)&&/复核|核实|提前查|暂停|赎回|停投|单列|受理/.test(sentence)){
    // Tables can put the fund and valuation in preceding cells.
    const quoted=sentence.includes('|')?sentence.slice(sentence.lastIndexOf('|')+1).trim():sentence;
    append(quoted.replace(/\*\*/g,''),scope,[]);
   }
  }
 }
 card.actionGaps=holdingActionGaps(gaps,positions,plan);
 return state;
}
