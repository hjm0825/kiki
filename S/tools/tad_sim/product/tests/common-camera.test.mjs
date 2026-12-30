import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const source=readFileSync(new URL('../desktop/common-window.js',import.meta.url),'utf8')
const item={slot:1,repeat:1,condition_hash:'c'.repeat(64),run_id:'2'.repeat(32),
  case_id:'S01-x',engineering:false,complete:true,verdict:'符合'}
const blue='#61b7ff',orange='#ffb258',grey='#abbacd'
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,a+' != '+b)
const approx=(actual,expected)=>{assert.equal(actual.length,expected.length);actual.forEach((x,i)=>close(x,expected[i]))}

function fixture(){
  const samples=(t,left)=>[0,1,2,3].map(i=>{
    const x=(left?-22:29)+i/2,y=(left?1:-1)+i/10,ms=t+50*i
    return {ms,x,y,yaw:0,speed:1,clearance:1,acceleration:0,jerk:i?0:null,
      plan:{ms,points:[[x,y],[x+1,y+1],[x+3,y]],total:3}}
  })
  return {slot:1,repeat:1,cid:item.condition_hash,run_id:item.run_id,case_id:item.case_id,
    p1_result:'失败',p2_result:item.verdict,p1_id:'1'.repeat(32),control:'C1.0.0',sample_ms:50,
    status:'同窗观测',limits:[],envelope:{front:2,rear:1,left:1,right:1},
    obstacles:[{x:12,y:1,yaw:0,width:2,length:3}],
    window:{anchor:'first_received_objects',objects:['5'],duration_ms:150,samples:4,p1_start_ms:50,p2_start_ms:200},
    samples:{p1:samples(50,true),p2:samples(200,false)},
    metrics:Object.fromEntries(['jerk','accel','clearance','collision','lat_acc','steer_jitter','curvature_change']
      .map(k=>[k,{p1:{value:2},p2:{value:1},delta:-1}]))}
}

// Capture canvas drawing operations independently of the camera's readout.
// No production test hooks, GPU or timers are required.
async function widget(data=fixture(),width=523,height=151,dpr=1){
  const nodes=[],noop=()=>{}
  let timer,resize,disconnected=false,closed,jump
  const env={window:{devicePixelRatio:dpr,setInterval(fn,n){assert.equal(n,50);timer=fn;return 20},
    clearInterval(id){assert.equal(id,20);timer=null}},
    ResizeObserver:class{constructor(cb){resize=cb}observe(){}disconnect(){disconnected=true}},
    Option:class{constructor(label,value){this.label=label;this.value=value}}}
  vm.runInNewContext(source,env)
  function create(parent,tag,textContent='',cls=''){
    let origin,points,dash,captured
    const boxes=[],lines=[]
    const ctx=new Proxy({
      translate(...xy){origin=xy},
      strokeRect(...rect){boxes.push({color:this.strokeStyle,origin,rect})},
      beginPath(){points=[]},moveTo(...xy){points.push(xy)},lineTo(...xy){points.push(xy)},
      setLineDash(seq){dash=seq.length>0},stroke(){lines.push({color:this.strokeStyle,points,dash})}
    },{get:(t,k)=>t[k]??noop})
    const node={tag,cls,textContent,style:{},dataset:{},children:[],boxes,lines,
      clientWidth:width,clientHeight:height,getContext:()=>ctx,classList:{toggle:noop},
      setAttribute(k,v){this[k]=v},add(opt){this.value??=opt.value;this.children.push(opt)},
      set width(n){boxes.length=0;lines.length=0;this.deviceWidth=n},
      getBoundingClientRect(){return {left:10,top:15,width:this.clientWidth,height:this.clientHeight}},
      focus:noop,setPointerCapture(id){captured=id},hasPointerCapture:id=>id===captured,
      releasePointerCapture(id){assert.equal(captured,id);captured=undefined},
      replaceChildren(){this.children=[]}}
    parent?.children.push(node);nodes.push(node)
    return node
  }
  const main=create(null,'section'),footer=create(null,'footer'),message=create(footer,'output')
  const root={open:true,addEventListener(name,fn){assert.equal(name,'close');closed=fn},
    close(){this.open=false;closed?.()}}
  const M={tick:Number.isSafeInteger,time:t=>t+' ms',measure:(n,u)=>n==null?'缺测':n+' '+u,
    state:String,val:String}
  const tools={M,create,dialog:()=>({main,footer,message,root}),request:async()=>data,details:noop,
    button(p,label,fn){const n=create(p,'button',label);n.click=fn;return n}}
  await env.window.t100CommonWindow.show(tools,item,t=>{jump=t})
  const find=label=>nodes.find(n=>n['aria-label']===label)
  const mode=find('视角联动')
  const select=(label,value)=>{
    const s=find(label)
    assert.ok(!s.disabled&&s.children.some(o=>o.value===value&&!o.disabled))
    s.value=value;s.onchange()
  }
  return {data,nodes,message,main,mode,root,resize,slider:find('同窗帧号'),
    maps:nodes.filter(n=>n.dataset.cameraSide),running:()=>!!timer,nextTick:()=>timer(),
    disconnected:()=>disconnected,jump:()=>jump,
    click(label){const n=nodes.find(x=>x.tag==='button'&&x.textContent===label);assert.ok(!n.disabled);return n.click()},
    view:value=>select('视角联动',value),layer:value=>select('轨迹叠加类型',value)}
}

const camera=c=>[+c.dataset.centerX,+c.dataset.centerY,+c.dataset.pxPerM]
const project=(c,x,y)=>{
  const [cx,cy,s]=camera(c)
  return [c.clientWidth/2+(x-cx)*s,c.clientHeight/2-(y-cy)*s]
}
function event(c,name,args){
  let blocked=false
  c['on'+name]({preventDefault(){blocked=true},stopPropagation(){},...args})
  return blocked
}
const wheel=(c,deltaY,x=0,y=0)=>event(c,'wheel',{deltaY,clientX:10+c.clientWidth/2+x,clientY:15+c.clientHeight/2+y})
const key=(c,key,extra={})=>event(c,'keydown',{key,...extra})
const down=(c,id=1)=>event(c,'pointerdown',{button:0,pointerId:id,clientX:50,clientY:75})
const move=(c,x,y,id=1)=>event(c,'pointermove',{buttons:1,pointerId:id,clientX:50+x,clientY:75+y})
const end=(c,id=1)=>event(c,'pointerup',{pointerId:id})
const trails=c=>c.lines.filter(l=>l.color===blue||l.color===orange)
function cars(ui){
  for(const [j,c] of ui.maps.entries()){
    const f=ui.data.samples[j?'p2':'p1'][Number(ui.slider.value)]
    assert.deepEqual(c.boxes.map(b=>b.color),[grey,j?orange:blue])
    approx(c.boxes[0].origin,project(c,12,1))
    approx(c.boxes[1].origin,project(c,f.x,f.y))
    close(c.boxes[1].rect[2],3*camera(c)[2])
  }
}
test('separate following keeps both reference points centred and their north-up scales equal',async()=>{
  const ui=await widget(),[a,b]=ui.maps
  assert.deepEqual(ui.mode.children.map(o=>o.value),['follow','linked','independent'])
  assert.equal(ui.mode.value,'follow')
  assert.deepEqual(ui.maps.map(c=>c.tabIndex),[0,0])
  const base=Math.min((523-24)/20,(151-36)/10)
  approx(camera(a),[-22,1,base]);approx(camera(b),[29,-1,base])
  assert.ok(wheel(b,-100,71,-31))
  assert.ok(key(a,'+'));key(a,'-')
  ui.click('下一帧')
  cars(ui)
  for(const c of ui.maps){
    approx(c.boxes[1].origin,[523/2,151/2])
    close(camera(c)[2],base*1.25)
  }
  down(a);move(a,60,15);end(a)
  approx(camera(a),[-21.5,1.1,base*1.25])
  key(b,'Home')
  close(camera(a)[2],base);close(camera(b)[2],base)
})

test('linked dragging translates the same landmark in both windows, with cursor anchored zoom',async()=>{
  const ui=await widget(),[a,b]=ui.maps
  ui.view('linked')
  const [x,y,s]=camera(a)
  approx([x,y,s],[4.25,.15,Math.min((523-24)/(52.5+8),(151-36)/(2.3+8))])
  const [u,v]=a.boxes[0].origin
  down(b);move(b,22,-8);move(b,34,-15);end(b)
  for(const c of ui.maps){
    approx(camera(c),[x-34/s,y-15/s,s])
    approx(c.boxes[0].origin,[u+34,v-15])
  }
  wheel(a,-100,u+34-a.clientWidth/2,v-15-a.clientHeight/2)
  for(const c of ui.maps)approx(c.boxes[0].origin,[u+34,v-15])
  key(b,'ArrowRight');key(a,'ArrowUp',{shiftKey:true})
  for(const c of ui.maps)approx(c.boxes[0].origin,[u+10,v+49])
  approx(camera(a),camera(b));cars(ui)
  ui.click('重置视角');approx(camera(a),[x,y,s]);approx(camera(b),[x,y,s])
})

test('independent mouse and keyboard focus never retarget the other window, even on resize',async()=>{
  const ui=await widget(fixture(),560,210,2),[a,b]=ui.maps
  ui.view('independent')
  const left=camera(a),right=camera(b),landmark=a.boxes[0].origin
  wheel(b,-1);key(b,'ArrowDown');down(b);move(b,50,9);end(b)
  approx(camera(a),left);approx(a.boxes[0].origin,landmark)
  const z=right[2]*1.25
  approx(camera(b),[right[0]-50/z,right[1]-15/z,z])
  const changed=camera(b)
  key(a,'=');key(a,'ArrowLeft')
  for(const c of ui.maps){c.clientWidth=440;c.clientHeight=135}
  ui.resize();approx(camera(b),changed);cars(ui)
  assert.equal(a.deviceWidth,880)
  ui.view('linked');ui.view('independent')
  approx(camera(b),changed)
  key(a,'Home');approx(camera(b),changed)
  ui.click('跟随车辆');assert.equal(ui.mode.value,'follow')
  ui.click('全程视野');assert.equal(ui.mode.value,'independent')
  assert.notDeepEqual(camera(b),changed)
})

test('switching view while playing never starts, stops or seeks the clock or alters either archive',async()=>{
  const ui=await widget(),[a,b]=ui.maps,original=JSON.stringify(ui.data)
  ui.click('播放');ui.nextTick()
  for(const view of ['linked','independent','follow']){
    ui.view(view);wheel(b,-100);key(a,'Home');ui.layer('actual')
    assert.equal(+ui.slider.value,1);assert.ok(ui.running())
    assert.deepEqual(ui.maps.map(c=>+c.dataset.frameIndex),[1,1])
  }
  ui.nextTick();ui.click('暂停');ui.view('linked');key(a,'ArrowLeft')
  assert.equal(+ui.slider.value,2);assert.ok(!ui.running())
  assert.equal(JSON.stringify(ui.data),original)
  await ui.click('定位到 P2 原生回放')
  assert.equal(ui.jump(),300);assert.ok(ui.disconnected())
})

test('actual and LP overlays project recorded points in each view with one local car and no future path',async()=>{
  const ui=await widget()
  ui.click('下一帧')
  for(const mode of ['follow','linked','independent']){
    ui.view(mode)
    for(const layer of ['actual','lp']){
      ui.layer(layer);cars(ui)
      for(const c of ui.maps){
        assert.deepEqual(trails(c).map(l=>[l.color,l.dash]),[[blue,false],[orange,true]])
        for(const [i,k] of ['p1','p2'].entries()){
          const samples=ui.data.samples[k]
          const expected=layer==='actual'?samples.slice(0,2).map(f=>[f.x,f.y]):samples[1].plan.points
          const path=trails(c)[i].points
          assert.equal(path.length,expected.length)
          expected.forEach((p,j)=>approx(path[j],project(c,...p)))
        }
      }
    }
  }
  ui.layer('own')
  const [a,b]=ui.maps
  assert.deepEqual(trails(a).map(l=>l.color),[blue,blue])
  assert.deepEqual(trails(b).map(l=>l.color),[orange,orange])
  ui.click('叠加到同一坐标')
  assert.ok(b.hidden&&ui.mode.disabled)
  assert.deepEqual(a.boxes.map(b=>b.color),[grey,blue,orange])
  ui.layer('lp')
  assert.ok(!b.hidden&&!ui.mode.disabled);cars(ui)
})

test('malformed or future LP is suppressed locally without inferring a history segment',async()=>{
  for(const patch of [{ms:250},{ms:'50'},{total:2},{points:[[1,2],[Infinity,2]]},{points:[]},{points:[[0,0],[0,false]]}]){
    const d=fixture()
    Object.assign(d.samples.p1[0].plan,patch)
    const ui=await widget(d)
    ui.layer('lp');ui.view('linked')
    for(const c of ui.maps)assert.deepEqual(trails(c).map(l=>l.color),[orange])
    assert.ok(ui.nodes.some(n=>n.textContent==='无可展示的有效规划轨迹'))
    ui.click('下一帧')
    for(const c of ui.maps)assert.deepEqual(trails(c).map(l=>l.color),[blue,orange])
  }
})

test('projection refuses missing vehicle dimensions, bad obstacles and unusable world positions',async()=>{
  for(const mutate of [d=>d.envelope.rear=0,d=>d.envelope=null,d=>d.obstacles[0].width='1',
      d=>delete d.obstacles[0].yaw,d=>d.obstacles[0].y=Infinity,d=>d.samples.p2[0].x=Number.MAX_VALUE]){
    const d=fixture();mutate(d)
    const ui=await widget(d)
    assert.equal(ui.message.textContent,'同窗资料缺证');assert.equal(ui.main.children.length,1)
    assert.equal(ui.maps.length,0)
  }
})

test('pointer loss, foreign pointers, unbound keys and hidden maps cannot corrupt a camera',async()=>{
  const ui=await widget(),[a,b]=ui.maps
  ui.view('linked')
  const base=camera(a)
  down(a);assert.ok(a.hasPointerCapture(1))
  move(a,10,20,2);move(b,10,20);move(a,NaN,10);end(a,2)
  approx(camera(a),base)
  event(a,'pointercancel',{pointerId:1})
  move(a,10,20);assert.ok(!a.hasPointerCapture(1))
  assert.equal(wheel(b,NaN),false)
  assert.equal(key(b,'+',{ctrlKey:true}),false)
  assert.equal(key(a,'Tab'),false)
  approx(camera(a),base)
  down(a);ui.view('independent');assert.ok(!a.hasPointerCapture(1))
  ui.click('叠加到同一坐标')
  const only=camera(a)
  assert.equal(wheel(b,-100),false);assert.equal(key(b,'Home'),false);approx(camera(a),only)
  down(a);ui.click('播放');ui.root.close()
  assert.ok(!a.hasPointerCapture(1)&&ui.disconnected()&&!ui.running())
})

test('zoom clamping remains reversible after saturating either end',async()=>{
  const ui=await widget(),[a,b]=ui.maps
  for(const mode of ['follow','linked','independent']){
    ui.view(mode)
    const s=camera(a)[2]
    for(let i=0;i<32;i++)wheel(a,-9999)
    close(camera(a)[2],s*32)
    for(let i=0;i<32;i++)wheel(a,9999)
    close(camera(a)[2],s*.25)
    assert.ok(camera(b).every(Number.isFinite));key(a,'Home')
    close(camera(a)[2],s)
  }
})

test('GP overlays use the same world projection as the local car and only the committed side',async()=>{
  const d=fixture(),bundle='b'.repeat(64)
  const route={bundle,sequence:1,source_ms:0,committed_ms:0,sha256:'a'.repeat(64)}
  d.proof={comparison:{scene:{bundle}}}
  d.gp_paths={
    p1:[{...route,run_id:d.p1_id,version:'P1.0.0',source:'/move_base/GlobalPlanner/plan',
      task:d.p1_id+'/1',attempt_ms:0,committed_ms:100,source_ms:50,observed_ms:50,
      points:[[-50,3],[-2,0],[55,-4]]}],
    p2:[{...route,run_id:d.run_id,version:'P2.0.0',source:'route.json',task:d.run_id,
      expires_ms:300,digest:'e'.repeat(32),points:[[-40,1],[1,2],[58,-3]]}]
  }
  for(const fs of Object.values(d.samples))for(const f of fs)f.gp=0
  const ui=await widget(d,520,150,1.5)
  ui.view('linked');ui.layer('gp')
  const [a,b]=ui.maps
  approx(camera(a),[(-40+58)/2,(2-3)/2,Math.min((520-24)/(58+40+8),(150-36)/(5+8))])
  for(const c of ui.maps)assert.deepEqual(trails(c).map(l=>l.color),[orange])
  ui.click('下一帧')
  approx(camera(a),[4,-.5,Math.min((520-24)/(108+8),(150-36)/(7+8))])
  for(const mode of ['linked','follow','independent']){
    ui.view(mode);wheel(b,-100)
    if(mode!=='follow'){down(a);move(a,-10,10);end(a)}
    cars(ui)
    for(const c of ui.maps){
      const lines=trails(c)
      assert.deepEqual(lines.map(l=>[l.color,l.dash]),[[blue,false],[orange,true]])
      for(const [i,k] of ['p1','p2'].entries()){
        const points=d.gp_paths[k][0].points
        assert.equal(lines[i].points.length,points.length)
        points.forEach((p,j)=>approx(lines[i].points[j],project(c,...p)))
      }
    }
  }
  ui.click('下一帧')
  for(const c of ui.maps)assert.deepEqual(trails(c).map(l=>l.color),[blue])
  ui.click('上一帧');ui.click('上一帧')
  for(const c of ui.maps)assert.deepEqual(trails(c).map(l=>l.color),[orange])
})

test('reset and switching from stacked overview keep prior unstacked inspections separate',async()=>{
  const ui=await widget(),[a,b]=ui.maps
  ui.view('independent');key(a,'ArrowLeft');key(b,'+')
  const left=camera(a),right=camera(b)
  ui.click('叠加到同一坐标')
  const full=camera(a)
  wheel(a,-1);key(a,'ArrowUp')
  assert.notDeepEqual(camera(a),full)
  ui.click('重置视角');approx(camera(a),full)
  ui.click('并排查看')
  approx(camera(a),left);approx(camera(b),right)
  ui.main.scrollTop=430;ui.view('linked')
  assert.equal(ui.main.scrollTop,0)
  ui.layer('actual');ui.view('independent');ui.layer('own')
  approx(camera(a),left);approx(camera(b),right)
})
