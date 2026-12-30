import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const context={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/follow-review.js',import.meta.url),'utf8'),context)
const {verify,link}=context.window.t100FollowReview
const id='2'.repeat(32),h='a'.repeat(64)
const copy=v=>JSON.parse(JSON.stringify(v))

// Structural presentation fixture only. It is never written to a recording.
function example(){
  const meta={slot:1891,repeat:1,ego:'Ego_001',variant:'S04',layer:'核心',case_id:'single',condition_hash:h,
    version:'P2.0.0',controller_version:'C1.0.0',build:h,complete:true,acceptance:false}
  const run={...meta,run_id:id,engineering:true,follow_review:true,status:'complete',first_ms:0,last_ms:90000}
  const samples=[]
  for(let i=0;i<=1800;i++){
    const old=samples.at(-1)
    const lead=1-.005*Math.min(100,Math.max(0,i-800))
    const ego=Math.min(1,i/40)-.005*Math.min(100,Math.max(0,i-802))
    const gap=i?old[2]+.05*(old[0]-(old[1]+ego)/2):5
    samples.push([lead,ego,gap,i?20*(ego-old[1]):0])
  }
  const motion=i=>({ms:i*50,lead_mps:samples[i][0],ego_mps:samples[i][1],gap_m:samples[i][2],
    accel_mps2:samples[i][3],target_mps:i<=801?1:.99,seq:i+1,grant:2,brake:i>=802?.1/3:0,throttle:0})
  const change={ms:40050,end_ms:45000,until_exclusive_ms:90050,sign:-1,from_mps:1,to_mps:.5,
    before_mps:1,already:false,simultaneous:false,response_ms:40100,applied_ms:40150,decision_lag_ms:50,
    lag_ms:100,grant:2,receipt_sequence:803,target_mps:.99,speed_before_mps:1,speed_after_mps:.995,
    min_gap_m:Math.min(...samples.slice(801).map(s=>s[2]))}
  const segment={prior:motion(800),onset:motion(801),command:motion(802),observed:motion(803),strengthening:null,
    delivery:{source_ms:40100,received_ms:40150,request_sequence:803,brake:.1/3,throttle:0}}
  const window={frames:1801,observed_ms:90000,tail_ms:10000,follow_samples:1800,first_follow_ms:50,leader:'3221225494',
    distance_trigger_ms:40000,changes:[change],cruise_limit_mps:1.2,road_limit_mps:1.5,stable_since_ms:45100,
    min_gap_m:5,max_gap_m:Math.max(...samples.map(x=>x[2])),max_speed_mps:1,final_lead_mps:.5,
    tail_mean_gap_m:samples.at(-1)[2],tail_mean_speed_mps:.5,tail_gap_std_m:0,tail_speed_std_mps:0,
    tail_speed_error_max_mps:0,min_accel_mps2:-.1,max_accel_mps2:.5,peak_abs_jerk_mps3:10}
  const archive=Object.fromEntries(['history.db','diagnostics.blocks','sdk.blocks','audit.json','sdk-members.json',
    'trigger.json','manifest.json','route.json','sdk-execution.json'].map(key=>[key,h]))
  const data={...meta,scope:'engineering_follow_only',run_id:id,clause:'Q22.3',step_ms:50,last_ms:90000,
    verdict:'工程实录 · 缺证',reason:'example',at_ms:90000,passed:false,window,samples,segments:[segment],
    outcome:{status:'observed_follow',reason:'follow_window_complete',collision:false,arrived:false,measured_stop:false},
    audit:{ok:true,checked_frames:1801,native_frames:1801,accepted_frames:1801,tracking_frames:1800,
      applied_pairs:1800,unconfirmed_frames:0,issues:[]},
    proof:{freeze:h,case:h,dispatch:h,permit:h,reviewer:h,presentation:h,archive}}
  const item={...meta,run_id:id,engineering:true,passed:false,recomputed:true,at_ms:90000,
    verdict:data.verdict,reason:data.reason,
    obligations:{events:{timed_follow:copy(window),speed_changes:[copy(change)],leader:window.leader,distance_trigger_ms:40000}},
    evidence:{archive:copy(archive),review:{mode:'engineering-only',freeze_sha256:h,case_sha256:h,sources:{'traffic_window.py':h}}}}
  return {data,run,item,meta}
}
function check({data,run,item,meta}){return verify(data,run,item,meta)}

test('one measured interval retains both the command and the following applied sample',()=>{
  const e=example()
  assert.equal(check(e),e.data)
  assert.equal(e.data.segments[0].observed.ms,40150)
  assert.equal(e.data.passed,false)
})

test('wrong slot, evaluator, archive, occurrence or grade cannot drive a link',()=>{
  for(const edit of [
    x=>x.run.run_id='0'.repeat(32),x=>x.run.follow_review=1,x=>x.item.passed=true,x=>x.data.passed=true,
    x=>x.item.condition_issue='changed',x=>x.item.recomputed=false,x=>x.item.at_ms=50,
    x=>x.meta.slot=1930,x=>x.meta.controller_version='C1.0.1',x=>x.data.outcome.arrived=true,
    x=>x.data.clause='Q22.7',x=>x.data.proof.archive['sdk.blocks']='b'.repeat(64),
    x=>x.item.evidence.review.sources['traffic_window.py']='c'.repeat(64),
    x=>x.item.evidence.review.case_sha256='e'.repeat(64),x=>x.data.audit.applied_pairs--,
    x=>x.data.window.changes[0].response_ms=null,x=>x.item.obligations.events.speed_changes=[]
  ]){
    const e=example()
    edit(e)
    assert.throws(()=>check(e),undefined,String(edit))
  }
})

test('broken chart samples, fabricated causal pairs and changed tail data are rejected',()=>{
  for(const edit of [
    d=>d.samples.pop(),d=>d.samples[300][0]=NaN,d=>d.samples[400][1]=1.51,
    d=>d.samples[401][2]=.09,d=>d.samples[1600][2]+=.1,d=>d.samples[802][3]=.05,
    d=>d.segments[0].delivery.brake=1,d=>d.segments[0].delivery.source_ms=40050,
    d=>d.segments[0].delivery.received_ms=40100,d=>d.segments[0].command.seq--,
    d=>d.segments[0].command.target_mps=1,d=>d.segments[0].observed.ms+=50,
    d=>d.segments[0].strengthening={scope:'observed_brake_increase'}
  ]){
    const e=example()
    edit(e.data)
    assert.throws(()=>check(e),undefined,String(edit))
  }
})

test('a missing evidence flag, historical data, or official campaign never adds the engineering pane',()=>{
  const {run}=example()
  for(const [historical,r] of [[true,run],[false,{...run,engineering:false}],[false,{...run,follow_review:undefined}]]){
    assert.equal(link({ui:{historical},button(){assert.fail()}},{},r,()=>assert.fail()),undefined)
  }
})
