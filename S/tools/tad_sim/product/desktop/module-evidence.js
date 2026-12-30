'use strict'

// Q17 • The scene's exact version + values survive missing packages.
// Import and native registration stay with S. No version is dispatched here.
window.t100ModuleEvidence=(()=>{
  function equal(a,b){
    if(a===b)return true
    if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false
    return Object.keys(a).length===Object.keys(b).length&&
      Object.keys(a).every(k=>Object.hasOwn(b,k)&&equal(a[k],b[k]))
  }
  function sameScene(before,after){
    if(!before?.revision||before.revision!==after?.revision||!equal(before.config,after.config))
      throw Error('场景或已保存配置已变化，请重新打开主车配置')
  }
  function verifyCandidate(saved,role,version,candidate){
    const id=saved.config?.versions?.[version]?.identity
    if(!id||saved.config.selected?.[role]!==version||id.version!==version||id.role!==role||
       !id.registration||!id.build_sha256||!id.parameter_sha256||!equal(candidate?.identity,id))
      throw Error('候选与保存的具体版本、构建或配置身份不符，未导入')
  }
  function recover({role,label,version,ego,sceneId,sceneName,request,sceneConfig,saved,
                    check,refresh,popup,field,button}){
    const old=saved.config.versions[version]
    const title=sceneName+' · '+ego+' · '+label+' · '+version
    const box=popup('原版本复查 · '+title)
    box.dialog.dataset.moduleRecovery=role
    box.actions.querySelector('#t100-dismiss').textContent='暂不处理'
    const info=field('details')
    info.append(field('summary','原版本身份与固定参数'),field('pre',JSON.stringify(old,null,2)))
    info.open=true
    box.body.append(field('p','保留本车已保存的版本和参数。只接受身份一致的原包，发车另需检查。'),info)
    const busy=fn=>async()=>{
      if(box.dialog.hasAttribute('aria-busy'))return
      box.dialog.setAttribute('aria-busy','true')
      try{await fn()}catch(e){box.status.textContent=e.message}
      finally{box.dialog.removeAttribute('aria-busy')}
    }
    const stillSelected=()=>{
      if(!box.dialog.open)throw Error('已取消')
      check()
    }
    const read=async()=>{
      stillSelected()
      const current=await sceneConfig({scene_id:sceneId,ego})
      stillSelected()
      sameScene(saved,current)
      return current
    }
    const recheck=async()=>{
      const current=await read()
      await refresh(current)
      const error=current.blockers[role]
      box.status.textContent=error?'尚未恢复 · '+error:'原版本和参数已复核，其余配置不变。请重新检查发车条件。'
      box.dialog.dataset.restored=String(!error)
    }
    const options=field('div')
    async function scan(directory){
      options.replaceChildren()
      box.status.textContent='正在核对原包…'
      await read()
      const data=await request('/api/modules/scan',directory===null?{engineering:true}:{directory})
      const matches=data.packages.filter(x=>x.kind===role&&x.name===old.identity.registration)
      for(const item of matches){
        const get=()=>request('/api/p2/module-candidate?token='+encodeURIComponent(item.token))
        const candidate=await get()
        stillSelected()
        if(!equal(candidate.identity,old.identity))continue
        const b=button('导入原包 · '+item.file,busy(async()=>{
          await read()
          const latest=await get()
          stillSelected()
          verifyCandidate(saved,role,version,latest)
          if(!equal(candidate,latest))throw Error('扫描候选已改变，请重新扫描')
          b.disabled=true
          box.status.textContent='正在导入原包并重新核对…'
          await request('/api/modules/import',{token:item.token})
          await recheck()
        }))
        b.dataset.recoverPackage=item.name
        options.append(b,field('pre','包摘要 '+candidate.sha256))
      }
      box.status.textContent=options.childElementCount?'请选择已核对身份的原包':'未找到身份一致的原包，保留原配置'
    }
    if(old.identity.engineering)box.body.append(
      button('核对本机工程原包',busy(()=>scan(null)),'product-recovery-scan'))
    else box.body.append(button('查找发行版原包',busy(()=>scan('')),'product-recovery-scan'),
      button('选择文件夹',busy(async()=>{
        const dir=await window.t100Native.chooseModuleFolder()
        if(dir)await scan(dir)
      })))
    box.body.append(button('重新核对',busy(recheck),'product-recovery-check'),options)
  }
  function verifyLoaded(data,item,run,m){
    const ensure=ok=>{if(!ok)throw Error('载入凭证与所选主车、版本、时钟或录制不一致')}
    ensure(data?.run_id===run.run_id&&run.run_id===item.run_id&&run.status==='complete'&&
      item.complete===true&&m?.complete===true&&run.first_ms===0&&run.last_ms===data.last_ms&&
      run.frame_count===data.frames&&data.frames>0&&data.last_ms===(data.frames-1)*50&&
      data.ego===m.ego&&run.ego===m.ego&&data.acceptance===m.acceptance&&
      typeof m.acceptance==='boolean'&&item.engineering===!m.acceptance&&
      ['case_id','repeat','slot','condition_hash'].every(k=>item[k]===m[k]&&m[k]===data[k])&&
      m.build===data.build&&m.version==='P2.0.0'&&m.controller_version==='C1.0.0'&&
      (!item.campaign||item.campaign===data.proof?.campaign))
    const {planning,control}=data.members
    for(const member of [planning,control]){
      const role=member===planning?'planning':'control'
      ensure(member.role===role&&member.token===run.run_id&&member.identity.role===role&&
        member.manifest_digest===data.proof.input_digest&&equal(run.sdk_members?.[role],member.identity))
    }
    ensure(planning.identity.build_sha256===data.build&&planning.identity.version===m.version&&
      planning.identity.candidate===true&&control.identity.version===m.controller_version&&
      control.identity.frozen===true&&Object.keys(control.identity.effective_parameters).length>0&&
      (item.engineering||equal(item.evidence?.archive,data.proof.archive)))
    const profile=data.module_profile,edit=control.identity.engineering_edit
    if(edit||profile){
      const proof=data.proof.module_receipt,trace=data.proof.tracker_readback
      if(!proof)throw Error('缺少原生场景、保存配置或工作台交接原件，仅可回放，无法核实编辑来源')
      const first=trace?.first_rejected
      ensure(trace&&edit&&profile&&item.engineering===true&&data.acceptance===false&&profile.ego===data.ego&&
        trace.parameters_sha256===edit.parameters_sha256&&trace.frames===data.frames&&
        trace.controller_pid===control.pid&&Number.isSafeInteger(trace.planner_pid)&&trace.planner_pid>0&&
        ![planning.pid,control.pid].includes(trace.planner_pid)&&
        [trace.accepted_frames,trace.tracker_frames].every(n=>Number.isSafeInteger(n)&&n>=0&&n<=trace.frames)&&
        (trace.accepted_frames===trace.frames?first===null:
          first&&Number.isSafeInteger(first.ms)&&first.ms>=0&&first.ms%50===0&&
          first.ms<=trace.accepted_frames*50&&typeof first.reason==='string'&&first.reason.trim()&&
          (first.lease_gap_s===null||Number.isFinite(first.lease_gap_s)&&first.lease_gap_s>0))&&
        Array.isArray(data.witnesses)&&data.witnesses.every(x=>x.planner_pid===trace.planner_pid)&&
        proof.protocol==='S-native-modules-v1'&&proof.campaign===data.proof.campaign&&
        proof.run_id===run.run_id&&proof.profile_sha256===edit.profile_sha256&&
        /^[0-9a-f]{32}$/.test(proof.request_id)&&proof.request_id!==run.run_id&&
        [proof.case_sha256,proof.origin_sha256,proof.record_sha256,proof.package_sha256]
          .every(v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v))&&
        profile.schema===1&&profile.slot===data.slot&&profile.planner_sha256===data.build&&
        profile.control_sha256===control.identity.build_sha256&&
        profile.parameter_sha256===control.identity.parameter_sha256&&
        profile.speed==='envelope.v1'&&Object.keys(profile.parameters).length===7&&
        equal(profile.parameters,control.identity.effective_parameters)&&
        [profile.scene_id,profile.revision].every(n=>Number.isSafeInteger(n)&&n>0)&&
        [profile.config_sha256,profile.source_scene_sha256,edit.profile_sha256,edit.parameters_sha256]
          .every(v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)))
    }
    const samples=[...new Set([0,Math.min(50,data.last_ms),data.last_ms])]
    ensure(equal(data.witnesses.map(x=>x.ms),samples))
    for(const x of data.witnesses){
      const h=x.receipt.header
      ensure(h.instance===run.run_id&&h.context.ego===run.ego&&h.context.task===run.run_id&&
        h.stamp_ms===x.ms&&x.controller_pid===control.pid&&typeof x.tracker_executed==='boolean')
    }
  }
  async function show({M,ui,create,button,dialog,details,request},item,run,open){
    const meta=M.info(run)
    if(ui.historical||!meta||window.t100P2.checkRun(run,item))throw Error('所选主车或录制不符')
    const {main,root,footer,message}=dialog('product-module-evidence','实际载入 · '+run.ego+' · 位置 '+item.slot,
      [item.label,'第 '+item.repeat+' 次',item.engineering?'工程实录，不计正式验收':'正式批次实录','原判 '+M.val(item.verdict)].join(' · '))
    message.textContent='正在核对原件、SDK 进程和控制回执…'
    button(footer,'返回',()=>root.close())
    try{
      if(item.scope_issue||item.receipt_issue||item.condition_issue||item.complete!==true)
        throw Error(item.scope_issue||item.receipt_issue||item.condition_issue||'本次录制未完整结束')
      const data=await request('/api/p2/module-evidence?run_id='+encodeURIComponent(run.run_id))
      if(!root.open)return
      verifyLoaded(data,item,run,meta)
      const {planning,control}=data.members
      create(main,'p',data.proof.campaign+' · '+data.sdk+' · '+data.frames+' 帧 · 0 至 '+M.time(data.last_ms))
      if(data.module_profile){
        const profile=data.module_profile
        create(main,'p','工程参数实装 · 来源场景 '+profile.scene_id+' · '+profile.ego+' · 修订 '+profile.revision+
          '。仅带入已保存算法，使用独立工程场地。C1 原包保持冻结，本次参数单独记录。')
        create(main,'p','本机工作台已核对本次交接的原生场景、保存配置和版本登记。包摘要来自发车时的私库核验。','p2-help')
        const trace=data.proof.tracker_readback
        const readback=create(main,'p','C1 七项参数逐拍一致 '+trace.frames+' 帧 · 接受 '+trace.accepted_frames+
          ' 帧 · 跟踪器实际执行 '+trace.tracker_frames+' 帧')
        readback.dataset.trackerRun=data.run_id
        const first=trace.first_rejected
        if(first){
          const delay=first.lease_gap_s===null?'间隔缺证':'续期间隔 '+first.lease_gap_s.toFixed(3)+' s'
          const rejection=create(main,'p','首次拒绝 '+first.ms+' ms · '+delay+' · '+first.reason,'module-warning')
          rejection.dataset.rejectedAt=String(first.ms)
        }
        window.t100StorageTimeline.show({main,create,button,details,M,data},async ms=>{
          ui.lpTarget=null
          root.close()
          await open(ms)
        })
        details(main,'编辑配置与实装摘要',{profile,edit:control.identity.engineering_edit,
          receipt:data.proof.module_receipt,tracker:trace}).dataset.moduleRaw='editor'
      }else create(main,'p','本次运行的载入回执仅对应下列候选与冻结控制器。配置编辑和原包导入均需另行发车核验。','p2-help')
      const table=create(main,'table')
      const row=(parent,tag,values)=>{
        const tr=create(parent,'tr')
        for(const text of values)create(tr,tag,text)
        return tr
      }
      row(table,'th',['角色','实际版本','SDK 注册名','进程','构建摘要前缀'])
      for(const [title,sdk] of [['规划候选',planning],['控制',control]]){
        row(table,'td',[title,sdk.identity.version,sdk.registration,sdk.pid,
          sdk.identity.build_sha256.slice(0,12)]).dataset.moduleRole=sdk.role
      }
      create(main,'h3',control.identity.registration+' · 控制实载参数')
      const parameters=create(main,'div',null,'p2-fields')
      for(const [key,value] of Object.entries(control.identity.effective_parameters)){
        const cell=create(parameters,'div')
        create(cell,'p',key,'p2-help')
        create(cell,'strong',value).dataset.moduleParameter=key
      }
      create(main,'p','依据为控制进程 Reset 和下列反馈帧。规划候选只提供构建及源码身份，未提供可独立核对的逐项参数。','p2-help')
      create(main,'h3','回执抽查 · 规划计算进程 '+data.witnesses[0].planner_pid)
      const checks=create(main,'table')
      row(checks,'th',['实录时刻','控制反馈','跟踪器','原始帧'])
      for(const x of data.witnesses){
        const tr=row(checks,'td',[M.time(x.ms),x.receipt.accepted?'接受':'未接受',x.tracker_executed?'已执行':'未执行'])
        button(create(tr,'td'),'查看',async()=>{
          ui.lpTarget=null
          root.close()
          await open(x.ms)
        }).dataset.moduleAt=String(x.ms)
      }
      details(main,'双模块 Reset 身份与输入摘要',data.members).dataset.moduleRaw='members'
      details(main,'各抽查帧的控制回执',data.witnesses).dataset.moduleRaw='witnesses'
      details(main,'批次、SDK 服务与归档摘要',data.proof).dataset.moduleRaw='proof'
      message.textContent='已核对 · '+run.run_id
      root.dataset.moduleVerified=run.run_id
    }catch(e){
      if(!root.open)return
      main.replaceChildren()
      create(main,'p','载入证据不足 · '+e.message,'p2-attention')
      message.textContent='无法确认本次实载，保留录制与原判'
    }
  }
  return {equal,sameScene,verifyCandidate,recover,verifyLoaded,show}
})()
