import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'
import assert from 'node:assert/strict'

const source=readFileSync(new URL('../desktop/common-window.js',import.meta.url),'utf8')
const item={slot:1,repeat:1,condition_hash:'c'.repeat(64),run_id:'2'.repeat(32),
  case_id:'S01-x',engineering:false,complete:true,verdict:'符合'}
const color={p1:'#61b7ff',p2:'#ffb258',delta:'#d6a4ff',cursor:'#d1e1fa',hover:'#43dfc6'}
const near=(x,y)=>assert.ok(Math.abs(x-y)<1e-8,x+' != '+y)
const labels=['speed','acceleration','jerk']
function fixture(){
  // The second tick is the Q16.4 example, not a measured acceptance run.
  const samples=(t,speed,acceleration,jerk,clearance)=>{
    const series=[acceleration-jerk/20,acceleration,-.23,0,.15]
    return series.map((a,i)=>({ms:t+i*50,x:10+i,y:3,yaw:0,speed:i===1?speed:i*.2,
      acceleration:a,jerk:i?(a-series[i-1])*20:null,clearance}))
  }
  return {slot:1,repeat:1,cid:item.condition_hash,run_id:item.run_id,case_id:item.case_id,
    p1_result:'失败',p2_result:item.verdict,p1_id:'1'.repeat(32),control:'C1.0.0',sample_ms:50,
    status:'同窗观测',limits:[],envelope:{front:2,rear:1,left:1,right:1},obstacles:[],
    window:{anchor:'first_received_objects',objects:['5'],duration_ms:200,samples:5,p1_start_ms:10000,p2_start_ms:12000},
    samples:{p1:samples(10000,1.68,-1.49,.60,.85),p2:samples(12000,1.57,-.43,1.28,1.12)},
    metrics:Object.fromEntries(['jerk','accel','clearance','collision','lat_acc','steer_jitter','curvature_change']
      .map(k=>[k,{p1:{value:2},p2:{value:1},delta:-1}]))}
}

function renderer(storage){
  let timer
  const env={window:{localStorage:storage,setInterval(fn){timer=fn;return 7},clearInterval(){timer=null}},
    ResizeObserver:class{observe(){}disconnect(){}},
    Option:class{constructor(title,value){this.title=title;this.value=value}}}
  vm.runInNewContext(source,env)
  return {api:env.window.t100CommonWindow,tick:()=>timer(),playing:()=>!!timer}
}

async function open(context=renderer(),data=fixture()){
  const nodes=[],noop=()=>{}
  let jump
  function create(parent,tag,textContent='',cls=''){
    let points,dash
    const strokes=[],ctx=new Proxy({
      beginPath(){points=[]},moveTo(...p){points.push(['M',...p])},lineTo(...p){points.push(['L',...p])},
      setLineDash(a){dash=a.length>0},stroke(){strokes.push({color:this.strokeStyle,dash,points})}
    },{get:(t,k)=>t[k]??noop})
    const n={tag,cls,className:cls,textContent,children:[],dataset:{},style:{},strokes,
      focus:noop,classList:{toggle:noop},clientWidth:1088,clientHeight:102,getContext:()=>ctx,set width(_){strokes.length=0},
      setAttribute(k,v){this[k]=v},add(opt){this.value??=opt.value;this.children.push(opt)},
      replaceChildren(...children){this.children=children}}
    parent?.children.push(n);nodes.push(n);return n
  }
  const main=create(null,'section'),footer=create(null,'footer'),message=create(footer,'output')
  const root={open:true,addEventListener:noop,close(){this.open=false}}
  const M={tick:Number.isSafeInteger,time:t=>(t/1000).toFixed(3)+' s',measure:(n,u)=>n==null?'缺测':n.toFixed(3)+' '+u,
    state:String,val:String}
  const tools={M,create,dialog:()=>({main,footer,message,root}),request:async()=>data,details:noop,
    button(p,label,fn){const n=create(p,'button',label);n.click=fn;return n}}
  await context.api.show(tools,item,t=>{jump=t})
  const find=k=>nodes.find(n=>n['aria-label']===k)
  const list=nodes.find(n=>n.cls==='p2-window-plots')
  const row=k=>list.children.find(n=>n.dataset.curveField===k)
  const field=k=>row(k).children[0].children
  return {nodes,message,main,ctx:context,data,jump:()=>jump,slider:find('同窗帧号'),primary:find('同窗实测曲线'),
    clock:nodes.find(n=>n.cls==='p2-window-clock'),maps:nodes.filter(n=>n.dataset.cameraSide),
    order:()=>list.children.filter(n=>!n.hidden).map(n=>n.dataset.curveField),row,
    plot:(k,kind='pair')=>row(k).children.find(n=>n.dataset.plot===kind),
    action:(k,a)=>field(k).find(n=>n.dataset.curveAction===a),
    value:(k,v)=>field(k).find(n=>n.dataset.value===v),
    click(label){const n=nodes.find(n=>n.tag==='button'&&n.textContent===label);assert.ok(!n.disabled);return n.click()},
    select(label,key){
      const s=find(label)
      assert.ok(!s.disabled&&s.children.some(o=>o.value===key&&!o.disabled))
      s.value=key;s.onchange()
    }}
}
function pointer(c,i,click=false){
  c[click?'onclick':'onmousemove']({offsetX:68+(c.clientWidth-88)*i/4})
}
function key(c,key){
  let consumed=false
  c.onkeydown({key,preventDefault(){consumed=true},stopPropagation(){}})
  return consumed
}
function display(ui,k){
  return ['p1','p2','delta'].map(side=>ui.value(k,side).textContent)
}

test('default stack shares one clock and labels the first Jerk gap without converting it to zero',async()=>{
  const ui=await open()
  assert.deepEqual(ui.order(),labels)
  assert.equal(ui.primary.value,'speed')
  assert.equal(ui.clock.textContent,'选中 +0.000 s　P1 10.000 s　P2 12.000 s')
  assert.deepEqual(display(ui,'jerk'),['P1 缺测','P2 缺测','差值 缺测'])
  assert.equal(ui.value('jerk','p1').title,'首帧无窗内前值')
  assert.match(ui.plot('jerk').title,/首帧无窗内前值/)
  assert.equal(ui.value('speed','p1').textContent,'P1 0.000 m/s')
  for(const k of labels){
    const canvas=ui.plot(k)
    for(const side of ['p1','p2']){
      const draw=canvas.strokes.find(s=>s.color===color[side])
      assert.equal(draw.dash,side==='p2')
      assert.equal(draw.points[0][1],k==='jerk'?318:68)
      assert.equal(draw.points.length,k==='jerk'?4:5)
    }
    assert.equal(ui.plot(k,'delta').hidden,true)
  }
})
test('hover reads both raw clocks, signed quantities and candidate-minus-baseline without seeking',async()=>{
  const ui=await open()
  ui.select('添加同窗曲线','clearance')
  ui.click('显示差值曲线')
  pointer(ui.plot('acceleration','delta'),1)
  assert.equal(ui.clock.dataset.kind,'hover')
  assert.equal(ui.clock.textContent,'悬停 +0.050 s　P1 10.050 s　P2 12.050 s')
  assert.deepEqual(display(ui,'speed'),['P1 1.680 m/s','P2 1.570 m/s','差值 -0.110 m/s'])
  assert.deepEqual(display(ui,'acceleration'),['P1 -1.490 m/s²','P2 -0.430 m/s²','差值 +1.060 m/s²'])
  assert.deepEqual(display(ui,'jerk'),['P1 0.600 m/s³','P2 1.280 m/s³','差值 +0.680 m/s³'])
  assert.deepEqual(display(ui,'clearance'),['P1 0.850 m','P2 1.120 m','差值 +0.270 m'])
  for(const k of ui.order())for(const kind of ['pair','delta']){
    const plot=ui.plot(k,kind)
    assert.ok(!plot.hidden)
    assert.equal(plot.dataset.frameIndex,'0');assert.equal(plot.dataset.readIndex,'1')
    assert.equal(plot.strokes.find(s=>s.color===color.cursor).points[0][1],68)
    assert.equal(plot.strokes.find(s=>s.color===color.hover).points[0][1],318)
    if(kind==='delta')assert.ok(plot.strokes.some(s=>s.color===color.delta))
  }
  assert.equal(+ui.slider.value,0)
  assert.deepEqual(ui.maps.map(c=>c.dataset.frameIndex),['0','0'])
  ui.plot('acceleration','delta').onmouseleave()
  assert.equal(ui.clock.dataset.kind,'selected')
  assert.equal(ui.value('jerk','delta').textContent,'差值 缺测')
  ui.click('隐藏差值曲线')
  for(const k of ui.order())assert.equal(ui.plot(k,'delta').hidden,true)
})
test('plot click selects the true native frame on both maps and keeps camera, overlay and decisions',async()=>{
  const ui=await open(),original=JSON.stringify(ui.data)
  ui.select('视角联动','linked');ui.select('轨迹叠加类型','actual')
  ui.click('播放');ui.ctx.tick()
  pointer(ui.plot('jerk'),3)
  ui.ctx.tick()
  assert.equal(+ui.slider.value,2);assert.ok(ui.ctx.playing())
  assert.equal(ui.clock.dataset.index,'3')
  pointer(ui.plot('jerk'),3,true)
  assert.equal(+ui.slider.value,3);assert.ok(!ui.ctx.playing())
  assert.equal(ui.primary.value,'jerk')
  assert.equal(ui.plot('jerk').className,'p2-window-curve')
  assert.equal(ui.plot('jerk','delta').className,'p2-window-delta')
  assert.equal(ui.clock.textContent,'选中 +0.150 s　P1 10.150 s　P2 12.150 s')
  assert.deepEqual(ui.maps.map(c=>[c.dataset.frameIndex,c.dataset.cameraMode]),[['3','linked'],['3','linked']])
  assert.deepEqual(ui.nodes.filter(n=>n.tag==='pre').map(n=>JSON.parse(n.textContent).ms),[10150,12150])
  assert.equal(ui.nodes.find(n=>n['aria-label']==='轨迹叠加类型').value,'actual')
  await ui.click('定位到 P2 原生回放')
  assert.equal(ui.jump(),12150);assert.equal(JSON.stringify(ui.data),original)
})
test('primary selection and finite keyboard seeks preserve the alignment, including end stops',async()=>{
  const ui=await open()
  ui.select('同窗实测曲线','acceleration')
  ui.click('显示差值曲线')
  const graph=ui.plot('speed','delta')
  assert.equal(key(graph,'Tab'),false)
  assert.ok(key(graph,'ArrowRight'))
  assert.equal(ui.primary.value,'speed')
  assert.equal(ui.clock.dataset.index,'1')
  key(graph,'End');key(graph,'ArrowRight')
  assert.equal(+ui.slider.value,4)
  key(graph,'Home');key(graph,'ArrowLeft')
  assert.equal(+ui.slider.value,0)
  assert.equal(ui.action('speed','up').disabled,true)
  ui.plot('speed').onclick({offsetX:NaN});assert.equal(+ui.slider.value,0)
  pointer(ui.plot('speed'),2.45,true);assert.equal(+ui.slider.value,2)
})
test('reorder, remove, add and single zoom preserve the chosen row, delta state and replay clock',async()=>{
  const prefs=new Map(),store={getItem:k=>prefs.get(k),setItem:(k,v)=>prefs.set(k,v)}
  const ui=await open(renderer(store))
  ui.click('下一帧');ui.click('显示差值曲线')
  ui.action('jerk','up').click();ui.action('speed','down').click()
  assert.deepEqual(ui.order(),['jerk','speed','acceleration'])
  ui.action('speed','remove').click()
  assert.deepEqual(ui.order(),['jerk','acceleration']);assert.equal(ui.primary.value,'jerk')
  ui.action('acceleration','zoom').click()
  assert.deepEqual(ui.order(),['acceleration'])
  assert.equal(ui.row('acceleration').dataset.zoomed,'true')
  assert.equal(ui.action('acceleration','up').disabled,true)
  ui.action('acceleration','zoom').click()
  ui.select('添加同窗曲线','clearance')
  assert.deepEqual(ui.order(),['jerk','acceleration','clearance'])
  assert.equal(ui.plot('clearance','delta').hidden,false)
  assert.equal(+ui.slider.value,1)
  assert.deepEqual([...prefs.values()],['["jerk","acceleration","clearance"]'])
  const reopened=await open(renderer(store))
  assert.deepEqual(reopened.order(),ui.order());assert.equal(+reopened.slider.value,0)
  reopened.action('jerk','remove').click()
  reopened.action('acceleration','remove').click()
  assert.equal(reopened.action('clearance','remove').disabled,true)
  reopened.click('默认曲线')
  assert.deepEqual(reopened.order(),labels)
})
test('invalid preferences and read-only profiles cannot hide every plot or inject fields',async()=>{
  for(const value of ['{}','[]','["speed","speed"]','["__proto__"]','["lt"]','bad']){
    const ui=await open(renderer({getItem:()=>value}))
    assert.deepEqual(ui.order(),labels)
  }
  const blocked=renderer({getItem(){throw Error('private')},setItem(){throw Error('private')}})
  const ui=await open(blocked)
  ui.action('speed','remove').click()
  assert.deepEqual((await open(blocked)).order(),['acceleration','jerk'])
})

test('an absent channel invalidates only its own sample and matching delta, never recalled from a neighbour',()=>{
  const {api}=renderer(),d=fixture()
  d.samples.p2[1].speed=null
  const q=api.curveSamples(d,'speed')
  near(q.p1[1],1.68);assert.equal(q.p2[1],null);assert.equal(q.delta[1],null)
  assert.equal(q.missing.delta[1],'P2 通道缺测')
  near(q.p2[2],.4);near(q.delta[2],0)
  const a=api.curveSamples(d,'acceleration')
  near(a.delta[1],1.06)
  // The independent physical-window gate remains strict.
  assert.throws(()=>api.verify(d,item))
})
test('projected gaps, early termination and a missing Jerk predecessor never create extra comparison time',()=>{
  const {api}=renderer(),d=fixture()
  d.samples.p2[1].ms=12060
  d.samples.p1.pop()
  const q=api.curveSamples(d,'jerk')
  assert.equal(q.p2[1],null);assert.equal(q.p2[2],null)
  assert.equal(q.delta[1],null);assert.equal(q.delta[2],null)
  assert.equal(q.missing.p2[2],'无连续加速度依据')
  assert.equal(q.missing.p1[4],'实录已结束')
  assert.equal(q.p1[4],null);assert.ok(Number.isFinite(q.p2[4]));assert.equal(q.delta[4],null)
  assert.equal(q.delta.length,5);assert.throws(()=>api.verify(d,item))
  d.window.anchor='scheduled'
  assert.throws(()=>api.curveSamples(d,'speed'))
  assert.throws(()=>api.curveSamples(fixture(),'wrong'))
})
test('malformed or truncated source records cannot open an interactive comparison',async()=>{
  for(const change of [d=>d.samples.p1.pop(),d=>delete d.samples.p2[1].speed,d=>d.samples.p1[0].jerk=0,
     d=>d.samples.p2[1].ms=d.samples.p2[0].ms,d=>d.window.duration_ms=250,d=>d.run_id=d.p1_id]){
    const d=fixture();change(d)
    const ui=await open(renderer(),d)
    assert.equal(ui.message.textContent,'同窗资料缺证')
    assert.equal(ui.maps.length,0)
    assert.equal(ui.slider,undefined)
  }
})

test('long synthetic projections retain original time samples, indicator and sign after a resize',async()=>{
  for(const [count,width,height] of [[1441,1060,94],[1277,1070,104]]){
    const d=fixture()
    Object.assign(d.window,{samples:count,duration_ms:(count-1)*50})
    for(const [j,k] of ['p1','p2'].entries()){
      let previous=null
      d.samples[k]=Array.from({length:count},(_,i)=>{
        const acceleration=Math.sin((i+j)/30)
        const jerk=i?(acceleration-previous)*20:null
        previous=acceleration
        return {ms:d.window[k+'_start_ms']+50*i,x:i/20,y:j,yaw:0,
          speed:1.1-0.2*j+0.5*Math.sin(i/39),acceleration,jerk,clearance:1+j*.01}
      })
    }
    const ui=await open(renderer(),d)
    ui.select('添加同窗曲线','clearance');ui.click('显示差值曲线')
    for(const k of ui.order())for(const kind of ['pair','delta']){
      const c=ui.plot(k,kind)
      c.clientWidth=width;c.clientHeight=height
    }
    const sample=Math.floor(count*.382)
    const x=68+(width-88)*sample/(count-1)
    ui.plot('speed','delta').onclick({offsetX:x})
    assert.equal(+ui.slider.value,sample)
    for(const k of ui.order())for(const kind of ['pair','delta']){
      const c=ui.plot(k,kind)
      const signal=kind==='pair'?color.p2:color.delta
      const points=c.strokes.find(s=>s.color===signal).points
      assert.equal(points.length,count-Number(k==='jerk'))
      near(points[0][1],k==='jerk'?68+(width-88)/(count-1):68)
      near(points.at(-1)[1],width-20)
      near(c.strokes.find(s=>s.color===color.cursor).points[0][1],x)
      c.clientWidth-=97
    }
    ui.plot('acceleration').onmousemove({offsetX:68+(width-97-88)*.5})
    assert.equal(+ui.clock.dataset.index,(count-1)/2)
    assert.equal(ui.value('speed','delta').textContent,'差值 -0.200 m/s')
    near(ui.plot('jerk').strokes.find(s=>s.color===color.hover).points[0][1],68+(width-97-88)*.5)
    assert.equal(+ui.slider.value,sample)
  }
})
