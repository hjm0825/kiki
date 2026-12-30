// Isolated contract fixtures only. No archive, simulator, service or browser.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync,readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

function source(name){
  const here=new URL('./'+name,import.meta.url)
  return readFileSync(existsSync(here)?here:new URL('../desktop/'+name,import.meta.url),'utf8')
}
const window={t100P2:{checkRun:()=>''}}
runInNewContext(source('restart-review.js'),{window})
const {verify,render,link}=window.t100RestartReview
const names=['lead_mps','ego_mps','clearance_m','swept_m','ego_x_m','lead_x_m','target_mps',
  'requested_throttle','requested_brake','applied_source_ms','applied_throttle','applied_brake','travel_m',
  'accepted','c1_stopped','holding','left','right','overtake','cause','intent','progress','lp_first_mps',
  'station_m','block','selected_left','acceleration','elapsed_ms','lp_target','line_m','head_tail_m','head_head_m','tail_head_m']
const phases=['车身首次跨越分界线','主车头与前车尾平齐','两车头平齐','主车尾与前车头平齐且尚未回归']
const fields=names.slice(-4)
const get=(d,ms,k)=>d.samples[ms/50][names.indexOf(k)]
const set=(d,ms,k,v)=>{d.samples[ms/50][names.indexOf(k)]=v}
const groups=[
  ['861ebb3e6ede10fc','b58852625531552c0ab91f8c800e3f81866424678a52d4754c49b26f80d93b15'],
  ['7618ecdf8bfbbcd8','832ae26202e193a8339129b7031c63dfc3d0a74e41a40721016e61d4794e104e'],
  ['16c4aeb526394fdd','2d34db1bef3dbcf3958cc5c21ca7232f02acd7287e790a54cb1e4a0a35525ccd'],
  ['d990ea7d52e13449','0e971e84b84a4fded96b983563fbfa642fcd96e3abaffe4160e7bb65ae449406'],
  ['229d7ebe7e770fcf','8c63a908d285bbfa2724ae5547ce6d245f44dd424a3fa49a79d1cade76b19af8'],
  ['e8b5a46b872afe1f','632e22ab5e65b8167d21352c6b5d944c86ca7628dc45fd23f92b86acf65fbb36'],
  ['6c27773e048d6939','fcc521dd51e02b3f4058640bbb2462184aef1566533d23cec53f7237aed05af7'],
  ['461b966e0cbbcd4a','df05f8f64e9e897234abd72fa3f93264c170a70c4f99e605b5ab5f8aff06f6cb']
]
const hash=n=>String(n).repeat(64)
const archives=['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json',
  'manifest.json','sdk-members.json','route.json','sdk-execution.json']
const lead='3221225473',length=2.58743936364802
const inspect=f=>verify(f.d,f.run,f.item,f.meta)

function frames(group,trigger,early=false){
  const samples=[]
  let leadX=168.06171962114655,prev=0
  for(let ms=0;ms<=90000;ms+=50){
    const stop=trigger===null,hold=stop&&ms>=6000,stopped=stop&&ms>=7050
    const v=trigger===null?0:Math.max(0,Math.min(1,(ms-trigger)/2000))
    leadX+=prev*.05;prev=v
    const moving=ms>=100&&(!stop||ms<=6000)
    const target=group%4
    const lineAt=trigger===null?null:target===0?trigger:trigger-1000
    const line_m=lineAt===null?-.7:ms<lineAt-50?-.7:ms===lineAt-50?0:.6
    const offset=target===2?length:target===3?2*length:0
    const travel=trigger===null?Math.max(0,Math.min(4,(ms-50)/1500)):
      (5+offset)*Math.max(0,(ms-50)/(trigger-50))
    let ht=travel-5-(leadX-168.06171962114655)
    if(early&&ms===trigger-2000)ht=offset
    const gap=stop?5-travel:5
    const control=ms>0&&!hold
    const row={
      lead_mps:v,ego_mps:moving?.4:0,clearance_m:gap,swept_m:gap-.05,
      ego_x_m:160+travel,lead_x_m:leadX,target_mps:ms?hold?0:.4:null,
      requested_throttle:control?.05:0,requested_brake:control?0:1,applied_source_ms:ms?ms-50:null,
      applied_throttle:ms?samples.at(-1)[7]:null,applied_brake:ms?samples.at(-1)[8]:null,
      travel_m:ms?travel+160-samples.at(-1)[4]:null,accepted:true,c1_stopped:stopped,holding:hold,
      left:ms?true:null,right:ms?false:null,overtake:ms?group<4:null,cause:ms&&!v?'unknown':null,
      intent:ms?'FOLLOW':null,progress:stop&&ms>=7100?'following_stop':'monitor',
      lp_first_mps:ms?.4:null,station_m:ms?Math.min(180,travel):null,
      block:ms>=5050&&!v?'wait_reason_unverified':null,selected_left:ms?false:null,acceleration:0,
      elapsed_ms:ms&&!v?ms-50:null,lp_target:ms?lead:null,line_m,head_tail_m:ht,
      head_head_m:ht-length,tail_head_m:ht-2*length
    }
    samples.push(names.map(k=>row[k]))
  }
  return samples
}
function geometry(samples,group,trigger){
  const phase=phases[group%4],projections={}
  for(const [i,key] of fields.entries()){
    const values=samples.map(r=>r[names.indexOf(key)])
    const times=values.flatMap((v,j)=>j&&(i===0?v>0&&values[j-1]<=0:v>=0&&values[j-1]<0)?[j*50]:[])
    const max_m=Math.max(...values)
    projections[phases[i]]={first_crossing_ms:times[0]??null,
      first_eligible_ms:times.find(t=>get({samples},t,'line_m')>0)??null,
      max_m,max_ms:values.indexOf(max_m)*50,last_m:values.at(-1)}
  }
  const at=x=>trigger!==null&&trigger+x<=90000?trigger+x:null
  return {leader:lead,phase,frames:1801,observed_ms:90000,projections,
    triggered:trigger!==null,trigger_ms:trigger,
    first_line_crossing_ms:projections[phases[0]].first_crossing_ms,
    first_target_crossing_ms:projections[phase].first_crossing_ms,
    max_line_projection_m:projections[phases[0]].max_m,max_target_projection_m:projections[phase].max_m,
    lead_restarted_ms:at(50),lead_displaced_ms:at(100),lead_at_target_ms:at(2000),
    ramp_samples:trigger===null?0:Math.min(40,(90000-trigger)/50)}
}
function fixture(group=2,repeat=1,trigger=null,early=false){
  const [id,condition_hash]=groups[group],slot=2278+group*3+repeat-1
  const layer=group===2?'核心':'扩展',stop=trigger===null
  const base={slot,repeat,condition_hash,case_id:'S04-'+id}
  const run={run_id:'a'.repeat(32),ego:'Ego_001',restart_review:true,engineering:true,
    status:'complete',first_ms:0,last_ms:90000,frame_count:1801}
  const meta={...base,ego:run.ego,complete:true,version:'P2.0.0',controller_version:'C1.0.0',
    variant:'S04',build:hash('b'),acceptance:false,layer}
  const proof={campaign:'p2-product-probe-test',freeze:hash('1'),case:hash('2'),dispatch:hash('3'),
    permit:hash('4'),reviewer:hash('5'),projection:hash('6'),rights:hash('7'),bound:hash('8'),
    report:hash('9'),response:hash('a'),presentation:hash('c'),
    archive:Object.fromEntries(archives.map(k=>[k,hash('e')]))}
  const review={mode:'engineering-only',freeze_sha256:proof.freeze,case_sha256:proof.case,
    sources:{'restart_window.py':proof.reviewer,'restart_projection.py':proof.projection,
      'restart_rights.py':proof.rights,'restart_bound.py':proof.bound,'restart_report.py':proof.report,
      'restart_response.py':proof.response}}
  const samples=frames(group,trigger,early)
  const a={ok:true,issues:[],checked_frames:1801,accepted_frames:1801,native_frames:1801,
    tracking_frames:stop?119:1800,applied_pairs:1800,unconfirmed_frames:0}
  const w={kind:'restart',frames:1801,applied_pairs:1800,leader:lead,observed_ms:90000,
    borrow_left:true,borrow_right:false,overtake:group<4,permission_ms:50,
    permission_op:group<4?'overtake_permission':'borrowing_permission',tracker_frames:a.tracking_frames,
    hold_frames:stop?1681:0,stopped_frames:stop?1660:0,lead_received_ms:50,start_moving_ms:100,
    first_review_ms:5050,first_hold_ms:stop?6000:null,zero_ms:stop?6050:null,
    c1_stop_ms:stop?7050:null,business_stop_ms:stop?7100:null,
    min_clearance_ms:stop?6050:0,min_clearance_m:stop?1:5,min_swept_clearance_ms:stop?6050:0,
    min_swept_clearance_m:stop?.95:4.95,geometry:geometry(samples,group,trigger)}
  const s={accepted_brake_ms:stop?6000:null,applied_brake_ms:stop?6050:null,zero_ms:w.zero_ms,
    c1_stop_ms:w.c1_stop_ms,business_stop_ms:w.business_stop_ms}
  const g=w.geometry,t=g.lead_restarted_ms
  Object.assign(w,s,{stopped:stop,follow_samples:1800,departure_attempt_ms:g.first_line_crossing_ms,
    verified_receipt_ids:[w.permission_op+'/road/50'],response:stop?null:{
      trigger_ms:trigger,leader:lead,ramp_samples:g.ramp_samples,lead_restarted_ms:t,
      lead_displaced_ms:g.lead_displaced_ms,lead_at_target_ms:g.lead_at_target_ms,
      lead_received_ms:t,review_ms:t,accepted_ms:t,applied_ms:g.lead_displaced_ms,reduction_ms:null,
      deceleration_ms:null,fully_out_ms:null,reentry_ms:null,returned_ms:null,risk_stop_ms:null,
      already_decelerating:t===null?null:false,observed_mps:t===null?null:.025,speed_delta_mps:t===null?null:.375,
      stages:t===null?[]:[{ms:t,intent:'FOLLOW',stage:'NONE',target:lead,reason:'follow:'+lead}],
      complete:false,violations:[],missing:[{code:'no_return',ms:90000,reason:'未核实整车回归'}]}})
  const event={...base,run_id:run.run_id,complete:true,passed:false,at_ms:stop?5050:trigger,
    reason:stop?'未自主到达阶段':'缺少重新评估的证据',verdict:stop?'工程实录 · 未触发':'工程实录 · 缺证'}
  const item={...event,layer,engineering:true,recomputed:true,evidence:{archive:{...proof.archive},review},
    obligations:{events:{timed_follow:structuredClone(w),stationary:structuredClone(s)}}}
  const d={...event,scope:'engineering_restart_only',acceptance:false,clause:'Q22.15',ego:run.ego,
    build:meta.build,proof,step_ms:50,last_ms:90000,expected_ms:90000,audit:a,reviewed:true,window:w,
    stationary:s,samples,names:[...names],outcome:{status:stop?'observed_stop':'observed_follow',
      reason:stop?'follow:'+lead:'follow_window_complete',measured_stop:stop,collision:false,arrived:false}}
  return {run,meta,d,item}
}
function short(){
  const f=fixture()
  Object.assign(f.d,{window:null,stationary:null,reviewed:false,at_ms:null,
    last_ms:100,verdict:'工程实录 · 失败',reason:'仿真中断',outcome:{status:'failed'},audit:{checked_frames:3}})
  f.d.samples=f.d.samples.slice(0,3)
  Object.assign(f.run,{frame_count:3,last_ms:100})
  Object.assign(f.item,{at_ms:null,verdict:f.d.verdict,reason:f.d.reason,obligations:{events:{}}})
  return f
}
function align(f){
  f.item.obligations.events={timed_follow:structuredClone(f.d.window),stationary:structuredClone(f.d.stationary)}
  return f
}

test('八组各三次重复独立绑定，禁超仍须实收左借',()=>{
  for(let group=0;group<8;group++)for(const repeat of [1,2,3]){
    const f=fixture(group,repeat)
    assert.equal(inspect(f),f.d)
    assert.equal(get(f.d,50,'left'),true)
    assert.equal(get(f.d,50,'overtake'),group<4)
    const swapped=group<4?'borrowing_permission':'overtake_permission'
    f.d.window.permission_op=swapped
    assert.throws(()=>inspect(align(f)))
  }
})
test('真实重置坐标与首帧有符号投影必须相符，重置精度不适用于后续跨线',()=>{
  const f=fixture()
  const x=159.9999999989155
  for(const k of ['ego_x_m','head_tail_m','head_head_m','tail_head_m']){
    set(f.d,0,k,get(f.d,0,k)+(x-160))
  }
  assert.equal(inspect(f),f.d)
  for(const [k,v] of [['ego_x_m',160-1.1e-8],['ego_x_m',160+1.1e-8],
    ['head_tail_m',-5+6e-9],['head_tail_m',-5-1.1e-8],['ego_mps',1e-12]]){
    const copy=structuredClone(f)
    set(copy.d,0,k,v)
    assert.throws(()=>inspect(copy))
  }
  set(f.d,50,'line_m',Number.EPSILON)
  assert.throws(()=>inspect(f))
})
test('四阶段按严格符号比较，过零可以早于有效触发',()=>{
  for(let group=0;group<8;group++){
    const f=fixture(group,1,14000,group%4>0)
    assert.equal(inspect(f),f.d)
    const g=f.d.window.geometry
    assert.equal(g.first_target_crossing_ms,group%4?12000:14000)
    assert.equal(g.trigger_ms,14000)
    assert.equal(g.lead_restarted_ms,14050)
    assert.equal(g.lead_displaced_ms,14100)
    assert.equal(g.lead_at_target_ms,16000)
    assert.equal(g.ramp_samples,40)
    g.trigger_ms=group%4?12000:13950
    assert.throws(()=>inspect(align(f)))
  }
})
test('重复号、分层、判定、档案、来源、时钟和列类型均须一致',()=>{
  for(const change of [
    f=>f.run.run_id='c'.repeat(32),f=>f.d.scope='engineering_drive_only',
    f=>f.meta.build=hash(8),f=>f.d.acceptance=true,f=>f.item.engineering=false,
    f=>f.item.layer=f.meta.layer='扩展',f=>f.item.condition_issue='旧条件',
    f=>f.run.restart_review=false,f=>f.d.proof.archive['history.db']=hash('4'),
    f=>delete f.item.evidence.review.sources['restart_rights.py'],f=>f.d.proof.projection=hash('1'),
    f=>f.d.proof.response=hash('1'),f=>f.d.proof.dispatch='',
    f=>f.item.repeat=f.meta.repeat=f.d.repeat=2,f=>f.meta.case_id=f.d.case_id=f.item.case_id='S04-test',
    f=>f.item.reason='换判',f=>f.item.at_ms=f.d.at_ms=51,f=>f.item.passed=true,
    f=>{f.item.safety={observed:true};f.d.verdict=f.item.verdict='工程实录 · 缺证'},
    f=>f.d.reviewed=true,f=>f.d.names.reverse(),f=>f.d.samples.pop(),f=>f.d.samples[1].pop(),
    f=>f.run.frame_count--,f=>f.d.step_ms=100,f=>set(f.d,50,'left',1),
    f=>set(f.d,50,'ego_mps',NaN),f=>set(f.d,50,'lp_target',3221225473)
  ]){
    const f=short()
    change(f)
    assert.throws(()=>inspect(f),String(change))
  }
})
test('错误的同拍路权、等待时钟、施加、位姿与停稳不能用改写汇总补齐',()=>{
  const f=fixture()
  for(const [ms,key,value] of [
    [0,'lp_target',lead],[0,'left',true],[0,'applied_source_ms',0],[50,'overtake',false],
    [50,'left',false],[50,'lp_target','3221225494'],[50,'lp_target',null],[50,'accepted',false],
    [50,'station_m',.2],[100,'cause','disabled'],[50,'block','wait_reason_unverified'],
    [5050,'block',null],[5050,'elapsed_ms',4999],[6000,'holding',false],[6000,'c1_stopped',true],
    [6050,'applied_source_ms',6050],[6050,'applied_brake',0],[7100,'progress','monitor'],
    [7850,'lead_x_m',170],[8050,'lead_mps',.1],[8150,'tail_head_m',0],
    [90000,'line_m',1e-16],[90000,'clearance_m',.001]
  ]){
    const before=get(f.d,ms,key)
    set(f.d,ms,key,value)
    assert.throws(()=>inspect(f),ms+' '+key)
    set(f.d,ms,key,before)
  }
  for(const change of [
    d=>d.window.geometry.ramp_samples=40,d=>d.window.geometry.phase=phases[0],
    d=>d.window.geometry.lead_restarted_ms=0,d=>d.window.min_clearance_ms=6100,
    d=>d.window.first_hold_ms=6050,d=>d.window.lead_received_ms=0,
    d=>d.window.business_stop_ms=7050,d=>d.window.stopped_frames--,
    d=>d.stationary.applied_brake_ms=6100,d=>d.audit.tracking_frames++,
    d=>d.window.verified_receipt_ids=[],d=>d.window.response={},d=>d.window.stopped=false,
    d=>d.outcome.status='timeout',d=>d.outcome.reason='follow_window_complete'
  ]){
    const bad=structuredClone(f)
    change(bad.d)
    assert.throws(()=>inspect(align(bad)),String(change))
  }
  assert.equal(inspect(f),f.d)
})
test('实收、响应提交、施加与整车并回不可错拍或伪造',()=>{
  const f=fixture(1,1,14000)
  for(const change of [
    p=>p.lead_received_ms=14000,p=>p.applied_ms=14050,p=>p.speed_delta_mps=0,p=>p.complete=true,
    p=>p.returned_ms=14050,p=>p.stages[0].target='别的前车',p=>p.missing[0].ms=14001,
    p=>p.deceleration_ms=14200
  ]){
    const bad=structuredClone(f)
    change(bad.d.window.response)
    assert.throws(()=>inspect(align(bad)),String(change))
  }
})
test('完整等待、尾段触发或系统中断都不能冒充符合',()=>{
  for(const f of [fixture(),fixture(1,1,88050),fixture(3,2,89950),fixture(4,1,90000),short()]){
    assert.equal(inspect(f),f.d)
    f.d.verdict=f.item.verdict='工程实录 · 符合'
    assert.throws(()=>inspect(f))
  }
  const bad=fixture(1,1,14000,true)
  bad.d.verdict=bad.item.verdict='工程实录 · 未触发'
  assert.throws(()=>inspect(bad))
  const failed=fixture()
  failed.d.verdict=failed.item.verdict='工程实录 · 失败'
  assert.equal(inspect(failed),failed.d)
})
function ui(width=1040){
  let path=[]
  const played=[],strokes=[],arcs=[]
  const ctx={scale(){},setLineDash(){},clearRect(){},fillText(){},fill(){},beginPath(){path=[]},
    moveTo(x,y){path.push(['move',x,y])},lineTo(x,y){path.push(['line',x,y])},
    stroke(){strokes.push([this.strokeStyle,path])},arc(...args){arcs.push(args)}}
  function create(parentNode,tag,text,cls){
    const element={tag,parentNode,textContent:text??'',className:cls??'',children:[],style:{},dataset:{},
      attrs:{},setAttribute(k,v){this.attrs[k]=String(v)},getContext(){return ctx},
      getBoundingClientRect(){return {left:40,width}},replaceChildren(){this.children=[]}}
    if(parentNode)parentNode.children.push(element)
    return element
  }
  const button=(p,s,onclick,c)=>Object.assign(create(p,'button',s,c),{onclick})
  const root=Object.assign(create(null,'dialog'),{open:true,close(){this.open=false},
    removeAttribute(k){assert.equal(k,'data-restart-verified');delete this.dataset.restartVerified}})
  const main=create(root,'section'),message=create(root,'output')
  const tools={button,create,dialog:()=>({root,main,message})}
  const nodes=n=>[n,...n.children.flatMap(nodes)]
  const all=()=>nodes(main),by=key=>all().filter(n=>key in n.dataset)
  const field=k=>by('restartField').find(n=>n.dataset.restartField===k)
  const event=k=>by('restartKey').find(n=>n.dataset.restartKey===k)
  const seek=t=>{const input=all().find(n=>n.tag==='input');input.value=String(t);input.oninput()}
  const cursor=()=>Number(by('restartCursor')[0].dataset.restartCursor)
  const text=n=>nodes(n).map(e=>e.textContent).join(' ')
  return {tools,root,main,message,all,by,event,field,seek,cursor,text,played,strokes,arcs}
}
function mount(f,width){
  const u=ui(width)
  render(u.tools,u.root,u.main,f.d,ms=>u.played.push(ms))
  return u
}
test('两种路权下均展示原判、来源、33 列原始值和可核实的定位',()=>{
  for(const group of [2,4]){
    const f=fixture(group),u=mount(f),d=f.d
    assert.equal(u.cursor(),5050)
    assert.equal(u.by('restartSeries').length,5)
    assert.deepEqual(u.by('restartField').map(n=>n.dataset.restartField),names)
    assert.equal(u.all().filter(n=>n.className==='restart-part').length,3)
    const proof=u.text(u.all().find(n=>n.className==='restart-help'))
    for(const k of [d.run_id,d.build,d.proof.archive['route.json'],d.proof.rights,'restart_response.py',
        d.window.permission_op])assert.ok(proof.includes(k))
    assert.ok(u.text(u.main).includes(group<4?'允许超车':'禁止超车'))
    assert.ok(u.text(u.main).includes('有效触发 · 未触发'))
    assert.ok(u.text(u.main).includes('前车起速 · 未观测'))
    const expected={'LD 实收':50,'LP 跟车':50,停因复核:5050,主车起步:100,最小净距:6050,最小扫掠下界:6050,
      停车轨迹:6000,'C1 制动':6000,下拍施加:6050,主车零速:6050,'C1 停稳':7050,停稳反馈:7100}
    assert.equal(u.by('restartAt').length,Object.keys(expected).length)
    for(const [key,ms] of Object.entries(expected)){
      const b=u.event(key)
      assert.equal(b.dataset.restartAt,String(ms))
      b.onclick()
      assert.equal(u.played.pop(),ms)
    }
    for(const ms of [0,50,100,5000,5050,6000,6050,7050,7100,90000]){
      u.seek(ms)
      assert.equal(u.cursor(),ms)
      assert.deepEqual(u.by('restartField').map(b=>JSON.parse(b.dataset.restartRaw)),d.samples[ms/50])
      assert.ok(u.by('restartField').every(b=>b.textContent.length>0))
    }
    assert.equal(u.all().find(n=>n.textContent==='下一拍').disabled,true)
    u.seek(0)
    assert.equal(u.all().find(n=>n.textContent==='上一拍').disabled,true)
    assert.equal(u.field('left').textContent,'—')
    u.all().find(n=>n.textContent==='下一拍').onclick()
    assert.equal(u.field('applied_source_ms').textContent,'0.000 s')
    u.seek(5050)
    u.by('restartThemeSwitch')[0].onclick()
    assert.equal(u.cursor(),5050)
    assert.equal(u.root.dataset.restartTheme,'light')
    assert.equal(u.event('停因复核').attrs['aria-current'],'true')
    for(const color of ['#43dfc6','#80b6ff','#ffc484','#d59cff','#ff92a7','#006e60','#155bb1','#a14400',
        '#8034a4','#a32b53'])assert.ok(u.strokes.some(([c])=>c===color))
  }
})

test('先过零再跨线、重复到达和末段触发分别定位，不补造后续实测',()=>{
  const full=mount(fixture(1,1,14000,true))
  assert.equal(full.cursor(),14000)
  assert.ok(full.text(full.main).includes('未核实整车回归'))
  const applied=full.by('restartResponse').find(n=>n.textContent.startsWith('响应施加'))
  applied.onclick()
  assert.equal(full.played.pop(),14100)
  for(const [k,ms] of Object.entries({目标过零:12000,首次跨线:13000,有效触发:14000,前车起速:14050,
      首段位移:14100,'达到 1 m/s':16000})){
    full.event(k).onclick()
    assert.equal(full.played.pop(),ms)
  }
  for(const t of [88050,89900,89950,90000]){
    const u=mount(fixture(4,1,t),320)
    assert.ok(u.text(u.main).includes('加速证据不足'))
    assert.equal(u.event('有效触发').dataset.restartAt,String(t))
    assert.equal(!!u.event('前车起速'),t<=89950)
    assert.equal(!!u.event('首段位移'),t<=89900)
    assert.equal(u.event('达到 1 m/s'),undefined)
    assert.ok(u.arcs.every(a=>a.every(Number.isFinite)))
  }
})
test('中断只保留原始帧，空值断线，窄屏点击也只选择合法拍',()=>{
  const f=short()
  f.d.samples[1][names.indexOf('target_mps')]=null
  set(f.d,0,'target_mps',.2)
  set(f.d,50,'travel_m',1e-9)
  const u=mount(f,260)
  assert.equal(u.by('restartAt').length,0)
  assert.equal(u.by('restartFocus').length,0)
  assert.ok(u.text(u.main).includes('整窗证据未核实'))
  assert.ok(u.text(u.main).includes('仿真中断'))
  const moves=u.strokes.find(([color])=>color==='#ffc484')[1]
  assert.deepEqual(moves.map(r=>r[0]),['move','move'])
  const c=u.all().find(n=>n.tag==='canvas')
  for(const [x,ms] of [[0,0],[188,50],[4000,100]]){
    c.onclick({clientX:x})
    assert.equal(u.cursor(),ms)
    u.by('restartPlay')[0].onclick()
    assert.equal(u.played.pop(),ms)
  }
  u.seek(50)
  for(const t of [-50,25,150,NaN,Infinity]){
    u.seek(t)
    assert.equal(u.cursor(),50)
  }
  assert.equal(u.field('travel_m').textContent,'1.000e-9 m')
  const css=source('restart-review.css')
  assert.match(css,/max-width:540px/)
  assert.match(css,/#product-restart-review .*:focus-visible/)
  assert.doesNotMatch(css,/drive-|queue-|sequence-/)
})
function gui(change){
  const f=fixture(),u=ui(),calls=[]
  const tools={...u.tools,M:{info:()=>f.meta},async request(path){
    calls.push(path)
    const data=structuredClone(path.endsWith('/report')?{engineering:true,runs:[f.item]}:f.d)
    if(change)change(data,calls.length)
    return data
  }}
  const action=link(tools,null,f.run,async t=>u.played.push(t))
  return {...u,action,f,calls}
}
test('列表与报告每次打开并重新核验，快速重复点击只跳转一次',async()=>{
  const u=gui()
  assert.equal(u.action.dataset.restartRun,u.f.run.run_id)
  await u.action.onclick()
  assert.equal(u.root.dataset.restartVerified,u.f.run.run_id)
  await Promise.all([u.event('主车零速').onclick(),u.event('停因复核').onclick()])
  assert.deepEqual(u.played,[6050])
  assert.equal(u.root.open,false)
  assert.deepEqual(u.calls,Array(2).fill(['/api/p2/report','/api/p2/restart-review?run_id='+u.f.run.run_id]).flat())
})
test('无数据、重复场次、原件变更或二次核验异常时撤回全部链接',async()=>{
  for(const mutate of [
    (x,i)=>{if(i===1)x.runs=[]},(x,i)=>{if(i===1)x.runs.push(x.runs[0])},
    (x,i)=>{if(i===2)x.samples=[]},(x,i)=>{if(i===3)x.runs[0].passed=true},
    (x,i)=>{if(i===3)x.runs[0].safety={known:false,observed:null}},
    (x,i)=>{if(i===3)x.runs[0].findings=[{kind:'失败'}]},
    (x,i)=>{if(i===4)x.proof.presentation=hash('8')},
    (x,i)=>{if(i===4)set(x,90000,'lp_first_mps',.12345)},
    (x,i)=>{if(i===4)throw Error('原始档案已关闭')}
  ]){
    const u=gui(mutate)
    await u.action.onclick()
    if(u.event('停因复核'))await u.event('停因复核').onclick()
    assert.equal(u.root.dataset.restartVerified,undefined)
    assert.equal(u.by('restartAt').length,0)
    assert.equal(u.by('restartPlay').length,0)
    assert.deepEqual(u.played,[])
    assert.match(u.message.textContent,/未开放/)
  }
})
test('异步复核期间关闭面板后不再跳转',async()=>{
  const u=gui()
  await u.action.onclick()
  u.seek(90000)
  const pending=u.by('restartPlay')[0].onclick()
  u.root.close()
  await pending
  assert.deepEqual(u.played,[])
})
