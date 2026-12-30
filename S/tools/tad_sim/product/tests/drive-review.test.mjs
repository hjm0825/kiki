// Isolated contract and rejection tests. All rows below are synthetic.
// No recording, transport, simulator, archive or network is opened.
import test from 'node:test'
import assert from 'node:assert/strict'
import {existsSync,readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const local=new URL('./drive-review.js',import.meta.url)
const script=readFileSync(existsSync(local)?local:new URL('../desktop/drive-review.js',import.meta.url),'utf8')
const window={t100P2:{checkRun:()=>null}}
runInNewContext(script,{window})
const {verify,link}=window.t100DriveReview
const hash=n=>String(n).repeat(64)
const receiptNames=['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json',
  'manifest.json','sdk-members.json','route.json','sdk-execution.json']
  const names=['lead_mps','ego_mps','side_mps','clearance_m','swept_m','ego_x_m','lead_x_m','side_x_m',
    'target_mps','requested_throttle','requested_brake','applied_source_ms','applied_throttle',
    'applied_brake','travel_m','accepted','c1_stopped','holding','left','right','overtake',
    'contact','offer','receipt','mapped','cause','intent','progress','lp_first_mps','station_m',
    'block','selected_left','observed_side','side_gap_m','side_slot_m','section_blocked',
    'acceleration','lead_gap_m','elapsed_ms','ld_visit','lp_target']

function fixture(){
  const run={drive_review:true,run_id:'f'.repeat(32),ego:'Ego_001',status:'complete',engineering:true,
    first_ms:0,last_ms:50}
  const id={slot:2266,repeat:1,case_id:'S04-e0c98210dd725ba3',
    condition_hash:'a1c58e8628ba057bf377604ad9e2f67e9783da4521ae04b72a45b6c31b313c71'}
  const meta={...id,ego:run.ego,acceptance:false,complete:true,version:'P2.0.0',controller_version:'C1.0.0',
    variant:'S04',layer:'核心',build:hash(2)}
  const proof={campaign:'p2-product-probe-unit',freeze:hash(1),dispatch:hash(3),permit:hash(4),case:hash(5),
    presentation:hash(6),reviewer:hash(7),route:hash(8),report:hash(9),actors:hash('a'),contact:hash('b'),
    geometry:hash('c'),projection:hash('d'),archive:Object.fromEntries(receiptNames.map(k=>[k,hash('e')]))}
  const review={mode:'engineering-only',case_sha256:proof.case,freeze_sha256:proof.freeze,
    sources:{'drive_window.py':proof.reviewer,'drive_report.py':proof.report,'queue_actors.py':proof.actors,
      'drive_evidence.py':proof.contact,'drive_clearance.py':proof.geometry,'drive_projection.py':proof.projection,
      'follow_route.py':proof.route}}
  const finding={...id,run_id:run.run_id,complete:true,passed:false,verdict:'工程实录 · 缺证',reason:'缺少观察窗',at_ms:50}
  const item={...finding,recomputed:true,evidence:{archive:{...proof.archive},review},obligations:{events:{}}}
  const row={lead_mps:1,ego_mps:0,lead_x_m:168,ego_x_m:160,clearance_m:5,swept_m:4.9,lead_gap_m:5,contact:true}
  const sample=names.map(k=>row[k]??null)
  const d={...finding,scope:'engineering_drive_only',acceptance:false,clause:'Q22.14',
    reviewed:false,ego:run.ego,step_ms:50,expected_ms:90000,last_ms:50,names:[...names],samples:[sample,[...sample]],
    window:null,stationary:null,build:meta.build,outcome:{status:'failed'},proof,audit:{checked_frames:2}}
  return {run,item,d,meta}
}
const inspect=f=>verify(f.d,f.run,f.item,f.meta)
test('a closed short recording can display observed samples without window credit',()=>{
  const f=fixture()
  assert.equal(inspect(f),f.d)
  for(const change of [
    f=>f.d.reviewed=true,f=>f.d.window={kind:'drive'},f=>f.d.stationary={zero_ms:0},
    f=>f.item.evidence.review.sources['drive_evidence.py']=hash(9),f=>f.item.evidence.archive['history.db']=hash(9),
    f=>f.run.drive_review=false,f=>f.d.acceptance=true,f=>f.item.passed=true,f=>f.d.run_id='a'.repeat(32),
    f=>f.d.slot=2269,f=>f.d.repeat=3,f=>f.d.reason='换判',f=>f.d.at_ms=0,f=>f.meta.build=hash('a'),
    f=>f.d.samples.pop(),f=>f.d.names.reverse(),f=>f.d.samples[0][0]=Infinity,
    f=>f.d.samples[0][2]=0,f=>f.d.samples[0][21]=1,f=>f.d.samples[1].pop()
  ]){
    const bad=fixture()
    change(bad)
    assert.throws(()=>inspect(bad))
  }
})
function gui(change){
  const f=fixture(),calls=[],played=[],state={}
  let listener
  const root={dataset:{},open:true,close(){root.open=false},removeAttribute(){delete this.dataset.driveVerified}}
  const msg={}
  const tools={M:{info:()=>f.meta},dialog:()=>({root,main:{replaceChildren(){}},message:msg}),button:(p,s,fn)=>{
      listener=fn;return {dataset:{}}},create(){return {}},
    async request(path){
      calls.push(path)
      const data=structuredClone(path.endsWith('/report')?{engineering:true,runs:[f.item]}:f.d)
      if(change)change(data,calls.length)
      return data
    }}
  window.t100DriveRender={render:(t,r,m,data,jump)=>{state.jump=jump}}
  link(tools,{},f.run,async ms=>played.push(ms))
  return {f,calls,played,state,root,msg,listener}
}
test('seeking must recheck the same archive, and only one seek is accepted',async()=>{
  const ctl=gui()
  await ctl.listener()
  assert.equal(ctl.root.dataset.driveVerified,ctl.f.run.run_id)
  await Promise.all([ctl.state.jump(50),ctl.state.jump(0)])
  assert.deepEqual(ctl.played,[50])
  assert.deepEqual(ctl.calls,Array(2).fill(['/api/p2/report','/api/p2/drive-review?run_id='+ctl.f.run.run_id]).flat())
})
test('duplicate rows, tampering, missing evidence or closing the dialog cannot seek',async()=>{
  for(const mutation of [
    (v,i)=>{if(i===1)v.runs.push(v.runs[0])},(v,i)=>{if(i===2)v.audit.checked_frames=0},
    (v,i)=>{if(i===4)v.samples[0][1]=.5},(v,i)=>{if(i===4)v.proof.presentation=hash('e')},
    (v,i)=>{if(i===4)throw Error('closed')}
  ]){
    const ctl=gui(mutation)
    await ctl.listener()
    if(ctl.state.jump)await ctl.state.jump(50)
    assert.deepEqual(ctl.played,[])
    assert.equal(ctl.root.dataset.driveVerified,undefined)
    assert.match(ctl.msg.textContent,/未开放/)
  }
  const ctl=gui()
  await ctl.listener()
  const pending=ctl.state.jump(50)
  ctl.root.close()
  await pending
  assert.deepEqual(ctl.played,[])
})
