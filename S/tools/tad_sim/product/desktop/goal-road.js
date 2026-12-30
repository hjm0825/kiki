// Native engineering workbench. Every point is relative to the selected S road.
// Geometry comes from the case compiler. The server rechecks the entire binding.
window.t100GoalRoad=(()=>{
  const width=800, height=140, left=56, right=744
  function geometry(route){
    const [x0,y0]=route.origin, end=route.limit[0], scale=(right-left)/(end-x0)
    const baseline=68+(route.left-route.right)*scale/2
    const X=x=>left+(x-x0)*scale, Y=y=>baseline-(y-y0)*scale
    return {x0,y0,end,scale,baseline,X,Y}
  }
  function overlaps(a,b){
    // Separating axes from both the vehicle footprint and a rotated box.
    for(const poly of [a,b])for(let i=0;i<poly.length;i++){
      const [x,y]=poly[i], [u,v]=poly[(i+1)%poly.length]
      const project=([r,s])=>(v-y)*r-(u-x)*s
      const p=a.map(project), q=b.map(project)
      if(Math.max(...p)<Math.min(...q)||Math.max(...q)<Math.min(...p))return false
    }
    return true
  }
  function select(route,x,y){
    const {x0,y0,end}=geometry(route)
    if(!Number.isFinite(x)||!Number.isFinite(y)||x<=x0||x>end||Math.abs(y-y0)>route.lane_half_width)
      return {error:'请在起点前方的本车道内选点'}
    const f=route.footprint
    const corners=[[x-f.rear,y0-f.right],[x+f.front,y0-f.right],[x+f.front,y0+f.left],[x-f.rear,y0+f.left]]
    if(route.obstacles.some(o=>overlaps(corners,o.corners)))return {error:'目标车身与障碍重合'}
    if(Math.round(x*1000)/1000!==x)return {error:'目标位置最多保留三位小数'}
    return {point:{x,y:y0,yaw:0}}
  }
  function hit(route,x,y){
    const g=geometry(route)
    if(x<left||x>right)return {error:'请选择当前路段'}
    return select(route,Math.round((g.x0+(x-left)/g.scale)*1000)/1000,g.y0+(g.baseline-y)/g.scale)
  }
  function mount({main,ui,create,custom,goal,invalidate,box}){
    const panel=create(main,'section',null,'p2-goal-road')
    panel.hidden=true
    const title=create(panel,'strong','本车道目标')
    const canvas=create(panel,'canvas')
    canvas.width=2*width;canvas.height=2*height
    canvas.setAttribute('aria-label','本车道俯视图。点击车道选点，或在目标 X 输入精确位置。')
    const note=create(panel,'p')
    note.setAttribute('aria-live','polite')
    const hint=create(panel,'small','沿本车道中心选点，车头朝向行驶方向。黄色为障碍轮廓，虚线为车道中心。仅生成独立工程录制。')
    const [input,ordinate,yaw]=goal
    ordinate.readOnly=yaw.readOnly=true
    input.step='0.001'
    let route=null, selected=null, version=0, source=null
    const tell=(text,error=false)=>{note.textContent=text;note.dataset.error=String(error)}
    function paint(){
      const g=geometry(route), ctx=canvas.getContext('2d')
      ctx.setTransform(2,0,0,2,0,0);ctx.clearRect(0,0,width,height)
      const top=g.Y(g.y0+route.left), bottom=g.Y(g.y0-route.right)
      const lane=route.lane_half_width*g.scale
      const trace=(points,color,dash=[])=>{
        ctx.beginPath();ctx.setLineDash(dash);ctx.strokeStyle=color
        points.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y))
        ctx.stroke();ctx.setLineDash([])
      }
      const text=(s,x,y,tone='#a6bed3',align='center')=>{
        ctx.fillStyle=tone;ctx.font='13px sans-serif';ctx.textAlign=align;ctx.fillText(s,x,y)
      }
      ctx.fillStyle='#283c4e';ctx.fillRect(left,top,right-left,bottom-top)
      ctx.fillStyle='#15484f';ctx.fillRect(left,g.baseline-lane,right-left,lane*2)
      for(const y of [top,bottom])trace([[left,y],[right,y]],'#7892ac')
      for(const y of [g.baseline-lane,g.baseline+lane])if(y>top+.1&&y<bottom-.1)
        trace([[left,y],[right,y]],'#e3d095',[8,4])
      trace([[left,g.baseline],[right,g.baseline]],'#adf5e9',[6,7])
      for(let x=g.x0;x<=g.end;x+=10){
        const pixel=g.X(x)
        trace([[pixel,bottom+3],[pixel,bottom+8]],'#768fa7')
        text(String(x)+' m',pixel,bottom+24)
      }
      for(const obj of route.obstacles){
        ctx.beginPath()
        obj.corners.forEach(([x,y],i)=>i?ctx.lineTo(g.X(x),g.Y(y)):ctx.moveTo(g.X(x),g.Y(y)))
        ctx.closePath();ctx.fillStyle='#f4b545';ctx.fill()
      }
      const f=route.footprint
      ctx.fillStyle='#9be4ff'
      ctx.fillRect(g.X(g.x0-f.rear),g.Y(g.y0+f.left),(f.front+f.rear)*g.scale,(f.left+f.right)*g.scale)
      text('起点 →',left,22,'#9be4ff')
      if(selected){
        const x=g.X(selected.x)
        ctx.beginPath();ctx.arc(x,g.baseline,6,0,Math.PI*2)
        ctx.fillStyle='#4aedd2';ctx.fill();ctx.strokeStyle='#061a22';ctx.stroke()
        trace([[x,30],[x,g.baseline-5]],'#4aedd2')
        text('目标 '+selected.x.toFixed(3)+' m',Math.min(732,Math.max(143,x)),22,'#4aedd2')
      }
    }
    function choose(result){
      invalidate()
      if(!result.point){
        tell(result.error+(selected?'，已保留上次目标':'，尚未选择目标'),true)
        return
      }
      selected=result.point
      for(const el of goal)el.value=selected[el.name].toFixed(3)
      panel.dataset.x=String(selected.x)
      tell('已选目标 ('+selected.x.toFixed(3)+', '+selected.y.toFixed(3)+') m　距起点 '+
           (selected.x-route.origin[0]).toFixed(3)+' m　航向 0 rad')
      paint()
    }
    canvas.onclick=event=>{
      if(!route)return
      const rect=canvas.getBoundingClientRect()
      choose(hit(route,(event.clientX-rect.left)*width/rect.width,(event.clientY-rect.top)*height/rect.height))
    }
    input.onchange=()=>{
      if(route)choose(select(route,input.valueAsNumber,route.origin[1]))
    }
    async function refresh(bound){
      const epoch=++version
      route=null;selected=null;source=null;delete panel.dataset.x;delete panel.dataset.ready
      panel.hidden=!custom.checked
      canvas.hidden=hint.hidden=true
      for(const el of goal){el.value='';el.disabled=true}
      if(panel.hidden)return
      title.textContent='本车道目标'
      if(!bound){tell('请先核对 S01 或 S02 的静态条件及重复号');return}
      tell('正在核对地图与原始输入')
      try{
        const raw=await ui.request('/api/p2/goal-road?slot='+bound.slot)
        if(epoch!==version||!box.root.open)return
        if(raw.slot!==bound.slot||!/^[a-f0-9]{64}$/.test(raw.source_sha256)||
            !Array.isArray(raw.origin)||!Array.isArray(raw.limit)||raw.limit[0]<=raw.origin[0])
          throw Error('当前条件未返回可核对的直道')
        route=raw;source=raw.source_sha256
        title.textContent='位置 '+raw.slot+' · 本车道目标　地图 '+raw.bundle_id.slice(0,10)
        input.min=raw.origin[0]+.001;input.max=raw.limit[0]
        for(const el of goal)el.disabled=false
        ordinate.value=String(raw.origin[1]);yaw.value='0'
        canvas.hidden=hint.hidden=false
        panel.dataset.ready=String(raw.slot)
        tell('点击绿色车道或输入目标 X，沿车道中心行驶')
        paint()
      }catch(error){
        if(epoch===version){route=null;source=null;tell(error.message,true)}
      }
    }
    function binding(bound){
      if(!route||!selected||route.slot!==bound?.slot||!source||goal.some(el=>el.valueAsNumber!==selected[el.name]))
        return null
      return source
    }
    return {refresh,binding}
  }
  return {mount,geometry,select,hit}
})()
