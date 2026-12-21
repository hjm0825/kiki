// Map extents use WGS84 so editor and player may have different local origins.
window.t100Zones=(()=>{
  'use strict'
  let request,report,model,sceneId,selected='',serial=0
  const bar=document.createElement('select')
  bar.id='t100-zone';bar.title='定位测试区 · 只改变视野'
  const stage=()=>document.querySelector('.stage')
  function scene(){
    const native=window.t100Native
    return stage()?.classList.contains('t100-player-visible')?native.player.wrapper.playerScene:
      native.editor.wrapper.simuScene
  }
  function camera(){
    const s=scene()
    if(!s?.hadmap?.loaded())throw Error('请先加载地图')
    const cam=s.cameraTop
    if(cam.isPerspectiveCamera){
      if(!s.Config().useTopCamera)s.change2TopCamera()
    }else{
      if(s.curCamera!==cam)s.change2TopCamera()
      s.cameraFollowPlanner=false
    }
    return {s,cam,box:s.renderer.domElement.getBoundingClientRect()}
  }
  function focus(id){
    const {s,cam}=camera()
    const {min,max}=s.hadmap.getBoundingBox()
    let [x,y,u,v]=[min.x,min.y,max.x,max.y]
    if(id){
      const z=model.zones.find(z=>z.id===id)
      if(!z)throw Error('测试区已删除')
      const [a,b,c,d]=z.bounds
      ;[x,y]=s.ct.lonlat2xyz(a,b,0)
      ;[u,v]=s.ct.lonlat2xyz(c,d,0)
    }
    const half=Math.max(Math.abs(u-x)/s.aspect,Math.abs(v-y),1)/2*(id?1:1.08)
    const cx=(x+u)/2,cy=(y+v)/2
    if(cam.isPerspectiveCamera){
      const h=half/Math.tan(cam.fov*Math.PI/360)
      s.editorControls.target.set(cx,cy,min.z)
      cam.position.set(cx,cy-1e-10,min.z+h)
      s.editorControls.update()
      s.onTopCameraChange(true)
    }else{
      window.t100Layers.free()
      cam.position.x=cx;cam.position.y=cy
      s.topSceneZoomFactor=half/s.topSceneRange
      s.zoomCameraTop(s.topSceneZoomFactor)
    }
    cam.updateMatrixWorld(true);s.renderScene()
    if(!cam.isPerspectiveCamera)window.t100Layers.redraw()
    selected=bar.value=id
  }
  function extent(rect){
    const {s,cam,box}=camera()
    const half=cam.isPerspectiveCamera?Math.tan(cam.fov*Math.PI/360)*
      cam.position.distanceTo(s.editorControls.target):cam.top
    const point=(x,y)=>s.ct.xyz2lonlat(cam.position.x+(2*x/box.width-1)*half*s.aspect,
      cam.position.y+(1-2*y/box.height)*half,0).slice(0,2)
    const [l,t,r,b]=rect||[0,0,box.width,box.height]
    return [...point(l,b),...point(r,t)]
  }
  function draw(){
    const {box}=camera()
    const cover=document.createElement('div'),rubber=document.createElement('div')
    cover.id='t100-zone-box'
    cover.style.cssText='position:fixed;z-index:99999;cursor:crosshair;background:#072c4444;'+
      'left:'+box.x+'px;top:'+box.y+'px;width:'+box.width+'px;height:'+box.height+'px'
    cover.append('拖动框选 · Esc 取消',rubber)
    document.body.append(cover)
    return new Promise((resolve,reject)=>{
      let anchor
      const cancel=e=>{if(e.key==='Escape'){e.stopImmediatePropagation();finish()}}
      function finish(rect){
        window.removeEventListener('keydown',cancel,true);cover.remove()
        try{resolve(rect?extent(rect):null)}catch(e){reject(e)}
      }
      window.addEventListener('keydown',cancel,true)
      const local=e=>[Math.min(box.width,Math.max(0,e.clientX-box.left)),
                      Math.min(box.height,Math.max(0,e.clientY-box.top))]
      const range=e=>{
        const [x,y]=local(e),[a,b]=anchor
        return [Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)]
      }
      cover.onpointerdown=e=>{anchor=local(e);cover.setPointerCapture(e.pointerId)}
      cover.onpointermove=e=>{
        if(!anchor)return
        const [x,y,u,v]=range(e)
        rubber.style.cssText='position:absolute;pointer-events:none;border:1px solid #4dd6ed;background:#00bcd438;'+
          'left:'+x+'px;top:'+y+'px;width:'+(u-x)+'px;height:'+(v-y)+'px'
      }
      cover.onpointercancel=()=>finish()
      cover.onpointerup=e=>{
        if(!anchor)return
        const rect=range(e)
        finish(rect[2]-rect[0]>3&&rect[3]-rect[1]>3?rect:null)
      }
    })
  }
  function choices(control,first='全景',skip=null){
    control.replaceChildren(new Option(first,''),...model.zones.filter(z=>z.id!==skip).map(z=>new Option(z.name,z.id)))
  }
  const api=(i,data)=>request('/api/v2/maps',{action:'zones',scene_id:i,...data})
  function update(data){
    model=data
    choices(bar)
    if(!model.zones.some(z=>z.id===selected))selected=''
    bar.add(new Option('新建测试区…','+'))
    bar.add(new Option('管理测试区…','*'))
    bar.add(new Option('所属测试区…','@'))
    bar.value=selected
    bar.dataset.scene=sceneId
    bar.dataset.assigned=model.assigned
  }
  async function load(i,reset=true){
    const n=++serial
    const data=await api(i,{})
    if(n!==serial)return
    sceneId=i;bar.hidden=false
    update(data)
    if(reset)focus(data.assigned)
  }
  async function manage(mode){
    await load(sceneId,false)
    const original=sceneId
    const panel=document.createElement('dialog')
    panel.id='t100-zone-panel'
    panel.innerHTML=`<header>测试区<button id="cancel">关闭</button></header>
      <label>场景所属测试区<select id="assigned"></select></label>
      <button id="assign">保存归属</button>
      <hr><label>管理范围<select id="item"></select></label>
      <label>名称<input maxlength="48" id="name"></label>
      <div><button id="here">当前视野</button> <button id="draw">地图框选</button></div>
      <small id="range"></small>
      <div><button id="save">保存范围与名称</button> <button id="up">上移</button> <button id="down">下移</button></div>
      <fieldset><legend></legend><select id="transfer"></select> <button id="drop">删除并转移</button></fieldset>
      <output role="status"></output>`
    const $=id=>panel.querySelector('#'+id)
    const msg=panel.querySelector('output')
    document.body.append(panel)
    panel.onclose=()=>panel.remove()
    panel.onkeydown=e=>e.stopPropagation()
    $('cancel').onclick=()=>panel.close()
    let area
    const show=b=>{area=b;$('range').textContent=b?.map(x=>x.toFixed(6)).join('  ')||'请选择范围'}
    function change(){
      const k=$('item').selectedIndex-1,z=model.zones[k]
      $('name').value=z?.name||''
      $('up').disabled=k<=0;$('down').disabled=k<0||k>=model.zones.length-1
      panel.querySelector('fieldset').hidden=!z
      choices($('transfer'),'全景',z?.id)
      if(z?.count)$('transfer').selectedIndex=-1
      panel.querySelector('legend').textContent='关联 '+(z?.count||0)+' 个场景 · 选择转移目标'
      $('drop').textContent=z?.count?'删除并转移':'删除测试区'
      show(z?.bounds)
    }
    function refresh(key){
      choices($('assigned'));$('assigned').value=model.assigned
      choices($('item'),'＋ 新建测试区');$('item').value=key
      change()
    }
    $('item').onchange=change
    refresh(mode==='+'?'':selected||model.zones[0]?.id||'')
    $('here').onclick=()=>{try{show(extent())}catch(e){msg.textContent=e.message}}
    $('draw').onclick=async()=>{
      panel.style.visibility='hidden'; panel.style.pointerEvents='none'
      try{
        const value=await draw()
        if(value)show(value)
      }catch(e){msg.textContent=e.message}
      finally{panel.style.visibility='';panel.style.pointerEvents=''}
    }
    for(const button of ['assign','save','up','down','drop'])$(button).onclick=async()=>{
      if(panel.hasAttribute('aria-busy'))return
      panel.setAttribute('aria-busy','true')
      try{
        const index=$('item').selectedIndex-1,z=model.zones[index]
        const op={save:z?'edit':'create',assign:'assign',up:'move',down:'move',drop:'delete'}[button]
        const id=op==='assign'?$('assigned').value:z?.id
        if(op==='delete'&&$('transfer').selectedIndex<0)throw Error('请选择转移目标')
        if(['create','edit'].includes(op)&&!area)throw Error('请先选择范围')
        if(original!==sceneId)throw Error('场景已切换，请重开管理面板')
        const {scope,revision}=model
        const data=await api(original,{scope,revision,op,id,index:index+(button==='up'?-1:1),
          transfer:$('transfer').value,count:z?.count,name:$('name').value,bounds:area})
        update(data)
        refresh(op==='create'?data.zones.at(-1).id:op==='delete'?'':id)
        msg.textContent='已保存'
      }catch(e){msg.textContent=e.message}
      finally{panel.removeAttribute('aria-busy')}
    }
    // Nonmodal so the rectangle can receive pointer events outside the panel.
    panel.show()
  }
  bar.onchange=async()=>{
    const id=bar.value
    bar.value=selected
    try{if(['+','*','@'].includes(id))await manage(id);else focus(id)}
    catch(e){report(e.message,true)}
  }
  return {
    mount(strip,send,error){
      request=send;report=error
      if(!strip.contains(bar)){bar.hidden=!model;strip.append(bar)}
    },
    open:i=>load(Number(i)).catch(e=>report(e.message,true)),
    current:scope=>model?.scope===scope?selected:'',
    async inherit(i){
      if(!selected||!model)return
      const data=await api(i,{})
      if(data.scope===model.scope&&data.zones.some(z=>z.id===selected))
        await api(i,{op:'assign',scope:data.scope,revision:data.revision,id:selected})
    }
  }
})()
