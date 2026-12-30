import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {test} from 'node:test'
import assert from 'node:assert/strict'

const load=name=>readFileSync(new URL('../desktop/'+name,import.meta.url),'utf8')
const panelSource=load('common-decision.js'),windowSource=load('common-window.js')
const item={slot:1,repeat:2,condition_hash:'a'.repeat(64),run_id:'2'.repeat(32),
  case_id:'S01-test',engineering:false,complete:true,verdict:'符合'}
const sides=['p1','p2']
const names=['scene','perception','nav','gp','ld','lp','control']
const hash='a'.repeat(64)
function fixture(){
  const d={slot:item.slot,repeat:item.repeat,cid:item.condition_hash,run_id:item.run_id,case_id:item.case_id,
    p1_result:'原判甲',p2_result:item.verdict,p1_id:'1'.repeat(32),control:'C1.0.0',sample_ms:50,
    status:'同窗观测',limits:[],envelope:{front:2,rear:1,left:1,right:1},obstacles:[],
    window:{anchor:'first_received_objects',objects:['5','8'],duration_ms:200,samples:5,p1_start_ms:10000,p2_start_ms:12000},
    proof:{assessment:hash,freeze:hash,comparison:{p1_manifest:hash,p2_manifest:hash,control:{version:'C1.0.0'},
      scene:{bundle:hash,barriers:hash,observation:hash,traffic:hash}}},
    samples:{},gp_paths:{},
    metrics:Object.fromEntries(['jerk','accel','clearance','collision','lat_acc','steer_jitter','curvature_change']
      .map(k=>[k,{p1:{value:2},p2:{value:1},delta:-1}]))}
  for(const side of sides){
    const p1=side==='p1',start=d.window[side+'_start_ms'],id=p1?d.p1_id:d.run_id
    d.samples[side]=Array.from({length:5},(_,i)=>{
      const ms=start+i*50
      return {ms,x:10+i,y:3,yaw:0,speed:i*(p1?1:.75),acceleration:i,jerk:i?20:null,clearance:p1?.9:1,
        ld:p1?{state:i<2?0:1,reason:'clear',source_ms:ms,valid:true}:
          {state:i<3?'clear':'blocked',reason:'clear',source_ms:ms},
        lp:{state:i?'plan':'none',reason:null,source_ms:i?ms-50:ms},
        plan:{ms:ms-50,total:7,points:[[1,2],[2,3]]},gp:0}
    })
    const base={run_id:id,version:side.toUpperCase()+'.0.0',bundle:hash,sha256:hash,
      sequence:1,committed_ms:start+50,points:[[1,2],[3,4]]}
    d.gp_paths[side]=[p1?{...base,source:'/move_base/GlobalPlanner/plan',source_ms:start,
      task:id+'/test',attempt_ms:start,observed_ms:start}:{...base,source:'route.json',task:id,
      source_ms:0,expires_ms:start+200,digest:hash}]
  }
  return d
}
function descendants(n){
  if(!n?.children)return []
  return n.children.flatMap(c=>[c,...descendants(c)])
}
const attr=(n,k,v)=>descendants(n).find(c=>c.dataset?.[k]===v)
const find=(n,cls)=>descendants(n).find(c=>c.className===cls)
const allText=n=>[n,...descendants(n)].map(c=>c.textContent).filter(Boolean).join('\n')
const noop=()=>{}
function dom(width){
  const doc={activeElement:null}
  function create(parent,tag,textContent='',cls=''){
    let capture=null
    const paints=[]
    const g=new Proxy({fillRect(...p){paints.push([this.fillStyle,...p])}},{get:(t,k)=>t[k]??noop})
    const n={tag,textContent,className:cls,children:[],dataset:{},style:{},ownerDocument:doc,
      classList:{toggle:noop},clientWidth:width,clientHeight:96,paints,getContext:()=>g,
      set width(value){paints.length=0},setAttribute(k,v){this[k]=v},
      add(opt){this.value??=opt.value;this.children.push(opt)},
      querySelector(s){assert.ok(s.startsWith('.'));return find(this,s.slice(1))},
      replaceChildren(...contents){this.children=contents},scrollIntoView(){this.scrolled=true},
      contains(el){return el===this||descendants(this).includes(el)},focus(){doc.activeElement=this},
      setPointerCapture(id){capture=id},hasPointerCapture(id){return capture===id},
      releasePointerCapture(id){assert.equal(capture,id);capture=null}}
    parent?.children.push(n)
    return n
  }
  const main=create(null,'section'),footer=create(null,'footer'),message=create(footer,'output')
  const root={open:true,addEventListener(k,fn){this['on'+k]=fn},close(){this.open=false;this.onclose()}}
  const M={tick:Number.isSafeInteger,time:t=>(t/1000).toFixed(3)+' s',measure:(n,u)=>n==null?'缺测':n.toFixed(3)+' '+u,
    state:String,val:String}
  const tools={M,create,dialog:()=>({main,footer,message,root}),details:noop,
    button(parent,label,fn){const b=create(parent,'button',label);b.click=()=>fn(b);return b}}
  return {main,footer,root,doc,tools}
}
async function open(data=fixture(),width=480){
  const ui=dom(width)
  let timer,resize,hooks
  const env={window:{setInterval(fn){timer=fn;return 1},clearInterval(){timer=null}},
    ResizeObserver:class{constructor(fn){resize=fn}observe(){}disconnect(){resize=null}},
    Option:class{constructor(title,value){this.title=title;this.value=value}}}
  vm.runInNewContext(panelSource,env)
  vm.runInNewContext(windowSource,env)
  const api=env.window.t100CommonDecision,mount=api.mount
  api.mount=opts=>{hooks=opts;return mount(opts)}
  ui.tools.request=async()=>data
  await env.window.t100CommonWindow.show(ui.tools,item,noop)
  const {main}=ui
  const tab=k=>attr(main,'windowTab',k)
  const lane=k=>attr(main,'decisionLane',k)
  const canvas=(k,side)=>attr(lane(k),'decisionSide',side)
  return {...ui,data,api,tab,lane,canvas,prepare:()=>api.prepare(data,hooks),clock:()=>find(main,'p2-decision-clock'),
    action:k=>attr(main,'decisionAction',k),source:k=>attr(main,'decisionSource',k),stage:k=>attr(main,'decisionStage',k),
    slider:descendants(main).find(c=>c['aria-label']==='同窗帧号'),
    seek:i=>hooks.seek(i),panel:find(main,'p2-decision-panel'),resize:()=>resize(),tick:()=>timer(),
    playing:()=>!!timer,disabled:()=>hooks.curve.disabled&&hooks.toggle.disabled}
}
function key(control,key){
  let consumed=false
  control.onkeydown({key,preventDefault(){consumed=true},stopPropagation(){}})
  return consumed
}
function point(c,fraction){
  const x=2+(c.clientWidth-4)*fraction
  return {offsetX:x,clientX:x,button:0,pointerId:3,preventDefault(){}}
}
function click(c,fraction){
  const p=point(c,fraction)
  c.onpointerdown(p);c.onpointerup(p)
}

test('raw zero is a state, equal labels and accidental matching event IDs never prove an event mapping',async()=>{
  const d=fixture()
  d.samples.p1[0].lp.event_id=d.samples.p2[0].lp.event_id='spurious'
  const ui=await open(d),model=ui.prepare(),first=model.select(0)
  assert.deepEqual(Object.keys(model.tracks),names)
  assert.equal(first.p1.ld.state,0)
  assert.equal(first.p1.ld.ok,true)
  assert.equal(first.p1.ms,10000)
  assert.equal(first.p2.ms,12000)
  assert.equal(model.tracks.ld.status[0],'different')
  assert.equal(model.tracks.lp.status[0],'unpaired')
  assert.equal(model.tracks.perception.status[0],'aligned')
  assert.deepEqual([...model.tracks.perception.status.slice(1)],Array(4).fill('missing'))
  assert.ok(!JSON.stringify(first).includes('spurious'))
  assert.equal(first.delta.jerk,null)
  assert.equal(model.select(2).delta.speed,-.5)
  assert.deepEqual(Object.keys(first.delta),['speed','acceleration','jerk','clearance'])
  assert.deepEqual([...model.switches.ld],[2,3])
  assert.deepEqual([...model.switches.lp],[1])
  assert.throws(()=>model.select(.2),/无对应/)
  assert.throws(()=>model.select(5),/无对应/)
})
test('source jumps use exact raw side times, excluding non-frame, foreign and out-of-window clocks',async()=>{
  const model=(await open()).prepare()
  assert.equal(model.at('p1',10050),1)
  assert.equal(model.at('p2',12050),1)
  for(const t of [null,NaN,Infinity,9950,10001,10002.5,10250,12050,'10050',true])
    assert.equal(model.at('p1',t),null)
  assert.equal(model.at('p3',10050),null)
  assert.equal(model.select(1).p1.lp.t,10000)
  assert.equal(model.select(1).p2.lp.t,12000)
})
test('unavailable, invalid, future and malformed LD rows break a band and never imply non-execution',async()=>{
  const d=fixture()
  d.samples.p1[1].ld.valid=1
  d.samples.p1[2].ld.valid=false
  d.samples.p1[3].ld.source_ms=10200
  d.samples.p2[1].lp.state=false
  d.samples.p2[2].lp.source_ms='12100'
  d.samples.p2[3].lp.state='missing'
  d.samples.p2[4].lp=null
  const model=(await open(d)).prepare()
  assert.deepEqual([...model.tracks.ld.status],['different','missing','missing','missing','different'])
  assert.deepEqual([...model.tracks.lp.status],['unpaired','missing','missing','missing','missing'])
  assert.deepEqual([...model.switches.ld],[3]) // only P2 has adjacent good states here
  assert.equal(model.select(2).p1.ld.fields.valid,false)
  assert.equal(model.select(3).p1.ld.t,undefined)
  assert.equal(model.select(4).p2.lp.ok,false)
  assert.equal(model.select(4).p1.lp.ok,true)
})
test('the checks reject overwritten provenance, spurious anchors and interior frame holes before rendering',async()=>{
  const ui=await open(),d=ui.data
  for(const patch of [
    d=>d.proof.freeze='',d=>d.proof.comparison.control.version='C2.0.0',d=>d.p1_id=d.run_id,
    d=>d.window.objects=['5','5'],d=>d.window.objects=[false],d=>d.window.objects=[],
    d=>d.window.anchor='dispatch',d=>d.sample_ms=40,d=>d.window.p1_start_ms=1,
    d=>d.samples.p2[3].ms++,d=>delete d.samples.p1[1],d=>d.samples.p1.pop()
  ]){
    const saved=structuredClone(d)
    patch(d)
    assert.throws(ui.prepare,/同窗|时间轴/)
    Object.assign(d,saved)
  }
  d.proof.freeze=''
  ui.tab('decision').click()
  assert.match(allText(ui.panel),/决策数据缺失/)
  ui.tab('motion').click()
  assert.equal(find(ui.main,'p2-window-plots').hidden,false)
})
test('GP appears only on verified cited frames and never crosses an issue, expiry, or identity mismatch',async()=>{
  const d=fixture(),ui=await open(d)
  d.samples.p1[2].gp_issue='缺少旁路'
  d.samples.p2[2].gp=99
  let model=ui.prepare()
  assert.deepEqual([...model.tracks.gp.p1].map(x=>x.ok),[false,true,false,true,true])
  assert.deepEqual([...model.tracks.gp.p2].map(x=>x.ok),[false,true,false,true,false])
  assert.equal(model.tracks.gp.status[3],'unpaired')
  assert.match(model.select(1).p1.gp.label,/旁路/)
  assert.match(model.select(1).p2.gp.label,/交付/)
  d.gp_paths.p2[0].run_id=d.p1_id
  d.gp_paths.p1[0].observed_ms=10200
  model=ui.prepare()
  assert.ok(model.tracks.gp.p1.every(x=>!x.ok))
  assert.ok(model.tracks.gp.p2.every(x=>!x.ok))
})
test('an extraneous control object, event and perception field cannot fill a missing lane',async()=>{
  const d=fixture(),f=d.samples.p2[1]
  f.control={request:7,applied:2,receipt:'spurious'}
  f.nav=f.scene=f.perception={state:'spurious'}
  const ui=await open(d),model=ui.prepare(),view=model.select(1)
  for(const k of ['scene','nav','perception','control']){
    assert.equal(model.tracks[k].status[1],'missing')
    assert.equal(view.p2[k].ok,false)
  }
  const ctrl=ui.api.detail(d,view,'p2','control')
  assert.equal(ctrl.raw.applied,null);assert.equal(ctrl.raw.request,null);assert.equal(ctrl.raw.receipt,null)
  assert.ok(!JSON.stringify(ctrl).includes('spurious'))
  assert.equal(ui.api.detail(d,view,'p2','perception').raw.first_received_objects,null)
  assert.match(ui.api.detail(d,view,'p2','response').fact,/0.750 m\/s/)
  assert.ok(!JSON.stringify(view.delta).includes('time'))
})

test('the tab is lazy, seven paired lanes share the map clock, and hiding either pane removes its focus',async()=>{
  const ui=await open(),plots=find(ui.main,'p2-window-plots'),head=find(ui.main,'p2-window-plot-tools')
  assert.equal(ui.tab('motion')['aria-selected'],'true')
  assert.equal(ui.panel.hidden,true)
  assert.equal(ui.lane('scene'),undefined)
  ui.seek(2)
  const active=descendants(plots).find(c=>c.dataset?.plot==='pair')
  active.focus()
  assert.ok(key(ui.tab('motion'),'ArrowRight'))
  assert.equal(ui.doc.activeElement,ui.tab('decision'))
  assert.ok(ui.disabled()&&plots.hidden&&head.hidden&&plots.inert&&head.inert)
  assert.equal(ui.panel.hidden,false)
  assert.equal(ui.panel.dataset.index,'2',allText(ui.panel).slice(0,120))
  assert.equal(ui.clock().textContent,'+0.100 s　P1 10.100 s　P2 12.100 s')
  assert.deepEqual(descendants(ui.panel).map(c=>c.dataset?.decisionLane).filter(Boolean),names)
  assert.equal(descendants(ui.panel).filter(c=>c.dataset?.decisionSide).length,14)
  assert.deepEqual(descendants(ui.panel).map(c=>c.dataset?.decisionStage).filter(Boolean),
    ['scene','perception','ld','lp','control','response'])
  const track=ui.canvas('ld','p2')
  click(track,.75)
  assert.equal(ui.panel.dataset.index,'3')
  assert.equal(ui.slider.value,3)
  assert.equal(ui.stage('ld').open,true)
  assert.equal(ui.doc.activeElement,track)
  key(track,'ArrowLeft')
  assert.equal(ui.slider.value,2)
  key(track,'Enter')
  assert.equal(ui.doc.activeElement,ui.stage('ld').children[0])
  assert.equal(ui.stage('ld').children[0].scrolled,true)
  assert.ok(key(ui.tab('decision'),'Home'))
  assert.equal(ui.doc.activeElement,ui.tab('motion'))
  assert.ok(ui.panel.hidden&&ui.panel.inert&&!plots.hidden&&!head.hidden&&!ui.disabled())
  assert.equal(find(ui.main,'p2-window-clock').dataset.index,'2')
  assert.equal(active.dataset.frameIndex,'2')
  assert.equal(key(track,'End'),false)
  ui.source('p2-ld-state').click()
  assert.equal(ui.slider.value,2)
  assert.ok(key(ui.tab('motion'),'End'))
  assert.equal(ui.panel.dataset.index,'2')
})
test('filtering only suppresses a confirmed alignment, never ambiguous equal labels, missing rows or later gaps',async()=>{
  const ui=await open()
  ui.tab('decision').click()
  ui.canvas('perception','p1').focus()
  ui.action('differences').click()
  assert.equal(ui.action('differences')['aria-pressed'],'true')
  assert.equal(ui.lane('perception').hidden,true)
  assert.equal(ui.doc.activeElement['aria-label'],'筛选决策模块')
  assert.equal(ui.lane('lp').dataset.comparison,'unpaired')
  assert.equal(ui.lane('ld').dataset.comparison,'different')
  for(const lane of names.filter(x=>x!=='perception'))assert.equal(ui.lane(lane).hidden,false)
  ui.seek(1)
  assert.equal(ui.lane('perception').hidden,false)
  assert.equal(ui.lane('perception').dataset.comparison,'missing')
  assert.equal(ui.canvas('perception','p1').paints.filter(([color])=>color!=='#fff').length,0)
  const modules=descendants(ui.main).find(c=>c['aria-label']==='筛选决策模块')
  modules.value='ld';modules.onchange()
  for(const lane of names)assert.equal(ui.lane(lane).hidden,lane!=='ld')
  assert.equal(key(ui.canvas('perception','p1'),'End'),false)
  ui.action('next').click()
  assert.equal(ui.slider.value,2)
  ui.action('next').click()
  assert.equal(ui.slider.value,3)
  ui.action('prev').click()
  assert.equal(ui.slider.value,2)
  assert.equal(ui.action('prev').disabled,true)
  assert.equal(ui.canvas('ld','p1').paints.filter(([color])=>color==='#43dfc6').length,1)
  assert.equal(ui.canvas('ld','p2').paints.filter(([color])=>color==='#43dfc6').length,1)
  assert.equal(ui.canvas('ld','p1').paints.filter(([color])=>color==='#ddaaff').length,5)
})
test('GP and LP preserve separate provenance, jump to their original frames and disable impossible jumps',async()=>{
  const d=fixture()
  d.samples.p1[3].plan.ms=10050
  d.samples.p2[3].plan.ms=12080
  const ui=await open(d)
  ui.tab('decision').click()
  click(ui.canvas('gp','p1'),.25)
  assert.equal(ui.source('p1-gp').disabled,false)
  assert.equal(ui.source('p2-gp').disabled,true)
  assert.match(allText(find(ui.panel,'p2-decision-route')),/旁路观测/)
  ui.source('p1-gp').click()
  assert.equal(ui.slider.value,0)
  click(ui.canvas('lp','p2'),.75)
  assert.equal(ui.source('p2-lp-plan').disabled,true)
  assert.equal(ui.source('p2-lp-state').disabled,false)
  assert.equal(ui.source('p1-lp-plan').targetIndex,1)
  assert.equal(ui.source('p1-lp-state').targetIndex,2)
  ui.source('p1-lp-plan').click()
  assert.equal(ui.slider.value,1)
  ui.source('p2-lp-state').click()
  assert.equal(ui.slider.value,0)
  assert.equal(ui.source('p1-lp-plan').disabled,true)
  assert.match(allText(ui.stage('lp')),/行为与轨迹的关联/)
})
test('time zoom, pan, a resize notification and keyboard navigation agree across two representative widths',async()=>{
  for(const width of [445,532]){
    const ui=await open(fixture(),width)
    ui.tab('decision').click()
    const c=ui.canvas('ld','p1')
    let consumed=false
    const wheel={...point(c,.5),deltaY:-1,preventDefault(){consumed=true}}
    c.onwheel(wheel)
    assert.equal(consumed,false)
    c.focus();c.onwheel(wheel)
    assert.ok(consumed)
    assert.equal(ui.panel.dataset.from,'1');assert.equal(ui.panel.dataset.to,'3')
    c.onpointerdown(point(c,.8));c.onpointermove(point(c,.3));c.onpointerup(point(c,.3))
    assert.equal(ui.slider.value,0)
    assert.equal(ui.panel.dataset.from,'2');assert.equal(ui.panel.dataset.to,'4')
    c.clientWidth+=32;ui.resize()
    assert.equal(ui.panel.dataset.from,'2')
    click(c,.5)
    assert.equal(ui.slider.value,3)
    key(c,'PageUp');assert.equal(ui.slider.value,1)
    key(c,'End');assert.equal(ui.slider.value,4)
    ui.action('reset').click()
    assert.equal(ui.panel.dataset.from,'0');assert.equal(ui.panel.dataset.to,'4')
    c.onpointerdown(point(c,.5))
    ui.tab('motion').click()
    assert.equal(c.hasPointerCapture(3),false)
    c.onpointerup(point(c,.5))
    assert.equal(ui.slider.value,4)
  }
})
test('the player updates both raw clocks and signed motion differences with no fictitious control or initial Jerk',async()=>{
  const ui=await open()
  ui.tab('decision').click()
  const response=ui.stage('response')
  response.open=true;response.ontoggle()
  assert.match(allText(response),/Jerk 数据缺失/)
  const play=descendants(ui.main).find(n=>n.textContent==='播放')
  play.click();ui.tick()
  assert.ok(ui.playing())
  assert.equal(ui.clock().textContent,'+0.050 s　P1 10.050 s　P2 12.050 s')
  assert.match(allText(response),/同刻差 P2−P1　实速 -0.250 m\/s/)
  click(ui.canvas('control','p2'),.5)
  assert.equal(ui.playing(),false)
  assert.match(allText(ui.stage('control')),/请求、实际施加、回执均未提供/)
  assert.match(allText(ui.stage('control')),/"applied": null/)
  ui.tab('motion').click()
  assert.equal(find(ui.main,'p2-window-clock').dataset.index,'2')
  ui.tab('decision').click()
  const c=ui.canvas('gp','p1')
  c.onpointerdown(point(c,.5))
  ui.root.close()
  assert.equal(c.hasPointerCapture(3),false)
})

test('opening GP publishes each source immediately and hidden controls cannot seek stale frames',async()=>{
  const ui=await open()
  ui.tab('decision').click()
  click(ui.canvas('gp','p1'),.75)
  assert.equal(ui.source('p1-gp-observed_ms').targetIndex,0)
  assert.equal(ui.source('p1-gp-committed_ms').targetIndex,1)
  assert.equal(ui.source('p2-gp-committed_ms').targetIndex,1)
  assert.equal(ui.source('p2-gp').targetIndex,null)
  ui.source('p2-gp-committed_ms').click()
  assert.equal(ui.slider.value,1)
  const route=find(ui.panel,'p2-decision-route')
  route.open=false
  ui.source('p1-gp').click()
  assert.equal(ui.slider.value,1)
  click(ui.canvas('perception','p1'),0)
  assert.equal(ui.source('p1-perception-state').disabled,false)
  ui.source('p1-perception-state').focus()
  ui.action('differences').click()
  assert.equal(ui.stage('perception').hidden,true)
  assert.equal(ui.doc.activeElement,ui.action('differences'))
  ui.seek(1)
  assert.equal(ui.stage('perception').hidden,false)
  assert.equal(ui.source('p1-perception-state').disabled,true)
  assert.match(allText(ui.stage('perception')),/数据缺失/)
  ui.source('p1-perception-state').click()
  assert.equal(ui.slider.value,1)
})
test('a dense synthetic window keeps a one-tick gap, no inferred transition, and original readings on either tab',async()=>{
  const d=fixture(),n=1001
  d.window.samples=n;d.window.duration_ms=(n-1)*50
  for(const side of sides){
    const first=d.samples[side][0]
    d.samples[side]=Array.from({length:n},(_,i)=>{
      const ms=first.ms+i*50
      return {...first,x:i*.1,ms,jerk:i?0:null,
        ld:i===501?null:{state:i<501?'first':'second',reason:null,valid:true,source_ms:ms},
        lp:{state:'plan',reason:null,source_ms:ms}}
    })
  }
  const original=JSON.stringify(d)
  const ui=await open(d,324)
  ui.tab('decision').click()
  assert.equal(ui.action('next').disabled,true)
  const c=ui.canvas('ld','p1')
  assert.ok(c.paints.some(([color])=>color==='#0b1724'))
  ui.seek(501)
  assert.equal(ui.lane('ld').dataset.comparison,'missing')
  assert.match(allText(ui.lane('ld')),/无本帧记录/)
  assert.equal(ui.clock().textContent,'+25.050 s　P1 35.050 s　P2 37.050 s')
  key(c,'ArrowRight')
  assert.equal(ui.slider.value,502)
  assert.equal(ui.lane('ld').dataset.comparison,'unpaired')
  ui.tab('motion').click()
  assert.equal(find(ui.main,'p2-window-clock').dataset.index,'502')
  assert.equal(JSON.stringify(d),original)
})
test('same-looking typed fields are not normalized and message content stays literal',async()=>{
  const d=fixture()
  d.samples.p2[0].ld.state='0'
  d.samples.p2[1].ld.reason='<script>untrusted()</script>'
  const ui=await open(d)
  ui.tab('decision').click()
  assert.equal(ui.lane('ld').dataset.comparison,'different')
  assert.match(allText(ui.lane('ld')),/"0" · clear/)
  click(ui.canvas('ld','p2'),.25)
  assert.match(allText(ui.stage('ld')),/<script>untrusted\(\)<\/script>/)
  assert.ok(!descendants(ui.stage('ld')).some(c=>c.tag==='script'))
})

test('keyboard focus moves to a visible control when an exact jump removes the current record',async()=>{
  const ui=await open()
  ui.tab('decision').click()
  click(ui.canvas('gp','p1'),.25)
  const source=ui.source('p1-gp')
  source.focus()
  source.click()
  assert.ok(source.disabled)
  assert.equal(ui.doc.activeElement,find(ui.panel,'p2-decision-route').children[0])
  ui.action('differences').click()
  ui.seek(1)
  const c=ui.canvas('perception','p1')
  c.focus();key(c,'Home')
  assert.equal(ui.slider.value,0)
  assert.ok(ui.lane('perception').hidden)
  assert.equal(ui.doc.activeElement['aria-label'],'筛选决策模块')
})
