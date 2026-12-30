'use strict'

// The engineering pause is an observed interval, never a waiting-time allowance.
window.t100SpeedTimeline=(()=>{
  const modes={
    'P2-speed-native-v1':['全程原速','envelope.v1',1,null],
    'P2-speed-capped-v1':['全程限速','envelope.capped.v1',1,null],
    'P2-speed-switch-v1':['恢复时切换限速','envelope.capped.v1',2,'switched'],
    'P2-speed-reject-v1':['切换被拒，沿用原实例','envelope.v1',1,'retained']
  }
  const isHash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)
  const tick=t=>Number.isSafeInteger(t)&&t>=0&&t%50===0
  function verify(item,run,meta){
    const need=(ok,why)=>{if(!ok)throw Error(why)}
    const id=run.run_id,p=item.evidence?.speed_pause,review=item.evidence?.review
    const grade=item.metrics?.wait,events=item.obligations?.events,marks=item.evidence?.events
    const profile=run.speed_profile
    need(/^[0-9a-f]{32}$/.test(id)&&item.run_id===id&&run.status==='complete'&&run.first_ms===0&&
      run.speed_review===true&&run.engineering===true&&meta?.acceptance===false&&meta?.complete===true&&
      meta.layer==='新增'&&meta.version==='P2.0.0'&&meta.controller_version==='C1.0.0'&&
      meta.ego===run.ego&&run.ego==='Ego_001'&&item.layer==='新增'&&item.complete===true&&
      item.engineering===true&&item.passed===false&&item.recomputed===true&&
      !item.scope_issue&&!item.condition_issue&&!item.receipt_issue&&!run.condition_issue&&
      ['slot','repeat','case_id','condition_hash'].every(k=>meta[k]!=null&&meta[k]===item[k])&&
      Object.hasOwn(modes,profile)&&profile===item.supplement&&profile===events?.profile&&events.engineering===true,
      '录制与工程试验身份不符')
    need(review?.mode==='engineering-only'&&isHash(review.freeze_sha256)&&
      isHash(review.sources?.['speed_pause.py'])&&isHash(review.sources?.['assessment.py'])&&
      ['manifest.json','sdk.blocks','history.db','route.json','sdk-members.json','sdk-execution.json','audit.json']
        .every(k=>isHash(item.evidence.archive?.[k])),'实录或复算器摘要缺失')
    need(p?.verified===true&&p.engineering===true&&p.credit_ms===0&&p.clock==='sim_ms'&&p.run_id===id&&
      p.profile===profile&&p.cause==='lp_speed_handover'&&p.planner_build_sha256===meta.build&&isHash(meta.build)&&
      isHash(p.case_sha256)&&p.case_sha256===review.case_sha256&&p.worker_generation===1&&
      p.prior_grant===2&&p.revoked_grant===3&&p.resume_grant===4&&events.prior_grant===3&&events.current_grant===4,
      p?.verified===false&&p.reason||'暂停、授权或版本来源缺证')
    const instances=[p.planner_instance,p.worker_instance,p.controller_instance]
    need(instances.every(x=>typeof x==='string'&&x.split('/')[0]===id&&/^[a-f0-9]{32}\/[1-9]\d*\/[1-9]\d*$/.test(x))&&
      new Set(instances.map(x=>x.split('/')[1])).size===3,'实装进程身份不一致')
    const [mode,speed,instance,handover]=modes[profile]
    need(p.resume_instance===instance&&p.resume_speed===speed&&p.handover===handover&&
      (handover===null?!events.handover:events.handover?.outcome===handover&&
        events.handover.worker_instance===p.worker_instance&&events.handover.active?.instance===instance),
      '试算与实际采用的速度实例不符')
    const a=p.pause_ms,b=p.first_zero_ms,c=p.first_c1_stopped_ms,d=p.nav_held_ms,
      e=p.first_resume_ms,f=p.first_resume_applied_ms,g=p.first_motion_over_005_ms
    need([a,b,c,d,e,f,g,run.last_ms].every(tick)&&a===5000&&a<b&&c===b+1000&&d===c+50&&e===d+50&&
      f===e+50&&g>=f&&g+50<=run.last_ms&&run.frame_count===run.last_ms/50+1&&
      events.pause_ms===a&&events.held_ms===d&&events.resume_ms===e&&events.measured_resume_ms===g&&
      marks?.command===a&&marks.c1_stopped===c&&marks.resumed===g&&marks.arrived===run.last_ms&&
      p.deceleration_ms===b-a&&p.standstill_confirmation_ms===c-b&&p.receipt_to_held_ms===d-c&&
      p.held_to_resume_ms===e-d&&p.response_ms===g-e&&p.motion_threshold_mps===.05,
      '暂停、停稳和复行的时间顺序或原始帧缺证')
    need(p.raw_wait_ms===e-a&&p.intervals===(e-a)/50&&grade?.value===p.raw_wait_ms/1000&&grade.unit==='s'&&
      grade.samples===run.frame_count-1&&grade.ms===run.last_ms&&['缺证','失败'].includes(grade.verdict)&&
      typeof grade.reason==='string'&&grade.reason&&typeof item.verdict==='string'&&item.verdict.startsWith('工程实录 · '),
      '原等待指标、判定或区间长度不一致')
    const rows=[
      ['发出暂停',a,'NAV 撤回行驶授权，开始受控制动'],
      ['首次实速为零',b,'制动历时 '+(b-a)+' ms，等待停稳确认'],
      ['C1 确认停稳',c,'实测连续静止 '+(c-b)+' ms'],
      ['NAV 进入保持',d,'收到上一帧的停稳回执，继续制动'],
      ['恢复授权',e,'C1 拒绝旧轨迹头，接收实例 '+instance+' 的新轨迹'],
      ['首次施加',f,'实际控制来自恢复拍的 C1 回执'],
      ['实速超过 0.05 m/s',g,'下一帧仍高于该值，距恢复 '+(g-e)+' ms']
    ]
    return {mode,rows,grade,p,review}
  }
  function link(tools,parent,run,open){
    const {ui,M,create,button,dialog,details,request}=tools
    if(ui.historical||run?.speed_review!==true||!Object.hasOwn(modes,run.speed_profile))return
    const meta=M.info(run)
    const action=button(parent,'速度暂停时序',async()=>{
      const {root,main,message}=dialog('product-speed-timeline','速度暂停时序',
        '工程复算 · '+meta.ego+' · '+run.run_id.slice(0,12)+' · 仅查看原始录制')
      message.textContent='正在核对逐帧实录与原始评估…'
      async function read(){
        const data=await request('/api/p2/report')
        const matches=data.runs.filter(row=>row.run_id===run.run_id)
        if(data.engineering!==true||matches.length!==1||window.t100P2.checkRun(run,matches[0]))
          throw Error('报告没有唯一匹配的工程录制')
        const item=matches[0]
        const timeline=verify(item,run,meta)
        const identity=JSON.stringify([timeline,item.evidence.archive,item.verdict,item.reason])
        return {item,timeline,identity}
      }
      function missing(error){
        if(!root.open)return
        root.removeAttribute('data-speed-verified')
        main.replaceChildren()
        create(main,'h3','暂停时序缺证','p2-attention')
        create(main,'p',String(error.message||'未取得可核对的实录'))
        message.textContent='无法从此处定位，原始评估和回放入口保留。'
      }
      try{
        const {item,timeline,identity}=await read()
        if(!root.open)return
        const {mode,rows,grade,p,review}=timeline
        const summary=create(main,'section',null,'p2-speed-summary')
        for(const [label,value] of [['试验方式',mode],['原始等待 · '+grade.verdict,M.time(p.raw_wait_ms)],
          ['恢复至实速过阈值',p.response_ms+' ms']]){
          const group=create(summary,'div')
          create(group,'small',label)
          create(group,'strong',value)
        }
        create(main,'p','原判 '+item.verdict+'。'+grade.reason+'。试验暂停不抵扣，抵扣量 0 ms。','p2-attention')
        const list=create(main,'ol',null,'p2-speed-ticks')
        let busy=false
        for(const [title,ms,hint] of rows){
          const li=create(list,'li')
          const jump=button(li,M.time(ms),async()=>{
            if(busy)return
            busy=true
            message.textContent='正在复核原件…'
            try{
              const fresh=await read()
              if(!root.open)return
              if(fresh.identity!==identity)throw Error('复算结果或原件已变化，请重新核对')
              root.close()
              await open(ms)
            }catch(error){
              if(!root.open)throw error
              missing(error)
            }finally{busy=false}
          })
          jump.dataset.speedMs=String(ms)
          jump.setAttribute('aria-label','定位'+title+' '+M.time(ms))
          create(li,'strong',title)
          create(li,'span',hint)
        }
        details(main,'原始时序、等待指标和来源摘要',{timeline:p,wait:grade,review,archive:item.evidence.archive})
        message.textContent='仿真时间 · 点击时刻定位并暂停。工程实录不计正式验收。'
        root.dataset.speedVerified=run.run_id
      }catch(error){missing(error)}
    })
    action.dataset.speedRun=run.run_id
    return action
  }
  return {verify,link}
})()
