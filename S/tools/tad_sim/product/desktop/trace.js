'use strict'

// Only committed observations, delivered with the native time-line index.
window.t100ProductTrace=({M,ui,create,button,details})=>{
  const names={
    actuator_receipt_missing:'执行器回执缺失',visibility_timeout:'视野等待超时',
    lp_process_exit:'LP 进程退出',lp_restarted_held:'LP 已重新启动，车辆仍暂停',
    rebuild_and_confirm:'重新建立实例并确认',manual_assistance:'需要人工协助',
    actuator_loss_latched:'控制失联，已锁定',independent_emergency_latched:'独立急停，已锁定',
    customer_decision_required:'交回自动模式，等待选择',customer_resumed:'已收到恢复选择',
    automatic_authority_revoked:'接管，自动行驶权限已撤销',revoked:'已撤销',resumed:'已恢复',
    control_rejected:'C1 拒绝执行',c1_lease_expired_or_withheld:'授权已过期或未发放',
    actuator_timeout:'执行器响应超时',inconsistent_stop_evidence:'停稳证据不一致',
    input_lost:'输入中断，运动授权已撤销',source_restored_locked:'输入已恢复，仍在等待人工确认',
    localization:'定位',perception:'感知',input_confirmed:'三级恢复已确认',emergency_reassessed:'急停复位后已复核',
    simulated_button:'仿真急停按钮',execution_monitor:'执行监控',confirmed_clear:'确认解除',
    manual_reset_and_reassess:'人工复位后重新评估',motion_inhibited:'禁止运动'
  }
  const readable=value=>String(value??'缺测').split(':').map(k=>Object.hasOwn(names,k)?names[k]:k).join(' · ')

  function mount(container,ctx,scope){
    if(ctx.live||ui.historical)return null
    const root=create(container,'section',null,'p2-trace')
    root.dataset.traceRun=ctx.run
    const caption=create(root,'h3',scope==='operator'?'操作回执与原始画面':'故障时序')
    const entries=create(root,'div')
    const hint=create(root,'small','正在读取本次实录…')
    let rendered
    function jump(parent,t,label,kind,at){
      const go=button(parent,label,()=>{
        if(ui.context?.run!==ctx.run||ui.context?.live||!window.t100HistoryPlayback)
          throw Error('当前不是这条原始录制')
        window.t100HistoryPlayback.seek(t)
      })
      go.dataset.ms=String(t)
      go.dataset.trace=kind
      if(M.tick(at))go.dataset.requestAt=String(at)
      return go
    }
    function paint(data){
      if(!data||data.run_id!==ctx.run||!Array.isArray(data.trace)||rendered===data)return
      rendered=data
      entries.replaceChildren()
      const rows=data.trace.filter(e=>M.tick(e.ms)&&
        (scope==='operator'?e.kind==='operator':['fault','refused','applied','incident','reroute','supervision'].includes(e.kind)))
      caption.textContent=(scope==='operator'?'操作回执':'故障时序与专项回执')+' · '+rows.length
      hint.textContent=rows.length?(scope==='operator'?'“点击帧”对应发出请求时的画面。受理和执行分别定位。':
        '仅标记有实录的变化。等级变化不代表已解除或复位。'):'未记录可核对的事件'
      for(const row of rows){
        const line=create(entries,'article')
        const text=row.kind==='fault'?'等级 '+row.fault.level+' · '+readable(row.fault.reason):
          row.kind==='incident'&&row.ack?.status==='applied'?'专项 · '+readable(row.event.reason):row.label
        jump(line,row.ms,M.time(row.ms)+'  '+text,row.kind,row.request?.at_ms)
        if(row.request)jump(line,row.request.at_ms,'点击帧 '+M.time(row.request.at_ms),'request')
        if(row.reply)create(line,'small',row.reply.request_id.slice(0,8)+' · '+row.reply.reason)
        if(row.event)create(line,'small',row.event.id+' · '+M.state(row.event.state)+' · '+row.event.reason)
        if(row.freeze){
          const {before_ns,after_ns,wall_ns}=row.freeze
          create(line,'small','时钟记录 · 冻结前 '+(before_ns/1e9).toFixed(3)+' s，冻结后 '+
            (after_ns/1e9).toFixed(3)+' s\n实际间隔 '+(wall_ns/1e9).toFixed(6)+' s。仅为该次历史回执。','p2-frozen-clock')
        }
        details(line,'原始依据',row)
      }
      highlight(ui.context?.t)
    }
    function highlight(t){
      for(const node of entries.querySelectorAll('[data-ms]'))
        node.setAttribute('aria-current',Number(node.dataset.ms)===t?'true':'false')
    }
    const receive=e=>paint(e.detail)
    window.addEventListener('p2-product-trace',receive)
    root.closest('dialog').addEventListener('close',()=>window.removeEventListener('p2-product-trace',receive),{once:true})
    paint(ui.trace)
    return highlight
  }

  function faultPanel(box){
    const {main,root}=box
    const title=create(main,'h3',null,'p2-fault-title')
    const reason=create(main,'p',null,'p2-fault-reason')
    const explanation=create(main,'p',null,'p2-help')
    const signal=create(main,'p',null,'p2-fault-control')
    const raw=details(main,'本帧故障、NAV、C1 与实际施加',()=>payload)
    let payload
    return ctx=>{
      const {p,f,product,t}=ctx, fault=product.fault
      const permit=p.decision?.permission, reply=p.control?.receipt
      root.dataset.level=String(fault?.level||0)
      root.dataset.time=String(t)
      title.textContent=fault?'等级 '+M.val(fault.level)+' · '+M.state(fault.state):'本帧未提供分级回执'
      const code=fault?.reason||p.protection||f.failed||p.control?.diagnostics?.fault
      reason.textContent=code?readable(code):'无可核对的故障原因'
      explanation.textContent=[fault?.source&&'来源 '+readable(fault.source),fault?.impact&&readable(fault.impact),
        fault?.remedy&&readable(fault.remedy),fault&&'来源时刻 '+M.time(fault.source_ms),
        fault?.level===4?'四级须人工复位并重评任务':fault?.level===3?'三级恢复须确认':null]
        .filter(Boolean).join(' · ')
      const acceptance=reply?.accepted===true?'已接收':reply?.accepted===false?'已拒绝':'回执缺失'
      signal.textContent='NAV '+M.state(permit?.phase)+' · C1 '+acceptance+' · 授权号 '+M.val(permit?.grant)+
        '\n实际施加来源 '+M.time(f.control?.source_ms)+' · 制动 '+M.measure(f.control?.brake,'',3)
      payload={sim_ms:t,run_id:ctx.run,fault,permission:permit,control:p.control,applied:f.control}
      const pre=raw.querySelector('pre')
      if(pre)pre.textContent=JSON.stringify(payload,null,2)
    }
  }
  return {mount,faultPanel}
}
