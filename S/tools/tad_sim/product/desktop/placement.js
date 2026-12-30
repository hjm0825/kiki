'use strict'

// Native S geometry is used for the preview only. The simulation is authoritative
// for the ego pose, object overlap and effective frame of an actual insertion.
window.t100ProductPlacement=(()=>{
  function preview(ctx,p){
    const {local,inverse,distance}=window.t100Intervention.geometry
    const {f,geometry}=ctx
    const c=geometry?.boundingBoxCenter,b=geometry?.dimensions
    if(![c?.x,c?.y,b?.length,b?.width,f.x,f.y,f.yaw].every(Number.isFinite)){
      throw Error('主车几何或位姿缺证，无法确定边界')
    }
    if(![p.yaw,p.length,p.width].every(Number.isFinite)||Math.abs(p.yaw)>Math.PI||
       Math.min(p.length,p.width)<=0||Math.max(p.length,p.width)>30)throw Error('请核对长、宽和航向')
    const origin=local(f,c.x,c.y), vehicle={...b,x:origin[0],y:origin[1],yaw:f.yaw}
    const front=b.length/2+c.x, rear=b.length/2-c.x
    const absolute=p.reference==null, angle=absolute?p.yaw-f.yaw:p.yaw
    const half=(Math.abs(Math.cos(angle))*p.length+Math.abs(Math.sin(angle))*p.width)/2
    const offset=p.longitudinal>=0?front+half:-rear-half
    const center=absolute?[p.x,p.y]:local(f,
      p.longitudinal+(p.reference==='boundary'?offset:0),p.lateral)
    if(!center.every(Number.isFinite))throw Error('缺少放置位置')
    const object={...p,x:center[0],y:center[1],yaw:f.yaw+angle}
    const [along,cross]=inverse(f,...center)
    const gap=Math.abs(along)-(along>=0?front:rear)-half
    const clearance=distance(vehicle,object)
    const obstacles=f.objects
    const known=Array.isArray(obstacles)&&obstacles.every(o=>
      [o.x,o.y,o.yaw,o.length,o.width].every(Number.isFinite)&&o.length>0&&o.width>0)
    const overlap=clearance<=0?true:known?obstacles.some(o=>distance(o,object)<=0):null
    return {object,along,cross,gap,clearance,overlap}
  }
  function project(ctx){
    const {local,inverse}=window.t100Intervention.geometry
    const scene=window.t100Native.player.wrapper.playerScene,cam=scene.cameraTop
    if(cam!==scene.curCamera||!ctx.native?.ego)throw Error('地图视口或主车位置不可用')
    const [lon,lat,yaw]=ctx.native.ego
    const [x,y]=scene.hadmap.ct.lonlat2xyz(lon,lat,0)
    const f=ctx.f,origin={x,y,yaw:yaw-f.yaw}
    const rect=document.querySelector('.stage .player').getBoundingClientRect()
    return {
      rect,
      world:(px,py)=>{
        const q=cam.position.clone().set((px-rect.left)*2/rect.width-1,1-(py-rect.top)*2/rect.height,0).unproject(cam)
        const [u,v]=inverse(origin,q.x,q.y)
        return [f.x+u,f.y+v]
      },
      screen:([a,b])=>{
        const pt=cam.position.clone().set(...local(origin,a-f.x,b-f.y),0).project(cam)
        return [rect.width*(1+pt.x)/2,rect.height*(1-pt.y)/2]
      }
    }
  }
  function describe(view){
    const status=view.overlap===true?'重叠':view.overlap===false?'预览未重叠':'缺少对象几何'
    return status+' · 纵向间距 '+view.gap.toFixed(3)+' m · 最小净距 '+view.clearance.toFixed(3)+
      ' m · 障碍中心纵向 '+view.along.toFixed(3)+' m'
  }
  function placement(tools,box,host,ctx){
    const {create,ui,field,select,button,authorize}=tools
    const group=create(host,'div',null,'p2-fields')
    const ref=select(group,'位置基准',[['boundary','车体边界间距'],['origin','定位参考点'],['map','地图坐标']],'ref')
    const fields=['x','y','yaw','width','length','height'].map((id,i)=>field(group,
      ['纵向间距 (m)','左向偏移 (m)','相对航向 (rad)','宽度 (m)','长度 (m)','高度 (m)'][i],'number',id,i===2?0:null))
    const [x,y,yaw,width,length,height]=fields
    const readout=create(host,'output')
    const read=()=>{
      const data={yaw:yaw.valueAsNumber,width:width.valueAsNumber,length:length.valueAsNumber}
      return ref.value==='map'?{...data,x:x.valueAsNumber,y:y.valueAsNumber}:
        {...data,reference:ref.value,longitudinal:x.valueAsNumber,lateral:y.valueAsNumber,height:height.valueAsNumber}
    }
    const relative=authorize(box,'place_relative',ctx,()=>read())
    const absolute=authorize(box,'place',ctx,()=>read())
    relative.textContent='立即相对放置'
    absolute.textContent='按坐标放置'
    const direct=button(host,'地图直接放置',begin)
    function update(){
      const map=ref.value==='map'
      relative.hidden=map;absolute.hidden=!map;height.disabled=map
      x.parentElement.firstChild.textContent=map?'地图 X (m)':ref.value==='boundary'?'纵向间距 (m)':'纵向坐标 (m)'
      y.parentElement.firstChild.textContent=map?'地图 Y (m)':'左向偏移 (m)'
      yaw.parentElement.firstChild.textContent=map?'地图航向 (rad)':'相对航向 (rad)'
      const current=ui.context
      if(!current||current.run!==ctx.run||current.t!==ctx.t&&!ctx.live){
        readout.textContent='查看时刻已改变，请重新打开';return
      }
      try{readout.textContent=describe(preview(current,read()))+' · 依据 '+tools.M.time(current.t)}
      catch(error){readout.textContent=error.message}
    }
    host.append(relative,absolute)
    group.oninput=update
    ref.onchange=()=>{x.value=y.value='';update()}
    update()
    function begin(){
      if(![width,length].every(n=>n.valueAsNumber>0&&n.valueAsNumber<=30)){
        readout.textContent='请先填写长宽';return
      }
      ref.value='map'
      const directMode=!tools.M.canUse('place',ui.context,ui.actions)
      const overlay=create(document.body,'canvas')
      overlay.id='product-placement-preview'
      direct.disabled=true
      const events=new AbortController()
      const cancel=()=>{
        events.abort()
        overlay.remove()
        direct.disabled=false
        box.message.textContent='已退出地图放置'
      }
      box.root.addEventListener('close',cancel,{signal:events.signal})
      window.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancel()}},
        {signal:events.signal,capture:true})
      let pointer
      const paint=()=>{
        const current=ui.context
        if(!current||current.run!==ctx.run){cancel();return}
        const view=project(current),r=view.rect
        Object.assign(overlay.style,{left:r.left+'px',top:r.top+'px'})
        overlay.width=r.width;overlay.height=r.height
        if(!pointer)return
        const [u,v]=view.world(...pointer)
        x.value=u;y.value=v
        const result=preview(current,read())
        const points=window.t100Intervention.geometry.corners(result.object).map(view.screen)
        const g=overlay.getContext('2d')
        g.strokeStyle=result.overlap===null?'#ffca68':result.overlap?'#ff6c70':'#45ecc2'
        g.fillStyle=g.strokeStyle+'42';g.lineWidth=2;g.beginPath()
        for(let i=0;i<points.length;i++)g[i?'lineTo':'moveTo'](...points[i])
        g.closePath();g.fill();g.stroke()
        update()
      }
      function draw(e){
        if(e)pointer=[e.clientX,e.clientY]
        try{paint()}catch(error){cancel();readout.textContent=error.message}
      }
      box.message.textContent=directMode?'滚轮旋转 · 左键提交 · Esc 取消':'仅预览 · 左键记入坐标 · Esc 取消'
      overlay.onpointermove=draw
      overlay.onwheel=e=>{
        e.preventDefault()
        const a=(yaw.valueAsNumber||0)+Math.sign(e.deltaY)*Math.PI/36
        yaw.value=Math.atan2(Math.sin(a),Math.cos(a))
        draw(e)
      }
      overlay.onclick=e=>{
        draw(e)
        if(!overlay.isConnected)return
        cancel()
        if(directMode&&!absolute.disabled)absolute.click()
        else box.message.textContent='只读预览 · 未下发操作'
      }
      draw()
    }
  }
  return {preview,placement,project}
})()
