import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const context={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/sequence-review.js',import.meta.url),'utf8'),context)
const {verify}=context.window.t100SequenceReview
const h='c'.repeat(64),run_id='1'.repeat(32)
function example(){
  const names=['lead_mps','ego_mps','clearance_m','longitudinal_m','accel_mps2',
    'ld_mps','original_mps','limited_mps','behavior_mps','terminal_s_m','lp_first_mps','lp_peak_mps','lp_last_mps',
    'target_mps','requested_throttle','requested_brake','applied_source_ms','applied_throttle','applied_brake',
    'travel_m','holding','c1_stopped','feedback_stopped','accepted','tracker','lead_zero_elapsed_ms','c1_stationary_ms',
    'projected_lead_mps','available_m','headway_s','guard_mps','path_m','approach_mps']
  const meta={slot:2020,repeat:1,case_id:'case',condition_hash:h,variant:'S04',layer:'核心',ego:'Ego_001',
    complete:true,version:'P2.0.0',controller_version:'C1.0.0',acceptance:false,build:h}
  const run={...meta,run_id,first_ms:0,last_ms:150000,engineering:true,sequence_review:true,status:'complete'}
  const samples=Array.from({length:3001},(_,i)=>i?
    [1,1,2.5,2.5,i===1?20:0,1.5,1,1,1,1.5,.87,.87,0,.87,0,0,(i-1)*50,0,i===1?1:0,.05,
     false,false,false,true,true,null,0,1,1.5,1.5,3,1.5,.87]:
    [1,0,5,5,0,null,null,null,null,null,null,null,null,null,0,1,null,null,null,null,
     false,false,false,true,false,null,0,null,null,null,null,null,null])
  const segments=[{phase:'entry',start_ms:0,end_ms:19950,samples:400},
    {phase:'bend',start_ms:20000,end_ms:43550,samples:472},{phase:'exit',start_ms:43600,end_ms:150000,samples:2129}]
  const window={kind:'curve',leader:'3221225473',lead_segments:segments,ego_segments:structuredClone(segments),
    frames:3001,observed_ms:150000,follow_samples:3000,hold_frames:0,tracker_frames:3000,applied_pairs:3000,
    min_clearance_m:2.5,min_longitudinal_m:2.5}
  const archive=Object.fromEntries(['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json',
    'manifest.json','sdk-members.json','route.json','sdk-execution.json'].map(k=>[k,h]))
  const item={...meta,run_id,passed:false,recomputed:true,verdict:'工程实录 · 缺证',reason:'展示夹具',
    evidence:{archive,review:{mode:'engineering-only',freeze_sha256:h,case_sha256:h,
      sources:{'sequence_follow.py':h,'follow_route.py':h,'sequence_report.py':h}}},
    obligations:{events:{timed_follow:window}}}
  const audit={ok:true,issues:[],accepted_frames:3001,checked_frames:3001,native_frames:3001,
    unconfirmed_frames:0,applied_pairs:3000,tracking_frames:3000}
  const data={...meta,run_id,scope:'engineering_sequence_only',clause:'Q22.7',verdict:item.verdict,reason:item.reason,
    expected_ms:150000,last_ms:150000,passed:false,reviewed:true,step_ms:50,names,samples,
    outcome:{status:'observed_follow',measured_stop:false,arrived:false,collision:false},
    audit,window:structuredClone(window),increments:[],
    proof:{freeze:h,dispatch:h,case:h,permit:h,report:h,route:h,reviewer:h,presentation:h,archive:structuredClone(archive)}}
  return {data,run,item,meta}
}

test('curve presentation retains an engineering verdict and original condition',()=>{
  const {data,run,item,meta}=example()
  assert.equal(verify(data,run,item,meta),data)
})
test('a changed route, admission or review source is rejected',()=>{
  for(const change of [d=>d.proof.route='0'.repeat(64),d=>d.acceptance=true,d=>d.proof.archive['route.json']='a'.repeat(64),
    d=>d.slot++,d=>d.reviewed=false,d=>d.outcome.measured_stop=true,d=>d.ego='Ego_002']){
    const {data,run,item,meta}=example()
    change(data)
    assert.throws(()=>verify(data,run,item,meta))
  }
})
test('an action applied in the same tick, false stop or incorrect speed layer is rejected',()=>{
  for(const [key,value] of [[16,100],[17,.1],[21,true],[19,-1],[5,2],[7,2],[12,.1],[29,1.8],[32,1]]){
    const {data,run,item,meta}=example()
    data.samples[2][key]=value
    assert.throws(()=>verify(data,run,item,meta))
  }
})
test('no complete interval can be inferred from an end frame or shortened phases',()=>{
  for(const change of [d=>d.samples.pop(),d=>d.window.ego_segments[1].samples--,d=>d.audit.checked_frames--]){
    const {data,run,item,meta}=example()
    change(data)
    assert.throws(()=>verify(data,run,item,meta))
  }
})
