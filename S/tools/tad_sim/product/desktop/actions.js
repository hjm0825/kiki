'use strict'

window.t100ProductActions=({M,ui,create,button,dialog,details})=>{
  const timeline=window.t100ProductTrace({M,ui,create,button,details})
  const names={pause:'暂停导航',resume:'恢复导航',cancel:'取消任务',freeze:'冻结全场',
    preview_pedestrian:'保留预览',undo_pedestrian:'撤销预览',
    unfreeze:'恢复仿真',step:'仿真步进',place:'投放障碍物',place_relative:'按主车相对位置投放',remove:'移除障碍物',
    reroute_accept:'同意本次改路',reroute_reject:'拒绝本次改路',confirm:'三级恢复确认',reset:'四级人工复位',
    check:'发车检查',start:'确认导航',rerun:'按原条件重跑'}
  const field=(group,title,type,name,value)=>{
    const label=create(group,'label')
    create(label,'span',title)
    const input=create(label,'input')
    input.name=name;input.type=type
    if(type==='number')input.step='any'
    if(type==='checkbox')input.checked=!!value
    else if(value!=null)input.value=value
    return input
  }
  function select(parent,title,items,name){
    const label=create(parent,'label')
    create(label,'span',title)
    const list=create(label,'select')
    list.name=name
    for(const [id,text] of items)list.add(new Option(text,id))
    return list
  }
  const {perform,follow,restore,running:busy,awaitingFrame}=window.t100ProductSession({M,ui,details})
  function unavailable(action,current){
    if(awaitingFrame(current)&&action!=='freeze')return '回执已到，等待画面同步'
    return M.canUse(action,current,ui.actions)
  }
  async function send(box,action,ctx,payload,ego){
    const key=ctx?.run||ego
    if(busy.has(key))throw Error('正在等待该车的原始回执')
    if(!ui.actions.includes(action))throw Error('当前入口没有操作通道')
    const body={action,request_id:ui.token(),run_id:ctx?.run??null,ego:ctx?.ego||ego,
      at_ms:ctx?.t??0,payload}
    box.message.textContent='正在等待原始回执 · '+body.request_id.slice(0,8)
    const item=details(box.main,names[action]+' · '+body.request_id.slice(0,8),body)
    item.classList.add('p2-request')
    return perform(box,body)
  }
  function authorize(box,action,ctx,payload){
    const why=unavailable(action,ctx)
    const b=button(box.main,names[action],async()=>{
      let current=ui.context
      if(action==='freeze'&&current?.live&&!current.following){
        const started=performance.now()
        const live=await ui.request('/api/p2/live')
        const budget=live.packet?.operator_window_ms
        if(Number.isInteger(budget)&&budget>0&&budget<=500)
          live.packet.operatorUntil=started+budget
        current=M.context(live.packet,{...live.run,p2_live:true,following:true})
      }
      let problem=unavailable(action,current)
      if(!problem&&(ctx.run!==current.run||ctx.ego!==current.ego))problem='运行已切换，请重新选择操作'
      if(!problem&&action.startsWith('reroute_')&&
        (payload.candidate_id!==current.product.reroute?.candidate_id||payload.revision!==current.product.reroute?.revision))
        problem='候选已变化，请重新查看此次申请'
      if(!problem&&['confirm','reset'].includes(action)&&payload.fault_id!==current.product.fault?.id)
        problem='故障已变化，请重新查看当前故障'
      if(problem){box.message.textContent=problem;return}
      let data=typeof payload==='function'?payload():payload
      if(!data)return
      if(['freeze','unfreeze','step','preview_pedestrian','undo_pedestrian'].includes(action))
        data={...data,revision:current.product.freeze.revision}
      b.disabled=true
      try{await send(box,action,current,data)}finally{
        // The last tick can be painted while its operation is still pending.
        // Re-evaluate every button once the busy flag clears, even when frozen.
        b.disabled=!!unavailable(action,ui.context)
        if(dock?.root===box.root)refresh(ui.context)
      }
    })
    b.dataset.operation=action
    b.disabled=!!why
    b.title=why||names[action]
    return b
  }
  let dock,autoKey=null
  function refresh(ctx){
    if(!ctx||!ctx.live)autoKey=null
    if(dock&&(!ctx||dock.run!==ctx.run||dock.ego!==ctx.ego)){
      dock.root.close()
      dock=null
    }
    if(dock){
      const {root,status,mode}=dock
      const {f,p,t,product}=ctx, fault=product.fault
      const report=product.freeze?.frozen
      const stop=M.confirmedStop(ctx)
      const stale=ctx.live&&!ctx.ended&&ctx.following&&report===false&&
        !(Number.isFinite(ctx.operatorUntil)&&ctx.operatorUntil>performance.now())
      status.textContent=[ctx.ego,M.time(t),ctx.ended?'实况已结束':awaitingFrame(ctx)?
        '回执已到，等待画面同步':stale?'实况待刷新，单车操作已禁用':ctx.live?(ctx.following?'实时':'历史事件帧'):'只读回放',
        M.measure(f.speed,'m/s'),stop===true?'C1 已停稳':stop===false?'C1 未停稳':'停稳回执缺测',
        report===true?'世界已冻结':report===false?'世界推进中':'世界回执缺测'].join(' · ')
      if(dock.navigation){
        const phase=p.decision?.permission?.phase
        dock.navigation.textContent='单车导航 · '+M.state(phase)
        dock.navigation.dataset.phase=phase||''
        dock.navigation.dataset.stopped=stop==null?'':String(stop)
        dock.navigation.dataset.time=String(t)
        dock.navigation.dataset.run=ctx.run
        const clock=f.world?.token===ctx.run&&f.world.ms===t?M.time(f.world.ms):'缺测'
        dock.clock.textContent='S 世界时刻 '+clock+'　运动许可 '+(p.decision?.permission?.move===true?'有效':
          p.decision?.permission?.move===false?'未授权':'缺测')+'　授权号 '+M.val(p.decision?.permission?.grant)
        const pauses=p.decision?.pauses
        const reasons=Array.isArray(pauses)&&!pauses.length?'无':M.val(pauses)
        dock.back.hidden=!ctx.live||ctx.ended||ctx.following
        if(!root.querySelector('footer output').dataset.status){
          const output=root.querySelector('footer output')
          output.textContent=ctx.ended?'实况已结束，请查阅录制。':!ctx.live?'只读回放，未向车辆发送指令。':
            ctx.following?'受理回执不代表已执行':'请先返回实况，再操作当前车辆。'
        }
        dock.motion.textContent='停因 '+reasons+'　实速 '+M.measure(f.speed,'m/s')+
          '　加速度 '+M.measure(f.acceleration,'m/s²')+'　Jerk '+M.measure(f.jerk,'m/s³')
        dock.pedestrian?.(ctx)
        const world=product.freeze
        dock.world.textContent='整场仿真 · '+(!ctx.following&&ctx.live?'历史查看，冻结以实时回读为准':
          report===true?'已冻结 '+M.time(world.source_ms):report===false?'推进中':
          world?.busy?'等待协调器回读':'缺少世界回执')
        Object.assign(dock.world.dataset,{frozen:report==null?'':String(report),
          revision:String(world?.revision??''),source:String(world?.source_ms??'')})
      }
      for(const b of root.querySelectorAll('[data-operation]')){
        const action=b.dataset.operation
        let problem=unavailable(action,ctx)
        if(!problem&&action.startsWith('reroute_')&&root.dataset.candidate!==JSON.stringify(
          [product.reroute?.candidate_id,product.reroute?.revision]))problem='改路候选已变化'
        if(!problem&&['reset','confirm'].includes(action)&&root.dataset.fault!==JSON.stringify(fault?.id))
          problem='故障已变化'
        b.disabled=!!problem||busy.has(ctx.run)
        if(action.startsWith('reroute_')||['reset','confirm','pause','resume','cancel','freeze'].includes(action))
          b.dataset.windowUntil=String(b.disabled?0:ctx.operatorUntil)
        b.title=problem||names[action]
      }
      dock.highlight?.(t)
      if(mode==='异常处置'){
        dock.paintFault(ctx)
        dock.recovery.textContent=!fault?'当前帧无分级异常':
          [fault.level===4&&ctx.f.simulated_button?
            (ctx.f.simulated_button.pressed?'模拟急停按钮仍按下':'模拟急停按钮已松开'):
            fault.level===3&&M.tick(fault.restored_ms)?'来源恢复于 '+M.time(fault.restored_ms):null,
            fault.retry!=null&&'重试 '+M.val(fault.retry),
            fault.clearable===true?'已核实停稳与解除条件，可提交'+(fault.level===4?'复位':'确认'):
            '仍需核验停稳和解除条件',
            fault.unmet&&'待满足 '+M.val(fault.unmet)].filter(Boolean).join(' · ')
      }
    }
    const fault=ctx?.product.fault
    const id=ctx?.live&&ctx.following&&[3,4].includes(fault?.level)&&fault.id!=null?
      JSON.stringify([ctx.run,ctx.ego,fault.id,fault.level]):null
    if(id&&id!==autoKey){
      autoKey=id
      intervention('异常处置')
    }
  }
  function intervention(mode){
    const ctx=ui.context
    if(!ctx)throw Error('该时刻没有可核对的实录或实况')
    const {product,run,t,p,f}=ctx,r=product.reroute,fault=product.fault
    const box=dialog('product-intervention',mode,
      [ctx.ego,run.slice(0,8),M.time(t),ctx.live?(ctx.following?'实时':'历史事件帧'):'只读回放'].join(' · '),mode==='运行干预'?'left':'right')
    const {main}=box
    dock={root:box.root,status:box.root.querySelector('header p'),run,ego:ctx.ego,mode}
    box.root.addEventListener('close',()=>{if(dock?.root===box.root)dock=null},{once:true})
    create(main,'small',mode==='异常处置'?'故障与车辆状态同步到当前帧。':mode==='运行干预'?'查看时刻、导航状态和速度同步更新。操作结果须核对实际回执。':
      '以下为打开面板时的 '+M.time(t)+' 帧。顶部状态随查看时刻更新。')
    if(mode==='改路授权'){
      if(r&&r.candidate_id!=null&&r.revision!=null&&M.tick(r.expires_ms)&&r.expires_ms>ctx.t){
        box.root.dataset.candidate=JSON.stringify([r.candidate_id,r.revision])
        const location=r.blockage?.points??r.candidate?.points
        if(Array.isArray(location)&&location.length&&location.every(point=>Array.isArray(point)&&point.length>=2&&
           point.slice(0,2).every(Number.isFinite))){
          window.t100Layers.highlight({key:String(r.candidate_id),name:'改路候选 · 修订 '+r.revision,points:location.slice(0,1)})
        }else window.t100Layers.redraw()
        box.root.addEventListener('close',()=>window.t100Layers.redraw(),{once:true})
      }
      create(main,'h3',r?.candidate_id!=null?'候选 '+M.val(r.candidate_id)+' · 修订 '+M.val(r.revision):
        r?.pending?'候选身份待核':'该帧无待授权候选')
      if(r&&Array.isArray(r.active)){
        create(main,'p','已登记阻塞 '+r.active.length+' 条 · 路线 '+M.val(r.route)+' · 提交号 '+M.val(r.commit))
        for(const entry of r.active){
          const stamp=M.blockageTime(entry,ctx)
          const block=create(main,'article',null,'p2-bound')
          create(block,'strong',M.val(entry?.edge)+' · '+
            (entry?.reason==='confirmed_local_blockage'?'已确认局部阻塞':M.val(entry?.reason)))
          if(stamp!=null){
            const link=button(block,'定位登记时刻 · '+M.time(stamp),async()=>{
              if(ui.context?.run!==ctx.run||ui.context?.t!==ctx.t||ui.context?.live)
                throw Error('请根据当前回放帧重新打开阻塞记录')
              const packet=await ui.request('/api/runs/'+ctx.run+'/frame?native=1&sim_ms='+stamp)
              const f=packet?.frame,identity=f?.p2?.context
              const registered=f?.p2?.product?.reroute?.active?.find(v=>v?.id===entry.id)
              if(packet.status!=='ok'||f?.sim_ms!==stamp||identity?.task!==ctx.run||
                 identity?.ego!==ctx.ego||identity?.map!==entry.map||identity?.epoch!==ctx.p.context.epoch||
                 registered?.detected_ns!==entry.detected_ns||registered?.edge!==entry.edge||
                 ui.context?.t!==ctx.t||ui.context?.run!==ctx.run||ui.context?.live)
                throw Error('原始登记帧缺证或身份不一致')
              box.root.close()
              window.t100HistoryPlayback.seek(stamp)
            })
            link.dataset.detected=String(stamp)
          }else create(block,'small','缺少同一实录的登记依据，不能跳转')
          details(block,'阻塞原始记录',entry)
        }
      }
      if(r){
        create(main,'p',[M.state(r.state),r.reason,r.candidate_id!=null&&'有效至 '+M.time(r.expires_ms)].filter(Boolean).join(' · '))
        const table=create(main,'table')
        for(const [name,route] of [['原路线',r.original],['候选路线',r.candidate]]){
          const row=create(table,'tr')
          create(row,'th',name);create(row,'td',M.measure(route?.distance_m,'m'))
          create(row,'td',M.measure(route?.duration_s,'s'));create(row,'td',M.val(route?.reason))
        }
        details(main,'原始候选与变化记录',r)
      }
      button(main,'暂不处理',()=>box.root.close())
      for(const action of ['reroute_accept','reroute_reject'])authorize(box,action,ctx,
        {candidate_id:r?.candidate_id,revision:r?.revision})
      create(main,'p','授权仅绑定本次候选及修订号。拒绝、过期或条件变化时继续等待重新核验。','p2-help')
    }else if(mode==='异常处置'){
      dock.paintFault=timeline.faultPanel(box)
      box.root.dataset.fault=JSON.stringify(fault?.id)
      dock.recovery=create(main,'p')
      dock.highlight=timeline.mount(main,ctx,'fault')
      for(const action of ['confirm','reset'])authorize(box,action,ctx,{fault_id:fault?.id})
      create(main,'p',ctx.live?'解除故障后仍需核对所有停因。':'复核模式不发送恢复确认或复位。','p2-help')
    }else{
      dock.navigation=create(main,'h3',null,'p2-nav-phase')
      dock.clock=create(main,'p',null,'p2-help')
      dock.motion=create(main,'p')
      dock.back=button(box.footer,'返回实况',()=>window.t100HistoryPlayback?.follow())
      for(const action of ['pause','resume','cancel'])authorize(box,action,ctx,{})
      dock.highlight=timeline.mount(main,ctx,'operator')
      const enabled=ctx.live&&ui.actions.includes('freeze')
      const world=create(enabled?box.root:main,enabled?'nav':'details')
      if(enabled){
        world.setAttribute('aria-label','全场仿真控制')
        world.style.cssText='padding:4px 12px;background:#1a2c3b;flex:none'
        box.root.insertBefore(world,box.footer)
      }
      dock.world=create(world,enabled?'strong':'summary',null,'p2-world')
      if(!enabled)create(world,'p','本入口只读。单车停车和暂停查看均不会冻结世界。','p2-help')
      const row=create(world,'div')
      for(const action of ['freeze','unfreeze'])row.append(authorize(box,action,ctx,{}))
      const single=authorize(box,'step',ctx,()=>({steps:1}))
      single.dataset.mode='single';single.textContent='单步'
      row.append(single)
      const custom=create(world,'div')
      custom.style.cssText='display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end'
      const unit=select(custom,'单位',[['steps','拍'],['duration_ms','秒']],'step_unit')
      unit.style.paddingInline='4px'
      const amount=field(custom,'数量','number','steps',1)
      function bounds(){
        const seconds=unit.value==='duration_ms'
        amount.min=amount.step=seconds ? 0.05 : 1
        amount.max=seconds?5:100
        amount.value=seconds ? 0.5 : 1
      }
      unit.onchange=bounds;bounds()
      unit.disabled=amount.disabled=!enabled
      const advance=authorize(box,'step',ctx,()=>{
        const n=amount.valueAsNumber,ms=unit.value==='duration_ms'?n*1000:n*50
        if(!Number.isSafeInteger(ms)||ms%50||ms<50||ms>5000){
          box.message.textContent='请输入 1 到 100 拍，或 0.05 到 5 秒的 0.05 秒整数倍'
          return null
        }
        return unit.value==='duration_ms'?{duration_ms:ms}:{steps:n}
      })
      advance.dataset.mode='custom'
      custom.append(advance)
      create(world,'small','每拍 50 ms，步进完成后仍冻结。控制看门狗独立计时。','p2-help')
      if(enabled&&ui.actions.includes('preview_pedestrian'))
        dock.pedestrian=window.t100ProductPedestrian({M,ui,create,field,select,authorize},box,ctx)
      const obstacle=details(main,'障碍物投放与移除','预览依据当前帧，执行时按实车位姿重新检查边界、重叠与权限。')
      window.t100ProductPlacement.placement({M,ui,create,field,select,button,authorize},box,obstacle,ctx)
      const object=field(obstacle,'已投放对象 ID','text','object_id')
      obstacle.append(authorize(box,'remove',ctx,()=>({object_id:object.value.trim()})))
    }
    box.message.textContent=ctx.live?(ctx.following?'受理回执不代表已执行':'历史画面只允许暂停当前仿真'):
      '当前画面只读。查看与回放不会下发命令。'
    if(mode==='运行干预'&&ctx.live)restore(box,ctx)
    refresh(ctx)
  }
  async function mission(options){
    await ui.ready
    const box=dialog('product-mission','导航 · 发车检查','单 T100 和冻结 C1。仅在工程模式下可发车，不计正式验收。')
    const {main,message}=box
    const form=create(main,'div',null,'p2-fields')
    const ego=select(form,'主车',window.t100Product.vehicles().map(v=>[v,v]),'ego')
    const mode=select(form,'条件来源',[['slot','原始位置'],['scene_id','专项条件编号']],'mode')
    const condition=field(form,'位置或编号','text','condition')
    condition.placeholder='1 – 4026'
    const rep=select(form,'重复号',[[1,'第 1 次'],[2,'第 2 次'],[3,'第 3 次']],'rep')
    const manual=select(form,'交互方式',[
      ['','按原条件调试'],['3733','改路 · 等待人工授权'],['3919','定位中断 · 三级人工确认'],
      ['3925','感知中断 · 三级人工确认'],['3976','模拟实体急停 · 四级复位']
    ],'intervention')
    manual.disabled=!!options?.check||!ui.actions.includes('start')
    const record=select(form,'录制策略',[['auto','自动录制'],['locked','录制并锁定'],['off','不录制']],'record')
    for(const item of record.options){
      item.disabled=!ui.recording_modes?.includes(item.value)
      if(item.disabled)item.textContent+=' · 未接入'
    }
    record.value=options?.recording||'locked'
    const custom=field(form,'自定义目标','checkbox','custom',!!options?.goal_wgs84)
    const goal=['x','y','yaw'].map((id,i)=>field(form,['目标 X (m)','目标 Y (m)','航向 (rad)'][i],'number',id))
    let conditions=[],bound=null,view=0
    const road=options?.check?null:window.t100GoalRoad.mount({main,ui,create,custom,goal,invalidate,box})
    const sync=()=>{
      if(road)road.refresh(bound)
      else goal.forEach(input=>input.disabled=!custom.checked)
    }
    custom.disabled=!!options?.check||!ui.actions.includes('check')
    custom.onchange=()=>{invalidate();sync()}
    sync()
    const selector=create(main,'section',null,'p2-index')
    const searchBox=create(selector,'div',null,'p2-fields')
    const suite=select(searchBox,'专项',[['','九类专项']],'suite')
    const search=field(searchBox,'查找条件','search','search')
    search.placeholder='条款、区域或关键字'
    const choices=select(selector,'Q28 冻结计划 · 选择后填入原始位置',[['','正在读取条件']],'choice')
    const detail=create(selector,'div',null,'p2-description')
    function optionsList(){
      const prior=choices.value
      const q=search.value.trim().toLowerCase()
      const rows=conditions.filter(r=>(!suite.value||r.category===suite.value)&&
        [r.id,r.zone,r.name,r.clause,r.trigger,r.types].join(' ').toLowerCase().includes(q))
      const items=rows.map(r=>new Option(r.name+' · '+r.zone+' · '+r.trigger,r.id))
      choices.replaceChildren(new Option(rows.length+' 个条件 · 仅为计划，执行记录请查报告',''),...items)
      choices.value=rows.some(x=>x.id===prior)?prior:''
    }
    async function resolve(){
      const epoch=++view
      bound=null
      if(road&&custom.checked)road.refresh(null)
      invalidate()
      check.disabled=true
      detail.replaceChildren()
      const raw=condition.value.trim()
      const row=conditions.find(r=>mode.value==='slot'?r.slots.includes(Number(raw)):r.id===raw)
      if(!row){
        if(raw)create(detail,'p','请填写已批准的条件编号或位置')
        return
      }
      const index=mode.value==='slot'?row.slots.indexOf(Number(raw)):Number(rep.value)-1
      rep.value=String(index+1)
      const slot=row.slots[index]
      if(!Number.isInteger(slot))return
      try{
        const entry=await ui.request('/api/p2/conditions?slot='+slot)
        if(epoch!==view||!box.root.open)return
        if(entry.slot.id!==row.id||entry.slot.rep!==Number(rep.value)||entry.slot.slot!==slot)
          throw Error('位置和条件不能对应')
        if(![...choices.options].some(o=>o.value===row.id)){
          suite.value=search.value='';optionsList()
        }
        choices.value=row.id
        create(detail,'strong',row.id+' · 位置 '+slot+' · 第 '+entry.slot.rep+' 次')
        create(detail,'p',row.zone+' · '+row.trigger)
        details(detail,'原始参数、证据要求及条件摘要',entry)
        bound=entry.slot
        if(road&&custom.checked)road.refresh(bound)
        check.disabled=!!M.canUse('check',ui.context,ui.actions)
      }catch(error){if(epoch===view)create(detail,'p',error.message)}
    }
    suite.onchange=search.oninput=optionsList
    choices.onchange=()=>{
      const row=conditions.find(r=>r.id===choices.value)
      condition.value=row?(mode.value==='slot'?row.slots[Number(rep.value)-1]:row.id):''
      resolve()
    }
    condition.oninput=resolve
    mode.onchange=()=>{condition.value='';condition.placeholder=mode.value==='slot'?'1 – 4026':'S01-…';resolve()}
    rep.onchange=()=>{
      if(mode.value==='slot'){
        const row=conditions.find(r=>r.slots.includes(Number(condition.value)))
        if(row)condition.value=row.slots[Number(rep.value)-1]
      }
      resolve()
    }
    const loadIndex=async()=>{
      try{
        const data=await ui.request('/api/p2/conditions')
        conditions=data.conditions
        for(const id of [...new Set(conditions.map(r=>r.category))].sort())suite.add(new Option(id,id))
        optionsList()
        resolve()
      }catch(error){choices.replaceChildren(new Option('无可核验条件',''));message.textContent=error.message}
    }
    const config={vehicle:'T100',planning:'P2.0.0',controller:'C1.0.0'}
    const proof=details(main,'本次运行配置',config,true)
    const guard=create(proof,'p')
    guard.textContent=road?'默认沿用登记目标。S01、S02 的固定障碍直道支持本车道选点，独立录制，不计正式位置。':
      '仅可核对当前编辑场景的选点。不可将城区坐标转用于独立专项试验场。'
    const baselineHelp=guard.textContent
    const modules=!options?.check&&ui.module_binding&&window.t100Engineering.read()
    const saved=modules&&field(form,'使用已保存算法','checkbox','saved_algorithm')
    if(saved){
      const {name,ref,settings}=modules
      const caption=name+' · '+settings.ego+' · 修订 '+ref.revision+' · 基础前视距离 '+
        settings.parameters.lookahead_base.toFixed(2)+' m'
      const note=create(proof,'p','可选算法来源 · '+caption)
      details(proof,'主车版本、插件和七项 C1 参数',settings)
      saved.onchange=()=>{
        invalidate()
        if(saved.checked){
          manual.value='';mode.value='slot';condition.value='1';rep.value='1'
          custom.checked=false;sync()
          note.textContent='已选算法 · '+caption
          guard.textContent='独立工程位置 1，仅读取已保存的主车算法。场地、目标、感知和天气来自位置 1。'
        }else{
          note.textContent='可选算法来源 · '+caption
          guard.textContent=baselineHelp
        }
        for(const input of [mode,condition,rep,choices,custom])input.disabled=saved.checked
        manual.disabled=saved.checked||!ui.actions.includes('start')
        resolve()
      }
    }
    manual.onchange=()=>{
      custom.disabled=!!manual.value||!!options?.check||!ui.actions.includes('check')
      if(manual.value){
        mode.value='slot';rep.value='1';custom.checked=false;sync()
        condition.value=manual.value
        guard.textContent=manual.value==='3733'?
          '独立工程演练。使用分岔前可达的改路条件，等待你核对候选，授权窗口为 10 秒。':
          manual.value==='3976'?'独立工程演练。模拟急停按钮在车辆持续停稳后松开。须人工复位并重新评估任务。':
          '独立工程演练。输入中断 5 秒，恢复后仍须核对停稳并人工确认。'
      }else guard.textContent=baselineHelp
      resolve()
    }
    if(options?.check){
      details(main,'编辑场景检查及目标点来源',options.check)
      const {pose}=options.check
      if([pose?.x,pose?.y,pose?.yaw].every(Number.isFinite))goal.forEach(n=>n.value=pose[n.name])
      else create(proof,'p','选点尚未取得与本次条件同坐标系的回执，请核对目标点。')
    }
    create(main,'p','仅限本机仿真。验收批次必须完整录制，操作通道由适配器显式开启。','p2-help')
    let confirmed=''
    const draft=()=>{
      const value=condition.value.trim()
      const target=mode.value==='slot'?Number(value):value
      if(mode.value==='slot'?(!Number.isInteger(target)||target<1||target>4026):!/^S0[1-9]-[0-9a-f]{16}$/.test(target)){
        message.textContent='请核对条件编号或原始位置';return
      }
      if(!bound||bound.rep!==Number(rep.value)||(mode.value==='slot'?bound.slot:bound.id)!==target){
        message.textContent='请先核对冻结条件及重复号';return
      }
      if(!ui.recording_modes?.includes(record.value)){message.textContent='当前录制策略尚未接入';return}
      if(options?.check){
        const summary=options.check.summary||{}
        if(!options.check.checked_digest||options.check.issues?.length||summary.ego!==ego.value){
          message.textContent='场景检查或主车不匹配';return
        }
        const approved=options.check.pose
        if(!custom.checked||!approved||goal.some(n=>n.valueAsNumber!==approved[n.name])){
          message.textContent='目标已变化，请回原生场景重新选点检查';return
        }
        if(!ui.scene_binding){message.textContent='尚不能核对原场景的地图、版本与配置，未派发';return}
      }
      const p={[mode.value]:target,rep:Number(rep.value),record:record.value!=='off',
        config:{...config,recording:record.value}}
      if(saved?.checked){
        if(ego.options.length!==1||ego.value!=='Ego_001'||mode.value!=='slot'||target!==1||
           p.rep!==1||custom.checked||manual.value||record.value!=='locked'||
           window.t100Engineering.read()!==modules){
          message.textContent='保存的算法只支持单车工程位置 1，禁止混用其他条件';return
        }
        p.config.module_profile=modules.ref
      }
      if(manual.value){
        if(mode.value!=='slot'||target!==Number(manual.value)+Number(rep.value)-1||custom.checked){
          message.textContent='人工处置条件与位置或目标不一致。请重选交互方式';return
        }
        p.config.intervention='S-operator-v1'
      }
      if(options?.check)p.config.scene={scene_id:options.check.scene_id,revision:options.check.revision,
        digest:options.check.checked_digest,bundle:options.check.summary.bundle}
      if(custom.checked){
        if(goal.some(n=>!Number.isFinite(n.valueAsNumber))){message.textContent='目标点坐标或航向缺失';return}
        if(road){
          const fingerprint=road.binding(bound)
          if(!fingerprint){message.textContent='请在当前条件的本车道选点，并核对方向和车体占位';return}
          p.config.goal_source=fingerprint
        }
        p.goal=Object.fromEntries(goal.map(n=>[n.name,n.valueAsNumber]))
      }
      return p
    }
    const check=button(box.footer,'发车检查',async()=>{
      invalidate()
      const body=draft()
      if(!body)return
      const key=JSON.stringify([ego.value,body])
      check.disabled=true
      try{
        const result=await send(box,'check',null,body,ego.value)
        if(result?.ready===true&&result.status==='applied'&&key===JSON.stringify([ego.value,draft()])){
          confirmed=key;start.disabled=!!M.canUse('start',ui.context,ui.actions)
        }
      }finally{check.disabled=!!M.canUse('check',ui.context,ui.actions)}
    })
    const start=button(box.footer,'确认导航',async()=>{
      const body=draft()
      if(!confirmed||confirmed!==JSON.stringify([ego.value,body])){invalidate();return}
      invalidate()
      check.disabled=true
      try{
        const result=await send(box,'start',null,body,ego.value)
        await follow(box,result)
      }finally{check.disabled=!!M.canUse('check',ui.context,ui.actions)}
    },'primary')
    function invalidate(){start.disabled=true;confirmed=''}
    form.oninput=form.onchange=invalidate;invalidate()
    check.disabled=!!M.canUse('check',ui.context,ui.actions)
    message.textContent=check.disabled?'当前只读，未连接可操作的正式仿真。':'请先完成发车检查'
    check.disabled=true
    loadIndex()
  }
  function rerun(record){
    const meta=M.info(record)
    if(record.status!=='complete'||!meta?.complete)throw Error('缺少完整关联录制')
    const box=dialog('product-rerun','闭环重跑 · 仅本次生效',record.run_id)
    create(box.main,'h3',meta.label||meta.case_id)
    details(box.main,'原始运行参数与冻结条件',meta,true)
    const run=button(box.footer,'确认重跑',async()=>{
      run.disabled=true
      await send(box,'rerun',{run:record.run_id,t:record.first_ms,ego:record.ego||meta.ego},{baseline_id:record.run_id})
    })
    run.disabled=!ui.actions.includes('rerun')
    box.message.textContent=run.disabled?'适配器未开放重跑，原记录保持只读。':'将创建独立录制，原结果保留。'
  }
  return {mission,intervention,rerun,refresh}
}
