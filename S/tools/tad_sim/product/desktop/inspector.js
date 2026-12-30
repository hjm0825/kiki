'use strict'

window.t100ProductInspector=({M,ui,create,button,details,dialog},controls)=>{
  const put=(node,value)=>{if(node.textContent!==value)node.textContent=value}
  function expand(parent,label,open=false){
    const section=create(parent,'details')
    const title=create(section,'summary',label)
    const body=create(section,'section')
    section.open=open
    return {title,body,section}
  }
  function jump(host,label,t,ctx){
    if(!M.tick(t)||t>ctx.t)return
    const target=button(host,label+' · '+M.time(t),()=>{
      if(ui.context?.run!==ctx.run)throw Error('录制已切换')
      window.t100HistoryPlayback?.seek(t)
    })
    target.dataset.ms=String(t)
  }
  function highlight(host,item,ctx){
    const object=item.object_id!=null?ctx.f.objects?.find(o=>String(o.id)===String(item.object_id)):null
    const points=Array.isArray(item.points)?item.points:(object?[[object.x,object.y]]:[])
    if(!points.length||points.some(p=>!Array.isArray(p)||p.length<2||!p.slice(0,2).every(Number.isFinite)))return
    button(host,'地图定位',()=>{
      if(ui.context?.run!==ctx.run||ui.context?.t!==ctx.t)throw Error('帧已变化，请重新定位')
      window.t100Layers.highlight({key:String(item.id??item.object_id),name:M.val(item.name??item.id??item.object_id),points})
    })
  }
  function mount(base){
    const panel=base.panel,content=panel.querySelector(':scope > div'),footer=panel.querySelector('footer')
    const strip=create(panel,'div',null,'p2-status-line')
    panel.insertBefore(strip,content)
    const badge=create(strip,'span'),velocity=create(strip,'b'),metric=create(strip,'span')
    const alert=create(panel.parentElement,'div',null,'p2-route-banner')
    const headline=create(alert,'span')
    const routeButton=button(alert,'查看改路方案',()=>controls.intervention('改路授权'))
    const faultButton=button(alert,'查看异常',()=>controls.intervention('异常处置'))
    alert.hidden=true
    const bound=create(content,'p',null,'p2-frame-proof')
    content.prepend(bound)
    const lpLink=create(content,'div',null,'p2-lp-link')
    content.insertBefore(lpLink,bound.nextSibling)
    const targetInfo=create(lpLink,'span')
    const locate=button(lpLink,'定位最近对象',()=>{
      const target=ui.lpTarget,ctx=ui.context
      if(!target||target.run_id!==ctx?.run||target.ms!==ctx?.t||ctx.live)throw Error('当前帧已变化')
      const obj=ctx.f.objects?.find(o=>o.id===target.object_id)
      if(!obj||![obj.x,obj.y].every(Number.isFinite))throw Error('本帧缺少对应对象坐标')
      window.t100Layers.highlight({key:String(obj.id),name:'对象 '+obj.id,points:[[obj.x,obj.y]]})
    })
    let latestRun
    const report=button(lpLink,'局部规划专项',async()=>{
      const run=latestRun,id=ui.context?.run
      if(!id||run?.run_id!==id||ui.context.live)throw Error('录制已切换')
      const data=await ui.request('/api/p2/report')
      const records=data.runs.filter(x=>x.run_id===id)
      if(ui.context?.run!==id||ui.context.live||records.length!==1)throw Error('未找到唯一的本车原评估')
      window.t100LPReport.show({M,ui,create,button,details,dialog,request:ui.request},records[0],run,ms=>{
        if(ui.context?.run!==id||ui.context.live||!window.t100HistoryPlayback?.seek)throw Error('无法定位到本车实录')
        window.t100HistoryPlayback.seek(ms)
      })
    })
    const moduleGroup=expand(content,'模块回执',false)
    const moduleRows=Object.entries(M.modules).map(([key,name])=>{
      const {title,body,section}=expand(moduleGroup.body,name)
      section.dataset.module=key
      let latest
      const updateBody=()=>{
        if(!section.open)return
        body.replaceChildren()
        if(!latest){create(body,'p','本帧未提供该模块回执');return}
        const {source_ms,reason,version,instance,elapsed_ms,trigger,value,threshold}=latest
        create(body,'p',[M.val(version)+' · '+M.val(instance),M.time(source_ms)+' · '+M.measure(elapsed_ms,'ms',3),
          M.val(reason),trigger&&'触发 '+trigger,value!=null&&'测量 '+M.val(value),
          threshold!=null&&'门限 '+M.val(threshold)].filter(Boolean).join('\n'))
        details(body,'输入、输出与原始回执',latest)
      }
      section.ontoggle=updateBody
      return ctx=>{
        latest=ctx?.product?.[key]
        put(title,name+'　'+(M.moduleIssue(latest,ctx,key)||M.state(latest.state)))
        updateBody()
      }
    })
    const rows=['active','released','unknown'].map((kind,i)=>{
      const label=['生效约束','已解除约束','来源待核'][i]
      const {title,body,section}=expand(content,label)
      section.dataset.constraints=kind
      let source=null,items=[]
      function redraw(){
        if(!section.open)return
        body.replaceChildren()
        for(const item of items){
          if(kind==='unknown'){details(body,'约束来源或时刻缺失',item);continue}
          const n=create(body,'article',null,'p2-bound')
          create(n,'strong',M.val(item.source)+' · '+M.val(item.reason))
          create(n,'p',['触发 '+M.val(item.trigger),'解除 '+M.val(item.release),
            Number.isFinite(item.limit_mps)&&'限速 '+M.measure(item.limit_mps,'m/s'),
            M.tick(item.remaining_ms)&&'剩余 '+M.time(item.remaining_ms)].filter(Boolean).join('\n'))
          if(item.event_id!=null)jump(n,'本次触发',item.first_ms,source)
          highlight(n,item,source)
          details(n,'原始约束',item)
        }
      }
      section.ontoggle=redraw
      return (ctx,limits)=>{
        source=ctx;items=limits[kind]
        put(title,label+'　'+(limits.known?items.length:'缺测'))
        section.hidden=kind==='unknown'&&!items.length
        redraw()
      }
    })
    const limit=create(content,'p',null,'p2-current-limit')
    const position=expand(content,'车辆实测与跟踪误差')
    const measured=create(position.body,'p')
    const progress=create(position.body,'p')
    const control=create(position.body,'p')
    const operations=create(panel,'nav',null,'p2-button-row')
    panel.insertBefore(operations,footer)
    const buttons=['运行干预','改路授权','异常处置'].map(mode=>button(operations,mode,()=>controls.intervention(mode)))
    const attrs=create(content,'div',null,'p2-provenance')
    const old=content.querySelectorAll(':scope > details')
    old[1].open=false
    old[2].open=false
    const issue=create(panel,'output',null,'p2-issue')
    panel.insertBefore(issue,operations)
    return {panel,update(packet,record){
      const response=base.update(packet,record)
      const ctx=ui.context=M.context(packet,record)
      const product=ctx?.product||{}, fault=product.fault,routing=product.reroute
      const historical=ui.historical
      const limits=M.constraints(product,ctx?.t)
      put(badge,!ctx?'缺帧':ctx.live?(ctx.following?'实况':'历史事件帧'):historical?'MVP 历史':'原生回放')
      put(velocity,M.measure(ctx?.f.speed,'m/s'))
      put(metric,M.measure(ctx?.f.acceleration,'m/s²'))
      const scope=historical?'历史录制，不作正式验收':!ctx?.live?
        (ctx?.meta?.acceptance===true?'只读复核':'工程实录 · 不计正式验收'):ctx.following?'实况 · 以回执为准':'回溯 · 干预受限'
      put(attrs,scope+'\n'+M.val(ctx?.meta?.build??ctx?.meta?.version))
      put(moduleGroup.title,'模块回执 · '+moduleRows.reduce((n,_,i)=>n+
        Number(!M.moduleIssue(product[Object.keys(M.modules)[i]],ctx,Object.keys(M.modules)[i])),0)+' / '+moduleRows.length)
      moduleGroup.section.hidden=historical
      for(const action of moduleRows)action(ctx)
      for(const action of rows)action(ctx,limits)
      for(const element of content.querySelectorAll('[data-constraints]')){
        if(historical)element.hidden=true
      }
      limit.hidden=historical
      put(limit,limits.minimum!=null?'已记录最严上限 '+M.measure(limits.minimum,'m/s'):
        limits.known&&!limits.unknown.length?'本帧未记录生效限速约束':'约束限速缺测')
      const f=ctx?.f||{}, lp=product.lp, ld=product.ld
      latestRun=record
      lpLink.hidden=historical||!ctx||ctx.live||ctx.meta.acceptance!==true
      if(!lpLink.hidden){
        report.dataset.lpInspector=ctx.run
        const target=ui.lpTarget
        const active=target?.run_id===ctx.run&&target.ms===ctx.t
        const object=active&&f.objects?.find(o=>o.id===target.object_id)
        locate.hidden=!object||![object.x,object.y].every(Number.isFinite)
        put(targetInfo,!active?'':object?'对象 '+object.id+' · 本对象实测净距 '+M.measure(target.value,'m',6)+'\n':
          '该帧缺少对应对象，无法定位\n')
      }
      const verdict=window.t100Archive.bound(record)
      const command=ctx?.p?.control
      const evidence={ms:ctx?.t,run_id:ctx?.run,speed:f.speed,x:f.x,y:f.y,yaw:f.yaw,command,
        receipt:command?.receipt,receipt_bound:M.confirmedStop(ctx)!=null,applied:f.control,localization:product.localization}
      const isFocus=verdict&&verdict.at_ms===ctx?.t
      const note=isFocus?window.t100Archive.explain({run_id:ctx.run,at_ms:ctx.t,safety:verdict.safety,focus_frame:evidence}):''
      bound.hidden=historical||!ctx||ctx.live
      if(!bound.hidden){
        bound.dataset.time=String(ctx.t)
        const failure=isFocus&&verdict.failed_metric
        bound.dataset.warning=String(!!(note||failure))
        put(bound,[window.t100Archive.label(record),note||failure,window.t100Archive.control(evidence)].filter(Boolean).join('\n'))
      }
      const speed=!M.moduleIssue(ld,ctx,'ld')?ld.output?.speed_limit:null
      const distanceLeft=!M.moduleIssue(lp,ctx,'lp')?lp.output?.remaining:null
      put(measured,'实速 '+M.measure(f.speed,'m/s')+' · 目标 '+M.measure(f.target_speed,'m/s')+
        '\n纵向加速度 '+M.measure(f.acceleration,'m/s²')+' · 转向 '+M.measure(f.steer_deg,'°'))
      put(progress,'LD 上限 '+M.measure(speed,'m/s')+' · 剩余 '+M.measure(distanceLeft,'m')+
        '\n横向偏差 '+M.measure(f.lateral,'m')+' · 本帧最小净距 '+M.measure(f.clearance,'m'))
      put(control,'仿真施加 '+M.val(f.control?.reason)+' · 来源 '+M.time(f.control?.source_ms)+
        '\n本拍 C1 '+M.val(ctx?.p?.control?.reason)+' · '+M.time(ctx?.p?.control?.receipt?.header?.stamp_ms))
      const showCandidate=routing?.state==='pending'&&M.tick(routing.expires_ms)&&routing.expires_ms>ctx?.t
      const showFailure=fault?.level>=2
      alert.hidden=!showCandidate&&!showFailure
      routeButton.hidden=!showCandidate;faultButton.hidden=!showFailure
      const length=routing?.candidate?.distance_m, original=routing?.original?.distance_m
      const distance=Number.isFinite(length)&&Number.isFinite(original)?'距差 '+M.measure(length-original,'m'):'距离缺证'
      put(headline,[showFailure&&('等级 '+fault.level+' · '+M.state(fault.reason)),
        showCandidate&&(M.state(routing.reason)+' · '+distance)].filter(Boolean).join(' / '))
      alert.dataset.level=showFailure?String(fault.level):'route'
      const warn=[routing?.state==='pending'?'改路待授权':null,
        fault?.level?'等级 '+fault.level+' · '+M.state(fault.reason):null,
        product.freeze?.frozen===true?'整场已冻结':null].filter(Boolean)
      put(issue,warn.join(' · '));issue.hidden=!warn.length
      buttons.forEach((b,i)=>{
        b.disabled=!ctx
        b.classList.toggle('p2-attention',i===1?routing?.state==='pending':i===2&&fault?.level>=3)
      })
      controls.refresh(ctx)
      if(ctx?.live&&ctx.following&&ctx.operatorUntil){
        setTimeout(()=>{
          if(ui.context!==ctx)return
          ctx.operatorUntil=0
          controls.refresh(ctx)
        },Math.max(0,ctx.operatorUntil-performance.now()))
      }
      return response
    }}
  }
  function evidence(node,f,expanded){
    if(ui.historical)return
    const ctx=ui.context
    if(!ctx||ctx.t!==f.sim_ms||ctx.run!==f.p2?.context?.task){
      create(node,'p','无法确认同一记录和时刻，追溯已断开');return
    }
    const requests=ctx.product.ui_receipts
    if(ctx.product.ui_request||requests?.length){
      const section=expand(node,'人工操作与执行回执',true)
      if(ctx.product.ui_request)details(section.body,'该拍收到的申请',ctx.product.ui_request)
      const action={pause:'暂停导航',resume:'恢复导航',cancel:'取消任务',
        confirm:'三级恢复确认',reset:'四级人工复位',reroute_accept:'同意本次改路',reroute_reject:'拒绝本次改路'}
      for(const r of Array.isArray(requests)?requests:[]){
        if(!r||r.run_id!==ctx.run||r.source_ms!==ctx.t||!/^[0-9a-f]{32}$/.test(r.request_id)||
           !Object.hasOwn(action,r.action)||!['applied','accepted','rejected'].includes(r.status)){
          details(section.body,'回执身份或时刻待核',r)
          continue
        }
        details(section.body,[action[r.action],M.state(r.status),M.val(r.reason)].join(' · '),r)
      }
    }
    const group=expand(node,'跨模块追溯 · 六环节',expanded[node.children.length]||false)
    create(group.body,'small','仅显示同一事件标识下有记录的时差。相邻帧不推断因果。')
    const times=new Map()
    for(const {label,source,stages,raw} of M.related(ctx)){
      const stage=details(group.body,label+' · '+source,raw)
      for(const item of stages){
        const prior=times.get(item.event_id)
        const elapsed=M.relatedTime(prior,item)
        create(stage,'p',[M.state(item.state),M.val(item.reason),item.event_id!=null?'事件 '+item.event_id:'未提供事件关联',
          elapsed==null?'无可核对时差':'距上一相关回执 '+elapsed+' ms'].join(' · '))
        jump(stage,'定位来源',item.source_ms,ctx);highlight(stage,item,ctx)
        if(item.event_id!=null)times.set(item.event_id,item)
      }
      if(!stages.length)create(stage,'p','缺少可关联的来源或时刻')
    }
    const observed=M.runtimeInfo(ctx)
    if(observed){
      const {installed,comp,feedback,rows,issue}=observed
      const section=expand(node,'运行组合与五路反馈',expanded[node.children.length]||false)
      section.section.dataset.composition=issue?'unverified':comp.published?'published':'idle'
      section.section.dataset.sourceMs=String(ctx.t)
      section.section.dataset.run=ctx.run
      const body=section.body
      if(issue)create(body,'p',issue,'p2-attention')
      else{
        const trace=comp.active, prep=comp.trial, attempt=comp.attempt
        create(body,'p','本拍轨迹 · '+(comp.published?'已发布':'未发布')+'　当前授权号 '+M.val(ctx.p.decision.permission.grant))
        const control=observed.control
        const actual=create(body,'p','同拍 C1 · '+(control.accepted?'已受理':control.rejected?'已拒绝':'回执未核实')+
          (control.failed?' · 本拍异常 '+M.val(control.failed):''))
        actual.dataset.control=control.confirmed?'confirmed':control.rejected?'rejected':'unverified'
        if(!control.confirmed)actual.classList.add('p2-attention')
        if(prep)create(body,'p','试算 · '+M.val(prep.state)+' · '+M.val(prep.status?.reason||prep.reason)+' · 不用于发布')
        const change=comp.handover
        if(change){
          const outcome=change.outcome==='switched'?'切换已完成':'候选被拒绝，原插件已重新求解'
          const handed=create(body,'p',control.confirmed?outcome:'仅核实规划交接 · 控制执行未核实')
          handed.dataset.handover=control.confirmed?change.outcome:'unconfirmed'
          if(!control.confirmed||change.outcome!=='switched')handed.classList.add('p2-attention')
          create(body,'p','停稳 '+(change.stationary_ns/1e9).toFixed(3)+' s · 授权号 '+
            change.previous_grant+' → '+ctx.p.decision.permission.grant)
          create(body,'p','原插件 '+change.previous_speed+' · 候选 '+change.candidate.speed+
            (control.confirmed?' · 实际采用 ':' · 规划求解 ')+observed.speed.id)
          create(body,'p','独立试算峰速 '+M.measure(ctx.p.decision.product.lp_instance.last_trial_peak_mps,'m/s',3))
        }
        if(attempt)create(body,'p','求解尝试 · 授权号 '+M.val(attempt.grant)+' · '+
          (trace?'已采用':'未采用')+(attempt.status?.ok?'':' · '+M.val(attempt.status?.reason||attempt.reason)))
        if(trace){
          create(body,'p','组合实例 '+M.val(trace.instance)+' · '+(trace.state==='activated'?'启用':'沿用')+
            '　行为 '+M.val(trace.behavior)+'　路径 '+(trace.path_used||'未调用')+'　速度 '+(trace.speed_used||'未调用'))
        }else create(body,'p','本拍无已采用的求解结果')
        const verdict=g=>g?.ok===true?'通过':g?.ok===false?'未通过 · '+M.val(g.reason):'缺证'
        if(feedback?.evaluated){
          create(body,'p','前拍 C1 授权号 '+M.val(feedback.grant)+'　健康 '+verdict(feedback.health)+
            '　业务 '+verdict(feedback.business)+'　证据 '+verdict(feedback.evidence))
          const status=e=>e?(e.usable===true?'有效':e.usable===false?'不可用':'待核')+
            ' · '+M.val(e.code)+' · '+M.time(e.source_ns/1e6):'缺失或过期'
          for(const r of rows){
            const line=create(body,'p',r.label+'　健康 '+status(r.health)+'　业务 '+status(r.business))
            line.dataset.feedback=r.source
          }
        }else create(body,'p','本拍未取得完整的发布前评估')
      }
      if(installed)details(body,'启动回读 · 版本、构建及参数摘要',installed)
      if(comp)details(body,'本拍组合 · 试算、求解与发布',comp)
      if(feedback)details(body,'五路原始回执与事件',feedback)
      if(f.p2.decision?.product?.lp_instance)details(body,'独立 LP 进程',f.p2.decision.product.lp_instance)
    }
  }
  return {mount,evidence}
}
