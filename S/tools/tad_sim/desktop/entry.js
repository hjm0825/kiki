(() => {
  'use strict'
  const api = '@@API@@'
  const store = () => document.querySelector('#app')?.__vue_app__?.config.globalProperties.$store
  const stage = () => document.querySelector('.stage')
  const el = (tag, text, cls) => {
    const node=document.createElement(tag)
    if(text) node.textContent=text
    if(cls) node.className=cls
    return node
  }
  let active=null, history=null, busy=false
  const status=el('output','','t100-status')
  status.id='t100-status'
  status.setAttribute('role','status')
  const legend=el('span','蓝线 · 路口车道连接','t100-road-legend')
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
  function report(message,error=false) {
    status.textContent=message
    status.title=message
    status.classList.toggle('t100-error',error)
    status.hidden=!message
  }
  async function guard(fn) {
    if(busy) return
    busy=true
    try{await fn()}catch(e){report(e.message,true)}finally{busy=false}
  }
  async function request(path,data) {
    if(data&&['/api/v2/maps','/api/v2/scenes','/api/v2/modules'].includes(path)){
      const bytes=new TextEncoder().encode(JSON.stringify(data))
      if(bytes.length>65536){
        const upload=token(),revision=data.revision??null
        const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),
          v=>v.toString(16).padStart(2,'0')).join('')
        let count=0
        for(let pos=0;pos<bytes.length;pos+=42000){
          const piece=bytes.subarray(pos,pos+42000)
          const receipt=await request(path,{action:'config_part',upload,revision,part:count,
            sha256:await sha(piece),data:btoa(String.fromCharCode(...piece))})
          if(receipt.part!==count||receipt.received!==piece.length)throw Error('配置分段回执不一致')
          count++
        }
        data={action:'config_apply',upload,revision,count,sha256:await sha(bytes)}
      }
    }
    const response=await fetch(api+path,data===undefined?{}:{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
    const reply=await response.json()
    if(!response.ok) throw Error(reply.error||('服务返回 '+response.status))
    return reply
  }
  const geometry=data=>request('/api/scenes/geometry',data)
  const sceneConfig=data=>request('/api/v2/scenes',{ego:'Ego_001',...data})
  async function ensureConfig(id,mode='migrate',source=null) {
    const scene_id=Number(id)
    const current=await sceneConfig({scene_id})
    if(current.revision)return current
    const args={scene_id,request_id:token(),action:mode,revision:0,defaults_revision:current.defaults_revision}
    if(mode==='migrate'){
      const vehicle=store().state.planners.plannerList.find(v=>v.variable==='T100')
      if(!vehicle)throw Error('请先加载 T100 车型目录')
      args.legacy=vehicle.catalogParams?.[0]?.properties?.controller||''
    }
    if(source)Object.assign(args,source)
    return sceneConfig(args)
  }
  const pendingSaves=new Map()
  window.t100BeforeSave=async(id,name)=>{
    const key=Number(id), original=Number(store().state.scenario.currentScenario?.id)
    const {ticket}=await geometry({action:'begin',id:key,name})
    if(key<=0&&original>0){
      const source=await ensureConfig(original)
      pendingSaves.set(ticket,{source_id:original,source_revision:source.revision})
    }else if(key<=0) pendingSaves.set(ticket,null)
    return ticket
  }
  window.t100AfterSave=async(id,ticket)=>{
    const source=pendingSaves.get(ticket), fresh=pendingSaves.has(ticket)
    pendingSaves.delete(ticket)
    const result=await geometry({action:'finish',id:Number(id),ticket})
    if(result.status==='valid')await ensureConfig(id,source?'copy':fresh?'create':'migrate',source)
    if(fresh){
      await window.t100Zones.inherit(Number(id))
      await window.t100Zones.open(id)
    }
    return result
  }
  window.t100InspectGeometry=async scene=>{
    if(scene?.id)await window.t100Zones.open(scene.id)
    if(!scene?.id || scene.type && scene.type!=='sim')return
    try{
      const id=Number(scene.id), result=await geometry({id})
      if(!['center_as_size','mismatch'].includes(result.status))return
      const labels={length:'长',width:'宽',height:'高',x:'中心 X',y:'中心 Y',z:'中心 Z'}
      const details=result.differences.map(d=>
        labels[d.field.split('.')[1]]+' '+(d.actual??'缺失')+' → '+d.expected.toFixed(6)+' m').join('，')
      if(result.status==='mismatch'){
        report('T100 几何不一致，请核对车型。'+details,true)
        return
      }
      const name=result.name+'-尺寸修正-'+result.revision.slice(0,8)
      if(!await confirmAction('T100 尺寸异常',details+'。保留原件，另存为「'+name+'」。',
          '另存修正副本','t100-copy-geometry'))return
      const native=store()
      if(Number(native.state.scenario.currentScenario?.id)!==id||native.state.scenario.isDirty)
        throw Error('场景已改变，请重新打开后另存')
      if((await geometry({id})).revision!==result.revision)throw Error('场景文件已改变，请重新打开')
      await native.dispatch('scenario/saveAs',{name,ext:'sim'})
      const copy=native.state.scenario.currentScenario
      if(!copy || Number(copy.id)===id || (await geometry({id:Number(copy.id)})).status!=='valid')
        throw Error('未确认修正副本，请核对场景列表')
      report('已另存并核对 T100 尺寸 · '+name)
    }catch(error){report(error.message,true)}
  }
  window.t100RenameScene=async ({id,newName})=>{
    const name=newName.replace(/\.(sim|xosc)$/i,'')
    try{
      await request('/api/scenes/rename',{id:Number(id),new_name:name})
      await store().dispatch('scenario/getScenarioList')
      const row=store().state.scenario.scenarioList.find(i=>Number(i.id)===Number(id))
      if(row?.name!==name)throw Error('原生场景库尚未完成改名')
      const current=store().state.scenario.currentScenario
      if(Number(current?.id)===Number(id))
        store().commit('scenario/updateState',{currentScenario:{...current,...row}})
      return {code:0}
    }catch(e){return {code:1,message:e.message}}
  }
  async function confirmAction(title,message,accept,buttonId){
    const dialog=el('dialog','','t100-confirm'),form=el('form'),cancel=el('button','取消'),yes=el('button',accept)
    dialog.setAttribute('aria-label',title);form.method='dialog'
    cancel.value='cancel';yes.value='confirm';yes.id=buttonId
    form.append(el('p',message),cancel,yes);dialog.append(form);document.body.append(dialog)
    const result=new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirm'),{once:true}))
    dialog.showModal()
    try{return await result}finally{dialog.remove()}
  }
  function checkNavigation(scene_id,goal_wgs84){
    const vehicle=store().state.planners.plannerList.find(v=>v.variable==='T100')
    return sceneConfig({action:'check_navigation',scene_id:Number(scene_id),goal_wgs84,
      legacy:vehicle?.catalogParams?.[0]?.properties?.controller||''})
  }
  async function locateIssue(scene,issue){
    if(active||worldJob||scene!==Number(store().state.scenario.currentScenario?.id))
      throw Error('场景已变化，请重新检查')
    const {target,key}=issue
    if(target==='events')return window.t100Events.open(request,scene,null,key)
    if(target==='elements')return window.t100Elements.open({request,scene,locate:key})
    if(target==='scene'){
      const ego=store().state.scenario.objects.find(o=>o.type==='planner')
      if(ego)await store().dispatch('scenario/selectObject',{type:ego.type,id:ego.id})
      report(issue.error,true)
      return
    }
    document.querySelector('#shortcut-planner-config')?.click()
    for(let n=0;n<80;n++){
      await sleep(100)
      const picker=document.querySelector('#t100-version-'+(target==='ego'?'planning':target))
      if(picker){picker.focus();return}
      if(!document.querySelector('#t100-ego-config'))
        Array.from(document.querySelectorAll('.planner-config-center .element-title span'))
          .find(e=>e.textContent.trim()==='算法配置')?.click()
    }
    throw Error('请在主车配置中打开 T100 算法配置')
  }
  async function prepareScene(scene,id,recording,goal_wgs84,check){
    const config=await ensureConfig(scene.id)
    if(check&&config.revision!==check.revision)throw Error('主车配置已变化，请重新检查')
    if(Object.keys(config.blockers).length)
      throw Error('请检查主车算法配置。'+Object.values(config.blockers).join('，'))
    return request('/api/v2/prepare',{scene_id:Number(scene.id),revision:config.revision,
      request_id:id,mode:check?.summary?.first_case?'platform_check':'manual',recording,goal_wgs84,checked_digest:check?.checked_digest})
  }
  let worldJob=null
  async function releaseWorld(job){
    if(!job)return false
    if(job===worldJob)worldJob=null
    await request('/api/release',{token:job.token})
    return true
  }
  function unloadWorld(){
    return new Promise((ok,fail)=>window.t100Native.unSetup(s=>{
      if(s.retCode===1||s.retCode===2)ok()
      else if(s.retCode!==0)fail(Error('无法卸载当前原生场景'))
    }))
  }
  window.t100World={
    current:()=>worldJob,
    release:releaseWorld,
    async setup(scene,usesT100,nativeSetup,callback){
      window.t100Workspace.cancelPick()
      if(worldJob){
        const previous=worldJob
        await unloadWorld()
        await releaseWorld(previous)
      }
      const job=usesT100&&scene.traffictype!=='simrec'?await prepareScene(scene,token(),'off'):null
      worldJob=job
      try{
        if(job)await request('/api/v2/native',{action:'claim',token:job.token})
        nativeSetup(job?.scenario_path||scene.path,async(status,errors)=>{
          if(job&&job!==worldJob)return
          if(job&&status.retCode===1){
            try{await request('/api/v2/native',{action:'confirm',token:job.token})}
            catch(e){
              report(e.message,true)
              window.t100Native.desktop.autoplay=null
              await unloadWorld()
              await releaseWorld(job)
              return callback({...status,retCode:3},errors)
            }
          }else if(job&&status.retCode!==0)await releaseWorld(job)
          return callback(status,errors)
        })
      }catch(e){await releaseWorld(job);throw e}
    }
  }
  function configure(host) {
    window.t100Modules.mount(host,{request,sceneConfig,ensureConfig,token,
      scene:()=>store().state.scenario.currentScenario, running:()=>!!(active||worldJob)})
  }
  const token=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('')
  function visiblePlayer(show){
    stage()?.classList.toggle('t100-player-visible',show)
    window.t100Workspace.mode(show)
    legend.hidden=show||!!history
    if(show){
      const view=stage()?.querySelector('.player')
      if(view?.clientWidth)window.t100Native.player.resize(view.clientWidth,view.clientHeight)
    }
  }
  async function closeHistory(){
    const old=history
    if(!old)return
    history=null
    await old.component?.dispose()
    old.host.remove();visiblePlayer(false);refreshHistoryList()
  }
  async function openHistory(id,at=0,candidateId='',p2=null,live=null){
    if(p2){
      // A listening map service can still be importing this recording's site.
      // Wait for the existing import before handing the map to PlayerScene.
      const tip='正在初始化录制地图和车辆目录…'
      if(!scenesSettled)report(tip)
      const problem=await scenesReady
      if(problem)throw Error(problem)
      if(status.textContent===tip)report('')
      if(live){
        // Never present an old sample as live after a slow import.
        const current=await request('/api/p2/live')
        if(current.run?.run_id!==id||current.run.status!=='recording'||!current.packet)
          throw Error('实况已结束或运行已切换，请重新选择')
        const issue=window.t100P2.checkRun(current.run,p2,true)||
          window.t100P2.checkFrame(current.packet,current.run)
        if(issue)throw Error(issue)
        if(current.packet.sample_ms<live.packet.sample_ms)throw Error('实况时钟回退，请重新选择')
        live=current
      }
    }
    if(active)throw Error('请先停止导航')
    window.t100Workspace.cancelPick()
    if(store().state.scenario.playingStatus==='playing')throw Error('请先暂停原生播放')
    await closeHistory()
    const host=el('section','','t100-history');host.id='t100-history';stage().append(host)
    history={host,id}
    try{
      history.component=window.t100Replay.mount(host,{api,baselineId:id,candidateId,initialTime:at,setPlayerVisible:visiblePlayer,p2,live,
        close:closeHistory,central:stage().querySelector('.player')})
      await history.component.ready
    }catch(err){await closeHistory();throw err}
  }
  let listEpoch=0,p2Enabled=Promise.resolve(false)
  const renderedP2=new WeakMap()
  const retention='/api/v2/retention'
  async function lockRun(r){
    if(r.locked&&!await confirmAction('解锁录制','解锁后将立即检查保留期限和容量，超限时这条录制可能被清理。','解锁','t100-unlock-now'))return
    const reply=await request(retention,{run_id:r.run_id,request_id:token(),revision:r.lock_revision,locked:!r.locked})
    if(active?.token===r.run_id)Object.assign(active.record,{locked:true,lock_revision:reply.revision})
    await refreshHistoryList()
  }
  async function retentionSettings(){
    const cfg=await request(retention)
    const dialog=el('dialog','','t100-confirm')
    dialog.id='t100-retention'
    dialog.innerHTML='<form method="dialog"><b>系统设置 · 录制留存</b>'+
      '<label><input type="checkbox" name="enabled"> 自动清理</label>'+
      '<label>保留天数 <input name="days" required type="number" min="0.001" step="any"></label>'+
      '<label>容量上限（GB）<input name="gb" required type="number" min="0.001" step="any"></label>'+
      '<p>只清理已结束且未锁定的新版录制。保存后立即检查，按时间从早到晚清理至两项均满足。锁定记录不占额度。</p>'+
      '<button value="cancel" formnovalidate>取消</button><button value="save">保存设置</button></form>'
    const form=dialog.querySelector('form')
    form.enabled.checked=cfg.enabled;form.days.value=cfg.days;form.gb.value=cfg.gb
    const done=new Promise(resolve=>dialog.onclose=resolve)
    document.body.append(dialog);dialog.showModal()
    try{
      await done
      if(dialog.returnValue==='save'){
        await request(retention,{request_id:token(),revision:cfg.revision,enabled:form.enabled.checked,
          days:form.days.valueAsNumber,gb:form.gb.valueAsNumber})
        await refreshHistoryList()
      }
    }finally{dialog.remove()}
  }
  async function refreshHistoryList(){
    const list=document.querySelector('#t100-project-recordings')
    if(!list)return
    const version=++listEpoch
    const data=await request('/api/runs')
    const readonly=data.readonly
    const runs=data.runs.some(r=>r.snapshot?.p2_mvp)&&!await p2Enabled?
      data.runs.filter(r=>!r.snapshot?.p2_mvp):data.runs
    if(!list.isConnected||version!==listEpoch)return
    if(readonly){
      document.querySelector('#t100-retention-settings').hidden=true
      const batches=document.querySelector('#t100-batches')
      if(!batches.hidden)batches.textContent='正式基线报告与回放'
    }
    // Closing a replay can complete its refresh between pointerdown and click.
    // Preserve focus and open event menus only for the same read-only P2 list.
    const snapshot=readonly===true&&runs.length&&runs.every(r=>r.snapshot?.p2_mvp)?
      JSON.stringify(runs):null
    if(snapshot&&renderedP2.get(list)===snapshot&&list.childElementCount===runs.length)return
    renderedP2.delete(list)
    list.replaceChildren()
    if(!runs.length){list.append(el('p','暂无录制'));return}
    for(const r of runs){
      const row=el('div','','t100-record-row'),open=el('button'),del=el('button','删除')
      const p2=r.snapshot?.p2_mvp
      const name=p2?'P2 · '+window.t100P2.name(p2):r.snapshot?.scene_name||r.snapshot?.map_name||'录制'
      const state=({complete:r.outcome?.arrived?'到达':({failed:'失败',timeout:'超时'})[r.outcome?.status]||'结束',
        recording:'写入中',interrupted:'中断',unreadable:'无法读取'})[r.status]||r.status
      open.textContent='播放 · '+name+' · '+state+(r.created_utc?' · '+new Date(r.created_utc).toLocaleString('zh-CN'):'')
      open.disabled=p2?!!window.t100P2.checkRun(r,p2):r.status==='unreadable'
      open.title=[name,r.scheme_name||[r.version?.id,r.control?.id].filter(Boolean).join(' + '),r.run_id].join(' · ')
      const lock=el('button',r.locked?'🔒':'🔓')
      lock.dataset.lockRun=r.run_id
      lock.disabled=open.disabled||r.locked&&(r.status==='recording'||!!r.campaign)
      const reason=({collision:'主车碰撞',script_collision:'脚本对象碰撞',emergency_stop:'LP 发出急停指令',
        severe:'模块严重诊断',tracker_fault:'控制器故障',failed:'任务失败',timeout:'测试超时',policy:'录制策略',
        control_exit:'控制模块提前退出',control_timeout:'控制请求超时',writer_exit:'录制意外中断',
        recording_error:'记录缺失或异常'})[r.lock_reason]||r.lock_reason
      lock.title=(r.locked?'已锁定':'未锁定')+(reason?' · '+reason:'')
      lock.setAttribute('aria-label',r.campaign?'批量录制始终锁定':r.locked?'解锁录制':'锁定录制')
      lock.onclick=()=>guard(()=>lockRun(r))
      open.dataset.runId=r.run_id;del.dataset.deleteRun=r.run_id;del.disabled=r.status==='recording'||r.locked
      open.onclick=()=>guard(()=>openHistory(r.run_id,p2?r.first_ms??0:0,'',p2))
      del.onclick=()=>guard(async()=>{
        if(!await confirmAction('删除录制','删除「'+name+'」这次录制？','删除录制','t100-delete-now'))return
        await request('/api/runs/delete',{run_id:r.run_id})
        if(history){
          const displayed=['#t100-baseline','#t100-candidate'].some(key=>document.querySelector(key)?.value===r.run_id)
          if(displayed)await closeHistory()
          else await history.component.refresh?.()
        }
        await refreshHistoryList()
      })
      if(p2){
        row.append(open);open.style.gridColumn='1/-1'
        if(open.disabled)open.textContent=name+' · '+state+' · 无完整回放'
      }else row.append(open,lock,del)
      list.append(row)
      if(!p2 && r.baseline_id && runs.some(other=>other.run_id===r.baseline_id)){
        const compare=el('button','闭环对照 · '+r.baseline_id.slice(0,8)+' / '+r.run_id.slice(0,8))
        compare.dataset.compareRun=r.run_id
        compare.disabled=r.status==='recording'||open.disabled
        compare.onclick=()=>guard(()=>openHistory(r.baseline_id,0,r.run_id))
        list.append(compare)
      }
      if(!open.disabled){
        const menu=el('details','','t100-record-events')
        menu.append(el('summary','定位事件'))
        menu.ontoggle=async()=>{
          if(!menu.open||menu.children.length>1)return
          const status=el('small','正在读取…');menu.append(status)
          try{
            const {markers}=await request('/api/v2/runs/'+r.run_id+'?markers=1')
            status.textContent=markers.length?'':'无已记录事件'
            for(const {name,sim_ms} of markers){
              const jump=el('button',(sim_ms/1000).toFixed(2)+' s · '+name)
              jump.dataset.at=sim_ms
              jump.onclick=()=>guard(()=>openHistory(r.run_id,sim_ms,'',p2))
              menu.append(jump)
            }
          }catch(e){status.textContent=e.message}
        }
        row.append(menu)
      }
    }
    if(snapshot)renderedP2.set(list,snapshot)
  }
  async function editForGoal(){
    if(active)throw Error('请先停止当前导航')
    await closeHistory()
    const s=store()
    if(s.state.scenario.status==='playing'){
      if(s.state.scenario.playingStatus==='playing')throw Error('请先暂停原生播放')
      await s.dispatch('scenario/switchStatus','modifying')
    }
    if(s.state.scenario.status!=='modifying')throw Error('请先返回场景编辑')
  }
  function publish(run,phase,sample){
    if(active!==run)return
    run.phase=phase
    if(Number.isFinite(sample))run.sample=sample
    status.dataset.sampleMs=String(run.sample??'')
    status.dataset.runId=run.token
    window.dispatchEvent(new CustomEvent('t100-navigation',{detail:{token:run.token,phase,sample_ms:run.sample}}))
  }
  async function finish(run,message,error=false){
    if(active!==run)return
    if(run.preparing)await request('/api/release',{token:run.token})
    if(active!==run)return
    publish(run,'idle');active=null;visiblePlayer(false);report(message,error)
    await refreshHistoryList()
  }
  async function command(name){
    const run=active
    if(!run||run.cancelled||run.action||!['paused','running'].includes(run.phase))return
    run.action=true
    try{
      await request('/api/'+name,{token:run.token})
    }finally{run.revision++;run.action=false}
  }
  async function stopRun(manual=false){
    const run=active
    if(!run)return
    if(run.stop)return run.stop
    run.cancelled=true;publish(run,'stopping')
    report('正在停止导航')
    run.stop=(async()=>{
      await request('/api/stop',{token:run.token,manual:manual===true})
      await run.preparing?.catch(()=>{})
      await run.render?.catch(()=>{})
      await finish(run,'')
    })().catch(e=>{
      run.cancelled=false;run.stop=null;publish(run,'running')
      report(e.message,true);throw e
    })
    return run.stop
  }
  async function display(run,packet,ticket,returning=false){
    const painting=run.painting={}
    await window.t100Replay.paint(window.t100Native.player,packet,run.record)
    if(active!==run||run.cancelled||run.painting!==painting||ticket!==run.reviewTicket)return
    if(returning)run.review=false
    try{
      window.t100Workspace.frame(packet,run.record,!run.review&&packet.frame?.world?trigger=>{
        if(active!==run||run.cancelled)throw Error('运行已结束')
        return intervene({trigger})
      }:null)
    }catch(e){
      if(returning)run.review=true
      throw e
    }
  }
  async function review(at){
    const run=active
    if(!run||run.cancelled||!run.packet||run.action||document.querySelector('#t100-temporary'))
      throw Error('请先完成实时操作')
    if(at!==null&&(!run.record.record||!Number.isInteger(at)||at<0||at>run.packet.sample_ms))
      throw Error('此时刻无可回溯的录制')
    const ticket=run.reviewTicket={}
    run.review=true
    window.t100Intervention.close()
    window.t100Analysis.refresh()
    if(at===null){
      await display(run,run.packet,ticket,true)
      return
    }
    const packet=await request('/api/runs/'+run.token+'/frame?native=1&sim_ms='+at)
    if(active!==run||run.cancelled||run.reviewTicket!==ticket)return
    if(packet.sample_ms!==at||!packet.frame)throw Error('此帧缺失，保留原查看位置，可返回实时')
    await display(run,packet,ticket)
  }
  async function poll(run){
    let last=-1,prepared=false,failSince=0
    while(active===run&&!run.cancelled){
      let data
      const revision=run.revision
      try{
        data=await request('/api/live/'+run.token)
        if(active!==run||run.cancelled)return
        if(run.action||revision!==run.revision){await sleep(60);continue}
        const {phase,packet,record}=data
        run.packet=packet
        run.record=record
        run.savedTuning=data.saved_tuning||[]
        run.interventions=data.interventions||[]
        run.previews=data.previews||[]
        if(data.error)throw Error(data.error)
        if(packet?.frame&&record&&packet.sample_ms!==last){
          run.render=(async()=>{
            if(!prepared){
              visiblePlayer(true)
              await window.t100Replay.prepare(window.t100Native.player,record,api)
              prepared=true
            }
            if(active!==run||run.cancelled)return
            if(!run.review){
              await display(run,packet,run.reviewTicket)
              if(!run.review)last=packet.sample_ms
            }
          })()
          await run.render
        }
        if(active!==run||run.cancelled)return
        if(['complete','completed','ended','idle','stopped','interrupted','failed','error'].includes(phase)){
          const out=record?.outcome||{},reason=out.reason||(out.arrived?'到达终点':out.collision?'发生碰撞':'导航结束')
          await finish(run,reason);return
        }
        if(!run.action&&revision===run.revision)publish(run,phase==='paused'?'paused':prepared?'running':'loading',packet?.sample_ms)
        report(data.step_error||(prepared?'':run.label+' · 等待第一帧'),!!data.step_error);failSince=0
      }catch(e){
        if(active!==run||run.cancelled)return
        if(data?.error||Date.now()-(failSince||=Date.now())>10000){
          try{await stopRun()}catch{}
          report(e.message,true);return
        }
        report(e.message,true)
      }
      await sleep(120)
    }
  }
  async function start(options){
    if(active)return
    if(!Array.isArray(options?.goal_wgs84)||options.goal_wgs84.length!==2||
       !options.goal_wgs84.every(Number.isFinite))throw Error('请选择地图车道上的导航目标')
    const native=store(),scenario=native.state.scenario,scene=scenario.currentScenario
    function checkEditor(){
      if(!scene?.id||options.check?.scene_id!==Number(scenario.currentScenario?.id)||!options.check?.checked_digest||
          scenario.isDirty||scenario.status!=='modifying'||history||worldJob)
        throw Error('请返回场景编辑，保存场景并重新检查导航配置')
    }
    checkEditor()
    const run={token:token(),label:scene.name,phase:'loading',sample:0,revision:0,cancelled:false}
    active=run;publish(run,'loading');report('准备导航 · '+scene.name)
    try{
      await native.dispatch('planners/getAllCatalogs')
      if(active!==run||run.cancelled)return
      checkEditor()
      run.preparing=prepareScene(scene,run.token,options.recording,options.goal_wgs84,options.check)
      const job=await run.preparing
      run.token=job.token
      if(active!==run||run.cancelled)return
      checkEditor()
      await request('/api/start',{token:run.token})
      if(active===run&&!run.cancelled)poll(run)
    }catch(e){
      if(active===run&&!run.cancelled){await finish(run,e.message,true);throw e}
    }
  }
  async function intervene(values){
    const run=active,packet=run?.packet
    if(run?.review)throw Error('请先返回实时画面')
    if(!run||run.cancelled||run.action||!packet?.frame?.world||!['running','paused'].includes(run.phase))
      throw Error('请等待实时世界帧')
    const body={...values,request_id:token(),scene_epoch:packet.frame.world.epoch}
    if('steps' in body||'duration_ms' in body)body.at_ms=packet.sample_ms
    else if(run.phase==='paused')body.frozen_ms=packet.sample_ms
    if(body.navigation)body.task=packet.frame.navigation.task
    run.action=true
    try{return await request('/api/v2/sessions/'+run.token+'/actions',body)}
    finally{run.revision++;run.action=false}
  }
  window.t100Navigation={start,stop:()=>stopRun(true),pause:()=>command('pause'),resume:()=>command('resume'),editForGoal,
    lock:()=>active?.record?.record&&!active.record.locked&&lockRun(active.record),
    intervene,review,reviewing:()=>!!active?.review,current:()=>active?.packet,previews:()=>active?.previews||[],
    record:()=>active?.record,savedTuning:()=>active?.savedTuning||[],sceneConfig,checkNavigation,locateIssue,
    interventions:()=>active?.interventions||[]}
  document.addEventListener('click',event=>{
    const item=event.target.closest?.('#shortcut-play,#shortcut-scenario-edit,.playlist .playlist-item')
    if(!item)return
    window.t100Workspace.cancelPick()
    if(active){
      event.preventDefault();event.stopImmediatePropagation()
      if(item.id==='shortcut-scenario-edit')stopRun().catch(e=>report(e.message,true))
      else report('请先停止导航再切换播放工作区',true)
    }else if(history&&item.id!=='shortcut-play'){
      event.preventDefault();event.stopImmediatePropagation()
      closeHistory().then(()=>item.click()).catch(e=>report(e.message,true))
    }
  },true)
  function install(){
    const system=document.querySelector('.nav-menu [data-menu-key="4.1"]')?.closest('.sub-menu')
    if(system&&!system.querySelector('#t100-system-retention')){
      const item=el('li','','sub-menu-item'),title=el('div','','sub-menu-title')
      title.id='t100-system-retention';title.dataset.menuKey='4.retention'
      title.append(el('span','录制留存设置'))
      title.onmouseup=()=>guard(retentionSettings)
      item.append(title);system.append(item)
    }
    const playlist=document.querySelector('.left-bar .playlist')
    if(playlist&&!playlist.querySelector('#t100-project-recordings')){
      const section=el('details','','t100-history-list');section.open=true
      const caption=el('summary','项目录制'),list=el('div')
      const settings=el('button','录制留存设置')
      settings.id='t100-retention-settings';settings.onclick=()=>guard(retentionSettings)
      const batches=el('button','批量测试与报告')
      batches.id='t100-batches'
      batches.onclick=()=>guard(()=>window.t100Batches(request,token,openHistory))
      list.id='t100-project-recordings';section.append(caption,settings,batches,list);playlist.prepend(section)
      p2Enabled=window.t100P2.install({list,batches,request,guard,openHistory,
        openLive:live=>openHistory(live.run.run_id,0,'',live.run.snapshot.p2_mvp,live)})
      refreshHistoryList().catch(e=>report(e.message,true))
    }
    for(const host of document.querySelectorAll('.module-management,#t100-ego-config'))
      if(!host.querySelector('.t100-settings'))configure(host)
    const canvas=stage()
    const tabs=Array.from(document.querySelectorAll('[role="tablist"],.el-tabs__nav')).find(t=>
      t.textContent.includes('场景库')&&t.textContent.includes('模型库'))
    if(tabs&&!tabs.querySelector('#t100-business')){
      const button=el('button','业务元素')
      button.id='t100-business'
      button.onclick=()=>guard(async()=>{
        if(active||worldJob)throw Error('请先结束当前运行')
        await window.t100Elements.open({request,scene:Number(store().state.scenario.currentScenario?.id)})
      })
      const events=el('button','事件')
      events.id='t100-events'
      events.onclick=()=>guard(async()=>{
        if(active||worldJob)throw Error('请先结束当前运行')
        await window.t100Events.open(request,Number(store().state.scenario.currentScenario?.id))
      })
      tabs.classList.add('t100-scene-tabs')
      tabs.append(events,button)
    }
    const strip=canvas?.querySelector('.map-interaction')
    if(strip)window.t100Zones.mount(strip,request,report)
    if(strip&&!strip.querySelector('#t100-map-edit')){
      const button=el('button','图','t100-tool')
      button.id='t100-map-edit'
      button.title='业务地图 · 编辑副本'
      button.setAttribute('aria-label',button.title)
      button.onclick=()=>window.t100MapEditor.open({request,token,
        current:()=>Number(store().state.scenario.currentScenario?.id),
        refresh:()=>store().dispatch('scenario/getScenarioList')})
      strip.append(button)
    }
    if(canvas&&!canvas.contains(status))canvas.append(legend,status)
  }
  const observer=new MutationObserver(install)
  observer.observe(document.body,{childList:true,subtree:true})
  status.hidden=true
  let scenesSettled=false
  const scenesReady=(async()=>{
    let failure
    for(let i=0;i<45;i++){
      try{
        if(store()){
          await request('/api/scenes/initialize',{})
          await store().dispatch('planners/getAllCatalogs')
          await store().dispatch('scenario/getScenarioList')
          return
        }
      }catch(e){failure=e}
      await sleep(600)
    }
    const reason=failure?.message||'原生场景库未初始化'
    report(reason,true)
    return reason
  })().finally(()=>{scenesSettled=true})
  install()
})()
