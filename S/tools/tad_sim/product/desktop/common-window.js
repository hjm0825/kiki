'use strict'

// Independent from baseline_id reruns. This view consumes only a locally
// reverified, event-aligned physical window. It never writes an outcome.
window.t100CommonWindow=(()=>{
  const sides=['p1','p2']
  const colors={p1:'#61b7ff',p2:'#ffb258',delta:'#d6a4ff'}
  const names={clearance:'最小净距',collision:'碰撞次数',accel:'纵向加速度绝对峰值',lat_acc:'横向加速度绝对峰值',
    jerk:'Jerk 绝对峰值',steer_jitter:'相邻转角变化绝对峰值',curvature_change:'相邻曲率变化绝对峰值'}
  const series={speed:['速度','m/s'],acceleration:['加速度','m/s²'],jerk:['Jerk','m/s³'],clearance:['离散净距','m']}
  function signed(n){
    if(!Number.isFinite(n))return '缺测'
    const s=n.toFixed(3)
    return (n>0?'+':'')+(n!==0&&Number(s)===0?n.toExponential(2):s)
  }
  // Only use samples on this aligned clock. The two extrema in the
  // summary table are independent and need not occur at the same index.
  function difference(d,i,field){
    const a=d.samples.p1[i]?.[field],b=d.samples.p2[i]?.[field]
    return Number.isFinite(a)&&Number.isFinite(b)&&Number.isFinite(b-a)?b-a:null
  }
  // No resampling. A missing channel breaks its own line and the same-tick
  // difference. These display values never grant eligibility to a recording.
  function curveSamples(data,name){
    const w=data.window
    if(data.status!=='同窗观测'||typeof name!=='string'||!Object.hasOwn(series,name)||
       w.anchor!=='first_received_objects'||data.sample_ms!==50||
       w.samples>Math.max(data.samples.p1.length,data.samples.p2.length)||
       !Number.isSafeInteger(w.samples)||w.samples<2||w.duration_ms!==(w.samples-1)*50)
      throw Error('无有效的同窗曲线或时间基准')
    const out={p1:[],p2:[],delta:[],missing:{p1:[],p2:[],delta:[]}}
    for(const k of sides){
      const rows=data.samples[k],first=w[k+'_start_ms']
      if(!Number.isSafeInteger(first)||first<0||first%50||!Array.isArray(rows))throw Error('曲线来源时间缺证')
      for(let i=0;i<w.samples;i++){
        const f=rows[i],prior=rows[i-1]
        let why=''
        if(i>=rows.length)why='实录已结束'
        else if(!f||f.ms!==first+i*50)why='缺帧或时刻不符'
        else if(name==='jerk'&&!i)why='首帧无窗内前值'
        else if(!Number.isFinite(f[name]))why='通道缺测'
        else if(name==='jerk'&&(prior?.ms!==f.ms-50||!Number.isFinite(prior.acceleration)||
          !Number.isFinite(f.acceleration)||f.jerk!==(f.acceleration-prior.acceleration)*20))
          why='无连续加速度依据'
        out[k].push(why?null:f[name])
        out.missing[k].push(why)
      }
    }
    for(let i=0;i<w.samples;i++){
      const a=out.p1[i],b=out.p2[i]
      const why=sides.filter(k=>out.missing[k][i]).map(k=>k.toUpperCase()+' '+out.missing[k][i]).join('，')
      const delta=why?null:b-a
      out.delta.push(Number.isFinite(delta)?delta:null)
      out.missing.delta.push(why||(!Number.isFinite(delta)?'超出有限值范围':''))
    }
    return out
  }
  const defaults=['speed','acceleration','jerk']
  const preference='t100.p2.window.curves.v1'
  let sessionOrder
  function chartOrder(){
    if(sessionOrder)return [...sessionOrder]
    try{
      const keys=JSON.parse(window.localStorage.getItem(preference))
      if(Array.isArray(keys)&&keys.length&&keys.length<=Object.keys(series).length&&
        new Set(keys).size===keys.length&&keys.every(k=>typeof k==='string'&&Object.hasOwn(series,k)))return keys
    }catch{} // A read-only profile can still use the panel.
    return [...defaults]
  }
  function saveOrder(order){
    sessionOrder=[...order]
    try{window.localStorage.setItem(preference,JSON.stringify(order))}catch{}
  }
  function verify(data,item){
    const w=data?.window
    const tick=t=>Number.isSafeInteger(t)&&t>=0&&t%50===0
    if(data?.status!=='同窗观测'||!w||w.anchor!=='first_received_objects'||!w.objects?.length||
      data.slot!==item.slot||data.repeat!==item.repeat||data.run_id!==item.run_id||
      data.cid!==item.condition_hash||data.case_id!==item.case_id||item.supplement||item.engineering!==false||
      item.condition_issue||item.scope_issue||item.receipt_issue||
      data.p2_result!==item.verdict||item.complete!==true||data.control!=='C1.0.0'||
      data.p1_id===data.run_id||!sides.every(k=>/^[a-f0-9]{32}$/.test(k==='p1'?data.p1_id:data.run_id))||
      data.sample_ms!==50||!Number.isSafeInteger(w.samples)||w.samples<2||!tick(w.duration_ms)||
      w.duration_ms!==50*(w.samples-1))throw Error('原始位置、版本、事件或报告身份缺证')
    for(const side of sides){
      const first=w[side+'_start_ms'],a=data.samples?.[side]
      if(!tick(first)||!Array.isArray(a)||a.length!==w.samples||!a.every((f,i)=>
        f.ms===first+50*i&&['x','y','yaw','speed','acceleration','clearance'].every(k=>Number.isFinite(f[k]))&&
        (i?Number.isFinite(f.jerk)&&f.jerk===(f.acceleration-a[i-1].acceleration)*20:f.jerk===null)))
        throw Error(side.toUpperCase()+' 实录不连续或运动样本不符')
    }
    if(Object.keys(data.metrics||{}).length!==Object.keys(names).length||
      !Object.keys(names).every(k=>{
        const m=data.metrics[k],a=m?.p1?.value,b=m?.p2?.value
        return m&&(a===null||b===null?m.delta===null:
          Number.isFinite(a)&&Number.isFinite(b)&&m.delta===b-a)
      }))throw Error('同窗物理量及差值缺证')
  }
  function routeAt(d,k,i){
    const f=d.samples[k][i],id=k==='p1'?d.p1_id:d.run_id
    const raw=Number.isSafeInteger(f.gp)&&f.gp>=0?d.gp_paths?.[k]?.[f.gp]:null
    const tick=t=>Number.isSafeInteger(t)&&t>=0&&t%50===0
    if(!raw||f.gp_issue||raw.run_id!==id||raw.version!==k.toUpperCase()+'.0.0'||
      !/^[a-f0-9]{64}$/.test(raw.bundle)||raw.bundle!==d.proof?.comparison?.scene?.bundle||
      !/^[a-f0-9]{64}$/.test(raw.sha256)||!Number.isSafeInteger(raw.sequence)||raw.sequence<1||
      !tick(raw.source_ms)||!tick(raw.committed_ms)||raw.source_ms>raw.committed_ms||raw.committed_ms>f.ms||
      !Array.isArray(raw.points)||raw.points.length<2||
      !raw.points.every(point))return null
    if(k==='p1'){
      if(raw.source!=='/move_base/GlobalPlanner/plan'||typeof raw.task!=='string'||
        !raw.task.startsWith(id+'/')||!tick(raw.attempt_ms)||raw.attempt_ms>raw.source_ms||
        !tick(raw.observed_ms)||raw.source_ms>raw.observed_ms||raw.observed_ms>raw.committed_ms||
        raw.committed_ms-raw.observed_ms>50)return null
    }else if(raw.source!=='route.json'||raw.task!==id||raw.sequence!==1||raw.source_ms!==0||
      !Number.isSafeInteger(raw.expires_ms)||f.ms>=raw.expires_ms||!raw.digest)return null
    return raw
  }
  function drawLine(g,points,color,dash=false,width=dash?1.5:2){
    g.beginPath();g.setLineDash(dash?[5,4]:[]);g.strokeStyle=color;g.lineWidth=width
    let first=true
    for(const xy of points){
      if(!xy){first=true;continue}
      if(first)g.moveTo(...xy)
      else g.lineTo(...xy)
      first=false
    }
    g.stroke();g.setLineDash([])
  }
  function context(canvas){
    const w=canvas.clientWidth,h=canvas.clientHeight
    const scale=Math.min(window.devicePixelRatio||1,2)
    canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale)
    const g=canvas.getContext('2d')
    g.scale(scale,scale);g.font='12px sans-serif'
    return {g,w,h}
  }
  const coordinate=n=>Number.isFinite(n)&&Math.abs(n)<=Number.MAX_SAFE_INTEGER
  const point=p=>Array.isArray(p)&&p.length===2&&p.every(coordinate)
  function planAt(f){
    const p=f.plan
    return p&&Number.isFinite(p.ms)&&p.ms>=0&&p.ms<=f.ms&&Number.isSafeInteger(p.total)&&
      Array.isArray(p.points)&&p.points.length>=2&&p.total>=p.points.length&&p.points.every(point)?p:null
  }
  function geometry(d){
    if(!['front','rear','left','right'].every(k=>coordinate(d.envelope?.[k])&&d.envelope[k]>0)||
       !Array.isArray(d.obstacles)||!d.obstacles.every(o=>['x','y','yaw','width','length'].every(k=>
         coordinate(o?.[k]))&&o.width>0&&o.length>0)||
       !sides.every(k=>d.samples[k].every(f=>coordinate(f.x)&&coordinate(f.y)&&coordinate(f.yaw))))
      throw Error('主车包络、实测坐标或障碍物几何缺证')
  }
  // Store free cameras as world centres and CSS pixels per metre. Each map
  // projects both trajectories with ONE camera. The clock is read-only here.
  function cameras(data,cards,maps,nav,main,{create,button}){
    geometry(data)
    const mode=create(nav,'select')
    mode.setAttribute('aria-label','视角联动')
    for(const [value,label] of [['follow','分别跟车'],['linked','同区域联动'],['independent','独立视角']])
      mode.add(new Option(label,value))
    const split=button(nav,'叠加到同一坐标',()=>{
      cancel();merged=!merged;paint()
    })
    const overview=button(nav,'全程视野',()=>{
      mode.value=mode.value==='follow'?'independent':'follow'
      reset()
    })
    button(nav,'重置视角',()=>reset())
    let merged=false,followZoom=1,drag=null,frame=null
    const fixed=new Map(),visible=new Map()
    const key=k=>merged?'merged':mode.value==='linked'?'linked':k
    const clamp=v=>Math.max(.25,Math.min(32,v))
    function cancel(){
      if(!drag)return
      const {canvas,id}=drag
      drag=null
      if(canvas.hasPointerCapture(id))canvas.releasePointerCapture(id)
    }
    function reset(k){
      cancel()
      if(mode.value==='follow')followZoom=1
      else if(k)fixed.delete(key(k))
      else for(const side of sides)fixed.delete(key(side))
      paint()
    }
    mode.onchange=()=>{cancel();paint();main.scrollTop=0}
    function include(rect,x,y){
      rect.left=Math.min(rect.left,x);rect.right=Math.max(rect.right,x)
      rect.low=Math.min(rect.low,y);rect.high=Math.max(rect.high,y)
    }
    function bounds(points){
      const rect={left:Infinity,right:-Infinity,low:Infinity,high:-Infinity}
      for(const p of points)include(rect,p.x,p.y)
      return rect
    }
    const extents={linked:bounds([...data.samples.p1,...data.samples.p2,...data.obstacles])}
    for(const k of sides)extents[k]=bounds([...data.samples[k],...data.obstacles])
    function camera(k,w,h){
      const {i,layer,gp}=frame
      const tracking=mode.value==='follow'
      if(!tracking&&fixed.has(key(k)))return fixed.get(key(k))
      const all=merged||mode.value==='linked'||layer!=='own'
      const rect=tracking?bounds((merged?sides:[k]).map(s=>data.samples[s][i])):
        {...extents[all?'linked':k]}
      if(!tracking&&layer==='gp'){
        for(const s of sides)for(const [x,y] of gp[s]?.points||[])include(rect,x,y)
      }
      const {left,right,low,high}=rect
      const base=Math.min((w-24)/(right-left+(tracking?20:8)),(h-36)/(high-low+(tracking?10:8)))
      return {x:(left+right)/2,y:(low+high)/2,base,scale:base*(tracking?followZoom:1)}
    }
    function paint(){
      if(!frame)return
      const {i,layer,gp,plans}=frame
      const tracking=mode.value==='follow'
      split.textContent=merged?'并排查看':'叠加到同一坐标'
      split.disabled=layer!=='own'
      split.title=split.disabled?'同类轨迹保留两窗，选择本车实驶与 LP 可恢复单图总览':''
      overview.textContent=tracking?'全程视野':'跟随车辆'
      mode.disabled=merged
      mode.title=merged?'并排查看时可切换视角':'切换视角不改变回放进度'
      maps.classList.toggle('stacked',merged)
      cards.p2.canvas.hidden=merged
      const active=merged?['p1']:sides
      const w=Math.min(...active.map(k=>cards[k].canvas.clientWidth))
      const h=Math.min(...active.map(k=>cards[k].canvas.clientHeight))
      visible.clear()
      if(w<80||h<80)return
      for(const k of active){
        const c=cards[k].canvas,v=camera(k,w,h)
        visible.set(k,v)
        Object.assign(c.dataset,{cameraMode:merged?'merged':mode.value,frameIndex:String(i),
          centerX:String(v.x),centerY:String(v.y),pxPerM:String(v.scale),pannable:String(!tracking)})
        c.title=tracking?'滚轮或 ± 键同步缩放，Home 复位。切换视角后可平移。':
          '拖动或方向键平移，滚轮或 ± 键缩放，Home 复位。'
        map(c,data,i,merged?sides:[k],v,layer,gp,plans)
      }
    }
    function zoom(k,factor,dx=0,dy=0){
      const v=visible.get(k)
      if(!v||![dx,dy].every(coordinate))return
      cancel()
      if(mode.value==='follow')followZoom=clamp(followZoom*factor)
      else{
        // Keep the point under the mouse stationary in free views.
        const scale=v.base*clamp(v.scale/v.base*factor)
        const shift=1/v.scale-1/scale
        fixed.set(key(k),{...v,x:v.x+dx*shift,y:v.y-dy*shift,scale})
      }
      paint()
    }
    function pan(k,v,dx,dy){
      if(!v||mode.value==='follow'||![dx,dy].every(coordinate))return
      fixed.set(key(k),{...v,x:v.x-dx/v.scale,y:v.y+dy/v.scale})
      paint()
    }
    for(const k of sides){
      const c=cards[k].canvas
      c.tabIndex=0
      c.setAttribute('aria-keyshortcuts','+ - Home ArrowLeft ArrowRight ArrowUp ArrowDown')
      c.setAttribute('aria-description','加减键缩放，Home 复位。同区域联动和独立视角可用方向键平移。')
      c.dataset.cameraSide=k
      c.onwheel=e=>{
        if(!visible.has(k)||e.ctrlKey||e.metaKey||!Number.isFinite(e.deltaY)||!e.deltaY)return
        const r=c.getBoundingClientRect()
        if(!r.width||!r.height)return
        e.preventDefault();e.stopPropagation()
        zoom(k,e.deltaY<0?1.25:.8,((e.clientX-r.left)/r.width-.5)*c.clientWidth,
          ((e.clientY-r.top)/r.height-.5)*c.clientHeight)
      }
      c.onkeydown=e=>{
        if(!visible.has(k)||e.ctrlKey||e.altKey||e.metaKey)return
        if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))cancel()
        const step=e.shiftKey?64:24
        switch(e.key){
          case '+':case '=':zoom(k,1.25);break
          case '-':zoom(k,.8);break
          case 'Home':reset(k);break
          case 'ArrowLeft':pan(k,visible.get(k),step,0);break
          case 'ArrowRight':pan(k,visible.get(k),-step,0);break
          case 'ArrowUp':pan(k,visible.get(k),0,step);break
          case 'ArrowDown':pan(k,visible.get(k),0,-step);break
          default:return
        }
        e.preventDefault();e.stopPropagation()
      }
      c.onpointerdown=e=>{
        if(e.button!==0||drag||!visible.has(k)||e.isPrimary===false||
           ![e.clientX,e.clientY].every(coordinate))return
        c.focus({preventScroll:true})
        if(mode.value==='follow')return
        const r=c.getBoundingClientRect()
        if(!r.width||!r.height)return
        c.setPointerCapture(e.pointerId)
        drag={canvas:c,id:e.pointerId,x:e.clientX,y:e.clientY,v:visible.get(k),
          sx:c.clientWidth/r.width,sy:c.clientHeight/r.height}
        e.preventDefault();e.stopPropagation()
      }
      const owns=e=>drag?.canvas===c&&drag.id===e.pointerId
      c.onpointermove=e=>{
        if(!owns(e))return
        if(!(e.buttons&1)){cancel();return}
        pan(k,drag.v,(e.clientX-drag.x)*drag.sx,(e.clientY-drag.y)*drag.sy)
      }
      c.onpointerup=c.onpointercancel=c.onlostpointercapture=e=>{if(owns(e))cancel()}
    }
    return {cancel,update(i,layer,gp,plans){
      if(layer!==frame?.layer){cancel();merged=false}
      frame={i,layer,gp,plans}
      paint()
    }}
  }

  function map(canvas,data,focus,keys,view,layer,gp,plans){
    const {g,w,h}=context(canvas),{scale}=view
    const paths=layer==='own'?keys:sides
    const xy=(x,y)=>[w/2+(x-view.x)*scale,h/2-(y-view.y)*scale]
    function box(pos,front,rear,l,r,color){
      g.save();g.translate(...xy(pos.x,pos.y));g.rotate(-pos.yaw)
      g.fillStyle=color+'55';g.strokeStyle=color;g.lineWidth=1.6
      const rect=[-rear*scale,-l*scale,(front+rear)*scale,(l+r)*scale]
      g.fillRect(...rect);g.strokeRect(...rect);g.restore()
    }
    for(const o of data.obstacles)box(o,o.length/2,o.length/2,o.width/2,o.width/2,'#abbacd')
    for(const k of paths){
      const plan=plans[k]
      if(layer==='gp'){
        if(gp[k])drawLine(g,gp[k].points.map(p=>xy(...p)),colors[k],k==='p2',2.5)
        continue
      }
      if(layer!=='lp')drawLine(g,data.samples[k].slice(0,focus+1).map(v=>xy(v.x,v.y)),
        colors[k],layer==='actual'&&k==='p2')
      if(layer!=='actual'&&plan)drawLine(g,plan.points.map(p=>xy(...p)),colors[k],layer==='own'||k==='p2')
    }
    for(const k of keys){
      const f=data.samples[k][focus],e=data.envelope
      box(f,e.front,e.rear,e.left,e.right,colors[k])
      const [x,y]=xy(f.x,f.y)
      g.fillStyle=colors[k]
      g.save();g.translate(x,y);g.rotate(-f.yaw);g.beginPath()
      g.moveTo(5,0);g.lineTo(-3,-3);g.lineTo(-3,3);g.closePath();g.fill();g.restore()
    }
    g.fillStyle='#bfcede';g.fillText('北 ↑',10,17)
    const metres=[.02,.05,.1,.2,.5,1,2,5,10,20,50,100,200,500,1000].filter(v=>v*scale<=w/5).pop()||.01
    drawLine(g,[[10,h-10],[10+metres*scale,h-10]],'#9bacbd')
    g.fillText(metres+' m',12+metres*scale,h-7)
  }
  // Cursor movement does not change the samples or their projection. Keep
  // coordinates per canvas until the display size or series changes.
  const projections=new WeakMap()
  function project(values,end,w,h,delta){
    const keys=delta?['delta']:sides
    let min=0,max=0
    for(const key of keys)for(const v of values[key])if(Number.isFinite(v)){
      min=Math.min(min,v);max=Math.max(max,v)
    }
    if(min===max){min-=1;max+=1}
    const x=i=>68+(w-88)*i/end,y=v=>12+(h-36)*(max-v)/(max-min)
    const paths=keys.map(key=>{
      const points=values[key].map((v,i)=>v===null?null:[x(i),y(v)])
      const dots=points.filter((p,i)=>p&&!points[i-1]&&!points[i+1])
      return {key,points,dots}
    })
    return {values,w,h,delta,min,max,x,y,paths}
  }
  // The white cursor belongs to the native replay. The dashed preview is
  // deliberately independent: hovering must not pause, seek or change a map.
  function chart(canvas,values,end,index,hover,delta){
    const {g,w,h}=context(canvas)
    if(w<100||h<60)return
    let view=projections.get(canvas)
    if(!view||view.w!==w||view.h!==h||view.values!==values||view.delta!==delta){
      view=project(values,end,w,h,delta)
      projections.set(canvas,view)
    }
    const {min,max,x,y,paths}=view
    g.fillStyle='#b5cce1';g.textAlign='right'
    for(let i=0;i<3;i++){
      const v=min+i*(max-min)/2
      drawLine(g,[[68,y(v)],[w-20,y(v)]],'#293d50')
      const text=v.toFixed(2)
      g.fillText(text.length>8||v!==0&&Number(text)===0?v.toExponential(1):text,63,y(v)+4)
    }
    g.fillText('+'+(end/20).toFixed(2)+' s',w-20,h-5)
    g.textAlign='left';g.fillText('+0 s',68,h-5)
    if(w>520&&end>=8){
      g.textAlign='center'
      for(const i of [1,2,3].map(n=>Math.round(n*end/4))){
        drawLine(g,[[x(i),10],[x(i),h-22]],'#233849')
        g.fillText('+'+(i/20).toFixed(2)+' s',x(i),h-5)
      }
    }
    for(const {key,points,dots} of paths){
      drawLine(g,points,colors[key],key==='p2')
      // A single isolated valid sample is a dot, never an invented segment.
      g.fillStyle=colors[key]
      for(const p of dots){g.beginPath();g.arc(...p,2,0,Math.PI*2);g.fill()}
    }
    drawLine(g,[[x(index),6],[x(index),h-20]],'#d1e1fa')
    if(hover!==null&&hover!==index)drawLine(g,[[x(hover),6],[x(hover),h-20]],'#43dfc6',true)
  }
  function motionCurves(parent,tools,d,curve,toggle,seek,redraw,toolbar){
    const {M,create,button}=tools
    const head=create(toolbar,'nav',null,'p2-window-plot-tools')
    const clock=create(head,'span',null,'p2-window-clock')
    const add=create(head,'select')
    add.setAttribute('aria-label','添加同窗曲线')
    add.add(new Option('添加曲线',''))
    const list=create(parent,'section',null,'p2-window-plots')
    let selected=0,hover=null,solo=null,delta=false,order=chartOrder(),positioned=''
    const cards={},end=d.window.samples-1
    const keys=Object.keys(series)
    const visible=k=>order.includes(k)&&(!solo||k===solo)
    curve.value=order[0]
    curve.title='选择主图读数，未显示的曲线会自动添加'
    function choose(key){
      if(!keys.includes(key))return
      if(!order.includes(key)){order.push(key);saveOrder(order)}
      if(solo!==key)solo=null
      curve.value=key
      layout()
    }
    function layout(){
      hover=null
      add.value=''
      add.disabled=order.length===keys.length
      for(const k of keys){
        const r=cards[k],i=order.indexOf(k)
        r.add.disabled=i>=0
        r.row.hidden=!visible(k)
        r.row.dataset.zoomed=String(k===solo)
        r.row.dataset.active=String(k===curve.value)
        r.activate.setAttribute('aria-pressed',String(k===curve.value))
        r.up.disabled=!!solo||i<=0
        r.down.disabled=!!solo||i===order.length-1
        r.remove.disabled=order.length===1
        r.zoom.textContent=solo===k?'还原':'放大'
        r.zoom.setAttribute('aria-label',r.zoom.textContent+series[k][0])
        r.graph.className=k===curve.value?'p2-window-curve':''
        r.delta.className=k===curve.value?'p2-window-delta':''
        r.delta.hidden=!delta
      }
      // Keep keyboard order identical to the visible order.
      if(positioned!==order.join(' ')){
        list.replaceChildren(...order.map(k=>cards[k].row))
        positioned=order.join(' ')
      }
    }
    function move(key,n){
      const i=order.indexOf(key),j=i+n
      if(i<0||j<0||j>=order.length||solo)return
      order[i]=order[j]
      order[j]=key
      saveOrder(order);layout();redraw()
      cards[key].activate.focus()
    }
    function remove(key){
      if(order.length===1||!order.includes(key))return
      order=order.filter(k=>k!==key)
      solo=null
      saveOrder(order);choose(curve.value===key?order[0]:curve.value);redraw()
      cards[curve.value].activate.focus()
    }
    function position(key,i){
      if(!visible(key)||!Number.isInteger(i)||i<0||i>end)return
      if(curve.value!==key)choose(key)
      seek(i)
    }
    function bind(canvas,k,kind){
      canvas.dataset.plot=kind
      canvas.tabIndex=0
      canvas.setAttribute('aria-label',series[k].join(' · ')+(kind==='delta'?' · 同刻差 P2−P1':' · 双侧实录')+
        '。点击定位，方向键逐帧查看')
      const at=e=>Number.isFinite(e.offsetX)&&canvas.clientWidth>88?
        Math.max(0,Math.min(end,Math.round((e.offsetX-68)*end/(canvas.clientWidth-88)))):null
      canvas.onclick=e=>position(k,at(e))
      canvas.onmousemove=e=>{
        const i=at(e)
        if(i===null||hover===i)return
        hover=i;paint()
      }
      canvas.onmouseleave=()=>{if(hover!==null){hover=null;paint()}}
      canvas.onkeydown=e=>{
        if(e.ctrlKey||e.altKey||e.metaKey)return
        let i
        switch(e.key){
          case 'ArrowLeft':i=selected-1;break
          case 'ArrowRight':i=selected+1;break
          case 'Home':i=0;break
          case 'End':i=end;break
          default:return
        }
        e.preventDefault();e.stopPropagation()
        position(k,i)
        canvas.focus({preventScroll:true})
      }
    }
    for(const k of keys){
      const [title,unit]=series[k]
      const option=new Option(title+' · '+unit,k)
      add.add(option)
      const row=create(list,'article')
      row.dataset.curveField=k
      const label=create(row,'nav')
      function action(id,text,fn){
        const b=button(label,text,fn)
        b.dataset.curveAction=id
        b.setAttribute('aria-label',id==='select'?'查看'+title:text+title)
        return b
      }
      const activate=action('select',title+' · '+unit,()=>{choose(k);redraw();activate.focus({preventScroll:true})})
      const values=curveSamples(d,k),readings={}
      for(const side of ['p1','p2','delta']){
        const value=create(label,'span')
        value.dataset.value=side
        readings[side]=value
      }
      const up=action('up','上移',()=>move(k,-1))
      const down=action('down','下移',()=>move(k,1))
      const zoom=action('zoom','放大',()=>{
        solo=solo===k?null:k
        choose(k);redraw();zoom.focus()
      })
      const removeButton=action('remove','移除',()=>remove(k))
      const graph=create(row,'canvas'),difference=create(row,'canvas')
      bind(graph,k,'pair');bind(difference,k,'delta')
      const gaps=create(row,'small')
      const counts=sides.map(s=>values.missing[s].filter(Boolean).length)
      gaps.hidden=!counts.some(Boolean)
      if(!gaps.hidden)gaps.textContent=k==='jerk'&&counts.every(n=>n===1)?
        'Jerk 由相邻两拍加速度之差除以 0.05 s 得到，首帧无窗内前值。':
        '缺测拍数　P1 '+counts[0]+'　P2 '+counts[1]+'　对应差值断开，悬停可查原因。'
      cards[k]={row,activate,add:option,up,down,zoom,remove:removeButton,readings,graph,delta:difference,values}
    }
    button(head,'默认曲线',()=>{
      order=[...defaults];saveOrder(order);solo=null;choose(order[0]);redraw()
    })
    curve.onchange=()=>{choose(curve.value);redraw()}
    add.onchange=()=>{if(add.value){choose(add.value);redraw();cards[curve.value].activate.focus()}}
    function toggleDelta(){
      delta=!delta;hover=null
      for(const k of keys)cards[k].delta.hidden=!delta
      paint()
    }
    function paint(){
      const i=hover??selected
      clock.dataset.index=String(i)
      clock.dataset.kind=hover===null?'selected':'hover'
      clock.textContent=(hover===null?'选中':'悬停')+' +'+M.time(i*50)+'　P1 '+M.time(d.samples.p1[i].ms)+
        '　P2 '+M.time(d.samples.p2[i].ms)
      toggle.textContent=delta?'隐藏差值曲线':'显示差值曲线'
      toggle.setAttribute('aria-pressed',String(delta))
      for(const k of order){
        if(!visible(k))continue
        const r=cards[k],unit=series[k][1]
        for(const side of ['p1','p2','delta']){
          const n=r.values[side][i],diff=side==='delta',v=r.readings[side]
          const gap=r.values.missing[side][i]
          v.dataset.missing=String(!!gap)
          v.textContent=(diff?'差值 ':side.toUpperCase()+' ')+(gap?'缺测':diff?signed(n)+' '+unit:M.measure(n,unit,3))
          v.title=gap||v.textContent
        }
        for(const c of [r.graph,r.delta]){
          if(c.hidden)continue
          c.dataset.frameIndex=String(selected)
          c.dataset.readIndex=String(i)
          c.title=clock.textContent+'　'+series[k][0]+'　'+Object.values(r.readings).map(v=>v.textContent).join('　')+
            (r.values.missing.delta[i]?'　'+r.values.missing.delta[i]:'')
          chart(c,r.values,end,selected,hover,c===r.delta)
        }
      }
    }
    layout()
    return {toggleDelta,update(i){selected=i;paint()},leave(){hover=null}}
  }
  function render(box,tools,d,open){
    const {M,create,button,details}=tools
    const {main,footer,message,root}=box
    const w=d.window,end=w.samples-1
    let index=0,timer=null
    const measure=(v,u)=>M.measure(v,u,3)
    const info=create(main,'p')
    info.textContent='首次实收目标 '+w.objects.join('、')+'　｜　P1 '+M.time(w.p1_start_ms)+
      '　｜　P2 '+M.time(w.p2_start_ms)+'　｜　共同观察 '+M.time(w.duration_ms)+' · '+w.samples+' 帧'
    const nav=create(main,'nav',null,'p2-window-tools')
    const headline=create(main,'section',null,'p2-window-grid')
    const maps=create(main,'section',null,'p2-window-grid')
    const readout=create(main,'section',null,'p2-window-grid')
    const cards={}
    for(const k of sides){
      const heading=create(headline,'strong')
      heading.style.color=colors[k]
      const canvas=create(maps,'canvas')
      canvas.setAttribute('aria-label',k.toUpperCase()+' 实测运动和录制轨迹')
      cards[k]={heading,canvas,text:create(readout,'div')}
    }
    const views=cameras(d,cards,maps,nav,main,{create,button})
    const curve=create(nav,'select')
    curve.setAttribute('aria-label','同窗实测曲线')
    for(const [k,[title,unit]] of Object.entries(series))curve.add(new Option(title+' · '+unit,k))
    const layer=create(nav,'select')
    layer.setAttribute('aria-label','轨迹叠加类型')
    let gpOption
    for(const [value,label] of [['own','本车实驶与 LP'],['actual','叠加 · 实驶轨迹'],
                               ['lp','叠加 · LP 轨迹'],['gp','GP 路线 · 缺证']]){
      const option=new Option(label,value)
      if(value==='gp')gpOption=option
      layer.add(option)
    }
    layer.onchange=()=>{
      draw()
      // Switching from a scrolled evidence panel must reveal both map canvases.
      main.scrollTop=0
    }
    const toggle=button(nav,'显示差值曲线',()=>plots.toggleDelta())
    const reading=create(nav,'output',null,'p2-window-reading')
    const area=create(main,'section',null,'p2-window-chart-area')
    const toolbar=create(area,'div',null,'p2-window-transport')
    const controls=create(toolbar,'nav',null,'p2-window-steps')
    function stop(){
      if(timer!==null)window.clearInterval(timer)
      timer=null;play.textContent='播放'
    }
    const play=button(controls,'播放',()=>{
      if(timer!==null){stop();return}
      if(index===end)index=0
      play.textContent='暂停'
      draw()
      timer=window.setInterval(()=>{
        if(!root.open||index===end){stop();return}
        index++;draw()
      },50)
    })
    const prev=button(controls,'上一帧',()=>seek(index-1))
    const slider=create(controls,'input')
    slider.type='range';slider.min=0;slider.max=end;slider.step=1
    slider.setAttribute('aria-label','同窗帧号')
    slider.oninput=()=>seek(Number(slider.value))
    const next=button(controls,'下一帧',()=>seek(index+1))
    function seek(i){stop();plots.leave();index=Math.max(0,Math.min(i,end));draw()}
    const tabsHost=window.t100CommonDecision?create(toolbar,'nav',null,'p2-window-tabs'):null
    const plots=motionCurves(area,tools,d,curve,toggle,seek,draw,toolbar)
    const comparison=tabsHost&&window.t100CommonDecision.mount({tabsHost,area,tools,d,
      seek,draw,curve,toggle,plots,routeAt,planAt,curveSamples})
    const focus=create(controls,'output')
    const evidence=create(main,'details',null,'p2-window-decisions')
    create(evidence,'summary','本帧 LD / LP 原始依据')
    const raw=create(evidence,'section',null,'p2-window-grid')
    for(const k of sides){
      const section=create(raw,'article')
      create(section,'strong',k.toUpperCase()+' · 决策来源')
      cards[k].raw=create(section,'pre')
    }
    const gpEvidence=create(main,'details',null,'p2-window-gp')
    create(gpEvidence,'summary','本帧 GP 路线原件与时刻')
    const gpRaw=create(gpEvidence,'section',null,'p2-window-grid')
    function showRoutes(gp){
      gpRaw.replaceChildren()
      if(!gpEvidence.open)return
      for(const k of sides){
        const article=create(gpRaw,'article')
        create(article,'strong',k.toUpperCase()+(k==='p1'?' · S 旁路压缩 CDR':' · route.json 原件'))
        const f=d.samples[k][index]
        create(article,'pre',JSON.stringify({run_id:k==='p1'?d.p1_id:d.run_id,ms:f.ms,
          issue:gp[k]?null:f.gp_issue||'路线原件或时刻缺证',route:gp[k]},null,2))
      }
    }
    gpEvidence.ontoggle=()=>draw()
    function deltaText(i,key){
      const n=difference(d,i,key)
      return '同刻差 P2−P1　'+(n===null?'缺测'+(key==='jerk'&&i===0?' · 首帧无窗内前值':''):
        signed(n)+' '+series[key][1])
    }
    function draw(){
      slider.value=index;prev.disabled=index===0;next.disabled=index===end
      focus.textContent='+'+M.time(index*50)
      const field=curve.value
      const gp=Object.fromEntries(sides.map(k=>[k,routeAt(d,k,index)]))
      const plans=Object.fromEntries(sides.map(k=>[k,planAt(d.samples[k][index])]))
      views.update(index,layer.value,gp,plans)
      const missing=sides.filter(k=>!gp[k])
      gpOption.disabled=missing.length===2
      gpOption.textContent=gpOption.label=gpOption.disabled?'GP 路线 · 缺证':
        missing.length?'GP 路线 · 仅 '+(gp.p1?'P1':'P2'):'叠加 · GP 路线'
      gpOption.title=missing.map(k=>k.toUpperCase()+' '+(d.samples[k][index].gp_issue||'路线原件或时刻缺证')).join('，')
      gpEvidence.hidden=layer.value!=='gp'&&!gpOption.disabled
      if(gpEvidence.hidden)gpEvidence.open=false
      showRoutes(gp)
      reading.textContent=deltaText(index,field)
      for(const k of sides){
        const card=cards[k],f=d.samples[k][index],plan=plans[k]
        card.heading.textContent=k.toUpperCase()+'.0.0 · '+M.time(f.ms)+' · '+measure(f[field],series[field][1])+
          '　原判 '+M.val(d[k+'_result'])
        card.raw.textContent=JSON.stringify({run_id:k==='p1'?d.p1_id:d.run_id,ms:f.ms,ld:f.ld??null,lp:f.lp??null},null,2)
        card.text.replaceChildren()
        for(const key of ['ld','lp']){
          const m=f[key],t=m?.source_ms
          const value=M.tick(t)&&t<=f.ms?
            [m.valid===false?'无效':M.state(m.state),m.reason,M.time(t)].filter(Boolean).join(' · '):'来源时间缺证'
          create(card.text,'p',key.toUpperCase()+'　'+value)
        }
        if(layer.value==='gp'){
          const r=gp[k]
          create(card.text,'small',r?'GP '+(k==='p1'?'旁路':'交付')+' · 来源 '+M.time(r.source_ms)+
            (k==='p1'?' · 观测 '+M.time(r.observed_ms):'')+' · 归档 '+M.time(r.committed_ms)+
            ' · '+r.points.length+' 点':'GP 缺证 · '+(f.gp_issue||'路线原件或时刻缺证'))
        }else create(card.text,'small',plan?'规划 '+M.time(plan.ms)+(layer.value==='actual'?' · 仅叠加实驶':
          ' · 已绘 '+plan.points.length+' / '+plan.total+' 点'):'无可展示的有效规划轨迹')
      }
      if(!comparison?.update(index))plots.update(index)
      message.textContent='位置 '+d.slot+' · 第 '+d.repeat+' 次 · C1.0.0　｜　P2 录制 '+M.time(d.samples.p2[index].ms)
    }
    create(main,'p','地图滚轮或 ± 键缩放，Home 复位。同区域和独立视角可拖动或用方向键平移。运动曲线、同类叠加按 P1 蓝实线、P2 橙虚线显示。紫线表示同刻差 P2−P1。白线是回放时刻，青色虚线是悬停预览。点击曲线定位，方向键逐帧查看。仅显示共同时间窗。本车视图以虚线标出 LP 抽样点，灰框为静态障碍物。GP 从归档帧起显示，P1 为同一任务最近的 S 旁路观测，P2 为本帧回执对应的交付路线。缺证侧不绘线。同窗不证明完整事件链。','p2-help')
    create(main,'h3','各自窗口统计 · 统计差按 P2 减 P1 计算')
    create(main,'p','两侧分别取最小值、次数或绝对峰值。点击单侧数值定位其原始时刻，两侧极值可能出现在不同帧。全程原判保持不变。','p2-help')
    const table=create(main,'table')
    const head=create(table,'tr')
    for(const k of ['指标','P1','P2','统计差 P2−P1','数值关系'])create(head,'th',k)
    for(const [name,label] of Object.entries(names)){
      const v=d.metrics[name]
      const tr=create(table,'tr')
      create(tr,'td',label+' '+(v.unit||''))
      for(const k of sides){
        const cell=create(tr,'td'),m=v[k]
        if(!Number.isFinite(m.value)){cell.textContent='缺测';continue}
        const idx=(m.ms-w[k+'_start_ms'])/50
        const btn=button(cell,m.value.toFixed(4),()=>{seek(idx);main.scrollTop=0})
        btn.disabled=!Number.isInteger(idx)||idx<0||idx>end
        btn.title=M.time(m.ms)+' · '+m.samples+' 个样本';btn.dataset.peak=k+'-'+name
      }
      create(tr,'td',signed(v.delta));create(tr,'td',M.val(v.comparison))
    }
    for(const note of d.limits)create(main,'p',note,'p2-help')
    details(main,'来源、版本与逐项复算依据',{P1:d.p1_id,P2:d.run_id,condition:d.cid,window:w,metrics:d.metrics,proof:d.proof})
    button(footer,'定位到 P2 原生回放',async()=>{
      const t=d.samples.p2[index].ms
      stop();root.close();await open(t)
    },'primary').dataset.windowReplay=d.run_id
    const resize=new ResizeObserver(()=>{if(root.open)draw()})
    resize.observe(main)
    root.addEventListener('close',()=>{stop();comparison?.dispose();views.cancel();resize.disconnect()},{once:true})
    draw()
  }
  async function show(tools,item,open){
    const box=tools.dialog('product-window-dialog','P1 与 P2 同窗观测 · 位置 '+item.slot,
      '依据两侧首次实收相同障碍物对齐。仅比较共同区间内可复算的物理量。')
    box.message.textContent='正在核对原始录制、车型、控制回执及共同窗口…'
    try{
      const data=await tools.request('/api/p2/window?run_id='+encodeURIComponent(item.run_id))
      if(!box.root.open)return
      if(data?.status!=='同窗观测'){
        box.message.textContent=data?.status||'缺证'
        tools.create(box.main,'p',data?.reason||'未取得共同观测窗，保留原判。')
        return
      }
      verify(data,item)
      render(box,tools,data,open)
    }catch(error){
      if(!box.root.open)return
      box.main.replaceChildren()
      box.message.textContent='同窗资料缺证'
      tools.create(box.main,'p',error.message)
    }
  }
  return {show,verify,curveSamples}
})()
