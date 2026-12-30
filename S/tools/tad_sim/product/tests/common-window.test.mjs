import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const box={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/common-window.js',import.meta.url),'utf8'),box)
const {verify}=box.window.t100CommonWindow
const item={slot:1,repeat:1,condition_hash:'c'.repeat(64),run_id:'2'.repeat(32),case_id:'S01-x',
  engineering:false,complete:true,verdict:'失败'}
const samples=t=>[0,1].map(i=>({ms:t+50*i,x:1,y:2,yaw:0,speed:1,clearance:1,acceleration:i,jerk:i?20:null}))
const fixture=()=>({slot:1,repeat:1,cid:item.condition_hash,run_id:item.run_id,case_id:item.case_id,
  p2_result:item.verdict,p1_id:'1'.repeat(32),control:'C1.0.0',sample_ms:50,status:'同窗观测',
  window:{anchor:'first_received_objects',objects:['5'],duration_ms:50,samples:2,p1_start_ms:50,p2_start_ms:200},
  samples:{p1:samples(50),p2:samples(200)},
  metrics:Object.fromEntries(['jerk','accel','clearance','collision','lat_acc','steer_jitter','curvature_change']
    .map(k=>[k,{p1:{value:2},p2:{value:1},delta:-1}]))})
test('different source times are retained and a failed outcome can still be observed',()=>{
  assert.doesNotThrow(()=>verify(fixture(),item))
})
test('binding is to the exact production report row',()=>{
  for(const change of [{engineering:true},{engineering:null},{supplement:'extra'},{repeat:2},
      {slot:2},{condition_issue:'missing'},{receipt_issue:'bad'},{complete:false},{verdict:'符合'}])
    assert.throws(()=>verify(fixture(),{...item,...change}))
})
test('no fabricated positions, differences or clocks',()=>{
  for(const change of [d=>d.samples.p1.pop(),d=>d.samples.p2[0].ms=50,d=>d.window.samples=3,
      d=>d.samples.p1[0].jerk=0,d=>d.samples.p2[1].jerk=0,d=>d.samples.p2[1].speed=NaN,
      d=>d.p1_id=d.run_id,d=>d.status='缺证',d=>d.metrics.accel.delta=9,d=>delete d.metrics.jerk]){
    const d=fixture();change(d)
    assert.throws(()=>verify(d,item))
  }
})

// Exercise real widget callbacks without Electron or a synthetic GUI screenshot.
async function widget(data){
  const noop=()=>{}
  const env={window:{},ResizeObserver:class{observe(){}disconnect(){}},
    Option:class{constructor(label,value){this.label=label;this.value=value}}}
  vm.runInNewContext(readFileSync(new URL('../desktop/common-window.js',import.meta.url),'utf8'),env)
  const nodes=[]
  function create(parent,tag,textContent='',cls=''){
    const strokes=[],cars=[]
    const ctx=new Proxy({setLineDash(d){this.dash=d.length>0},
      stroke(){strokes.push([this.strokeStyle,this.dash])},
      strokeRect(){cars.push(this.strokeStyle)}},{get:(t,k)=>t[k]??noop})
    const n={tag,cls,textContent,children:[],style:{},dataset:{},strokes,cars,
      clientWidth:560,clientHeight:150,getContext:()=>ctx,classList:{toggle:noop},
      setAttribute(k,v){this[k]=v},add(opt){this.value??=opt.value;this.children.push(opt)},
      set width(_){strokes.length=0;cars.length=0},replaceChildren(){this.children=[]}}
    parent?.children.push(n);nodes.push(n);return n
  }
  const main=create(null,'section'),footer=create(null,'footer'),message=create(footer,'output')
  const root={open:true,addEventListener:noop,close(){this.open=false}}
  const M={tick:Number.isSafeInteger,time:t=>t+' ms',measure:(n,u)=>n==null?'缺测':n+' '+u,state:String,val:String}
  const tools={M,create,dialog:()=>({main,footer,message,root}),request:async()=>data,details:noop,
    button(p,label,fn){const n=create(p,'button',label);n.click=fn;return n}}
  await env.window.t100CommonWindow.show(tools,item,noop)
  assert.ok(message.textContent.includes('C1.0.0'),message.textContent)
  return {nodes,click:label=>nodes.find(n=>n.tag==='button'&&n.textContent===label).click(),
    select:(label,value)=>{const n=nodes.find(n=>n['aria-label']===label);n.value=value;n.onchange()}}
}

test('instantaneous subtraction uses signed samples, never the absolute-peak table',async()=>{
  const d=fixture()
  Object.assign(d,{p1_result:'失败',obstacles:[],envelope:{front:2,rear:2,left:1,right:1},limits:[]})
  const a=d.samples.p1[1],b=d.samples.p2[1]
  Object.assign(a,{acceleration:-3,jerk:-60,ld:{state:1,source_ms:100},lp:null})
  Object.assign(b,{acceleration:.1,jerk:2,ld:{state:'evaluated',source_ms:250},lp:{state:'KEEP',source_ms:250},
    plan:{ms:250,total:2,points:[[1,2],[2,2]]}})
  d.metrics.jerk={p1:{value:60,ms:100},p2:{value:2,ms:250},delta:-58,unit:'m/s³'}
  const {nodes,click,select}=await widget(d)
  const reading=nodes.find(n=>n.cls==='p2-window-reading')
  select('同窗实测曲线','jerk')
  assert.equal(reading.textContent,'同刻差 P2−P1　缺测 · 首帧无窗内前值')
  click('下一帧')
  assert.equal(reading.textContent,'同刻差 P2−P1　+62.000 m/s³')
  assert.ok(nodes.some(n=>n.tag==='td'&&n.textContent==='-58.000'))
  const [map1,map2,chart,delta]=nodes.filter(n=>n.tag==='canvas')
  click('显示差值曲线')
  assert.equal(delta.hidden,false)
  assert.ok(delta.strokes.some(([color])=>color==='#d6a4ff'))
  assert.ok(chart.strokes.some(([color,dashed])=>color==='#ffb258'&&dashed))
  assert.deepEqual(nodes.filter(n=>n.tag==='pre').map(n=>JSON.parse(n.textContent)),
    [{run_id:d.p1_id,ms:a.ms,ld:a.ld,lp:null},{run_id:d.run_id,ms:b.ms,ld:b.ld,lp:b.lp}])
  select('轨迹叠加类型','actual')
  assert.deepEqual(map1.cars,['#61b7ff'])
  assert.deepEqual(map2.cars,['#ffb258'])
  for(const map of [map1,map2])assert.deepEqual(map.strokes.slice(0,-1),[['#61b7ff',false],['#ffb258',true]])
  select('轨迹叠加类型','lp')
  for(const map of [map1,map2])assert.deepEqual(map.strokes.slice(0,-1),[['#ffb258',true]])
  assert.ok(nodes.find(n=>n['aria-label']==='轨迹叠加类型').children.find(n=>n.value==='gp').disabled)
  click('隐藏差值曲线')
  assert.equal(delta.hidden,true)
  select('轨迹叠加类型','own')
  click('叠加到同一坐标')
  assert.equal(map2.hidden,true)
  click('并排查看')
  assert.equal(map2.hidden,false)
})

function withGP(){
  const d=fixture(),bundle='b'.repeat(64)
  Object.assign(d,{p1_result:'失败',obstacles:[],envelope:{front:2,rear:2,left:1,right:1},limits:[],
    proof:{comparison:{scene:{bundle}}}})
  const route={bundle,sequence:1,source_ms:0,committed_ms:0,sha256:'a'.repeat(64),points:[[0,0],[9,2],[20,2]]}
  d.gp_paths={
    p1:[{...route,run_id:d.p1_id,version:'P1.0.0',source:'/move_base/GlobalPlanner/plan',task:d.p1_id+'/1',
      attempt_ms:0,committed_ms:100,source_ms:50,observed_ms:50}],
    p2:[{...route,run_id:d.run_id,version:'P2.0.0',source:'route.json',digest:'e'.repeat(32),task:d.run_id,expires_ms:500}]
  }
  for(const k of ['p1','p2'])for(const f of d.samples[k]){
    Object.assign(f,{gp:0,gp_issue:null,plan:{ms:0,total:2,points:[[3,4],[9,5]]}})
  }
  Object.assign(d.samples.p1[0],{gp:null,gp_issue:'本帧尚未归档'})
  return d
}

test('GP commits at its own archived frame and never mixes own LP, history or foreign car',async()=>{
  const d=withGP(),{nodes,click,select}=await widget(d)
  const layer=nodes.find(n=>n['aria-label']==='轨迹叠加类型')
  const gp=layer.children.find(n=>n.value==='gp')
  assert.equal(gp.disabled,false)
  assert.match(gp.label,/仅 P2/)
  nodes[0].scrollTop=380
  select('轨迹叠加类型','gp')
  assert.equal(nodes[0].scrollTop,0)
  click('全程视野')
  const maps=nodes.filter(n=>n.tag==='canvas').slice(0,2)
  for(const m of maps)assert.deepEqual(m.strokes.slice(0,-1),[['#ffb258',true]])
  assert.ok(nodes.some(n=>n.tag==='small'&&n.textContent.includes('尚未归档')))
  click('下一帧')
  assert.equal(gp.label,'叠加 · GP 路线')
  for(const m of maps)assert.deepEqual(m.strokes.slice(0,-1),[['#61b7ff',false],['#ffb258',true]])
  assert.deepEqual(maps.map(m=>m.cars),[['#61b7ff'],['#ffb258']])
  assert.ok(nodes.some(n=>n.tag==='small'&&n.textContent.includes('观测 50 ms · 归档 100 ms · 3 点')))
  const proof=nodes.find(n=>n.cls==='p2-window-gp')
  proof.open=true;proof.ontoggle()
  const readback=nodes.filter(n=>n.tag==='pre').slice(-2).map(n=>JSON.parse(n.textContent))
  assert.deepEqual(readback.map(r=>r.route),[d.gp_paths.p1[0],d.gp_paths.p2[0]])
  click('上一帧')
  for(const m of maps)assert.deepEqual(m.strokes.slice(0,-1),[['#ffb258',true]])
})

test('wrong GP identity, future source, invalid point and expiration disable only the affected side',async()=>{
  for(const bad of [{task:'other'},{bundle:'f'.repeat(64)},{source_ms:50},{run_id:'b'.repeat(32)},
      {committed_ms:300},{expires_ms:200},{points:[[1,1],[1,NaN]]},{digest:null}]){
    const d=withGP()
    Object.assign(d.gp_paths.p2[0],bad)
    const {nodes,click,select}=await widget(d)
    const gp=nodes.find(n=>n['aria-label']==='轨迹叠加类型').children.find(n=>n.value==='gp')
    assert.equal(gp.disabled,true)
    click('下一帧')
    assert.equal(gp.disabled,false)
    assert.match(gp.label,/仅 P1/)
    select('轨迹叠加类型','gp')
    for(const m of nodes.filter(n=>n.tag==='canvas').slice(0,2))
      assert.deepEqual(m.strokes.slice(0,-1),[['#61b7ff',false]])
    click('上一帧')
    assert.equal(gp.disabled,true)
    for(const m of nodes.filter(n=>n.tag==='canvas').slice(0,2))
      assert.deepEqual(m.strokes.slice(0,-1),[])
  }
})
