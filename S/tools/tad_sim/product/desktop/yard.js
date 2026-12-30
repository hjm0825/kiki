'use strict'

// Supplement the native TAD camera only with published geometry. This layer
// never changes map readiness, actor state or any algorithm input.
window.t100ProductYard = (() => {
  const cache=new Map()
  async function open(bundle,read){
    if(cache.has(bundle))return
    try{
      const data=await read('/api/p2/site?bundle_id='+encodeURIComponent(bundle))
      if(data.bundle_id!==bundle||!Array.isArray(data.roads)||!Array.isArray(data.buildings))
        throw Error('地图叠加层标识或几何缺证')
      cache.set(bundle,data)
    }catch(error){cache.set(bundle,{issue:error.message})}
  }
  function draw(context,local,scale,snapshot,frame,on,describe){
    const {canvas}=context
    const data=cache.get(snapshot.bundle_id)
    canvas.dataset.surfaces='0'
    if(!data||data.issue){describe('base','道路补充信息缺失 · '+(data?.issue||'未载入'));return}
    describe('base','地图 '+data.bundle_id.slice(0,10)+' · '+data.roads.length+' 段 / '+data.buildings.length+
      ' 处建筑'+(data.issues.length?' · '+data.issues.length+' 项缺失':''))
    if(!on('base'))return
    const w=canvas.width,h=canvas.height
    const visible=path=>path.some(([x,y])=>x>=-24&&x<w+24&&y>=-24&&y<h+24)||
      path.some((a,i)=>i>0&&Math.min(a[0],path[i-1][0])<w&&Math.max(a[0],path[i-1][0])>=0&&
        Math.min(a[1],path[i-1][1])<h&&Math.max(a[1],path[i-1][1])>=0)
    const path=(pts,closed=false)=>{
      context.beginPath()
      for(let i=0;i<pts.length;i++)context[i?'lineTo':'moveTo'](...pts[i])
      if(closed)context.closePath()
    }
    context.save()
    context.lineJoin='round'
    for(const b of data.buildings){
      const pts=b.points.map(local)
      if(!visible(pts))continue
      path(pts,true)
      context.lineWidth=1
      context.fillStyle='#304961b8';context.fill()
      context.strokeStyle='#7293ac';context.stroke()
      context.save();context.clip()
      context.strokeStyle='#61829855'
      for(let x=-h;x<w;x+=11){context.beginPath();context.moveTo(x,0);context.lineTo(x+h,h);context.stroke()}
      context.restore()
    }
    let surfaces=0
    for(const road of data.roads){
      const left=road.left.map(local), right=road.right.map(local)
      if(!visible(left)&&!visible(right))continue
      surfaces++
      if(!road.junction){
        context.strokeStyle='#a5bed2b0';context.lineWidth=Math.max(1,Math.min(2.5,scale*.07))
        path(left);context.stroke()
        path(right);context.stroke()
      }
      for(const stripe of road.marks){
        const pts=stripe.points.map(local)
        const parts=stripe.kind.split(' ')
        for(let j=0;j<parts.length;j++){
          const shifted=parts.length===1?pts:pts.map(([x,y],i)=>{
            const a=pts[Math.max(0,i-1)],b=pts[Math.min(pts.length-1,i+1)]
            const angle=Math.atan2(b[1]-a[1],b[0]-a[0])
            return [x+Math.sin(angle)*scale*(.5-j)*.25,y-Math.cos(angle)*scale*(.5-j)*.25]
          })
          context.setLineDash(parts[j]==='broken'?[Math.max(3,1.6*scale),Math.max(2,1.25*scale)]:[])
          context.strokeStyle='#e4edf0cb';context.lineWidth=Math.max(1,Math.min(3,scale*.12))
          path(shifted);context.stroke();context.setLineDash([])
        }
      }
    }
    canvas.dataset.surfaces=String(surfaces)
    // A neutral signal icon means a controlled junction. No phase is inferred.
    for(const signal of data.controls){
      const [x,y]=local(signal.point)
      if(x<0||x>w||y<0||y>h)continue
      context.fillStyle='#122335';context.fillRect(x-5,y-12,10,24)
      context.strokeStyle='#91adc4';context.lineWidth=1;context.strokeRect(x-5,y-12,10,24)
      for(const offset of [-7,0,7]){
        context.fillStyle='#b9ccd9';context.beginPath();context.arc(x,y+offset,2.1,0,2*Math.PI);context.fill()
      }
    }
    context.restore()
  }
  function candidate(context,local,frame){
    const route=frame?.p2?.product?.reroute
    if(!route||route.state!=='pending'||route.expires_ms<=frame.sim_ms)return
    const key=document.querySelector('#product-intervention')?.dataset.candidate
    if(key!==JSON.stringify([route.candidate_id,route.revision]))return
    const points=route.candidate?.points
    if(!Array.isArray(points)||points.length<2||points.some(p=>!Array.isArray(p)||p.length<2||
      !p.slice(0,2).every(Number.isFinite)))return
    context.save()
    context.strokeStyle='#ff9f3f';context.lineWidth=3;context.setLineDash([9,5]);context.beginPath()
    points.forEach((p,i)=>context[i?'lineTo':'moveTo'](...local(p)))
    context.stroke();context.restore()
  }
  return {open,draw,candidate}
})()
