// From this directory run node test-p2.mjs, or node --test test-p2.mjs test-analysis.mjs test-scene-ready.cjs.
// Deterministic transport fixtures only. No desktop, network, simulator or real recording is started.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import test from 'node:test'

const here = new URL('.',import.meta.url)
const meta = {case_id:'M11',label:'规划超时',repeat:1}
const run = {run_id:'unique',ego:'Ego_001',snapshot:{p2_mvp:{...meta,complete:true},bundle_id:'site'},status:'complete',
  first_ms:0,last_ms:5000,frame_count:101,step_ms:50}
const packet = t => ({sample_ms:t,status:'ok',frame:{sim_ms:t,speed:0,acceleration:0,
  p2:{context:{task:run.run_id,ego:run.ego},case_id:meta.case_id,
    decision:{permission:{phase:'held',move:false,reason:'pause_stopped',grant:2},pauses:['ui:user'],
      constraints:{stop:true,speed_limit:0,reason:'obstacle'},trajectory:null},
    control:{receipt:{accepted:true,stopped:true,at_goal:false},reason:'brake',target_speed:0,brake:1}}},
  native:{ego:[30,30,0],objects:[],trajectory:[],actual_path:[[0,0],[1,0]]}})
class Element {
  constructor(tag){Object.assign(this,{tag,children:[],dataset:{},style:{},isConnected:true,
    selectedIndex:0,value:'',classList:{toggle(){},add(){},remove(){}},clientWidth:300})}
  append(...list){for(const n of list){this.children.push(n);if(n&&typeof n==='object')n.parentElement=this}}
  before(n){this.parentElement.append(n)}
  prepend(n){this.children.unshift(n);n.parentElement=this}
  insertBefore(n){this.prepend(n)}
  add(n){this.append(n);if(this.children.length===1)this.value=n.value}
  get options(){return this.children}
  get textContent(){return (this.text||'')+this.children.map(c=>c.textContent||'').join('')}
  set textContent(v){this.text=String(v);this.children=[]}
  querySelector(s){if(s==='[data-events]')return this.find(n=>'events' in n.dataset)}
  addEventListener(){}
  closest(){return null}
  replaceChildren(...ns){this.children=[];this.append(...ns)}
  setAttribute(k,v){this[k]=v}
  showModal(){this.open=true}
  close(){this.open=false;this.onclose?.()}
  remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(x=>x!==this);this.isConnected=false}
  find(match){if(match(this))return this;for(const n of this.children){const result=n.find?.(match);if(result)return result}}
  getContext(){return new Proxy({},{get:()=>()=>({width:5})})}
}
function env(){
  const document={body:new Element('body'),createElement:k=>new Element(k)}
  const frames=[],timers=[]
  const window={t100Analysis:{close(){},open(){}},t100Layers:{close(){}},t100Workspace:{frame:(p,r)=>frames.push({p,r})},
    t100Intervention:{close(){}},t100Navigation:{reviewing:()=>false},dispatchEvent(){},addEventListener(){}}
  const result={window,document,frames,timers,performance,setTimeout:fn=>{timers.push(fn);return timers.length},
    clearTimeout(){},cancelAnimationFrame(){},requestAnimationFrame(){return 1},
    Option:class extends Element{constructor(t,v){super('option');this.value=v;this.textContent=t}},CustomEvent:class{}}
  result.load=s=>runInNewContext(readFileSync(new URL(s,here),'utf8'),result)
  result.load('p2.js')
  result.byId=id=>document.body.find(n=>n.id===id)
  return result
}
test('config off never enables P2 entries, and consent is not inferred from numeric truthiness',async()=>{
  for(const v of [false,undefined,1]){
    const e=env(),list=new Element('div');e.document.body.append(list)
    const batches=new Element('button')
    const ok=await e.window.t100P2.install({list,batches,request:async()=>({p2_mvp:v})})
    assert(!batches.hidden)
    assert(!ok&&!e.byId('t100-p2-report')&&!e.byId('t100-p2-live'))
  }
})
test('complete failed report opens exact run, interrupted and mismatched attempts stay disabled',async()=>{
  const e=env(),list=new Element('div'),opened=[]
  e.document.body.append(list)
  const item={...meta,run_id:run.run_id,complete:true,verdict:'未通过',at_ms:5000,
    metrics:{jerk:{value:59.3,limit:10,direction:'lower',unit:'m/s³',dimension:'运动平顺性',
      verdict:'失败',method:'实测加速度差分',samples:100,ms:3000}},
    evidence:{markers:[{label:'触发',at_ms:1000},{label:'无帧',at_ms:147},{label:'越界',at_ms:5050}]}}
  const request=async path=>({'/api/config?roads=0':{p2_mvp:true},
    '/api/p2/report':{runs:[item,{...item,run_id:'interrupted',complete:false},{...item,run_id:'wrong',repeat:2}]},
    '/api/runs':{runs:[run,{...run,run_id:'wrong'}]},'/api/p2/live':{run:null,packet:null}})[path]
  const batches=new Element('button')
  await e.window.t100P2.install({list,batches,request,guard:fn=>fn(),openHistory:(...args)=>opened.push(args)})
  assert(batches.hidden)
  await e.byId('t100-p2-report').onclick()
  const dialog=e.byId('t100-p2-dialog')
  assert.match(dialog.textContent,/可回放 1 条/)
  const locate=id=>dialog.find(n=>n.dataset.p2Run===id)
  assert(locate('interrupted').disabled&&locate('wrong').disabled)
  locate('unique').onclick()
  assert.deepEqual(opened,[[run.run_id,5000,'',run.snapshot.p2_mvp]])
  assert.doesNotMatch(dialog.textContent,/无帧 ·|越界 ·/)
  dialog.find(n=>n.dataset.p2At==='1000').onclick()
  assert.deepEqual(opened.at(-1),[run.run_id,1000,'',run.snapshot.p2_mvp])
  assert.match(dialog.textContent,/运动平顺性/)
  dialog.find(n=>n.dataset.metric==='jerk').onclick()
  assert.deepEqual(opened.at(-1),[run.run_id,3000,'',run.snapshot.p2_mvp])
  await assert.rejects(e.byId('t100-p2-live').onclick(),/暂无正在录制/)
})
test('offline playback requires certified positive frame count, live requires recording',()=>{
  const {checkRun}=env().window.t100P2
  const live={...run,status:'recording',snapshot:{p2_mvp:meta}}
  assert.equal(checkRun(run,meta),'')
  assert.equal(checkRun(live,meta,true),'')
  assert(checkRun(live,meta))
  assert(checkRun(run,meta,true))
  assert(checkRun(run,{...meta,run_id:'another'}))
  for(const frame_count of [0,-1,NaN,Infinity,1.2,undefined,'1',true,Number.MAX_SAFE_INTEGER+1])
    assert(checkRun({...run,frame_count},meta))
  for(const complete of [undefined,false,'true',1])
    assert(checkRun({...run,snapshot:{p2_mvp:{...meta,complete}}},meta))
})
async function reportRows(items,runs){
  const e=env(),list=new Element('div')
  e.document.body.append(list)
  const request=async path=>({'/api/config?roads=0':{p2_mvp:true},'/api/p2/report':{runs:items},'/api/runs':{runs}})[path]
  await e.window.t100P2.install({list,request,guard:fn=>fn(),openHistory:()=>assert.fail('invalid replay')})
  await e.byId('t100-p2-report').onclick()
  return e.byId('t100-p2-dialog').find(n=>n.tag==='tbody').children
}
test('catalog conflict blocks positive verdicts, metrics and jumps but preserves failures',async()=>{
  const base={...meta,run_id:run.run_id,complete:true,verdict:'通过',reason:'goal_stopped',
    metrics:{jerk:{dimension:'运动平顺性',verdict:'失败',ms:50}},evidence:{markers:[{at_ms:50,label:'触发'}]},
    deadline_evidence:{verified:true,summary:{run_id:run.run_id,steps:101}}}
  for(const runs of [[],[run,run],[{...run,frame_count:0}],[{...run,snapshot:{p2_mvp:meta}}]]){
    const [row,bad]=await reportRows([base,{...base,verdict:'失败',reason:'control_rejected:c1_lease_expired_or_withheld'}],runs)
    for(const entry of [row,bad]){
      assert.match(entry.textContent,/录制目录复核缺证/)
      assert.doesNotMatch(entry.textContent,/实录完整|通过|运动平顺性|已核验|关键时刻|deadline_evidence|metrics/)
      assert(!entry.find(n=>'metric' in n.dataset||'p2At' in n.dataset))
      const jump=entry.find(n=>'p2Run' in n.dataset)
      assert(jump.disabled)
      jump.onclick()
    }
    assert.match(bad.textContent,/失败 · 缺证/)
    assert.match(bad.textContent,/C1 拒绝执行，运动租约已过期或未获放行/)
    assert.equal(bad.children[2].title,'control_rejected:c1_lease_expired_or_withheld')
  }
})
test('unrecorded runs show the catalog explanation, raw errors only in collapsed details',async()=>{
  const item={...meta,complete:false,reason:'录制中断，无法回放',verdict:'无完整录制',run_id:'interrupted',
    recording_error:'OSError: traceback\nrecording',dispatch_error:{token:'interrupted',error:'dispatch_raw'}}
  const [row]=await reportRows([item],[])
  const proof=row.children[2],details=proof.find(n=>n.tag==='details')
  assert.equal(proof.title,item.reason)
  assert.equal(proof.text,item.reason)
  assert(!details.open)
  assert.equal(details.children[0].textContent,'运行编号与原始指标')
  const raw=JSON.parse(details.children[1].textContent)
  assert.equal(raw.recording_error,item.recording_error)
  assert.deepEqual(raw.dispatch_error,item.dispatch_error)
  details.remove()
  assert.doesNotMatch(row.textContent,/OSError|dispatch_raw/)
  assert(row.find(n=>'p2Run' in n.dataset).disabled)
})
test('wrong ego, task, scene and stale times never select raw frames',()=>{
  const api=env().window.t100P2
  assert.equal(api.checkFrame(packet(0),run),'')
  for(const f of [p=>p.frame.p2.context.task='x',p=>p.frame.p2.context.ego='x',p=>p.frame.p2.case_id='M12',
    p=>p.frame.sim_ms=51,p=>p.native.ego[0]=Infinity,p=>p.frame=null]){
    const p=packet(50);f(p)
    assert.notEqual(api.checkFrame(p,run),'')
  }
})
test('decision separates missing planner from real C1 receipt, no stale cards',()=>{
  const e=env(),ui=e.window.t100P2.decision(e.document.body),p=packet(50)
  ui.update(p,run)
  assert.match(ui.panel.textContent,/已暂停/)
  assert.match(ui.panel.textContent,/已确认/)
  assert.match(ui.panel.textContent,/ui:user/)
  p.frame.p2.decision={origin:'independent_guard',permission:{phase:'fault',reason:'planner_timeout'}}
  ui.update(p,run)
  assert.match(ui.panel.textContent,/独立保护/)
  assert.match(ui.panel.textContent,/NAV、LD、LP 缺测/)
  assert.match(ui.panel.textContent,/planner_timeout/)
  assert.doesNotMatch(ui.panel.textContent,/ui:user|pause_stopped/)
  assert.match(ui.panel.textContent,/C1 执行控制 · 已受理/)
  const raw=new Element('div')
  e.window.t100P2.evidence(raw,p.frame,[])
  const proof=raw.children.at(-1)
  proof.open=true;proof.ontoggle()
  assert.deepEqual(JSON.parse(proof.children.at(-1).textContent),p.frame)
})
function playback(){
  const e=env(),requests=[]
  class Trajectory{
    constructor(){this.plane={};this.line={material:{clone(){return {color:{setHex(){}},dispose(){}}}}}}
    render(){}reset(){}dispose(){}
  }
  const scene={scene:{children:[]},trjMap:new Map(),trjTransparentMap:new Map(),egoMap:new Map(),
    sceneParser:{},hadmap:{loaded:()=>true,findHadmap:()=>true},loadHadmap:()=>true,
    createSelf(){this.egoMap.set('1',{model:{}});this.trjMap.set('1',new Trajectory())},
    resetSelf(){},clearDynamicSceneData(){},renderScene(){},clearScene(){},change2TopCamera(){},
    processTrafficLoc(){},processSelfLoc(){},locateObject(){}}
  e.window.t100Native={desktop:{history:true},player:{wrapper:{playerScene:scene}}}
  e.fetch=async (url,opts)=>{
    assert(!opts.method,'read-only')
    requests.push(url)
    let value
    if(url==='/api/runs')value={runs:[run]}
    else if(url.startsWith('/api/config'))value={native_map:'site'}
    else if(url.startsWith('/api/runs/unique/frame'))value=packet(+url.split('sim_ms=')[1])
    else if(url==='/api/runs/unique')value={outcome:{}}
    else if(url==='/api/v2/runs/unique?markers=1')value={markers:[{sim_ms:5000,name:'fault'}]}
    else if(url==='/api/p2/live')value=e.live
    else throw Error('unexpected API '+url)
    return {ok:true,json:async()=>value}
  }
  e.load('native-replay.js')
  e.start=options=>e.window.t100Replay.mount(e.document.body,{api:'',baselineId:run.run_id,p2:meta,
     setPlayerVisible:()=>{},...options})
  return e
}
test('read-only replay follows the chosen marker via the native entry and seek path',async()=>{
  const e=playback(),view=e.start({initialTime:5000})
  await view.ready
  assert.equal(e.frames.at(-1)?.p.sample_ms,5000,e.document.body.textContent)
  assert(e.byId('t100-rerun').hidden)
  e.window.t100HistoryPlayback.seek(0)
  await new Promise(resolve=>setImmediate(resolve))
  assert.equal(e.frames.at(-1)?.p.sample_ms,0)
  await view.dispose()
})
test('live follow can be held and resumed without controlling the run or crossing sessions',async()=>{
  const e=playback()
  const update=t=>e.live={run:{...run,snapshot:{...run.snapshot,p2_mvp:meta},status:'recording',last_ms:t},packet:packet(t)}
  const view=e.start({live:update(100)})
  await view.ready
  assert.equal(e.frames.at(-1)?.p.sample_ms,100,e.document.body.textContent)
  update(200);await e.timers.shift()()
  assert.equal(e.frames.at(-1)?.p.sample_ms,200)
  e.byId('t100-p2-follow').onclick()
  await new Promise(resolve=>setImmediate(resolve))
  update(300);await e.timers.shift()()
  assert.equal(e.frames.at(-1)?.p.sample_ms,200)
  e.window.t100HistoryPlayback.follow()
  await new Promise(resolve=>setImmediate(resolve))
  assert.equal(e.frames.at(-1)?.p.sample_ms,300)
  e.live={run:{run_id:'new'},packet:packet(400)}
  await e.timers.shift()()
  assert.equal(e.frames.at(-1)?.p.sample_ms,300)
  assert(e.byId('t100-p2-follow').disabled)
  await view.dispose()
})

test('task history, registration, boundary station and C1 timings are independent facts',()=>{
  const e=env(),ui=e.window.t100P2.decision(e.document.body),p=packet(50)
  const {decision,control}=p.frame.p2
  decision.mission={active:false,pending:2,completed:1,reason:'cancelled'}
  decision.settled=true
  decision.constraints.stop_before_s=12.5
  control.diagnostics={processing_ns:125000,round_trip_ns:3500000}
  control.receipt.stopped=false
  ui.update(p,run)
  assert.match(ui.panel.textContent,/待处理　2 · 已结案　1（含取消、失败和拒绝）/)
  assert.match(ui.panel.textContent,/结果登记　已登记/)
  assert.match(ui.panel.textContent,/停稳　未停稳 · 到位　未确认/)
  assert.match(ui.panel.textContent,/作业管理 · 本阶段未启用/)
  assert.match(ui.panel.textContent,/停车界限 s ≤ 12.50 m/)
  assert.match(ui.panel.textContent,/处理耗时　0.125 ms\n服务往返　3.500 ms/)
  decision.origin='independent_guard'
  ui.update(p,run)
  assert.doesNotMatch(ui.panel.textContent,/已结案|结果登记|待处理|停车界限/)
  assert.match(ui.panel.textContent,/任务管理 · 缺测/)
})
test('P2 input objects use the received envelope and exclusive expiry, never scene truth',()=>{
  const api=env().window.t100P2,p=packet(50),f=p.frame
  f.objects=[{x:123}]
  const obs={header:{source:'perception',instance:run.run_id,context:{...f.p2.context},stamp_ms:0,expires_ms:100},
    complete:true,objects:[]}
  f.p2.input={observations:obs}
  assert.equal(api.layers(p).objects.length,0)
  obs.objects.push({pose:{x:8,y:3,yaw:0},length:1,width:1})
  assert.equal(api.layers(p).objects[0].x,8)
  assert(!api.layers(p).expired)
  p.sample_ms=100
  assert(api.layers(p).expired)
  obs.header.context.task='wrong'
  assert.equal(api.layers(p).objects,undefined)
  obs.header.context.task=run.run_id
  obs.complete=false
  assert.equal(api.layers(p).objects,undefined)
})
test('native layers use GP observed time zero and separate rejection from missing geometry; P1 is unchanged',()=>{
  const e=env(),p=packet(50),f=p.frame
  e.document.addEventListener=()=>{}
  e.document.querySelector=()=>e.document.body
  e.ResizeObserver=class{observe(){}disconnect(){}}
  e.window.t100Native={player:{wrapper:{playerScene:{}}}}
  e.window.t100Replay={visibility(){}}
  e.window.t100Decision={mount:()=>({update(){}})}
  e.load('layers.js')
  f.p2.gp={ok:true}
  f.p2.input={observations:{header:{source:'perception',instance:run.run_id,context:f.p2.context,
    stamp_ms:50,expires_ms:150},complete:true,objects:[]}}
  const points=[[0,1],[0,2]]
  p.layers={gp:{points,observed:0}}
  p.actual_path=points
  f.objects=[]
  p.native.markers=points
  e.window.t100Layers.frame(p,run)
  const layers=e.byId('t100-layers'),inset=e.byId('t100-inset')
  assert.match(layers.textContent,/P2 · GP 0.00 s/)
  assert.doesNotMatch(layers.textContent,/GP 缺失/)
  assert.equal(inset.find(n=>n.tag==='output').textContent,'感知输入 0.05 s · 0 项')
  assert(inset.find(n=>n.dataset.layer==='mini-grid').disabled)
  delete p.layers.gp
  e.window.t100Layers.frame(p,run)
  assert.match(layers.textContent,/GP 路线几何缺失/)
  f.p2.gp={ok:false,reason:'unreachable:B'}
  e.window.t100Layers.frame(p,run)
  assert.match(layers.textContent,/GP 已拒绝 · unreachable:B/)
  assert.doesNotMatch(layers.textContent,/GP 缺失|几何缺失/)
  delete f.p2
  p.layers={gp:{points,sample:50}}
  e.window.t100Layers.frame(p,{run_id:'prior',snapshot:{}})
  assert.match(e.byId('t100-layers').textContent,/move_base · GP 0.05 s/)
  assert(!e.byId('t100-inset').find(n=>n.dataset.layer==='mini-grid').disabled)
})

function stopPacket(t=5000){
  const data=packet(t),f=data.frame,p=f.p2
  const pose={x:144.57,y:330,yaw:0}
  const header=(source,stamp)=>({source,instance:run.run_id,context:{...p.context},
    version:1,stamp_ms:stamp,expires_ms:stamp+100,sequence:stamp/50+1})
  Object.assign(f,pose,{speed:1.26643,jerk:.011,control:{brake:.01130229,source_ms:t-50,accepted:true,
    reason:'tracking'},observation:{source:'S',mode:'ideal',state:'empty',sample_ms:t,delivered_ms:t,
    override:null,discarded:[],objects:[],transitions:[],sample_event:null,expires_ms:t+500,pose:{...pose},
    capture:{ms:t,due_ms:t,expires_ms:t+500,ids:[],missed:[],false_ids:[],offsets_m:{}}}})
  p.input={observations:{complete:true,header:header('perception',t-150),objects:[]}}
  p.stop_view={header:header('stop_monitor',t),sample_expires_ms:t+500,grant:2,pose:{...pose},
    profile_sha256:'a'.repeat(64)}
  p.decision.permission={phase:'fault',move:false,grant:2,reason:'perception_invalid_or_expired'}
  p.fault={at_ms:t,kind:'stale_perception',stamp_ms:t-150}
  p.control={receipt:{accepted:true,stopped:false,at_goal:false,header:header('c1',t),grant:2},
    reason:'fault',target_speed:0,brake:.155643799,diagnostics:{lease_received:true,lease_gap_s:.045450923,
      measurement_stamp_ms:t,lease_enabled:false,lease_reason:'accepted',request_seq:t/50+1,
      tracker_executed:false,trajectory_points:0,stationary_ms:0,
      stop:{mode:'controlled',reason:'braking',remaining_steps:14,brake:.155643799,
        available_m:23.112,required_m:.4432513}}}
  return data
}

test('stale planning input and current S-only stop witness are displayed separately',()=>{
  const e=env(),ui=e.window.t100P2.decision(e.document.body),p=stopPacket()
  ui.update(p,run)
  const text=ui.panel.textContent
  assert.match(text,/规划输入　已过期 · 4.85 s 至 4.95 s/)
  assert.match(text,/停车见证　S 同拍空观测 · 5.00 s · 仅供停车/)
  assert.match(text,/受控停车 · controlled/)
  assert.match(text,/本拍制动指令　0.1556438/)
  assert.match(text,/本拍实际制动　0.01130229 · 来自 4.95 s/)
  assert.match(text,/剩余　14 拍 · 需 0.443 m/)
  assert.match(text,/实收间隔　45.451 ms/)
  assert.match(text,/实收轨迹　0 点 · 未跟踪/)
  assert.match(text,/停稳　未停稳/)
  assert.equal(e.window.t100P2.layers(p).state,'expired')
  const raw=new Element('div')
  e.window.t100P2.evidence(raw,p.frame,[])
  const stop=raw.children.find(n=>n.children[0].textContent==='制动与停车见证')
  stop.open=true;stop.ontoggle()
  const record=JSON.parse(stop.children.at(-1).textContent)
  assert.equal(record.stop_view.header.stamp_ms,5000)
  assert.equal(record.planning_observation_header.stamp_ms,4850)
  assert.equal(record.s_observation.capture.ms,5000)
  assert.equal(record.applied.source_ms,4950)
  assert.equal(record.lease_gap_s,.045450923)
})

test('no stale witness, false zero gaps or invented receipt from an unavailable stop source',()=>{
  const e=env(),ui=e.window.t100P2.decision(e.document.body)
  ui.update(stopPacket(),run)
  for(const corrupt of [f=>delete f.observation,f=>f.observation.source='LP',f=>f.observation.objects=[{}],
    f=>f.observation.capture.missed=[1],f=>f.p2.stop_view.header.context.task='wrong',
    f=>f.p2.stop_view.header.stamp_ms-=50,f=>delete f.p2.stop_view,f=>f.p2.stop_view.grant=4,
    f=>f.p2.stop_view.pose.x+=.01]){
    const p=stopPacket()
    corrupt(p.frame)
    delete p.frame.p2.control.diagnostics.lease_gap_s
    ui.update(p,run)
    assert.match(ui.panel.textContent,/独立停车见证缺证/)
    assert.match(ui.panel.textContent,/实收间隔　缺测/)
    assert.doesNotMatch(ui.panel.textContent,/S 同拍空观测|45.451 ms/)
  }
  const p=stopPacket(),f=p.frame
  f.p2.control.diagnostics.stop={mode:'hard',reason:'stop_unauthorized',brake:1}
  f.p2.control.receipt=null
  f.p2.control.brake=1
  f.p2.stop_view=null
  f.control=null
  ui.update(p,run)
  assert.match(ui.panel.textContent,/全制动 · hard/)
  assert.match(ui.panel.textContent,/无受控停车授权/)
  assert.match(ui.panel.textContent,/本拍实际制动　缺测/)
  assert.match(ui.panel.textContent,/停稳　缺测/)
  assert.doesNotMatch(ui.panel.textContent,/受控停车 · controlled/)
})

test('next step uses native seek and only pairs actually delivered consecutive frames',()=>{
  const e=env(),seeks=[]
  e.window.t100HistoryPlayback={seek:ms=>seeks.push(ms)}
  const ui=e.window.t100P2.decision(e.document.body),record={...run,last_ms:5050}
  ui.update(stopPacket(),record)
  const next=ui.panel.find(n=>n.tag==='button'&&n.textContent.includes('查看下一拍实际'))
  assert(!next.disabled)
  next.onclick()
  assert.deepEqual(seeks,[5050])
  assert.doesNotMatch(ui.panel.textContent,/制动量一致/)
  const after=stopPacket(5050)
  after.frame.control={source_ms:5000,accepted:true,reason:'fault',brake:.155643799}
  after.frame.p2.control.diagnostics.stop={mode:'held',reason:'zero_speed',brake:1,
    remaining_steps:0,required_m:0,available_m:23.112}
  after.frame.p2.control.brake=1
  after.frame.speed=0
  ui.update(after,record)
  assert.match(ui.panel.textContent,/本拍实际制动　0.1556438 · 来自 5.00 s/)
  assert.match(ui.panel.textContent,/前拍指令 0.1556438 · 制动量一致/)
  assert.match(ui.panel.textContent,/零速持停 · held/)
  assert.match(ui.panel.textContent,/停稳　未停稳/)
  assert(next.disabled)
  next.onclick()
  assert.deepEqual(seeks,[5050])
  ui.update(stopPacket(),record)
  after.frame.control.brake=.2
  ui.update(after,record)
  assert.match(ui.panel.textContent,/制动量不符/)
  ui.update(stopPacket(),record)
  after.frame.control.source_ms=4950
  ui.update(after,record)
  assert.match(ui.panel.textContent,/相邻拍制动证据缺失或来源不符/)
  ui.update(stopPacket(),record)
  after.frame.p2.context.task='new'
  ui.update(after,{...record,run_id:'new'})
  assert.doesNotMatch(ui.panel.textContent,/前拍指令|制动量一致|制动量不符/)
})

test('deadline check is bound to the recording and distinct from native timeout flags and verdict',async()=>{
  const e=env(),list=new Element('div')
  e.document.body.append(list)
  const item={...meta,run_id:run.run_id,at_ms:5000,complete:true,verdict:'未通过',reason:'Jerk 超限'}
  const request=async path=>({'/api/config?roads=0':{p2_mvp:true},
    '/api/p2/report':{runs:[item]},'/api/runs':{runs:[run]}})[path]
  await e.window.t100P2.install({list,request,guard:fn=>fn()})
  for(const [proof,native,expected] of [
    [undefined,'未知','缺证'],
    [{verified:true,native_flags:'absent',summary:{steps:101,run_id:run.run_id}},'未提供','已核验 101 拍'],
    [{verified:true,native_flags:'partial',summary:{steps:100,run_id:run.run_id}},'部分缺失或异常','缺证'],
    [{verified:true,native_flags:'complete',summary:{steps:101,run_id:'other'}},'完整','缺证'],
    [{verified:false,native_flags:'absent',error:'时钟缺证'},'未提供','未核验 · 时钟缺证'],
    [{verified:1,native_flags:'unrecognized',summary:{steps:101,run_id:run.run_id}},'未知','缺证']
  ]){
    item.deadline_evidence=proof
    await e.byId('t100-p2-report').onclick()
    const dialog=e.byId('t100-p2-dialog')
    const line=dialog.find(n=>'deadline' in n.dataset).textContent
    assert(line.includes('原生逐周期超时字段　'+native))
    assert(line.includes('独立时限回执　'+expected))
    assert.match(dialog.textContent,/未通过/)
    assert.doesNotMatch(line,/验收通过|原生通过/)
    dialog.close()
  }
})

test('decision summary translates real state codes while retaining the original evidence',()=>{
  const e=env(),ui=e.window.t100P2.decision(e.document.body),p=packet(50)
  const {decision:d,control:c}=p.frame.p2
  d.permission.reason='resume_revalidated'
  d.permission.move=true
  d.constraints.reason='constraints_checked'
  d.trajectory={behavior:'avoid_left',reason:'left_return:1073741825'}
  c.reason='tracking'
  const untouched=structuredClone(p)
  ui.update(p,run)
  const summary=()=>ui.panel.find(n=>n.tag==='section').textContent
  assert.match(summary(),/NAV　恢复条件已复核/)
  assert.match(summary(),/LD　已核对障碍约束/)
  assert.match(summary(),/LP　左绕 · 正在回归原路线 #1073741825/)
  assert.match(summary(),/C1　跟踪轨迹 · 指令已受理/)
  assert.match(ui.panel.textContent,/left_return:1073741825/)
  assert.match(ui.panel.textContent,/resume_revalidated/)
  assert.match(ui.panel.textContent,/tracking/)
  assert.deepEqual(p,untouched)
  d.permission.reason='unknown:5'
  d.constraints.reason='road_blocked:1073741825'
  d.trajectory={behavior:'stop',reason:'scene_stop:crossing:3758096390'}
  ui.update(p,run)
  assert.match(summary(),/未知|unknown:5/)
  assert.match(summary(),/LD　道路阻塞 #1073741825/)
  assert.match(summary(),/LP　停车 · 横穿冲突 #3758096390/)
  d.permission.move=false
  d.trajectory=null
  ui.update(p,run)
  assert.match(summary(),/无执行轨迹/)
  delete d.trajectory
  ui.update(p,run)
  assert.match(summary(),/LP　缺测/)
})

// Minimal frames with the wire codes observed in F and G2. Keep the same
// decision panel while seeking so stale translations or receipts are visible.
function review(case_id){
  const e=env(),ui=e.window.t100P2.decision(e.document.body)
  const record={...run,last_ms:85000,snapshot:{p2_mvp:{...meta,case_id,complete:true}}}
  return (t,frame)=>{
    const pkt=packet(t),f=pkt.frame,p=f.p2
    p.case_id=case_id
    frame(p.decision,p.control,f)
    const original=structuredClone(pkt)
    ui.update(pkt,record)
    assert.deepEqual(pkt,original)
    return {summary:ui.panel.find(n=>n.tag==='section').textContent,all:ui.panel.textContent}
  }
}
test('F M04 distinguishes NAV, lease receipt, control refusal and next actual brake',()=>{
  const show=review('M04'),fault='c1_lease_expired_or_withheld',failure='control_rejected:'+fault
  const before=show(25800,(d,c,f)=>{
    d.permission={phase:'running',move:true,grant:1,reason:'route_activated'}
    d.trajectory={behavior:'avoid_left',reason:'left_entry:1073741825'}
    d.pauses=[]
    c.diagnostics={wire_version:2,lease_received:true,lease_enabled:false,lease_reason:'accepted',
      trajectory_points:286,tracker_executed:false,fault}
    c.reason=fault
    c.receipt={accepted:false,stopped:false,at_goal:false}
    f.p2.protection=f.failed=failure
    f.control={accepted:true,source_ms:25750,brake:0,reason:'tracking'}
  })
  assert.match(before.summary,/运动租约已过期或未获放行 · 指令未受理/)
  assert.match(before.summary,/租约　已实收 · 未启用/)
  assert.match(before.all,/权限 #1 · 允许运动/)
  assert.match(before.all,/保护与制动 · C1 拒绝执行/)
  assert.match(before.all,/实收间隔　缺测/)
  assert.match(before.all,/实收轨迹　286 点 · 未跟踪/)
  assert(before.all.includes(failure))
  assert.doesNotMatch(before.all,/规划允许运动|已停稳|租约超时/)
  const after=show(25850,(d,c,f)=>{
    f.p2.decision={origin:'independent_guard',permission:{phase:'fault',move:false,grant:2,reason:failure}}
    c.reason='fault'
    c.receipt={accepted:true,stopped:false,at_goal:false}
    f.p2.protection=failure
    f.control={accepted:false,source_ms:25800,brake:1,reason:failure}
  })
  assert.match(after.summary,/本拍实际制动　1 · 来自 25.80 s/)
  assert.match(after.summary,/前拍指令未确认采纳/)
  assert.match(after.all,/权限 #2 · 禁止运动/)
  assert.doesNotMatch(after.summary,/开始绕行|制动量一致/)
  const missing=show(25900,(d,c)=>{delete c.receipt})
  assert.match(missing.summary,/C1 回执缺测/)
  assert.match(missing.summary,/停稳　缺测 · 到位　缺测/)
  assert.doesNotMatch(missing.summary,/已受理|已实收|C1 拒绝执行/)
})
test('M08 and M09 distinguish release of one pause source from actual resumption',()=>{
  for(const id of ['M08','M09']){
    const show=review(id)
    const step=(t,pauses,source,cmd)=>show(t,(d,c,f)=>{
      const active=!pauses.length
      d.pauses=pauses
      d.permission={phase:active?'running':t<6700?'stopping':'held',move:active,
        reason:active?'resume_revalidated':t<6700?'stopping_for_pause':'pause_stopped'}
      d.trajectory=active?{behavior:'follow',reason:'route_follow'}:null
      if(cmd){
        f.p2.input={events:[{header:{source},command:cmd}]}
        d.event_results=[{ok:true,reason:cmd==='pause'?'pause_received':'release_received'}]
      }
      c.receipt.stopped=t>=6700&&(!active||!!cmd)
      c.reason=active?'tracking':d.permission.phase
      c.diagnostics={lease_received:true,lease_enabled:active}
    })
    assert.match(step(5000,['operator:user'],'operator','pause').summary,/暂停来源　用户暂停/)
    if(id==='M09'){
      const two=step(5500,['operator:user','supervisor:upstream'],'supervisor','pause')
      assert.match(two.summary,/暂停来源　用户暂停、上游暂停/)
      assert.match(two.all,/operator:user/)
      const partial=step(9000,['supervisor:upstream'],'operator','resume')
      assert.match(partial.summary,/请求回执　用户 · 收到解除暂停请求 · 已受理/)
      assert.match(partial.summary,/暂停来源　上游暂停/)
      assert.doesNotMatch(partial.summary,/恢复条件已复核|用户暂停/)
      assert.doesNotMatch(step(10000,['supervisor:upstream']).summary,/请求回执|恢复条件已复核/)
    }
    const release=id==='M09'?12000:10000
    const resumed=step(release,[],id==='M09'?'supervisor':'operator','resume')
    assert.match(resumed.summary,/恢复条件已复核\n暂停来源　无/)
    assert.match(resumed.summary,/停稳　已确认/)
    assert.match(step(release+50,[]).summary,/停稳　未停稳/)
  }
})
test('M04 retained static footprint remains local to each module and current frame',()=>{
  const show=review('M04')
  const step=(t,ld,lp)=>show(t,(d,c)=>{
    d.permission={phase:'running',move:true,reason:'route_activated'}
    d.constraints={reason:ld}
    d.trajectory={behavior:lp==='route_follow'?'follow':'avoid_left',reason:lp}
    c.reason='tracking'
  })
  const lp='left_return:1073741825:retained_footprint'
  const both=step(38100,'retained_footprint:1073741825',lp)
  assert.match(both.summary,/LD　沿用静障占用轮廓 #1073741825/)
  assert.match(both.summary,/正在回归原路线 #1073741825（沿用静障占用轮廓）/)
  assert(both.all.includes(lp))
  assert.match(step(46150,'clear',lp).summary,/LD　本帧未检出目标\nLP　左绕 · 正在回归原路线 .*沿用静障占用轮廓/)
  assert.doesNotMatch(step(47850,'clear','route_follow').all,/沿用静障|retained_footprint/)
  const unknown=step(47900,'constructor',lp+':unexpected')
  assert(unknown.summary.includes('constructor'))
  assert(unknown.summary.includes(lp+':unexpected'))
})
test('M05 / M06 stop requests never imply a confirmed stop or arrival',()=>{
  for(const [code,label] of [['approach_stop:road_blocked:1073741825','减速接近停车点'],
    ['scene_stop:road_blocked:1073741825','请求停车'],
    ['scene_stop:crossing_clear_pending','等待确认横穿区域清空']]){
    const {summary,all}=review(code.includes('crossing')?'M06':'M05')(14900,(d,c)=>{
      d.permission={phase:'running',move:true,reason:'route_activated'}
      d.trajectory={behavior:code.startsWith('approach')?'follow':'stop',reason:code}
      c.diagnostics={lease_received:true,lease_enabled:true}
      c.reason=code
      c.receipt.stopped=false
    })
    assert(summary.includes(label)&&all.includes(code))
    assert.match(summary,/停稳　未停稳 · 到位　未确认/)
    assert.doesNotMatch(summary,/已停稳|已停车|已到达/)
  }
})
test('report and per-frame protection details distinguish expiry, timeout and process exit',async()=>{
  for(const [reason,detail,label] of [['perception_invalid_or_expired',null,'感知无效或过期'],
    ['planner_timeout','planner_wait','规划超时'],['planner_exit','module_exit','规划进程退出']]){
    const [row]=await reportRows([{...meta,run_id:run.run_id,complete:true,reason,verdict:'待核验'}],[run])
    assert(row.children[2].text.includes(label.replace('进程','')))
    assert.equal(row.children[2].title,reason)
    const {summary,all}=review('M11')(5000,(d,c,f)=>{
      f.p2.fault={kind:detail?reason:'stale_perception',at_ms:5000,detail}
      if(detail)d.origin='independent_guard'
      d.permission={reason,phase:'fault',move:false}
      c.reason='fault'
    })
    assert(summary.includes(label)&&all.includes(reason))
    if(detail)assert(summary.includes(detail))
  }
})
test('a missing recorded map blocks the player instead of attempting a different map',async()=>{
  const e=playback(),scene=e.window.t100Native.player.wrapper.playerScene
  let loaded=0,refresh=0
  scene.hadmap.findHadmap=()=>false
  scene.hadmap.loadHadmapinfo=async()=>{refresh++}
  scene.loadHadmap=async()=>{loaded++;return true}
  const view=e.start({initialTime:5000})
  await view.ready
  assert.equal(loaded,0)
  assert.equal(refresh,1)
  assert.equal(e.frames.length,0)
  assert.match(e.document.body.textContent,/原生地图目录缺少此录制对应的地图/)
  await view.dispose()
})
