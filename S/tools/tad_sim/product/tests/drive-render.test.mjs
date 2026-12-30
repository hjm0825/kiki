// Synthetic values exercise only the renderer. No archive, service or browser.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync,readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const local=new URL('./drive-render.js',import.meta.url)
const script=readFileSync(existsSync(local)?local:new URL('../desktop/drive-render.js',import.meta.url),'utf8')
const window={}
runInNewContext(script,{window})
const {render}=window.t100DriveRender
const names=['lead_mps','ego_mps','side_mps','clearance_m','swept_m','ego_x_m','lead_x_m','side_x_m',
  'target_mps','requested_throttle','requested_brake','applied_source_ms','applied_throttle','applied_brake',
  'travel_m','accepted','c1_stopped','holding','left','right','overtake','contact','offer','receipt',
  'mapped','cause','intent','progress','lp_first_mps','station_m','block','selected_left','observed_side',
  'side_gap_m','side_slot_m','section_blocked','acceleration','lead_gap_m','elapsed_ms','ld_visit','lp_target']

function fixture(side=true){
  const samples=[]
  for(let t=0;t<=1000;t+=50){
    const row={
      lead_mps:t<150?1:0,ego_mps:t<500 ? .87 : 0,side_mps:side?Number(t>=600):null,
      clearance_m:1.05,swept_m:1.04,ego_x_m:165.,lead_x_m:169.,side_x_m:side?169.:null,
      target_mps:t===0?null:.45,requested_throttle:0,requested_brake:.8,
      applied_source_ms:t?t-50:null,applied_throttle:t?0:null,applied_brake:t ? .8 : null,
      travel_m:t?1e-8:null,accepted:true,c1_stopped:t>=850,holding:t>=500,
      left:t?side:null,right:t?false:null,overtake:t?false:null,contact:t<150,offer:t===150?null:t<150,
      receipt:t<150?'connected':t===150?'absent':t===200?'pending':'open',
      mapped:t>=250,cause:t<150?null:t>=250?'disabled':'unknown',intent:t?'FOLLOW':null,
      progress:t>=950?'following_stop':'monitor',lp_first_mps:t ? .45 : null,station_m:t?5:null,
      block:t>=250?(side?'insufficient_entry_distance':'sealed_downstream'):null,
      selected_left:t?false:null,observed_side:side,side_gap_m:side?-2.5:null,side_slot_m:side?-5.3:null,
      section_blocked:side&&t<800,acceleration:-.18,lead_gap_m:1.05,elapsed_ms:t>=150?t-150:null,
      ld_visit:side?null:1,lp_target:t?'3221225494':null
    }
    samples.push(names.map(k=>row[k]))
  }
  const hash=d=>d.repeat(64)
  const reason=side?'insufficient_entry_distance':'sealed_downstream'
  return {names:names.slice(),samples,step_ms:50,last_ms:1000,at_ms:450,reviewed:true,slot:side?2275:2269,
    verdict:'工程实录 · 缺证',reason:'未证实完整绕行',run_id:'f'.repeat(32),build:hash('a'),
    case_id:'S04-test',condition_hash:hash('b'),proof:{
      freeze:hash('1'),dispatch:hash('2'),case:hash('3'),campaign:'probe-fixture',
      permit:hash('4'),reviewer:hash('5'),actors:hash('6'),contact:hash('7'),geometry:hash('8'),
      projection:hash('9'),route:hash('0'),report:hash('a'),presentation:hash('b'),
      archive:{'route.json':hash('c'),'history.db':hash('d')}},
    stationary:{accepted_brake_ms:250,applied_brake_ms:300,new_deceleration_ms:null,
      zero_ms:500,c1_stop_ms:850,business_stop_ms:950,already_decelerating:true},
    window:{leader:'3221225494',side:side?'3221225496':null,frames:21,applied_pairs:20,
      disabled_samples:16,avoid_samples:0,borrow_left:side,brake_ms:100,stop_ms:150,
      actuation_ms:150,first_open_packet_ms:200,native_received_ms:250,planner_used_ms:250,
      first_rejections_ms:{[reason]:250},rejection_counts:{[reason]:16},first_avoid_plan:null,
      geometry:{departure_ms:null,rear_past_ms:null,stable_return_ms:null,
        side_start_ms:600,side_displaced_ms:650,side_rear_past_lead_front_ms:750,
        side_section_clear_ms:800,side_slot_swept_ms:900},
      first_side_conflict_ms:null,occupied_side_conflict_ms:null,
      min_clearance_ms:0,min_swept_clearance_ms:50,min_clearance_m:1.05,min_swept_clearance_m:1.04}}
}
function mount(d){
  const jumps=[],strokes=[],shades=[],arcs=[]
  let path=[]
  const ctx={scale(){},setLineDash(){},clearRect(){},fillText(){},fill(){},
    fillRect(...r){shades.push(r)},beginPath(){path=[]},
    moveTo(x,y){path.push(['move',x,y])},lineTo(x,y){path.push(['line',x,y])},
    stroke(){strokes.push([this.strokeStyle,path])},arc(...a){arcs.push(a)}}
  function create(parentNode,tag,text,cls){
    const element={tag,parentNode,textContent:text??'',className:cls??'',children:[],style:{},dataset:{},attrs:{},
      setAttribute(k,v){this.attrs[k]=String(v)},getContext(){return ctx},
      getBoundingClientRect(){return {left:40,width:1040}}}
    if(parentNode)parentNode.children.push(element)
    return element
  }
  const button=(parent,title,onclick,c)=>Object.assign(create(parent,'button',title,c),{onclick})
  const root=create(null,'dialog'),main=create(root,'section')
  render({button,create},root,main,d,t=>jumps.push(t))
  const nodes=node=>[node,...node.children.flatMap(nodes)]
  const all=nodes(main),by=key=>all.filter(n=>key in n.dataset)
  const field=key=>by('driveField').find(n=>n.dataset.driveField===key)
  const seek=t=>{const range=all.find(n=>n.tag==='input');range.value=String(t);range.oninput()}
  const cursor=()=>Number(by('driveCursor')[0].dataset.driveCursor)
  const key=name=>by('driveKey').find(n=>n.dataset.driveKey===name)
  const text=node=>nodes(node).map(n=>n.textContent).join(' ')
  return {all,main,root,by,key,field,text,seek,cursor,jumps,strokes,shades,arcs}
}

test('原判、来源和 41 个同拍字段在两种主题与两类车道下均可读',()=>{
  for(const side of [false,true]){
    const d=fixture(side),s=mount(d)
    assert.equal(s.root.dataset.driveTheme,'dark')
    assert.equal(s.cursor(),250)
    assert.equal(s.all.find(x=>x.tag==='strong').textContent,d.verdict)
    assert.equal(s.by('driveField').length,41)
    assert.equal(s.all.filter(x=>x.className==='drive-part').length,side?4:3)
    assert.equal(s.by('driveSeries').length,side?6:5)
    assert.deepEqual(s.by('driveField').map(b=>b.dataset.driveField),names)
    const help=s.text(s.all.find(n=>n.className==='drive-help'))
    for(const source of [d.run_id,d.build,d.proof.archive['route.json'],d.proof.contact,d.proof.geometry,
      d.proof.projection,d.proof.report,'drive_window.py','follow_route.py']){
      assert.ok(help.includes(source),source)
    }
    for(let ms=0;ms<=d.last_ms;ms+=50){
      s.seek(ms)
      assert.equal(s.cursor(),ms)
      assert.equal(Number(s.by('driveMs')[0].dataset.driveMs),ms)
      assert.deepEqual(s.by('driveField').map(b=>JSON.parse(b.dataset.driveRaw)),d.samples[ms/50])
      assert.ok(s.by('driveField').every(b=>b.textContent.length>0))
    }
    assert.equal(s.all.find(x=>x.textContent==='下一拍').disabled,true)
    s.seek(0)
    assert.equal(s.all.find(x=>x.textContent==='上一拍').disabled,true)
    s.all.find(x=>x.textContent==='下一拍').onclick()
    assert.equal(s.cursor(),50)
    assert.equal(s.field('applied_source_ms').textContent,'0.000 s')
    assert.equal(s.field('travel_m').textContent,'1.000e-8 m')
    s.seek(150)
    assert.equal(s.field('contact').textContent,'断开')
    assert.equal(s.field('offer').textContent,'—')
    assert.equal(s.field('receipt').textContent,'无输入')
    assert.equal(s.field('mapped').textContent,'否')
    assert.equal(s.field('cause').textContent,'未知')
    s.seek(200)
    assert.equal(s.field('receipt').textContent,'待确认')
    s.seek(250)
    assert.equal(s.field('cause').textContent,'故障占道')
    s.by('driveThemeSwitch')[0].onclick()
    assert.equal(s.root.dataset.driveTheme,'light')
    assert.equal(s.cursor(),250)
    const colors=s.strokes.map(([name])=>name)
    for(const color of ['#43dfc6','#80b6ff','#ffc484','#d59cff','#ff92a7',
      '#006e60','#155bb1','#a14400','#8034a4','#a32b53'])assert.ok(colors.includes(color))
    assert.equal(colors.includes('#a7dc74'),side)
    assert.equal(colors.includes('#4b7110'),side)
    assert.equal(s.key('原生确认').attrs['aria-current'],'true')
    s.by('driveThemeSwitch')[0].onclick()
    assert.equal(s.cursor(),250)
    assert.equal(s.root.dataset.driveTheme,'dark')
  }
})

test('实收、侧车首动和区间分离按独立事件定位，不用空值生成按钮',()=>{
  const d=fixture(),s=mount(d)
  const expected={
    前车减速:100,前车零速:150,触点断开:150,断开首包:200,原生确认:250,'LP 采用':250,入口不足:250,
    侧车起步:600,侧车位移:650,车尾越过:750,截面分离:800,纵向余量:900,
    'C1 制动':250,下拍施加:300,主车零速:500,'C1 停稳':850,停稳反馈:950,最小净距:0,最小扫掠下界:50
  }
  assert.equal(s.by('driveAt').length,Object.keys(expected).length)
  for(const [key,t] of Object.entries(expected)){
    const b=s.key(key)
    assert.equal(b.dataset.driveAt,String(t),key)
    b.onclick()
    assert.equal(s.jumps.pop(),t)
  }
  for(const key of ['新减速起点','占用时冲突','侧车冲突','绕行计划','通道阻塞','稳定回归']){
    assert.equal(s.key(key),undefined)
    assert.ok(s.text(s.main).includes(key+' · 未证实'))
  }
  const noSide=mount(fixture(false))
  assert.equal(noSide.key('通道阻塞').dataset.driveAt,'250')
  assert.equal(noSide.key('侧车起步'),undefined)
  assert.equal(noSide.key('入口不足'),undefined)
  assert.ok(noSide.text(noSide.main).includes('禁止左借'))
})

test('曲线、滑块和按钮只定位 50 ms 记录，缺失数据断线',()=>{
  const d=fixture()
  d.samples[5][names.indexOf('target_mps')]=null
  d.samples[10][names.indexOf('contact')]=null
  d.samples[12][names.indexOf('swept_m')]=-.01
  const s=mount(d),canvas=s.all.find(n=>n.tag==='canvas')
  assert.equal(s.shades.length,2)
  const points=s.strokes.find(([c])=>c==='#ffc484')[1]
  assert.equal(points.filter(([op])=>op==='move').length,2)
  assert.equal(points.length,d.samples.length-2)
  assert.ok(s.arcs.length>0&&s.arcs.every(a=>a.every(Number.isFinite)))
  for(const [x,t] of [[-30,0],[582,500],[4000,1000]]){
    canvas.onclick({clientX:x})
    assert.equal(s.cursor(),t)
    s.by('drivePlay')[0].onclick()
    assert.equal(s.jumps.pop(),t)
  }
  for(const t of [75,1001,-1,NaN,Infinity]){s.seek(t);assert.equal(s.cursor(),1000)}
  s.by('driveFocus')[0].onclick()
  assert.equal(s.jumps.pop(),d.at_ms)
  s.seek(600)
  assert.equal(s.field('swept_m').textContent,'-0.010000 m')
})

test('专项整窗未核实只显示原判与原始帧，禁止把完整脚本摘要当作事件',()=>{
  for(const keepWindow of [false,true]){
    const d=fixture()
    d.reviewed=false
    if(!keepWindow){d.window=null;d.stationary=null}
    d.verdict='工程实录 · 失败'
    d.reason='原始采样中断'
    d.last_ms=450;d.samples=d.samples.slice(0,10)
    const s=mount(d)
    assert.equal(s.cursor(),450)
    assert.equal(s.by('driveAt').length,0)
    assert.ok(s.text(s.main).includes('整窗证据未核实'))
    assert.ok(s.text(s.main).includes(d.verdict))
    assert.ok(s.text(s.main).includes(d.reason))
    s.seek(100);s.by('drivePlay')[0].onclick()
    assert.deepEqual(s.jumps,[100])
  }
  const first=fixture()
  Object.assign(first,{window:null,stationary:null,reviewed:false,samples:[first.samples[0]],at_ms:null,last_ms:0})
  const view=mount(first)
  assert.equal(view.cursor(),0)
  assert.equal(view.by('driveFocus').length,0)
  assert.ok(view.all.find(n=>n.tag==='input').disabled)
  assert.ok(view.arcs.every(a=>a.every(Number.isFinite)))
})

test('首条绕行计划、侧车冲突与实测回归只能使用各自证据',()=>{
  const d=fixture()
  d.window.first_avoid_plan={plan_ms:750,points:101,predicted_clearance_confirmed:true,
    complete_return:true,observation_sha256:'a'.repeat(64),plan_sha256:'7'.repeat(64)}
  d.window.first_side_conflict_ms=450
  d.stationary=null
  const s=mount(d)
  assert.equal(s.key('绕行计划').dataset.driveAt,'750')
  assert.equal(s.key('侧车冲突').dataset.driveAt,'450')
  assert.equal(s.key('占用时冲突'),undefined)
  assert.equal(s.key('主车零速'),undefined)
  assert.equal(s.key('稳定回归'),undefined)
  assert.ok(s.text(s.main).includes('实测稳定回归 未证实'))
  d.window.geometry.stable_return_ms=1000
  const restored=mount(d)
  assert.equal(restored.key('稳定回归').dataset.driveAt,'1000')
})

test('列名决定读数，缺列、帧数及事件错拍被拒绝',()=>{
  const d=fixture()
  d.names.reverse()
  d.samples.forEach(row=>row.reverse())
  const s=mount(d)
  assert.equal(s.field('cause').textContent,'故障占道')
  assert.deepEqual(s.by('driveField').map(b=>JSON.parse(b.dataset.driveRaw)),d.samples[5])
  for(const change of [
    f=>f.names[0]='other',f=>f.names.pop(),f=>f.samples[0].pop(),f=>f.samples.pop(),
    f=>f.step_ms=100,f=>f.last_ms=975,f=>f.window.planner_used_ms=255,
    f=>f.window.first_open_packet_ms=-50,f=>f.stationary.c1_stop_ms=1050
  ]){
    const bad=fixture();change(bad)
    assert.throws(()=>mount(bad),/字段|事件/)
  }
})
