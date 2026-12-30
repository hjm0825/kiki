import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const ctx={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/storage-timeline.js',import.meta.url),'utf8'),ctx)
const {verify,show}=ctx.window.t100StorageTimeline
const hash='a'.repeat(64),id='1'.repeat(32)

function make(){
  const meta={case_id:'one',slot:1,repeat:1,run_id:id,frames:3}
  const archive=Object.fromEntries(['sdk.blocks','manifest.json','audit.json','sdk-execution.json','history.db',
                                    'diagnostics.blocks','sdk-members.json'].map(k=>[k,hash]))
  const sha256={...archive,'freeze.json':hash,'control-deadlines.json':hash,'planning-deadlines.json':hash,
    'dispatch-deadlines.json':hash,'planning-archive-writes.json':hash}
  const queue={version:'ordered-full-v1',received:3,committed:3,max_enqueue_us:2000,drain_us:1,peak_items:2,peak_bytes:64}
  const first={ms:50,reason:'c1_lease_expired_or_withheld',lease_gap_s:2.2}
  const tracker_readback={frames:3,accepted_frames:2,planner_pid:55,first_rejected:{...first}}
  const samples=[0,50,100].map(ms=>({ms,planner_pid:55,stopped:ms===100,lease_enabled:ms===0,lease_closed:ms===100,
    tracker_executed:ms===0,lease_received:true,reason:ms===50?first.reason:'protective',
    lease_gap_s:ms===0?null:ms===50?2.2:0.05,accepted:ms!==50,authority_phase:ms===100?'fault':'running'}))
  const storage={scope:'engineering_storage_only',acceptance:false,run_id:id,campaign:'probe',frames:3,
    sha256,sdk_blocks_sha256:hash,outcome:{collision:false},
    counts:{...meta,cid:hash,planning:{time_out:1,step_count:3},control:{time_out:0,step_count:3}},
    sdk_queue:{...queue,peak_bytes:140000000,received:4,committed:4,max_items:512,max_bytes:268435456,live_frames:3,blocked:1,blocked_us:1500},
    diagnostics_queue:{...queue,max_items:2048,max_bytes:33554432,blocked:0,blocked_us:0},
    clocks:{expirations_ms:{planning:[0],control:[]},native_max_ms:{planning:51,control:1},
      inner_ns:50000000,outer_ns:60000000000,margin_ns:2000000},
    waits:{append_count:1,append_wait_us:1500,between_count:0,between_wait_us:0,between:[],proven_crossings_ms:[0],
      max_append_ns:2000000,spans:[{ms:0,count:1,wait_us:1500,append_ns:2000000,deadline_offset_ns:1000000,
        planning_expired:true,append_straddles:true,wait_proven:true}]},
    control:{samples,full_readback:true,first_rejected:first,rejected_frames:1,sampled_ms:[0,50,100]}}
  const firstPoint={ms:0,block:2,returned_frames:1,indexed_before:0,pending_frames_min:1}
  storage.backlog={scope:'queue_lower_bounds',version:1,count_only:false,sampled_diagnostics:3,
    untimed_blocks:1,crossings:[],peak:{...firstPoint},checkpoints:[firstPoint,
    {ms:100,block:7,returned_frames:3,indexed_before:3,pending_frames_min:0}]}
  return {...meta,condition_hash:hash,last_ms:100,acceptance:false,proof:{campaign:'probe',freeze:hash,archive,tracker_readback,storage}}
}
test('an isolated expiry, following refusal and protective stop stay distinct',()=>{
  const data=make()
  assert.equal(verify(data),data.proof.storage)
})
test('cross-run, missing readback and invalid cumulative or local clocks fail closed',()=>{
  for(const change of [
    s=>s.acceptance=true,s=>s.run_id='2'.repeat(32),s=>s.counts.cid='f'.repeat(64),
    s=>s.sha256['history.db']='f'.repeat(64),s=>s.outcome.collision=0,s=>s.sdk_queue.peak_items=513,
    s=>s.sdk_queue.committed--,s=>s.clocks.inner_ns++,s=>s.counts.control.time_out++,
    s=>s.waits.append_wait_us--,s=>s.waits.between_count++,s=>s.waits.spans[0].wait_proven=false,
    s=>s.waits.spans[0].deadline_offset_ns=1500000,s=>s.waits.proven_crossings_ms=[50],
    s=>s.clocks.expirations_ms.planning=[50],s=>s.control.first_rejected.lease_gap_s=2,
    s=>s.control.samples[1].lease_enabled=0,s=>s.control.samples[1].tracker_executed=true,
    s=>s.control.samples[1].accepted=true,s=>s.control.samples[2].ms=50,s=>s.control.samples.pop(),
    s=>s.control.full_readback=false,s=>s.control.rejected_frames=null]){
    const data=make()
    change(data.proof.storage)
    assert.throws(()=>verify(data),undefined,String(change))
  }
})
test('missing timing evidence keeps other evidence available and never builds links',()=>{
  const data=make()
  data.proof.storage={scope:'engineering_storage_only',unavailable:'无入队计时'}
  const nodes=[]
  const create=(_,tag,text)=>{const el={tag,textContent:text};nodes.push(el);return el}
  show({main:{},create,data,button(){assert.fail()}})
  assert.match(nodes[1].textContent,/缺证/)
  assert.equal(nodes[2].textContent,'无入队计时')
  assert.equal(data.proof.tracker_readback.accepted_frames,2)
})

function countLimited(){
  const data=make()
  const s=data.proof.storage
  Object.assign(s.sdk_queue,{received:514,committed:514,peak_items:512,peak_bytes:134217728})
  s.clocks.expirations_ms.planning=[100]
  s.waits.spans[0].ms=100
  s.waits.proven_crossings_ms=[100]
  s.backlog.count_only=true
  s.backlog.checkpoints[0].block=s.backlog.peak.block=4
  s.backlog.checkpoints[1].block=517
  s.backlog.crossings=[{ms:100,kind:'event',head_ms:0,block:2,successor_block:3,sdk_ordinal:514,head_ordinal:2,
    head_frame_after_ns:'112341234123412343',append_before_ns:'112341234149012342',elapsed_min_ns:25599999,
    received_before:2,indexed_before_successor:0,diagnostics_pending_min:1}]
  return data
}

test('verified bounds use full precision, including event heads and integer clock strings',()=>{
  const data=countLimited()
  assert.equal(verify(data).backlog.crossings[0].elapsed_min_ns,25599999)
  for(const change of [
    b=>b.peak.pending_frames_min=0,b=>b.checkpoints.pop(),b=>b.checkpoints[0].indexed_before++,
    b=>b.count_only=false,b=>b.untimed_blocks++,b=>b.crossings.pop(),b=>b.crossings[0].block=3,
    b=>b.crossings[0].kind='other',b=>b.crossings[0].sdk_ordinal--,b=>b.crossings[0].head_ms=50,
    b=>b.crossings[0].head_frame_after_ns='112341234123412342',b=>b.crossings[0].append_before_ns='1e12',
    b=>b.crossings[0].elapsed_min_ns++,b=>b.crossings[0].diagnostics_pending_min++,
    b=>b.crossings[0].received_before=4,b=>b.sampled_diagnostics--]){
    const bad=countLimited()
    change(bad.proof.storage.backlog)
    assert.throws(()=>verify(bad),undefined,String(change))
  }
})

function render(data){
  const nodes=[],targets=[]
  const create=(_,tag,textContent)=>{const el={tag,textContent,dataset:{}};nodes.push(el);return el}
  const button=(el,label,fn)=>Object.assign(create(el,'button',label),{fn})
  const M={time:ms=>(ms/1000).toFixed(3)+' s'}
  show({main:{},create,button,details:create,M,data},ms=>targets.push(ms))
  return {nodes,targets}
}

test('byte pressure keeps crossing count but cannot identify the head',()=>{
  const {nodes}=render(make())
  assert.ok(nodes.some(x=>x.dataset.storageCrossings==='1'))
  assert.ok(nodes.some(x=>x.textContent?.includes('无法排除字节容量')))
  assert.ok(nodes.every(x=>x.dataset.headAt===undefined))
})

test('backlog clicks retain the original timestamps and age is never rounded up',()=>{
  const {nodes,targets}=render(countLimited())
  const head=nodes.find(x=>x.dataset.headAt==='0')
  const peak=nodes.find(x=>x.dataset.backlogAt==='0')
  assert.ok(nodes.some(x=>x.textContent==='0.025 s'))
  assert.ok(nodes.some(x=>x.textContent==='事件 #2'))
  assert.equal(peak.className,'p2-backlog-peak')
  head.fn()
  peak.fn()
  nodes.find(x=>x.dataset.backlogAt==='100').fn()
  assert.deepEqual(targets,[0,0,100])
})

function withLease(base=0){
  const data=make(),s=data.proof.storage,{control:c,waits:w}=s
  const ns=n=>String(BigInt(base)*1000000000n+BigInt(n))
  data.members={control:{token:id,pid:12},planning:{token:id,pid:11}}
  const service='/p2/simulation/v3/run_'+id+'/control'
  data.proof.service={token:id,wire_version:3,ready:true,domain:156,path:service,pid:11}
  Object.assign(data.proof.tracker_readback,{controller_pid:12,tracker_frames:1})
  const clock=s.clocks.source={kind:'CLOCK_MONOTONIC',resolution_ns:1,offset_ns:0,namespace:'time:[9]'}
  s.clocks.native_max_ms.planning=630
  Object.assign(s.sdk_queue,{blocked_us:590000,max_enqueue_us:600000})
  Object.assign(w,{append_wait_us:590000,max_append_ns:598000000})
  Object.assign(w.spans[0],{wait_us:590000,append_ns:598000000,deadline_offset_ns:38000000})
  c.first_rejected.lease_gap_s=data.proof.tracker_readback.first_rejected.lease_gap_s=.625
  const receipts=c.samples.slice(0,2).map((p,i)=>{
    Object.assign(p,{lease_receive_s:base+(i?1.625:1),lease_gap_s:i ? .625 : null,lease_reason:'accepted',stationary_ms:0})
    return {...p,grant:2,move:true,seq:i+1,arm_ns:ns(i?1615000000:990000000),arm_done_ns:ns(i?1616000000:991000000),
      wall_ns:ns(i?1626000000:1001000000),read_before_ns:ns(i?1628000000:1610000000)}
  })
  const row={ms:0,before_ns:ns(1002000000),after_ns:ns(1600000000),wait_us:590000,
    boundary:'crossed',remainder_upper_ns:base?35000008:35000002}
  c.leases={scope:'c1_adjacent_receipts',run_id:id,service,controller_pid:12,clock:{...clock},
    boundary_ns:500000000,rows:[row],receipts}
  return data
}

test('adjacent receipts round remaining time upwards and open both actual ticks',()=>{
  for(const base of [0,2**24]){
    const data=withLease(base)
    assert.equal(verify(data).control.leases.rows[0].boundary,'crossed')
    const {nodes,targets}=render(data)
    for(const value of ['35.001','已收 / 未使能 / 未关闭','拒绝 / 未执行','已跨过','已使能'])
      assert.ok(nodes.some(x=>x.textContent===value),value)
    assert.ok(nodes.some(x=>x.dataset.leaseCount==='1'))
    nodes.find(x=>x.dataset.leaseStartAt==='0').fn()
    nodes.find(x=>x.dataset.leaseNextAt==='50').fn()
    assert.deepEqual(targets,[0,50])
  }
})

test('a 500 ms boundary is independent of a proven 50 ms timeout crossing',()=>{
  for(const wait of [498000,498001]){
    const data=withLease(),s=data.proof.storage,w=s.waits,row=s.control.leases.rows[0]
    s.sdk_queue.blocked_us=w.append_wait_us=w.spans[0].wait_us=row.wait_us=wait
    w.spans[0].wait_proven=false
    w.proven_crossings_ms=[]
    row.boundary=wait===498000?'uncertain':'crossed'
    row.remainder_upper_ns=625000002-wait*1000
    assert.equal(verify(data).control.leases.rows[0].boundary,row.boundary)
    row.boundary=wait===498000?'crossed':'uncertain'
    assert.throws(()=>verify(data))
  }
})

test('a closed lease and accepted nontracking command are distinct from renewal refusal',()=>{
  const data=withLease(),s=data.proof.storage,c=s.control
  Object.assign(data.proof.tracker_readback,{first_rejected:null,accepted_frames:3,tracker_frames:0})
  Object.assign(c,{first_rejected:null,rejected_frames:0})
  for(const p of [...c.leases.receipts,...c.samples.slice(0,2)]){
    Object.assign(p,{lease_closed:true,lease_enabled:false,accepted:true,tracker_executed:false,
      authority_phase:'fault',reason:'protective'})
  }
  for(const p of c.leases.receipts)p.move=false
  const {nodes}=render(data)
  for(const value of ['已关闭','已收 / 未使能 / 已关闭','接受 / 未执行','已跨过'])
    assert.ok(nodes.some(x=>x.textContent===value),value)
  assert.ok(!nodes.some(x=>x.textContent==='拒绝 / 未执行'))
})

test('no matching wait or no evidence leaves no adjacent-pair links',()=>{
  for(const missing of [true,false]){
    const data=withLease(),s=data.proof.storage,l=s.control.leases
    if(missing)s.control.leases={scope:l.scope,unavailable:'未能核对'}
    else{
      l.rows=[]
      l.receipts=[]
      Object.assign(s.sdk_queue,{blocked:0,blocked_us:0})
      Object.assign(s.waits,{append_count:0,append_wait_us:0,proven_crossings_ms:[]})
      Object.assign(s.waits.spans[0],{count:0,wait_us:0,wait_proven:false})
    }
    const {nodes}=render(data)
    assert.ok(nodes.some(x=>x.textContent?.includes(missing?'未能核对':'无相邻等待区间')))
    assert.ok(nodes.some(x=>x.dataset.storageAt==='50'))
    assert.ok(nodes.every(x=>x.dataset.leaseStartAt===undefined&&x.dataset.leaseNextAt===undefined))
  }
})

test('mismatched receipt, source, first rejection, duration and nanosecond edits fail closed',()=>{
  for(const change of [
    l=>l.run_id='0'.repeat(32), l=>l.clock.namespace='time:[10]', l=>l.service+='x',
    l=>l.controller_pid++, l=>l.boundary_ns++, l=>l.rows.push(l.rows[0]), l=>l.receipts.reverse(),
    l=>l.rows[0].remainder_upper_ns--, l=>l.rows[0].before_ns='1.002e9', l=>l.rows[0].wait_us--,
    l=>l.rows[0].after_ns=String(BigInt(l.rows[0].after_ns)+1n), l=>l.rows[0].boundary='outside',
    l=>l.receipts[0].wall_ns='1000000000', l=>l.receipts[1].seq++, l=>l.receipts[1].move=false,
    l=>l.receipts[1].grant++, l=>l.receipts[1].accepted=true, l=>l.receipts[1].lease_received=false,
    l=>l.receipts[1].lease_closed=true, l=>l.receipts[1].tracker_executed=true,
    (l,d)=>d.proof.tracker_readback.tracker_frames=0, (l,d)=>d.members.control.token='other',
    (l,d)=>d.proof.service.domain=157, (l,d)=>delete d.proof.storage.control.leases,
    (l,d)=>l.receipts[1].lease_receive_s=d.proof.storage.control.samples[1].lease_receive_s=1.62501,
    (l,d)=>l.receipts[1].lease_enabled=d.proof.storage.control.samples[1].lease_enabled=true]){
    const data=withLease(2**24)
    change(data.proof.storage.control.leases,data)
    assert.throws(()=>verify(data),undefined,String(change))
  }
})

test('a last-frame wait has a start link only and no remainder or successor claim',()=>{
  const data=withLease(),s=data.proof.storage,l=s.control.leases
  const p=s.control.samples.at(-1)
  Object.assign(p,{lease_receive_s:1.75,lease_gap_s:.125,lease_reason:'accepted',stationary_ms:50})
  l.receipts=[{...p,grant:3,move:false,seq:3,arm_ns:'1740000000',arm_done_ns:'1741000000',
               wall_ns:'1751000000',read_before_ns:'2360000000'}]
  s.clocks.expirations_ms.planning=[100]
  s.waits.proven_crossings_ms=[100]
  s.waits.spans[0].ms=100
  Object.assign(l.rows[0],{ms:100,before_ns:'1752000000',after_ns:'2350000000',
    boundary:'last',remainder_upper_ns:null})
  const {nodes,targets}=render(data)
  assert.ok(nodes.some(x=>x.textContent==='缺后拍'))
  assert.ok(nodes.every(x=>x.dataset.leaseNextAt===undefined))
  nodes.find(x=>x.dataset.leaseStartAt==='100').fn()
  assert.deepEqual(targets,[100])
  l.rows[0].remainder_upper_ns=0
  assert.throws(()=>verify(data))
  Object.assign(l.rows[0],{boundary:'crossed',remainder_upper_ns:null})
  assert.throws(()=>verify(data))
})
