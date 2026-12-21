'use strict'

// Only mounted for a pair selected from the closed-loop recording list.
window.t100Comparison=(()=>{
  const sec=t=>Number.isFinite(t)?(t/1000).toFixed(2)+' s':'—'
  const names=['基线','候选'],colors=['#60aaff','#ffad60']
  const el=(parent,tag,label)=>{
    const n=document.createElement(tag)
    if(label!=null)n.textContent=label
    parent.append(n);return n
  }
  function button(p,label,click){const b=el(p,'button',label);b.onclick=click;return b}
  function menu(p,name,entries){
    const label=el(p,'label',name+' '),select=el(label,'select')
    select.setAttribute('aria-label',name)
    for(const [key,text] of entries)select.add(new Option(text,key))
    return select
  }
  function flag(parent,title,update){
    const label=el(parent,'label',title),input=el(label,'input')
    input.type='checkbox';input.onchange=update;return input
  }
  function path(ctx,values,px,py,side){
    ctx.beginPath();ctx.lineWidth=1.8;ctx.strokeStyle=colors[side]||'#71dec2'
    ctx.setLineDash(side===1?[6,3]:[])
    let move=true
    values.forEach((v,i)=>{
      if(!Number.isFinite(v)){move=true;return}
      ctx[move?'moveTo':'lineTo'](px(i),py(v));move=false
    })
    ctx.stroke();ctx.setLineDash([])
  }
  // Geographic overlay on the native top cameras. No candidate actors are copied.
  function overlay(view,scene,packets,kind){
    let canvas=view.querySelector('.pair-tracks')
    if(!canvas){canvas=el(view,'canvas');canvas.className='pair-tracks'}
    canvas.width=view.clientWidth;canvas.height=view.clientHeight
    if(!kind)return
    const ctx=canvas.getContext('2d'),cam=scene.cameraTop
    const scale=canvas.height/(cam.top-cam.bottom)
    const screen=([lon,lat])=>{
      const [x,y]=scene.hadmap.ct.lonlat2xyz(lon,lat,0)
      return [canvas.width/2+(x-cam.position.x)*scale,canvas.height/2-(y-cam.position.y)*scale]
    }
    packets.forEach((p,i)=>{
      const pts=p.status==='ok'&&(kind!=='trajectory'||p.frame?.plan_valid)&&p.native?.[kind]
      if(!pts||pts.length<2){
        ctx.fillStyle=colors[i];ctx.font='13px sans-serif'
        ctx.fillText(names[i]+'轨迹缺失',12,48+i*18);return
      }
      ctx.beginPath();ctx.setLineDash(i?[8,5]:[]);ctx.lineWidth=3;ctx.strokeStyle=colors[i]
      pts.forEach((pt,j)=>ctx[j?'lineTo':'moveTo'](...screen(pt)));ctx.stroke()
    })
  }
  async function mount({host,request,runs,seek,onView,onOrigin,error}){
    const {fields,lanes}=window.t100Analysis
    const route='/api/v2/compare?baseline='+runs[0].run_id+'&candidate='+runs[1].run_id
    let result=await request(route)
    const toolbar=el(host,'div');toolbar.className='pair-tools'
    const optionName=c=>(c.key==='task'?'':'场景事件 · ')+c.name+(c.reason?' · '+c.reason:'')
    const align=menu(toolbar,'对齐',result.choices.map(c=>[c.key,optionName(c)]))
    const camera=menu(toolbar,'视角联动',[['follow','分别跟车'],['area','同区域联动'],['free','独立视角']])
    const tracks=menu(toolbar,'叠加对比',[['actual_path','实际行驶轨迹'],['gp','GP 全局规划路线'],['trajectory','LP 局部规划轨迹'],['','关闭']])
    camera.onchange=()=>onView(true)
    tracks.onchange=()=>onView(false)
    const note=el(toolbar,'output')
    const tabs=el(host,'div');tabs.className='pair-tools'
    const panel=el(host,'div');panel.className='pair-panel'
    const motion=el(panel,'div'),decision=el(panel,'div'),avoid=el(panel,'div')
    const panels=[motion,decision,avoid]
    const current=()=>result.choices.find(c=>c.key===align.value)
    let now=0,rows=[],packets=[],page,epoch=0,solo
    const tabButtons=['运动曲线','决策对比','绕障明细'].map((name,i)=>button(tabs,name,()=>show(i)))
    const header=el(tabs,'span')
    header.textContent='蓝实线 基线 · 橙虚线 候选 · 差值为候选减基线'
    const delta=flag(tabs,'显示差值曲线',()=>draw())
    const only=flag(tabs,'仅看差异',()=>draw())
    const cfg=el(motion,'div');cfg.className='pair-tools'
    const metric=menu(cfg,'指标',Object.entries(fields).map(([k,v])=>[k,v[0]+' '+v[1]]))
    let keys=['speed','acceleration','jerk']
    button(cfg,'添加',()=>{if(!keys.includes(metric.value)){keys.push(metric.value);edit()}})
    const order=el(cfg,'span')
    const graph=el(motion,'canvas'),readout=el(motion,'output')
    const states=el(decision,'canvas'),diff=el(decision,'div'),details=el(decision,'div')
    details.className='pair-detail'
    function edit(){
      order.replaceChildren()
      keys.forEach((key,i)=>{
        button(order,fields[key][0]+(solo===key?' 还原':' 放大'),()=>{solo=solo===key?null:key;draw()})
        if(i)button(order,'↑',()=>{keys.splice(i-1,0,...keys.splice(i,1));edit()})
        button(order,'×',()=>{keys.splice(i,1);solo=null;edit()})
      })
      draw()
    }
    function show(i){
      panels.forEach((p,j)=>{p.hidden=i!==j;tabButtons[j].disabled=i===j})
      delta.parentElement.hidden=i!==0;only.parentElement.hidden=i!==1
      draw()
    }
    function local(t,i){return t-current().origins[i]}
    function jump(parent,label,t,i){
      const b=button(parent,label+' '+sec(t),()=>seek(local(t,i)))
      b.disabled=!!current().reason
    }
    function drill(){
      avoid.replaceChildren();avoid.className='pair-detail'
      result.avoidance.forEach((item,i)=>{
        const col=el(avoid,'section')
        el(col,'strong',names[i]+(item.incomplete?' · 数据缺失':''))
        if(item.nearest)jump(col,'整场最近 '+item.nearest.m.toFixed(3)+' m · #'+(item.nearest.object??'未知'),item.nearest.ms,i)
        else el(col,'p','整场净距缺失')
        if(!item.segments.length)el(col,'p','无可确认的绕障区间')
        item.segments.forEach((s,j)=>{
          const d=el(col,'details')
          el(d,'summary','第 '+(j+1)+' 段 · '+s.status)
          jump(d,'回放起点',s.start,i);jump(d,'末帧',s.end,i)
          if(s.nearest)jump(d,'最小净距 '+s.nearest.m.toFixed(3)+' m',s.nearest.ms,i)
          for(const [id,r] of Object.entries(s.objects))jump(d,'#'+id+' · '+r.m.toFixed(3)+' m',r.ms,i)
          el(d,'p','实驶 '+s.distance_m.toFixed(2)+' m · 增量 '+(s.extra_m==null?'缺少参考弧长':s.extra_m.toFixed(2)+' m'))
          if(s.max_lat)jump(d,'横向加速度峰值复算 '+s.max_lat.mps2.toFixed(3)+' m/s²',s.max_lat.ms,i)
          el(d,'p','已证实换侧 '+(s.switches.length||'暂无证据')+' · LP 周期耗时 '+(s.lp_ms.length?Math.max(...s.lp_ms.map(v=>v.value))+' ms 峰值':'缺失'))
          for(const r of s.switches)jump(d,r.side+' '+r.xy.map(x=>x.toFixed(2)).join(', '),r.ms,i)
          el(d,'small','达标待判定 · 未审定门限和波动')
        })
      })
    }
    function hover(row){
      const value=v=>Number.isFinite(v)?v.toFixed(3):'—'
      const prefix=row.sides.map((s,i)=>names[i]+' '+sec(s.t)+(s.status==='ok'?'':' '+s.status))
      readout.textContent=[...prefix,...keys.map(k=>fields[k][0]+' '+[...row.sides.map(s=>s.values[k]),row.delta[k]].map(value).join(' / ')+' '+fields[k][1])].join(' ｜ ')
    }
    const index=(canvas,e)=>Math.min(rows.length-1,Math.max(0,Math.round((e.offsetX-95)*(rows.length-1)/(canvas.width-110))))
    for(const c of [graph,states]){
      c.onclick=e=>{if(rows.length)seek(rows[index(c,e)].t)}
      c.onmousemove=e=>{if(rows.length&&c===graph)hover(rows[index(c,e)])}
      c.onmouseleave=()=>{const r=rows.find(r=>r.t===now);if(r)hover(r)}
    }
    function draw(){
      const row=rows.find(r=>r.t===now)
      if(!row||!avoid.hidden)return
      const curves=(solo?[solo]:keys).flatMap(k=>delta.checked?[[k,false],[k,true]]:[[k,false]])
      const canvas=motion.hidden?states:graph,h=motion.hidden?18:(solo?110:54)
      canvas.width=Math.max(310,panel.clientWidth-22)
      canvas.height=h*(motion.hidden?14:curves.length)+18
      const ctx=canvas.getContext('2d'),px=i=>95+(canvas.width-110)*i/Math.max(1,rows.length-1)
      ctx.font='12px sans-serif'
      if(!motion.hidden){
        hover(row)
        curves.forEach(([k,change],j)=>{
          const series=change?[rows.map(r=>r.delta[k])]:names.map((_,i)=>rows.map(r=>r.sides[i].values[k]))
          const all=series.flat().filter(Number.isFinite),lo=Math.min(...all),hi=Math.max(...all)
          const py=v=>h*j+h-8-(v-lo)*(h-16)/(hi-lo||1)
          ctx.fillStyle='#d2dce4';ctx.fillText((change?'Δ ':'')+fields[k][0],0,h*j+15)
          ctx.fillText(all.length?fields[k][1]:'缺失',0,h*j+32)
          series.forEach((vs,i)=>path(ctx,vs,px,py,change?2:i))
        })
      }else{
        diff.replaceChildren()
        lanes.forEach((label,k)=>{
          const [x,y]=row.sides.map(s=>s.states[k])
          if(!only.checked||x==null||y==null||x!==y)
            el(diff,'span',label+' '+(x??'缺失')+' / '+(y??'缺失')+' ｜ ')
          names.forEach((name,i)=>{
            const top=(k*2+i)*h
            ctx.fillStyle=colors[i];ctx.fillText(label+' '+name,0,top+13)
            let last
            rows.forEach((r,j)=>{
              const v=r.sides[i].states[k],other=r.sides[1-i].states[k]
              ctx.fillStyle=v==null?'#555962':v!==other?'#895831':i?'#5c422b':'#234b73'
              if(!only.checked||v==null||v!==other){
                ctx.fillRect(px(j),top,Math.max(1,px(1)-px(0)),h-1)
                if(v!==last){ctx.fillStyle='#fff';ctx.fillText(String(v??'缺失'),px(j),top+13)}
              }
              last=v
            })
          })
        })
        for(const pair of rows[0].transitions||[]){
          if(only.checked&&pair.delta_ms===0)continue
          const d=pair.delta_ms
          const text=d==null?pair.reason:d===0?'相同':(d<0?'提前':'延后')+sec(Math.abs(d))
          button(diff,lanes[pair.lane]+' '+pair.value+' · '+text,()=>seek(pair.t))
        }
        details.replaceChildren()
        packets.forEach((p,i)=>{
          const col=el(details,'details')
          el(col,'summary',names[i]+' '+sec(row.sides[i].t)+' · 输入、条件、参数、输出和原始消息')
          col.ontoggle=()=>{
            if(!col.open||col.children.length>1)return
            const f=p.frame
            el(col,'pre',f?JSON.stringify({感知:f.observation,事件:f.world?.events,约束:f.constraints,
              决策:f.outputs,控制请求:f.outputs?.tracker,实际应用:f.control,实速:f.speed,原始消息:f.wire},null,2):'数据缺失')
          }
        })
      }
      ctx.fillStyle='#fff';ctx.fillRect(px(rows.indexOf(row)),0,1,canvas.height-15)
      ctx.fillText(sec(rows[0].t),95,canvas.height-3);ctx.fillText(sec(rows.at(-1).t),canvas.width-72,canvas.height-3)
    }
    function frame(time,samples){
      now=time;packets=samples
      if(current().reason)return
      const start=Math.max(-Math.max(...current().origins),Math.floor(time/5000)*5000-2500)
      if(page===start){draw();return}
      const key=++epoch
      page=start
      request(route+'&anchor='+encodeURIComponent(align.value)+'&start='+start+'&end='+(start+9950)).then(data=>{
        if(key!==epoch)return
        rows=data.rows;draw()
      }).catch(e=>{if(key===epoch){page=null;error(e)}})
    }
    function reset(){
      ++epoch;page=null;rows=[]
      graph.width=states.width=0;diff.replaceChildren();details.replaceChildren();readout.textContent=''
      note.textContent=current().reason||('相对零点 '+current().origins.map(sec).join(' / ')+(result.changes.length?' · 自定义差异 '+result.changes.length+' 项':''))
      drill();onOrigin(current())
    }
    const observer=new ResizeObserver(draw)
    observer.observe(panel)
    align.onchange=reset
    if(['pilot','formal','platform_check'].includes(runs[0].mode)&&result.choices[1])align.value=result.choices[1].key
    edit();show(0)
    let refreshed=performance.now()
    async function refresh(latest){
      if(performance.now()-refreshed<4000)return
      refreshed=performance.now()
      const updated=await request(route)
      if(!toolbar.isConnected)return
      const old=current(),key=align.value
      result=updated
      align.replaceChildren(...result.choices.map(c=>new Option(optionName(c),c.key)))
      align.value=key
      if(!current()){
        result.choices.push({...old,reason:'事件证据已失效'})
        align.add(new Option(old.name,key));align.value=key
      }
      if(old.reason!==current().reason||String(old.origins)!==String(current().origins))reset()
      else {
        drill()
        if(rows.some(r=>r.sides.some((s,i)=>s.status==='尚未录制'&&s.t<=latest[i].last_ms))){
          page=null;frame(now,packets)
        }
      }
    }
    return {reset,frame,refresh,origin:current,camera,tracks,dispose(){observer.disconnect();epoch++;host.replaceChildren()}}
  }
  return {mount,overlay}
})()
