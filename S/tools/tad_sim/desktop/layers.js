'use strict'

// Display only. World coordinates come from the native map, sensor geometry from S.tx CDR.
window.t100Layers=(()=>{
  const main={base:'基础环境',world:'世界真值',markers:'导航点位',gp:'GP 全局规划路线',lp:'LP 当前局部规划轨迹',
    path:'实际行驶轨迹',debug:'调试',business:'业务',events:'事件',safety:'防护'}
  const mini={grid:'感知输入栅格',sparse:'算法内部障碍物地图',objects:'感知障碍物',cloud:'点云',
    prediction:'预测轨迹',gp:main.gp,lp:main.lp,path:main.path}
  const colors={gp:'#bd86ff',lp:'#38edc1',path:'#469aff',prediction:'#f6d66e'}
  const player=()=>window.t100Native.player
  const scene=()=>player().wrapper.playerScene
  const sec=t=>Number.isFinite(t)?(t/1000).toFixed(2)+' s':'缺失'
  let cameraMode,followScale,selection,decision
  function free(){
    if(!host)return
    if(cameraMode==='follow')followScale=scene().topSceneZoomFactor
    cameraMode='free'
    host.dataset.camera=cameraMode
  }
  function positionCamera(){
    const n=latest.packet.native,s=scene(),cam=s.cameraTop
    host.dataset.camera=cameraMode
    if(cameraMode==='free'||!n?.ego||!host.clientHeight)return
    if(s.curCamera!==cam)s.change2TopCamera()
    s.cameraFollowPlanner=false
    const xyz=pt=>s.hadmap.ct.lonlat2xyz(pt[0],pt[1],0)
    let [x,y]=xyz(n.ego),zoom=s.topSceneZoomFactor
    if(cameraMode==='route'){
      let x0=x,x1=x,y0=y,y1=y
      for(const pt of [...n.markers||[],...n.gp||[]]){
        const [u,v]=xyz(pt)
        x0=Math.min(x0,u);x1=Math.max(x1,u);y0=Math.min(y0,v);y1=Math.max(y1,v)
      }
      const w=host.clientWidth,h=host.clientHeight
      const right=decision.panel.offsetLeft-18,top=decision.panel.offsetTop+12
      const bottom=h-53,left=inset.offsetLeft+inset.offsetWidth+15
      // Use the larger of the clear strip above the inset and the clear central corridor.
      const fit=([a,b,c,d])=>Math.max((x1-x0)/Math.max(1,c-a),(y1-y0)/Math.max(1,d-b),6.4/h)
      const choices=[[22,top,right,inset.offsetTop-15],[left,top,right,bottom]]
      const [a,b,c,d]=choices.sort((p,q)=>fit(p)-fit(q))[0]
      const m=fit([a,b,c,d])*1.12
      x=(x0+x1+(w-a-c)*m)/2;y=(y0+y1-(h-b-d)*m)/2
      zoom=m*h/(2*s.topSceneRange)
    }else if(followScale!=null){
      zoom=followScale;followScale=null
    }
    cam.position.x=x;cam.position.y=y
    if(s.topSceneZoomFactor!==zoom){s.topSceneZoomFactor=zoom;s.zoomCameraTop(zoom)}
    cam.updateMatrixWorld(true);s.renderScene()
  }
  function setMode(mode){
    if(cameraMode==='follow')followScale=scene().topSceneZoomFactor
    cameraMode=mode;selection=null
    redraw()
  }
  function highlight(item){
    selection=item
    const f=latest.packet.frame,n=latest.packet.native
    if(!f||!n.ego)return
    const s=scene(),[x,y]=s.hadmap.ct.lonlat2xyz(n.ego[0],n.ego[1],0),a=n.ego[2]-f.yaw
    const [u,v]=item.points[0]
    free()
    s.cameraTop.position.x=x+(u-f.x)*Math.cos(a)-(v-f.y)*Math.sin(a)
    s.cameraTop.position.y=y+(u-f.x)*Math.sin(a)+(v-f.y)*Math.cos(a)
    s.cameraTop.updateMatrixWorld(true);s.renderScene()
    redraw()
  }
  let host,inset,world,pane,prefs,prefsKey,latest,watch,zoom=1,forward=true
  const node=(tag,parent,text)=>{
    const el=document.createElement(tag)
    if(text)el.textContent=text
    parent.append(el)
    return el
  }
  function menu(parent,group,labels){
    const list=node('details',parent),title=group==='main'?'主图图层':'图层'
    node('summary',list,title)
    const entries=node('div',list),controls={}
    list.ontoggle=()=>{
      if(list.open)for(const d of host.querySelectorAll('.world-tools details,#t100-inset details'))if(d!==list)d.open=false
    }
    for(const [k,name] of Object.entries(labels)){
      const label=node('label',entries),check=node('input',label)
      check.type='checkbox';check.dataset.layer=group+'-'+k
      check.checked=prefs[group][k]??!['debug','business','events','safety','sparse','cloud','prediction'].includes(k)
      if(host.dataset.p2&&group==='mini'&&['grid','sparse','cloud','prediction'].includes(k)){
        check.checked=false;check.disabled=true
      }
      check.onchange=()=>{
        prefs[group][k]=check.checked
        try{localStorage.setItem(prefsKey,JSON.stringify(prefs))}catch{}
        redraw()
      }
      node('span',label,name)
      controls[k]=[check,node('small',label)]
    }
    return {on:k=>controls[k][0].checked,note:(k,text)=>{controls[k][1].textContent=text}}
  }
  function mount(p2){
    prefs={main:{},mini:{}}
    prefsKey=p2?'t100.layers.p2.v1':'t100.layers.v1'
    try{
      const saved=JSON.parse(localStorage.getItem(prefsKey))
      if(saved?.main&&saved.mini)prefs=saved
    }catch{}
    const stage=document.querySelector('.stage')
    host=node('section',stage);host.id='t100-layers'
    if(p2)host.dataset.p2='true'
    const canvas=node('canvas',host),tools=node('div',host)
    tools.className='world-tools'
    world={canvas,...menu(tools,'main',main),info:node('output',tools)}
    cameraMode='follow';followScale=.25;selection=null
    const views=node('nav',host);views.id='t100-views'
    for(const [key,label] of [['follow','返回主车'],['free','自由视角'],['route','全局路线']]){
      const btn=node('button',views,label)
      btn.dataset.mode=key
      btn.onclick=()=>setMode(key)
    }
    decision=p2?window.t100P2.decision(host):window.t100Decision.mount(host,highlight)
    inset=node('section',host);inset.id='t100-inset'
    const header=node('header',inset)
    const tag=node('strong',header,'主车感知')
    const heading=node('button',header,'车头朝上')
    heading.title='切换车头朝上 / 与主图同向'
    heading.onclick=()=>{forward=!forward;heading.textContent=forward?'车头朝上':'与主图同向';redraw()}
    forward=true;zoom=1
    const controls=menu(header,'mini',mini)
    const fold=node('button',header,'收起')
    fold.onclick=()=>{
      const hidden=inset.classList.toggle('folded')
      fold.textContent=hidden?'展开':'收起'
      heading.hidden=header.querySelector('details').hidden=hidden
      if(!hidden)redraw()
    }
    pane={...controls,tag,canvas:node('canvas',inset),info:node('output',inset)}
    pane.canvas.ondblclick=()=>{inset.classList.toggle('large');redraw()}
    pane.canvas.addEventListener('wheel',e=>{
      e.stopPropagation();e.preventDefault()
      zoom=Math.max(.25,Math.min(16,zoom*Math.exp(-e.deltaY/420)));redraw()
    },{passive:false})
    const size=node('i',inset)
    size.title='拖动调整大小 · 双击画布放大或还原'
    size.onpointerdown=e=>{
      if(inset.classList.contains('large'))return
      const w=inset.offsetWidth,h=inset.offsetHeight
      size.setPointerCapture(e.pointerId)
      size.onpointermove=p=>{
        inset.style.width=Math.max(260,Math.min(host.clientWidth-28,w+p.clientX-e.clientX))+'px'
        inset.style.height=Math.max(176,Math.min(host.clientHeight-50,h+e.clientY-p.clientY))+'px'
      }
      size.onlostpointercapture=()=>size.onpointermove=null
    }
    watch=new ResizeObserver(redraw);watch.observe(host);watch.observe(pane.canvas)
  }
  function reset(canvas){
    canvas.width=canvas.clientWidth;canvas.height=canvas.clientHeight
    return canvas.getContext('2d')
  }
  function line(ctx,pts,color,width,dashes=[],closed=false){
    if(!pts?.length)return
    ctx.save();ctx.strokeStyle=color;ctx.lineWidth=width;ctx.setLineDash(dashes)
    ctx.beginPath();ctx.moveTo(...pts[0])
    for(let i=1;i<pts.length;i++)ctx.lineTo(...pts[i])
    if(closed){ctx.closePath();ctx.fillStyle=color+'24';ctx.fill()}
    ctx.stroke();ctx.restore()
  }
  function tracks(ctx,view,scale,gp,lp,path){
    if(view.on('gp'))line(ctx,gp,colors.gp,3.6/scale,[8/scale,5/scale])
    if(view.on('lp'))line(ctx,lp,colors.lp,2.4/scale)
    if(view.on('path'))line(ctx,path,colors.path,2/scale)
  }
  function at(ctx,o){
    ctx.translate(o.x,o.y);ctx.rotate(o.yaw)
  }
  function raster(ctx,grid,stale,scale){
    const {width:w,height:h,resolution:r,spans}=grid
    const texture=document.createElement('canvas');texture.width=w;texture.height=h
    const brush=texture.getContext('2d'),pixels=brush.createImageData(w,h)
    const ink=new Uint32Array(pixels.data.buffer)
    ink.fill(stale?0xff333333:0xff3c2c20)
    for(const [start,end,value] of spans){
      if(value===100)ink.fill(stale?0xffbbbbbb:0xff348bff,start,end)
      else for(let i=start;i<end;i++)
        ink[i]=(i%w+Math.floor(i/w))%16<5?0xff898989:0xff505050
    }
    brush.putImageData(pixels,0,0)
    ctx.save();ctx.translate(...grid.origin.slice(0,2));ctx.rotate(grid.origin[2])
    ctx.imageSmoothingEnabled=false;ctx.drawImage(texture,0,0,w*r,h*r)
    ctx.strokeStyle=stale?'#aaa':'#61889d';ctx.lineWidth=1/scale;ctx.strokeRect(0,0,w*r,h*r);ctx.restore()
  }
  function drawInset(p,f,d,ok){
    const {canvas,on,info}=pane,ctx=reset(canvas),w=canvas.width,h=canvas.height
    const stale=d.expired,s=d.sparse,invalid={interrupted:'断流',expired:'过期',pending:'等待交付'}
    const missing=invalid[d.state]||'缺失',issues=[]
    for(const [k,label] of Object.entries(mini)){
      const sensor=['grid','objects','cloud','prediction'].includes(k)
      let detail,problem
      if(f?.p2&&['sparse','cloud','grid','prediction'].includes(k)&&!d[k]){
        detail='P2 MVP 未接入该图层';problem='未接入'
      }else if(f?.p2&&k==='objects'){
        problem=!d.objects?missing:stale?'过期':''
        detail=d.objects?'感知输入 · '+d.objects.length+' 项 · 采样 '+sec(d.sample)+' / 截止 '+sec(d.expires):
          '本帧无可核验的感知输入'
      }else if(sensor){
        const data=k==='prediction'?d.objects:d[k]
        problem=!data?missing:stale?'过期':''
        detail=data?'S 发出 · 采样 '+sec(d.sample)+' / 交付 '+sec(d.delivered)+
          (k==='grid'?' · 橙色占用，斜纹未知，深色空闲':' · '+data.length+' 项'):'S 发出'
      }else if(k==='sparse'){
        problem=!s?'缺失':s.error?'无效':s.expired?'过期':''
        detail='move_base → LD '+sec(s?.sample)+' · S 旁路 '+sec(s?.observed)+
          ' · 时效按旁路时刻复算，LD 收取未核实 · 仅占用，未知与空闲未区分 · LP 未输出，不支持'
        if(s?.error)detail+=' · '+s.error
      }else{
        detail=trackNote(k,p,f,d,ok)
        problem=detail.includes('缺失')?'缺失':detail.includes('过期')?'过期':''
      }
      pane.note(k,[sensor||k==='sparse'?problem:'',detail].filter(Boolean).join(' · '))
      if(problem&&on(k)&&!(f?.p2&&k==='objects'))issues.push(label+' '+problem)
    }
    pane.tag.textContent='主车感知 '+sec(p.sample_ms)
    const sensor=f?.p2?(d.objects?'感知输入 '+sec(d.sample)+' · '+d.objects.length+' 项'+(stale?' · 已过期':''):
      '感知输入缺失'):(d.sample!=null?'S 发出 '+sec(d.sample):'感知 '+missing)
    info.textContent=[sensor,on('sparse')&&!f?.p2?'LD 输入 '+sec(s?.sample)+' · LP 未输出':'',
      ...issues].filter(Boolean).join(' ｜ ')
    info.title=info.textContent
    if(!f||!w||!h){host.dataset.highlight='';return}
    const scale=zoom*Math.min(w,h)/36
    const angle=forward?Math.PI/2-f.yaw:p.native.ego[2]-f.yaw
    ctx.translate(w/2,h/2);ctx.scale(scale,-scale);ctx.rotate(angle);ctx.translate(-f.x,-f.y)
    canvas.dataset.heading=forward?'front':'map'
    canvas.dataset.zoom=String(zoom)
    canvas.dataset.transform=JSON.stringify(Array.from(ctx.getTransform().toFloat64Array()))
    if(on('grid')&&d.grid){
      ctx.save();at(ctx,d.pose);raster(ctx,d.grid,stale,scale);ctx.restore()
    }
    if(on('sparse')&&s?.cells){
      const r=s.resolution
      ctx.save();ctx.translate(s.origin[0],s.origin[1]);ctx.rotate(s.origin[2])
      ctx.strokeStyle=s.expired?'#bbb':'#ffbc6f';ctx.lineWidth=1/scale;ctx.setLineDash([3/scale,3/scale])
      ctx.strokeRect(0,0,s.width*r,s.height*r);ctx.restore()
      ctx.fillStyle=s.expired?'#aaa':'#ffac46'
      const a=Math.cos(s.origin[2])*r,b=Math.sin(s.origin[2])*r
      ctx.beginPath()
      for(const [x,y] of s.cells){
        ctx.moveTo(x-(a-b)/2,y-(a+b)/2);ctx.lineTo(x+(a+b)/2,y-(a-b)/2)
        ctx.lineTo(x+(a-b)/2,y+(a+b)/2);ctx.lineTo(x-(a+b)/2,y+(a-b)/2);ctx.closePath()
      }
      ctx.fill()
    }
    for(const o of d.objects||[]){
      if(on('prediction'))line(ctx,o.prediction,stale?'#888':colors.prediction,1.6/scale,[4/scale,4/scale])
      if(!on('objects'))continue
      ctx.save();at(ctx,o);ctx.lineWidth=1.5/scale;ctx.strokeStyle=stale?'#aaa':'#ffbd73'
      ctx.strokeRect(-o.length/2,-o.width/2,o.length,o.width);ctx.restore()
    }
    if(on('cloud')&&d.cloud){
      ctx.save();at(ctx,d.pose);ctx.fillStyle=stale?'#bbb':'#eeefff'
      for(const [x,y] of d.cloud)ctx.fillRect(x-1/scale,y-1/scale,2/scale,2/scale)
      ctx.restore()
    }
    tracks(ctx,pane,scale,d.gp?.points,ok?f.trajectory:null,p.actual_path)
    at(ctx,f);ctx.fillStyle='#8ee9ff'
    const length=Math.max(1.5,8/scale)
    ctx.beginPath();ctx.moveTo(length,0);ctx.lineTo(-length*.7,length*.65);ctx.lineTo(-length*.4,0)
    ctx.lineTo(-length*.7,-length*.65);ctx.closePath();ctx.fill()
  }
  function trackNote(k,p,f,d,ok){
    if(k==='gp'){
      if(f?.p2)return window.t100P2.routeNote(f.p2,d.gp)
      return d.gp?.points?.length?'move_base · GP '+sec(d.gp.sample):'GP 缺失'
    }
    if(k==='lp'&&f?.p2&&!ok){
      if(f.p2.decision?.origin==='independent_guard')return 'LP 缺测 · 独立保护'
      if(f.p2.decision?.permission?.move===false&&!f.p2.decision.trajectory)return 'LP 未授权运动'
    }
    if(k==='lp')return ok?'LP '+sec(f.plan_ms):f?.plan_status==='protective'?'保护状态 · 无有效轨迹':
      f?.plan_ms!=null&&p.sample_ms-f.plan_ms>500?'LP 过期':'LP 缺失'
    return !f||!p.actual_path?.length?'实驶轨迹缺失':p.gaps?.actual_path?'部分位置缺失':'仿真实测 · '+sec(p.sample_ms)
  }
  function worldLayers(p,f,d,ok){
    const {canvas,on,note,info}=world,ctx=reset(canvas),w=canvas.width,h=canvas.height
    const s=scene(),cam=s.cameraTop,n=p.native
    window.t100Replay.visibility(player(),on('base'),!!f&&on('world'))
    const issues=[]
    const describe=(k,text)=>{
      note(k,text)
      if(on(k)&&(/缺失|过期|未输出|无有效/.test(text)||f?.p2&&/缺测|已拒绝/.test(text)))issues.push(text)
    }
    for(const k of ['gp','lp','path'])describe(k,trackNote(k,p,f,d,ok))
    describe('world',f?.objects?'SDK 与 S 同场实测':'世界对象缺失')
    describe('markers',n?.markers?.length>=2?'运行快照':'导航点缺失')
    describe('safety','四级防护区域未输出')
    info.textContent=issues.join(' ｜ ')
    if(!f||!w||!h){host.dataset.highlight='';return}
    const scale=h/(cam.top-cam.bottom)
    const screen=([lon,lat])=>{
      const [x,y]=s.hadmap.ct.lonlat2xyz(lon,lat,0)
      return [w/2+(x-cam.position.x)*scale,h/2-(y-cam.position.y)*scale]
    }
    const snap=latest.record.snapshot,[x,y]=screen(n.ego),angle=n.ego[2]-f.yaw
    const local=([u,v])=>[x+scale*((u-f.x)*Math.cos(angle)-(v-f.y)*Math.sin(angle)),
      y-scale*((u-f.x)*Math.sin(angle)+(v-f.y)*Math.cos(angle))]
    const dot=(pt,label,color)=>{
      ctx.fillStyle=color;ctx.beginPath();ctx.arc(...pt,4,0,2*Math.PI);ctx.fill()
      ctx.font='12px sans-serif';ctx.fillText(label,pt[0]+6,pt[1]-6)
    }
    const business=snap.business||{},elements=business.elements||{}
    const shape=(k,pts,area,color)=>{
      line(ctx,pts.map(local),color,2,[],area)
      dot(local(pts[0]),k,color)
    }
    const active=Object.entries(elements).filter(([,e])=>e.enabled!==false&&e.points?.length)
    describe('business',active.length?'快照 · '+active.length+' 项':'业务图形缺失')
    if(on('business'))for(const [id,e] of active)
      shape(id,e.points,['traffic','obs_check','speed','no_bypass','location'].includes(e.kind),'#52c7ff')
    let count=0
    function event(id,c){
      if(!c)return
      for(const part of c.items||[])event(id,part)
      const pts=c.target?elements[c.target]?.points:c.points
      if(['line','region'].includes(c.type)&&pts?.length){
        count++
        if(on('events'))shape(id,pts,c.type==='region','#ffbc66')
      }
    }
    for(const [id,e] of Object.entries({...business.draft?.events,...f.world?.event_overrides}))
      if(e.enabled!==false)event(id,e.condition)
    for(const [id,e] of active)if(e.kind==='trigger'){
      count++
      if(on('events'))shape(id,e.points,false,'#ffbc66')
    }
    describe('events',count?'快照 · '+count+' 项':'触发线与区域缺失')
    if(on('debug')){
      line(ctx,n.reference?.map(screen),'#fa9be9',2,[4,3])
      line(ctx,n.fused?.map(screen),'#bde25f',1.5,[3,5])
      const {dimensions:b,boundingBoxCenter:a}=snap.ego_geometry||{}
      if(ok&&b&&a){
        const pts=f.trajectory
        for(let i=0;i<pts.length-1;i++){
          const [u,v]=pts[i],dx=pts[i+1][0]-u,dy=pts[i+1][1]-v
          if(!dx&&!dy)continue
          ctx.save();ctx.translate(...local(pts[i]));ctx.rotate(-Math.atan2(dy,dx)-angle)
          ctx.fillStyle='#7fe6fa0e';ctx.fillRect((a.x-b.length/2)*scale,(-a.y-b.width/2)*scale,b.length*scale,b.width*scale)
          ctx.restore()
        }
      }
      for(const o of [f,...(f.objects||[])])if(Number.isFinite(o.speed)){
        line(ctx,[[o.x,o.y],[o.x+o.speed*Math.cos(o.yaw),o.y+o.speed*Math.sin(o.yaw)]].map(local),'#ffee96',2)
      }
      if(Number.isFinite(f.clearance)){
        ctx.fillStyle='#f7eda9';ctx.fillText('最小净距 '+f.clearance.toFixed(2)+' m',x+10,y+18)
      }
    }
    describe('debug',(ok&&snap.ego_geometry?'车体扫掠复算 · ':'扫掠缺失 · ')+'速度矢量与净距 · LP 原始参考 '+
      sec(d.reference?.sample)+' · 静态融合 '+sec(d.fused?.sample)+' · 候选轨迹与可通行边界缺失')
    tracks(ctx,world,1,n.gp?.map(screen),ok?n.trajectory?.map(screen):null,n.actual_path?.map(screen))
    if(on('markers'))n.markers?.forEach((pt,i,pts)=>dot(screen(pt),!i?'起':i===pts.length-1?'终':String(i),!i?'#71d2ff':'#ffbc66'))
    host.dataset.highlight=selection?.key||''
    if(selection){
      const pts=selection.points.map(local)
      ctx.strokeStyle='#ffcf50';ctx.lineWidth=3
      line(ctx,pts,'#ffcf50',3,[],pts.length>2)
      ctx.beginPath();ctx.arc(...pts[0],13,0,Math.PI*2);ctx.stroke()
      dot(pts[0],selection.name,'#ffcf50')
    }
    if(cameraMode==='route'&&!n.gp?.length){
      const i=issues.findIndex(v=>v.includes('GP '))
      if(i>=0)issues.splice(i,1)
      const reason=f?.p2?.gp?.ok===false?'GP 已拒绝':f?.p2?.gp?.ok===true?'GP 原生几何缺失':'GP 缺失'
      issues.push(reason+' · 仅定位导航点')
    }
    info.textContent=issues.join(' ｜ ')
    info.title=info.textContent
  }
  function redraw(){
    if(!latest)return
    positionCamera()
    const p=latest.packet,f=p.frame,d=f?.p2?window.t100P2.layers(p):p.layers||{}
    const ok=f?.plan_valid&&['ok','valid'].includes(p.plan_status)
    host.dataset.time=String(p.sample_ms)
    host.dataset.run=latest.record.run_id
    host.dataset.path=String(p.actual_path?.length||0)
    worldLayers(p,f,d,ok)
    drawInset(p,f,d,ok)
  }
  function frame(packet,record){
    if(latest&&latest.record.run_id!==record.run_id)close()
    if(!host)mount(record.snapshot?.p2_mvp)
    latest={packet,record}
    selection=decision.update(packet,record,selection)
    redraw()
  }
  function close(){
    if(!host)return
    window.t100Replay.visibility(player(),true,!!latest?.packet.frame,false)
    watch.disconnect();host.remove();host=latest=decision=selection=null
  }
  document.addEventListener('click',e=>{
    if(host&&e.target.closest('button')?.textContent.trim()==='返回主车')setMode('follow')
  })
  return {frame,close,redraw,free,highlight,mode:()=>cameraMode}
})()
