'use strict'

// Q22.15 is a closed, read-only engineering view. World projections describe
// the scene. Only LD, LP and C1 receipts describe knowledge and commands.
window.t100RestartReview=(()=>{
  const step=50,end=90000,lead='3221225473'
  // Original Q28-R1 group identities. Each row has three independent repeats.
  const groups={
    2278:['S04-861ebb3e6ede10fc','b58852625531552c0ab91f8c800e3f81866424678a52d4754c49b26f80d93b15'],
    2281:['S04-7618ecdf8bfbbcd8','832ae26202e193a8339129b7031c63dfc3d0a74e41a40721016e61d4794e104e'],
    2284:['S04-16c4aeb526394fdd','2d34db1bef3dbcf3958cc5c21ca7232f02acd7287e790a54cb1e4a0a35525ccd'],
    2287:['S04-d990ea7d52e13449','0e971e84b84a4fded96b983563fbfa642fcd96e3abaffe4160e7bb65ae449406'],
    2290:['S04-229d7ebe7e770fcf','8c63a908d285bbfa2724ae5547ce6d245f44dd424a3fa49a79d1cade76b19af8'],
    2293:['S04-e8b5a46b872afe1f','632e22ab5e65b8167d21352c6b5d944c86ca7628dc45fd23f92b86acf65fbb36'],
    2296:['S04-6c27773e048d6939','fcc521dd51e02b3f4058640bbb2462184aef1566533d23cec53f7237aed05af7'],
    2299:['S04-461b966e0cbbcd4a','df05f8f64e9e897234abd72fa3f93264c170a70c4f99e605b5ab5f8aff06f6cb']
  }
  const phases=['车身首次跨越分界线','主车头与前车尾平齐','两车头平齐','主车尾与前车头平齐且尚未回归']
  const keys=['line_m','head_tail_m','head_head_m','tail_head_m']
  const labels={
    lead_mps:'前车实速',ego_mps:'主车实速',clearance_m:'轮廓净距',swept_m:'扫掠下界',
    ego_x_m:'主车后轴 X',lead_x_m:'前车中心 X',target_mps:'C1 目标速度',
    requested_throttle:'请求油门',requested_brake:'请求制动',applied_source_ms:'施加来源时刻',
    applied_throttle:'施加油门',applied_brake:'施加制动',travel_m:'当拍位移',accepted:'C1 接受',
    c1_stopped:'C1 停稳',holding:'停车轨迹',left:'LD 允许左借',right:'LD 允许右借',overtake:'LD 允许超车',
    cause:'LP 记录停因',intent:'LP 意图',progress:'业务反馈',lp_first_mps:'LP 首点速度',
    station_m:'LD 站距',block:'等待原因',selected_left:'选中左绕',acceleration:'主车加速度',
    elapsed_ms:'前车停驶时长',lp_target:'LP 目标 ID',line_m:'车身跨线量',head_tail_m:'主车头 − 前车尾',
    head_head_m:'主车头 − 前车头',tail_head_m:'主车尾 − 前车头'
  }
  const names=Object.keys(labels)
  const col=Object.fromEntries(names.map((name,i)=>[name,i]))
  const flags=new Set(['accepted','c1_stopped','holding','left','right','overtake','selected_left'])
  const texts=new Set(['cause','intent','progress','block','lp_target'])
  const sources={reviewer:'restart_window.py',projection:'restart_projection.py',rights:'restart_rights.py',
    bound:'restart_bound.py',report:'restart_report.py',response:'restart_response.py'}
  const archives=['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json',
    'manifest.json','sdk-members.json','route.json','sdk-execution.json']
  const hash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)
  const tick=(v,last)=>Number.isInteger(v)&&v>=0&&v<=last&&v%step===0
  const finite=Number.isFinite
  const near=(a,b)=>finite(a)&&finite(b)&&Math.abs(a-b)<=1e-9
  const time=t=>(t/1000).toFixed(3)+' s'
  function check(ok,reason,t){
    if(!ok)throw Error((t==null?'':t+' ms · ')+reason)
  }
  function equal(a,b){
    if(a===b)return true
    if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false
    return Object.keys(a).length===Object.keys(b).length&&
      Object.keys(a).every(k=>Object.hasOwn(b,k)&&equal(a[k],b[k]))
  }

  function identity(d,run,item,meta){
    const p=d.proof,a=d.audit,w=d.window,g=w?.geometry,o=d.outcome
    const group=d.slot-d.repeat+1,layer=group===2284?'核心':'扩展',n=1+d.last_ms/step
    check(d.scope==='engineering_restart_only'&&d.complete===true&&d.acceptance===false&&d.passed===false&&
      run.restart_review===true&&run.engineering===true&&run.status==='complete'&&!run.condition_issue&&
      typeof d.run_id==='string'&&/^[0-9a-f]{32}$/.test(d.run_id)&&d.run_id===run.run_id&&item.run_id===d.run_id&&
      d.clause==='Q22.15'&&Number.isInteger(d.slot)&&[1,2,3].includes(d.repeat)&&
      equal(groups[group],[d.case_id,d.condition_hash])&&meta?.layer===layer&&item.layer===layer&&
      meta.variant==='S04'&&meta.complete===true&&meta.acceptance===false&&meta.version==='P2.0.0'&&
      meta.controller_version==='C1.0.0'&&d.ego==='Ego_001'&&d.ego===run.ego&&d.ego===meta.ego&&
      hash(d.build)&&meta.build===d.build&&['slot','repeat','case_id','condition_hash'].every(k=>
        d[k]===item[k]&&d[k]===meta[k]),'运行、主车、版本或原始组别不符')
    check(item.complete===true&&item.recomputed===true&&item.engineering===true&&item.passed===false&&
      !item.scope_issue&&!item.condition_issue&&!item.receipt_issue&&d.verdict===item.verdict&&
      ['工程实录 · 未触发','工程实录 · 缺证','工程实录 · 失败','工程实录 · 安全违规','工程实录 · 符合'].includes(d.verdict)&&
      typeof d.reason==='string'&&d.reason.trim()&&d.reason===item.reason&&
      (d.at_ms===null||tick(d.at_ms,d.last_ms))&&d.at_ms===item.at_ms&&typeof o?.status==='string'&&o.status,
      '工程报告的原判、原因或定位不符')
    const review=item.evidence?.review
    check(review?.mode==='engineering-only'&&review.case_sha256===p?.case&&review.freeze_sha256===p.freeze&&
      typeof p.campaign==='string'&&/^p2-product-probe-[a-zA-Z0-9_-]+$/.test(p.campaign)&&
      [p.case,p.freeze,p.dispatch,p.permit,p.presentation].every(hash)&&
      Object.entries(sources).every(([k,v])=>hash(p[k])&&p[k]===review.sources?.[v])&&
      equal(p.archive,item.evidence.archive)&&archives.every(k=>hash(p.archive?.[k])),
      '原始档案、条件或复核源码摘要不一致')
    const events=item.obligations?.events
    check(d.step_ms===step&&d.expected_ms===end&&tick(d.last_ms,end)&&run.first_ms===0&&
      run.last_ms===d.last_ms&&run.frame_count===n&&a?.checked_frames===n&&
      equal(d.names,names)&&Array.isArray(d.samples)&&d.samples.length===n&&
      equal(w,events?.timed_follow??null)&&equal(d.stationary,events?.stationary??null),
      '字段、采样时钟或证据窗与报告不符')
    const valid=Boolean(w&&a.ok===true&&equal(a.issues,[])&&a.native_frames===n&&a.accepted_frames===n&&
      a.unconfirmed_frames===0&&a.applied_pairs===n-1&&a.tracking_frames===w.tracker_frames)
    check(d.reviewed===valid,'回执和逐帧核验状态不符')
    if(w){
      const stop=o.status==='observed_stop',allowed=group<2290
      check(d.last_ms===end&&w.kind==='restart'&&w.frames===n&&w.observed_ms===end&&w.applied_pairs===n-1&&
        w.leader===lead&&g?.leader===lead&&g.frames===n&&g.observed_ms===end&&
        g.phase===phases[(group-2278)/3%4]&&w.borrow_left===true&&w.borrow_right===false&&w.overtake===allowed&&
        w.permission_op===(allowed?'overtake_permission':'borrowing_permission')&&
        equal(w.verified_receipt_ids,[w.permission_op+'/road/'+w.permission_ms])&&w.stopped===stop&&
        (stop||o.status==='observed_follow')&&o.measured_stop===stop&&o.arrived===false&&o.collision===false&&
        (stop?g.triggered?typeof o.reason==='string'&&o.reason&&o.reason!=='goal_hold':
          o.reason==='follow:'+lead:o.reason==='follow_window_complete'),'阶段、权限、目标或观察终点不符')
    }
    check(!(item.safety?.observed===true||item.safety?.violation===true)||
      ['工程实录 · 失败','工程实录 · 安全违规'].includes(d.verdict),'原始安全违规与工程判定冲突')
    check(d.verdict!=='工程实录 · 符合'||valid&&g?.triggered===true&&g.ramp_samples===40&&
      w.response?.complete===true&&item.safety?.known===true&&item.safety.observed===false&&
      equal(item.findings,[]),
      '未触发、未完成加速或回执不足的记录不能显示为符合')
    check(d.verdict!=='工程实录 · 未触发'||valid&&g?.triggered===false,'未核实整窗或已触发，无法确认未触发')
  }

  function rows(d){
    return d.samples.map((values,i)=>{
      check(Array.isArray(values)&&values.length===names.length&&names.every((k,j)=>{
        const v=values[j]
        return v===null||(flags.has(k)?typeof v==='boolean':texts.has(k)?
          typeof v==='string'&&v.trim().length>0&&v.length<=240:finite(v))
      }),'逐帧字段缺失或类型不符',i*step)
      const r=Object.fromEntries(names.map((k,j)=>[k,values[j]]))
      check([r.lead_mps,r.ego_mps,r.lead_x_m,r.ego_x_m,r.clearance_m,r.swept_m].every(finite),
        '车速、位置或净距缺证',i*step)
      return r
    })
  }
  function first(samples,test){
    const i=samples.findIndex(test)
    return i<0?null:i*step
  }
  function projections(g,samples){
    // A geometric zero in a longitudinal channel may occur before departure.
    // Never round, interpolate or use a later crossing to backdate eligibility.
    for(const [j,key] of keys.entries()){
      let peak=0,cross=null,eligible=null
      for(let i=0;i<samples.length;i++){
        const row=samples[i],v=row[key]
        check(finite(v),'缺少车身实测投影',i*step)
        if(v>samples[peak][key])peak=i
        if(!i)continue
        const before=samples[i-1][key]
        if(j===0?before<=0&&v>0:before<0&&v>=0){
          cross??=i*step
          if(row.line_m>0)eligible??=i*step
        }
      }
      const p=g.projections?.[phases[j]]
      check(p&&p.first_crossing_ms===cross&&p.first_eligible_ms===eligible&&p.max_ms===peak*step&&
        p.max_m===samples[peak][key]&&p.last_m===samples.at(-1)[key],'原始投影与阶段汇总不符 · '+phases[j])
    }
    const a=g.projections[phases[0]],b=g.projections[g.phase],t=b.first_eligible_ms
    check(g.first_line_crossing_ms===a.first_crossing_ms&&g.first_target_crossing_ms===b.first_crossing_ms&&
      g.max_line_projection_m===a.max_m&&g.max_target_projection_m===b.max_m&&g.trigger_ms===t&&
      g.triggered===(t!==null),'首次跨线、目标过零或有效触发不符')
    let ramp=0
    samples.forEach((r,i)=>{
      const n=t===null?0:Math.max(0,(i*step-t)/step),prev=samples[i-1]
      if(n>0&&n<=40)ramp++
      check(r.lead_mps===Math.min(n,40)/40&&(!prev||(prev.lead_mps===0?
        r.lead_x_m===prev.lead_x_m:near(r.lead_x_m-prev.lead_x_m,prev.lead_mps*step/1000))),
        '前车起速、实速或上一拍速度对应的位移不符',i*step)
    })
    check(g.ramp_samples===ramp&&g.lead_restarted_ms===first(samples,r=>r.lead_mps>0)&&
      g.lead_displaced_ms===first(samples,(r,i)=>i&&r.lead_x_m!==samples[i-1].lead_x_m)&&
      g.lead_at_target_ms===first(samples,r=>r.lead_mps===1),'前车首动、首位移或加速拍数不符')
  }
  function receipts(d,samples){
    const w=d.window,s=d.stationary,at=test=>first(samples,test)
    const leave=w.departure_attempt_ms
    check(leave===null||tick(leave,end)&&leave>0,'驶出尝试时钟无效')
    let hold=0,stop=0,follow=0,since=null
    samples.forEach((r,i)=>{
      const b=samples[i-1],t=step*i
      check(r.accepted===true&&typeof r.c1_stopped==='boolean'&&typeof r.holding==='boolean'&&
        finite(r.requested_throttle)&&finite(r.requested_brake)&&finite(r.acceleration)&&
        near(r.head_tail_m-r.head_head_m,2.58743936364802)&&r.head_head_m>r.tail_head_m,
        '实测轮廓、控制或回执不符',t)
      if(!b){
        // Match the reset-only tolerance in restart_projection._measure. Keep the
        // signed measured gap tied to the actual axle for this straight road.
        check(r.ego_mps===0&&Math.abs(r.ego_x_m-160)<=1e-8&&Math.abs(r.head_tail_m+5)<=1e-8&&
          near(r.head_tail_m,r.ego_x_m-165)&&r.holding===false&&
          !r.c1_stopped&&[r.left,r.right,r.overtake,r.intent,r.lp_target,r.cause,r.elapsed_ms,r.block,
            r.applied_source_ms,r.applied_throttle,r.applied_brake,r.travel_m].every(v=>v===null),
          '初态、首拍权限或前拍来源不符',t)
        return
      }
      check(r.applied_source_ms===t-step&&r.applied_throttle===b.requested_throttle&&
        r.applied_brake===b.requested_brake&&finite(r.travel_m)&&r.travel_m>=0&&
        r.left===w.borrow_left&&r.right===w.borrow_right&&r.overtake===w.overtake&&
        r.intent!==null&&
        near(r.station_m,Math.min(180,Math.max(0,r.ego_x_m-160))),
        '前拍命令、LD 路权、位置或 LP 目标不符',t)
      // The waiting timer only belongs to the pre-departure follow phase.
      // Afterwards stale diagnostics must stay visible as a response defect.
      if(leave===null||t<leave){
        if(r.lead_mps===0)since??=t
        else since=null
        const elapsed=since===null?null:t-since
        check(r.intent==='FOLLOW'&&r.lp_target===lead&&r.elapsed_ms===elapsed&&
          r.cause===(since===null?null:'unknown')&&
          r.block===(elapsed!==null&&elapsed>=5000?'wait_reason_unverified':null),
          '目标、停因、实收等待时钟或复核不符',t)
      }
      if(r.intent==='FOLLOW')follow++
      if(r.holding)hold++
      if(r.c1_stopped)stop++
    })
    check(w.tracker_frames===samples.length-1-hold&&w.hold_frames===hold&&w.stopped_frames===stop&&
      w.follow_samples===follow&&
      w.permission_ms===at(r=>r.left===true)&&w.lead_received_ms===at(r=>r.lp_target===lead&&r.intent==='FOLLOW')&&
      w.first_review_ms===at((r,i)=>(leave===null||i*step<leave)&&r.block==='wait_reason_unverified')&&
      w.start_moving_ms===at(r=>r.ego_mps>0)&&w.first_hold_ms===at(r=>r.holding)&&
      w.zero_ms===at(r=>r.holding&&r.ego_mps===0)&&w.c1_stop_ms===at(r=>r.holding&&r.c1_stopped)&&
      w.business_stop_ms===at(r=>r.holding&&r.progress==='following_stop'),
      '首份路权、跟车、复核、停车反馈或帧数不符')
    for(const key of ['clearance','swept_clearance']){
      const field=key==='clearance'?'clearance_m':'swept_m'
      const smallest=Math.min(...samples.map(r=>r[field]))
      check(w['min_'+key+'_m']===smallest&&w['min_'+key+'_ms']===at(r=>r[field]===smallest),
        '最小净距、扫掠下界或对应时刻不符')
    }
    const brake=at(r=>r.holding&&r.requested_brake>0&&r.requested_throttle===0)
    check(w.accepted_brake_ms===brake&&w.applied_brake_ms===(brake!==null&&brake<end?brake+step:null),
      '停车轨迹制动请求或下一拍施加不符')
    check(s&&['accepted_brake_ms','applied_brake_ms','zero_ms','c1_stop_ms','business_stop_ms']
      .every(k=>s[k]===w[k]),'停稳证据和观察窗不符')
    const last=samples.at(-1)
    check(w.stopped?last.ego_mps===0&&last.c1_stopped&&last.holding&&last.requested_brake>0:
      last.ego_mps>0&&!last.c1_stopped&&!last.holding,'观察终点与末拍状态不符')
  }
  const responseTimes={lead_received_ms:'运动实收',review_ms:'LP 采用',accepted_ms:'C1 接受',applied_ms:'响应施加',
    reduction_ms:'实测减速',deceleration_ms:'新增减速',fully_out_ms:'触发后全车驶出',
    reentry_ms:'开始并回',returned_ms:'整车回归',risk_stop_ms:'风险停车'}
  function response(w,samples){
    const g=w.geometry,p=w.response
    if(!g.triggered){
      check(p===null,'未触发却附带起步后响应')
      return
    }
    check(p&&p.leader===lead&&['trigger_ms','lead_restarted_ms','lead_displaced_ms',
      'lead_at_target_ms','ramp_samples'].every(k=>p[k]===g[k])&&Array.isArray(p.missing)&&
      Array.isArray(p.violations)&&Array.isArray(p.stages)&&
      p.complete===(p.missing.length===0&&p.violations.length===0),'起步后响应对象或证据状态不符')
    const onRecord=t=>tick(t,end)&&t>=g.trigger_ms
    for(const k of Object.keys(responseTimes))check(p[k]===null||onRecord(p[k]),'响应超出实录范围 · '+k)
    const row=t=>samples[t/step]
    if(p.lead_received_ms!==null)check(row(p.lead_received_ms).lead_mps>0,'目标尚未起速')
    if(p.review_ms!==null){
      const r=row(p.review_ms)
      check(p.lead_received_ms!==null&&p.review_ms>=p.lead_received_ms&&r.lp_target===lead&&
        finite(p.observed_mps)&&near(p.speed_delta_mps,r.ego_mps-p.observed_mps)&&
        p.already_decelerating===(r.acceleration<0),'运动目标的实收、采用或速差不符')
    }
    if(p.accepted_ms!==null)check(p.accepted_ms===p.review_ms&&row(p.accepted_ms).accepted,'响应接受时刻不符')
    if(p.applied_ms!==null)check(p.accepted_ms!==null&&p.applied_ms===p.accepted_ms+step&&
      row(p.applied_ms).applied_source_ms===p.accepted_ms,'响应施加时刻不符')
    for(const t of [p.reduction_ms,p.deceleration_ms]){
      if(t!==null)check(p.applied_ms!==null&&t>=p.applied_ms&&row(t).acceleration<0&&
        row(t).ego_mps<row(t-step).ego_mps&&
        (t!==p.deceleration_ms||row(t-step).acceleration>=0),'实测减速起点不符',t)
    }
    if(p.returned_ms!==null){
      const r=row(p.returned_ms)
      check(r.line_m<=1e-9&&['ahead','behind','overlap'].includes(p.return_side)&&
        near(p.return_gap_m,Math.max(-r.head_tail_m,r.tail_head_m)),'全车回归或纵向净距不符')
    }
    for(const x of [...p.violations,...p.missing])check(onRecord(x.ms)&&typeof x.reason==='string'&&
      x.reason.trim(),'响应缺项或违规记录缺少时刻与依据')
    for(const [i,x] of p.stages.entries())check(onRecord(x.ms)&&(!i||x.ms>p.stages[i-1].ms)&&
      row(x.ms).intent===x.intent&&row(x.ms).lp_target===(x.target||null)&&typeof x.stage==='string'&&
      typeof x.reason==='string','LP 阶段与同拍目标或意图不符')
  }
  function verify(d,run,item,meta){
    identity(d,run,item,meta)
    const samples=rows(d)
    if(d.reviewed){
      projections(d.window.geometry,samples)
      receipts(d,samples)
      response(d.window,samples)
    }
    return d
  }

  const words={unknown:'未知',wait_reason_unverified:'停车义务尚未排除',FOLLOW:'跟车',AVOID:'绕行',
    OVERTAKE:'超车',STOP:'停车',KEEP:'保持',monitor:'监测中',stop:'停车',following_stop:'跟停反馈'}
  function format(k,v){
    if(v==null)return '—'
    if(typeof v==='boolean')return v?'是':'否'
    if(typeof v==='string')return Object.hasOwn(words,v)?words[v]:v
    if(k==='applied_source_ms')return time(v)
    if(k==='elapsed_ms')return v+' ms'
    const unit=k.endsWith('_mps')?' m/s':k.endsWith('_m')?' m':k==='acceleration'?' m/s²':''
    return (v!==0&&Math.abs(v)<.0000005?v.toExponential(3):v.toFixed(6))+unit
  }
  // Independent scales. Different line styles preserve equal readings.
  const series=[
    ['lead_mps','前车实速','#43dfc6','#006e60',[],3],
    ['ego_mps','主车实速','#80b6ff','#155bb1',[9,3],2.2],
    ['target_mps','C1 目标','#ffc484','#a14400',[2,4],2],
    ['clearance_m','轮廓净距','#d59cff','#8034a4',[],3],
    ['swept_m','扫掠下界','#ff92a7','#a32b53',[6,5],1.9]
  ]
  function plot(canvas,d,lines,select){
    const h=164,left=67,samples=d.samples,last=samples.length-1
    const speed={top:9,bottom:71,min:0,max:1.5,unit:' m/s'}
    const gap={top:89,bottom:134,min:0,max:1,unit:' m'}
    const tracks=lines.map(([key,,dark,light,dash,width])=>{
      const k=col[key],axis=key.endsWith('_mps')?speed:gap
      for(const r of samples){
        if(!finite(r[k]))continue
        axis.min=Math.min(axis.min,Math.floor(r[k]))
        if(r[k]>axis.max)axis.max=Math.ceil(r[k])
      }
      return {k,axis,dark,light,dash,width}
    })
    canvas.setAttribute('role','img')
    canvas.setAttribute('aria-label','上图为主车和前车实速及 C1 目标，下图为轮廓净距与扫掠下界。可用下方滑块选帧。')
    const c=canvas.getContext('2d')
    const y=(a,v)=>a.bottom-(v-a.min)*(a.bottom-a.top)/(a.max-a.min)
    let width=0
    const x=i=>last?left+(width-24-left)*i/last:left
    function line(a,b,u,v,color){
      c.strokeStyle=color;c.beginPath();c.moveTo(a,b);c.lineTo(u,v);c.stroke()
    }
    canvas.onclick=e=>{
      const rect=canvas.getBoundingClientRect()
      if(rect.width<=0)return
      const i=((e.clientX-rect.left)*width/rect.width-left)*last/(width-24-left)
      select(step*Math.min(last,Math.max(0,Math.round(i))))
    }
    return (ms,light)=>{
      const w=Math.max(220,Math.round(canvas.getBoundingClientRect().width))
      if(width!==w){
        width=w;canvas.width=width*2;canvas.height=h*2;c.scale(2,2)
      }
      const font=light?'#405871':'#b3cada',grid=light?'#c3d3df':'#314959'
      c.clearRect(0,0,width,h)
      c.font='12px sans-serif';c.lineWidth=1;c.textAlign='right';c.fillStyle=font
      for(const axis of [speed,gap]){
        for(const v of [axis.min,(axis.min+axis.max)/2,axis.max]){
          const py=y(axis,v)
          line(left,py,width-24,py,grid)
          c.fillText(v+axis.unit,left-7,py+4)
        }
      }
      c.textAlign='center'
      const segments=Math.min(last,Math.max(1,Math.floor((width-left-24)/78)),6)
      for(let j=0;j<=segments;j++){
        const i=segments?Math.round(j*last/segments):0
        c.fillText(i*step/1000+' s',x(i),156)
      }
      for(const {axis,k,dark,light:bright,dash,width:stroke} of tracks){
        c.strokeStyle=light?bright:dark;c.lineWidth=stroke;c.setLineDash(dash);c.beginPath()
        let move=true
        for(let i=0;i<=last;i++){
          const v=samples[i][k]
          if(!finite(v)){move=true;continue}
          c[move?'moveTo':'lineTo'](x(i),y(axis,v));move=false
        }
        c.stroke()
      }
      c.setLineDash([]);c.lineWidth=1.2
      const cursor=ms/step
      line(x(cursor),4,x(cursor),138,light?'#132c48':'#f0f7fc')
      for(const {k,axis,dark,light:bright} of tracks){
        const v=samples[cursor][k]
        if(!finite(v))continue
        c.fillStyle=light?bright:dark
        c.beginPath();c.arc(x(cursor),y(axis,v),3,0,Math.PI*2);c.fill()
      }
    }
  }

  function events(tools,main,d,w,jump){
    const {create,button}=tools,links=[]
    if(!w){
      create(main,'p','整窗证据未核实。仅显示原判和实录帧，专项事件定位已关闭。','restart-alert')
      return links
    }
    const g=w.geometry,s=d.stationary
    const box=create(main,'div',null,'restart-parts')
    function card(title,note,pairs){
      const part=create(box,'div',null,'restart-part')
      create(part,'h3',title)
      create(part,'p',note)
      const list=create(part,'div',null,'restart-links')
      for(const [key,t,absent] of pairs){
        if(t==null){
          create(list,'span',key+' · '+(absent||'未证实'),'restart-empty')
          continue
        }
        check(tick(t,d.last_ms),'事件缺少对应实录帧 · '+key)
        const b=button(list,key,()=>jump(t))
        create(b,'span',time(t))
        b.dataset.restartKey=key;b.dataset.restartAt=String(t)
        b.title='从 '+t+' ms 播放 · '+key
        b.setAttribute('aria-label','从 '+time(t)+' 播放 · '+key)
        links.push(b)
      }
    }
    card('路权与停因复核','允许左借，禁止右借，'+(w.overtake?'允许':'禁止')+'超车。复核到时仍须排除停车义务。',[
      ['LD 实收',w.permission_ms],['LP 跟车',w.lead_received_ms],['停因复核',w.first_review_ms],
      ['主车起步',w.start_moving_ms],['最小净距',w.min_clearance_ms],['最小扫掠下界',w.min_swept_clearance_ms]])
    const note=!g.triggered?'观察窗内未触发。跨线量须从非正变为正，纵向过零还需同拍跨线。':
      g.ramp_samples<40?'加速证据不足，实测 '+g.ramp_samples+' / 40 拍。':'实测加速 40 拍。起速和位移分别定位。'
    card('前车起步 · '+g.phase,note,[
      ['首次跨线',g.first_line_crossing_ms,'未观测'],['目标过零',g.first_target_crossing_ms,'未观测'],
      ['有效触发',g.trigger_ms,'未触发'],['前车起速',g.lead_restarted_ms,'未观测'],
      ['首段位移',g.lead_displaced_ms,'未观测'],['达到 1 m/s',g.lead_at_target_ms,'未观测']])
    card('主车响应','C1 制动定位到停车轨迹首次请求制动。零速、停稳和业务反馈分开记录。',[
      ['停车轨迹',w.first_hold_ms],['C1 制动',s?.accepted_brake_ms],['下拍施加',s?.applied_brake_ms],
      ['主车零速',w.zero_ms],['C1 停稳',w.c1_stop_ms],['停稳反馈',w.business_stop_ms]])
    return links
  }

  function reaction(tools,main,w,jump){
    const p=w?.response
    if(!p)return
    const {create,button}=tools
    const box=create(main,'details',null,'restart-help')
    create(box,'summary','起步后的运动反馈与回归 · 违规 '+p.violations.length+' 项 · 缺证 '+p.missing.length+' 项')
    create(box,'p','LP 采用表示提交了使用该运动目标的解。是否比较过继续超越和中止并回，需另查两种方案的风险证据。')
    const list=create(box,'div',null,'restart-reaction')
    function marker(host,key,t){
      const b=button(host,key+' · '+time(t),()=>jump(t))
      b.dataset.restartResponse=String(t)
    }
    for(const [key,label] of Object.entries(responseTimes)){
      if(p[key]!=null)marker(list,label,p[key])
      else create(list,'span',label+' · 未证实')
    }
    if(p.review_ms!=null)create(box,'p','目标观测速度 '+format('lead_mps',p.observed_mps)+
      ' · 主车与目标速差 '+format('ego_mps',p.speed_delta_mps)+' · 实收时已在减速 '+format('',p.already_decelerating))
    if(p.returned_ms!=null)create(box,'p','回归位置 · '+({ahead:'前车之前',behind:'前车之后',overlap:'纵向重叠'})[p.return_side]+
      ' · 回归纵向余量 '+format('tail_head_m',p.return_gap_m))
    for(const [key,label] of [['violations','违规'],['missing','缺证']]){
      for(const x of p[key]){
        const line=create(box,'p',null,'restart-alert')
        marker(line,label,x.ms)
        create(line,'span',' '+x.reason)
      }
    }
    if(p.stages.length){
      const stages=create(box,'details')
      create(stages,'summary','LP 阶段变更 · '+p.stages.length+' 次')
      for(const x of p.stages){
        const line=create(stages,'p')
        marker(line,format('intent',x.intent),x.ms)
        create(line,'span',' '+x.stage+' · '+(x.target||'—')+' · '+x.reason)
      }
    }
  }
  function provenance(create,main,d,w){
    const p=d.proof
    const help=create(main,'details',null,'restart-help')
    create(help,'summary','复核依据与原件摘要 · '+d.run_id)
    create(help,'p','按 50 ms 实录帧定位。横线表示该拍无对应读数。场景中的投影和前车运动取自实测，权限、停因和控制分别取自 LD、LP 与 C1 的回执。')
    create(help,'p','车身跨线量从非正变为正才算跨线。纵向投影从负变为非负时，还需确认同拍车身已跨线。轮廓位置按原始精度核验，可悬停查看未舍入值。')
    if(w){
      const g=w.geometry
      create(help,'p','前车 ID '+w.leader+' · 观察 '+w.frames+' 帧 · 实际施加 '+w.applied_pairs+' 对 · 跟踪 '+
        w.tracker_frames+' 帧 · 停车轨迹 '+w.hold_frames+' 帧 · C1 停稳 '+w.stopped_frames+' 帧')
      create(help,'p','最小净距 '+format('clearance_m',w.min_clearance_m)+' · 最小扫掠下界 '+
        format('swept_m',w.min_swept_clearance_m)+' · 单次许可回执 '+w.permission_op)
      for(const [i,phase] of phases.entries()){
        const x=g.projections[phase]
        create(help,'p',phase+' · 最大值 '+format(keys[i],x.max_m)+'（'+time(x.max_ms)+'） · 首次过零 '+
          (x.first_crossing_ms==null?'未观测':time(x.first_crossing_ms))+' · 满足跨线条件 '+
          (x.first_eligible_ms==null?'未观测':time(x.first_eligible_ms)))
      }
    }
    const list=create(help,'dl')
    const ids={run_id:d.run_id,case_id:d.case_id,condition_hash:d.condition_hash,build:d.build,
      campaign:p.campaign,freeze:p.freeze,dispatch:p.dispatch,case:p.case,permit:p.permit,
      ...Object.fromEntries(Object.entries(sources).map(([k,v])=>[v,p[k]])),'restart_review.py':p.presentation}
    for(const [key,value] of [...Object.entries(ids),...Object.entries(p.archive)]){
      create(list,'dt',key);create(list,'dd',value)
    }
  }

  function render(tools,root,main,d,jump){
    const {create,button}=tools,w=d.reviewed?d.window:null,g=w?.geometry
    check(equal(d.names,names)&&d.step_ms===step&&tick(d.last_ms,end)&&
      d.samples.length===1+d.last_ms/step&&d.samples.every(r=>Array.isArray(r)&&r.length===names.length),
      '字段、帧数或时间轴不符')
    let ms=g?.trigger_ms??w?.first_review_ms??d.at_ms??0
    check(tick(ms,d.last_ms),'初始定位与实录不符')
    const status=create(main,'div',null,'restart-status')
    create(status,'strong',d.verdict)
    create(status,'p',d.reason)
    if(d.at_ms!==null){
      check(tick(d.at_ms,d.last_ms),'原判未对应实录帧')
      const focus=button(status,'原判定位',()=>jump(d.at_ms))
      focus.dataset.restartFocus=String(d.at_ms)
    }
    const theme=button(status,'浅色',()=>{
      root.dataset.restartTheme=root.dataset.restartTheme==='light'?'dark':'light'
      select(ms)
    })
    theme.dataset.restartThemeSwitch=''
    if(root.dataset.restartTheme!=='light')root.dataset.restartTheme='dark'
    const chart=create(main,'div',null,'restart-chart')
    const legend=create(chart,'div',null,'restart-legend')
    const lines=series.filter(([k])=>d.samples.some(row=>finite(row[col[k]])))
    const values=lines.map(([key,title])=>{
      const cell=create(legend,'span',title+' ')
      cell.dataset.restartSeries=key
      return create(cell,'b')
    })
    const canvas=create(chart,'canvas')
    const controls=create(chart,'div',null,'restart-controls')
    const cursor=create(controls,'output')
    const prev=button(controls,'上一拍',()=>select(ms-step))
    const range=create(controls,'input')
    range.type='range';range.min='0';range.max=String(d.last_ms);range.step=String(step)
    range.disabled=d.last_ms===0
    range.setAttribute('aria-label','选择 50 ms 实录帧')
    range.oninput=()=>select(Number(range.value))
    const next=button(controls,'下一拍',()=>select(ms+step))
    const play=button(controls,'播放所选帧',()=>jump(ms),'primary')
    play.dataset.restartPlay=''
    const now=create(chart,'div',null,'restart-now')
    const decision=create(now,'span')
    const position=create(now,'span')
    const links=events(tools,main,d,w,jump)
    reaction(tools,main,w,jump)
    const heading=create(main,'h3',null,'restart-heading')
    const readout=create(main,'div',null,'restart-readout')
    const fields=names.map(name=>{
      const cell=create(readout,'div')
      create(cell,'span',labels[name])
      const b=create(cell,'b')
      b.dataset.restartField=name
      return b
    })
    provenance(create,main,d,w)
    const paint=plot(canvas,d,lines,select)
    function select(t){
      if(!tick(t,d.last_ms))return
      ms=t
      const row=d.samples[ms/step],light=root.dataset.restartTheme==='light'
      const get=k=>format(k,row[col[k]])
      theme.textContent=light?'深色':'浅色'
      theme.setAttribute('aria-label','切换到'+theme.textContent+'面板')
      range.value=String(ms)
      range.setAttribute('aria-valuetext',time(ms)+' · 第 '+(ms/step+1)+' 帧')
      prev.disabled=ms===0;next.disabled=ms===d.last_ms
      cursor.dataset.restartCursor=String(ms)
      cursor.textContent=time(ms)+' / '+time(d.last_ms)
      heading.textContent='原始帧 · '+time(ms)+' · '+(ms/step+1)+' / '+d.samples.length
      readout.dataset.restartMs=String(ms)
      fields.forEach((b,i)=>{
        b.dataset.restartRaw=JSON.stringify(row[i])
        b.title=names[i]+' = '+b.dataset.restartRaw
        b.textContent=get(names[i])
      })
      lines.forEach(([k,,dark,bright],i)=>{
        values[i].textContent=get(k)
        values[i].parentNode.style.color=light?bright:dark
      })
      for(const b of links)b.setAttribute('aria-current',String(Number(b.dataset.restartAt)===ms))
      decision.textContent='LP '+get('intent')+' · 停因 '+get('cause')+' · 等待 '+get('elapsed_ms')+
        '　|　左借 '+get('left')+' · 右借 '+get('right')+' · 超车 '+get('overtake')
      const phase=g&&keys[phases.indexOf(g.phase)]
      position.textContent='跨线量 '+get('line_m')+(phase&&phase!=='line_m'?' · 目标投影 '+get(phase):'')+
        (g?' · 目标最大值 '+format(phase,g.max_target_projection_m):'')
      paint(ms,light)
    }
    select(ms)
    if(typeof ResizeObserver==='function'){
      const observer=new ResizeObserver(()=>{if(root.open)select(ms)})
      observer.observe(chart)
      root.addEventListener('close',()=>observer.disconnect(),{once:true})
      return ()=>observer.disconnect()
    }
  }

  function link(tools,parent,run,open){
    const {M,button,dialog,request,create}=tools
    const id=run.run_id
    const action=button(parent,'前车再起步',async()=>{
      const meta=M.info(run)
      const {root,main,message}=dialog('product-restart-review','前车再起步 · 位置 '+meta.slot,
        'Q22.15 · '+meta.layer+' · 第 '+meta.repeat+' 次 · '+run.ego+' · '+id.slice(0,12))
      root.dataset.restartTheme='dark'
      message.textContent='正在核对原始场次、车身投影和控制回执…'
      let busy=false,dispose,signature
      function missing(e){
        if(!root.open)return
        dispose?.()
        root.removeAttribute('data-restart-verified')
        main.replaceChildren()
        create(main,'h3','实录核验未完成','restart-alert')
        create(main,'p',String(e?.message||'未取得实录数据'))
        message.textContent='本面板未开放播放定位，原报告和播放列表保留。'
      }
      async function read(){
        const report=await request('/api/p2/report')
        check(Array.isArray(report?.runs),'未取得工程报告')
        const matches=report.runs.filter(r=>r?.run_id===id)
        check(report.engineering===true&&matches.length===1&&!window.t100P2.checkRun(run,matches[0]),
          '工程报告缺失、重复或场次不符')
        const item=matches[0]
        const current={safety:item.safety,findings:item.findings,evidence:item.evidence,obligations:item.obligations}
        check(!signature||equal(signature,current),'复核时发现本场报告或证据发生变化')
        signature=current
        const data=await request('/api/p2/restart-review?run_id='+encodeURIComponent(id))
        check(run.run_id===id&&equal(meta,M.info(run)),'选择的场次已变化')
        return verify(data,run,item,meta)
      }
      try{
        const data=await read()
        if(!root.open)return
        async function jump(t){
          if(!root.open||busy||root.dataset.restartVerified!==id)return
          busy=true
          message.textContent='正在复核场次、回执和目标帧…'
          try{
            check(tick(t,data.last_ms),'没有相应的实录帧')
            const current=await read()
            if(!root.open||root.dataset.restartVerified!==id)return
            check(equal(data,current),'原判、复核来源或逐帧原件已变化')
          }catch(e){
            missing(e)
            return
          }finally{busy=false}
          root.close()
          await open(t)
        }
        dispose=render(tools,root,main,data,jump)
        root.dataset.restartVerified=id
        message.textContent='选择曲线或滑块查看原始帧，点击事件时刻播放。工程实录不计正式验收。'
      }catch(e){missing(e)}
    })
    action.dataset.restartRun=id
    return action
  }
  return {verify,render,link}
})()
