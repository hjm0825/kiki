'use strict'

// The drawing never feeds a detection. Only the SDK may create an entity.
window.t100ProductPedestrian=({M,ui,create,field,select,authorize},box,initial)=>{
  const root=create(box.main,'details')
  root.id='p2-crossing'
  const summary=create(root,'summary','横穿行人')
  const note=create(root,'p',null,'p2-help')
  const group=create(root,'div',null,'p2-fields')
  const ref=select(group,'纵向基准',[['boundary','车体边界间距'],['axle','定位参考点']],'walk_ref')
  const values=[
    ['longitudinal','纵向 (m)',6],['lateral','左向 (m)',-2],['travel','横穿 (m)',4],['speed','速度 (m/s)',1]
  ].map(([name,title,value])=>field(group,title,'number','walk_'+name,value))
  const preview=create(root,'p',null,'p2-help')
  const status=create(root,'p')
  function intent(){
    const [longitudinal,lateral,travel,speed]=values.map(x=>x.valueAsNumber)
    return {reference:ref.value,longitudinal,lateral,travel,speed}
  }
  function legal(data){
    return [data.longitudinal,data.lateral,data.travel,data.speed].every(v=>Number.isFinite(v)&&Math.abs(v)<1e9)&&
      data.travel!==0&&data.speed>0
  }
  const keep=authorize(box,'preview_pedestrian',initial,()=>{
    const data=intent()
    if(legal(data))return data
    box.message.textContent='请核对位置、非零横穿距离和正速度'
    return null
  })
  const undo=authorize(box,'undo_pedestrian',initial,()=>{
    const id=ui.context?.product.freeze?.draft?.preview_id
    return id?{preview_id:id}:null
  })
  root.append(keep,undo)
  const overlay=create(document.body,'canvas')
  overlay.style.cssText='position:fixed;z-index:10090;pointer-events:none'
  overlay.hidden=true
  let animation
  function clear(){
    cancelAnimationFrame(animation)
    overlay.hidden=true
  }
  box.root.addEventListener('close',()=>{clear();overlay.remove()},{once:true})
  function project(data){
    if(!root.open||!box.root.open||ui.context?.run!==initial.run||!ui.context?.following||
        ui.context?.product.freeze?.frozen!==true){clear();return}
    try{
      const {screen,rect}=window.t100ProductPlacement.project(ui.context)
      const [x,y]=screen([data.x,data.y]),[a,b]=screen(data.end)
      if(![x,y,a,b].every(Number.isFinite))throw Error('coordinates')
      const w=Math.round(rect.width),h=Math.round(rect.height)
      if(overlay.width!==w)overlay.width=w
      if(overlay.height!==h)overlay.height=h
      overlay.style.left=rect.left+'px';overlay.style.top=rect.top+'px';overlay.hidden=false
      const g=overlay.getContext('2d')
      g.clearRect(0,0,w,h)
      g.strokeStyle=g.fillStyle=data.overlap?'#ff7569':'#72ebc6'
      g.lineWidth=2;g.setLineDash([6,4])
      g.beginPath();g.moveTo(x,y);g.lineTo(a,b);g.stroke()
      g.beginPath();g.arc(x,y,5,0,2*Math.PI);g.fill()
      g.fillRect(a-3,b-3,6,6)
      g.font='bold 13px sans-serif';g.fillText('行人预览',x+9,y-5)
      animation=requestAnimationFrame(()=>project(data))
    }catch{clear()}
  }
  function render(ctx){
    clear()
    const world=ctx.product.freeze
    const draft=world?.draft
    const allowed=ctx.live&&!ctx.ended&&ctx.following&&world?.can_edit===true&&world.frozen===true
    summary.textContent='横穿行人 · '+(draft?'预览待应用':allowed?'可预览':'冻结后编辑')
    note.textContent='行人 0.6 × 0.6 × 1.7 m。横穿距离向左为正。首次步进或恢复时按实际车姿检查并投放。'
    for(const control of [ref,...values])control.disabled=!allowed||!!draft
    const actor=ctx.product.pedestrian
    const event=actor?.last
    status.dataset.status=event?.status||''
    status.dataset.object=event?.object_id??''
    status.dataset.first=event?.first_sensor_ms??''
    status.dataset.input=event?.first_input_ms??''
    status.dataset.effective=event?.effective_ms??''
    status.textContent=!event?'暂无实际投放回执':event.status==='rejected'?
      '投放被拒 · '+event.error+' · '+M.time(event.dispatch_ms):
      '行人 '+event.object_id+' · 生效 '+M.time(event.effective_ms)+' · 首次感知 '+
      (M.tick(event.first_sensor_ms)?M.time(event.first_sensor_ms):'待回读')+
      ' · 规划输入 '+(M.tick(event.first_input_ms)?M.time(event.first_input_ms):'待回读')
    preview.dataset.preview=draft?.preview_id||''
    if(!allowed){
      preview.textContent=world?.can_edit===false?'本场景未开放行人编辑':'须返回实时并取得全场冻结回执'
      return
    }
    const data=draft?.payload||intent()
    if(!legal(data)){preview.textContent='请输入有效位置、非零横穿距离和正速度';return}
    try{
      const pose=window.t100ProductPlacement.preview(ctx,{...data,width:.6,length:.6,yaw:Math.sign(data.travel)*Math.PI/2})
      const {x,y}=pose.object
      const view=draft||{x,y,end:[x-Math.sin(ctx.f.yaw)*data.travel,y+Math.cos(ctx.f.yaw)*data.travel],
                         overlap:pose.overlap,clearance_m:pose.clearance}
      preview.textContent=(draft?'已保留，未生效':'当前输入，未保留')+' · '+
        (view.overlap===true?'落点重叠':view.overlap===false?'预览无重叠':'重叠缺证')+
        ' · 车体净距 '+M.measure(view.clearance_m,'m')
      if(root.open&&draft)project(view)
    }catch(e){preview.textContent=e.message}
  }
  group.oninput=root.ontoggle=()=>{if(ui.context?.run===initial.run)render(ui.context)}
  return render
}
