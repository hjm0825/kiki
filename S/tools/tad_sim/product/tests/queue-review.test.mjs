// Isolated contract and rejection tests. All rows below are synthetic.
// No recording, transport, simulator, archive or network is opened.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync,readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const local=new URL('./queue-review.js',import.meta.url)
const script=readFileSync(existsSync(local)?local:new URL('../desktop/queue-review.js',import.meta.url),'utf8')
const window={t100P2:{checkRun:()=>null}}
runInNewContext(script,{window})
const {verify,link}=window.t100QueueReview
const hash=n=>String(n).repeat(64)
const receiptNames=['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json',
  'manifest.json','sdk-members.json','route.json','sdk-execution.json']
const names=['lead_mps','ego_mps','clearance_m','ego_x_m','lead_x_m','target_mps','requested_throttle',
  'requested_brake','applied_source_ms','applied_throttle','applied_brake','travel_m','accepted',
  'c1_stopped','holding','left','right','overtake','inside','granted','stop_s','sent','signal','reply',
  'elapsed_ms','review','cause','intent','progress','lp_first_mps','station_m','ld_visit','request']
function fixture(traffic=true,repeat=1){
  const slot=(traffic?2223:2250)+repeat,end=traffic?90000:120000
  const ident={slot,repeat,case_id:traffic?'S04-de883669fc42c6d8':'S04-3a03c672587a840a',
    condition_hash:traffic?'a8384bb9c63e42a5f075eb773fcb0e13c92518d1ba9ee22422e6bdb7d0653001':
      '093d650abd6fc2959e4dacaffd130f3d8664b90af678ce81f947711f03ea58a6'}
  const run={queue_review:true,run_id:'f'.repeat(32),ego:'Ego_001',status:'complete',engineering:true,
    first_ms:0,last_ms:end}
  const meta={...ident,ego:run.ego,acceptance:false,complete:true,version:'P2.0.0',controller_version:'C1.0.0',
    variant:'S04',layer:'核心',build:hash(2)}
  const proof={campaign:'p2-product-probe-unit',freeze:hash(1),dispatch:hash(3),permit:hash(4),case:hash(5),
    presentation:hash(6),reviewer:hash(7),route:hash(8),report:hash(9),actors:hash('a'),permission:hash('b'),
    archive:Object.fromEntries(receiptNames.map(k=>[k,hash('d')]))}
  const review={mode:'engineering-only',case_sha256:proof.case,freeze_sha256:proof.freeze,
    sources:{'queue_window.py':proof.reviewer,'queue_report.py':proof.report,'queue_actors.py':proof.actors,
      'queue_permit.py':proof.permission,'follow_route.py':proof.route}}
  const trigger=traffic?20000:40000,stop=trigger+2000,restart=stop+(traffic?15000:30000)
  const clear=traffic?restart+5000:restart,brake=traffic?19000:trigger+50,zero=brake+1000
  const leader='3221225494',rows=[],at=t=>rows[t/50]
  const front=1.767999939322527,rear=2.58743936364802/2,origin=160+front+5+rear
  let leadX=origin,egoX=160,entered=null
  for(let t=0;t<=end;t+=50){
    const b=rows.at(-1)
    if(t<=trigger)leadX=origin+t/1000
    else leadX+=b[0]*.05
    const lead=t<=trigger||t>=restart?1:Math.max(0,(stop-t)/2000)
    const ego=t===0?0:t<=brake||t>clear?1:Math.max(0,(zero-t)/1000)
    egoX+=ego*.05
    const waiting=t>=zero&&t<clear,inside=traffic&&egoX>=170&&egoX<=200
    if(inside&&entered===null)entered=t
    const point=traffic&&t>=1000&&t<clear
    const stopping=point&&leadX-160-rear-front-1>20
    const stopped=t>=zero+1000&&t<=clear
    const sent=traffic&&t===clear,active=t>=stop&&t<restart
    const throttle=t>0&&(t<brake||t>=clear)?.1:0
    const request=inside?'A/7/'+(entered/50+1):null
    const target=t===0?null:waiting?0:t>=brake&&t<clear?.1:1
    rows.push([lead,ego,leadX-egoX-front-rear,egoX,leadX,target,throttle,throttle?0:1,
      t?t-50:null,b?.[6]??null,b?.[7]??null,t?ego*.05:null,true,stopped,waiting,
      t?!traffic:null,t?false:null,t?false:null,inside?true:null,inside?t>=clear:null,point?20:null,
      sent,sent,traffic&&t===clear+50,active?t-stop:null,active&&t-stop>=5000,active?'unknown':null,
      t?(stopping?'STOP':'FOLLOW'):null,t?(waiting&&b[13]?(point?'rule_wait':'following_stop'):'monitor'):'stop',
      target,t?egoX-160:null,inside?7:null,request])
  }
  const count=(k,v)=>rows.filter(r=>r[k]===v).length,clock=f=>rows.findIndex(f)*50
  const min=Math.min(...rows.map(r=>r[2])),minTime=clock(r=>r[2]===min)
  const n=rows.length,hold=count(14,true)
  const w={kind:'queue',frames:n,observed_ms:end,leader,side:null,applied_pairs:n-1,hold_frames:hold,
    tracker_frames:n-1-hold,follow_samples:count(27,'FOLLOW'),rule_wait_frames:count(28,'rule_wait'),
    following_stop_frames:count(28,'following_stop'),limited_frames:0,algorithm_cause:'unknown',
    script_cause:traffic?'traffic':'unknown',cause_input:false,borrow_left:!traffic,borrow_right:false,overtake:false,
    min_clearance_m:min,min_clearance_ms:minTime,min_swept_clearance_m:min-.01,min_swept_clearance_ms:minTime,
    leader_travel_m:leadX-origin,distance_trigger_ms:trigger,trigger_distance_m:trigger/1000,brake_ms:trigger+50,
    stop_ms:stop,review_ms:stop+5000,restart_ms:restart,cleared_ms:restart,lead_displaced_ms:restart+50,
    first_command_ms:brake,measured_brake_ms:brake+50,preexisting_deceleration:false,
    rule_first_ms:traffic?1000:null,lp_rule_ms:traffic?clock(r=>r[27]==='STOP'):null,
    ego_low_ms:zero-50,ego_stop_ms:zero+950,ego_zero_ms:zero,c1_stop_ms:zero+1000,
    feedback_stop_ms:zero+1050,clear_ms:clear,stationary_at_clear:true,drive_ms:clear,
    ego_start_ms:clear+50,ego_displaced_ms:clear+50,recovered_ms:clear+50,wait_ms:clear-zero,delay_ms:50,
    residual_m:0,post_zero_travel_m:0,road_receipt:null,permit:null}
  if(traffic){
    const remaining=(held)=>({ld_stops:[],ld_stop:false,nav_move:true,lp_intent:held?'STOP':'FOLLOW',
      lp_reason:held?'A:traffic':'follow:'+leader,lp_stop:false,guard_stop:false,trajectory:held?'stop':'follow'})
    const p=w.permit={zone:'A',zone_number:22,stop_id:'stop',entry:'entry',stop_s_m:20,stop_x_m:180,
      visit:1,ld_visit:7,entered_ms:entered,request:at(entered)[32],lead_stop_ms:stop,lead_release_ms:restart,
      lead_restart_ms:restart,resume_ms:restart,sent_ms:clear,permission_ms:clear,accepted_ms:clear,
      released_ms:clear,reply_ms:clear+50,crossing_ms:clock(r=>r[3]>180),exit_ms:clock(r=>r[3]>=200),
      ld_exit_ms:clock(r=>r[3]>200),first_drive_ms:clear,actual_start_ms:clear+50,speed_resume_ms:clear+50,
      max_unreleased_x_m:at(clear)[3],release_x_m:at(clear)[3],motion_clear_ms:clear,already_moving_at_release:false,
      start_delay_ms:50,before_release:remaining(true),on_release:remaining(false),speed_samples:{}}
    for(const k of ['entered_ms','lead_stop_ms','lead_release_ms','sent_ms','accepted_ms','released_ms',
      'reply_ms','motion_clear_ms','first_drive_ms','actual_start_ms','speed_resume_ms','crossing_ms','exit_ms']){
      const a=at(p[k])
      p.speed_samples[k]={ms:p[k],lead_mps:a[0],ego_mps:a[1],ego_x_m:a[3],lead_x_m:a[4]}
    }
  }else{
    w.road_receipt={id:'borrowing_permission/road/50',op:'borrowing_permission',source_ms:50,
      status:'applied',reason:'ld_rule_accepted',evidence:{source_ns:50000000,
        actual:{left:true,right:false,overtake:false,avoid:true},requested:{
          source:'Q28-R1/condition.params',condition_sha256:ident.condition_hash,case_sha256:proof.case,
          map_sha256:'0e9bf9b0b6412926c24a2fe46ff289b75e667fc90ed1935fa6c25ed695f7dcf5',map:12,
          scene:parseInt(proof.case.slice(0,13),16),task:run.run_id,borrow:true,overtake:false,
          left_opposing:false,occupy_opposite:false}}}
  }
  const finding={...ident,run_id:run.run_id,complete:true,passed:false,verdict:traffic?'工程实录 · 缺证':'工程实录 · 符合',
    reason:traffic?'前车管制停因未传入':'复核完成',at_ms:stop}
  const d={...finding,scope:'engineering_queue_only',acceptance:false,clause:traffic?'Q22.12':'Q22.13',
    reviewed:true,ego:run.ego,step_ms:50,expected_ms:end,last_ms:end,names:[...names],samples:rows,window:w,
    build:meta.build,outcome:{status:'observed_follow',reason:'follow_window_complete',measured_stop:false,
      arrived:false,collision:false},audit:{ok:true,issues:[],checked_frames:n,native_frames:n,accepted_frames:n,
      unconfirmed_frames:0,applied_pairs:n-1,tracking_frames:w.tracker_frames},proof}
  const item={...finding,recomputed:true,evidence:{review,archive:structuredClone(proof.archive)},
    obligations:{events:{timed_follow:structuredClone(w)}}}
  return {d,run,item,meta,w,at}
}
const inspect=({d,run,item,meta})=>verify(d,run,item,meta)
function rejectsEach(traffic,changes){
  for(const [label,change] of Object.entries(changes)){
    const f=fixture(traffic)
    change(f)
    assert.throws(()=>inspect(f),error=>error.name==='Error'&&!!error.message,label)
  }
}
function both(f,change){
  change(f.w)
  change(f.item.obligations.events.timed_follow)
}

test('只开放两个工程三槽组，保留原始缺证',()=>{
  for(const traffic of [true,false])for(const rep of [1,2,3]){
    const f=fixture(traffic,rep)
    assert.equal(inspect(f),f.d)
    assert.equal(f.d.passed,false)
    assert.equal(f.d.verdict,traffic?'工程实录 · 缺证':'工程实录 · 符合')
  }
})
test('报告、身份、摘要或逐帧证据缺失不得开放',()=>{
  rejectsEach(true,{
    formal:f=>f.d.acceptance=true,wrongSlot:f=>f.d.slot++,wrongRun:f=>f.run.run_id='d'.repeat(32),
    gate:f=>f.run.queue_review=false,contract:f=>f.d.names.reverse(),lost:f=>f.d.samples.pop(),
    incomplete:f=>f.item.complete=false,wrongBuild:f=>f.meta.build=hash(3),disagree:f=>f.item.reason='改变',
    offGrid:f=>f.d.at_ms=f.item.at_ms=25,window:f=>f.d.window=f.item.obligations.events.timed_follow=null,
    source:f=>f.d.proof.actors=hash('f'),logic:f=>f.d.proof.permission=hash('f'),
    noPermit:f=>delete f.d.proof.permit,archive:f=>delete f.d.proof.archive['trigger.json'],
    noProof:f=>delete f.d.proof,noReview:f=>delete f.item.evidence.review,noView:f=>f.d=null,
    forged:f=>f.item.obligations.events.timed_follow.leader='123',review:f=>f.d.reviewed=false,
    unchecked:f=>f.d.audit.native_frames--,unapplied:f=>f.d.audit.applied_pairs--,
    unconfirmed:f=>f.d.audit.unconfirmed_frames++,empty:f=>f.d.samples[300]=[]
  })
})
test('不从脚本补许可、信号、回显、请求、越线或实速',()=>{
  rejectsEach(true,{
    noPermit:f=>both(f,w=>w.permit=null),cause:f=>both(f,w=>w.cause_input=true),
    promote:f=>f.item.verdict=f.d.verdict='工程实录 · 符合',
    send:f=>f.at(42000)[21]=false,signal:f=>f.at(42000)[22]=false,replay:f=>f.at(42050)[22]=true,
    premature:f=>f.at(41950)[19]=true,late:f=>f.at(42000)[19]=false,echo:f=>f.at(42050)[23]=false,
    oldRule:f=>f.at(42000)[20]=20,earlyRelease:f=>f.at(41950)[20]=null,
    request:f=>f.at(42000)[32]='A/1/1',visit:f=>f.at(42000)[31]=1,
    clock:f=>both(f,w=>w.permit.accepted_ms+=50),crossing:f=>both(f,w=>w.permit.crossing_ms-=50),
    remaining:f=>both(f,w=>w.permit.on_release.guard_stop=true),peak:f=>both(f,w=>w.permit.max_unreleased_x_m=180.01),
    phantom:f=>both(f,w=>w.permit.actual_start_ms=42000),delay:f=>both(f,w=>w.permit.start_delay_ms=0),
    witness:f=>both(f,w=>w.permit.speed_samples.sent_ms.ego_mps=.01),
    noSpeed:f=>both(f,w=>delete w.permit.speed_samples.exit_ms)
  })
})
test('左借、超车、前车复核与主车实停分别核验',()=>{
  rejectsEach(false,{
    unknown:f=>f.at(47000)[26]='traffic',early:f=>f.at(46950)[25]=true,
    pulseOnly:f=>f.at(47050)[25]=false,missingTail:f=>f.at(71950)[25]=false,
    pastRestart:f=>f.at(72000)[25]=true,
    stale:f=>f.at(72000)[24]=30000,review:f=>both(f,w=>w.review_ms-=50),
    extraSignal:f=>f.at(72000)[22]=true,borrow:f=>f.at(48000)[15]=false,opposite:f=>f.at(48000)[16]=true,
    overtake:f=>f.at(48000)[17]=true,permission:f=>both(f,w=>w.road_receipt=null),
    forged:f=>both(f,w=>w.road_receipt.evidence.actual.overtake=true),
    otherRun:f=>both(f,w=>w.road_receipt.evidence.requested.task='f'),
    receipt:f=>both(f,w=>w.road_receipt.evidence.source_ns=0),
    initialFeedback:f=>f.at(0)[28]=null,origin:f=>f.at(0)[8]=0,unplanned:f=>f.at(0)[5]=0,history:f=>f.at(100)[8]=100,
    applied:f=>f.at(72050)[9]=0,c1:f=>f.at(50000)[13]=false,progress:f=>f.at(50000)[28]='rule_wait',
    nullTravel:f=>f.at(100)[11]=null,fakeSpeed:f=>f.at(100)[1]=NaN,
    wrongClock:f=>both(f,w=>w.c1_stop_ms=w.ego_stop_ms),falseStart:f=>both(f,w=>w.ego_start_ms=72000),
    forgedDelay:f=>both(f,w=>w.delay_ms=0),clipped:f=>f.at(50000)[2]=.099,
    forgedStop:f=>both(f,w=>w.stationary_at_clear=false),missingValue:f=>f.at(100)[30]=null
  })
})

function stub(f,modify=()=>{}){
  const requests=[],plays=[],colors=new Set()
  let current
  const ctx=new Proxy({},{
    get:(obj,key)=>obj[key]??(()=>{}),
    set:(obj,key,v)=>{obj[key]=v;if(key==='strokeStyle')colors.add(v);return true}
  })
  const create=(parentNode,tag,text='',className='')=>{
    const o={parentNode,tag,className,textContent:text??'',style:{},attrs:{},dataset:{},children:[],
      replaceChildren(){this.children=[]},
      setAttribute(k,v){this.attrs[k]=String(v)},
      removeAttribute(k){if(k==='data-queue-verified')delete this.dataset.queueVerified},
      getBoundingClientRect(){return {width:1000,left:40}},getContext(){return ctx},
      close(){this.open=false}}
    if(parentNode)parentNode.children.push(o)
    return o
  }
  const button=(p,title,callback,c)=>Object.assign(create(p,'button',title,c),{onclick:callback})
  const dialog=()=>{
    const root=create(null,'dialog');root.open=true
    current={root,main:create(root,'section'),message:create(root,'output')}
    return current
  }
  async function request(url){
    requests.push(url)
    const result=url==='/api/p2/report'?{engineering:true,runs:[structuredClone(f.item)]}:structuredClone(f.d)
    modify(result,requests.length)
    return result
  }
  const linkButton=link({M:{info:()=>f.meta},create,button,dialog,request},create(null,'div'),f.run,t=>plays.push(t))
  const flatten=node=>[node,...node.children.flatMap(flatten)]
  return {requests,plays,colors,linkButton,open:async()=>{await linkButton.onclick();return current},
    all:key=>flatten(current.main).filter(e=>key in e.dataset),
    find:match=>flatten(current.main).find(match)}
}
test('滑块与画布逐拍取值，深浅色保留光标，播放重读同一原件',async()=>{
  for(const traffic of [true,false]){
    const f=fixture(traffic),s=stub(f),{root}=await s.open()
    const cursor=s.all('queueCursor')[0],range=s.find(e=>e.tag==='input')
    assert.equal(root.dataset.queueVerified,f.run.run_id)
    assert.equal(s.linkButton.dataset.queueRun,f.run.run_id)
    assert.equal(Number(cursor.dataset.queueCursor),traffic?42000:47000)
    assert.equal(s.all('queueField').length,33)
    assert.equal(s.find(e=>e.tag==='strong').textContent,f.d.verdict)
    const link=s.all('queueKey').find(e=>e.dataset.queueKey===(traffic?'LD 实收':'借道权限'))
    assert.equal(Number(link.dataset.queueAt),traffic?42000:50)
    for(const t of [0,50,22000,42000,42050,f.d.last_ms]){
      range.value=String(t);range.oninput()
      assert.equal(Number(s.all('queueMs')[0].dataset.queueMs),t)
      assert.deepEqual(s.all('queueField').map(b=>b.dataset.queueField),names)
      assert.deepEqual(s.all('queueField').map(b=>JSON.parse(b.dataset.queueRaw)),f.at(t))
    }
    s.find(e=>e.tag==='canvas').onclick({clientX:561})
    const target=f.d.last_ms/2
    assert.equal(Number(cursor.dataset.queueCursor),target)
    await s.all('queueThemeSwitch')[0].onclick()
    assert.equal(root.dataset.queueTheme,'light')
    assert.equal(Number(cursor.dataset.queueCursor),target)
    for(const color of ['#43dfc6','#80b6ff','#ffc484','#d59cff','#006e60','#155bb1','#a14400','#8034a4']){
      assert.ok(s.colors.has(color))
    }
    await s.all('queuePlay')[0].onclick()
    assert.deepEqual(s.plays,[target]);assert.equal(root.open,false)
    assert.deepEqual(s.requests,Array(2).fill(['/api/p2/report','/api/p2/queue-review?run_id='+f.run.run_id]).flat())
  }
})
test('事件定位禁止重复点击和关闭后追加打开',async()=>{
  const f=fixture(),s=stub(f)
  await s.open()
  const play=s.all('queueKey').find(e=>e.dataset.queueKey==='回显')
  await Promise.all([play.onclick(),play.onclick()])
  await play.onclick()
  assert.deepEqual(s.plays,[42050]);assert.equal(s.requests.length,4)
})
test('无原件、重复报告、读取中关闭或二次变更均不放行',async()=>{
  for(const change of [
    (r,n)=>{if(n===1)r.runs.push(r.runs[0])},
    (r,n)=>{if(n===2)r.window=null},
    (r,n)=>{if(n===2)r.audit.issues=['残缺']},
    (r,n)=>{if(n===4)r.proof.presentation=hash('e')},
    (r,n)=>{if(n===4)r.samples[40][29]=.7},
    (r,n)=>{if(n===4)throw Error('原件不可读')}
  ]){
    const s=stub(fixture(),change),{root,message}=await s.open()
    const old=s.all('queuePlay')[0]
    if(old){await old.onclick();await old.onclick()}
    assert.ok(root.open)
    assert.equal(root.dataset.queueVerified,undefined)
    assert.equal(s.all('queuePlay').length,0)
    assert.match(message.textContent,/未开放/);assert.deepEqual(s.plays,[])
  }
  const s=stub(fixture()),{root}=await s.open()
  const pending=s.all('queuePlay')[0].onclick()
  root.close()
  await pending
  assert.deepEqual(s.plays,[])
})

test('放行时已在运动，禁止补填零毫秒起步或回填停止证据',async()=>{
  const f=fixture(),{d,w,at}=f,p=w.permit,t=w.clear_ms
  const before=at(t-50),now=at(t)
  before[5]=before[29]=.1;before[6]=.1;before[7]=0;before[14]=false;before[28]='monitor'
  now[1]=.01;now[9]=.1;now[10]=0;now[11]=.0005;now[13]=false
  for(let ms=t;ms<=d.last_ms;ms+=50){
    const r=at(ms)
    r[2]-=.0005;r[3]+=.0005;r[30]+=.0005
  }
  w.rule_wait_frames--;w.hold_frames--;w.tracker_frames++;d.audit.tracking_frames++
  Object.assign(w,{stationary_at_clear:false,post_zero_travel_m:.0005,ego_start_ms:null,
    ego_displaced_ms:null,delay_ms:null,wait_ms:null})
  p.before_release.trajectory='follow'
  Object.assign(p,{release_x_m:now[3],max_unreleased_x_m:now[3],already_moving_at_release:true,
    actual_start_ms:null,start_delay_ms:null})
  delete p.speed_samples.actual_start_ms
  for(const sample of Object.values(p.speed_samples)){
    const a=at(sample.ms)
    sample.ego_x_m=a[3];sample.ego_mps=a[1]
  }
  f.item.obligations.events.timed_follow=structuredClone(w)
  assert.equal(inspect(f),d)
  const s=stub(f)
  await s.open()
  assert.ok(!s.all('queueKey').some(b=>['许可后起步','主车起步'].includes(b.dataset.queueKey)))
  assert.ok(s.find(e=>e.textContent.includes('放行时在动')))
  both(f,x=>x.permit.start_delay_ms=0)
  assert.throws(()=>inspect(f))
})

test('已在减速且新减速起点缺证，保留原判与降速指令，不提供虚构时刻',async()=>{
  for(const traffic of [true,false]){
    const f=fixture(traffic)
    f.d.verdict=f.item.verdict='工程实录 · 缺证'
    f.d.reason=f.item.reason='未证实新的实测减速起点，保留已有制动状态'
    both(f,w=>Object.assign(w,{measured_brake_ms:null,preexisting_deceleration:true}))
    const s=stub(f)
    await s.open()
    assert.equal(s.find(e=>e.tag==='strong').textContent,f.d.verdict)
    assert.ok(s.find(e=>e.textContent.includes('主车已在减速')&&e.textContent.includes('加速度再次由非负转负')))
    assert.ok(s.find(e=>e.textContent==='新减速起点 · 未证实'))
    assert.ok(!s.all('queueKey').some(b=>b.dataset.queueKey==='新减速起点'))
    assert.equal(Number(s.all('queueKey').find(b=>b.dataset.queueKey==='降速指令').dataset.queueAt),f.w.first_command_ms)
    if(traffic)assert.ok(s.find(e=>e.textContent.includes('放行前，主车后轴的最大 X 坐标为 ')))
  }
})
