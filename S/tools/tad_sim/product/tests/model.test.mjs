import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const source=readFileSync(new URL('../desktop/model.js',import.meta.url),'utf8')
const box={window:{},performance:{now:()=>1000}}
vm.runInNewContext(source.replace('p2_mvp','p2_product'),box)
const M=box.window.t100ProductModel
const make=(run_id,policy={})=>({run_id,status:'complete',ego:'Ego_001',
  snapshot:{bundle_id:'site',p2_product:{case_id:'S01-x',repeat:2,ego:'Ego_001',condition_hash:'abc',complete:true,
    controller_version:'C1.0.0',...policy}}})
const frame=()=>({sample_ms:500,frame:{sim_ms:500,p2:{
  context:{task:'a',ego:'Ego_001'},case_id:'S01-x',product:{}}}})

test('blockage links require a unique archive, epoch, map and exact source tick',()=>{
  const event={id:'a/12/42',map:3,detected_ns:150000000,evidence:'42'}
  const ctx={run:'a',live:false,t:450,p:{context:{task:'a',map:3,epoch:12}},
    product:{reroute:{source_ms:450,active:[event]}}}
  assert.equal(M.blockageTime(event,ctx),150)
  assert.equal(M.blockageTime(event,{...ctx,live:true}),null)
  for(const mismatch of [{map:4},{id:'a/13/42'},{id:'b/12/42'},{detected_ns:550000000},
     {detected_ns:150000001},{detected_ns:true},{evidence:'12'}]){
    const changed={...event,...mismatch}
    ctx.product.reroute.active=[changed]
    assert.equal(M.blockageTime(changed,ctx),null)
  }
  ctx.product.reroute.active=[event,event]
  assert.equal(M.blockageTime(event,ctx),null)
})

test('report acceptance and performance are independent',()=>{
  const item={run_id:'B',verdict:'符合',passed:true,complete:true,engineering:false,
    findings:[],safety:{known:true,observed:false},
    comparison:{eligible:true,baseline_id:'A',candidate_id:'B',metrics:[{verdict:'退化'}]}}
  assert.equal(M.audit(item,null).accepted,true)
  assert.equal(M.audit(item,null).paired.length,1)
  assert.equal(M.audit(item,'缺失').verdict,'缺证')
  assert.equal(M.audit({...item,engineering:true},null).accepted,false)
  assert.equal(M.audit({...item,safety:{violation:true}},null).accepted,false)
  assert.equal(M.audit({...item,safety:{observed:true}},null).accepted,false)
  assert.equal(M.audit({...item,safety:{known:false}},null).accepted,false)
  assert.equal(M.audit({...item,passed:false},null).accepted,false)
  assert.equal(M.audit({...item,complete:false},null).accepted,false)
  for(const alt of [{safety:undefined},{safety:{known:true}},{safety:{observed:false}},
      {engineering:undefined},{findings:[{kind:'未触发',reason:'未到位'}]},{passed:undefined},
      {verdict:'通过'},{passed:false,verdict:'通过'}]){
    assert.equal(M.audit({...item,...alt},null).accepted,false)
  }
  assert.equal(M.audit({...item,safety:{known:true,observed:true}},null).verdict,'安全违规')
  assert.equal(M.audit({...item,condition_issue:'变化'},null).paired.length,0)
  assert.equal(M.audit({...item,run_id:'A'},null).paired.length,0)
})

test('real candidates are linked, distinct and version-bound',()=>{
  const a=make('a'),b={...make('b'),baseline_id:'a'}
  assert.equal(M.candidates([a,b],'a').length,1)
  for(const change of [{condition_hash:'x'},{repeat:3},{case_id:'different'},{controller_version:'other'},{ego:'Ego_002'},{complete:false}])
    assert.equal(M.candidates([a,{...make('b',change),baseline_id:'a'}],'a').length,0)
  for(const rest of [[a,b,b],[a,a,b],[a,{...b,condition_issue:'不可比'}],[a,{...b,status:'interrupted'}],[a,make('b')]])
    assert.equal(M.candidates(rest,'a').length,0)
})

test('batch filters use source status and bound receipts instead of repeating the case title',()=>{
  const item={run_id:'a',label:'未触发、拒绝、失败、中断、缺证、未执行',status:'符合',verdict:'符合',
    passed:true,engineering:false,complete:true,safety:{known:true,observed:false},findings:[],
    evidence:{archive:{'trigger.json':'h'}}}
  const flags=M.reportFlags(item)
  for(const key of ['未触发','被拒绝','失败','中断','缺证','未执行'])assert.equal(flags[key],false)
  const receipt={status:'rejected',receipt:'id',request:'cmd',reason:'denied',
    trigger_sha256:'h',run_id:'a',source_ms:100,requested_ms:50}
  const refused={...item,rejections:[receipt]}
  assert.ok(M.reportFlags(refused)['被拒绝'])
  assert.ok(M.audit(refused).accepted)
  for(const change of [{run_id:'b'},{trigger_sha256:'different'},{source_ms:55},{requested_ms:150}]){
    assert.equal(M.reportFlags({...item,rejections:[{...receipt,...change}]})['被拒绝'],false)
  }
  for(const [verdict,flag] of [['录制中断','中断'],['未执行','未执行'],['未触发','未触发'],['不支持','能力缺口'],
    ['无完整录制','缺证'],['工程实录 · 缺证','缺证']]){
    const observed=M.reportFlags({complete:false,verdict},'无完整实录')
    assert.ok(observed[flag])
    assert.ok(observed['无完整实录'])
    assert.equal(observed['工程实录'],false)
  }
  assert.ok(M.reportFlags({...item,findings:[{kind:'缺证'}]})['缺证'])
  const interrupted=M.reportFlags({complete:false,status:'录制中断',verdict:'缺证'},'无完整实录')
  assert.ok(interrupted['缺证']&&interrupted['中断']&&!interrupted['未执行'])
  assert.ok(M.reportFlags({...item,layer:'新增'})['新增专项'])
  const a=make('a',{layer:'新增'}),b={...make('b',{layer:'新增'}),baseline_id:'a'}
  assert.equal(M.candidates([a,b],'a').length,0)
})

test('history must not dispatch commands',()=>{
  const run=make('a'), packet=frame()
  const ctx=M.context(packet,run)
  for(const action of ['confirm','reset','pause','resume','freeze','step','reroute_accept','place'])
    assert.ok(M.canUse(action,ctx,[action]))
  assert.ok(M.canUse('pause',{...ctx,live:true,following:true},['pause']))
  ctx.p.decision={permission:{phase:'running',move:true}}
  for(const action of ['pause','cancel']){
    assert.equal(M.canUse(action,{...ctx,live:true,following:true,operatorUntil:1150},[action]),'')
    for(const operatorUntil of [1000,999,undefined,NaN])
      assert.ok(M.canUse(action,{...ctx,live:true,following:true,operatorUntil},[action]))
  }
  assert.ok(M.canUse('pause',{...ctx,live:true,following:false},['pause']))
})

test('navigation pause, braking and confirmed stop do not share a grant',()=>{
  const phases=['running','stopping','held','cancelled']
  for(const phase of phases){
    const ctx={...M.context(frame(),make('a')),live:true,following:true,operatorUntil:1150}
    ctx.p.decision={permission:{phase,move:phase==='running'}}
    const actions=['pause','cancel','resume']
    const available=a=>!M.canUse(a,ctx,actions)
    assert.equal(available('pause'),phase==='running')
    assert.equal(available('resume'),false)
    assert.equal(available('cancel'),phase!=='cancelled')
    const context=ctx.p.context
    Object.assign(ctx.p.decision.permission,{context,grant:8})
    const header={instance:ctx.run,stamp_ms:ctx.t,context}
    ctx.p.control={receipt:{stopped:true,accepted:true,grant:8,header}}
    assert.equal(available('resume'),phase==='held')
    for(const action of actions)assert.ok(M.canUse(action,{...ctx,operatorUntil:1000},actions))
    const valid=ctx.p.control.receipt
    for(const change of [{stopped:false},{accepted:false},{grant:7},{header:{...header,stamp_ms:ctx.t-50}},
      {header:{...header,context:{...context,task:'other'}}}]){
      ctx.p.control.receipt={...valid,...change}
      assert.equal(available('resume'),false)
    }
    ctx.p.control.receipt=valid
    ctx.ended=true
    assert.equal(actions.some(available),false)
  }
})
test('receipt binds action ID, run, simulation clock and status',()=>{
  const body={run_id:'a',request_id:'b',action:'pause',at_ms:300}
  const reply={...body,source_ms:350,status:'accepted',reason:'waiting'}
  assert.equal(M.receipt(body,reply),reply)
  for(const change of [{run_id:'b'},{request_id:'c'},{action:'cancel'},{source_ms:350.5},
    {source_ms:250},{reason:''},{status:'unknown'}])assert.throws(()=>M.receipt(body,{...reply,...change}))
})
test('automatic live view is bound to the exact current engineering drive',()=>{
  const id='b'.repeat(32),reply={status:'accepted',run_id:id,
    binding:{slot:2,program:'B',cid:'abc',bundle_id:'site'}}
  const packet=frame()
  packet.frame.p2.context.task=id
  const check=changes=>M.checkedDispatch(reply,{run:{...make(id,{slot:2,version:'P2.0.0',
    build:'B',acceptance:false,...changes}),status:'recording'},packet})
  assert.equal(check().run,id)
  for(const change of [{slot:1},{controller_version:'other'},{acceptance:true},{build:'C'},
      {condition_hash:'x'},{repeat:3},{ego:'Ego_002'}])assert.equal(check(change),null)
  packet.frame.p2.context.task='a'
  assert.equal(check(),null)
})

test('sample and vehicle ownership',()=>{
  assert.equal(M.context(frame(),make('a')).run,'a')
  assert.equal(M.context(frame(),make('b')),null)
  assert.equal(M.context(frame(),make('a',{ego:'Ego_002'})),null)
  const packet=frame()
  packet.sample_ms=550
  assert.equal(M.context(packet,make('a')),null)
})

test('module receipts have to match the actual task, version and tick',()=>{
  const ctx={run:'task-id',t:1200,meta:{version:'P2.0.0',controller_version:'C1.0.0'}}
  const entry={instance:ctx.run,version:'P2.0.0',source_ms:1200,state:'active'}
  assert.equal(M.moduleIssue(entry,ctx,'ld'),'')
  assert.ok(M.moduleIssue(entry,ctx,'control'))
  assert.equal(M.moduleIssue({...entry,version:'C1.0.0'},ctx,'control'),'')
  for(const patch of [{source_ms:1201},{source_ms:null},{state:''},{instance:'other'}])
    assert.ok(M.moduleIssue({...entry,...patch},ctx,'lp'))
})

test('independent restrictions are not collapsed',()=>{
  const valid=(state,limit_mps,source_ms=450)=>({state,limit_mps,source_ms})
  const active=M.constraints({constraints:[valid('active',3),valid('released',1),valid('active',2),
      valid('active',0,501),valid('blocked',0)]},500)
  assert.equal(active.active.length,2)
  assert.equal(active.minimum,2)
  assert.equal(active.released.length,1)
  assert.equal(active.unknown.length,2)
  assert.equal(M.constraints({},500).known,false)
  assert.equal(M.constraints({constraints:[]},500).known,true)
})

test('clearance needs explicit grade and current proposal',()=>{
  const ctx={live:true,following:true,t:500,run:'t',p:{context:{epoch:2}},operatorUntil:1150,
      product:{fault:{level:4,id:8,clearable:true,source_ms:500},
      reroute:{candidate_id:'x',revision:2,state:'pending',expires_ms:501,source_ms:500}}}
  for(const a of ['confirm','reset','reroute_accept','reroute_reject'])
    assert.ok(M.canUse(a,ctx,[a]))
  ctx.product.operator_actions=['confirm','reset','reroute_accept']
  ctx.product.freeze={frozen:true}
  assert.ok(M.canUse('reset',ctx,['reset']))
  assert.ok(M.canUse('reroute_accept',ctx,['reroute_accept']))
  ctx.product.freeze={frozen:false,revision:1,run_id:'t',epoch:2,source_ms:0}
  assert.ok(M.canUse('confirm',ctx,['confirm']))
  assert.ok(M.canUse('reroute_reject',ctx,['reroute_reject']))
  assert.equal(M.canUse('reset',ctx,['reset']),'')
  assert.equal(M.canUse('reroute_accept',ctx,['reroute_accept']),'')
  for(const key of ['reset','reroute_accept']){
    for(const operatorUntil of [1000,999,undefined,NaN]){
      assert.ok(M.canUse(key,{...ctx,operatorUntil},[key]))
    }
    assert.ok(M.canUse(key,{...ctx,following:false},[key]))
    assert.ok(M.canUse(key,{...ctx,product:{...ctx.product,freeze:undefined}},[key]))
    assert.ok(M.canUse(key,{...ctx,t:450},[key]))
  }
  assert.ok(M.canUse('reroute_accept',{...ctx,t:501},['reroute_accept']))
  assert.ok(M.canUse('step',ctx,['step']))
})

test('common time alone cannot establish a causal link',()=>{
  const x={event_id:'evt',source_ms:50}
  assert.equal(M.relatedTime(x,{...x,source_ms:70}),20)
  assert.equal(M.relatedTime(x,{...x,source_ms:40}),null)
  assert.equal(M.relatedTime(x,{...x,event_id:'other'}),null)
  assert.equal(M.relatedTime({source_ms:50},{source_ms:50}),null)
})

const native=readFileSync(new URL('../../desktop/intervention.js',import.meta.url),'utf8')
box.document={addEventListener(){}}
vm.runInNewContext(native.replace('return {open,refresh,close}',
  'return {open,refresh,close,geometry:{local,inverse,corners,distance}}'),box)
vm.runInNewContext(readFileSync(new URL('../desktop/placement.js',import.meta.url),'utf8'),box)
const {preview}=box.window.t100ProductPlacement
const ctx={geometry:{dimensions:{length:2.58743936364802,width:1.426981312654612},
  boundingBoxCenter:{x:.47428025749851704,y:.004936074424759795}},f:{x:30,y:7,yaw:1.2,objects:[]}}
const shape={reference:'boundary',longitudinal:5,lateral:0,yaw:0,length:2,width:1,height:1}
test('Q15.2 uses front/rear body edges and the rotated support radius',()=>{
  const straight=preview(ctx,shape),rotated=preview(ctx,{...shape,yaw:Math.PI/2})
  assert.equal(straight.along.toFixed(3),'7.768')
  assert.equal(rotated.along.toFixed(3),'7.268')
  assert.equal(straight.clearance.toFixed(3),'5.000')
  const center=preview(ctx,{...shape,reference:'origin'})
  assert.equal(center.gap.toFixed(3),'2.232')
  const rear=preview(ctx,{...shape,longitudinal:-5})
  assert.equal(rear.gap.toFixed(3),'5.000')
  const offset=preview(ctx,{...shape,lateral:5})
  assert.ok(offset.clearance>offset.gap)
})
test('missing geometry and overlap are independent',()=>{
  const base=preview(ctx,shape)
  assert.equal(base.overlap,false)
  const inspect=objects=>preview({...ctx,f:{...ctx.f,objects}},shape).overlap
  assert.equal(inspect([base.object]),true)
  assert.equal(inspect([{}]),null)
  assert.throws(()=>preview({...ctx,geometry:null},shape))
  assert.throws(()=>preview(ctx,{...shape,yaw:4}))
})
