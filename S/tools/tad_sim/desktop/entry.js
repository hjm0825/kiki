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
    const response=await fetch(api+path,data===undefined?{}:{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
    const reply=await response.json()
    if(!response.ok) throw Error(reply.error||('服务返回 '+response.status))
    return reply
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
  const ego=()=>store().state.planners.plannerList.find(v=>v.variable==='T100')
  const schemes=()=>store().state['module-set'].scheme?.schemes||[]
  async function selected() {
    const name=ego()?.catalogParams?.[0]?.properties?.controller
    const config=await request('/api/config?roads=0')
    const scheme=config.schemes.find(item=>item.name===name)
    if(!scheme) throw Error('请在主车配置中选择已登记的模组')
    return {version:scheme.planning,control:scheme.control,scheme_id:scheme.id,scheme_name:scheme.name}
  }
  // WorldSim's native coordinator owns playback. The project SDK modules also
  // need the release and map manifest beside the execution copy of a T100 scene.
  let worldJob=null
  async function releaseWorld(job){
    if(!job)return false
    if(job===worldJob)worldJob=null
    await request('/api/release',{token:job.token})
    return true
  }
  window.t100World={
    current:()=>worldJob,
    release:releaseWorld,
    async setup(scene,usesT100,nativeSetup,callback){
      const previous=worldJob
      const job=usesT100&&scene.traffictype!=='simrec'
        ?await request('/api/prepare',{scene_id:Number(scene.id),...await selected(),record:false}):null
      worldJob=job
      let replaced=false
      try{
        nativeSetup(job?.scenario_path||scene.path,async(status,errors)=>{
          if(status.retCode!==0&&!replaced){
            replaced=true
            if(previous)await releaseWorld(previous).catch(e=>report(e.message,true))
            if(status.retCode!==1&&job)await releaseWorld(job).catch(e=>report(e.message,true))
          }
          return callback(status,errors)
        })
      }catch(e){
        await releaseWorld(job);worldJob=previous;throw e
      }
    }
  }
  let selectingScheme=false
  async function selectScheme(name) {
    if(active) throw Error('请先停止当前运行再切换模块')
    if(selectingScheme) throw Error('正在切换主车模组')
    selectingScheme=true
    try { await applyScheme(name) } finally { selectingScheme=false }
  }
  async function applyScheme(name) {
    const native=store()
    await native.dispatch('module-set/getModuleSetList')
    const choice=schemes().find(s=>s.name===name)
    const global=schemes().find(s=>s.name==='TADSIM_GLOBAL')
    if(!choice||!global) throw Error('主车方案尚未注册：'+name)
    if(!ego()) throw Error('未在原生主车配置中找到 T100')
    const previous=(await request('/api/config?roads=0')).selected_scheme_id??null
    const activate=(id,expected)=>request('/api/schemes/activate',{scheme_id:id,expected_id:expected})
    await activate(choice.id,previous)
    try {
      if(ego().catalogParams[0].properties.controller!==name){
        await window.t100Native.saveController(ego(),name)
        await native.dispatch('planners/getAllCatalogs')
        if(ego()?.catalogParams[0].properties.controller!==name) throw Error('T100 车辆控制器保存失败')
      }
    } catch(error) {
      if(previous!==null && previous!==choice.id) await activate(previous,choice.id)
      throw error
    }
    native.commit('module-set/updateState',{currentModuleSetGroups:[
      {group_name:'Ego_001',scheme_id:choice.id,group_type:1},
      {group_name:'Scene',scheme_id:global.id,group_type:0}]})
    await native.dispatch('module-set/getModuleSetList')
    const config=await request('/api/config?roads=0')
    if(config.selected_scheme!==name)
      throw Error('原生调度器未激活 '+name)
    report('主车方案 · '+name)
  }
  function configure(host) {
    window.t100Modules.mount(host,{request,selectScheme})
  }
  window.addEventListener('t100-select-scheme',e=>guard(async()=>{
    await selectScheme(e.detail.name)
    e.detail.close()
  }))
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
  async function openHistory(id){
    if(active)throw Error('请先停止导航')
    if(store().state.scenario.playingStatus==='playing')throw Error('请先暂停原生播放')
    await closeHistory()
    const host=el('section','','t100-history');host.id='t100-history';stage().append(host)
    history={host,id}
    try{
      history.component=window.t100Replay.mount(host,{api,baselineId:id,setPlayerVisible:visiblePlayer,
        close:closeHistory,central:stage().querySelector('.player')})
      await history.component.ready
    }catch(err){await closeHistory();throw err}
  }
  let listEpoch=0
  async function refreshHistoryList(){
    const list=document.querySelector('#t100-project-recordings')
    if(!list)return
    const version=++listEpoch
    const {runs}=await request('/api/runs')
    if(!list.isConnected||version!==listEpoch)return
    list.replaceChildren()
    if(!runs.length){list.append(el('p','暂无录制'));return}
    for(const r of runs){
      const row=el('div','','t100-record-row'),open=el('button'),del=el('button','删除')
      const name=r.snapshot?.scene_name||r.snapshot?.map_name||'录制'
      open.textContent=name+' · '+new Date(r.created_utc).toLocaleString('zh-CN')
      open.title=[name,r.scheme_name||[r.version?.id,r.control?.id].filter(Boolean).join(' + '),r.run_id].join(' · ')
      open.dataset.runId=r.run_id;del.dataset.deleteRun=r.run_id;del.disabled=r.status==='recording'
      open.onclick=()=>guard(()=>openHistory(r.run_id))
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
      row.append(open,del);list.append(row)
    }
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
  }
  async function command(name){
    const run=active
    if(!run||run.cancelled||run.action||!['paused','running'].includes(run.phase))return
    run.action=true
    try{
      await request('/api/'+name,{token:run.token})
    }finally{run.revision++;run.action=false}
  }
  async function stopRun(){
    const run=active
    if(!run)return
    if(run.stop)return run.stop
    run.cancelled=true;publish(run,'stopping')
    report('正在停止导航')
    run.stop=(async()=>{
      await request('/api/stop',{token:run.token})
      await run.preparing?.catch(()=>{})
      await run.render?.catch(()=>{})
      await finish(run,'')
    })().catch(e=>{
      run.cancelled=false;run.stop=null;publish(run,'running')
      report(e.message,true);throw e
    })
    return run.stop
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
        if(data.error)throw Error(data.error)
        if(packet?.frame&&record&&packet.sample_ms!==last){
          run.render=(async()=>{
            if(!prepared){
              visiblePlayer(true)
              await window.t100Replay.prepare(window.t100Native.player,record,api)
              prepared=true
            }
            if(active!==run||run.cancelled)return
            await window.t100Replay.paint(window.t100Native.player,packet,record)
            if(active!==run||run.cancelled)return
            window.t100Workspace.frame(packet,record);last=packet.sample_ms
          })()
          await run.render
        }
        if(active!==run||run.cancelled)return
        if(['complete','completed','ended','idle','stopped','interrupted','failed','error'].includes(phase)){
          const out=record?.outcome||{},reason=out.reason||(out.arrived?'到达终点':out.collision?'发生碰撞':'导航结束')
          await finish(run,reason);return
        }
        if(!run.action&&revision===run.revision)publish(run,phase==='paused'?'paused':prepared?'running':'loading',packet?.sample_ms)
        report(prepared?'':run.label+' · 等待第一帧');failSince=0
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
    if(!scene?.id)throw Error('请先打开并保存一个城区场景')
    const run={token:token(),label:scene.name,phase:'loading',sample:0,revision:0,cancelled:false}
    active=run;publish(run,'loading');report('准备导航 · '+scene.name)
    try{
      if(scenario.isDirty){
        if(!await confirmAction('保存场景','当前场景有未保存的修改。','保存并导航','t100-save-now')){await finish(run,'');return}
        if(active!==run||run.cancelled)return
        await native.dispatch('scenario/saveScenario')
        if(scenario.isDirty)throw Error('场景尚未保存')
      }
      await native.dispatch('planners/getAllCatalogs')
      const choice=await selected()
      if(active!==run||run.cancelled)return
      run.preparing=request('/api/prepare',{scene_id:Number(scene.id),...choice,request_id:run.token,
        goal_wgs84:options.goal_wgs84,record:options.record===true})
      const job=await run.preparing
      run.token=job.token
      if(active!==run||run.cancelled)return
      await request('/api/start',{token:run.token})
      if(active===run&&!run.cancelled)poll(run)
    }catch(e){
      if(active===run&&!run.cancelled){await finish(run,e.message,true);throw e}
    }
  }
  window.t100Navigation={start,stop:stopRun,pause:()=>command('pause'),resume:()=>command('resume'),editForGoal}
  document.addEventListener('click',event=>{
    const item=event.target.closest?.('#shortcut-play,#shortcut-scenario-edit,.playlist .playlist-item')
    if(!item)return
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
    const playlist=document.querySelector('.left-bar .playlist')
    if(playlist&&!playlist.querySelector('#t100-project-recordings')){
      const section=el('details','','t100-history-list');section.open=true
      const caption=el('summary','项目录制'),list=el('div')
      list.id='t100-project-recordings';section.append(caption,list);playlist.prepend(section)
      refreshHistoryList().catch(e=>report(e.message,true))
    }
    for(const host of document.querySelectorAll('.module-management,.planner-config-center'))
      if(!host.querySelector('.t100-settings'))configure(host)
    const canvas=stage()
    if(canvas&&!canvas.contains(status))canvas.append(legend,status)
  }
  const observer=new MutationObserver(install)
  observer.observe(document.body,{childList:true,subtree:true})
  status.hidden=true
  install()
  ;(async()=>{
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
    report(failure?.message||'原生场景库未初始化',true)
  })()
})()
