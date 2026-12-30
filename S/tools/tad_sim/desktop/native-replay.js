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
    if (run.snapshot?.p2_mvp && !scene.hadmap.findHadmap(config.native_map))
      throw Error('原生地图目录缺少此录制对应的地图 '+config.native_map)
    if (!await scene.loadHadmap(config.native_map)) throw Error('腾讯地图服务无法打开 '+config.native_map)
    state.base=new Map(scene.scene.children.filter(m=>!m.isLight&&!m.isCamera).map(m=>[m,m.visible]))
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
    for (const path of scene.trjMap.values()) path.reset()
    for(const ego of scene.egoMap.values())if(ego.model)ego.model.visible=false
    scene.clearDynamicSceneData()
    clearBoxes(player)
    perPlayer(player).trail?.reset()
    scene.renderScene()
  }
  function visibility(player,base,world,overlay=true){
    const scene=runtime(player),state=perPlayer(player)
    state.layers=overlay?[base,world]:null
    for(const [item,visible] of state.base||[])item.visible=base&&visible
    for(const table of [scene.egoMap,scene.trafficVMap,scene.trafficOMap,scene.trafficPMap])
      for(const actor of table.values())if(actor.model)actor.model.visible=world
    for(const mesh of state.boxes.values())mesh.visible=world
    for(const path of scene.trjMap.values())path.setVisible(!overlay)
    if(state.trail)state.trail.line.visible=!overlay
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
  function wallMesh(player,obj,seen) {
    const scene=runtime(player),state=perPlayer(player),key=String(obj.id)
    const kind=obj.analytic_wall.kind,count=kind==='sector'?192:kind==='polygon'?1:0
    if(!count||!Array.isArray(obj.wall_faces)||obj.wall_faces.length!==count||
       !valid(obj.lon,obj.lat,obj.height)||!(obj.height>0))throw Error('解析墙回放几何缺失')
    seen.add(key)
    const stamp=JSON.stringify([kind,obj.lon,obj.lat,obj.wall_faces,obj.height])
    const prior=state.boxes.get(key)
    if(prior){
      if(prior.userData.stamp!==stamp)throw Error('同一墙面在回放中发生变化')
      return
    }
    // Attribute coordinates are local to the archived entity, never a proxy box.
    const [x0,y0]=scene.hadmap.ct.lonlat2xyz(obj.lon,obj.lat,0),vertices=[]
    if(!valid(x0,y0))throw Error('解析墙回放原点错误')
    for(const face of obj.wall_faces){
      if(face.length!==4)throw Error('解析墙回放端面不完整')
      const base=face.map(([lon,lat])=>{
        const [x,y]=scene.hadmap.ct.lonlat2xyz(lon,lat,0)
        if(!valid(x,y))throw Error('解析墙回放坐标错误')
        return [x-x0,y-y0,0]
      })
      const top=base.map(([x,y])=>[x,y,obj.height])
      function quad(a,b,c,d){vertices.push(...a,...b,...c,...a,...c,...d)}
      quad(...top)
      quad(...[...base].reverse())
      for(let i=0;i<4;i++){
        const j=(i+1)%4
        quad(base[i],base[j],top[j],top[i])
      }
    }
    const mesh=window.t100Native.createRecordedWall(),g=mesh.geometry
    if(!g?.isBufferGeometry||!g.getAttribute('position'))throw Error('解析墙缺少原生缓冲几何')
    const Attribute=g.getAttribute('position').constructor
    g.setIndex(null)
    g.clearGroups()
    g.deleteAttribute('normal')
    g.deleteAttribute('uv')
    g.setAttribute('position',new Attribute(new Float32Array(vertices),3))
    g.computeVertexNormals()
    g.computeBoundingSphere()
    mesh.userData.recordedObjectId=key
    mesh.userData.stamp=stamp
    mesh.userData.recordedWall=true
    mesh.position.set(x0,y0,0)
    mesh.updateMatrixWorld(true)
    scene.scene.add(mesh)
    state.boxes.set(key,mesh)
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
      if (obj.analytic_wall) {wallMesh(player,obj,seen);continue}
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
    ego.model.visible=state.layers?.[1]??true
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
    if(state.layers)visibility(player,...state.layers)
    else scene.renderScene()
    return Promise.all([location,models]).then(()=>{
      // Stock model loading attaches FBX children asynchronously. A paused
      // seek must paint those children even if there is no following tick.
      if(state.layers)visibility(player,...state.layers)
      else scene.renderScene()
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
      onViewport({})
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
  function mount(host,{api,close,central,setPlayerVisible,baselineId,candidateId,initialTime=0,p2=null,live=null}) {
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
    baseline.parentElement.hidden=true
    const dialog=make('dialog',null,'t100-confirm')
    dialog.id='t100-rerun-dialog'
    dialog.style.cssText='width:min(720px,85vw);max-height:78vh;overflow:auto;pointer-events:auto'
    outer.append(dialog)
    const mode=select('重跑方式','t100-rerun-mode')
    choice(mode,[['original','按原记录'],['custom','自定义']],'original')
    const plan=select('规划','t100-candidate-planning'),control=select('控制','t100-candidate-control')
    const record=select('录制','t100-rerun-record')
    choice(record,[['auto','自动录制'],['locked','录制并锁定'],['off','不录制']],'auto')
    const fields=make('fieldset'),details=make('pre'),confirm=make('button','确认重跑')
    const check=make('button','检查差异'),cancel=make('button','取消')
    confirm.id='t100-rerun-start';check.id='t100-rerun-check'
    fields.style.cssText='margin:10px 0;display:grid;gap:6px'
    details.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;max-height:25vh;overflow:auto'
    dialog.append(make('h3','闭环重跑 · 仅本次生效'),...[mode,record,plan,control].map(s=>s.parentElement),
      fields,details,check,confirm,cancel)
    cancel.onclick=()=>dialog.close()
    const rerun=make('button','闭环重跑'),exit=make('button','退出回放')
    rerun.id='t100-rerun';actions.append(rerun,exit)
    const follow=make('button','暂停查看')
    if(live){
      document.body.classList.add('t100-p2-live')
      follow.id='t100-p2-follow';actions.prepend(follow)
      actions.append(make('span','P2 实况 · 只读 · 暂停查看不影响仿真'))
      exit.textContent='退出实况'
    }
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
        time:Number(slider.value),min:Number(slider.min),max:Number(slider.max)}}))
    }
    const heading=make('div',null,'record-title'),title=make('strong')
    const previous=make('button','上一事件'),events=make('select'),next=make('button','下一事件')
    events.id='t100-marker';events.setAttribute('aria-label','跳至录制事件')
    heading.append(title,previous,events,next);host.append(heading)
    let stamps=[]
    function syncMarkers(){
      const t=Number(slider.value)
      previous.disabled=!stamps.some(v=>v<t)
      next.disabled=!stamps.some(v=>v>t)
      events.value=stamps.includes(t)?String(t):''
    }
    function setMarkers(entries){
      const labels=new Map()
      for(const {sim_ms:t,name} of entries){
        if(!Number.isFinite(t)||t<0)continue
        if(!labels.has(t))labels.set(t,[])
        labels.get(t).push(name)
      }
      stamps=[...labels.keys()].sort((a,b)=>a-b)
      events.replaceChildren(new Option(stamps.length?'跳至事件 · '+stamps.length:'无已记录事件',''))
      events.options[0].disabled=true
      for(const t of stamps)events.append(new Option(sec(t)+' '+labels.get(t).join('、'),String(t)))
      events.disabled=!stamps.length
      slider.max=String(Math.max(Number(slider.max),stamps.at(-1)||0))
      syncMarkers()
    }
    previous.onclick=()=>seek(stamps.filter(t=>t<Number(slider.value)).at(-1))
    next.onclick=()=>seek(stamps.find(t=>t>Number(slider.value)))
    events.onchange=()=>seek(Number(events.value))
    const centralPlayer=window.t100Native.player
    function visible(value){if(setPlayerVisible)setPlayerVisible(value);else if(central)central.hidden=!value}
    function playingState(value) {
      playing=value;play.textContent=value?'暂停':'播放'
      syncMarkers()
      clockPosition=Number(slider.value);clockStart=lastPlay=performance.now();notifyTransport()
    }
    function showError(e) {if(!closed)error.textContent=e?.message || String(e)}
    async function sources() {
      const data=live?{runs:[live.run],readonly:true}:await request(api,'/api/runs')
      if(closed)return
      runs=[...(data.runs||[])]
      if(p2){
        const problem=window.t100P2.checkRun(runs.find(r=>r.run_id===baselineId),p2,!!live)
        if(problem)throw Error(problem)
      }
      rerun.hidden=!!data.readonly||!!p2
      if(data.readonly&&baselineId&&!baseline.value&&!runs.some(r=>r.run_id===baselineId))
        throw Error('所选录制不在已核验的正式档案中')
      if(job?.sample && !runs.some(r=>r.run_id===job.token))runs.push(job.sample)
      choice(baseline,(data.runs||[]).map(r=>[r.run_id,runLabel(r)]),baseline.value || baselineId)
      const children=candidates()
      choice(candidate,[['','单条回放'],...children.map(r=>[r.run_id,runLabel(r)])],candidate.value || candidateId)
    }
    function showIdentity(i,r,sample) {
      const node=identity[i], shortId=r.run_id.slice(0,8)
      node.dataset.runId=r.run_id
      node.title=runLabel(r)+' · '+r.run_id+'（点击复制完整运行编号）'
      node.textContent=selected.length===2?[i?'候选':'基线',shortId,sample].filter(Boolean).join(' · '):
        ['录制',r.snapshot?.scene_name || r.snapshot?.map_name || '园区导航',
          label(r.version)+' / '+label(r.control),shortId,sample].filter(Boolean).join(' · ')
      node.onclick=async()=>{
        try{await navigator.clipboard.writeText(r.run_id);error.textContent='已复制 '+shortId+' 的完整运行编号'}
        catch{error.textContent=r.run_id}
      }
    }
    let baselineIdentity,checked,revision=0
    function invalidate(){
      revision++;checked=null;confirm.disabled=true
      details.textContent='请检查差异后确认'
    }
    function edits(){
      if(mode.value==='original')return {}
      const changes={events:{}}
      for(const [role,node] of [['planning',plan],['control',control]]){
        changes[role]={version:node.value,values:{}}
      }
      for(const input of fields.querySelectorAll('input')){
        const {event,key,role}=input.dataset
        if(input.value===input.defaultValue)continue
        if(event)changes.events[event]=JSON.parse(input.value)
        else changes[role].values[key]=JSON.parse(input.value)
      }
      return changes
    }
    function field(text,value,attrs){
      const label=make('label',text+' '),input=make('input')
      input.defaultValue=JSON.stringify(value);Object.assign(input.dataset,attrs)
      input.style.cssText='width:100%;box-sizing:border-box'
      label.append(input);fields.append(label)
    }
    async function preview(reset=false){
      invalidate()
      const generation=revision
      details.textContent='正在核对原始输入和完整性…'
      try{
        const changes=edits()
        const result=await request(api,'/api/v2/rerun/check',{baseline_id:baseline.value,changes})
        if(closed||generation!==revision)return
        if(reset){
          fields.replaceChildren()
          for(const [role,params] of Object.entries(result.parameters))
            for(const [key,v] of Object.entries(params))field(key,v,{role,key})
          for(const {event,at_ms,tune} of result.tuning)
            field('调参 '+event+' · 修改申请毫秒或参数，填 null 取消',{at_ms,tune},{event})
          if(!fields.childElementCount)fields.append(make('span','无可编辑初值或调参事件'))
        }
        details.textContent=[record.value==='off'?'不录制仅提供实时显示和必要诊断，结束后无法对照。':'新录制关联原始编号，保留原档。',
          ...result.blockers,...result.differences.map(d=>d.path+'  '+JSON.stringify(d.before)+' → '+JSON.stringify(d.after)),
          result.runnable&&!result.differences.length?'与原版本、初值和调参申请一致':''].filter(Boolean).join('\n')
        if(result.runnable){
          checked={changes,checked_digest:result.checked_digest}
          confirm.disabled=false
        }
      }catch(e){if(generation===revision)details.textContent=e.message}
    }
    function configure(){
      const custom=mode.value==='custom'
      plan.disabled=control.disabled=fields.disabled=!custom
      fields.replaceChildren()
      if(!custom){
        plan.value=selected[0]?.selected?.planning||''
        control.value=selected[0]?.selected?.control||''
      }
      preview(true)
    }
    fields.oninput=invalidate;check.onclick=()=>preview()
    mode.onchange=plan.onchange=control.onchange=configure
    record.onchange=()=>preview()
    function candidates(){
      if(p2)return []
      const a=runs.find(r=>r.run_id===baseline.value)?.campaign
      return runs.filter(r=>r.baseline_id===baseline.value||(a?.side===0&&a.kind==='original'&&
        r.campaign?.side===1&&['batch','cid','rep','kind'].every(k=>a[k]===r.campaign[k])))
    }
    function syncChoices() {
      const children=candidates()
      choice(candidate,[['','单条回放'],...children.map(r=>[r.run_id,runLabel(r)])],candidate.value)
      selected=[baseline.value,candidate.value].filter(Boolean).map(id=>runs.find(r=>r.run_id===id))
      if(selected[0] && selected[0].run_id!==baselineIdentity && plan.options.length){
        baselineIdentity=selected[0].run_id
        const base=selected[0]
        plan.value=base.selected?.planning||''
        control.value=base.selected?.control||''
      }
      title.textContent=selected.map(r=>[r.snapshot?.scene_name||'未命名录制',r.snapshot?.map_name||r.snapshot?.bundle_id,r.run_id.slice(0,8)].join(' · ')).join(' / ')
      if(p2)title.textContent='P2 · '+window.t100P2.name(p2)+' · '+baselineId
      title.title=title.textContent
      const parent=selected[0]?.baseline_id
      const orphan=parent && !runs.some(r=>r.run_id===parent)
      baselineNote.hidden=!orphan
      if(orphan)baselineNote.textContent='原基线已删除，可独立回看此录制。'
      candidate.parentElement.hidden=selected.length!==2
      for(const button of [previous,events,next])button.hidden=selected.length===2
      if(!compare)slider.max=String(Math.max(0,...selected.map(r=>r.last_ms || 0)))
      else if(!compare.origin().reason)slider.max=String(Math.max(0,...selected.map((r,i)=>r.last_ms-compare.origin().origins[i])))
      play.disabled=!selected.length || !!(pending&&!pending.keep) || !!compare?.origin().reason
      candidate.disabled=!!(pending&&!pending.keep)
      rerun.disabled=!!p2 || !selected.length || selected[0]?.status==='recording' || !!pending
      record.disabled=!!pending
      notifyTransport()
      identity[1].hidden=selected.length!==2
      selected.forEach((r,i)=>{if(identity[i].dataset.runId!==r.run_id)showIdentity(i,r)})
    }
    function teardownViews() {for(const view of views)view.dispose();views=[]}
    async function readMetrics(key) {
      metrics.replaceChildren()
      if(!selected.length)return
      const [base,child]=selected
      if(child)return
      const result=await request(api,'/api/runs/'+base.run_id)
      if(closed || key!==epoch)return
      function addStats(r,name){
        const yn=v=>v===true?'是':v===false?'否':'待判定'
        metrics.append(make('span',name+' · 到达 '+yn(r.outcome?.arrived)+' · 碰撞 '+yn(r.outcome?.collision)))
        if(r.deceleration?.status==='event'){
          const button=make('button',name+'首次减速 '+sec(r.deceleration.sim_ms))
          button.onclick=()=>seek(r.deceleration.sim_ms);metrics.append(button)
        }else metrics.append(make('span',name+'首次减速 '+(r.deceleration?.status==='none'?'未要求减速':'数据不足')))
      }
      addStats(result,'录制')
      if(!child){
        const data=await request(api,'/api/v2/runs/'+base.run_id+'?markers=1')
        if(closed||key!==epoch)return
        if(result.deceleration?.status==='event')data.markers.push({sim_ms:result.deceleration.sim_ms,name:'首次减速'})
        setMarkers(data.markers)
      }
    }
    const paired=make('section',null,'pair-review')
    outer.insertBefore(paired,metrics)
    let compare=null,latestPair=[],cameras=[],shared={scale:.4,x:0,y:0}
    function alignCameras(gesture={},index=0,reset=false){
      if(!compare||views.length!==2||!latestPair.length)return
      const mode=compare.camera.value
      const positions=latestPair.map(p=>p.native?.ego)
      const center=positions[0]||positions[1]
      if(!center)return
      if(reset||!cameras.length){
        cameras=views.map((v,i)=>({center:positions[i]||center,x:0,y:0,scale:shared.scale}))
        shared.x=shared.y=0
      }
      const moving=mode==='free'?cameras[index]:shared
      if(gesture.scale)moving.scale=Math.max(.04,Math.min(16,moving.scale*gesture.scale))
      if(mode!=='follow'){moving.x+=gesture.dx||0;moving.y+=gesture.dy||0}
      views.forEach(({player,view},i)=>{
        const scene=runtime(player),cam=scene.cameraTop
        scene.cameraFollowPlanner=false
        const s=mode==='free'?cameras[i]:shared
        const pt=mode==='free'?s.center:mode==='follow'?positions[i]||center:center
        const [x,y]=scene.hadmap.ct.lonlat2xyz(pt[0],pt[1],0)
        cam.position.set(x+s.x,y+s.y,50)
        if(scene.topSceneZoomFactor!==s.scale){scene.topSceneZoomFactor=s.scale;scene.zoomCameraTop(s.scale)}
        cam.updateMatrixWorld(true)
        const kind=compare.tracks.value
        for(const path of scene.trjMap.values())path.setVisible(!kind)
        const trail=perPlayer(player).trail
        if(trail)trail.line.visible=!kind
        scene.renderScene()
        window.t100Comparison.overlay(view,scene,latestPair,kind)
      })
    }
    function onOrigin(choice){
      ++seq;playingState(false)
      delete renders.dataset.time
      play.disabled=!!choice.reason
      if(choice.reason){
        latestPair=[]
        for(const {player,view} of views){
          wipe(player)
          view.querySelector('.pair-tracks')?.remove()
        }
        for(const id of identity){id.textContent=choice.reason;delete id.dataset.simMs}
        return
      }
      slider.min=String(-Math.max(...choice.origins))
      slider.max=String(Math.max(0,...selected.map((r,i)=>r.last_ms-choice.origins[i])))
      slider.value='0'
      notifyTransport()
      renderSeek()
    }
    async function draw() {
      if(closed || !selected.length || readyEpoch!==epoch) return
      const version=++seq,key=epoch,t=Number(slider.value),ids=selected.map(r=>r.run_id)
      if(ids.length===2&&(!compare||compare.origin().reason))return
      const times=ids.map((_,i)=>t+(compare?.origin().origins[i]||0))
      const packets=live&&playing&&live.packet.sample_ms===t?[live.packet]:
        await Promise.all(ids.map((id,i)=>times[i]<0?{status:'before_start'}:
        request(api,'/api/runs/'+id+'/frame?native=1&sim_ms='+times[i])))
      if(closed || version!==seq || key!==epoch)return
      if(p2){
        const issue=window.t100P2.checkFrame(packets[0],selected[0])
        if(issue||packets[0].sample_ms!==t){
          packets[0]={sample_ms:t,status:'missing',frame:null}
          error.textContent=issue||'实测帧与所选时刻不一致'
        }else error.textContent=''
      }
      // Both packets resolve before either scene is painted; an ended/missing side is cleared.
      const players=views.length===2?views.map(v=>v.player):[centralPlayer]
      if(players.length!==selected.length)return
      await Promise.all(players.map((player,i)=>paint(player,packets[i],selected[i])))
      if(closed || version!==seq || key!==epoch)return
      if(players.length===2){
        latestPair=packets
        compare.frame(t,packets)
        alignCameras()
      }
      for(let i=0;i<players.length;i++){
        showIdentity(i,selected[i],compare?'原始 '+sec(times[i])+' · '+(packets[i].status==='ok'?
          (packets[i].frame?.plan_valid?'规划 '+sec(packets[i].plan_ms):'规划缺失'):when(packets[i])):when(packets[i]))
        identity[i].dataset.status=packets[i].status
        identity[i].dataset.simMs=String(times[i])
      }
      if(players.length===1)window.t100Workspace.frame(packets[0],live?
        {...selected[0],p2_live:true,following:playing}:selected[0])
      at.textContent=sec(t);syncMarkers();notifyTransport()
      renders.dataset.time=String(t)
    }
    function load(reset=true) {
      compare?.dispose();compare=null;paired.replaceChildren()
      slider.min='0';latestPair=[];cameras=[]
      window.t100Analysis.close()
      window.t100Layers.close()
      const key=++epoch
      ++seq;playingState(false);if(reset)slider.value='0'
      metrics.replaceChildren()
      delete renders.dataset.time
      syncChoices()
      setMarkers([])
      if(initialTime){
        slider.max=String(Math.max(Number(slider.max),initialTime))
        slider.value=String(initialTime)
        initialTime=0
        playingState(false)
      }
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
            shared={scale:.4,x:0,y:0}
            for(let i=0;i<2;i++) {
              if(closed || key!==epoch)break
              const extra=await extraView(renders,g=>alignCameras(g,i))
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
          if(targets.length===2){
            const panel=await window.t100Comparison.mount({host:paired,request:path=>request(api,path),runs:targets,seek,
              onView:reset=>alignCameras({},0,reset),onOrigin,error:showError})
            if(closed||key!==epoch){panel.dispose();return}
            compare=panel;panel.reset()
          }else if(live){
            slider.max=String(live.packet.sample_ms);slider.value=slider.max
            playingState(true)
            await draw()
            if(!closed)timer=setTimeout(pollP2,200)
          }else await Promise.all([draw(),readMetrics(key)])
          if(!live&&targets.some(r=>r.status==='recording'))scheduleRefresh()
        }catch(e){if(key===epoch)showError(e)}
      })
      return queue
    }
    // This transport only observes committed S samples. No play, pause or
    // seek action below sends a command to the running simulation.
    async function pollP2(){
      if(closed)return
      try{
        const current=await request(api,'/api/p2/live')
        if(closed)return
        if(current.run?.run_id!==baselineId||!current.packet){
          playingState(false)
          follow.disabled=play.disabled=true
          error.textContent='本次实况已结束或中断。请在项目录制中核查完整性。'
          return
        }
        const problem=window.t100P2.checkRun(current.run,p2,true)||
          window.t100P2.checkFrame(current.packet,current.run)
        if(problem)throw Error(problem)
        if(current.packet.sample_ms<live.packet.sample_ms)throw Error('实况时钟回退')
        live=current
        selected[0]=current.run
        slider.max=String(live.packet.sample_ms)
        if(playing&&Number(slider.value)!==live.packet.sample_ms){
          slider.value=slider.max
          await renderSeek()
        }else notifyTransport()
      }catch(e){showError('实况刷新失败，保留上次显示的帧 · '+e.message)}
      if(!closed)timer=setTimeout(pollP2,200)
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
          if(!current.keep){
            const ended=['complete','interrupted','failed'].includes(live.phase)
            if(live.packet){
              await paint(centralPlayer,live.packet,live.record)
              window.t100Workspace.frame(live.packet,live.record)
              showIdentity(0,live.record,'实时 · 不录制')
              error.textContent='实时重跑 · '+sec(live.packet.sample_ms)+' · 不录制'
            }
            if(!ended){scheduleRefresh();return}
            pending=null
            await request(api,'/api/release',{token:current.token})
            job=null
            await load()
            error.textContent='重跑已结束 · 未录制，已返回原记录'
            return
          }
          if(live.record?.frame_count)current.sample=live.record
          if(['complete','interrupted','failed'].includes(live.phase)){
            pending=null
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
            if(selected.every(r=>r.status!=='recording'))await load(false)
            else if(compare)await compare.refresh(selected)
          }
        }
        if(pending || selected.some(r=>r.status==='recording'))scheduleRefresh()
      }catch(e){pending=null;showError(e);syncChoices()}
    }
    baseline.onchange=()=>{candidateId='';candidate.value='';load()}
    candidate.onchange=()=>{candidateId=candidate.value;load()}
    rerun.onclick=()=>{
      playingState(false)
      mode.value='original';record.value='auto';dialog.showModal();configure()
    }
    confirm.onclick=async()=>{
      if(pending||!checked)return
      const approved=checked
      dialog.close()
      const token=Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('')
      const next={token,base:baseline.value,keep:record.value!=='off',policy:record.value}
      pending=next;record.disabled=rerun.disabled=true;playingState(false)
      try{
        const previous=job
        if(previous)await request(api,'/api/release',{token:previous.token})
        if(closed || pending!==next)return
        job=next
        const req=await request(api,'/api/v2/prepare',{request_id:next.token,baseline_id:next.base,
          ...approved,mode:'manual',recording:next.policy})
        if(closed || pending!==next)return
        if(!next.keep){
          candidateId='';candidate.value=''
          await load()
          if(closed||pending!==next)return
          play.disabled=candidate.disabled=true
        }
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
      if(!Number.isFinite(value)||!Number.isFinite(max)||pending&&!pending.keep)return
      if(compare?.origin().reason)return
      slider.value=String(Math.max(Number(slider.min),Math.min(max,Math.round(value/step)*step)))
      playingState(false)
      if(live)follow.textContent='返回实况'
      ++seq
      renderSeek()
    }
    slider.oninput=()=>seek(Number(slider.value))
    let dragging=null
    function seekPointer(e){
      const rect=slider.getBoundingClientRect()
      if(rect.width)seek(Number(slider.min)+(e.clientX-rect.left)/rect.width*(Number(slider.max)-Number(slider.min)))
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
    follow.onclick=()=>{
      if(closed||!live||follow.disabled)return
      playingState(!playing)
      follow.textContent=playing?'暂停查看':'返回实况'
      if(playing)slider.value=slider.max
      ++seq
      renderSeek()
    }
    play.onclick=()=>{
      if(play.disabled)return
      if(live)return follow.onclick()
      if(!playing && Number(slider.value)>=Number(slider.max))slider.value=0
      playingState(!playing)
    }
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
      follow:()=>{if(!playing)follow.onclick()},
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
      if(live)document.body.classList.remove('t100-p2-live')
      shell?.classList.remove('t100-compare-layout')
      compare?.dispose();heading.remove();outer.remove()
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
      const cfg=p2?{versions:[]}:await request(api,'/api/v2/modules',{action:'list'})
      if(closed)return
      for(const [role,node] of [['planning',plan],['control',control]]){
        choice(node,[['','缺少版本'],...cfg.versions.filter(v=>v.role===role&&v.version).map(v=>[v.version,v.version])],'')
      }
      await load()
      if(!closed&&!live)tick=requestAnimationFrame(cycle)
    })().catch(e=>{if(p2)throw e;showError(e)})
    async function refresh(){
      await sources()
      if(!closed)syncChoices()
    }
    return {dispose,ready,refresh}
  }
  return {mount,prepare,paint,clear:wipe,visibility}
})()
