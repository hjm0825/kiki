'use strict'

// Render archived SDK samples using the official desktop PlayerScene and its map/model catalogs.
window.t100Replay = (() => {
  const states = new WeakMap()
  const perPlayer = player => {
    if (!states.has(player)) states.set(player, {boxes:new Map(), models:new Map(), map:null, centered:false})
    return states.get(player)
  }
  const runtime = player => {
    const scene = player?.wrapper?.playerScene
    if (!scene) throw Error('腾讯原生场景播放器尚未就绪')
    return scene
  }
  async function request(api,path,body) {
    const response = await fetch(api+path, body === undefined ? {} : {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
    })
    const data = await response.json()
    if (!response.ok) throw Error(data.error || ('仿真服务响应 '+response.status))
    return data
  }
  function clearBoxes(player) {
    const state = perPlayer(player)
    for (const mesh of state.boxes.values()) {
      runtime(player).scene.remove(mesh)
      mesh.geometry.dispose()
      mesh.material.dispose()
    }
    state.boxes.clear()
  }
  function clearTraces(scene) {
    // PlayerScene.clearSelf removes egos; v1.0 keeps the two trajectory maps alive.
    for (const map of [scene.trjMap,scene.trjTransparentMap]) {
      for (const path of map.values()) path.dispose()
      map.clear()
    }
  }
  function disposeTrail(player) {
    const state = perPlayer(player)
    if (state.trail) {
      state.trail.dispose()
      state.trail.line.material.dispose()
      state.trail = null
    }
  }
  async function prepare(player,run,api) {
    const scene = runtime(player), state = perPlayer(player)
    const bundle = run.snapshot?.bundle_id
    if (!bundle) throw Error('录制缺少地图标识')
    if (state.run === run.run_id && state.map===scene.sceneParser.mapName && scene.hadmap.loaded() && scene.egoMap.size) return
    const config = await request(api,'/api/config?roads=0&bundle_id='+encodeURIComponent(bundle))
    wipe(player)
    disposeTrail(player)
    clearTraces(scene)
    scene.clearScene()
    state.models.clear()
    state.run = null
    if (!scene.hadmap.findHadmap(config.native_map)) await scene.hadmap.loadHadmapinfo()
    if (!await scene.loadHadmap(config.native_map)) throw Error('腾讯地图服务无法打开 '+config.native_map)
    // The mutable editor library can be renamed/deleted after recording. The native
    // player needs only the recorded map and catalog identity to rebuild the ego.
    scene.sceneParser.planners = [{id:'1',name:'T100'}]
    await scene.createSelf()
    if (!scene.egoMap.get('1')?.model) throw Error('原生主车模型 T100 加载失败')
    scene.change2TopCamera()
    state.map = config.native_map
    state.run = run.run_id
    state.centered = false
    wipe(player)
  }
  function wipe(player) {
    const scene=runtime(player)
    scene.resetSelf()
    for(const ego of scene.egoMap.values())if(ego.model)ego.model.visible=false
    scene.clearDynamicSceneData()
    clearBoxes(player)
    perPlayer(player).trail?.reset()
    scene.renderScene()
  }
  const valid = (...numbers) => numbers.every(Number.isFinite)
  const label = version => version?.name || version?.id || '未记录'
  function modelId(scene,obj,definition) {
    if (obj.native_model_id != null) return String(obj.native_model_id)
    const source = definition?.source || {}
    const name = source.vehicleType || source.pedestrianType || source.obstacleType
    if (!name) return null
    const lists = {vehicle:'vehicleList',static:'obstacleList',pedestrian:'pedestrianList'}
    const entry = scene.catalogs[lists[obj.kind]]?.find(item=>item.variable === name)
    const params = Array.isArray(entry?.catalogParams) ? entry.catalogParams[0] : entry?.catalogParams
    return params?.properties?.modelId == null ? null : String(params.properties.modelId)
  }
  function dimensionBox(player,obj,seen) {
    if (!valid(obj.lon,obj.lat,obj.yaw_enu,obj.length,obj.width,obj.height) ||
        Math.min(obj.length,obj.width,obj.height)<=0) return
    const scene=runtime(player), state=perPlayer(player), key=String(obj.id)
    let mesh=state.boxes.get(key)
    if (!mesh) {
      mesh=window.t100Native.createRecordedBox(1,1,1)
      mesh.userData.recordedObjectId=key
      scene.scene.add(mesh)
      state.boxes.set(key,mesh)
    }
    const [x,y]=scene.hadmap.ct.lonlat2xyz(obj.lon,obj.lat,0)
    mesh.position.set(x,y,obj.height/2)
    mesh.rotation.z=obj.yaw_enu
    mesh.scale.set(obj.length,obj.width,obj.height)
    mesh.updateMatrixWorld(true)
    seen.add(key)
  }
  function drawTraffic(player,objects,run,time) {
    const scene=runtime(player), state=perPlayer(player), seen=new Set()
    const traffic={cars:[],obstacles:[],dynamicObstacles:[],lights:[],
      carMap:new Map(),obstacleMap:new Map(),dynamicObstacleMap:new Map()}
    const inputs=run.snapshot?.scene_objects || [], loading=[]
    // v1's native label renderer calls .toFixed on every field even when its
    // label is hidden. Preserve unknown historical quantities as a dash.
    const missingLabel={toFixed:()=>'—'}
    for (const obj of objects) {
      const definition=inputs.find(item=>item.id === obj.id)
      const type=modelId(scene,obj,definition), names={
        vehicle:['cars','carMap','vehicleList'],static:['obstacles','obstacleMap','obstacleList'],
        pedestrian:['dynamicObstacles','dynamicObstacleMap','pedestrianList']
      }[obj.kind]
      const catalog=names && type!=null && scene.catalogs[names[2]].find(item=>{
        const params=Array.isArray(item.catalogParams)?item.catalogParams[0]:item.catalogParams
        return String(params.properties.modelId)===type
      })
      if (!catalog) {dimensionBox(player,obj,seen);continue}
      const nativeAnchor=valid(obj.native_lon,obj.native_lat,obj.native_yaw)
      const actor={id:obj.native_id ?? obj.id,type,time,heading:nativeAnchor?obj.native_yaw:obj.yaw_enu,
        x:nativeAnchor?obj.native_lon:obj.lon,y:nativeAnchor?obj.native_lat:obj.lat,
        length:obj.length,width:obj.width,height:obj.height,v:obj.speed ?? 0}
      actor.showAbsVelocity=Number.isFinite(obj.speed)?obj.speed:missingLabel
      for(const field of ['showAbsAcc','showRelativeAcc','showRelativeVelocity',
        'showRelativeVelocityHorizontal','showRelativeDistVertical','showRelativeDistHorizontal']){
        actor[field]=Number.isFinite(obj[field])?obj[field]:missingLabel
      }
      if (!valid(actor.x,actor.y,actor.heading)) continue
      // Tencent's v1 player dereferences a pedestrian's original scenario
      // record before it creates the 3D actor. Restore catalog geometry for
      // recordings whose mutable editor scenario has since been deleted.
      const params=Array.isArray(catalog.catalogParams)?catalog.catalogParams[0]:catalog.catalogParams
      const tables={vehicle:'vehiclesMap',static:'obstaclesMap',pedestrian:'pedestriansMap'}
      const table=scene.sceneParser[tables[obj.kind]]
      const key=String(obj.kind==='pedestrian'?-actor.id:actor.id)
      if(table && !table.has(key))table.set(key,{id:key,boundingBox:params.boundingBox,angle:0})
      const cacheKey=obj.kind+':'+type
      if(!state.models.has(cacheKey)){
        const method={vehicle:'loadCarModel',static:'loadObstacleModel',pedestrian:'loadPedestrianModel'}[obj.kind]
        const ready=scene.modelsManager[method]({type,subType:type,boundingBox:params.boundingBox},false)
          .catch(err=>{state.models.delete(cacheKey);throw err})
        state.models.set(cacheKey,ready)
      }
      loading.push(state.models.get(cacheKey))
      traffic[names[0]].push(actor)
      traffic[names[1]].set(actor.id,actor)
    }
    scene.processTrafficLoc(traffic)
    for (const [key,mesh] of state.boxes) if (!seen.has(key)) {
      scene.scene.remove(mesh);mesh.material.dispose();mesh.geometry.dispose();state.boxes.delete(key)
    }
    return Promise.all(loading)
  }
  function points(coords) {
    // Native Trajectory allocates a fixed 400-point buffer.
    if (!coords || coords.length<2) return []
    const n=Math.min(400,coords.length)
    return Array.from({length:n},(_,i)=>{
      const [x,y]=coords[Math.round(i*(coords.length-1)/(n-1))]
      return {x,y,z:0}
    })
  }
  function paint(player,packet,run) {
    const scene=runtime(player), state=perPlayer(player)
    const {native,frame}=packet
    if (!frame || native?.ego?.length !== 3 || !native.ego.every(Number.isFinite)) {
      wipe(player)
      return {actors:0,status:packet.status}
    }
    const id=scene.egoMap.keys().next().value
    if (id===undefined) throw Error('原生场景未加载 T100 主车')
    const ego=scene.egoMap.get(id)
    const [lon,lat,yaw]=native.ego, vel=Number(frame.speed)||0
    ego.model.visible=true
    const models=drawTraffic(player,native.objects || [],run,packet.sample_ms)
    const location=scene.processSelfLoc([{id,pos:{x:lon,y:lat,z:0},rpy:{x:0,y:0,z:yaw},angular:{x:0,y:0,z:0},
      vel:{x:vel*Math.cos(yaw),y:vel*Math.sin(yaw),z:0},time:packet.sample_ms}])
    const planned=scene.trjMap.get(id)
    const plan=frame.plan_valid && ['ok','valid'].includes(packet.plan_status) ? points(native.trajectory) : []
    if (plan.length) planned.render(plan)
    else planned.reset()
    if (!state.trail) {
      state.trail=new planned.constructor(scene.scene,scene.hadmap.ct)
      state.trail.line.material=state.trail.line.material.clone()
      state.trail.line.material.color.setHex(0x63c9ff)
      state.trail.plane.visible=false
    }
    const trail=points(native.actual_path)
    if (trail.length) state.trail.render(trail)
    else state.trail.reset()
    if (!state.centered || state.frameRun!==run.run_id) {
      scene.locateObject({type:'planner',id})
      state.centered=true
      state.frameRun=run.run_id
    }
    scene.renderScene()
    return Promise.all([location,models]).then(()=>{
      // Stock model loading attaches FBX children asynchronously. A paused
      // seek must paint those children even if there is no following tick.
      scene.renderScene()
      return {status:packet.status,actors:(native.objects || []).length,ego:[lon,lat,yaw]}
    })
  }
  function make(tag,text,className) {
    const node=document.createElement(tag)
    if (text!=null) node.textContent=text
    if (className) node.className=className
    return node
  }
  function option(select,value,text) {select.add(new Option(text,value))}
  function choice(select,entries,pick) {
    select.replaceChildren()
    for(const [value,text] of entries) option(select,value,text)
    if(entries.some(([id])=>id===pick)) select.value=pick
  }
  async function extraView(host,onViewport) {
    const view=make('div',null,'t100-compare-view')
    host.append(view)
    const player=window.t100Native.createPlayer()
    const scene=window.t100Native.createScene(view)
    player.wrapper.playerScene=scene
    Object.defineProperty(view,'t100PlayerScene',{get:()=>scene})
    // PlayerWrapper.init also replaces singleton signal listeners and schedules a
    // permanent animation loop. Independent replay scenes render on explicit ticks.
    await scene.init(view,0,0,'running')
    scene.prepareRender(view)
    scene.change2TopCamera()
    const resize=()=>{
      const width=view.clientWidth,height=view.clientHeight
      if(!width || !height)return
      scene.aspect=width/height
      scene.renderer.setSize(width,height)
      scene.halfWidth=width/2;scene.halfHeight=height/2
      scene.zoomCameraTop(scene.topSceneZoomFactor)
      scene.renderScene()
    }
    const releaseCamera=window.t100Workspace.bindCamera(view,scene,onViewport)
    const observer=new ResizeObserver(resize)
    try {
      await scene.hadmap.loadHadmapinfo()
      observer.observe(view);resize()
      return {player,view,dispose}
    } catch(error){dispose();throw error}
    function dispose(){
      releaseCamera()
      observer.disconnect()
      disposeTrail(player);clearBoxes(player);clearTraces(scene)
      scene.clearScene()
      scene.flyControls?.dispose?.()
      scene.renderer.dispose()
      scene.renderer.forceContextLoss?.()
      view.remove()
    }
  }
  const sec = ms=>Number.isFinite(ms)?(ms/1000).toFixed(2)+' s':'—'
  const when = packet=>({before_start:'尚未开始',ended:'已结束',missing:'缺少有效采样'})[packet.status] ||
    ('车态 '+sec(packet.sample_ms)+' · '+(packet.frame?.plan_valid?'规划 '+sec(packet.plan_ms):'规划轨迹缺数'))
  const runLabel = r=>[r.snapshot?.scene_name || r.snapshot?.map_name || '园区导航',
    label(r.version)+' / '+label(r.control), new Date(r.created_utc).toLocaleString('zh-CN')].join(' · ')
  function mount(host,{api,close,central,setPlayerVisible,baselineId,candidateId}) {
    const shell=host.closest?.('#main')
    const outer=make('section',null,'t100-replay')
    host.append(outer)
    const style=make('style')
    style.textContent=`
      .t100-replay {position:absolute;inset:0;z-index:8;pointer-events:none;display:flex;flex-direction:column;color:#eceef0;font:13px/1.4 sans-serif}
      .t100-replay [hidden]{display:none!important}
      .stage .t100-history>.t100-replay{pointer-events:none}
      .t100-replay .history-actions,.t100-replay .playbar,.t100-replay .run-metrics {pointer-events:auto;background:#292b30;display:flex;gap:8px;padding:6px 9px;flex-wrap:wrap;align-items:center}
      .t100-replay .history-actions label{display:flex;gap:5px;align-items:center}
      .t100-replay .history-actions select{max-width:230px}
      .t100-replay button,.t100-replay select{background:#373a40;color:#f1f1f1;border:1px solid #585b61;border-radius:3px;padding:3px 6px}
      .t100-replay button:disabled{opacity:.45}
      .t100-replay .native-viewports{position:relative;display:flex;flex:1;min-height:0}
      .t100-replay .t100-compare-view{position:relative;flex:1;min-width:0;overflow:hidden;pointer-events:auto;background:#202126}
      .t100-replay .t100-compare-view+ .t100-compare-view{border-left:2px solid #66727b}
      .t100-replay .view-identities{position:absolute;top:0;left:0;right:0;display:flex;z-index:1}
      .t100-replay .identity{flex:1;min-width:0;text-align:left;color:white;padding:4px 8px;background:rgba(32,34,39,.83);border:none;border-radius:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;pointer-events:auto;cursor:copy}
      .t100-replay .playbar input{flex:1;min-width:80px}.t100-replay .run-metrics{font-size:12px;padding-top:0}
      .t100-replay .run-metrics:empty{display:none}.t100-replay [role=alert]{color:#ffd193}
    `
    outer.append(style)
    const actions=make('div',null,'history-actions'), renders=make('div',null,'native-viewports')
    const identityRow=make('div',null,'view-identities'),identity=[make('button',null,'identity'),make('button',null,'identity')]
    identityRow.append(...identity);renders.append(identityRow)
    const playbar=make('div',null,'playbar'),metrics=make('div',null,'run-metrics')
    outer.append(actions,renders,playbar,metrics)
    function select(title,id) {
      const l=make('label',title),s=make('select');s.id=id;l.append(s);actions.append(l);return s
    }
    const baseline=select('录制','t100-baseline'), candidate=select('对比','t100-candidate')
    const plan=select('重跑规划','t100-candidate-planning'),control=select('重跑控制','t100-candidate-control')
    baseline.parentElement.hidden=true
    const recordLabel=make('label','录制此次重跑'),record=make('input')
    record.type='checkbox';record.id='t100-rerun-record'
    recordLabel.prepend(record);actions.append(recordLabel)
    const rerun=make('button','闭环重跑'),exit=make('button','退出回放')
    rerun.id='t100-rerun';actions.append(rerun,exit)
    const play=make('button','播放'),slider=make('input'),at=make('output'),error=make('output')
    slider.type='range';slider.min='0';slider.step='50';slider.value='0';slider.setAttribute('aria-label','仿真时间轴')
    play.id='t100-replay-play';slider.id='t100-replay-time'
    error.setAttribute('role','alert')
    play.hidden=slider.hidden=at.hidden=true
    const baselineNote=make('span');baselineNote.hidden=true
    actions.append(error,baselineNote)
    playbar.hidden=true
    playbar.append(play,slider,at)
    let closed=false,epoch=0,readyEpoch=-1,seq=0,views=[],runs=[],selected=[],playing=false,lastPlay=0,pending=null,timer=null
    let queue=Promise.resolve(), tick=0, framesLoading=false
    let rate=1, clockStart=0, clockPosition=0, job=null
    function notifyTransport(active=!closed){
      window.dispatchEvent(new CustomEvent('t100-history-time',{detail:{active,playing,speed:rate,
        time:Number(slider.value),max:Number(slider.max)}}))
    }
    const centralPlayer=window.t100Native.player
    function visible(value){if(setPlayerVisible)setPlayerVisible(value);else if(central)central.hidden=!value}
    function playingState(value) {
      playing=value;play.textContent=value?'暂停':'播放'
      clockPosition=Number(slider.value);clockStart=lastPlay=performance.now();notifyTransport()
    }
    function showError(e) {if(!closed)error.textContent=e?.message || String(e)}
    async function sources() {
      const data=await request(api,'/api/runs')
      if(closed)return
      runs=[...(data.runs||[])]
      if(job?.sample && !runs.some(r=>r.run_id===job.token))runs.push(job.sample)
      choice(baseline,(data.runs||[]).map(r=>[r.run_id,runLabel(r)]),baseline.value || baselineId)
      const children=runs.filter(r=>r.baseline_id===baseline.value)
      choice(candidate,[['','单条回放'],...children.map(r=>[r.run_id,runLabel(r)])],candidate.value || candidateId)
    }
    function showIdentity(i,r,sample) {
      const node=identity[i], shortId=r.run_id.slice(0,8)
      node.dataset.runId=r.run_id
      node.title=runLabel(r)+' · '+r.run_id+'（点击复制完整运行编号）'
      node.textContent=[i?'候选':'录制',r.snapshot?.scene_name || r.snapshot?.map_name || '园区导航',
        label(r.version)+' / '+label(r.control),shortId,sample].filter(Boolean).join(' · ')
      node.onclick=async()=>{
        try{await navigator.clipboard.writeText(r.run_id);error.textContent='已复制 '+shortId+' 的完整运行编号'}
        catch{error.textContent=r.run_id}
      }
    }
    let baselineIdentity
    function syncChoices() {
      const children=runs.filter(r=>r.baseline_id===baseline.value)
      choice(candidate,[['','单条回放'],...children.map(r=>[r.run_id,runLabel(r)])],candidate.value)
      selected=[baseline.value,candidate.value].filter(Boolean).map(id=>runs.find(r=>r.run_id===id))
      if(selected[0] && selected[0].run_id!==baselineIdentity && plan.options.length){
        baselineIdentity=selected[0].run_id
        const base=selected[0]
        if([...plan.options].some(o=>o.value===base.version?.id))plan.value=base.version.id
        if([...control.options].some(o=>o.value===base.control?.id))control.value=base.control.id
      }
      const parent=selected[0]?.baseline_id
      const orphan=parent && !runs.some(r=>r.run_id===parent)
      baselineNote.hidden=!orphan
      if(orphan)baselineNote.textContent='原基线已删除，可独立回看此录制。'
      slider.max=String(Math.max(0,...selected.map(r=>r.last_ms || 0)))
      play.disabled=!selected.length
      rerun.disabled=!selected[0]?.snapshot?.scene_digest || selected[0]?.status==='recording' ||
        !!pending || !plan.value || !control.value
      record.disabled=!!pending
      notifyTransport()
      identity[1].hidden=selected.length!==2
      selected.forEach((r,i)=>showIdentity(i,r))
    }
    function teardownViews() {for(const view of views)view.dispose();views=[]}
    async function readMetrics(key) {
      metrics.replaceChildren()
      if(!selected.length)return
      const [base,child]=selected
      const result=await request(api,child?'/api/compare?baseline='+base.run_id+'&candidate='+child.run_id:'/api/runs/'+base.run_id)
      if(closed || key!==epoch)return
      function addStats(r,name){
        const yn=v=>v===true?'是':v===false?'否':'待判定'
        metrics.append(make('span',name+' · 到达 '+yn(r.outcome?.arrived)+' · 碰撞 '+yn(r.outcome?.collision)))
        if(r.deceleration?.status==='event'){
          const button=make('button',name+'首次减速 '+sec(r.deceleration.sim_ms))
          button.onclick=()=>seek(r.deceleration.sim_ms);metrics.append(button)
        }else metrics.append(make('span',name+'首次减速 '+(r.deceleration?.status==='none'?'未要求减速':'数据不足')))
      }
      addStats(child?result.baseline:result,'录制')
      if(child){
        addStats(result.candidate,'候选')
        for(const [k,title,unit] of [['deceleration_seconds','减速时差','s'],['stop_distance_m','停车位置差','m']]){
          const metric=result[k] || {}
          const classification={within:'波动范围内',outside:'超出波动范围',unmeasured:'波动范围待测',unavailable:'数据不足'}
          metrics.append(make('span',title+' '+(Number.isFinite(metric.delta)?metric.delta.toFixed(2)+' '+unit:'—')+' · '+
            (classification[metric.classification] || '数据不足')+(Number.isFinite(metric.range_max)?'（0–'+metric.range_max.toFixed(2)+' '+unit+'）':'')))
        }
      }
    }
    // Each native scene owns its camera. Keep both showing the same geographic
    // window, including when one side has already stopped or has a missing tick.
    let focus=null,offset=[0,0],scale=.4
    function alignCameras(gesture={}){
      if(gesture.scale)scale=Math.max(.04,Math.min(16,scale*gesture.scale))
      offset[0]+=gesture.dx || 0;offset[1]+=gesture.dy || 0
      if(!focus || views.length!==2)return
      const left=runtime(views[0].player).cameraTop
      for(const v of views){
        const scene=runtime(v.player),cam=scene.cameraTop
        scene.cameraFollowPlanner=false
        const [x,y]=scene.hadmap.ct.lonlat2xyz(focus[0],focus[1],0)
        cam.position.set(x+offset[0],y+offset[1],50)
        cam.quaternion.copy(left.quaternion)
        if(scene.topSceneZoomFactor!==scale){scene.topSceneZoomFactor=scale;scene.zoomCameraTop(scale)}
        cam.updateMatrixWorld(true)
        scene.renderScene()
      }
    }
    async function draw() {
      if(closed || !selected.length || readyEpoch!==epoch) return
      const version=++seq,key=epoch,t=Number(slider.value),ids=selected.map(r=>r.run_id)
      const packets=await Promise.all(ids.map(id=>request(api,'/api/runs/'+id+'/frame?native=1&sim_ms='+t)))
      if(closed || version!==seq || key!==epoch)return
      // Both packets resolve before either scene is painted; an ended/missing side is cleared.
      const players=views.length===2?views.map(v=>v.player):[centralPlayer]
      if(players.length!==selected.length)return
      await Promise.all(players.map((player,i)=>paint(player,packets[i],selected[i])))
      if(closed || version!==seq || key!==epoch)return
      if(players.length===2){
        const track=packets[0].native?.actual_path || []
        focus=packets[0].native?.ego || track[track.length-1] || packets[1].native?.ego || focus
        alignCameras()
      }
      for(let i=0;i<players.length;i++){
        showIdentity(i,selected[i],when(packets[i]))
        identity[i].dataset.status=packets[i].status
        identity[i].dataset.simMs=String(t)
      }
      if(players.length===1)window.t100Workspace.frame(packets[0],selected[0])
      at.textContent=sec(t);notifyTransport()
      renders.dataset.time=String(t)
    }
    function load(reset=true) {
      const key=++epoch
      ++seq;playingState(false);if(reset)slider.value='0'
      metrics.replaceChildren()
      delete renders.dataset.time
      syncChoices()
      const targets=[...selected]
      queue=queue.catch(()=>{}).then(async()=>{
        if(closed || key!==epoch)return
        error.textContent=targets.length?'正在载入录制地图…':'暂无历史录制'
        teardownViews()
        shell?.classList.toggle('t100-compare-layout',targets.length===2)
        visible(targets.length===1)
        if(!targets.length)return
        try{
          if(targets.length===2){
            focus=null;offset=[0,0];scale=.4
            for(let i=0;i<2;i++) {
              if(closed || key!==epoch)break
              const extra=await extraView(renders,alignCameras)
              if(closed || key!==epoch){extra.dispose();return}
              views.push(extra)
            }
          }
          if(closed || key!==epoch)return
          const players=targets.length===2?views.map(v=>v.player):[centralPlayer]
          await Promise.all(players.map((p,i)=>prepare(p,targets[i],api)))
          if(closed || key!==epoch)return
          readyEpoch=key
          error.textContent=''
          await Promise.all([draw(),readMetrics(key)])
          if(targets.some(r=>r.status==='recording'))scheduleRefresh()
        }catch(e){if(key===epoch)showError(e)}
      })
      return queue
    }
    function scheduleRefresh(){
      clearTimeout(timer)
      if(!closed)timer=setTimeout(refreshProgress,750)
    }
    async function refreshProgress(){
      if(closed)return
      try{
        const old=selected.map(r=>[r.run_id,r.last_ms,r.status])
        const current=pending
        if(current){
          const live=await request(api,'/api/live/'+current.token)
          if(closed || pending!==current)return
          if(live.error)throw Error(live.error)
          if(live.record?.frame_count)current.sample=live.record
          if(['complete','interrupted','failed'].includes(live.phase)){
            pending=null;record.checked=false
            if(!current.sample)throw Error('重跑结束，未收到有效采样')
          }
        }
        await sources()
        if(closed)return
        if(current?.sample && candidate.value!==current.token){
          baseline.value=current.base;candidateId=current.token
          syncChoices();candidate.value=current.token;await load()
        }else{
          syncChoices()
          if(old.some(([id,t,status])=>{const r=selected.find(item=>item.run_id===id);return r && (r.last_ms!==t || r.status!==status)})){
            await draw()
            if(selected.every(r=>r.status!=='recording'))await readMetrics(epoch)
          }
        }
        if(pending || selected.some(r=>r.status==='recording'))scheduleRefresh()
      }catch(e){pending=null;showError(e);syncChoices()}
    }
    baseline.onchange=()=>{candidateId='';candidate.value='';load()}
    candidate.onchange=()=>{candidateId=candidate.value;load()}
    plan.onchange=control.onchange=syncChoices
    rerun.onclick=async()=>{
      if(pending)return
      const token=Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('')
      const next={token,base:baseline.value,keep:record.checked}
      pending=next;record.disabled=rerun.disabled=true;playingState(false)
      try{
        const previous=job
        if(previous)await request(api,'/api/release',{token:previous.token})
        if(closed || pending!==next)return
        job=next
        const req=await request(api,'/api/prepare',{request_id:next.token,baseline_id:next.base,
          version:plan.value,control:control.value,record:next.keep})
        if(closed || pending!==next)return
        await request(api,'/api/start',{token:req.token})
        if(closed)return
        error.textContent='等待候选运行的第一帧…';scheduleRefresh()
      }catch(e){
        if(closed)return
        pending=null;showError(e);syncChoices()
      }
    }
    let seeking=false,seekAgain=false
    async function renderSeek(){
      if(seeking){seekAgain=true;return}
      seeking=true
      try{
        do{seekAgain=false;await draw()}while(seekAgain && !closed)
      }catch(e){showError(e)}finally{seeking=false}
    }
    function seek(value){
      const max=Number(slider.max),step=Number(slider.step)
      if(!Number.isFinite(value)||!Number.isFinite(max))return
      slider.value=String(Math.max(0,Math.min(max,Math.round(value/step)*step)))
      playingState(false)
      ++seq
      renderSeek()
    }
    slider.oninput=()=>seek(Number(slider.value))
    let dragging=null
    function seekPointer(e){
      const rect=slider.getBoundingClientRect()
      if(rect.width)seek((e.clientX-rect.left)/rect.width*Number(slider.max))
    }
    slider.style.touchAction='none'
    slider.onpointerdown=e=>{
      if(e.button!==0)return
      e.preventDefault();e.stopPropagation()
      dragging=e.pointerId;slider.focus();slider.setPointerCapture(e.pointerId);seekPointer(e)
    }
    slider.onpointermove=e=>{
      if(dragging!==e.pointerId)return
      e.preventDefault();e.stopPropagation();seekPointer(e)
    }
    slider.onpointerup=e=>{
      if(dragging!==e.pointerId)return
      e.preventDefault();e.stopPropagation();seekPointer(e);dragging=null
      if(slider.hasPointerCapture(e.pointerId))slider.releasePointerCapture(e.pointerId)
    }
    slider.onpointercancel=slider.onlostpointercapture=()=>{dragging=null}
    slider.onkeydown=e=>{
      const step=Number(slider.step),value=Number(slider.value)
      const targets={ArrowLeft:value-step,ArrowDown:value-step,ArrowRight:value+step,ArrowUp:value+step,
        Home:0,End:Number(slider.max),PageDown:value-1000,PageUp:value+1000}
      if(!(e.key in targets))return
      e.preventDefault();e.stopPropagation();seek(targets[e.key])
    }
    slider.onkeyup=e=>e.stopPropagation()
    play.onclick=()=>{if(!playing && Number(slider.value)>=Number(slider.max))slider.value=0;playingState(!playing)}
    async function cycle(now){
      if(closed)return
      tick=requestAnimationFrame(cycle)
      if(!playing || framesLoading || now-lastPlay<50)return
      const next=Math.min(Number(slider.max),clockPosition+Math.floor((now-clockStart)*rate/50)*50)
      if(next===Number(slider.value))return
      slider.value=next
      lastPlay=now;framesLoading=true
      try{await draw()}catch(e){showError(e);playingState(false)}finally{framesLoading=false}
      if(Number(slider.value)>=Number(slider.max))playingState(false)
    }
    let cleanup
    const transport={
      toggle:()=>play.onclick(),
      seek,
      speed(value){if([.25,.5,1,2,4].includes(value)){rate=value;playingState(playing)}},
      stop:()=>close?.()
    }
    window.t100HistoryPlayback=transport
    function dispose(){
      if(closed)return cleanup
      closed=true;++seq;++epoch
      if(window.t100HistoryPlayback===transport){delete window.t100HistoryPlayback;notifyTransport(false)}
      const released=job?request(api,'/api/release',{token:job.token}):Promise.resolve()
      clearTimeout(timer);cancelAnimationFrame(tick)
      shell?.classList.remove('t100-compare-layout')
      outer.remove()
      // A map read may still be building geometry inside the native renderer.
      // Finish it before freeing its WebGL context or yielding the central player.
      cleanup=Promise.all([queue.catch(()=>{}),released]).finally(()=>{
        teardownViews()
        if(centralPlayer?.wrapper?.playerScene){wipe(centralPlayer);disposeTrail(centralPlayer);perPlayer(centralPlayer).run=null}
      })
      return cleanup
    }
    exit.onclick=()=>{dispose();close?.()}
    const ready=(async()=>{
      await sources()
      const cfg=await request(api,'/api/config?roads=0')
      if(closed)return
      choice(plan,(cfg.versions||[]).map(v=>[v.id,label(v)]),cfg.selected_version)
      choice(control,(cfg.controls||[]).map(c=>[c.id,label(c)]),cfg.selected_control)
      await load()
      if(!closed)tick=requestAnimationFrame(cycle)
    })().catch(showError)
    async function refresh(){
      await sources()
      if(!closed)syncChoices()
    }
    return {dispose,ready,refresh}
  }
  return {mount,prepare,paint,clear:wipe}
})()
