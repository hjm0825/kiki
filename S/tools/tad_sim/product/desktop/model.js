'use strict'

// The launcher chooses one schema for the entire process. Never reinterpret old frames
// as evidence of a newly delivered algorithm.
window.t100ProductModel = (() => {
  const key = 'p2_mvp'
  const info = run => run?.snapshot?.[key]
  const modules = Object.freeze({task:'任务管理',navigation:'NAV 导航',operation:'作业管理',map:'路网地图',
    gp:'GP 全局规划',ld:'LD 场景约束',lp:'LP 行为与轨迹',control:'C1 执行控制',perception:'感知输入'})
  const statuses = Object.freeze({
    idle:'空闲',preparing:'准备中',running:'执行中',stopping:'正在停车',held:'已暂停',arrived:'已到达',
    waiting:'等待中',cancelled:'已取消',cancelling:'正在取消',rejected:'拒绝',fault:'故障',active:'生效',
    released:'已解除',pending:'等待确认',confirmed:'已确认',accepted:'已受理',applied:'已执行',
    stop_mode:'停车方式',world:'场景变化',navigation:'导航请求',committed_waiting_for_control:'等待控制',invalidated:'已失效',KEEP:'保持',loaded:'已载入',planned:'已规划',completed:'已完成',not_requested:'未请求',observed:'已观测',
    navigating:'导航中',tracking:'跟踪中',evaluated:'已评估',braking:'制动中',AVOID:'绕障',FOLLOW:'跟踪',STOP:'停车',latched:'锁定',cleared_held:'停因已解除，保持停车',
    input_lost:'输入中断，禁止运动',source_restored_locked:'输入恢复，等待人工确认',
    awaiting_user_approval:'等待改路授权',awaiting_approval:'等待改路授权',
    operator_rejected_route:'用户已拒绝候选',new_route_waiting_for_control:'新路线等待 C1 确认',
    stop:'停车',follow:'跟踪',avoid_left:'左绕',avoid_right:'右绕',invalid:'无效',missing:'缺测'
  })
  const tick = t => Number.isSafeInteger(t) && t >= 0
  const time = t => tick(t) ? (t / 1000).toFixed(3)+' s' : '时间缺测'
  const val = v => v == null || v === '' ? '缺测' : typeof v === 'object' ? JSON.stringify(v) : String(v)
  const state = v => Object.prototype.hasOwnProperty.call(statuses, v) ? statuses[v] : val(v)
  const measure = (n,unit,digits=2) => Number.isFinite(n) ? n.toFixed(digits)+' '+unit : '缺测'
  const valid = (m,t) => m && typeof m === 'object' && typeof m.state === 'string' && !!m.state &&
       tick(m.source_ms) && tick(t) && m.source_ms <= t
  function moduleIssue(entry,ctx,key){
    if(!entry)return '缺测'
    if(!valid(entry,ctx?.t))return '时间或状态缺证'
    if(!entry.instance||entry.instance!==ctx.run)return '实例缺证或不符'
    const version=key==='control'?ctx.meta.controller_version:ctx.meta.version
    if(!version||entry.version!==version)return '版本缺证或不符'
    return ''
  }
  function candidates(runs,id){
    const matches=runs.filter(r=>r.run_id===id)
    if(matches.length!==1)return []
    const base=matches[0], a=info(base)
    if(base.status!=='complete'||base.condition_issue||a?.layer==='新增'||a?.complete!==true||!base.snapshot?.bundle_id)return []
    return runs.filter(r=>{
      const b=info(r)
      return r.run_id!==id&&r.status==='complete'&&!r.condition_issue&&r.baseline_id===id&&b?.complete===true&&a.layer===b.layer&&
        runs.filter(x=>x.run_id===r.run_id).length===1&&
        base.snapshot.bundle_id===r.snapshot?.bundle_id&&
        ['condition_hash','controller_version','case_id','repeat','ego'].every(k=>a[k]&&a[k]===b[k])
    })
  }
  function audit(item,error){
    const result=val(item.verdict||item.status)
    const comparable=item.comparison
    const violation=item.safety?.violation===true||item.safety?.observed===true
    const uncertain=!!item.safety&&(item.safety.known!==true||typeof item.safety.observed!=='boolean')
    const eligible=!error&&!item.scope_issue&&item.layer!=='新增'&&!item.supplement&&comparable?.eligible===true&&!!comparable.baseline_id&&item.complete===true&&
      comparable.baseline_id!==item.run_id&&comparable.candidate_id===item.run_id&&
      !item.condition_issue
    const paired=eligible&&Array.isArray(comparable.metrics)?comparable.metrics:[]
    const accepted=!error&&!item.scope_issue&&!item.receipt_issue&&item.complete===true&&item.engineering===false&&!item.condition_issue&&!violation&&
      item.passed===true&&result==='符合'&&item.safety?.known===true&&item.safety.observed===false&&
      Array.isArray(item.findings)&&item.findings.length===0
    const text=[item.slot,item.reason,item.status,result,item.label,item.run_id,item.case_id,item.condition_issue,
      item.layer,item.supplement,item.scope_issue,item.receipt_issue,
      ...(Array.isArray(item.rejections)?item.rejections.map(x=>[x.op,x.reason,x.request].join(' ')):[]),
      ...(Array.isArray(item.findings)?item.findings.map(x=>[x.kind,x.reason].join(' ')):[])]
      .filter(Boolean).join(' ')
    const verdict=violation?'安全违规':error&&item.complete||result==='符合'&&!accepted?'缺证':result
    return {accepted,text,verdict,paired,eligible,violation,uncertain,
      note:comparable?.reason||item.condition_issue||(!eligible?'缺少关联与同条件证据':'')}
  }
  function reportFlags(item,error){
    const a=audit(item,error), kinds=new Set()
    for(const value of [item.status,item.verdict,a.verdict,...(Array.isArray(item.findings)?
          item.findings.map(x=>x?.kind):[])]){
      for(const kind of String(value||'').split('·'))kinds.add(kind.trim())
    }
    const has=(...names)=>names.some(n=>kinds.has(n))
    const refusal=!error&&item.complete===true&&!item.receipt_issue&&Array.isArray(item.rejections)&&
      item.rejections.some(x=>x?.status==='rejected'&&x.run_id===item.run_id&&
        x.request&&x.receipt&&x.reason&&tick(x.source_ms)&&x.source_ms%50===0&&
        tick(x.requested_ms)&&x.requested_ms<=x.source_ms&&x.trigger_sha256&&
        x.trigger_sha256===item.evidence?.archive?.['trigger.json'])
    return {
      '全部':true,
      '失败':a.violation||has('失败','未通过','不通过','fail','failed','安全违规'),
      '未触发':has('未触发','not_triggered'),
      '不可比':!!item.condition_issue||has('不可比','条件不同','incomparable')||!!item.comparison&&!a.eligible,
      '无完整实录':!!error,
      '能力缺口':item.layer==='能力缺口'||has('不支持','能力缺口','unsupported'),
      '安全异常':a.violation||has('安全违规'),
      '出现退化':a.paired.some(m=>m.verdict==='退化'),
      '新增通过':a.eligible&&item.comparison?.new_pass===true,
      '缺证':a.uncertain||has('缺证','证据不足','无完整录制','未完整录制')||
        !!item.scope_issue||!!item.receipt_issue||!!error&&item.complete===true,
      '未执行':has('未执行','尚未派发'),
      '中断':has('录制中断','执行中断','中断','interrupted'),
      '被拒绝':refusal||has('拒绝','被拒绝','rejected'),
      '工程实录':item.engineering===true&&item.complete===true&&!error,
      '新增专项':item.layer==='新增'||!!item.supplement
    }
  }
  function context(packet,record){
    if(!record?.run_id||!info(record)||!packet?.frame?.p2)return null
    const f=packet.frame, p=f.p2, ctx=p.context||{}, meta=info(record)
    if(ctx.task!==record.run_id||f.sim_ms!==packet.sample_ms||!tick(f.sim_ms)||p.case_id!==meta.case_id||
       (meta.ego&&ctx.ego!==meta.ego)||(record.ego&&ctx.ego!==record.ego))return null
    return {f,p,t:f.sim_ms,meta,run:record.run_id,ego:ctx.ego,product:p.product||{},speedProfile:record.speed_profile,
      live:!!record.p2_live,following:!!record.following,geometry:record.snapshot.ego_geometry,
      operatorUntil:record.p2_live&&record.following?packet.operatorUntil:0,
      native:packet.native}
  }
  function blockageTime(entry,ctx){
    const source=ctx?.p?.context,r=ctx?.product?.reroute
    if(!entry||!source||!r||ctx.live||!tick(ctx.t)||r.source_ms!==ctx.t||
       !tick(source.epoch)||!tick(source.map)||entry.map!==source.map||source.task!==ctx.run||
       !tick(entry.detected_ns)||entry.detected_ns%50000000!==0||entry.detected_ns/1e6>ctx.t||
       typeof entry.id!=='string'||entry.id!==ctx.run+'/'+source.epoch+'/'+entry.evidence||
       typeof entry.evidence!=='string'||!entry.evidence||!Array.isArray(r.active)||
       r.active.filter(v=>v?.id===entry.id).length!==1||!r.active.includes(entry))return null
    return entry.detected_ns/1e6
  }
  function constraints(product,t){
    const raw=product?.constraints
    const consistent=Array.isArray(raw)
    const active=[], released=[], unknown=[]
    for(const entry of consistent?raw:[]){
      if(!valid(entry,t)||!['active','released'].includes(entry.state))unknown.push(entry)
      else (entry.state==='active'?active:released).push(entry)
    }
    const limits=active.map(c=>c.limit_mps).filter(x=>Number.isFinite(x)&&x>=0)
    return {known:consistent, active, released, unknown, minimum:limits.length?Math.min(...limits):null}
  }
  function checkedDispatch(reply,live){
    if(!reply?.binding||!/^[a-f0-9]{32}$/.test(reply.run_id)||reply.status!=='accepted'||
       live?.run?.run_id!==reply.run_id||live.run.status!=='recording')return null
    const ctx=context(live.packet,{...live.run,p2_live:true,following:true})
    if(!ctx||ctx.ego!=='Ego_001')return null
    const {meta}=ctx,b=reply.binding
    if(meta.slot!==b.slot||meta.repeat!==(b.slot-1)%3+1||meta.condition_hash!==b.cid||
       live.run.snapshot.bundle_id!==b.bundle_id||meta.build!==b.program||
       meta.acceptance!==false||meta.version!=='P2.0.0'||meta.controller_version!=='C1.0.0')return null
    return ctx
  }
  function receipt(body,reply){
    if(!reply||reply.request_id!==body.request_id||reply.action!==body.action||
       (!['start','rerun'].includes(body.action)&&reply.run_id!==body.run_id)||
       !['pending','accepted','rejected','applied'].includes(reply.status)||
       !tick(reply.source_ms)||typeof reply.reason!=='string'||!reply.reason.trim()||
       (['pause','resume','cancel','freeze','unfreeze','step','preview_pedestrian','undo_pedestrian','reroute_accept','reroute_reject','confirm','reset'].includes(body.action)&&(
          reply.source_ms%50!==0||reply.status!=='rejected'&&reply.source_ms<body.at_ms)))
      throw Error('操作与回执身份、来源时刻或状态不符，结果未知')
    if(['preview_pedestrian','undo_pedestrian'].includes(body.action)&&reply.status==='applied'){
      const preview=body.action==='preview_pedestrian'
      if(reply.source_ms!==body.at_ms||reply.phase!==(preview?'previewed':'withdrawn')||
         reply.preview_id!==(preview?body.request_id:body.payload.preview_id)||reply.edit_result)
        throw Error('预览状态或撤销对象错配')
    }
    if(['freeze','unfreeze','step'].includes(body.action)&&reply.status==='applied'){
      const samples=reply.samples_ms
      const count=body.action==='step'?(body.payload.steps??body.payload.duration_ms/50):0
      if(!Array.isArray(samples)||samples.length!==count||samples.some((t,i)=>t!==body.at_ms+(i+1)*50)||
         body.action==='step'&&reply.source_ms!==samples[samples.length-1]||
         body.action==='unfreeze'&&reply.source_ms!==body.at_ms+50)
        throw Error('世界回读与请求的实际步数或时刻不匹配')
    }
    return reply
  }
  function confirmedStop(ctx){
    const p=ctx?.p,control=p?.control?.receipt,header=control?.header,permission=p?.decision?.permission
    const c=p?.context
    if(!c||!permission||control?.accepted!==true||!header||!tick(ctx.t)||header.stamp_ms!==ctx.t||
       header.instance!==ctx.run||c.task!==ctx.run||c.ego!==ctx.ego||
       !tick(permission.grant)||control.grant!==permission.grant)return null
    const fields=Object.keys(c)
    for(const source of [header.context,permission.context]){
      if(!source||fields.length!==Object.keys(source).length||fields.some(k=>source[k]!==c[k]))return null
    }
    return typeof control.stopped==='boolean'?control.stopped:null
  }
  function canUse(action,ctx,actions){
    if(!actions?.includes(action))return '仿真适配器未开放此操作'
    if(action==='start'||action==='check')return ctx?.live&&!ctx.ended?'请先结束当前仿真':''
    if(!ctx?.live||ctx.ended)return '仅实况可执行，回放不会下发操作'
    if(!ctx.following)return action==='freeze'?'':'请先返回实时'
    const world=ctx.product.freeze
    if(['pause','resume','cancel','freeze','reroute_accept','reroute_reject','reset','confirm'].includes(action)&&
       (!Number.isFinite(ctx.operatorUntil)||performance.now()>=ctx.operatorUntil))
      return '画面已过期或实况未确认，请等待新帧'
    if(['pause','resume','cancel'].includes(action)){
      if(world&&world.frozen!==false)return '全场冻结或世界回读待核，请先恢复仿真'
      const permit=ctx.p?.decision?.permission
      if(!permit||!['running','stopping','held'].includes(permit.phase))return '导航不在可操作阶段'
      if(action==='pause'&&permit.phase!=='running')return '导航已在制动或暂停'
      if(action==='resume'&&(permit.phase!=='held'||permit.move!==false||confirmedStop(ctx)!==true))
        return '请等待 NAV 与 C1 停稳回执'
    }
    if(['reroute_accept','reroute_reject','reset','confirm'].includes(action)){
      if(world?.frozen!==false||world.run_id!==ctx.run||world.epoch!==ctx.p?.context?.epoch||
          !tick(world.revision)||!world.revision||!tick(world.source_ms)||world.source_ms>ctx.t)
        return '请先恢复全场仿真并核对当前状态'
      if(!ctx.product.operator_actions?.includes(action))return '本次条件未开启人工处置演练'
    }
    const f=ctx.product.fault,r=ctx.product.reroute
    if(/^reroute_/.test(action)&&!(r?.state==='pending'&&r.source_ms===ctx.t&&r.candidate_id!=null&&r.revision!=null&&
      tick(r.expires_ms)&&r.expires_ms>ctx.t))return '本次改路申请缺失、已变化或已过期'
    if(['reset','confirm'].includes(action)&&!(f?.id!=null&&f.source_ms===ctx.t&&f.level===(action==='reset'?4:3)&&
      f.clearable===true))return '故障等级、编号或解除条件不符'
    if(['preview_pedestrian','undo_pedestrian'].includes(action)){
      if(world?.can_edit!==true||ctx.product.operator_actions?.length)return '本次运行未开放行人编辑'
      if(action==='preview_pedestrian'&&world.draft)return '请先撤销已有预览或步进应用'
      if(action==='undo_pedestrian'&&!world.draft)return '当前没有可撤销的预览'
    }
    if(['freeze','unfreeze','step','preview_pedestrian','undo_pedestrian'].includes(action)&&(
      world?.frozen!==(action!=='freeze')||world.run_id!==ctx.run||world.epoch!==ctx.p?.context?.epoch||
      !tick(world.revision)||!world.revision||!tick(world.source_ms)||world.source_ms>ctx.t||
      world.frozen&&world.source_ms!==ctx.t))return '整场冻结状态不符或证据缺失'
    return ''
  }
  function related(ctx){
    if(!ctx)return []
    const {f,p,product,t}=ctx
    const entries=[
      ['场景输入',product.events,'事件与实际生效记录'],
      ['感知输入',product.perception,'算法输入'],
      ['LD 场景约束',product.ld,'算法输出'],
      ['LP 行为与轨迹',product.lp,'算法输出'],
      ['C 执行控制',product.control,'控制与回执'],
      ['车辆实际响应',product.response,'S 实测']
    ]
    return entries.map(([label,data,source])=>{
      const key=Object.keys(modules).find(k=>product[k]===data)
      const values=(Array.isArray(data)?data:[data]).filter(item=>valid(item,t)&&(!key||!moduleIssue(item,ctx,key)))
      const stages=values.map(v=>({...v,event_id:v.event_id??(label==='场景输入'?v.id:null)}))
      const raw=label==='车辆实际响应'?{speed:f.speed,acceleration:f.acceleration,jerk:f.jerk,
        sim_ms:t,control:f.control,vehicle_response:data}:data
      return {label,source,stages,raw}
    })
  }
  function relatedTime(first,second){
    if(first?.event_id==null||first.event_id===''||second?.event_id!==first.event_id||
      !tick(first.source_ms)||!tick(second.source_ms)||first.source_ms>second.source_ms)return null
    return second.source_ms-first.source_ms
  }
  function runtimeInfo(ctx){
    const d=ctx?.p?.decision, raw=d?.product, installed=ctx?.product?.installation
    const comp=raw?.composition, feedback=raw?.feedback
    if(!installed&&!comp&&!feedback)return null
    const task=ctx.run, stamp=ctx.t*1e6, permit=d?.permission
    const broken=reason=>({issue:reason,installed,comp,feedback})
    const same=c=>!!c&&!!ctx.p.context&&Object.keys(c).length===Object.keys(ctx.p.context).length&&
      Object.entries(c).every(([k,v])=>v===ctx.p.context[k])
    const peer=(id,pid)=>typeof id==='string'&&id.split('/').length===3&&id.split('/')[0]===task&&
      Number.isSafeInteger(pid)&&pid>1&&id.split('/')[1]===String(pid)&&/^[1-9][0-9]*$/.test(id.split('/')[2])
    if(!tick(ctx.t)||ctx.p.context?.task!==task||!same(permit?.context)||
       !peer(installed?.planner_instance,ctx.p.planner_pid))return broken('规划实例或当前任务缺证')
    if(d.origin==='independent_guard')return broken('独立保护接管，本拍无可采用的插件解')
    if(!comp||comp.planner_instance!==installed.planner_instance||
       (ctx.t>0&&!peer(comp.controller_instance,ctx.p.control?.diagnostics?.controller_pid)))
      return broken('缺少匹配的规划或控制进程')
    // A planning publication can coexist with a rejected command or a safety stop.
    const seq=ctx.t/50+1, current=ctx.p.control?.receipt, head=current?.header
    const diag=ctx.p.control?.diagnostics
    const controlVerified=current?.accepted===true&&current.grant===permit.grant&&same(head?.context)&&
      head.source==='c1'&&head.instance===task&&head.stamp_ms===ctx.t&&head.sequence===seq&&
      tick(head.expires_ms)&&head.expires_ms>ctx.t&&diag?.request_seq===seq&&
      diag.lease_received===true&&diag.lease_reason==='accepted'&&diag.lease_enabled===permit.move&&
      diag.authority_phase===permit.phase&&diag.authority_reason===permit.reason&&
      Number.isSafeInteger(diag.controller_pid)&&diag.controller_pid>1
    const control={accepted:controlVerified,rejected:current?.accepted===false,
      confirmed:controlVerified&&ctx.f?.failed==='',failed:ctx.f?.failed}
    const a=comp.active, trial=comp.trial, attempt=comp.attempt, sent=comp.published
    if(typeof sent!=='boolean'||sent!==!!d.trajectory||sent&&(!a||!permit.move||!d.validation?.ok))
      return broken('发布标记、轨迹或运动许可不符')
    if(trial&&(trial.trial!==true||trial.stamp_ns!==stamp||!same(trial.context)))
      return broken('试算与本拍不符')
    // A revoked grant may remain on a same-frame attempt. It cannot be adopted.
    if(attempt&&(attempt.trial!==false||attempt.stamp_ns!==stamp||!same(attempt.context)))
      return broken('求解尝试与本拍不符')
    if(a&&(!attempt||attempt.status?.ok!==true||
      !['instance','cycle','observation','grant','state','behavior','path','speed','path_used','speed_used']
        .every(k=>a[k]===attempt[k])))return broken('已采用的组合缺少对应的本拍求解记录')
    const changed=comp.handover, option=installed.resume_speed, worker=raw.lp_instance
    let speed=installed.plugins?.speed
    const profile=ctx.speedProfile
    if(profile||option||changed||speed?.id==='envelope.capped.v1'){
      const mode=/^P2-speed-(native|capped|switch|reject)-v1$/.exec(profile)?.[1]
      if(!mode||!!option!==(mode==='switch'||mode==='reject')||
         speed?.id!==(mode==='capped'?'envelope.capped.v1':'envelope.v1')||
         option&&installed.resume_minimum_m!==(mode==='reject'?80:0))
        return broken('速度专项与启动记录不符')
      const witness=raw.lp_process_observed
      if(!worker||worker.online!==true||!peer(worker.worker_instance,worker.pid)||
         worker.worker_instance!==task+'/'+worker.pid+'/'+worker.start_ticks||
         worker.parent!==ctx.p.planner_pid||worker.task!==task||worker.stage!==ctx.p.context.stage||
         worker.route!==ctx.p.context.route||worker.slot_clock_ms!==ctx.t||
         !/^[a-f0-9]{64}$/.test(installed.planner?.build_sha256)||
         worker.planner_sha256!==installed.planner.build_sha256||
         (attempt&&(worker.reply_seq!==seq||attempt.cycle!==seq||attempt.observation!==seq||
           raw.lp?.source_ns!==stamp||raw.lp.observation_sequence!==seq||raw.lp.accepted!==true||
           raw.lp.speed_algorithm!==attempt.speed_used||raw.lp.path_algorithm!==attempt.path_used))||
         witness?.same_image!==true||witness.pid!==worker.pid||witness.parent!==worker.parent||
         witness.start_ticks!==worker.start_ticks)return broken('独立 LP 的进程、路线或时刻与启动记录不符')
      if(option){
        if(speed?.id!=='envelope.v1'||option.id!=='envelope.capped.v1'||option.api!=='p2.speed/1'||
           option.version!=='1'||!Number.isFinite(installed.resume_minimum_m)||
           ![0,80].includes(installed.resume_minimum_m))return broken('候选插件或启用条件未绑定')
        if(worker.last_active_instance===2){
          if(worker.last_trial_speed!==option.id||worker.last_trial_instance!==2||
             worker.last_trial_activation_failure!==''||installed.resume_minimum_m!==0)
            return broken('缺少切换实例的独立试算回执')
          speed=option
        }
      }
      if(!speed||worker.speed!==speed.id||!/^([a-f0-9]{64})$/.test(speed.parameters_sha256)||
         worker.speed_parameters_sha256!==speed.parameters_sha256||
         (attempt&&(attempt.instance!==worker.last_active_instance||attempt.speed!==speed.id||
          attempt.speed_used&&attempt.speed_used!==speed.id)))return broken('实装速度算法或参数与 LP 回执不符')
      if(changed){
        const receipt=ctx.p.input?.receipt, stopped=ctx.p.input?.stationary_ms
        const sameTrial=(x,y)=>!!x&&!!y&&Object.keys(x).length===Object.keys(y).length&&
          Object.entries(x).every(([k,v])=>k==='context'?same(v)&&same(y[k]):
            k==='status'?v?.ok===y[k]?.ok&&v?.reason===y[k]?.reason:v===y[k])
        if(!option||!trial||!a||!sent||!sameTrial(changed.candidate,trial)||
           changed.previous_speed!==installed.plugins.speed.id||changed.previous_grant!==receipt?.grant||
           receipt?.stopped!==true||receipt?.accepted!==true||!tick(stopped)||stopped<1000||
           changed.stationary_ns!==stopped*1e6||receipt.grant>=permit.grant||
           trial.previous_instance!==1||trial.instance!==2||trial.grant!==permit.grant||
           trial.speed_used!==option.id||trial.speed!==option.id||worker.last_trial_speed!==option.id||
           worker.last_trial_instance!==2||worker.last_trial_seq!==ctx.t/50+1||
           !(worker.last_trial_peak_mps>0&&worker.last_trial_peak_mps<=.6000001))
          return broken('停稳、授权交接或独立试算依据缺失')
        const activated=changed.outcome==='switched'&&a.instance===2&&a.state==='activated'&&
          trial.state==='prepared'&&trial.status?.ok===true&&speed.id===option.id
        const retained=changed.outcome==='retained'&&a.instance===1&&a.state==='continued'&&
          trial.state==='rejected'&&trial.status?.ok===false&&trial.status?.reason==='capped_initialization_distance'&&
          worker.last_trial_activation_failure===trial.status.reason&&installed.resume_minimum_m===80&&
          speed.id===changed.previous_speed
        if(!activated&&!retained)return broken('候选启用或旧插件复核结果与实装不符')
      }else if(option&&worker.last_trial_instance===2&&worker.last_trial_seq===ctx.t/50+1){
        return broken('交接拍没有对应的切换记录')
      }
    }
    if(a&&(permit.move!==true||!same(a.context)||a.stamp_ns!==stamp||a.trial!==false||a.grant!==permit.grant||
      !a.status?.ok||!['continued','activated'].includes(a.state)||
      typeof a.speed!=='string'||a.speed!==speed?.id||
      !['behavior','path'].every(k=>typeof a[k]==='string'&&a[k]===installed.plugins?.[k]?.id)))
      return broken('运行组合与当前任务、授权或载入身份不符')
    const sources=[['map','地图'],['gp','GP'],['ld','LD'],['lp','LP'],['c1','C1']]
    const tracks=feedback?.tracks
    const prior=ctx.p.input?.receipt, previous=prior?.header
    const present=feedback?.evaluated===true&&same(feedback.context)&&
      prior?.accepted===true&&feedback.grant===prior.grant&&same(previous?.context)&&
      previous.source==='c1'&&previous.instance===task&&Array.isArray(tracks)&&tracks.length===10
    function matches(item){
      if(!Number.isSafeInteger(item.sequence)||item.sequence<1||!item.reference)return false
      if(item.source==='c1')return item.sequence===previous.sequence&&item.reference===String(prior.grant)&&
        item.source_ns===previous.stamp_ms*1e6&&item.deadline_ns===previous.expires_ms*1e6
      if(item.source==='ld'||item.source==='lp'){
        const r=raw[item.source]
        return item.sequence===attempt?.cycle&&item.source_ns===stamp&&r?.source_ns===stamp&&
          item.deadline_ns===(item.source==='ld'?r.deadline_ns:r.expires_ns)
      }
      return true
    }
    const rows=sources.map(([source,label])=>{
      const pair=['health','business'].map(track=>{
        if(!present)return null
        const hits=tracks.filter(e=>e?.source===source&&e.track===track)
        const item=hits[0]
        return hits.length===1&&matches(item)&&item.instance===task&&tick(item.source_ns)&&
          tick(item.deadline_ns)&&item.source_ns<=stamp&&stamp<item.deadline_ns?item:null
      })
      return {source,label,health:pair[0],business:pair[1]}
    })
    const complete=present&&rows.every(row=>row.health?.usable===true&&row.business?.usable===true)
    if(sent&&(!complete||feedback.health?.ok!==true||feedback.business?.ok!==true||feedback.evidence?.ok!==true))
      return broken('发布帧的五路反馈缺失、过期或未通过')
    return {installed,comp,feedback,rows,complete,speed,control}
  }
  return {key,info,modules,tick,time,val,state,measure,moduleIssue,valid,audit,reportFlags,candidates,context,constraints,canUse,related,
    relatedTime,checkedDispatch,receipt,confirmedStop,blockageTime,runtimeInfo}
})()
