'use strict'

// Two engineering triples only. The recorded S event, the LD receiver and
// measured motion remain separate observations, even when their clocks agree.
window.t100QueueReview=(()=>{
  // Projection dimensions from S/vehicle/t100.yaml, shared by both original lanes.
  const front=1.767999939322527,halfLength=2.58743936364802/2
  const groups={
    2224:['Q22.12',90000,'S04-de883669fc42c6d8','a8384bb9c63e42a5f075eb773fcb0e13c92518d1ba9ee22422e6bdb7d0653001'],
    2251:['Q22.13',120000,'S04-3a03c672587a840a','093d650abd6fc2959e4dacaffd130f3d8664b90af678ce81f947711f03ea58a6']
  }
  const names=['lead_mps','ego_mps','clearance_m','ego_x_m','lead_x_m','target_mps',
    'requested_throttle','requested_brake','applied_source_ms','applied_throttle','applied_brake',
    'travel_m','accepted','c1_stopped','holding','left','right','overtake','inside','granted','stop_s',
    'sent','signal','reply','elapsed_ms','review','cause','intent','progress','lp_first_mps',
    'station_m','ld_visit','request']
  const labels=['前车实速','主车实速','轮廓净距','主车后轴 X','前车中心 X','C1 目标速度',
    '请求油门','请求制动','施加来源','施加油门','施加制动','当拍位移','C1 接受','C1 停稳',
    '停车轨迹','可借左侧','可借右侧','可超车','LD 在区内','LD 已许可','停车站距 s',
    '许可发送','输入信号','回显','前车停驶时长','触发复核','LP 记录停因','LP 意图','业务反馈',
    'LP 首点速度','LD 站距 s','LD 访问号','LD 请求号']
  const src={reviewer:'queue_window.py',actors:'queue_actors.py',permission:'queue_permit.py',
    report:'queue_report.py',route:'follow_route.py'}
  const archives=['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json',
    'manifest.json','sdk-members.json','route.json','sdk-execution.json']
  const finite=Number.isFinite
  const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
  const tick=(x,end)=>Number.isInteger(x)&&x>=0&&x<=end&&x%50===0
  const near=(x,y)=>finite(x)&&finite(y)&&Math.abs(x-y)<=1e-7
  const between=(v,a,b)=>finite(v)&&v>=a&&v<=b
  const time=t=>(t/1000).toFixed(3)+' s'
  function check(ok,msg,t){
    if(!ok)throw new Error((t==null?'':t+' ms · ')+msg)
  }
  function equal(x,y){
    if(x===y)return true
    if(!x||!y||typeof x!=='object'||typeof y!=='object'||Array.isArray(x)!==Array.isArray(y))return false
    return Object.keys(x).length===Object.keys(y).length&&
      Object.keys(x).every(k=>Object.hasOwn(y,k)&&equal(x[k],y[k]))
  }
  function first(d,test,start=0,end=d.last_ms){
    for(let t=start;t<=end;t+=50)if(test(d.samples[t/50],t))return t
    return null
  }
  function identity(d,run,item,meta){
    const p=d.proof,a=d.audit,w=d.window,review=item.evidence?.review,o=d.outcome,n=1+d.last_ms/50
    check(d.scope==='engineering_queue_only'&&d.acceptance===false&&d.passed===false&&d.complete===true&&
      run.status==='complete'&&run.engineering===true&&run.queue_review===true&&
      typeof d.run_id==='string'&&/^[0-9a-f]{32}$/.test(d.run_id)&&run.run_id===d.run_id&&item.run_id===d.run_id&&
      d.step_ms===50&&run.first_ms===0&&d.last_ms===run.last_ms&&d.last_ms===d.expected_ms&&
      Number.isInteger(d.slot)&&[1,2,3].includes(d.repeat)&&
      equal(groups[d.slot-d.repeat+1],[d.clause,d.expected_ms,d.case_id,d.condition_hash])&&
      meta?.acceptance===false&&meta.complete===true&&meta.version==='P2.0.0'&&
      meta.controller_version==='C1.0.0'&&meta.variant==='S04'&&meta.layer==='核心'&&
      hash(d.build)&&meta.build===d.build&&d.ego===run.ego&&d.ego===meta.ego&&d.ego==='Ego_001'&&
      ['slot','repeat','case_id','condition_hash'].every(k=>d[k]===item[k]&&d[k]===meta[k]),
      '非指定核心工程实录或场次、版本、时长不符')
    check(item.complete===true&&item.passed===false&&item.recomputed===true&&!item.scope_issue&&
      !item.condition_issue&&!item.receipt_issue&&!run.condition_issue&&item.verdict===d.verdict&&
      ['工程实录 · 缺证','工程实录 · 失败','工程实录 · 安全违规','工程实录 · 符合'].includes(d.verdict)&&
      item.reason===d.reason&&typeof d.reason==='string'&&d.reason.trim()&&
      tick(d.at_ms,d.last_ms)&&d.at_ms===item.at_ms&&o?.status==='observed_follow'&&
      o.reason==='follow_window_complete'&&o.arrived===false&&o.collision===false&&o.measured_stop===false,
      '工程原判、原始观察终点或定位不符')
    check(review?.mode==='engineering-only'&&p?.freeze===review.freeze_sha256&&p.case===review.case_sha256&&
      typeof p.campaign==='string'&&/^p2-product-probe-[a-zA-Z0-9_-]+$/.test(p.campaign)&&
      [p.freeze,p.case,p.dispatch,p.permit,p.presentation].every(hash)&&
      Object.keys(src).every(k=>hash(p[k])&&p[k]===review.sources?.[src[k]])&&
      equal(p.archive,item.evidence.archive)&&archives.every(k=>hash(p.archive?.[k])),
      '原始归档、场景或复核源码摘要不一致')
    check(d.reviewed===true&&w?.kind==='queue'&&equal(w,item.obligations?.events?.timed_follow)&&
      equal(d.names,names)&&Array.isArray(d.samples)&&d.samples.length===n&&
      a?.ok===true&&equal(a.issues,[])&&a.checked_frames===n&&a.accepted_frames===n&&a.native_frames===n&&
      a.unconfirmed_frames===0&&a.applied_pairs===n-1&&a.tracking_frames===w.tracker_frames&&
      w.frames===n&&w.observed_ms===d.last_ms&&w.applied_pairs===n-1&&w.leader==='3221225494'&&
      w.side===null&&w.algorithm_cause==='unknown'&&w.cause_input===false&&
      w.borrow_left===(d.clause==='Q22.13')&&w.borrow_right===false&&w.overtake===false&&
      w.script_cause===(w.borrow_left?'unknown':'traffic'),
      '逐帧记录、原判观察窗、前车身份或控制回执不完整')
  }
  function samples(d){
    const w=d.window,rows=d.samples,traffic=!w.borrow_left
    let low=null,still=null,holds=0,minimum=Infinity,position=null
    let follow=0,rule=0,waiting=0
    for(let i=0;i<rows.length;i++){
      const r=rows[i],t=i*50,b=rows[i-1]
      check(Array.isArray(r)&&r.length===names.length&&[0,1,2,3,4,6,7].every(k=>finite(r[k]))&&
        between(r[0],0,1)&&between(r[1],0,1.5)&&r[2]>=.1&&r[3]<r[4]&&
        between(r[6],0,.15)&&between(r[7],0,1)&&!(r[6]&&r[7])&&r[12]===true&&
        [13,14,21,22,23,25].every(k=>typeof r[k]==='boolean'),'实测值、C1 接受或信号类型异常',t)
      if(r[2]<minimum){minimum=r[2];position=t}
      low=r[1]<=.005?(low??t):null
      still=r[0]===0?(still??t):null
      check(r[13]===(low!==null&&t-low>=1000)&&r[24]===(still===null?null:t-still)&&
        r[25]===(still!==null&&t-still>=5000)&&r[26]===(still===null?null:'unknown'),
        'C1 停稳、前车停因或复核时钟不符',t)
      if(!i){
        check(r[0]===1&&r[1]===0&&near(r[3],160)&&near(r[4],160+front+5+halfLength)&&
          !r[6]&&r[7]===1&&!r[14]&&!r[21]&&!r[22]&&!r[23]&&r[28]==='stop'&&
          [5,8,9,10,11,15,16,17,18,19,20,27,29,30,31,32].every(k=>r[k]===null),
          '首拍反馈或初态异常，或混入历史施加、许可和规划值',t)
        continue
      }
      check(r[8]===t-50&&r[9]===b[6]&&r[10]===b[7]&&between(r[11],0,Math.max(b[1],r[1])*.05+1e-7)&&
        Math.abs(r[3]-b[3])<=r[11]+1e-7&&near(r[4]-b[4],b[0]*.05)&&near(r[30],r[3]-160)&&
        between(r[5],0,1.2+1e-8)&&between(r[29],0,1.2+1e-8)&&
        (r[14]?r[1]<=.05&&r[5]===0&&r[29]===0&&r[7]===1:r[5]>0),
        '位移、当拍目标或前拍控制施加不符',t)
      const point=r[20]!==null,stopped=b[13]&&r[1]<=.005
      const stop=point&&r[4]-160-halfLength-front-1>r[20]
      check(r[15]===w.borrow_left&&r[16]===false&&r[17]===false&&(!point||traffic&&r[20]===20)&&
        r[27]===(stop?'STOP':'FOLLOW')&&r[28]===(stopped&&r[14]?(point?'rule_wait':'following_stop'):'monitor'),
        '当拍借道、超车、停车站距、LP 意图或反馈不符',t)
      if(r[14])holds++
      if(r[27]==='FOLLOW')follow++
      if(r[28]==='rule_wait')rule++
      if(r[28]==='following_stop')waiting++
    }
    check(w.hold_frames===holds&&w.tracker_frames===rows.length-1-holds&&w.follow_samples===follow&&
      w.rule_wait_frames===rule&&w.following_stop_frames===waiting&&
      Number.isInteger(w.limited_frames)&&between(w.limited_frames,0,rows.length-1)&&
      near(minimum,w.min_clearance_m)&&tick(w.min_clearance_ms,d.last_ms)&&
      near(rows[w.min_clearance_ms/50][2],minimum)&&tick(w.min_swept_clearance_ms,d.last_ms)&&
      between(w.min_swept_clearance_m,.1,minimum+1e-7)&&
      near(w.leader_travel_m,rows.at(-1)[4]-rows[0][4])&&rows.at(-1)[1]>0&&
      rows.at(-1)[27]==='FOLLOW'&&!rows.at(-1)[13]&&!rows.at(-1)[14],
      '净距、观察帧数或终点运动与逐帧记录不符',position)
    const trigger=first(d,r=>r[4]-rows[0][4]>=(traffic?20:40))
    check(trigger!==null&&w.distance_trigger_ms===trigger&&near(w.trigger_distance_m,rows[trigger/50][4]-rows[0][4])&&
      w.brake_ms===trigger+50&&w.stop_ms===trigger+2000&&w.review_ms===w.stop_ms+5000&&
      w.restart_ms===w.stop_ms+(traffic?15000:30000)&&w.cleared_ms===w.restart_ms&&
      w.lead_displaced_ms===w.restart_ms+50&&w.restart_ms<d.last_ms,
      '前车距离触发、制动、复核或复行时刻不符')
    for(let i=0;i<rows.length;i++){
      const t=i*50
      const target=t>=w.restart_ms?1:Math.max(0,Math.min(1,(w.stop_ms-t)/2000))
      check(near(rows[i][0],target)&&(rows[i][0]===0)===(target===0),'前车速度与实测启停事件不符',t)
    }
  }
  function road(d){
    const w=d.window,r=w.road_receipt,p=r?.evidence?.requested
    check(w.permit===null&&r?.id==='borrowing_permission/road/50'&&r.op==='borrowing_permission'&&
      r.source_ms===50&&r.status==='applied'&&r.reason==='ld_rule_accepted'&&r.evidence?.source_ns===50000000&&
      equal(r.evidence.actual,{left:true,right:false,overtake:false,avoid:true})&&
      p?.source==='Q28-R1/condition.params'&&p.condition_sha256===d.condition_hash&&p.case_sha256===d.proof.case&&
      p.map_sha256==='0e9bf9b0b6412926c24a2fe46ff289b75e667fc90ed1935fa6c25ed695f7dcf5'&&
      Number.isSafeInteger(p.map)&&p.map>0&&p.scene===parseInt(d.proof.case.slice(0,13),16)&&
      p.task===d.run_id&&p.borrow===true&&p.overtake===false&&p.left_opposing===false&&p.occupy_opposite===false,
      '左借权限未绑定到本场次、道路和首拍 LD 回执')
    for(let i=0;i<d.samples.length;i++){
      const a=d.samples[i]
      check(!a[21]&&!a[22]&&!a[23]&&[18,19,20,31,32].every(k=>a[k]===null),
        '未知停因场景混入区域授权',i*50)
    }
  }
  function permit(d){
    const w=d.window,p=w.permit,at=t=>d.samples[t/50],sent=p?.sent_ms
    check(w.road_receipt===null&&p?.zone==='A'&&p.zone_number===22&&p.stop_id==='stop'&&p.entry==='entry'&&
      p.stop_s_m===20&&p.stop_x_m===180&&p.visit===1&&Number.isSafeInteger(p.ld_visit)&&p.ld_visit>0&&
      p.lead_stop_ms===w.stop_ms&&p.lead_restart_ms===w.restart_ms&&p.resume_ms===w.restart_ms&&
      p.lead_release_ms===w.restart_ms&&sent===w.restart_ms+5000&&p.permission_ms===sent&&
      p.accepted_ms===sent&&p.released_ms===sent&&p.reply_ms===sent+50&&
      p.entered_ms===first(d,r=>r[3]>=170)&&tick(p.entered_ms,sent-50)&&
      p.request==='A/'+p.ld_visit+'/'+(p.entered_ms/50+1)&&
      p.crossing_ms===first(d,r=>r[3]>180)&&p.exit_ms===first(d,r=>r[3]>=200)&&
      p.ld_exit_ms===first(d,r=>r[3]>200)&&tick(p.ld_exit_ms,d.last_ms)&&
      sent<p.crossing_ms&&p.crossing_ms<p.exit_ms&&p.exit_ms<=p.ld_exit_ms&&at(p.crossing_ms)[1]>0,
      'A 区域访问、两次放行、实收、回显或通行顺序不符')
    let peak=-Infinity
    for(let t=0;t<=d.last_ms;t+=50){
      const r=at(t),inside=between(r[3],170,200)
      if(t<=sent)peak=Math.max(peak,r[3])
      check(r[21]===(t===sent)&&r[22]===(t===p.accepted_ms)&&r[23]===(t===p.reply_ms)&&
        inside===(t>=p.entered_ms&&t<p.ld_exit_ms)&&
        (inside?r[18]===true&&r[19]===(t>=sent)&&r[31]===p.ld_visit&&r[32]===p.request:
          [18,19,31,32].every(k=>r[k]===null))&&
        (t>=sent?r[20]===null:!inside||r[20]===20),'当拍许可、实收、访问、回显或停车约束不符',t)
    }
    const released=at(sent),moving=released[1]>0
    const start=moving?null:first(d,r=>r[1]>0,sent+50)
    const resume=released[1]>.05?null:first(d,r=>r[1]>.05,sent+50)
    const drive=first(d,r=>r[6]>0,sent)
    check(peak<=180&&near(peak,p.max_unreleased_x_m)&&near(released[3],p.release_x_m)&&
      p.already_moving_at_release===moving&&p.actual_start_ms===start&&
      p.start_delay_ms===(start===null?null:start-sent)&&p.speed_resume_ms===resume&&p.first_drive_ms===drive&&
      p.motion_clear_ms===first(d,r=>!r[14],sent)&&tick(p.motion_clear_ms,p.crossing_ms-50)&&
      (moving||drive!==null&&drive>=p.motion_clear_ms&&drive<start&&start<=p.crossing_ms&&
        at(drive+50)[9]>0&&at(start)[3]>released[3]),'放行前边界、其余停因或实际复行不符',sent)
    for(const [state,t] of [[p.before_release,sent-50],[p.on_release,sent]]){
      const r=at(t)
      check(state?.ld_stop===false&&state.nav_move===true&&state.lp_stop===false&&state.guard_stop===false&&
        state.lp_intent===r[27]&&state.lp_reason===(r[27]==='STOP'?'A:traffic':'follow:'+w.leader)&&
        state.trajectory===(r[14]?'stop':'follow')&&equal(state.ld_stops,[]),
        '放行前后剩余约束、轨迹或 LP 停因不符',t)
    }
    const speeds={}
    for(const k of ['entered_ms','lead_stop_ms','lead_release_ms','sent_ms','accepted_ms','released_ms',
      'reply_ms','motion_clear_ms','first_drive_ms','actual_start_ms','speed_resume_ms','crossing_ms','exit_ms']){
      if(p[k]===null)continue
      const a=at(p[k])
      speeds[k]={ms:p[k],ego_mps:a[1],lead_mps:a[0],ego_x_m:a[3],lead_x_m:a[4]}
    }
    check(equal(p.speed_samples,speeds),'事件实速或位置未绑定到本场次对应帧')
  }
  function movement(d){
    const w=d.window,clear=w.permit?.released_ms??w.restart_ms,at=t=>d.samples[t/50]
    for(const k of ['ego_low_ms','ego_stop_ms','ego_zero_ms','c1_stop_ms','feedback_stop_ms','first_command_ms',
      'measured_brake_ms','rule_first_ms','lp_rule_ms','drive_ms','ego_start_ms','ego_displaced_ms','recovered_ms']){
      check(w[k]===null||tick(w[k],d.last_ms),'事件时刻无效 · '+k)
    }
    const rule=first(d,r=>r[20]!==null)
    check(w.clear_ms===clear&&w.rule_first_ms===rule&&w.lp_rule_ms===first(d,r=>r[27]==='STOP')&&
      typeof w.preexisting_deceleration==='boolean'&&
      (w.first_command_ms===null||w.first_command_ms>=Math.min(w.brake_ms,rule??Infinity)&&w.first_command_ms<clear&&
        at(w.first_command_ms)[7]>0&&at(w.first_command_ms)[6]===0)&&
      (w.measured_brake_ms===null||w.first_command_ms!==null&&w.first_command_ms<w.measured_brake_ms&&
        w.measured_brake_ms<clear&&at(w.measured_brake_ms)[1]<at(w.measured_brake_ms-50)[1]),
      '停车点、降速请求或新减速起点起点不符')
    // Business observation and C1 confirmation use different thresholds.
    let low=null,moving=false
    for(let t=0;t<clear;t+=50){
      if(at(t)[1]>.05){moving=true;low=null}
      else if(moving&&low===null)low=t
    }
    if(low!==null&&low+1000>=clear)low=null
    const zero=low===null?null:first(d,r=>r[1]===0,low,clear-50)
    const c1=zero===null?null:first(d,r=>r[13]&&r[14],zero,clear-50)
    const feedback=first(d,r=>r[28]===(w.permit?'rule_wait':'following_stop'),50,clear-50)
    const stationary=c1!==null&&first(d,r=>r[1]!==0,zero,clear)===null
    check(w.ego_low_ms===low&&w.ego_stop_ms===(low===null?null:low+1000)&&w.ego_zero_ms===zero&&
      w.c1_stop_ms===c1&&w.feedback_stop_ms===feedback&&w.stationary_at_clear===stationary&&
      w.wait_ms===(stationary?clear-zero:null)&&
      (zero===null?w.residual_m===null&&w.post_zero_travel_m===null:
        near(w.residual_m,at(zero)[3]-at(low)[3])&&near(w.post_zero_travel_m,at(clear)[3]-at(zero)[3])),
      '业务停稳、主车零速、C1 停稳或等待距离不符',clear)
    const start=stationary?first(d,r=>r[1]>0,clear+50):null
    check(w.ego_start_ms===start&&w.delay_ms===(start===null?null:start-clear)&&
      w.ego_displaced_ms===(stationary?first(d,r=>r[3]>at(clear)[3],clear+50):null)&&
      w.drive_ms===first(d,r=>r[5]>0&&r[6]>0,clear)&&
      w.recovered_ms===(w.drive_ms===null?null:first(d,r=>r[1]>.05&&r[27]==='FOLLOW',w.drive_ms+50)),
      '实测起步、首次位移、驱动或复行时刻不符',clear)
    if(d.verdict==='工程实录 · 符合'){
      check(!w.permit&&stationary&&feedback!==null&&w.first_command_ms!==null&&w.measured_brake_ms!==null&&
        start!==null&&w.drive_ms===start-50&&at(start)[9]>0&&w.recovered_ms!==null,
        '“符合”缺少停车、等待、制动或复行实证')
    }
  }
  function verify(d,run,item,meta){
    check(d&&run&&item&&meta&&d.proof&&d.audit&&item.evidence?.review&&item.evidence.archive,
      '工程场次、逐帧审查或原件凭据缺失')
    identity(d,run,item,meta)
    samples(d)
    if(d.window.borrow_left)road(d)
    else permit(d)
    movement(d)
    return d
  }
  const lanes=[[0,'前车实速','#43dfc6','#006e60'],[1,'主车实速','#80b6ff','#155bb1'],
    [5,'C1 目标','#ffc484','#a14400'],[2,'轮廓净距','#d59cff','#8034a4']]
  function chart(canvas,d,select){
    const rows=d.samples,w=d.window,last=rows.length-1
    const W=1000,H=168,L=70,R=972,gap=Math.max(1,Math.ceil(Math.max(...rows.map(r=>r[2]))))
    canvas.width=W*2;canvas.height=H*2
    canvas.setAttribute('role','img')
    canvas.setAttribute('aria-label','前车和主车实速、C1 目标与轮廓净距。阴影为前车实停期，可用滑块选择原始帧。')
    const c=canvas.getContext('2d')
    c.scale(2,2)
    const x=ms=>L+(R-L)*ms/d.last_ms
    const y=(k,v)=>k===2?137-v*42/gap:77-v*65/1.5
    function line(a,b,u,v,color){
      c.strokeStyle=color;c.beginPath();c.moveTo(a,b);c.lineTo(u,v);c.stroke()
    }
    canvas.onclick=e=>{
      const rect=canvas.getBoundingClientRect()
      if(rect.width>0)select(Math.max(0,Math.min(last,Math.round(((e.clientX-rect.left)*W/rect.width-L)*last/(R-L))))*50)
    }
    return (ms,light)=>{
      const text=light?'#405871':'#b3cada',grid=light?'#cbd9e3':'#30485d'
      c.clearRect(0,0,W,H)
      c.fillStyle=light?'#e0eaf3':'#1e3243'
      c.fillRect(x(w.stop_ms),6,x(w.restart_ms)-x(w.stop_ms),132)
      c.font='12px sans-serif';c.lineWidth=1;c.textAlign='right';c.fillStyle=text
      for(const [k,n,unit] of [[0,1.5,' m/s'],[2,gap,' m']]){
        for(const v of [0,n/2,n]){
          const top=y(k,v)
          line(L,top,R,top,grid)
          c.fillText(v+unit,L-7,top+4)
        }
      }
      c.textAlign='center'
      for(let i=0;i<=6;i++)c.fillText(i*d.last_ms/6000+' s',x(i*d.last_ms/6),158)
      c.setLineDash([3,4])
      for(const stamp of new Set([w.review_ms,w.clear_ms]))line(x(stamp),6,x(stamp),138,text)
      c.setLineDash([])
      c.lineWidth=1.8
      for(const [k,,dark,bright] of lanes){
        c.strokeStyle=light?bright:dark
        if(k===5)c.setLineDash([5,4])
        c.beginPath()
        let first=true
        for(let i=0;i<=last;i++){
          const v=rows[i][k]
          if(v===null){first=true;continue}
          c[first?'moveTo':'lineTo'](x(i*50),y(k,v))
          first=false
        }
        c.stroke();c.setLineDash([])
      }
      line(x(ms),5,x(ms),139,light?'#162d49':'#eef6fc')
      for(const [k,,dark,bright] of lanes){
        const v=rows[ms/50][k]
        if(v===null)continue
        c.fillStyle=light?bright:dark
        c.beginPath();c.arc(x(ms),y(k,v),3.2,0,Math.PI*2);c.fill()
      }
    }
  }
  function format(v,k){
    if(v===null)return '—'
    if(typeof v==='boolean')return v?'是':'否'
    if(typeof v==='string')return v
    if(k===8)return time(v)
    if(k===24)return v+' ms'
    if(k===31)return String(v)
    const number=v!==0&&Math.abs(v)<.0000005?v.toExponential(3):v.toFixed(6)
    return number+([0,1,5,29].includes(k)?' m/s':[2,3,4,11,20,30].includes(k)?' m':'')
  }
  function events(tools,main,d,jump){
    const {button,create}=tools,w=d.window,p=w.permit
    const box=create(main,'div',null,'queue-parts'),links=[]
    function part(title,note,pairs){
      const block=create(box,'div',null,'queue-part')
      create(block,'h3',title)
      create(block,'p',note)
      const list=create(block,'div',null,'queue-links')
      for(const [key,t] of pairs){
        if(t===null){
          const moving=p?.already_moving_at_release&&['许可后起步','主车起步'].includes(key)
          create(list,'span',key+(moving?' · 放行时在动':' · 未证实'),'queue-absent')
          continue
        }
        check(tick(t,d.last_ms),'缺少有效事件帧 · '+key)
        const b=button(list,key+' '+time(t),()=>jump(t))
        b.dataset.queueKey=key;b.dataset.queueAt=String(t)
        b.title='从 '+t+' ms 播放 · '+key
        links.push(b)
      }
    }
    part('前车 · 停因复核',(p?'脚本停因是管制，前车停因未传入。':'脚本未说明前车停因。')+
      'LP 记录为 unknown。满 5 s 触发复核，实速恢复后清除计时。',[
      ['距离触发',w.distance_trigger_ms],['前车减速',w.brake_ms],['前车零速',w.stop_ms],['停因复核',w.review_ms],
      ['前车起步',w.restart_ms],['计时清除',w.cleared_ms],['前车位移',w.lead_displaced_ms]])
    if(p){
      part('主车 · A 区域许可','S 访问 '+p.visit+'，LD 访问 '+p.ld_visit+'，请求 '+p.request+
        '。许可仅对本次主车访问有效。放行前，主车后轴的最大 X 坐标为 '+p.max_unreleased_x_m.toFixed(6)+' m，停车点 X 为 180 m。',[
        ['停车约束',w.rule_first_ms],['LP 响应',w.lp_rule_ms],['主车到区',p.entered_ms],
        ['前车放行',p.lead_release_ms],['许可发送',p.sent_ms],['LD 实收',p.accepted_ms],
        ['约束解除',p.released_ms],['回显',p.reply_ms],['可执行轨迹',p.motion_clear_ms],
        ['许可后驱动',p.first_drive_ms],['许可后起步',p.actual_start_ms],['越线',p.crossing_ms],
        ['离区',p.exit_ms],['LD 访问结束',p.ld_exit_ms]])
    }else{
      part('主车 · 借道权限','道路回执允许左借，未允许右借、超车或占用对向车道。停因复核不会解除等待义务。',[
        ['借道权限',w.road_receipt.source_ms],['跟停反馈',w.feedback_stop_ms],
        ['前车恢复',w.clear_ms],['最小净距',w.min_clearance_ms],['最小扫掠下界',w.min_swept_clearance_ms]])
    }
    const status=w.stationary_at_clear?'连续零速等待 '+w.wait_ms+' ms。':
      p?.already_moving_at_release?'许可到达时主车仍在运动。':'解除时未证实连续零速等待。'
    part('主车 · 停稳与复行',status+(w.delay_ms===null?'无已证实的起步延迟。':'主车首次移动延迟 '+w.delay_ms+' ms。')+
      (w.preexisting_deceleration?'本次事件前主车已在减速。':'')+
      (w.preexisting_deceleration&&w.measured_brake_ms===null?'未证实加速度再次由非负转负。':''),[
      ['降速指令',w.first_command_ms],['新减速起点',w.measured_brake_ms],['低速起点',w.ego_low_ms],
      ['主车零速',w.ego_zero_ms],['业务停稳',w.ego_stop_ms],['C1 停稳',w.c1_stop_ms],['停稳反馈',w.feedback_stop_ms],
      ['驱动指令',w.drive_ms],['主车起步',w.ego_start_ms],['首次位移',w.ego_displaced_ms],['恢复跟车',w.recovered_ms]])
    return links
  }
  function sources(create,main,d){
    const p=d.proof,w=d.window
    const help=create(main,'details',null,'queue-help')
    create(help,'summary','复核依据与原件摘要 · '+d.run_id)
    create(help,'p','业务停稳按实速 ≤ 0.05 m/s 持续 1 s 观察，C1 停稳按 ≤ 0.005 m/s 持续 1 s 确认。'+
      '首拍反馈保留 stop，尚未评估停稳。两车零速分别读取。短横线表示该拍没有对应记录。')
    create(help,'p','完整窗口 '+w.frames+' 帧 · 已施加 '+w.applied_pairs+' 对 · 跟踪 '+w.tracker_frames+
      ' 帧 · 停车轨迹 '+w.hold_frames+' 帧 · 规则等待 '+w.rule_wait_frames+' 帧 · 跟停 '+w.following_stop_frames+
      ' 帧 · 最小净距 '+w.min_clearance_m.toFixed(6)+' m · 最小扫掠下界 '+w.min_swept_clearance_m.toFixed(6)+' m')
    create(help,'p','前车编号 '+w.leader+' · 触发里程 '+w.trigger_distance_m.toFixed(6)+' m · 前车实走 '+
      w.leader_travel_m.toFixed(6)+' m · 轨迹限速 '+w.limited_frames+' 帧')
    if(w.permit){
      const q=w.permit
      create(help,'p','主车许可实收时的实速为 '+format(q.speed_samples.accepted_ms.ego_mps,1)+
        '，后轴 X 为 '+format(q.release_x_m,3)+'。许可前后轨迹分别为 '+q.before_release.trajectory+
        '、'+q.on_release.trajectory+'，其余 LD 停车约束分别为 '+q.before_release.ld_stops.length+
        '、'+q.on_release.ld_stops.length+' 项。')
    }
    const list=create(help,'dl')
    for(const [k,v] of Object.entries({run_id:d.run_id,case_id:d.case_id,condition_hash:d.condition_hash,
      build:d.build,campaign:p.campaign,freeze:p.freeze,dispatch:p.dispatch,case:p.case,permit:p.permit,
      presentation:p.presentation,...Object.fromEntries(Object.entries(src).map(([key,file])=>[file,p[key]])),
      ...p.archive})){
      create(list,'dt',k);create(list,'dd',v)
    }
  }
  function render(tools,root,main,d,jump){
    const {button,create}=tools,w=d.window
    let ms=w.permit?w.permit.sent_ms:w.review_ms
    const status=create(main,'div',null,'queue-status')
    create(status,'strong',d.verdict)
    create(status,'p',d.reason)
    const focus=button(status,'原判定位',()=>jump(d.at_ms))
    focus.dataset.queueFocus=String(d.at_ms)
    const theme=button(status,'浅色',()=>{
      root.dataset.queueTheme=root.dataset.queueTheme==='light'?'dark':'light'
      select(ms)
    })
    theme.dataset.queueThemeSwitch=''
    const plot=create(main,'div',null,'queue-chart')
    const legend=create(plot,'div',null,'queue-legend')
    const values=lanes.map(([,title])=>{
      const cell=create(legend,'span',title+' ')
      return create(cell,'b')
    })
    create(legend,'small','阴影为前车零速，虚线标出复核和解除时刻')
    const canvas=create(plot,'canvas')
    const transport=create(plot,'div',null,'queue-controls')
    const cursor=create(transport,'output')
    const prev=button(transport,'上一拍',()=>select(ms-50))
    const range=create(transport,'input')
    range.type='range';range.min='0';range.max=String(d.last_ms);range.step='50'
    range.setAttribute('aria-label','选择 50 ms 原始帧')
    range.oninput=()=>select(Number(range.value))
    const next=button(transport,'下一拍',()=>select(ms+50))
    const play=button(transport,'播放所选帧',()=>jump(ms),'primary')
    play.dataset.queuePlay=''
    const info=create(plot,'div',null,'queue-now')
    const links=events(tools,main,d,jump)
    const title=create(main,'h3')
    const readout=create(main,'div',null,'queue-readout')
    const fields=names.map((name,k)=>{
      const cell=create(readout,'div')
      create(cell,'span',labels[k])
      const b=create(cell,'b')
      b.dataset.queueField=name
      return b
    })
    sources(create,main,d)
    const paint=chart(canvas,d,select)
    function select(t){
      if(!tick(t,d.last_ms))return
      ms=t
      const r=d.samples[t/50],light=root.dataset.queueTheme==='light'
      theme.textContent=light?'深色':'浅色'
      theme.setAttribute('aria-label','切换到'+theme.textContent+'面板')
      range.value=String(ms);range.setAttribute('aria-valuetext',time(ms))
      prev.disabled=ms===0;next.disabled=ms===d.last_ms
      cursor.dataset.queueCursor=String(ms)
      cursor.textContent=time(ms)+' / '+time(d.last_ms)
      title.textContent='原始帧 · '+time(ms)+' · 50 ms 间隔'
      readout.dataset.queueMs=String(ms)
      fields.forEach((b,k)=>{
        b.dataset.queueRaw=JSON.stringify(r[k])
        b.title=names[k]+' = '+b.dataset.queueRaw
        b.textContent=format(r[k],k)
      })
      lanes.forEach(([k,,dark,bright],i)=>{
        values[i].textContent=format(r[k],k)
        values[i].parentNode.style.color=light?bright:dark
      })
      for(const link of links)link.setAttribute('aria-current',String(Number(link.dataset.queueAt)===ms))
      const signal=w.permit?
        '发送 '+format(r[21])+' · 输入 '+format(r[22])+' · LD 许可 '+format(r[19])+' · 回显 '+format(r[23]):
        '左借 '+format(r[15])+' · 右借 '+format(r[16])+' · 超车 '+format(r[17])
      info.textContent='前车停因 '+format(r[26])+' · 停驶 '+format(r[24],24)+' · 复核 '+format(r[25])+
        '　｜　'+signal+'　｜　反馈 '+format(r[28])+(ms===0?'（初始未评估）':'')+' · C1 停稳 '+format(r[13])
      paint(ms,light)
    }
    select(ms)
  }
  function link(tools,parent,run,open){
    const {M,dialog,button,request,create}=tools
    const meta=M.info(run)
    const action=button(parent,'停因与路权',async()=>{
      const {root,main,message}=dialog('product-queue-review','停因与路权 · 位置 '+meta.slot,
        '工程复核 · '+run.ego+' · '+run.run_id.slice(0,12)+' · 50 ms')
      root.dataset.queueTheme='dark'
      message.textContent='正在核对实录原件、路权回执和逐帧控制…'
      let busy=false
      async function read(){
        const result=await request('/api/p2/report')
        check(Array.isArray(result?.runs),'未取得工程报告')
        const matches=result.runs.filter(r=>r?.run_id===run.run_id)
        check(result.engineering===true&&matches.length===1&&!window.t100P2.checkRun(run,matches[0]),
          '工程报告缺失、重复或与所选运行不符')
        const d=await request('/api/p2/queue-review?run_id='+encodeURIComponent(run.run_id))
        return verify(d,run,matches[0],meta)
      }
      function missing(e){
        if(!root.open)return
        root.removeAttribute('data-queue-verified');main.replaceChildren()
        create(main,'h3','停因与路权原件核验未完成','p2-attention')
        create(main,'p',String(e?.message||'无法核验'))
        message.textContent='本面板未开放播放定位，原报告和播放列表保留。'
      }
      try{
        const data=await read()
        if(!root.open)return
        async function jump(t){
          if(!root.open||busy||root.dataset.queueVerified!==run.run_id)return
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
        render(tools,root,main,data,jump)
        root.dataset.queueVerified=run.run_id
        message.textContent=data.clause+' · 选择曲线或滑块查看逐帧数据，点击事件时刻播放。工程实录不计正式验收。'
      }catch(e){missing(e)}
    })
    action.dataset.queueRun=run.run_id
    return action
  }
  return {verify,link}
})()
