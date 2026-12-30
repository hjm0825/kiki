'use strict'

// The on-screen assessment and the terminal state come from different records.
window.t100Archive=(()=>{
  const m=()=>window.t100ProductModel
  function control(f){
    const v=m(),r=f?.receipt,c=f?.command,a=f?.applied
    const num=n=>Number.isFinite(n)?String(Number(n.toPrecision(6))):'缺测'
    const shown=f?.receipt_bound===true&&r?.accepted===true&&r?.header?.stamp_ms===f.ms
    const stopped=!shown||typeof r.stopped!=='boolean'?'缺测':r.stopped?'已停稳':'未停稳'
    return ['实速 '+num(f?.speed)+' m/s · C1 回执 '+stopped,
      '本拍指令 · 油门 '+num(c?.throttle)+' · 制动 '+num(c?.brake),
      '实际施加 · 来源 '+v.time(a?.source_ms)+' · 油门 '+num(a?.throttle)+' · 制动 '+num(a?.brake),
      '地图 X '+v.measure(f?.x,'m',3)+' · Y '+v.measure(f?.y,'m',3)+' · 航向 '+v.measure(f?.yaw,'rad',3)].join('\n')
  }
  function bound(run){
    const r=run?.report_result,meta=m().info(run)
    if(!meta||!r||!meta.acceptance||run.condition_issue||run.status!=='complete'||
       !meta.complete||r.run_id!==run.run_id||r.slot!==meta.slot||typeof r.passed!=='boolean'||
       !m().tick(r.at_ms)||r.at_ms%50||r.at_ms<run.first_ms||r.at_ms>run.last_ms)return null
    return r
  }
  function focus(run){
    const v=m(),p=v.info(run),r=run?.report_focus
    if(!p||!r||run.condition_issue||run.status!=='complete'||p.complete!==true||
       r.run_id!==run.run_id||!r.run_id||!r.condition_hash||
       ['slot','case_id','repeat','condition_hash'].some(k=>r[k]==null||r[k]!==p[k])||
       ![run.first_ms,r.at_ms,run.last_ms].every(t=>v.tick(t)&&t%50===0)||
       r.at_ms<run.first_ms||r.at_ms>run.last_ms||
       run.report_result&&bound(run)?.at_ms!==r.at_ms)return null
    return r.at_ms
  }
  function label(run){
    const r=run?.review_result
    if(r&&run.engineering===true&&m().info(run)?.acceptance===false&&r.passed===false&&!run.report_result&&
       focus(run)!==null&&['run_id','slot','case_id','condition_hash','repeat','at_ms'].every(k=>r[k]===run.report_focus[k])&&
       ['工程实录 · 缺证','工程实录 · 失败','工程实录 · 安全违规','工程实录 · 未触发','工程实录 · 符合'].includes(r.verdict))
      return r.verdict.replace('工程实录','工程复算')
    const result=bound(run)
    if(!result)return ''
    return result.passed&&result.verdict==='符合'?'报告符合':result.passed||result.verdict==='符合'?
      '报告缺证':'报告'+result.verdict
  }
  function explain(item){
    const focus=item.focus_frame
    if(!focus||focus.run_id!==item.run_id||focus.ms!==item.at_ms)return ''
    const loc=focus.localization
    if(item.safety?.observed===true&&loc?.result==='verified_switch'&&loc.source_ms===focus.ms&&
       loc.confirmed?.rolling===false&&loc.confirmed?.context?.task===item.run_id&&
       focus.receipt_bound&&focus.receipt?.accepted===true&&focus.receipt.stopped===true&&
       focus.command?.throttle>0&&focus.command?.brake===0&&focus.speed===0)
      return '定位切换确认帧应保持制动。车辆实速为 0，C1 已回报停稳，但本拍指令已给油且制动为 0。'
    return ''
  }
  function failure(item){
    return Object.entries(item.metrics||{}).filter(([,x])=>x?.verdict==='失败'&&!x.reference)
      .map(([name,x])=>[name==='wait'?'等待时长':name,m().val(x.value),x.unit,'· 冻结门限',
        x.direction==='lower'?'≤':'≥',m().val(x.limit),x.unit].join(' ')).join('\n')
  }
  function detail(proof,item){
    const f=item.focus_frame
    if(!f||f.run_id!==item.run_id||f.ms!==item.at_ms)return
    const note=explain(item),alert=failure(item)
    const box=document.createElement('div')
    box.className='p2-observation'
    box.dataset.focus=String(f.ms)
    if(note||alert){
      const strong=document.createElement('strong')
      strong.textContent=note||alert
      box.append(strong)
    }
    const text=document.createElement('p')
    text.textContent=m().time(f.ms)+' · '+control(f)
    box.append(text)
    proof.prepend(box)
  }
  function pages(records,query,filter,from,size,select){
    const q=query.trim().toLowerCase()
    const all=records.filter(x=>(filter===0||(filter===1?!x.issue:!!x.issue))&&
      (!q||(/^#\d+$/.test(q)?String(x.item.slot)===q.slice(1):select(x).toLowerCase().includes(q))))
    const count=Math.max(1,Math.ceil(all.length/size))
    const page=Math.max(0,Math.min(from,count-1))
    return {count,page,total:all.length,records:all.slice(page*size,page*size+size)}
  }
  function planRows(conditions,records){
    const bySlot=new Map()
    for(const row of records){
      if(row.item.layer==='新增'||row.item.supplement||row.item.scope_issue||
         m().info(row.r)?.layer==='新增')continue
      const key=row.item.slot
      if(!bySlot.has(key))bySlot.set(key,[])
      bySlot.get(key).push(row)
    }
    const positions=[]
    for(const c of conditions)for(const [i,slot] of c.slots.entries()){
      const hits=bySlot.get(slot)||[]
      const ref=hits.length===1&&hits[0]
      const match=ref&&c.cid&&c.cid===ref.item.condition_hash&&c.id===ref.item.case_id&&
        ref.item.repeat===i+1&&!ref.item.condition_issue
      const note=!hits.length?'未列入本批':hits.length!==1?'同位多条，请在批次核对':
        !match?'条件或版本不符':ref.verdict
      const run=match&&!ref.error&&ref.item.complete===true?ref.r:null
      positions.push({item:{slot},c,repeat:i+1,note,run,issue:!run,
        title:match?[ref.item.reason,ref.item.run_id].filter(Boolean).join(' · '):''})
    }
    return positions.sort((a,b)=>a.item.slot-b.item.slot)
  }
  function pager(nav,draw,ends=false){
    const append=(tag,text)=>{
      const el=document.createElement(tag)
      el.textContent=text
      nav.append(el)
      return el
    }
    let page=0
    const first=ends&&append('button','首页')
    const prior=append('button','上一页'),info=append('output',''),next=append('button','下一页')
    const last=ends&&append('button','末页')
    const size=append('select','')
    size.setAttribute('aria-label','每页记录数')
    for(const n of [25,50,100])size.add(new Option(n+' 条 / 页',String(n)))
    prior.onclick=()=>{page--;draw()}
    next.onclick=()=>{page++;draw()}
    const reset=()=>{page=0;draw()}
    size.onchange=reset
    if(ends){first.onclick=reset;last.onclick=()=>{page=Number.MAX_SAFE_INTEGER;draw()}}
    return {reset,visible(records,query,filter,select){
      const result=pages(records,query,filter,page,Number(size.value),select)
      page=result.page
      prior.disabled=page===0
      next.disabled=page===result.count-1
      if(ends){first.disabled=prior.disabled;last.disabled=next.disabled}
      info.textContent=(page+1)+' / '+result.count+' 页 · '+result.total+' 条'
      return result.records
    }}
  }
  return {control,focus,planRows,label,detail,pages,pager,explain,failure,bound}
})()
