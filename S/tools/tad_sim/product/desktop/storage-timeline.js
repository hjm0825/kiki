'use strict'

// Read-only, bound to a single, verified engineering recording. This is never a verdict.
window.t100StorageTimeline=(()=>{
  const number=v=>Number.isSafeInteger(v)&&v>=0
  const digest=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)
  function require(ok){if(!ok)throw Error('归档原件、时限或回执相互矛盾')}
  function verifyBacklog(t,tick,same){
    const {backlog:b,sdk_queue:q,diagnostics_queue:z,frames:n,waits:w}=t
    require(b?.version===1&&b.scope==='queue_lower_bounds'&&b.sampled_diagnostics===n&&
      number(b.untimed_blocks)&&b.untimed_blocks>=1&&b.untimed_blocks+n===z.committed+1&&
      b.count_only===(2*q.peak_bytes<=q.max_bytes))
    const maxBlock=q.committed+z.committed+1
    const required=b.count_only?q.max_items:1
    require(!q.blocked||!b.count_only||q.peak_items===q.max_items)
    require(w.spans.every(x=>!x.count||x.ms/50+q.received-n>=required)&&
      w.between.every(x=>x.before_frame_ms/50+q.received-n>=required+x.count))
    require(same(b.crossings.map(x=>x.ms),b.count_only?w.proven_crossings_ms:[]))
    const stamp=v=>typeof v==='string'&&/^[1-9][0-9]{0,18}$/.test(v)
    for(const [i,x] of b.crossings.entries()){
      const prior=b.crossings[i-1]
      require(tick(x.head_ms)&&x.head_ms<=x.ms&&['frame','event'].includes(x.kind)&&
        [x.block,x.successor_block,x.sdk_ordinal,x.head_ordinal,x.elapsed_min_ns,x.received_before,
         x.indexed_before_successor,x.diagnostics_pending_min].every(number)&&
        x.block>=x.head_ordinal&&x.block<x.successor_block&&x.successor_block<=maxBlock&&
        x.sdk_ordinal<=q.received&&x.sdk_ordinal>=x.ms/50+1&&x.sdk_ordinal<=x.ms/50+1+q.received-n&&
        x.head_ordinal>=x.head_ms/50+1&&x.head_ordinal<=x.head_ms/50+1+q.received-n&&
        q.peak_items===q.max_items&&x.sdk_ordinal-x.head_ordinal===q.max_items&&
        (!i||(prior.block<x.block&&prior.head_ordinal<x.head_ordinal&&prior.head_ms<=x.head_ms))&&
        x.received_before<=x.ms/50&&x.indexed_before_successor<=n&&
        x.diagnostics_pending_min===Math.max(0,x.received_before-1-x.indexed_before_successor)&&
        x.diagnostics_pending_min<=z.peak_items&&stamp(x.head_frame_after_ns)&&stamp(x.append_before_ns))
      const delta=BigInt(x.append_before_ns)-BigInt(x.head_frame_after_ns)
      require((x.head_ms===x.ms?delta<0n:delta>0n)&&BigInt(x.elapsed_min_ns)===(delta>0n?delta:0n))
    }
    const points=new Set([0,(n-1)*50,b.peak.ms])
    for(let ms=15000;ms<n*50;ms+=15000)points.add(ms)
    require(same(b.checkpoints.map(x=>x.ms),[...points].sort((a,b)=>a-b)))
    let peak=null
    for(const [i,x] of b.checkpoints.entries()){
      const prior=b.checkpoints[i-1]
      require(tick(x.ms)&&[x.block,x.returned_frames,x.indexed_before,x.pending_frames_min].every(number)&&
        x.block>0&&x.block<=maxBlock&&x.returned_frames>=x.ms/50+1&&x.returned_frames<=n&&
        x.indexed_before<=n&&x.block>=x.indexed_before+x.ms/50+1&&
        (!i||(x.block>prior.block&&x.returned_frames>=prior.returned_frames&&x.indexed_before>=prior.indexed_before))&&
        x.pending_frames_min===Math.max(0,x.returned_frames-x.indexed_before)&&x.pending_frames_min<=q.peak_items)
      if(!peak||x.pending_frames_min>peak.pending_frames_min)peak=x
    }
    require(peak&&['ms','block','returned_frames','indexed_before','pending_frames_min'].every(k=>peak[k]===b.peak[k]))
    // Check the frame and timed diagnostic counts on both sides of any
    // shared commit-order witness. An SDK head and its successor cannot
    // occupy a diagnostic block.
    for(const x of b.crossings)for(const sample of b.checkpoints){
      require(x.block!==sample.block&&x.successor_block!==sample.block)
      const priorFrames=x.head_ms/50
      require(x.block<sample.block?
        priorFrames+Number(x.kind==='frame')<=sample.indexed_before:priorFrames>=sample.indexed_before)
      require(x.successor_block<sample.block?
        x.indexed_before_successor<=sample.ms/50:x.indexed_before_successor>sample.ms/50)
    }
  }
  // Recover the exact IEEE-754 neighbours of a positive recorded clock, then
  // round outwards in integer nanoseconds. Never subtract absolute JS Numbers.
  function enclosure(seconds){
    require(Number.isFinite(seconds)&&seconds>0&&seconds<2**63/1e9)
    const memory=new DataView(new ArrayBuffer(8))
    memory.setFloat64(0,seconds)
    const bits=memory.getBigUint64(0)
    function endpoint(x,up){
      const exp=Number(x>>52n),den=1n<<BigInt(1075-Math.max(1,exp))
      const mantissa=(x&((1n<<52n)-1n))+(exp?1n<<52n:0n)
      return (mantissa*1000000000n+(up?den-1n:0n))/den
    }
    return [endpoint(bits-1n,false),endpoint(bits+1n,true)]
  }
  function verifyLeases(data,t,same){
    const {leases:l,samples}=t.control
    if(l===undefined){
      require(t.clocks.source===undefined) // Older responses have no renewal claim.
      return
    }
    require(l?.scope==='c1_adjacent_receipts')
    if('unavailable' in l){
      require(typeof l.unavailable==='string'&&l.unavailable.trim()&&Object.keys(l).length===2)
      return
    }
    const {tracker_readback:r,service}=data.proof,c=t.clocks.source
    require(l.run_id===data.run_id&&l.boundary_ns===500000000&&
      number(l.controller_pid)&&l.controller_pid>1&&l.controller_pid===r.controller_pid&&
      l.controller_pid===data.members.control.pid&&service.path===l.service&&service.token===data.run_id&&
      service.ready===true&&service.domain===156&&service.wire_version===3&&
      /^\/p2\/simulation\/v3\/run_[a-f0-9]{32}\/control$/.test(l.service)&&
      number(service.pid)&&service.pid>1&&service.pid===data.members.planning.pid&&
      number(r.planner_pid)&&r.planner_pid>1&&new Set([r.planner_pid,l.controller_pid,service.pid]).size===3&&
      data.members.control.token===data.run_id&&data.members.planning.token===data.run_id&&
      typeof c.namespace==='string'&&
      c.kind==='CLOCK_MONOTONIC'&&c.offset_ns===0&&c.resolution_ns===1&&/^time:\[[1-9]\d*\]$/.test(c.namespace)&&
      ['kind','offset_ns','resolution_ns','namespace'].every(k=>c[k]===l.clock[k]))
    const ns=v=>{
      require(typeof v==='string'&&/^[1-9]\d{0,18}$/.test(v)&&BigInt(v)<2n**63n)
      return BigInt(v)
    }
    const waits=t.waits.spans.filter(x=>x.count===1)
    require(same(l.rows.map(x=>x.ms),waits.map(x=>x.ms)))
    const points=new Set()
    for(const s of waits){
      points.add(s.ms)
      if(s.ms<data.last_ms)points.add(s.ms+50)
    }
    require(same(l.receipts.map(p=>p.ms),[...points]))
    const raw=new Map(samples.map(s=>[s.ms,s]))
    const readings=new Map()
    for(const p of l.receipts){
      const earlier=raw.get(p.ms)
      if(earlier)require(Object.keys(earlier).every(k=>earlier[k]===p[k]))
      const [low,high]=enclosure(p.lease_receive_s)
      require(p.seq===p.ms/50+1&&number(p.grant)&&p.grant>0&&p.planner_pid===r.planner_pid&&
        typeof p.authority_phase==='string'&&p.authority_phase.trim()&&p.move===(p.authority_phase==='running')&&
        typeof p.reason==='string'&&p.reason.trim()&&p.lease_received===true&&p.lease_reason==='accepted'&&
        number(p.stationary_ms)&&
        [p.accepted,p.lease_enabled,p.lease_closed,p.tracker_executed,p.stopped].every(v=>typeof v==='boolean')&&
        (!p.lease_enabled||p.move&&!p.lease_closed)&&(!p.move||!p.accepted||p.lease_enabled)&&
        (!p.tracker_executed||p.accepted&&p.lease_enabled)&&
        (p.ms===0?p.lease_gap_s===null:Number.isFinite(p.lease_gap_s)&&p.lease_gap_s>0)&&
        ns(p.arm_ns)<ns(p.arm_done_ns)&&ns(p.arm_done_ns)<=low&&high<=ns(p.wall_ns)&&
        ns(p.wall_ns)<=ns(p.read_before_ns))
      if(!p.accepted)require(r.first_rejected&&p.ms>=r.first_rejected.ms)
      if(p.reason==='c1_lease_expired_or_withheld')require(p.move&&!p.lease_enabled&&!p.accepted)
      readings.set(p.ms,p)
    }
    const observed=[...new Map([...raw,...readings]).values()]
    const accepted=observed.filter(x=>x.accepted).length
    const executed=observed.filter(x=>x.tracker_executed).length
    require(number(r.tracker_frames)&&r.tracker_frames<=r.accepted_frames&&
      accepted<=r.accepted_frames&&observed.length-accepted<=t.control.rejected_frames&&
      executed<=r.tracker_frames&&observed.length-executed<=t.frames-r.tracker_frames)
    const heads=new Map(t.backlog.crossings.map(x=>[x.ms,x]))
    for(const [i,row] of l.rows.entries()){
      const s=waits[i],p=readings.get(row.ms),next=readings.get(row.ms+50)
      const a=ns(row.before_ns),b=ns(row.after_ns),w=BigInt(s.wait_us)*1000n
      require(row.wait_us===s.wait_us&&ns(p.wall_ns)<=a&&a<b&&b<=ns(p.read_before_ns)&&
        b-a===BigInt(s.append_ns)&&w<=b-a&&ns(p.arm_ns)+50000000n-a===BigInt(s.deadline_offset_ns))
      if(heads.has(row.ms))require(heads.get(row.ms).append_before_ns===row.before_ns)
      if(!next){
        require(row.ms===data.last_ms&&row.boundary==='last'&&row.remainder_upper_ns===null)
        continue
      }
      const [lo,hi]=enclosure(p.lease_receive_s),[nlo,nhi]=enclosure(next.lease_receive_s)
      const left=lo+500000000n,right=hi+500000000n
      require(ns(p.read_before_ns)<ns(next.arm_ns)&&hi<=a&&b<nlo&&
        next.lease_gap_s===next.lease_receive_s-p.lease_receive_s&&
        (next.lease_gap_s<=.5||!next.lease_enabled)&&(!p.lease_closed||next.lease_closed)&&
        next.grant>=p.grant&&(p.move===next.move||next.grant>p.grant)&&
        (!p.move||!next.move||next.grant===p.grant)&&
        number(row.remainder_upper_ns)&&BigInt(row.remainder_upper_ns)===nhi-lo-w)
      const hit=a<left&&right<b&&w>right-a&&w>b-left
      require((!hit||next.lease_gap_s>.5)&&row.boundary===(hit?'crossed':b<left||a>right?'outside':'uncertain'))
    }
  }

  function verify(data){
    const p=data.proof,t=p.storage,r=p.tracker_readback
    if(t?.unavailable)throw Error(String(t.unavailable))
    require(t?.scope==='engineering_storage_only'&&data.acceptance===false&&t.acceptance===false&&
      t.campaign===p.campaign&&t.run_id===data.run_id&&t.frames===data.frames&&number(t.frames)&&
      t.frames>0&&t.frames<=3601&&data.last_ms===(t.frames-1)*50&&typeof t.outcome.collision==='boolean'&&
      digest(t.sdk_blocks_sha256)&&t.sdk_blocks_sha256===p.archive['sdk.blocks']&&
      digest(t.sha256['freeze.json'])&&t.sha256['freeze.json']===p.freeze)
    for(const key of ['manifest.json','audit.json','sdk-execution.json','history.db','diagnostics.blocks','sdk-members.json'])
      require(digest(t.sha256[key])&&t.sha256[key]===p.archive[key])
    for(const file of ['control-deadlines','planning-deadlines','dispatch-deadlines','planning-archive-writes'])
      require(digest(t.sha256[file+'.json']))
    const {sdk_queue:q,diagnostics_queue:z,counts:n,clocks:c,waits:w,control:a}=t
    require(n.run_id===t.run_id&&n.frames===t.frames&&n.slot===data.slot&&n.repeat===data.repeat&&
      n.case_id===data.case_id&&n.cid===data.condition_hash&&c.inner_ns===50000000&&
      c.outer_ns===60000000000&&c.margin_ns===2000000)
    const tick=v=>number(v)&&v%50===0&&v<=data.last_ms
    const sorted=times=>Array.isArray(times)&&times.every((v,i)=>tick(v)&&(!i||times[i-1]<v))
    for(const role of ['planning','control']){
      const times=c.expirations_ms[role]
      require(sorted(times)&&n[role].time_out===times.length&&n[role].step_count===t.frames&&number(c.native_max_ms[role]))
    }
    for(const [s,limit,bytes] of [[q,512,268435456],[z,2048,33554432]]){
      require(s.max_items===limit&&s.max_bytes===bytes&&s.version==='ordered-full-v1'&&
        [s.received,s.peak_items,s.peak_bytes,s.blocked,s.blocked_us,s.drain_us,s.max_enqueue_us].every(number)&&
        s.received===s.committed&&s.received>=t.frames&&s.peak_items>0&&s.peak_items<=Math.min(limit,s.received)&&
        s.peak_bytes>0&&s.peak_bytes<=bytes&&s.blocked<=s.received&&s.blocked_us<=s.max_enqueue_us*s.blocked)
    }
    require(q.live_frames===t.frames&&number(w.max_append_ns))
    const sum=(list,k)=>list.reduce((x,s)=>x+s[k],0)
    for(const [rows,k,at] of [[w.spans,'append','ms'],[w.between,'between','before_frame_ms']]){
      require(sorted(rows.map(x=>x[at]))&&rows.every(s=>number(s.count)&&number(s.wait_us)&&s.wait_us<=s.count*q.max_enqueue_us)
        &&w[k+'_count']===sum(rows,'count')&&w[k+'_wait_us']===sum(rows,'wait_us'))
    }
    require(w.append_count+w.between_count===q.blocked&&w.append_wait_us+w.between_wait_us===q.blocked_us&&
      w.between.every(x=>x.count>0))
    const same=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((v,i)=>v===b[i])
    for(const s of w.spans){
      const d=s.deadline_offset_ns,m=s.append_ns
      const spans=d>0&&d<m
      require(number(m)&&m>0&&m<=w.max_append_ns&&Number.isSafeInteger(d)&&s.count<=1&&1000*s.wait_us<=m&&
        s.append_straddles===spans&&(!spans||s.planning_expired===true)&&
        s.planning_expired===c.expirations_ms.planning.includes(s.ms)&&(s.count||s.planning_expired)&&
        s.wait_proven===(spans&&s.count===1&&1000*s.wait_us>Math.max(d,m-d)))
    }
    require(same(c.expirations_ms.planning,w.spans.filter(s=>s.planning_expired).map(s=>s.ms))&&
      same(w.proven_crossings_ms,w.spans.filter(s=>s.wait_proven).map(s=>s.ms)))
    // This view is available only with the editor's full, per-frame C1 readback.
    require(a.full_readback===true&&r.frames===t.frames&&number(r.accepted_frames)&&number(a.rejected_frames)&&
      a.rejected_frames===r.frames-r.accepted_frames&&sorted(a.sampled_ms)&&same(a.sampled_ms,a.samples.map(s=>s.ms)))
    const expected=new Set([0,Math.min(50,data.last_ms),data.last_ms])
    for(const ms of [r.first_rejected?.ms,...w.proven_crossings_ms.slice(0,8)]){
      if(ms===undefined)continue
      for(const point of [ms-50,ms,ms+50])if(tick(point))expected.add(point)
    }
    require(same(a.sampled_ms,[...expected].sort((x,y)=>x-y)))
    for(const s of a.samples){
      require(s.planner_pid===r.planner_pid&&
        [s.accepted,s.tracker_executed,s.stopped,s.lease_received,s.lease_enabled,s.lease_closed].every(v=>typeof v==='boolean')&&
        !(s.lease_enabled&&s.lease_closed)&&(!s.tracker_executed||s.accepted)&&
        (s.ms===0?s.lease_gap_s===null:Number.isFinite(s.lease_gap_s)&&s.lease_gap_s>0)&&
        typeof s.reason==='string'&&s.reason.trim()&&typeof s.authority_phase==='string'&&s.authority_phase.trim())
    }
    const failures=a.samples.filter(s=>!s.accepted)
    require(failures.length<=a.rejected_frames&&a.samples.length-failures.length<=r.accepted_frames)
    if(!a.rejected_frames)require(r.first_rejected===null&&a.first_rejected===null)
    else for(const key of ['ms','reason','lease_gap_s'])
      require(failures.length&&a.first_rejected[key]===r.first_rejected[key]&&failures[0][key]===r.first_rejected[key])
    verifyBacklog(t,tick,same)
    verifyLeases(data,t,same)
    return t
  }
  function showLeases(area,t,create,button,M,open){
    const panel=create(area,'div',null,'p2-lease-windows')
    const title=create(panel,'strong','SDK 帧内等待与下一拍 C1 回执')
    const l=t.control.leases
    if(!l||l.unavailable){
      create(panel,'p','缺证 · '+(l?.unavailable||'无同源相邻回执'),'p2-help')
      return
    }
    const hits=l.rows.filter(x=>x.boundary==='crossed').length
    title.dataset.leaseCount=String(hits)
    if(!l.rows.length){
      create(panel,'p','未记录到 SDK 帧内入队等待，无相邻等待区间可核对。','p2-help')
      return
    }
    const states=new Map(l.receipts.map(x=>[x.ms,x]))
    const priority=new Set(t.waits.proven_crossings_ms)
    const primary=[],other=[]
    for(const x of l.rows){
      const prev=states.get(x.ms),next=states.get(x.ms+50)
      const focus=priority.has(x.ms)||x.boundary!=='outside'||!next?.accepted||next.lease_gap_s>.5||
        prev.lease_enabled!==next.lease_enabled||prev.lease_closed!==next.lease_closed
      if(focus)primary.push(x)
      else other.push(x)
    }
    const closed=l.rows.filter(x=>x.boundary==='crossed'&&states.get(x.ms).lease_closed).length
    create(panel,'p',l.rows.length+' 次帧内等待中，'+hits+' 次可证跨过上次实收后的 500 ms 边界。'
      +(closed?'其中 '+closed+' 次在追加前租约已经关闭。':''))
    const label={crossed:'已跨过',outside:'未跨过',uncertain:'未证',last:'缺后拍'}
    function table(parent,rows){
      const grid=create(parent,'table',null,'p2-storage-ticks')
      const header=create(grid,'tr')
      for(const cell of ['追加帧','追加前租约','等待下界 · ms','跨 500 ms','其余上界 · ms','下一拍','下一拍租约','控制 / 跟踪'])
        create(header,'th',cell)
      for(const x of rows){
        const tr=create(grid,'tr')
        tr.dataset.leaseRow=String(x.ms)
        const next=states.get(x.ms+50)
        const link=(ms,key)=>{
          const b=button(create(tr,'td'),M.time(ms),()=>open(ms))
          b.dataset[key]=String(ms)
          b.title='定位本次实录 · '+ms+' ms'
        }
        const prev=states.get(x.ms)
        link(x.ms,'leaseStartAt')
        create(tr,'td',prev.lease_closed?'已关闭':prev.lease_enabled?'已使能':'未使能')
        create(tr,'td',(x.wait_us/1000).toFixed(3))
        create(tr,'td',label[x.boundary])
        if(!next){
          for(const cell of ['缺证','无后拍','缺证','缺证'])create(tr,'td',cell)
          continue
        }
        const us=(BigInt(x.remainder_upper_ns)+999n)/1000n
        create(tr,'td',String(us/1000n)+'.'+String(us%1000n).padStart(3,'0'))
        link(next.ms,'leaseNextAt')
        create(tr,'td','已收 / '+(next.lease_enabled?'使能':'未使能')+' / '+(next.lease_closed?'已关闭':'未关闭'))
        create(tr,'td',(next.accepted?'接受':'拒绝')+' / '+(next.tracker_executed?'执行':'未执行'))
        tr.title=prev.authority_phase+' → '+next.authority_phase+' · 授权代次 '+prev.grant+' → '+next.grant+' · '+next.reason
        if(!next.accepted)tr.className='p2-storage-alert'
      }
    }
    if(primary.length)table(panel,primary)
    if(other.length){
      const rest=create(panel,'details')
      create(rest,'summary','查看其余 '+other.length+' 次帧内等待')
      table(rest,other)
    }
    create(panel,'p','按实收时间计算 500 ms 边界。已关闭的租约跨过边界不能算再次失效。'
      +'其余上界按两次实收的墙钟间隔上界减去本次等待下界计算，包含其他等待。'
      +'控制处置取自下一拍回执。不能据此判断拒绝原因、磁盘耗时或扣减计时。','p2-help')
  }

  function show({main,create,button,details,M,data},open){
    const area=create(main,'details',null,'p2-storage')
    const summary=create(area,'summary','归档与控制计时 · 仅工程复核')
    let t
    try{t=verify(data)}
    catch(e){
      summary.textContent+=' · 缺证'
      create(area,'p',data.proof.storage?.unavailable||'原件或回执不完整，无法核对计时。','p2-help')
      return
    }
    const {sdk_queue:s,diagnostics_queue:d,clocks:c,control:a,waits:w}=t
    const crossings=w.proven_crossings_ms.length
    const expired=c.expirations_ms
    summary.textContent+=' · SDK 等待 '+s.blocked+' 次 · 规划到期 '+expired.planning.length+
      ' 拍 · 控制到期 '+expired.control.length+' 拍 · C1 拒绝 '+a.rejected_frames+' 拍'
    area.dataset.storageRun=data.run_id
    const row=(table,tag,values)=>{
      const tr=create(table,'tr')
      for(const text of values)create(tr,tag,text)
      return tr
    }
    const decimal=us=>(us/1000).toFixed(3)
    const queues=create(area,'table')
    row(queues,'th',['队列','峰值 / 上限','已提交 / 已接收','等待次数','等待合计 · ms','收尾 · ms'])
    for(const [key,label,q] of [['sdk','SDK',s],['diagnostics','诊断',d]]){
      const tr=row(queues,'td',[label,q.peak_items+' / '+q.max_items,q.committed+' / '+q.received,
        String(q.blocked),decimal(q.blocked_us),decimal(q.drain_us)])
      tr.dataset.storageQueue=key
    }
    create(area,'p','SDK 帧内等待 '+w.append_count+' 次，合计 '+decimal(w.append_wait_us)+
      ' ms。帧间另有 '+w.between_count+' 次，合计 '+decimal(w.between_wait_us)+' ms。')
    create(area,'p','规划单步最长 '+c.native_max_ms.planning+' ms，控制单步最长 '+c.native_max_ms.control+
      ' ms。可证单次等待跨过规划 50 ms 截止点的有 '+crossings+' 拍。').dataset.storageCrossings=String(crossings)
    create(area,'p','帧间累计值不能定位单次写盘起止。时限与控制回执分别核对，等待时间不予扣除。','p2-help')
    const b=t.backlog
    const backlog=create(area,'div',null,'p2-backlog')
    const headline=create(backlog,'p','诊断接收时的 SDK 待提交帧数下界')
    headline.dataset.storagePeak=String(b.peak.ms)
    const marks=create(backlog,'div',null,'p2-backlog-marks')
    for(const x of b.checkpoints){
      const mark=button(marks,M.time(x.ms)+' · ≥ '+x.pending_frames_min+' 帧',()=>open(x.ms))
      mark.dataset.backlogAt=String(x.ms)
      if(x.ms===b.peak.ms)mark.className='p2-backlog-peak'
      mark.title='定位实录 · 已返回 '+x.returned_frames+' 帧，诊断块 #'+x.block+' 前已索引 '+x.indexed_before+' 帧'
    }
    create(backlog,'p','每 15 秒列一处，另列末帧及下界最高点。0 表示无法证明有积压。','p2-help')
    if(b.crossings.length){
      const table=create(backlog,'table')
      row(table,'th',['跨限时刻','SDK 队头','条目','等待开始时已滞留至少','诊断待提交至少'])
      for(const x of b.crossings){
        const tr=create(table,'tr')
        tr.dataset.storageHead=String(x.ms)
        create(tr,'td',M.time(x.ms))
        const jump=button(create(tr,'td'),M.time(x.head_ms),()=>open(x.head_ms))
        jump.dataset.headAt=String(x.head_ms)
        jump.title='定位队头对应的原始帧 · 块 #'+x.block+' → #'+x.successor_block
        create(tr,'td',(x.kind==='event'?'事件':'帧')+' #'+x.block)
        create(tr,'td',(Math.floor(x.elapsed_min_ns/1000000)/1000).toFixed(3)+' s')
        create(tr,'td',x.diagnostics_pending_min+' 条')
      }
      create(backlog,'p','等待开始时可排除字节容量触顶。已按条数上限回溯队头，计算中包含事件和写入中的条目。','p2-help')
    }else if(crossings){
      create(backlog,'p','无法排除字节容量触顶，不推断跨限时的队头与滞留时间。','p2-help')
    }
    create(backlog,'p','下界来自双流提交顺序与单调时钟，无法单独确定磁盘耗时或控制拒绝原因。','p2-help')
    showLeases(area,t,create,button,M,open)
    const grid=create(area,'table',null,'p2-storage-ticks')
    row(grid,'th',['实录定位','帧内等待 · ms','计时到期','租约接收 / 使能','续期间隔 · ms','C1 回执','跟踪器','阶段 / 停稳'])
    const spans=new Map(w.spans.map(x=>[x.ms,x]))
    const yes=v=>v?'是':'否'
    for(const x of a.samples){
      const tr=create(grid,'tr')
      const ms=x.ms,step=spans.get(ms)
      tr.dataset.storageSample=String(ms)
      const jump=button(create(tr,'td'),M.time(ms),()=>open(ms))
      jump.dataset.storageAt=String(ms)
      jump.title='定位本次实录 · '+ms+' ms'
      const passed=[expired.planning.includes(ms)?'规划':'',expired.control.includes(ms)?'控制':''].filter(Boolean)
      const wait=step?.count?decimal(step.wait_us)+(step.wait_proven?' · 跨限':''):'无'
      for(const text of [wait,passed.join('、')||'无',yes(x.lease_received)+' / '+yes(x.lease_enabled),
            x.lease_gap_s===null?'首拍':(x.lease_gap_s*1000).toFixed(3),x.accepted?'接受':'拒绝',
            x.tracker_executed?'执行':'未执行',x.authority_phase+' / '+yes(x.stopped)])
        create(tr,'td',text)
      if(!x.accepted||passed.length)tr.className='p2-storage-alert'
      tr.title=x.reason+' · '+x.lease_reason
    }
    create(area,'p','仅列首尾、首次拒绝及前八个可证跨限点附近的实收帧。点击时刻核对原始回放。','p2-help')
    details(area,'逐拍计时、双流队列与原件摘要',t).dataset.moduleRaw='storage'
  }
  return {verify,show}
})()
