import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {test} from 'node:test'
import assert from 'node:assert/strict'

const env={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/sensor-layers.js',import.meta.url),'utf8'),env)
const view=env.window.t100ProductSensor

function fixture(){
  const task='a'.repeat(32),context={task,ego:'Ego_001',epoch:7,stage:1}
  const record={run_id:task,snapshot:{p2_product:{case_id:'wall',ego:'Ego_001'}}}
  const pose={x:12,y:-9,yaw:-.8},t=100,xyz=[15,-6,.5],id='23'
  const sensor={state:'ok',sample_ms:t,expires_ms:600,frame:'rear_axle',raw_sha256:'f'.repeat(64),
    source:'S.adapter.observation.Sensor',pose:{...pose},cloud:[[2,1,.5]],grid:{
      width:3,height:2,resolution:.1,origin:[-1,-.5,0],occupied:2,unknown:1,spans:[[0,1,-1],[3,5,100]]}}
  const prediction={state:'ok',sample_ms:t,expires_ms:200,frame:'map',transport:'DetectedObjectArray',
    ld:true,centres:[{id,xyz,count:101,through_ms:10100}]}
  const perception={state:'ok',context:{...context},sample_ms:t,run_id:task,case_id:'wall',
    sensor,prediction,objects:'ok',loss:true}
  const points=Array.from({length:101},(_,i)=>[t+i*100,...xyz])
  const input={observations:{objects:[{id}]},scene:{static_centres:{tracks:[{id,points}]}}}
  const packet={status:'ok',sample_ms:t,gaps:{},layers:{perception},frame:{...pose,sim_ms:t,
    p2:{context,input,case_id:'wall'}}}
  // Any dependence on the native objects, world or scene geometry is a test failure.
  for(const [target,key] of [[packet,'native'],[packet.frame,'world'],[packet.frame,'objects']])
    Object.defineProperty(target,key,{get(){throw new Error('unexpected world read')}})
  const base={sample:t,state:'ok',objects:[{...pose}],gp:{points:[[0,0],[1,0]]}}
  const controls={},prefs={cloud:true}
  const pane={canvas:{dataset:{}},available(k,enabled,initial){
    controls[k]={enabled,checked:enabled&&(prefs[k]??initial)}
  },on(k){return controls[k].checked}}
  return {pane,base,controls,prefs,record,packet,perception,input,
    read:()=>view.attach(packet,base,record,pane)}
}

test('S samples, P2 predictions and unsupported maps remain separate',()=>{
  const {read,pane,base,controls,perception}=fixture()
  const data=read()
  assert.equal(data.pose.yaw,-.8)
  assert.equal(data.sGrid,perception.sensor.grid)
  assert.equal(data.grid,null)
  assert.equal(data.sparse,null)
  assert.equal(data.gp,base.gp)
  assert.equal(data.prediction,perception.prediction.centres)
  assert.equal(controls.cloud.checked,true)
  assert.equal(controls.sGrid.checked,true)
  assert.equal(controls.prediction.checked,true)
  assert.equal(controls.grid.enabled,false)
  assert.equal(controls.sparse.enabled,false)
  assert.match(data.perception.details.cloud,/P2 接收未核实/)
  assert.match(data.perception.details.prediction,/LD 已核对/)
  assert.match(data.perception.summary.join(' '),/S 原件.*P2 静态预测/)
  assert.equal(pane.canvas.dataset.event,'漏检')
})

test('map centres are drawn once without applying the rear-axle pose twice',()=>{
  const {read,pane,controls}=fixture()
  const data=read(),arcs=[]
  const ctx={arc(x,y,r){arcs.push([x,y,r])},beginPath(){},stroke(){},fill(){},save(){},restore(){}}
  view.draw(ctx,pane,data,2)
  assert.deepEqual(arcs,[[15,-6,2.5],[15,-6,1]])
  assert.equal(pane.canvas.dataset.drawnCentres,'1')
  controls.prediction.checked=false
  view.draw(ctx,pane,data,2)
  assert.equal(arcs.length,2)
})

test('no retained geometry on gaps, drift, wrong ego, stale stamp or incomplete input',()=>{
  for(const change of [
    f=>f.packet.status='missing',f=>f.packet.gaps={motion:'damaged'},f=>f.packet.frame.sim_ms=50,
    f=>f.record.run_id='other',f=>f.record.snapshot.p2_product.ego='Ego_002',
    f=>f.perception.case_id='wrong',f=>f.perception.context.epoch=9,f=>f.perception.sample_ms=50
  ]){
    const fixtureData=fixture()
    const {read,pane,controls}=fixtureData
    read()
    change(fixtureData)
    const data=read()
    assert.equal(data.sGrid,null)
    assert.equal(data.cloud,null)
    assert.equal(data.prediction,null)
    assert.equal(data.objects,undefined)
    assert.equal(pane.canvas.dataset.event,'')
    assert.equal(pane.canvas.dataset.sensorRun,'')
    assert.equal(controls.sGrid.enabled,false)
  }
})

test('bad raw payload or source retains independently verified planning input',()=>{
  for(const change of [
    r=>r.sample_ms=50,r=>r.expires_ms=100,r=>r.frame='map',r=>r.source='P2',r=>r.pose.x+=.1,
    r=>r.cloud[0][2]=NaN,r=>r.grid.spans[0][0]=-1,r=>r.grid.spans.push([4,6,100]),
    r=>r.grid.unknown=2,r=>r.grid.origin[2]=1,r=>r.grid.spans[0][2]=50
  ]){
    const {read,perception,controls}=fixture()
    change(perception.sensor)
    const data=read()
    assert.equal(data.cloud,null)
    assert.equal(data.sGrid,null)
    assert.equal(controls.cloud.enabled,false)
    assert.equal(data.prediction.length,1)
    assert.equal(data.objects.length,1)
  }
})

test('bad planning input cannot add an invisible wall or displace a static return',()=>{
  for(const change of [
    f=>f.input.observations.objects[0].id='11',
    f=>f.input.scene.static_centres.tracks[0].points[55][1]++,
    f=>f.input.scene.static_centres.tracks[0].points.pop(),
    f=>f.perception.prediction.centres[0].xyz[2]=0,
    f=>f.perception.prediction.transport='unknown',
    f=>f.perception.prediction.ld=false,
    f=>f.perception.prediction.frame='rear_axle',
    f=>f.perception.prediction.sample_ms=0
  ]){
    const f=fixture()
    change(f)
    const data=f.read()
    assert.equal(data.prediction,null)
    assert.equal(f.controls.prediction.enabled,false)
    assert.equal(data.cloud.length,1)
  }
})

test('valid zero targets are distinct from absent, expired or unsupported layers',()=>{
  const f=fixture()
  f.perception.sensor.state=f.perception.prediction.state=f.perception.objects='empty'
  f.perception.sensor.cloud=[]
  f.perception.sensor.grid.spans=[[0,1,-1]]
  f.perception.sensor.grid.occupied=0
  f.perception.prediction.centres=[]
  f.input.observations.objects=[]
  f.input.scene.static_centres.tracks=[]
  f.base.objects=[]
  const data=f.read()
  assert.equal(data.cloud.length,0)
  assert.equal(data.prediction.length,0)
  assert.equal(f.controls.prediction.enabled,true)
  assert.match(data.perception.details.prediction,/空观测/)
  for(const state of ['expired','pending','interrupted','invalid','missing']){
    f.perception.state=state
    const stale=f.read()
    assert.equal(stale.cloud,null)
    assert.equal(stale.prediction,null)
    assert.equal(f.pane.canvas.dataset.sensor,state)
  }
  delete f.packet.layers.perception
  const legacy=f.read()
  assert.equal(legacy.objects.length,0)
  assert.equal(legacy.sGrid,null)
  assert.equal(f.controls.cloud.enabled,false)
})

test('stepping away and back honours each independent layer preference',()=>{
  const f=fixture(),sensor=f.perception.sensor
  f.prefs.sGrid=false
  f.prefs.prediction=false
  f.read()
  assert.equal(f.controls.cloud.checked,true)
  f.perception.sensor={state:'missing'}
  f.read()
  assert.equal(f.controls.cloud.checked,false)
  f.perception.sensor=sensor
  f.read()
  assert.equal(f.controls.cloud.checked,true)
  assert.equal(f.controls.sGrid.checked,false)
  assert.equal(f.controls.prediction.checked,false)
})
