'use strict'

// The analysis dialog opens on a closed engineering recording. Validate both
// the server's reconstructed rows and the original report before every seek.
window.t100DriveReview=(()=>{
  const groups={
    2266:['S04-e0c98210dd725ba3','a1c58e8628ba057bf377604ad9e2f67e9783da4521ae04b72a45b6c31b313c71'],
    2269:['S04-28c69bb71568ee0d','176741ff68be4a96f4b3e039ca0971b98acd2ecd9448fcacced9419a2e4d7d57'],
    2272:['S04-20fd0b2dc4d1b2d1','242146b6db0662b1079e59fc74bb3d58f3ed8f4a163a80b2cda65ac98ea5b37e'],
    2275:['S04-1ad0f94e45d70b19','735074416c72d630421410123edf874759c879334442880e94329e40473ec119']
  }
  const names=['lead_mps','ego_mps','side_mps','clearance_m','swept_m','ego_x_m','lead_x_m','side_x_m',
    'target_mps','requested_throttle','requested_brake','applied_source_ms','applied_throttle',
    'applied_brake','travel_m','accepted','c1_stopped','holding','left','right','overtake',
    'contact','offer','receipt','mapped','cause','intent','progress','lp_first_mps','station_m',
    'block','selected_left','observed_side','side_gap_m','side_slot_m','section_blocked',
    'acceleration','lead_gap_m','elapsed_ms','ld_visit','lp_target']
  const flags=new Set(['accepted','c1_stopped','holding','left','right','overtake','contact','offer',
    'mapped','selected_left','observed_side','section_blocked'])
  const texts=new Set(['receipt','cause','intent','progress','block','lp_target'])
  const sources={reviewer:'drive_window.py',actors:'queue_actors.py',contact:'drive_evidence.py',
    geometry:'drive_clearance.py',projection:'drive_projection.py',route:'follow_route.py',report:'drive_report.py'}
  const archives=['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json',
    'manifest.json','sdk-members.json','route.json','sdk-execution.json']
  const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
  const tick=(x,end)=>Number.isInteger(x)&&x>=0&&x<=end&&x%50===0
  const finite=Number.isFinite
  const near=(x,y)=>finite(x)&&finite(y)&&Math.abs(x-y)<=1e-7
  const lead='3221225494',side='3221225496',length=2.58743936364802
  function check(ok,msg,t){
    if(!ok)throw new Error((t==null?'':t+' ms · ')+msg)
  }
  function equal(x,y){
    if(x===y)return true
    if(!x||!y||typeof x!=='object'||typeof y!=='object'||Array.isArray(x)!==Array.isArray(y))return false
    return Object.keys(x).length===Object.keys(y).length&&
      Object.keys(x).every(k=>Object.hasOwn(y,k)&&equal(x[k],y[k]))
  }
  function identity(d,run,item,meta){
    const p=d.proof,a=d.audit,w=d.window,review=item.evidence?.review,o=d.outcome,n=1+d.last_ms/50
    const first=d.slot-d.repeat+1
    check(d.scope==='engineering_drive_only'&&d.acceptance===false&&d.passed===false&&d.complete===true&&
      run.status==='complete'&&run.engineering===true&&run.drive_review===true&&
      typeof d.run_id==='string'&&/^[0-9a-f]{32}$/.test(d.run_id)&&run.run_id===d.run_id&&item.run_id===d.run_id&&
      d.step_ms===50&&run.first_ms===0&&d.last_ms===run.last_ms&&d.expected_ms===90000&&
      tick(d.last_ms,d.expected_ms)&&d.clause==='Q22.14'&&Number.isInteger(d.slot)&&
      [1,2,3].includes(d.repeat)&&equal(groups[first],[d.case_id,d.condition_hash])&&
      meta?.acceptance===false&&meta.complete===true&&meta.version==='P2.0.0'&&
      meta.controller_version==='C1.0.0'&&meta.variant==='S04'&&meta.layer==='核心'&&
      hash(d.build)&&meta.build===d.build&&d.ego===run.ego&&d.ego===meta.ego&&d.ego==='Ego_001'&&
      ['slot','repeat','case_id','condition_hash'].every(k=>d[k]===item[k]&&d[k]===meta[k]),
      '非指定故障车核心组，或工程版本与实录身份不符')
    check(item.complete===true&&item.passed===false&&item.recomputed===true&&!item.scope_issue&&
      !item.condition_issue&&!item.receipt_issue&&!run.condition_issue&&item.verdict===d.verdict&&
      ['工程实录 · 缺证','工程实录 · 失败','工程实录 · 安全违规','工程实录 · 符合','工程实录 · 未触发'].includes(d.verdict)&&
      item.reason===d.reason&&typeof d.reason==='string'&&d.reason.trim()&&
      tick(d.at_ms,d.last_ms)&&d.at_ms===item.at_ms&&o&&typeof o.status==='string',
      '工程原判或实录定位不符')
    check(review?.mode==='engineering-only'&&p?.freeze===review.freeze_sha256&&p.case===review.case_sha256&&
      typeof p.campaign==='string'&&/^p2-product-probe-[a-zA-Z0-9_-]+$/.test(p.campaign)&&
      [p.freeze,p.case,p.dispatch,p.permit,p.presentation].every(hash)&&
      Object.keys(sources).every(k=>hash(p[k])&&p[k]===review.sources?.[sources[k]])&&
      equal(p.archive,item.evidence.archive)&&archives.every(k=>hash(p.archive?.[k])),
      '原始归档、场景或复核源码摘要不一致')
    const events=item.obligations?.events
    check(equal(d.names,names)&&Array.isArray(d.samples)&&d.samples.length===n&&
      a?.checked_frames===n&&typeof d.reviewed==='boolean'&&equal(w,events?.timed_follow??null)&&
      equal(d.stationary,events?.stationary??null),'帧数、字段、原判或证据窗不匹配')
    const available=Boolean(w&&a.ok===true&&equal(a.issues,[])&&a.accepted_frames===n&&
      a.native_frames===n&&a.unconfirmed_frames===0&&a.applied_pairs===n-1&&a.tracking_frames===w.tracker_frames)
    check(d.reviewed===available,'逐帧证据状态与回执不匹配')
    if(w){
      const stop=o.status==='observed_stop'
      check(d.last_ms===d.expected_ms&&w.kind==='drive'&&w.frames===n&&w.source_samples===n&&
        w.observed_ms===d.last_ms&&w.applied_pairs===n-1&&w.leader===lead&&
        w.side===(first>=2272?side:null)&&w.borrow_left===(first!==2269)&&
        w.borrow_right===false&&w.overtake===false&&w.geometry?.complete===true&&
        w.geometry.checked_frames===n&&equal(w.geometry.violations,[])&&w.stopped===stop&&
        (stop||o.status==='observed_follow')&&o.measured_stop===stop&&o.collision===false&&o.arrived===false&&
        o.reason===(stop?'follow:'+lead:'follow_window_complete'),'观察终点、权限、实体或实收判定冲突')
    }
    return first
  }
  function samples(d,group){
    const w=d.window,stationary=d.stationary,adjacent=group>=2272
    const rows=d.samples.map((values,i)=>{
      check(Array.isArray(values)&&values.length===names.length&&names.every((k,j)=>{
        const v=values[j]
        return v===null||(flags.has(k)?typeof v==='boolean':
          texts.has(k)?typeof v==='string'&&v.length>0&&v.length<=240:finite(v))
      }),'逐帧字段缺失或类型不符',i*50)
      return Object.fromEntries(names.map((k,j)=>[k,values[j]]))
    })
    let follow=0,disabled=0,holding=0,avoid=0
    const rejects={},firsts={},states={},transitions=[]
    for(let i=0;i<rows.length;i++){
      const r=rows[i],t=i*50,b=rows[i-1]
      check([r.lead_mps,r.ego_mps,r.ego_x_m,r.lead_x_m,r.clearance_m,r.swept_m,r.lead_gap_m].every(finite)&&
        (adjacent?[r.side_mps,r.side_x_m,r.side_gap_m,r.side_slot_m].every(finite)&&
          near(r.side_gap_m,r.side_x_m-r.lead_x_m-length)&&near(r.side_slot_m,r.side_gap_m-length-.2):
          [r.side_mps,r.side_x_m,r.side_gap_m,r.side_slot_m,r.observed_side].every(x=>x===null)),
        '实际车辆、侧车或纵向余量不符',t)
      if(!d.reviewed)continue
      check(r.accepted===true&&r.ego_mps>=0&&r.ego_mps<=1.5&&r.lead_mps>=0&&r.lead_mps<=1&&
        r.clearance_m>=.1&&r.swept_m>=.1&&r.contact===(r.lead_mps!==0)&&
        (r.offer===null||r.offer===r.contact)&&['absent','connected','pending','open'].includes(r.receipt)&&
        r.mapped===(r.receipt==='open')&&(r.receipt==='absent')===(r.offer===null)&&
        (r.receipt==='connected')===(r.offer===true)&&
        (r.mapped===(r.offer===false&&b?.offer===false))&&
        (r.cause!=='disabled'||r.mapped&&r.lp_target===lead),'触点、原生实收、LP 判断或实测不符',t)
      states[r.receipt]=(states[r.receipt]||0)+1
      if(!b||b.receipt!==r.receipt)transitions.push([t,r.receipt])
      if(!b){
        check(r.applied_source_ms===null&&r.applied_throttle===null&&r.applied_brake===null&&
          r.travel_m===null&&r.lead_mps>0&&r.contact===true,'初态存在未证实的前拍来源',t)
        continue
      }
      check(r.applied_source_ms===t-50&&r.applied_brake===b.requested_brake&&
        r.applied_throttle===b.requested_throttle&&finite(r.travel_m)&&r.travel_m>=0&&
        r.left===(group!==2269)&&r.right===false&&r.overtake===false&&
        (group===2269?r.ld_visit===1:r.ld_visit===null)&&
        (r.intent!=='AVOID'||r.left&&r.selected_left===true)&&r.intent!=='OVERTAKE',
        '路权、禁借访问或下一拍控制与原件不符',t)
      if(r.intent==='FOLLOW')follow++
      if(r.intent==='AVOID')avoid++
      if(r.holding)holding++
      if(r.cause==='disabled')disabled++
      if(r.block!=null){
        check(r.cause==='disabled'&&!r.selected_left,'拒因与当拍停因或候选不一致',t)
        rejects[r.block]=(rejects[r.block]||0)+1
        firsts[r.block]??=t
      }
    }
    if(!d.reviewed)return
    const at=(test)=>{const i=rows.findIndex(test);return i<0?null:i*50}
    const g=w.geometry
    check(follow===w.follow_samples&&avoid===w.avoid_samples&&holding===w.hold_frames&&
      disabled===w.disabled_samples&&equal(rejects,w.rejection_counts)&&equal(firsts,w.first_rejections_ms)&&
      equal(states,w.drive_states)&&equal(transitions,w.drive_transitions),'累计选解、拒因或牵引状态不符')
    check(w.brake_ms===at((r,i)=>i&&r.lead_mps<rows[i-1].lead_mps)&&
      w.stop_ms===at(r=>r.lead_mps===0)&&w.stop_ms===g.stop_ms&&
      w.actuation_ms===at(r=>r.contact===false)&&w.first_open_packet_ms===at(r=>r.offer===false)&&
      w.native_received_ms===at(r=>r.mapped)&&w.planner_used_ms===at(r=>r.cause==='disabled')&&
      w.actuation_ms===w.stop_ms&&w.actuation_ms<w.first_open_packet_ms&&
      w.first_open_packet_ms<w.native_received_ms&&w.native_received_ms<=w.planner_used_ms&&
      (w.first_avoid_plan?.plan_ms??null)===at(r=>r.intent==='AVOID'),
      '前车停驶、触点、首个实际发送、原生确认、LP 判断或选解时刻不符')
    check(near(w.min_clearance_m,Math.min(...rows.map(r=>r.clearance_m)))&&
      near(w.min_swept_clearance_m,Math.min(...rows.map(r=>r.swept_m)))&&
      near(rows[w.min_clearance_ms/50]?.clearance_m,w.min_clearance_m)&&
      near(rows[w.min_swept_clearance_ms/50]?.swept_m,w.min_swept_clearance_m),
      '最小净距或扫掠下界时刻不符')
    if(adjacent){
      const start=at(r=>r.side_mps>0)
      const displaced=at((r,i)=>i&&r.side_x_m>rows[i-1].side_x_m)
      check(start===g.side_start_ms&&displaced===g.side_displaced_ms&&
        g.side_rear_past_lead_front_ms===at((r,i)=>i*50>=w.stop_ms&&r.side_gap_m>0)&&
        g.side_section_clear_ms===at((r,i)=>i*50>=w.stop_ms&&r.side_gap_m>0&&rows[i-1].side_gap_m>0)&&
        g.side_slot_swept_ms===at((r,i)=>i*50>=w.stop_ms&&r.side_slot_m>=0&&rows[i-1].side_slot_m>=0),
        '侧车速度、首位移、截面分离或轴向余量时刻不符')
      for(const t of [w.first_side_conflict_ms,w.occupied_side_conflict_ms]){
        if(t!=null)check(tick(t,d.last_ms)&&rows[t/50].observed_side===true&&
          rows[t/50].cause==='disabled'&&rows[t/50].left,'侧向冲突缺同拍目标或权限',t)
      }
      if(w.occupied_side_conflict_ms!=null){
        const r=rows[w.occupied_side_conflict_ms/50]
        check(r.side_mps===0&&r.section_blocked===true,'静止占用与侧车冲突不对应')
      }
    }
    if(stationary){
      const atBrake=stationary.accepted_brake_ms,applied=stationary.applied_brake_ms
      if(atBrake!=null)check(rows[atBrake/50]?.requested_brake>0&&rows[atBrake/50]?.requested_throttle===0,
        '制动请求不符')
      if(applied!=null)check(applied===atBrake+50&&rows[applied/50]?.applied_source_ms===atBrake&&
        rows[applied/50].applied_brake>0,'实际制动施加不符')
      const onset=stationary.new_deceleration_ms
      if(onset!=null)check(rows[onset/50]?.acceleration<0&&rows[onset/50-1]?.acceleration>=0&&
        rows[onset/50].applied_brake>0&&rows[onset/50].ego_mps<rows[onset/50-1].ego_mps,'新增减速起点不符')
      if(stationary.zero_ms!=null)check(rows[stationary.zero_ms/50]?.ego_mps===0,'实测零速不符')
      if(stationary.c1_stop_ms!=null)check(rows[stationary.c1_stop_ms/50]?.c1_stopped,'停稳回执不符')
      if(stationary.business_stop_ms!=null)check(rows[stationary.business_stop_ms/50]?.progress==='following_stop',
        '业务跟停反馈不符')
    }
  }
  function verify(d,run,item,meta){
    const group=identity(d,run,item,meta)
    samples(d,group)
    return d
  }
  function link(tools,parent,run,open){
    const {M,dialog,button,request,create}=tools
    const meta=M.info(run)
    const action=button(parent,'故障占道',async()=>{
      const {root,main,message}=dialog('product-drive-review','故障占道 · 位置 '+meta.slot,
        '工程复核 · '+run.ego+' · '+run.run_id.slice(0,12)+' · 50 ms')
      root.dataset.driveTheme='dark'
      message.textContent='正在核对实录原件、路权回执和逐帧控制…'
      let busy=false
      async function read(){
        const result=await request('/api/p2/report')
        check(Array.isArray(result?.runs),'未取得工程报告')
        const matches=result.runs.filter(r=>r?.run_id===run.run_id)
        check(result.engineering===true&&matches.length===1&&!window.t100P2.checkRun(run,matches[0]),
          '工程报告缺失、重复或与所选运行不符')
        const d=await request('/api/p2/drive-review?run_id='+encodeURIComponent(run.run_id))
        return verify(d,run,matches[0],meta)
      }
      function missing(e){
        if(!root.open)return
        root.removeAttribute('data-drive-verified');main.replaceChildren()
        create(main,'h3','故障占道原件核验未完成','p2-attention')
        create(main,'p',String(e?.message||'无法核验'))
        message.textContent='本面板未开放播放定位，原报告和播放列表保留。'
      }
      try{
        const data=await read()
        if(!root.open)return
        async function jump(t){
          if(!root.open||busy||root.dataset.driveVerified!==run.run_id)return
          busy=true
          message.textContent='正在复核原始场次和目标帧…'
          try{
            check(tick(t,data.last_ms),'无对应实录帧')
            const other=await read()
            if(!root.open)return
            check(equal(other,data),'本场次或逐帧原件已变化')
            root.close()
            await open(t)
          }catch(e){
            if(!root.open)throw e
            missing(e)
          }finally{busy=false}
        }
        window.t100DriveRender.render(tools,root,main,data,jump)
        root.dataset.driveVerified=run.run_id
        message.textContent=data.clause+' · 选择曲线或滑块查看逐帧数据，点击事件时刻播放。工程实录不计正式验收。'
      }catch(e){missing(e)}
    })
    action.dataset.driveRun=run.run_id
    return action
  }
  return {verify,link}
})()
