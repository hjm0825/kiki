import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

const window={}
vm.runInNewContext(readFileSync(new URL('../desktop/module-evidence.js',import.meta.url),'utf8'),{window})

function sample(){
  const run_id='a'.repeat(32),sha='b'.repeat(64),ego='Ego_001'
  const campaign='p2-product-probe-unit'
  const meta={version:'P2.0.0',controller_version:'C1.0.0',ego,slot:1,repeat:1,case_id:'test',
    condition_hash:sha,acceptance:false,complete:true,build:sha}
  const parameters={lookahead_base:.6,lookahead_time:.8,lookahead_max:2.5,
    speed_kp:.55,speed_ki:.25,throttle_limit:.15,steer_rate:1}
  const planning={role:'planning',version:meta.version,candidate:true,build_sha256:sha}
  const control={role:'control',version:meta.controller_version,frozen:true,build_sha256:sha,
    parameter_sha256:sha,effective_parameters:parameters,
    engineering_edit:{profile_sha256:sha,parameters_sha256:sha}}
  const member=(identity,pid)=>({identity,pid,role:identity.role,token:run_id,manifest_digest:sha})
  const receipt={protocol:'S-native-modules-v1',campaign,run_id,request_id:'c'.repeat(32),
    profile_sha256:sha,case_sha256:sha,origin_sha256:sha,record_sha256:sha,package_sha256:sha}
  const data={...meta,run_id,frames:1,last_ms:0,
    proof:{campaign,input_digest:sha,module_receipt:receipt,tracker_readback:{
      parameters_sha256:sha,frames:1,controller_pid:11,planner_pid:12,accepted_frames:1,tracker_frames:0,first_rejected:null}},
    members:{planning:member(planning,10),control:member(control,11)},
    module_profile:{ego,scene_id:42,revision:2,schema:1,slot:1,parameters,speed:'envelope.v1',
      planner_sha256:sha,control_sha256:sha,parameter_sha256:sha,
      config_sha256:sha,source_scene_sha256:sha},
    witnesses:[{ms:0,planner_pid:12,controller_pid:11,tracker_executed:false,
      receipt:{header:{instance:run_id,context:{ego,task:run_id},stamp_ms:0}}}]}
  const item={...meta,run_id,campaign,engineering:true}
  const run={run_id,ego,status:'complete',frame_count:1,first_ms:0,last_ms:0,sdk_members:{planning,control}}
  return {proof:data.proof,check:()=>window.t100ModuleEvidence.verifyLoaded(data,item,run,meta)}
}

test('仅核实匹配本次工作台来源的工程实装',()=>{
  const {check,proof}=sample()
  check()
  const receipt=proof.module_receipt
  delete proof.module_receipt
  assert.throws(check,/仅可回放/)
  for(const key of ['campaign','run_id','request_id','profile_sha256','origin_sha256','package_sha256','protocol']){
    proof.module_receipt={...receipt,[key]:''}
    assert.throws(check)
  }
})

test('逐拍控制参数必须匹配当前进程、帧数与本次编辑',()=>{
  for(const bad of [{frames:2},{controller_pid:12},{planner_pid:10},{planner_pid:33},
    {accepted_frames:-1},{tracker_frames:2},{tracker_frames:true},{parameters_sha256:'0'.repeat(64)}]){
    const {check,proof}=sample()
    Object.assign(proof.tracker_readback,bad)
    assert.throws(check)
  }
  const {check,proof}=sample()
  delete proof.tracker_readback
  assert.throws(check)
})

test('首次拒绝必须属于实收帧且不能与全接受回执并存',()=>{
  const first={ms:0,reason:'c1_lease_expired_or_withheld',lease_gap_s:2.228}
  const {proof,check}=sample()
  const trace=proof.tracker_readback
  trace.first_rejected=first
  assert.throws(check)
  trace.accepted_frames=0
  assert.doesNotThrow(check)
  for(const bad of [{ms:50},{ms:1},{reason:''},{lease_gap_s:false},{lease_gap_s:Infinity},{lease_gap_s:-1}]){
    trace.first_rejected={...first,...bad}
    assert.throws(check)
  }
  trace.first_rejected=null
  assert.throws(check)
})
