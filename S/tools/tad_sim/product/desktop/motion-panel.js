'use strict'

// The analysis window already has one row per expected step, including damaged slots.
// Never generate values, fill gaps with neighbouring samples, or infer event links.
window.t100ProductMotion=(()=>{
  const stamp=n=>Number.isSafeInteger(n)&&n>=0
  const labels={frame:'整拍缺失或身份不符',absent:'未记录施加指令',initial:'初始拍没有施加来源',
    unbound:'施加来源时刻缺测',invalid:'施加来源时刻无效'}
  const present=r=>r?.motion?.present===true
  const available=(r,k)=>present(r)&&Number.isFinite(r.values[k])
  const reason=r=>labels[r.motion?.state]||'来源缺证'
  const source=r=>present(r)&&r.motion.state==='bound'&&available(r,'applied_age')?
    r.motion.source_ms:null

  function checked(page,run,start,end,step){
    const rows=page?.rows
    if(page?.run_id!==run||page?.step!==step||!stamp(step)||!step||!Array.isArray(rows)||!rows.length||
       rows.length>400||rows.at(-1)?.t!==end||rows.some((r,i)=>!stamp(r?.t)||r.t!==start+i*step||
         !r.motion||!r.values||!Array.isArray(r.states)||r.states.length!==7||!Array.isArray(r.marks)))
      throw Error('运动分析窗口的运行号、时刻或帧数不符')
    for(const r of rows){
      const s=r.motion.source_ms
      if(!present(r)){
        if(Object.keys(r.values).length||r.states.slice(1).some(v=>v!=null))
          throw Error('缺帧位置存在无来源曲线或状态')
      }else if(r.motion.state==='bound'){
        if(!stamp(s)||s>=r.t||s%step||r.values.applied_age!==r.t-s)
          throw Error('施加来源与当前时刻不符')
      }else if(s!=null||r.values.applied_age!=null)throw Error('缺少原始时刻却提供了施加来源')
    }
    return rows
  }

  // Known gaps in the active window never receive a jump. A GP source can
  // precede this window. Verify that exact row only when its link is used.
  function laneTarget(rows,at,step){
    if(!stamp(at)||!stamp(step)||!step||at%step||!rows.length||at>rows.at(-1).t)return false
    if(at<rows[0].t)return null
    return rows.some(r=>r.t===at&&present(r))
  }

  async function followLane(rows,run,at,step,load,current,seek,fail){
    try{
      let ok=laneTarget(rows,at,step)
      if(ok===null)ok=present(checked(await load(at),run,at,at,step)[0])
      if(!current())return
      if(ok)return seek(at)
      fail('来源帧缺失或身份不符，无法定位')
    }catch(e){if(current())fail(e.message)}
  }

  function gaps(rows,step,tracks,shown,fields){
    const parts=[]
    function group(key,name,problem){
      let i=0
      while(i<rows.length){
        const why=problem(rows[i])
        if(!why){i++;continue}
        let j=i
        while(j+1<rows.length&&rows[j+1].t===rows[j].t+step&&problem(rows[j+1])===why)j++
        const edge=(n,t)=>present(rows[n])&&rows[n].t===t&&!problem(rows[n])?t:null
        const first=rows[i].t,last=rows[j].t
        parts.push({key,name,first,last,why,count:j-i+1,inside:present(rows[i])&&present(rows[j]),
          before:edge(i-1,first-step),after:edge(j+1,last+step)})
        i=j+1
      }
    }
    group('frame','录制帧',r=>present(r)?null:(r.gaps?.frame||r.gaps?.product||r.gaps?.motion||labels.frame))
    tracks.forEach((name,i)=>{
      // An empty scene-event lane is not evidence of a missing frame.
      if(i&&name)group('lane-'+i,name,r=>present(r)&&r.states[i]==null?'无有效状态记录':null)
    })
    for(const k of shown){
      group(k,fields[k][0],r=>present(r)&&!available(r,k)?
        (k==='applied_age'?reason(r):k==='jerk'?'无连续同上下文加速度':'该通道无有效采样'):null)
    }
    return parts.sort((a,b)=>a.first-b.first||a.last-b.last)
  }

  function hint(row,sec){
    const at=source(row)
    return at==null?reason(row):'实加来源 '+sec(at)
  }

  function mount(parent,el,button,seek,sec){
    const root=el(parent,'details')
    root.className='p2-motion-gaps'
    const title=el(root,'summary'),status=el(root,'div'),menu=el(root,'select')
    menu.style.width='100%'
    menu.setAttribute('aria-label','当前时间窗缺测区间')
    const detail=el(root,'small'),links=el(root,'div')
    el(root,'small','只统计当前时间窗内可见的模块与曲线。时差按 S 记录的施加拍减来源拍计算，无法据此判定执行延迟。')
    let segments=[],batch,signature
    function jump(host,label,t,kind){
      const go=button(host,label+' '+sec(t),()=>seek(t))
      go.dataset.jump=kind
      go.dataset.at=String(t)
    }
    function choose(){
      const item=segments[menu.selectedIndex]
      links.replaceChildren()
      detail.textContent=''
      if(!item)return
      detail.textContent=item.name+' · '+item.count+' 拍 · '+item.why
      if(item.before!=null)jump(links,'前一有效拍',item.before,'before')
      if(item.inside){
        jump(links,'缺测首拍',item.first,'first')
        if(item.last!==item.first)jump(links,'缺测末拍',item.last,'last')
      }
      if(item.after!=null)jump(links,'后一有效拍',item.after,'after')
    }
    menu.onchange=choose
    return (rows,step,tracks,shown,fields,now,canvas)=>{
      const row=rows.find(r=>r.t===now)
      Object.assign(root.dataset,{ms:String(now),state:row?.motion?.state||'outside'})
      Object.assign(canvas.dataset,{start:String(rows[0]?.t??-1),step:String(step),count:String(rows.length)})
      status.replaceChildren()
      if(row){
        const at=source(row)
        el(status,'small','查看 '+sec(now)+' · '+hint(row,sec))
        if(at!=null&&rows.some(r=>r.t===at&&present(r)))jump(status,'定位施加来源',at,'source')
      }else el(status,'small','查看时刻在当前时间窗外')
      const key=JSON.stringify([step,tracks,shown])
      if(batch!==rows||key!==signature){
        batch=rows;signature=key
        const selected=menu.value
        segments=gaps(rows,step,tracks,shown,fields)
        menu.replaceChildren()
        menu.hidden=!segments.length
        for(const item of segments){
          const range=sec(item.first)+(item.last===item.first?'':' 至 '+sec(item.last))
          const opt=el(menu,'option',item.name+' · '+range)
          opt.value=item.key+'@'+item.first
          opt.dataset.key=item.key
          opt.dataset.first=String(item.first)
          opt.dataset.last=String(item.last)
          if(opt.value===selected)opt.selected=true
        }
        choose()
      }
      title.textContent='本窗缺测 · '+segments.length+' 段'+(row&&source(row)==null?' · '+reason(row):'')
    }
  }

  // A narrow neutral bar sits below the data plot, leaving every other series untouched.
  function strip(ctx,rows,xAt,key,y){
    ctx.save();ctx.fillStyle='#95a3b2'
    rows.forEach((r,i)=>{
      if(!available(r,key))ctx.fillRect(xAt(i),y,Math.max(1,xAt(i+1)-xAt(i)),1)
    })
    ctx.restore()
  }
  return Object.freeze({checked,gaps,hint,mount,strip,present,laneTarget,followLane})
})()
