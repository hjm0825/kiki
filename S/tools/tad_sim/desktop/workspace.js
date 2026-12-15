'use strict'

window.t100Workspace = (() => {
  const api='@@API@@'
  const native=()=>window.t100Native
  const desktop=()=>native()?.desktop
  const store=()=>document.querySelector('#app')?.__vue_app__?.config.globalProperties.$store
  const stage=()=>document.querySelector('.stage')
  const editor=()=>native()?.editor?.wrapper?.simuScene
  const element=(tag,cls,txt)=>{
    const n=document.createElement(tag)
    if(cls)n.className=cls
    if(txt!=null)n.textContent=txt
    return n
  }
  function button(id,title,icon,action){
    const n=element('button','t100-tool',icon)
    n.type='button';n.id=id;n.title=title;n.setAttribute('aria-label',title)
    n.onclick=()=>Promise.resolve().then(action).catch(notice)
    return n
  }
  let noticeTimer
  function notice(error){
    let note=document.querySelector('#t100-workspace-notice')
    if(!stage())return
    if(!note){note=element('output','t100-workspace-notice');note.id='t100-workspace-notice';stage().append(note)}
    note.textContent=error.message||String(error)
    clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>note.remove(),6500)
  }

  // Share the native top-view world-unit conversion with both comparison panes.
  function bindCamera(view,scene,onViewport){
    const controller=new AbortController(),options={capture:true,signal:controller.signal}
    let drag=null
    const consume=e=>{e.preventDefault();e.stopImmediatePropagation()}
    view.addEventListener('pointerdown',e=>{
      if(e.button!==0||!e.isPrimary)return
      drag=[e.clientX,e.clientY];view.setPointerCapture(e.pointerId);consume(e)
    },options)
    view.addEventListener('pointermove',e=>{
      if(!drag||!e.isPrimary)return
      const units=(scene.cameraTop.top-scene.cameraTop.bottom)/Math.max(1,view.clientHeight)
      onViewport({dx:-(e.clientX-drag[0])*units,dy:(e.clientY-drag[1])*units})
      drag=[e.clientX,e.clientY];consume(e)
    },options)
    const release=e=>{if(drag){drag=null;consume(e)}}
    view.addEventListener('pointerup',release,options)
    view.addEventListener('pointercancel',release,options)
    view.addEventListener('wheel',e=>{
      consume(e);onViewport({scale:Math.exp(Math.max(-1,Math.min(1,e.deltaY/400)))})
    },{...options,passive:false})
    return ()=>controller.abort()
  }
  let releaseCamera,resizeObserver,cameraHost,playerVisible=false
  function connectCamera(){
    const scene=native()?.player?.wrapper?.playerScene,view=stage()?.querySelector('.player')
    if(!playerVisible||!scene?.cameraTop||!view||cameraHost===view)return
    releaseCamera?.();resizeObserver?.disconnect();cameraHost=view
    releaseCamera=bindCamera(view,scene,gesture=>{
      if(scene.curCamera!==scene.cameraTop)scene.change2TopCamera()
      scene.cameraFollowPlanner=false
      const cam=scene.cameraTop
      cam.position.x+=gesture.dx||0;cam.position.y+=gesture.dy||0
      if(gesture.scale){
        scene.topSceneZoomFactor=Math.max(.04,Math.min(16,scene.topSceneZoomFactor*gesture.scale))
        scene.zoomCameraTop(scene.topSceneZoomFactor)
      }
      cam.updateMatrixWorld(true);scene.renderScene()
    })
    resizeObserver=new ResizeObserver(()=>{
      if(view.clientWidth&&view.clientHeight)native().player.resize(view.clientWidth,view.clientHeight)
    })
    resizeObserver.observe(view)
  }
  function mode(active){
    playerVisible=active
    if(active){connectCamera();return}
    releaseCamera?.();releaseCamera=null;resizeObserver?.disconnect();cameraHost=null
    latest=null;closeStates()
  }

  const finite=v=>typeof v==='number'&&Number.isFinite(v)
  const fmt=(v,unit)=>finite(v)?v.toFixed(2)+' '+unit:'未提供'
  const geo=p=>p?.length>=2&&p.slice(0,2).every(finite)&&Math.abs(p[0])<=180&&Math.abs(p[1])<=90
  const position=p=>geo(p)?p[0].toFixed(7)+'°, '+p[1].toFixed(7)+'°':'未提供'
  let latest=null,statesPanel,vehicleSelect,readings
  function closeStates(){
    statesPanel?.remove();statesPanel=vehicleSelect=readings=null
    document.querySelector('#t100-vehicle-states')?.setAttribute('aria-expanded','false')
  }
  function displayStates(){
    if(!statesPanel)return
    if(!latest){readings.textContent='等待车辆采样';return}
    const {packet,record}=latest,f=packet.frame||{},snap=record?.snapshot||{}
    const egoId=native().player.wrapper.playerScene.egoMap.keys().next().value??'1'
    const objects=[{id:'ego',name:'自车 T100 · '+egoId,coords:packet.native?.ego,speed:f.speed,
      acceleration:f.acceleration,goal:snap.goal_wgs84,goalLocal:snap.goal_pose,reason:f.tracker_reason}]
    for(const o of packet.native?.objects||[]){
      if(o.kind!=='vehicle')continue
      const def=snap.scene_objects?.find(x=>x.kind==='vehicle'&&x.id===o.id)
      const end=def?.route?.end?.split(',').map(Number)
      objects.push({id:'v'+o.id,name:'交通车 · '+(o.native_id??o.id),coords:[o.lon,o.lat],
        speed:o.speed,acceleration:o.acceleration??o.showAbsAcc,goal:end})
    }
    const selection=vehicleSelect.value
    if(objects.length!==vehicleSelect.options.length||objects.some((o,i)=>vehicleSelect.options[i]?.value!==o.id)){
      vehicleSelect.replaceChildren(...objects.map(o=>new Option(o.name,o.id)))
      if(objects.some(o=>o.id===selection))vehicleSelect.value=selection
    }
    const o=objects.find(o=>o.id===vehicleSelect.value)||objects[0]
    const rows=[['仿真时刻',fmt(packet.sample_ms/1000,'s')],['位置 · WGS84',position(o.coords)],
      ['速度',fmt(o.speed,'m/s')],['加速度',fmt(o.acceleration,'m/s²')]]
    if(geo(o.goal)||!o.goalLocal)rows.push(['目标点 · WGS84',position(o.goal)])
    else rows.push(['目标点 · 地图坐标',o.goalLocal.slice(0,2).map(v=>fmt(v,'m')).join(', ')])
    if(o.reason)rows.push(['控制状态',String(o.reason).includes('cross-track error exceeds')?
      '横向偏差超过 0.5 m，保护制动':o.reason])
    readings.replaceChildren(...rows.flatMap(([key,value])=>[element('dt','',key),element('dd','',value)]))
  }
  function toggleStates(){
    if(statesPanel){closeStates();return}
    statesPanel=element('section','t100-workspace-popover t100-vehicle-panel')
    vehicleSelect=element('select');vehicleSelect.setAttribute('aria-label','车辆')
    readings=element('dl');vehicleSelect.onchange=displayStates
    statesPanel.append(vehicleSelect,readings);stage().append(statesPanel)
    document.querySelector('#t100-vehicle-states').setAttribute('aria-expanded','true')
    displayStates()
  }
  function frame(packet,record){
    latest={packet,record};connectCamera();displayStates()
  }

  let pickSession=null
  function currentGoal(scene){
    const ego=scene.sceneParser?.planners?.[0],route=ego?.route||scene.sceneParser?.routesMap?.get(String(ego?.routeId))
    const pts=route?.endPosArr?.length?route.endPosArr:ego?.endPosArr
    const p=pts?.length>1?pts[pts.length-1]:null
    const lon=p?.lon??route?.endLon,lat=p?.lat??route?.endLat
    if(lon==null||lat==null||lon===''||lat==='')return null
    const pair=[Number(lon),Number(lat)]
    const start=pts?.[0],sx=Number(start?.lon??route?.startLon),sy=Number(start?.lat??route?.startLat)
    if(finite(sx)&&finite(sy)&&Math.hypot(pair[0]-sx,pair[1]-sy)<1e-8)return null
    return geo(pair)?pair:null
  }
  function cancelPick(){
    const s=pickSession
    if(!s)return
    pickSession=null;s.handlers.abort();s.panel.remove()
    s.scene.scene.remove(s.marker);s.marker.geometry.dispose();s.marker.material.dispose();s.scene.renderScene()
    stage()?.classList.remove('t100-picking')
  }
  async function pickGoal(){
    if(pickSession){cancelPick();return}
    if(desktop().nav)return
    await finishWaypoints(editor())
    await window.t100Navigation?.editForGoal?.()
    const scene=editor(),sim=store()?.state.scenario
    if(!sim?.currentScenario?.id||!scene?.sceneParser?.planners?.length)throw Error('请先打开包含自车的场景')
    const marker=native().goalMarker(),panel=element('section','t100-workspace-popover t100-goal-panel')
    marker.renderOrder=310;marker.visible=false;scene.scene.add(marker)
    const title=element('strong','','导航目标'),hint=element('p'),label=element('label'),record=element('input')
    record.type='checkbox';record.id='t100-record';label.append(record,'录制本次导航')
    const s={scene,sceneId:sim.currentScenario.id,panel,marker,goal:null,handlers:new AbortController()}
    const confirm=button('t100-confirm-goal','确认导航','确认导航',async()=>{
      if(s!==pickSession||!s.goal)return
      const options={goal_wgs84:s.goal.slice(),record:record.checked}
      cancelPick();await window.t100Navigation.start(options)
    })
    const cancel=button('t100-cancel-goal','取消','取消',cancelPick)
    const actions=element('div','t100-goal-actions');actions.append(cancel,confirm)
    panel.append(title,hint,label,actions);pickSession=s;stage().append(panel);stage().classList.add('t100-picking')
    function update(goal,pos){
      s.goal=goal;confirm.disabled=!goal;marker.visible=!!goal
      if(goal){
        const xyz=pos?[pos.x,pos.y,pos.z]:scene.ct.lonlat2xyz(goal[0],goal[1],0)
        marker.position.set(xyz[0],xyz[1],xyz[2]+.35)
      }
      hint.textContent=goal?position(goal)+' · 可点击车道改选':'请点击地图车道选择目标'
      scene.renderScene()
    }
    update(currentGoal(scene))
    // The stock distance-measurement overlay receives pointer hits even when empty.
    // It and the WebGL canvas are siblings inside the same native editor.
    const view=scene.wrapper,input=view.closest('.editor')||view,opts={capture:true,signal:s.handlers.signal}
    let down=null
    input.addEventListener('pointerdown',e=>{if(e.button===0){down=[e.clientX,e.clientY];e.stopImmediatePropagation();e.preventDefault()}},opts)
    input.addEventListener('pointerup',e=>{
      if(!down||e.button!==0)return
      const dist=Math.hypot(e.clientX-down[0],e.clientY-down[1]);down=null
      e.preventDefault();e.stopImmediatePropagation()
      if(dist>5)return
      const box=view.getBoundingClientRect(),pt=scene.getPointerPosInLane(e.clientX-box.left,e.clientY-box.top)
      if(!pt){hint.textContent=s.goal?'保留目标 '+position(s.goal)+' · 请点击有效车道改选':'请点击有效车道选择目标';return}
      update(scene.ct.xyz2lonlat(pt.x,pt.y,pt.z).slice(0,2),pt)
    },opts)
    for(const event of ['mousedown','mouseup','click','dblclick'])input.addEventListener(event,e=>{
      if(e.button===0){e.stopImmediatePropagation();e.preventDefault()}
    },opts)
    window.addEventListener('keydown',e=>{if(e.key==='Escape')cancelPick()},opts)
  }
  const routeTypes=new Set(['planner','car','moto','bike','pedestrian','animal','machine'])
  // The native editor also considers measurement a route. Only these curves
  // have a trailing preview belonging to a vehicle or pedestrian.
  function editingCurve(scene){
    return scene?.curPlannerPathEditCurve||scene?.curVehiclePathEditCurve||scene?.curPedestrianPathEditCurve
  }
  function syncFlag(){
    const flag=document.querySelector('#t100-waypoints')
    if(!flag)return
    const placing=!!editingCurve(editor())
    flag.setAttribute('aria-pressed',String(placing))
    flag.parentElement.classList.toggle('t100-placing',placing)
  }
  async function finishWaypoints(scene){
    const curve=editingCurve(scene)
    if(!curve)return
    // Native single clicks wait for a possible double click, then resolve a
    // lane lookup. Finish after the last click, even on a fast tool switch.
    while(scene.timeoutEditRoute&&scene===editor()&&curve===editingCurve(scene))
      await new Promise(requestAnimationFrame)
    try{
      if(scene.promiseEditRoute)await scene.promiseEditRoute
    }catch(error){notice(error)}
    if(scene!==editor()||curve!==editingCurve(scene)||scene.timeoutEditRoute)return
    scene.doTrackFinish()
    scene.renderScene()
    syncFlag()
  }
  async function editWaypoints(){
    if(pickSession)cancelPick()
    const scene=editor()
    if(editingCurve(scene))return finishWaypoints(scene)
    if(!scene||scene.State()!==0)return
    const scenario=store(),selected=scenario.getters['scenario/selectedObject']
    const target=selected||scenario.state.scenario.objects.find(o=>o.type==='planner')
    if(!target || !routeTypes.has(target.type))
      throw Error('请选择自车或交通参与者')
    await scenario.dispatch('scenario/setEnd',{id:target.id,type:target.type})
    syncFlag()
  }
  document.addEventListener('click',e=>{
    if(!e.target.closest?.('.map-interaction')||e.target.closest('#t100-waypoints'))return
    cancelPick()
    finishWaypoints(editor()).catch(notice)
  },true)

  function waypointAt(scene,x,y,active){
    const view=scene.wrapper.getBoundingClientRect(),parser=scene.sceneParser
    const points=new Map()
    for(const obj of store().state.scenario.objects){
      if(!routeTypes.has(obj.type))continue
      const actor=parser.fineAnyById(obj.type,obj.id)
      if(!actor)continue
      const route=actor.route||parser.findRouteInMap(actor.routeId),curve=route?.curve
      if(!curve)continue
      const boxes=curve.Boxes()
      for(let index=1;index<boxes.length;index++){
        const box=boxes[index]
        if(box.visible&&box.parent?.visible&&box.material.visible)
          points.set(box,{type:obj.type,id:obj.id,index,route})
      }
    }
    const ray=scene.raycaster
    ray.setFromCamera({x:2*(x-view.left)/view.width-1,y:1-2*(y-view.top)/view.height},scene.curCamera)
    const hits=ray.intersectObjects([...points.keys()],false).map(hit=>points.get(hit.object))
    return hits.find(hit=>hit.route.curve===active)||hits[0]
  }
  async function rightClick(scene,x,y){
    const scenario=store().state.scenario.currentScenario,active=editingCurve(scene)
    await finishWaypoints(scene)
    if(editor()!==scene||scene.State()!==0||store().state.scenario.currentScenario!==scenario)return
    // Hit-test after native finish removes the mouse preview and registers
    // the route, including the first point of a previously empty route.
    const hit=waypointAt(scene,x,y,active)
    if(!hit)return
    const {type,id,index,route}=hit
    if(route.endPosArr[index])
      await store().dispatch('scenario/removePathPoint',{type,id,index,endPosArr:route.endPosArr.slice()})
  }
  function editableMap(e){
    const scene=editor()
    if(!scene||playerVisible||pickSession||desktop().history||desktop().nav||
       store()?.state.scenario.status!=='modifying'||(scene.State()!==0&&!editingCurve(scene)))return
    if(scene.wrapper.closest('.editor')?.contains(e.target))return scene
  }
  let rightDown=null
  document.addEventListener('pointerdown',e=>{
    rightDown=e.button===2&&editableMap(e)?e:null
  },true)
  document.addEventListener('pointermove',e=>{
    if(rightDown&&Math.hypot(e.clientX-rightDown.clientX,e.clientY-rightDown.clientY)>5)rightDown=null
  },true)
  document.addEventListener('pointercancel',()=>{rightDown=null},true)
  document.addEventListener('pointerup',e=>{
    const start=rightDown
    rightDown=null
    if(!start||e.button!==2||start.pointerId!==e.pointerId)return
    const scene=editableMap(e)
    if(scene&&Math.hypot(e.clientX-start.clientX,e.clientY-start.clientY)<=5)
      rightClick(scene,e.clientX,e.clientY).catch(notice)
  },true)
  document.addEventListener('contextmenu',e=>{if(editableMap(e))e.preventDefault()},true)
  document.addEventListener('keydown',e=>{if(e.key==='Enter')queueMicrotask(syncFlag)})
  document.addEventListener('dblclick',()=>editor()?.promiseEditRoute?.then(syncFlag,notice))

  let token=null,diagnosticsTimer
  async function diagnostics(id){
    if(!id||id!==token)return
    try{
      const res=await fetch(api+'/api/live/'+encodeURIComponent(id)+'/diagnostics',{cache:'no-store'})
      if(res.ok){
        const data=await res.json()
        if(id===token){desktop().modules=data.modules??[];desktop().messages=data.messages??[]}
      }
    }catch(e){if(id===token)desktop().messages=[{error:e.message}]}
    if(id===token)diagnosticsTimer=setTimeout(()=>diagnostics(id),800)
  }
  window.addEventListener('t100-navigation',({detail:d})=>{
    const s=desktop();if(!s)return
    const nav=d.phase!=='idle',next=['running','paused'].includes(d.phase)?d.token:null
    if(next!==token){
      clearTimeout(diagnosticsTimer);token=next;s.modules=[];s.messages=[]
      latest=null;closeStates();if(token)diagnostics(token)
    }
    s.nav=nav;s.phase=d.phase;s.time=finite(d.sample_ms)?d.sample_ms:(nav?s.time:0)
    document.body.classList.toggle('t100-navigation',nav)
    if(!nav)mode(false)
  })
  let historyTime=null
  window.addEventListener('t100-history-time',({detail:d})=>{
    const s=desktop();if(!s)return
    historyTime=d.active?d:null;s.history=d.active;s.playing=d.playing
    if(d.active)s.time=d.time
    document.body.classList.toggle('t100-archive',d.active)
    install()
    const range=document.querySelector('#t100-native-seek'),speed=document.querySelector('#t100-native-speed')
    if(range){range.max=d.max??0;range.value=d.time??0}
    if(speed)speed.value=String(d.speed??1)
  })
  document.addEventListener('click',async e=>{
    const s=desktop(),btn=e.target.closest?.('.player-control-button')
    if(!btn||!s)return
    if(!s.nav&&!s.history){
      const scene=store()?.state.scenario.currentScenario
      if(btn.id==='player-controls-play'&&scene&&s.deferredWorld===scene.id){
        e.preventDefault();e.stopImmediatePropagation()
        s.autoplay=scene.id
        try{await store().dispatch('scenario/resetScenario',scene)}catch(err){s.autoplay=null;notice(err)}
      }
      return
    }
    const action={'player-controls-play':'resume','player-controls-pause':'pause','player-controls-stop':'stop'}[btn.id]
    if(!action)return
    e.preventDefault();e.stopImmediatePropagation()
    try{
      if(s.nav)await window.t100Navigation[action]()
      else await window.t100HistoryPlayback[action==='stop'?'stop':'toggle']()
    }catch(err){notice(err)}
  },true)
  function historyControls(panel){
    if(!panel||panel.querySelector('#t100-native-seek'))return
    const range=element('input','t100-history-control')
    range.id='t100-native-seek';range.type='range';range.min='0';range.step='50';range.max='0'
    range.setAttribute('aria-label','回看进度');range.oninput=()=>window.t100HistoryPlayback?.seek(Number(range.value))
    const speed=element('select','t100-history-control')
    speed.id='t100-native-speed';speed.setAttribute('aria-label','回看倍速')
    for(const v of [.25,.5,1,2,4])speed.add(new Option(v+'×',v))
    speed.value='1';speed.onchange=()=>window.t100HistoryPlayback?.speed(Number(speed.value))
    if(historyTime){range.max=historyTime.max??0;range.value=historyTime.time??0;speed.value=String(historyTime.speed??1)}
    panel.append(range,speed)
  }
  function install(){
    const view=stage(),main=document.querySelector('#main')
    if(!view||!main||!native())return
    main.classList.toggle('t100-chart-open',!!main.querySelector('.chart-bar .module-chart'))
    const play=document.querySelector('#shortcut-play')
    if(play&&!document.querySelector('#t100-nav-goal')){
      const btn=play.cloneNode(true);btn.id='t100-nav-goal';btn.title='发点导航';btn.disabled=false
      btn.classList.remove('button-active')
      const [icon,label]=btn.children
      icon.replaceChildren(element('span','t100-pin'));label.textContent='发点导航'
      btn.onclick=()=>pickGoal().catch(notice);play.after(btn)
    }
    const toolbar=view.querySelector('.map-interaction')
    if(toolbar&&!toolbar.querySelector('#t100-waypoints')){
      const rotate=toolbar.querySelector('.border.end')
      if(rotate){
        const title=rotate.title
        const explainRotation=()=>{
          rotate.title=rotate.classList.contains('disable')?'旋转视角（请先在顶栏切换到透视角）':title
        }
        explainRotation()
        new MutationObserver(explainRotation).observe(rotate,{attributeFilter:['class']})
      }
      const pts=button('t100-waypoints','设置轨迹点','',editWaypoints)
      pts.innerHTML='<svg width="12" height="12" viewBox="0 0 24 24" aria-hidden="true" fill="currentColor">'+
        '<path d="M4 2h2v1c5-3 9 4 15 0v12c-6 4-10-3-15 0v7H4Z"/></svg>'
      const cars=button('t100-vehicle-states','车辆状态','▤',toggleStates)
      cars.setAttribute('aria-expanded','false');toolbar.append(pts,cars)
    }
    for(const [side,name] of [['left','左栏'],['right','右栏']]){
      if(view.querySelector('#t100-fold-'+side))continue
      const btn=button('t100-fold-'+side,'收起'+name,side==='left'?'‹':'›',()=>{
        const folded=main.classList.toggle('t100-fold-'+side)
        btn.setAttribute('aria-expanded',String(!folded));btn.title=(folded?'展开':'收起')+name
        btn.setAttribute('aria-label',btn.title)
        btn.textContent=(side==='left')!==folded?'‹':'›'
      })
      btn.classList.add('t100-fold',side);btn.setAttribute('aria-expanded','true');view.append(btn)
    }
    if(toolbar&&toolbar.offsetHeight){
      const bottom=toolbar.getBoundingClientRect().bottom-view.getBoundingClientRect().top+4
      view.style.setProperty('--t100-tools-bottom',bottom+'px')
    }
    historyControls(document.querySelector('.player-controls-panel'))
    if(pickSession&&store()?.state.scenario.currentScenario?.id!==pickSession.sceneId)cancelPick()
    syncFlag()
    connectCamera()
  }
  const observer=new MutationObserver(install)
  observer.observe(document.body,{childList:true,subtree:true});install()
  return {mode,frame,bindCamera}
})()
