import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {test} from 'node:test'
import assert from 'node:assert/strict'

const page={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/speed-timeline.js',import.meta.url),'utf8'),page)
const {verify,link}=page.window.t100SpeedTimeline

const id='b'.repeat(32), hash='c'.repeat(64)
function specimen(mode='switch'){
  const profile='P2-speed-'+mode+'-v1'
  const handover=mode==='switch'?'switched':mode==='reject'?'retained':null
  const binding={slot:1,repeat:1,case_id:'S01-1',condition_hash:hash,complete:true,layer:'新增'}
  const meta={...binding,acceptance:false,ego:'Ego_001',version:'P2.0.0',controller_version:'C1.0.0',build:hash}
  const run={speed_profile:profile,speed_review:true,engineering:true,run_id:id,status:'complete',
    first_ms:0,last_ms:8000,frame_count:161,ego:meta.ego}
  const p={verified:true,engineering:true,clock:'sim_ms',profile,run_id:id,cause:'lp_speed_handover',credit_ms:0,
    case_sha256:hash,planner_build_sha256:hash,worker_generation:1,prior_grant:2,revoked_grant:3,resume_grant:4,
    planner_instance:id+'/11/555',worker_instance:id+'/12/555',controller_instance:id+'/13/555',
    pause_ms:5000,first_zero_ms:5700,first_c1_stopped_ms:6700,nav_held_ms:6750,first_resume_ms:6800,
    first_resume_applied_ms:6850,first_motion_over_005_ms:7050,response_ms:250,raw_wait_ms:1800,intervals:36,
    deceleration_ms:700,standstill_confirmation_ms:1000,receipt_to_held_ms:50,held_to_resume_ms:50,
    motion_threshold_mps:.05,resume_instance:mode==='switch'?2:1,
    resume_speed:['switch','capped'].includes(mode)?'envelope.capped.v1':'envelope.v1',handover}
  const events={profile,engineering:true,prior_grant:3,current_grant:4,
    pause_ms:5000,held_ms:6750,resume_ms:6800,measured_resume_ms:7050}
  if(handover)events.handover={outcome:handover,worker_instance:p.worker_instance,active:{instance:p.resume_instance}}
  const archive=Object.fromEntries(['manifest.json','sdk.blocks','history.db','route.json',
    'sdk-members.json','sdk-execution.json','audit.json'].map(k=>[k,hash]))
  const review={mode:'engineering-only',freeze_sha256:hash,case_sha256:hash,
    sources:{'speed_pause.py':hash,'assessment.py':hash}}
  const item={...binding,run_id:id,supplement:profile,engineering:true,recomputed:true,passed:false,
    verdict:'工程实录 · 缺证',metrics:{wait:{verdict:'缺证',value:1.8,unit:'s',samples:160,ms:8000,reason:'未区分'}},
    obligations:{events},evidence:{speed_pause:p,review,archive,events:{command:5000,c1_stopped:6700,resumed:7050,arrived:8000}}}
  return {item,run,meta,p}
}
test('seven native instants keep the raw wait; switch, reject and constant speed remain distinct',()=>{
  for(const m of ['switch','reject','native','capped']){
    const s=specimen(m),{item,run,meta}=s,raw=JSON.stringify(s)
    const result=verify(item,run,meta)
    assert.deepEqual(Array.from(result.rows,r=>r[1]),[5000,5700,6700,6750,6800,6850,7050])
    assert.equal(result.grade.verdict,'缺证')
    assert.equal(JSON.stringify(s),raw)
    item.metrics.wait.verdict='失败'
    item.verdict='工程实录 · 失败'
    assert.equal(verify(item,run,meta).grade.verdict,'失败')
  }
})
test('no link without an explicit closed engineering review',()=>{
  const {run}=specimen()
  assert.equal(link({ui:{historical:true}},null,run),undefined)
  assert.equal(link({ui:{}},null,{...run,speed_review:false}),undefined)
  assert.equal(link({ui:{}},null,{...run,speed_profile:'constructor'}),undefined)
})
test('reject stale identity, missing evidence, timing edits, wrongly credited waits and fabricated switches',()=>{
  for(const change of [s=>s.item.run_id='other',s=>s.meta.build='a'.repeat(64),s=>s.run.frame_count=160,
    s=>s.item.passed=true,s=>s.item.scope_issue='错配',s=>s.item.receipt_issue='未知',s=>s.item.recomputed=false,
    s=>s.meta.acceptance=true,s=>s.run.speed_review=1,s=>s.run.condition_issue='未知',s=>s.p.verified=false,
    s=>s.p.case_sha256='d'.repeat(64),s=>s.p.worker_instance=s.p.controller_instance,s=>s.p.worker_generation=2,
    s=>s.p.credit_ms=50,s=>s.p.intervals=35,s=>s.p.raw_wait_ms=1750,s=>s.p.resume_grant=3,
    s=>s.p.first_resume_applied_ms=6800,s=>s.p.first_resume_ms=6850,s=>s.p.first_zero_ms=5701,
    s=>s.p.first_motion_over_005_ms=7000,s=>s.p.first_c1_stopped_ms=6650,s=>s.p.nav_held_ms=6800,
    s=>s.p.resume_instance=1,s=>s.p.handover='retained',s=>s.item.obligations.events.handover.active.instance=1,
    s=>s.item.metrics.wait.value=0,s=>s.item.metrics.wait.verdict='通过',s=>s.item.evidence.events.resumed=null,
    s=>delete s.item.evidence.archive['route.json'],s=>delete s.item.evidence.review.sources['speed_pause.py']]){
    const s=specimen()
    change(s)
    assert.throws(()=>verify(s.item,s.run,s.meta),String(change))
  }
})
