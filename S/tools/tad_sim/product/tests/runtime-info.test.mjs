import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {test} from 'node:test'
import assert from 'node:assert/strict'

const env={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/model.js',import.meta.url),'utf8'),env)
const M=env.window.t100ProductModel
function sample(){
  const task='e'.repeat(32), t=50, context={task,route:1,ego:'Ego_001'}
  const planner_instance=task+'/26/31'
  const plugins={behavior:{id:'p2.motion.v1'},path:{id:'offset.v1'},speed:{id:'envelope.v1'}}
  const installation={planner_instance,plugins}
  const active={trial:false,status:{ok:true},grant:2,instance:1,cycle:2,observation:2,state:'activated',
    ...Object.fromEntries(Object.entries(plugins).map(([k,x])=>[k,x.id])),stamp_ns:50000000,context}
  const composition={active,attempt:{...active},planner_instance,controller_instance:task+'/25/14',published:true}
  const tracks=['map','gp','ld','lp','c1'].flatMap(source=>['health','business'].map(track=>
    ({source,track,instance:task,usable:true,sequence:source==='c1'?1:2,reference:source==='c1'?'1':'2',
      source_ns:['ld','lp'].includes(source)?50000000:0,deadline_ns:100000000})))
  const feedback={tracks,context,grant:1,evaluated:true,health:{ok:true},business:{ok:true},evidence:{ok:true}}
  const decision={trajectory:{points:[{}]},permission:{grant:2,move:true,context,phase:'running',reason:'moving'},validation:{ok:true},
     product:{composition,feedback,ld:{source_ns:50000000,deadline_ns:100000000},
       lp:{source_ns:50000000,expires_ns:100000000,accepted:true,observation_sequence:2}}}
  const header={context,instance:task,source:'c1',stamp_ms:0,sequence:1,expires_ms:100}
  return {run:task,t,f:{failed:''},product:{installation},p:{decision,context,planner_pid:26,
    input:{receipt:{grant:1,accepted:true,header}},
    control:{receipt:{accepted:true,header:{...header,stamp_ms:t,sequence:2,expires_ms:150},grant:2},
       diagnostics:{controller_pid:25,request_seq:2,lease_received:true,lease_enabled:true,
         lease_reason:'accepted',authority_phase:'running',authority_reason:'moving'}}}}
}
test('five independent role pairs require live evidence, previous C1 and present NAV grants',()=>{
  const frame=sample(), r=M.runtimeInfo(frame)
  assert.equal(r.complete,true)
  assert.equal(r.rows.length,5)
  for(const patch of [
    x=>{x.t=100},
    x=>{x.run='wrong'},
    x=>{x.p.input.receipt.grant=2},
    x=>{x.p.input.receipt.accepted=false},
    x=>{x.p.input.receipt.header.instance='wrong'},
    x=>{x.p.decision.product.feedback.tracks[8].reference='2'},
    x=>{x.p.decision.product.feedback.tracks[9].sequence=3},
    x=>{x.p.decision.product.feedback.tracks[6].sequence=1},
    x=>{x.p.decision.product.feedback.tracks[7].source_ns=0},
    x=>{x.p.decision.product.feedback.tracks[5].deadline_ns+=1},
    x=>{x.p.control.diagnostics.controller_pid=28},
    x=>{x.p.decision.product.composition.attempt=null},
    x=>{x.p.decision.product.composition.attempt.instance=3},
    x=>{x.p.decision.product.composition.attempt.stamp_ns=0},
    x=>{x.p.decision.product.composition.attempt.trial=true},
    x=>{x.p.decision.product.composition.active.trial=true},
    x=>{x.p.decision.product.composition.active.grant=1},
    x=>{x.p.decision.product.composition.active.path='retired'},
    x=>{x.p.decision.product.feedback.tracks[4].deadline_ns=50000000},
    x=>{x.p.decision.product.feedback.tracks[4].instance='old'},
    x=>{x.p.decision.product.feedback.tracks[4].track='business'},
    x=>{x.p.decision.product.feedback.business.ok=false}
  ]){
    const copy=sample()
    patch(copy)
    assert.ok(M.runtimeInfo(copy).issue)
  }
})
function handover(fallback=false){
  const ctx=sample(), d=ctx.p.decision, c=d.product.composition, info=ctx.product.installation
  const a=c.active, base=info.plugins.speed
  const resumed={id:'envelope.capped.v1',api:'p2.speed/1',version:'1',parameters_sha256:'b'.repeat(64)}
  base.parameters_sha256='a'.repeat(64)
  info.planner={build_sha256:'c'.repeat(64)}
  ctx.speedProfile=fallback?'P2-speed-reject-v1':'P2-speed-switch-v1'
  info.resume_speed=resumed
  info.resume_minimum_m=fallback?80:0
  Object.assign(ctx.p.context,{stage:1})
  Object.assign(ctx.p.input.receipt,{accepted:true,stopped:true})
  ctx.p.input.stationary_ms=1150
  const failure=fallback?'capped_initialization_distance':''
  const chosen=fallback?base:resumed
  Object.assign(a,{instance:fallback?1:2,previous_instance:1,state:fallback?'continued':'activated',
    speed:chosen.id,speed_used:chosen.id,cycle:2,observation:2})
  c.attempt={...a}
  c.trial={...a,instance:2,trial:true,speed:resumed.id,speed_used:resumed.id,
    state:fallback?'rejected':'prepared',status:{ok:!fallback,reason:failure}}
  c.handover={candidate:structuredClone(c.trial),previous_speed:base.id,previous_grant:1,
    stationary_ns:1150000000,outcome:fallback?'retained':'switched'}
  d.product.lp_process_observed={pid:30,parent:26,start_ticks:42,same_image:true}
  d.product.lp.speed_algorithm=a.speed_used
  d.product.lp_instance={pid:30,parent:26,start_ticks:42,stage:1,route:1,task:ctx.run,reply_seq:2,
    worker_instance:ctx.run+'/30/42',speed:chosen.id,speed_parameters_sha256:chosen.parameters_sha256,
    planner_sha256:info.planner.build_sha256,last_active_instance:a.instance,online:true,slot_clock_ms:50,
    last_trial_seq:2,last_trial_peak_mps:.6,last_trial_speed:resumed.id,last_trial_instance:2,
    last_trial_activation_failure:failure}
  return ctx
}

test('only a fresh stopped resume with an independent worker can present an actual switch or fallback',()=>{
  for(const fallback of [false,true]){
    const x=handover(fallback)
    assert.equal(M.runtimeInfo(x).speed.id,fallback?'envelope.v1':'envelope.capped.v1')
    for(const alter of [
      ({p})=>p.input.stationary_ms=999,
      ({p})=>p.input.receipt.stopped=false,
      ({p})=>p.decision.product.lp_process_observed.parent=99,
      ({p})=>p.decision.product.lp_instance.last_trial_seq=1,
      ({p})=>p.decision.product.lp_instance.slot_clock_ms=0,
      ({p})=>p.decision.product.lp_instance.last_trial_peak_mps=.7,
      ({p})=>p.decision.product.lp_instance.speed_parameters_sha256='d'.repeat(64),
      ({p})=>p.decision.product.lp_instance.last_trial_activation_failure='pretend',
      ({p})=>p.decision.product.composition.handover.candidate.grant=3,
      ({p})=>p.decision.product.composition.handover.outcome=fallback?'switched':'retained',
      ({p})=>delete p.decision.product.composition.handover,
      ({product})=>delete product.installation.resume_speed
    ]){
      const other=handover(fallback)
      alter(other)
      assert.ok(M.runtimeInfo(other).issue,alter.toString())
    }
  }
})
test('a plan never substitutes for the matching C1 acceptance or a clear execution record',()=>{
  for(const fallback of [false,true]){
    assert.equal(M.runtimeInfo(handover(fallback)).control.confirmed,true)
    for(const alter of [
      x=>x.p.control.receipt.accepted=false,
      x=>x.p.control.receipt.header.stamp_ms=0,
      x=>x.p.control.receipt.header.instance='other',
      x=>x.p.control.receipt.header.sequence=1,
      x=>x.p.control.receipt.grant=1,
      x=>x.p.control.diagnostics.lease_enabled=false,
      x=>x.p.control.diagnostics.request_seq=1,
      x=>x.f.failed='control_failure',
      x=>delete x.p.control.receipt
    ]){
      const frame=handover(fallback)
      alter(frame)
      const r=M.runtimeInfo(frame)
      assert.equal(r.comp.published,true)
      assert.equal(r.control.confirmed,false,alter.toString())
    }
  }
})
test('baseline and capped speed profiles both require a live matching worker',()=>{
  for(const profile of ['native','capped']){
    const ctx=handover(true), c=ctx.p.decision.product.composition
    ctx.speedProfile='P2-speed-'+profile+'-v1'
    const i=ctx.product.installation, prod=ctx.p.decision.product
    if(profile==='capped'){
      i.plugins.speed=i.resume_speed
      for(const x of [c.attempt,c.active])x.speed=x.speed_used=i.resume_speed.id
      prod.lp_instance.speed=prod.lp.speed_algorithm=i.resume_speed.id
      prod.lp_instance.speed_parameters_sha256=i.resume_speed.parameters_sha256
    }
    delete i.resume_speed
    delete i.resume_minimum_m
    delete c.handover
    c.trial=null
    assert.equal(M.runtimeInfo(ctx).issue,undefined)
    for(const mutate of [
      x=>x.lp_instance.reply_seq=1,x=>x.lp_instance.parent=10,x=>x.lp_instance.route=0,
      x=>x.lp_instance.speed_parameters_sha256='1'.repeat(64),
      x=>delete x.lp_process_observed,x=>x.lp.observation_sequence=1,
      x=>x.composition.attempt.cycle=1,x=>x.composition.attempt.observation=1
    ]){
      const copy=structuredClone(ctx)
      mutate(copy.p.decision.product)
      assert.ok(M.runtimeInfo(copy).issue,mutate.toString())
    }
  }
})
test('a previous-grant solve can remain a recorded attempt after revocation',()=>{
  const frame=sample(), d=frame.p.decision, c=d.product.composition
  d.permission.grant=3
  d.permission.move=false
  d.trajectory=null
  c.active=null
  c.published=false
  const checked=M.runtimeInfo(frame)
  assert.equal(checked.issue,undefined)
  assert.equal(checked.comp.attempt.grant,2)
  assert.equal(checked.comp.active,null)
})
test('a trial without publication and a missing old recording do not claim applied plugins',()=>{
  const x=sample(), d=x.p.decision, c=d.product.composition
  c.trial={...c.active,trial:true,state:'prepared'}
  c.active=null
  c.published=false
  c.attempt=null
  d.trajectory=null
  d.product.feedback=null
  const r=M.runtimeInfo(x)
  assert.equal(r.complete,false)
  assert.equal(r.comp.active,null)
  assert.equal(r.comp.published,false)
  assert.equal(r.comp.trial.state,'prepared')
  d.origin='independent_guard'
  assert.match(M.runtimeInfo(x).issue,/独立保护/)
  assert.equal(M.runtimeInfo({p:{},product:{}}),null)
})
