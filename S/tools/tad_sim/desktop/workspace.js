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
      if(gesture.dx||gesture.dy||gesture.scale&&window.t100Layers.mode()==='route')window.t100Layers.free()
      if(scene.curCamera!==scene.cameraTop)scene.change2TopCamera()
      scene.cameraFollowPlanner=false
      const cam=scene.cameraTop
      cam.position.x+=gesture.dx||0;cam.position.y+=gesture.dy||0
      if(gesture.scale){
        scene.topSceneZoomFactor=Math.max(.04,Math.min(16,scene.topSceneZoomFactor*gesture.scale))
        scene.zoomCameraTop(scene.topSceneZoomFactor)
      }
      cam.updateMatrixWorld(true);scene.renderScene()
      window.t100Layers.redraw()
    })
    resizeObserver=new ResizeObserver(()=>{
      if(view.clientWidth&&view.clientHeight)native().player.resize(view.clientWidth,view.clientHeight)
      window.t100Layers.redraw()
    })
    resizeObserver.observe(view)
  }
  function mode(active){
    playerVisible=active
    if(active){connectCamera();return}
    window.t100Analysis.close()
    window.t100Layers.close()
    releaseCamera?.();releaseCamera=null;resizeObserver?.disconnect();cameraHost=null
    latest=null;showWeather();closeStates();window.t100Events.closeTrace();window.t100Intervention.close()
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
      acceleration:f.acceleration,goal:snap.goal_wgs84,goalLocal:snap.goal_pose,reason:f.p2?.control?.reason||f.tracker_reason}]
    for(const o of packet.native?.objects||[]){
      if(o.kind!=='vehicle'&&o.kind!=='pedestrian')continue
      const def=snap.scene_objects?.find(x=>x.kind==='vehicle'&&x.id===o.id)
      const end=def?.route?.end?.split(',').map(Number)
      objects.push({id:'v'+o.id,name:(o.source==='S'?'临时':'原生')+(o.kind==='vehicle'?'车辆':'行人')+' · '+(o.script_id??o.native_id??o.id),coords:[o.lon,o.lat],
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
    if(o.id==='ego'&&record?.binding){
      for(const [role,label] of [['planning','规划'],['control','控制']]){
        const selected=record.binding[role].identity.version,actual=record.sdk_members?.[role]
        rows.push([label+' · 选定 / SDK 回执',selected+' / '+(actual?.version||'缺少回执')])
      }
    }
    if(o.id==='ego'&&f.weather){
      const w=f.weather,v=w.current?.values
      rows.push(['天气来源',w.override?'S 模拟 · '+w.override.effective_ms+' ms 起':w.current?.source||'未知 · '+w.native.quality],
        ['原生降雨',fmt(w.native.values?.rain_mmh,'mm/h')+' · '+w.native.quality],
        ['当前降雨',fmt(v?.rain_mmh,'mm/h')],['能见度',fmt(v?.visibility_m,'m')],
        ['附着推算',fmt(w.current?.mu,'')+' · 未标定'],
        ['感知距离倍率',w.perception?fmt(w.perception.range_ratio,'倍'):'未应用'],
        ['纵向加速度上限',w.applied_motion?fmt(w.applied_motion.longitudinal_limit_mps2,'m/s²'):'原车模型'],
        ['算法天气',w.effects.algorithm?'S 发送于 '+w.algorithm.sent_ms+' ms · 无逐帧回执':'P1 默认输入'])
    }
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
  function showWeather(w){
    const old=document.querySelector('#t100-weather-view'),view=stage()?.querySelector('.player')
    if(!view||!w?.effects.visual){old?.remove();return}
    const layer=old||element('div'),v=w.current?.values
    if(!old){
      layer.id='t100-weather-view'
      layer.style.cssText='position:absolute;inset:0;pointer-events:none;z-index:2'
      const tag=element('span')
      tag.style.cssText='position:absolute;left:18px;background:#102331db;color:#def;padding:5px 8px;font-size:12px'
      layer.append(tag);view.append(layer)
    }
    const wet=w.current?.rain_intensity||0,fog=v?.visibility_m>0?Math.min(.45,30/v.visibility_m):0
    const dim=v?.sun_lux>=0 ? .3*(1-Math.min(1,v.sun_lux/80000)) : 0
    const tint='rgba(210,225,240,'+fog+')'
    layer.style.background='linear-gradient('+tint+','+tint+'),repeating-linear-gradient(112deg,transparent 0 13px,rgba(158,201,239,'+
      (.2*wet)+') 13px 14px),rgba(9,25,47,'+dim+')'
    layer.firstChild.textContent='S 二维示意 · '+(w.override?'S 模拟天气 · ':'原生读回 · ')+(v?fmt(v.rain_mmh,'mm/h')+' · '+fmt(v.visibility_m,'m'):'天气未知')+' · 原生渲染无回执'
  }
  function frame(packet,record,trigger){
    latest={packet,record,trigger};connectCamera();displayStates()
    window.t100Layers.frame(packet,record)
    showWeather(packet.frame?.weather)
    window.t100Events.frame(packet,record,trigger)
    window.t100Analysis.frame(packet,record,api)
  }

  let pickSession=null,opening=null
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
    opening=null
    const s=pickSession
    if(!s)return
    pickSession=null;s.handlers.abort();s.panel.remove()
    s.scene.scene.remove(s.marker);s.marker.geometry.dispose();s.marker.material.dispose();s.scene.renderScene()
    stage()?.classList.remove('t100-picking')
  }
  function navigationSummary(info){
    const dl=element('dl')
    const add=(name,value)=>dl.append(element('dt','',name),element('dd','',value??'未核实'))
    const modes={ideal:'理想感知',truth:'全局真值 · 调试',simulated:'模拟感知',real:'真实感知 · 未接入'}
    add('场景',info.name)
    add('主车','T100 · '+info.ego)
    add('规划 / 控制',[info.selected.planning,info.selected.control].map(x=>x||'未选择').join(' / '))
    add('感知',modes[info.mode])
    add('地图',info.map_name)
    add('地图版本',info.bundle)
    add('业务修订',info.business_revision===0?'无覆盖':info.business_revision)
    if(info.enabled!=null){
      add('已启用事件',info.enabled+' 个场景 · '+info.traffic_events+' 个原生 · '+info.barriers+' 个路障')
    }
    const w=info.weather,n=info.native_initial
    const names={cloudy:'多云',free:'晴',overcast:'阴',rain:'雨',snow:'雪',dry:'无降水'}
    const original=n?[names[n.cloud]||n.cloud,names[n.precipitation]||n.precipitation,
      n.visibility?'能见度 '+Number(n.visibility)+' m':''].filter(Boolean).join(' · '):''
    add('初始天气',w?w.rain_mmh+' mm/h · 能见度 '+w.visibility_m+' m · '+w.sun_lux+' lx':
      original||'原生文件未明确初值')
    if(info.environment)add('天气文件',info.environment)
    return dl
  }
  async function pickGoal(){
    if(pickSession||opening){cancelPick();return}
    if(desktop().nav)return
    const ticket=opening={}
    try{
      await finishWaypoints(editor())
      if(opening!==ticket)return
      await window.t100Navigation.editForGoal()
      if(opening!==ticket)return
    }finally{if(opening===ticket)opening=null}
    const scene=editor(),sim=store()?.state.scenario
    if(!sim?.currentScenario?.id||!scene?.sceneParser?.planners?.length)throw Error('请先打开包含自车的场景')
    const marker=native().goalMarker(),panel=element('section','t100-workspace-popover t100-goal-panel')
    marker.renderOrder=310;marker.visible=false;scene.scene.add(marker)
    // Keep the dot legible at city scale and at lane scale, without changing the pick.
    marker.onBeforeRender=(_renderer,_scene,camera)=>{
      const depth=-marker.position.clone().applyMatrix4(camera.matrixWorldInverse).z
      const height=2*(camera.isPerspectiveCamera?depth:1)/camera.projectionMatrix.elements[5]
      if(height>0&&scene.wrapper.clientHeight){
        marker.scale.setScalar(5*height/(marker.geometry.parameters.radius*scene.wrapper.clientHeight))
        marker.updateMatrixWorld(true)
      }
    }
    const title=element('strong','','导航目标'),hint=element('p'),label=element('label','','录制方式')
    const record=element('select'),details=element('details'),check=element('div','t100-check')
    const summary=element('summary','','本次运行配置')
    details.append(summary)
    check.setAttribute('role','status')
    for(const [id,name] of [['auto','自动录制'],['locked','录制并锁定'],['off','不录制']])
      record.add(new Option(name,id))
    record.id='t100-record';label.append(record)
    // Electron may keep keyboard focus on the toolbar when opening a native select.
    record.onpointerdown=()=>record.focus()
    const s={scene,sceneId:sim.currentScenario.id,panel,marker,goal:null,handlers:new AbortController()}
    const confirm=button('t100-confirm-goal','确认导航','确认导航',async()=>{
      if(s!==pickSession||!s.goal||!s.check||confirm.disabled)return
      if(sim.isDirty)return inspect()
      const options={goal_wgs84:s.goal.slice(),recording:record.value,check:s.check}
      cancelPick();await window.t100Navigation.start(options)
    })
    const cancel=button('t100-cancel-goal','取消','取消',cancelPick)
    const retry=button('t100-recheck','重新检查','重新检查',inspect)
    const actions=element('div','t100-goal-actions');actions.append(retry,cancel,confirm)
    panel.append(title,hint,label,details,check,actions)
    pickSession=s;stage().append(panel);stage().classList.add('t100-picking')
    let generation=0
    async function inspect(){
      const seq=++generation
      s.check=null;confirm.disabled=true
      details.replaceChildren(summary)
      check.classList.remove('blocked')
      check.textContent='正在核对场景与主车…'
      if(sim.isDirty){
        const save=button('t100-save-now','保存并检查','保存并检查',async()=>{
          save.disabled=true
          try{await store().dispatch('scenario/saveScenario')}
          finally{if(s===pickSession)await inspect()}
        })
        check.replaceChildren('场景尚未保存 ',save)
        return
      }
      if(!s.goal){check.textContent='选点后自动检查';return}
      try{
        const result=await window.t100Navigation.checkNavigation(s.sceneId,s.goal)
        if(s!==pickSession||seq!==generation)return
        details.append(navigationSummary(result.summary))
        check.replaceChildren()
        if(result.issues.length){
          check.classList.add('blocked')
          const targets={planning:'规划',control:'控制',ego:'主车配置',scene:'场景',events:'事件',elements:'业务元素'}
          result.issues.forEach((issue,i)=>{
            const text=[targets[issue.target],issue.key,issue.error].filter(Boolean).join(' · ')
            const link=button('t100-issue-'+i,'定位 '+text,text,()=>{
              if(s!==pickSession||seq!==generation)return
              cancelPick()
              return window.t100Navigation.locateIssue(result.scene_id,issue)
            })
            link.dataset.target=issue.target;check.append(link)
          })
        }else if(result.checked_digest){
          const first=result.summary.first_case
          if(first){record.value='locked';record.disabled=true}
          check.textContent=first?'首测 '+first+' · 真实路界核验 · 独立授权未通过':'自动检查通过'
          s.check=result;confirm.disabled=false
        }else throw Error('缺少检查结果，请重新检查')
      }catch(e){
        if(s!==pickSession||seq!==generation)return
        check.textContent=e.message;check.classList.add('blocked')
      }
    }
    function update(goal,pos){
      s.goal=goal;marker.visible=!!goal;inspect()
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
    window.addEventListener('keydown',e=>{
      if(e.key==='Escape'&&e.target!==record&&!document.querySelector('dialog[open],.el-message-box'))cancelPick()
    },opts)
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
    updateSteps(d.phase)
    window.t100Intervention.refresh()
    if(!nav)mode(false)
  })
  let historyTime=null
  window.addEventListener('t100-history-time',({detail:d})=>{
    const s=desktop();if(!s)return
    historyTime=d.active?d:null;s.history=d.active;s.playing=d.playing
    window.t100Intervention.refresh()
    if(d.active)s.time=d.time
    document.body.classList.toggle('t100-archive',d.active)
    install()
    const range=document.querySelector('#t100-native-seek'),speed=document.querySelector('#t100-native-speed')
    if(range){range.min=d.min??0;range.max=d.max??0;range.value=d.time??0}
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
  function temporaryTraffic(){
    const nav=window.t100Navigation,initial=nav.current(),f=initial.frame
    if(desktop().phase!=='paused'||historyTime)throw Error('请先冻结当前世界')
    const dialog=element('dialog');dialog.id='t100-temporary'
    dialog.innerHTML='<header>临时脚本交通 · S</header><small>相对主车后轴，前、左为正。距离单位为米。</small>'+
      '<label>对象<select id="participant"></select></label><label>操作<select id="operation"></select></label>'+
      '<div class="fields"></div><canvas width="360" height="160"></canvas>'+
      '<small>蓝色为主车后轴，黄色为脚本对象与路线。只按脚本运动，到终点停车。</small>'+
      '<output></output><footer><button id="cancel">取消</button><button id="preview">加入冻结预览</button></footer>'
    const get=s=>dialog.querySelector(s),list=get('#participant'),ops=get('#operation'),box=get('.fields')
    const actors=f.world.entities.filter(a=>a.script_id!=null)
    const names={vehicle:'车辆',pedestrian:'行人'}
    list.add(new Option('新增行人','pedestrian'));list.add(new Option('新增车辆','vehicle'))
    for(const a of actors)list.add(new Option(names[a.kind]+' '+a.script_id,String(a.id)))
    const c=Math.cos(f.yaw),s=Math.sin(f.yaw)
    const xy=(x,y)=>[f.x+x*c-y*s,f.y+x*s+y*c]
    const actor=()=>actors.find(a=>String(a.id)===list.value)
    const kind=()=>actor()?.kind||list.value
    function fields(){
      const a=actor(),car=kind()==='vehicle',op=ops.value
      const x=a?(a.x-f.x)*c+(a.y-f.y)*s:car?-8:7
      const y=a?(f.x-a.x)*s+(a.y-f.y)*c:car?0:-1.4
      let id=1
      while(actors.some(v=>v.kind===kind()&&v.script_id===id)||
            nav.previews().some(p=>p.command?.kind===kind()&&p.command.id===id))id++
      box.replaceChildren()
      const input=(label,key,value)=>{
        const row=element('label','',label),node=element('input')
        node.type='number';node.step='any';node.id=key;node.value=Number(value.toFixed(5))
        row.append(node);box.append(row)
      }
      if(op==='add')input('编号','id',id)
      if(['move','add'].includes(op)){
        input('纵向','x',x);input('横向','y',y)
        input('相对朝向 °','yaw',a?(a.yaw-f.yaw)*180/Math.PI:car?0:90)
      }
      if(op==='add'){
        input('长','length',car?3:.45);input('宽','width',car?1.4:.55);input('高','height',car?1.5:1.7)
      }
      if(['add','script','speed'].includes(op))input('速度 m/s','speed',a?.speed??(car?1:1.4))
      if(['add','script'].includes(op)){
        input('终点纵向','gx',car?x+2:x);input('终点横向','gy',car?y:y+4.2)
      }
      const val=(key,fallback)=>get('#'+key)?.valueAsNumber??fallback
      const canvas=get('canvas'),ctx=canvas.getContext('2d')
      function draw(){
        const u=val('x',x),v=val('y',y),gx=val('gx',u),gy=val('gy',v)
        const scale=Math.min(12,152/Math.max(1,Math.abs(u),Math.abs(gx)),60/Math.max(1,Math.abs(v),Math.abs(gy)))
        ctx.setTransform(1,0,0,1,180,80);ctx.clearRect(-180,-80,360,160)
        ctx.fillStyle='#53c2ff';ctx.fillRect(-3,-3,6,6);ctx.fillText('前 →',8,4)
        ctx.strokeStyle=ctx.fillStyle='#ffce77';ctx.beginPath();ctx.moveTo(u*scale,-v*scale)
        ctx.lineTo(gx*scale,-gy*scale);ctx.stroke();ctx.fillRect(gx*scale-2,-gy*scale-2,4,4)
        ctx.translate(u*scale,-v*scale);ctx.rotate(-val('yaw',a?(a.yaw-f.yaw)*180/Math.PI:0)*Math.PI/180)
        const l=scale*val('length',a?.length),w=scale*val('width',a?.width)
        ctx.strokeRect(-l/2,-w/2,l,w)
      }
      draw();box.oninput=draw
      get('#preview').onclick=async()=>{
        try{
          const now=nav.current()
          if(desktop().phase!=='paused'||historyTime||now?.sample_ms!==initial.sample_ms||
              now.frame.world.epoch!==f.world.epoch)throw Error('冻结帧已变化，请关闭后重试')
          if([...box.querySelectorAll('input')].some(n=>!Number.isFinite(n.valueAsNumber)))throw Error('请完整输入数值')
          const command={op:op==='speed'?'script':op,kind:kind(),id:a?.script_id??val('id')}
          if(get('#x'))[command.x,command.y]=xy(val('x'),val('y'))
          if(get('#yaw'))command.yaw=f.yaw+val('yaw')*Math.PI/180
          if(get('#gx'))command.route=[xy(val('gx'),val('gy'))]
          for(const k of ['length','width','height','speed'])if(get('#'+k))command[k]=val(k)
          await nav.intervene({command,...(a?{target_created_ms:a.created_ms}:{})})
          dialog.close();notice('已加入预览，下一步校验实际落点')
        }catch(err){get('output').textContent=err.message}
      }
    }
    list.onchange=()=>{
      ops.replaceChildren()
      for(const [k,name] of Object.entries(actor()?{speed:'调速',script:'修改路线和速度',move:'移动',remove:'移除'}:{add:'新增'}))
        ops.add(new Option(name,k))
      fields()
    }
    ops.onchange=fields;get('#cancel').onclick=()=>dialog.close()
    dialog.onclose=()=>dialog.remove()
    document.body.append(dialog);list.onchange();dialog.showModal()
  }
  function updateSteps(phase){
    const host=document.querySelector('#t100-step-controls')
    if(!host)return
    const nav=window.t100Navigation,f=nav?.current()?.frame,n=f?.navigation
    host.hidden=nav?.reviewing()||!n||!['running','paused'].includes(phase)||!!historyTime
    if(host.hidden)return
    const lock=host.querySelector('#t100-run-lock'),record=nav.record()
    lock.hidden=!record?.record
    lock.disabled=!!record?.locked
    lock.textContent=record?.locked?'已锁定':'锁定录制'
    const btn=host.querySelector('#t100-nav-pause')
    const paused=n.requested?.op==='pause'
    btn.textContent=paused?'继续导航':'暂停导航'
    btn.disabled=!n.active||nav.previews().some(x=>x.navigation)
    btn.title='仅向 P1 请求，世界时钟独立 · 最近状态 '+(n.latest?.run_state??'未知')+' · 实速 '+f.speed.toFixed(3)+' m/s'
    host.querySelector('.t100-step-options').hidden=phase!=='paused'
    const undo=host.querySelector('#t100-preview-undo'),last=nav.previews().at(-1)
    undo.hidden=!last
    if(last)undo.title='撤销 '+JSON.stringify(last)
  }
  function stepControls(panel){
    if(!panel||panel.querySelector('#t100-step-controls'))return
    const host=element('span')
    host.id='t100-step-controls';host.hidden=true
    const options=element('span','t100-step-options')
    const nav=()=>window.t100Navigation
    function add(parent,id,label,fn){
      const b=element('button','',label)
      b.id=id;b.type='button'
      b.onclick=()=>Promise.resolve().then(fn).catch(notice)
      parent.append(b)
    }
    add(host,'t100-nav-pause','暂停导航',()=>nav().intervene({
      navigation:nav().current().frame.navigation.requested?.op==='pause'?'continue':'pause'}))
    add(host,'t100-intervene','运行干预',window.t100Intervention.open)
    add(host,'t100-run-lock','锁定录制',()=>nav().lock())
    add(options,'t100-temporary-edit','临时交通',temporaryTraffic)
    add(options,'t100-single-step','单步',()=>nav().intervene({steps:1}))
    const amount=element('input'),unit=element('select')
    amount.type='number';amount.step='any';amount.min='0.05';amount.value='0.5'
    amount.setAttribute('aria-label','步进量');unit.setAttribute('aria-label','步进单位')
    unit.add(new Option('秒','s'));unit.add(new Option('步','n'))
    options.append(amount,unit)
    add(options,'t100-multi-step','前进',()=>{
      const v=amount.valueAsNumber
      if(!Number.isFinite(v)||v<=0)throw Error('请输入正数')
      return nav().intervene(unit.value==='s'?{duration_ms:v*1000}:{steps:v})
    })
    add(options,'t100-preview-undo','撤销预览',()=>nav().intervene({undo:nav().previews().at(-1).request_id}))
    host.append(options);panel.append(host)
  }
  function historyControls(panel){
    if(!panel||panel.querySelector('#t100-native-seek'))return
    const range=element('input','t100-history-control')
    range.id='t100-native-seek';range.type='range';range.min='0';range.step='50';range.max='0'
    range.setAttribute('aria-label','回看进度');range.oninput=()=>window.t100HistoryPlayback?.seek(Number(range.value))
    const speed=element('select','t100-history-control')
    speed.id='t100-native-speed';speed.setAttribute('aria-label','回看倍速')
    for(const v of [.25,.5,1,2,4])speed.add(new Option(v+'×',v))
    speed.value='1';speed.onchange=()=>window.t100HistoryPlayback?.speed(Number(speed.value))
    if(historyTime){range.min=historyTime.min??0;range.max=historyTime.max??0;range.value=historyTime.time??0;speed.value=String(historyTime.speed??1)}
    panel.append(range,speed)
  }
  function install(){
    const view=stage(),main=document.querySelector('#main')
    if(!view||!main||!native())return
    main.classList.toggle('t100-chart-open',!!main.querySelector('.chart-bar .module-chart'))
    const play=document.querySelector('#shortcut-play')
    if(play&&!document.querySelector('#t100-nav-goal')){
      const btn=play.cloneNode(true);btn.id='t100-nav-goal';btn.title='导航';btn.disabled=false
      btn.setAttribute('aria-label','导航')
      btn.classList.remove('button-active')
      const [icon,label]=btn.children
      icon.replaceChildren(element('span','t100-pin'));label.textContent='导航'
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
      const events=button('t100-event-trace','事件执行节点','◇',()=>latest&&window.t100Events.trace(latest))
      cars.setAttribute('aria-expanded','false');toolbar.append(pts,cars,events)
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
    stepControls(document.querySelector('.player-controls-panel'))
    if(pickSession&&(store()?.state.scenario.currentScenario?.id!==pickSession.sceneId||
       store()?.state.scenario.status!=='modifying'||desktop().history||playerVisible))cancelPick()
    syncFlag()
    connectCamera()
  }
  const observer=new MutationObserver(install)
  observer.observe(document.body,{childList:true,subtree:true});install()
  return {mode,frame,bindCamera,cancelPick}
})()
