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
  const stop=el('button','停止运行','t100-stop')
  stop.type='button'
  stop.hidden=true
  stop.onclick=()=>guard(stopRun)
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
  async function confirmSave() {
    const dialog=el('dialog')
    dialog.className='t100-confirm'
    dialog.setAttribute('aria-label','保存场景')
    dialog.innerHTML='<form method="dialog"><p>当前场景有未保存的修改。</p><button value="cancel">返回编辑</button> <button id="t100-save-now" value="save">保存并播放</button></form>'
    document.body.append(dialog)
    const result=new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='save'),{once:true}))
    dialog.showModal()
    const answer=await result
    dialog.remove()
    return answer
  }
  const ego=()=>store().state.planners.plannerList.find(v=>v.variable==='T100')
  const schemes=()=>store().state['module-set'].scheme?.schemes||[]
  const schemeName=(p,c)=>p+' + '+c
  function selected() {
    const controller=ego()?.catalogParams?.[0]?.properties?.controller
    const match=/^(P[1-9][0-9]*_Planning) \+ (C[1-9][0-9]*_Control)$/.exec(controller||'')
    if(!match) throw Error('请在主车配置中为 T100 选择已注册的规划和控制模块')
    return {version:match[1],control:match[2]}
  }
  async function selectScheme(name) {
    if(active?.running) throw Error('请先停止当前运行再切换模块')
    const native=store()
    await native.dispatch('module-set/getModuleSetList')
    const choice=schemes().find(s=>s.name===name)
    const global=schemes().find(s=>s.name==='TADSIM_GLOBAL')
    if(!choice||!global) throw Error('主车方案尚未注册：'+name)
    if(!ego()) throw Error('未在原生主车配置中找到 T100')
    if(ego().catalogParams[0].properties.controller!==name){
      await window.t100Native.saveController(ego(),name)
      await native.dispatch('planners/getAllCatalogs')
      if(ego()?.catalogParams[0].properties.controller!==name) throw Error('T100 车辆控制器保存失败')
    }
    await native.dispatch('module-set/activeModuleSet',[
      {group_name:'Ego_001',scheme_id:choice.id,group_type:1},
      {group_name:'Scene',scheme_id:global.id,group_type:0}])
    const config=await request('/api/config?roads=0')
    if(schemeName(config.selected_version,config.selected_control)!==name)
      throw Error('原生调度器未激活 '+name)
    report('主车方案 · '+name)
  }
  async function configure(host) {
    const row=el('section','','t100-settings')
    row.setAttribute('aria-label','T100 主车算法')
    host.prepend(row)
    try{
      const config=await request('/api/config?roads=0')
      const current=selected()
      for(const [id,label,entries,initial] of [
        ['t100-planning','T100 规划',config.versions,current.version],
        ['t100-control','控制',config.controls,current.control]]){
        const field=el('label',label+' ')
        const select=el('select')
        select.id=id
        for(const item of entries) select.add(new Option(item.name||item.id,item.id))
        select.value=initial
        field.append(select);row.append(field)
      }
      const apply=el('button','应用到 T100')
      apply.id='t100-apply'
      apply.onclick=()=>guard(async()=>{
        await selectScheme(schemeName(row.querySelector('#t100-planning').value,row.querySelector('#t100-control').value))
        apply.textContent='已应用'
      })
      row.append(apply)
    }catch(e){row.textContent=e.message}
  }
  window.addEventListener('t100-select-scheme',e=>guard(async()=>{
    await selectScheme(e.detail.name)
    e.detail.close()
  }))
  function visiblePlayer(show) {
    stage()?.classList.toggle('t100-player-visible',show)
    document.getElementById('shortcut-play')?.classList.toggle('button-active',show && !history)
    document.getElementById('shortcut-scenario-edit')?.classList.toggle('button-active',!show && !history)
    document.getElementById('t100-history-open')?.setAttribute('aria-pressed',String(!!history))
    legend.hidden=show||!!history
    if(show){
      const node=stage()?.querySelector('.player')
      if(node?.clientWidth)window.t100Native.player.resize(node.clientWidth,node.clientHeight)
    }
  }
  async function closeHistory() {
    if(!history) return
    const old=history
    history=null
    if(typeof old.component==='function')await old.component()
    else await old.component?.dispose?.()
    old.host.remove()
    visiblePlayer(!!active)
  }
  async function openHistory() {
    if(active?.running) throw Error('请先停止当前运行再打开历史')
    if(active){active=null;stop.hidden=true;report('')}
    if(history){await closeHistory();return}
    const host=el('section','','t100-history')
    host.id='t100-history'
    stage().append(host)
    const current={host,component:null}
    history=current
    legend.hidden=true
    try{
      current.component=await window.t100Replay.mount(host,{api,scene:store().state.scenario.currentScenario,
        central:stage().querySelector('.player'),setPlayerVisible:visiblePlayer,close:closeHistory})
    }catch(e){await closeHistory();throw e}
  }
  async function stopRun(){
    const run=active
    if(!run?.running) return
    await request('/api/stop',{token:run.token})
    report(run.label+' · 正在停止')
  }
  async function edit() {
    await closeHistory()
    if(active?.running)await stopRun()
    active=null
    stop.hidden=true
    visiblePlayer(false)
    report('')
  }
  async function poll(run) {
    let lastFrame=-1,checked=0,record
    while(active===run && run.running){
      try{
        if(!record || Date.now()-checked>=1200){
          const reply=await request('/api/runs')
          record=reply.runs.find(r=>r.request_id===run.token)
          checked=Date.now()
          if(!record && reply.error) throw Error(reply.error)
        }
        if(!record){
          if(Date.now()-run.started>120000) throw Error('未收到原生运行记录')
        }else{
          run.id=record.run_id
          status.dataset.runId=run.id
          if(record.status==='recording' || record.last_ms!==lastFrame){
            const packet=await request('/api/runs/'+encodeURIComponent(run.id)+'/frame?sim_ms=latest&native=1')
            if(active!==run) return
            if(packet.frame && packet.sample_ms!==lastFrame){
              await window.t100Replay.paint(window.t100Native.player,packet,record)
              status.dataset.sampleMs=String(packet.sample_ms)
              lastFrame=packet.sample_ms
            }
          }
          const finished=record.status!=='recording'
          const outcome=record.outcome||{}
          const end=outcome.reason || (outcome.arrived?'到达终点':outcome.collision?'发生碰撞':'已结束')
          report(run.label+' · '+(Math.max(0,lastFrame)/1000).toFixed(2)+' s'+(finished?' · '+end:''))
          if(finished){run.running=false;stop.hidden=true;return}
        }
      }catch(e){
        if(active!==run) return
        report(e.message,true)
        if(!record && Date.now()-run.started>120000){run.running=false;stop.hidden=true;return}
        await sleep(1000)
      }
      await sleep(150)
    }
  }
  async function play() {
    await closeHistory()
    if(active?.running) return
    if(active)await edit()
    const native=store()
    if(!native || !window.t100Native?.player || !window.t100Replay?.paint)throw Error('原生播放器尚未就绪')
    const scenario=native.state.scenario
    if(!scenario.currentScenario?.id)throw Error('请先打开并保存一个城区场景')
    if(scenario.isDirty){
      if(!await confirmSave())return
      await native.dispatch('scenario/saveScenario')
      if(scenario.isDirty)throw Error('场景尚未保存')
    }
    const scene=scenario.currentScenario
    await native.dispatch('planners/getAllCatalogs')
    const choice=selected()
    report('正在加载 '+scene.name)
    const job=await request('/api/prepare',{scene_id:Number(scene.id),...choice})
    await window.t100Native.player.setScenario(scene.id)
    await request('/api/start',{token:job.token})
    const run={token:job.token,id:null,started:Date.now(),running:true,label:scene.name+' · '+schemeName(choice.version,choice.control)}
    active=run
    status.dataset.runId=''
    status.dataset.sampleMs=''
    visiblePlayer(true)
    stop.hidden=false
    report(run.label+' · 等待第一帧')
    poll(run)
  }
  document.addEventListener('click',event=>{
    const item=event.target.closest?.('#shortcut-play,#shortcut-scenario-edit')
    if(!item || (item.id==='shortcut-scenario-edit'&&!active&&!history))return
    event.preventDefault();event.stopImmediatePropagation()
    guard(item.id==='shortcut-play'?play:edit)
  },true)
  function install(){
    const playButton=document.getElementById('shortcut-play')
    if(playButton&&!document.getElementById('t100-history-open')){
      const historyButton=el('button','历史回放','button-item t100-history-open')
      historyButton.type='button';historyButton.id='t100-history-open'
      historyButton.title='选择历史录制并回放'
      historyButton.setAttribute('aria-pressed',String(!!history))
      historyButton.onclick=()=>guard(openHistory)
      playButton.after(historyButton)
    }
    const center=document.querySelector('.planner-config-center')
    if(center&&!center.querySelector('.t100-settings'))configure(center)
    const canvas=stage()
    if(canvas&&!canvas.contains(status))canvas.append(legend,status,stop)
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
