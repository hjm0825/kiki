'use strict'

// Strictly read-only. Every timestamp links to the same measured engineering recording.
window.t100FollowReview=(()=>{
  const first={'Q22.3':1891,'Q22.4':1930,'Q22.5':1954,'Q22.6':1981}
  const tick=ms=>Number.isSafeInteger(ms)&&ms>=0&&ms<=90000&&ms%50===0
  const hash=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)
  const close=(x,y)=>Number.isFinite(x)&&Number.isFinite(y)&&Math.abs(x-y)<=1e-8
  function check(ok){
    if(!ok)throw Error('跟车时序、车辆、原件或评估信息不一致')
  }
  function equal(x,y){
    if(x===y)return true
    if(!x||!y||typeof x!=='object'||typeof y!=='object'||Array.isArray(x)!==Array.isArray(y))return false
    const keys=Object.keys(x)
    return keys.length===Object.keys(y).length&&keys.every(k=>Object.hasOwn(y,k)&&equal(x[k],y[k]))
  }
  function verify(data,run,item,meta){
    const d=data,w=d.window,p=d.proof,rows=d.samples,events=item.obligations?.events
    const review=item.evidence?.review
    check(d.scope==='engineering_follow_only'&&d.passed===false&&d.acceptance===false&&
      /^[0-9a-f]{32}$/.test(d.run_id)&&d.run_id===run.run_id&&d.run_id===item.run_id&&
      run.status==='complete'&&run.engineering===true&&run.follow_review===true&&
      run.first_ms===0&&run.last_ms===90000&&d.last_ms===90000&&d.step_ms===50&&
      meta?.acceptance===false&&meta.complete===true&&meta.version==='P2.0.0'&&
      meta.controller_version==='C1.0.0'&&meta.variant==='S04'&&meta.layer==='核心'&&
      d.build===meta.build&&hash(d.build)&&d.ego===meta.ego&&d.ego===run.ego&&d.ego==='Ego_001'&&
      item.complete===true&&item.passed===false&&item.engineering===true&&item.recomputed===true&&
      !item.scope_issue&&!item.condition_issue&&!item.receipt_issue&&!run.condition_issue&&
      item.verdict===d.verdict&&item.reason===d.reason&&tick(d.at_ms)&&item.at_ms===d.at_ms&&
      ['slot','repeat','case_id','condition_hash'].every(k=>d[k]!=null&&d[k]===item[k]&&d[k]===meta[k])&&
      Object.hasOwn(first,d.clause)&&[1,2,3].includes(d.repeat)&&d.slot===first[d.clause]+d.repeat-1&&
      review?.mode==='engineering-only'&&p.freeze===review.freeze_sha256&&
      [p.freeze,p.case,p.dispatch,p.permit,p.reviewer,p.presentation,d.condition_hash].every(hash)&&
      p.reviewer===review.sources['traffic_window.py']&&p.case===review.case_sha256&&
      equal(p.archive,item.evidence.archive)&&['history.db','sdk.blocks','diagnostics.blocks','audit.json',
        'trigger.json','manifest.json','sdk-members.json','route.json','sdk-execution.json'].every(k=>hash(p.archive[k])))
    const a=d.audit
    check(a.ok===true&&a.checked_frames===1801&&a.native_frames===1801&&a.accepted_frames===1801&&
      a.tracking_frames===1800&&a.applied_pairs===1800&&a.unconfirmed_frames===0&&a.issues.length===0&&
      d.outcome.status==='observed_follow'&&d.outcome.reason==='follow_window_complete'&&
      ['collision','measured_stop','arrived'].every(k=>d.outcome[k]===false)&&
      w.frames===1801&&w.observed_ms===90000&&w.tail_ms===10000&&w.follow_samples===1800&&
      w.first_follow_ms===50&&w.leader===events.leader&&w.distance_trigger_ms===events.distance_trigger_ms&&
      [40000,40050].includes(w.distance_trigger_ms)&&equal(w,events.timed_follow)&&equal(w.changes,events.speed_changes)&&
      w.changes.length===(d.clause==='Q22.6'?6:1)&&d.segments.length===w.changes.length&&
      w.cruise_limit_mps===1.2&&w.road_limit_mps===1.5&&
      (w.stable_since_ms===null||tick(w.stable_since_ms)&&w.stable_since_ms<=80000)&&
      Array.isArray(rows)&&rows.length===1801)
    for(const [i,r] of rows.entries()){
      check(Array.isArray(r)&&r.length===4&&r.every(Number.isFinite)&&r[0]>0&&r[0]<=1.5&&
        r[1]>=0&&r[1]<=1.5&&r[2]>=.1&&(!i||close(r[3],20*(r[1]-rows[i-1][1]))))
    }
    const tail=rows.slice(-201)
    const mean=k=>tail.reduce((sum,x)=>sum+x[k],0)/tail.length
    const spread=k=>Math.sqrt(tail.reduce((sum,x)=>sum+(x[k]-mean(k))**2,0)/tail.length)
    check(close(rows[0][2],5)&&rows[0][1]===0&&w.final_lead_mps===rows[1800][0]&&
      close(w.min_gap_m,Math.min(...rows.map(x=>x[2])))&&close(w.max_gap_m,Math.max(...rows.map(x=>x[2])))&&
      close(w.max_speed_mps,Math.max(...rows.map(x=>x[1])))&&close(w.tail_mean_gap_m,mean(2))&&
      close(w.tail_mean_speed_mps,mean(1))&&close(w.tail_gap_std_m,spread(2))&&close(w.tail_speed_std_mps,spread(1))&&
      close(w.tail_speed_error_max_mps,Math.max(...tail.map(x=>Math.abs(x[1]-w.final_lead_mps)))))
    function motion(s,ms){
      check(tick(ms)&&s.ms===ms&&s.seq===ms/50+1&&Number.isSafeInteger(s.grant)&&s.grant>0&&
        [s.lead_mps,s.ego_mps,s.gap_m,s.accel_mps2].every((v,i)=>v===rows[ms/50][i])&&
        [s.target_mps,s.brake,s.throttle].every(Number.isFinite)&&s.target_mps>0&&s.target_mps<=1.5&&
        s.brake>=0&&s.brake<=1&&s.throttle>=0&&s.throttle<=1&&!(s.throttle&&s.brake))
    }
    function pair(v,ms){
      motion(v.command,ms)
      motion(v.observed,ms+50)
      const r=v.delivery
      check(r.source_ms===ms&&r.received_ms===ms+50&&r.request_sequence===v.command.seq&&
        r.brake===v.command.brake&&r.throttle===v.command.throttle)
    }
    for(const [i,c] of w.changes.entries()){
      const x=d.segments[i],end=w.changes[i+1]?.ms??90050
      check(tick(c.ms)&&tick(c.end_ms)&&c.ms<=c.end_ms&&c.end_ms<end&&c.until_exclusive_ms===end&&
        c.sign===Math.sign(c.to_mps-c.from_mps)&&Math.abs(c.sign)===1&&
        (i?c.ms>w.changes[i-1].ms:c.ms===w.distance_trigger_ms+50))
      motion(x.prior,c.ms-50)
      motion(x.onset,c.ms)
      check(x.prior.lead_mps===c.from_mps&&c.sign*(x.onset.lead_mps-c.from_mps)>0&&
        close(rows[c.end_ms/50][0],c.to_mps)&&x.prior.ego_mps===c.before_mps&&
        c.already===(x.prior.accel_mps2*c.sign>0)&&c.simultaneous===(x.onset.accel_mps2*c.sign>0))
      if(c.response_ms!==null){
        check(tick(c.response_ms)&&c.response_ms>=c.ms&&c.applied_ms===c.response_ms+50&&c.applied_ms<end&&
          c.decision_lag_ms===c.response_ms-c.ms&&c.lag_ms===c.applied_ms-c.ms&&x.strengthening===null)
        pair(x,c.response_ms)
        check(x.command.target_mps===c.target_mps&&x.command.grant===c.grant&&x.command.seq===c.receipt_sequence&&
          c.sign*(x.command.target_mps-x.prior.target_mps)>0&&x.command.ego_mps===c.speed_before_mps&&
          x.observed.ego_mps===c.speed_after_mps&&c.sign*(x.observed.ego_mps-x.command.ego_mps)>0&&
          c.sign*x.command.accel_mps2<=0&&c.sign*x.observed.accel_mps2>0)
      }else{
        check([c.applied_ms,c.lag_ms,c.decision_lag_ms,x.command,x.observed,x.delivery].every(v=>v===null))
        const v=x.strengthening
        if(v!==null){
          check(v.scope==='observed_brake_increase'&&['Q22.3','Q22.4'].includes(d.clause)&&
            c.already&&c.sign===-1&&v.measured_lag_ms===100&&equal(v.before,x.prior)&&equal(v.onset,x.onset))
          pair(v,c.ms+50)
          const a=v.onset,b=v.command,z=v.observed,r=v.comparison
          const delta=.05*(a.lead_mps-v.before.lead_mps)
          const ref=b.target_mps-.6*delta
          const error=ref-b.ego_mps
          const integral=(-a.brake/2-.55*(a.target_mps-a.ego_mps))/.25
          const brake=-2*(.55*error+.25*(integral+.05*error))
          check(r.scope==='same_terminal_ramp_one_step'&&r.kp===.55&&r.ki===.25&&delta<0&&
            b.brake>v.before.brake&&v.before.brake>=a.brake&&a.brake>0&&b.target_mps<a.target_mps&&
            close(b.target_mps,.6*(b.gap_m-1.05))&&z.accel_mps2<b.accel_mps2&&close(z.accel_mps2,-3*b.brake)&&
            close(r.integral,integral)&&close(r.lead_displacement_delta_m,delta)&&close(r.target_reference_mps,ref)&&
            close(r.brake_reference,brake)&&brake>0&&brake<b.brake&&close(r.accel_reference_mps2,-3*brake)&&
            close(r.speed_reference_mps,b.ego_mps-.15*brake)&&close(r.target_delta_mps,b.target_mps-ref)&&
            close(r.accel_delta_mps2,z.accel_mps2+3*brake)&&close(r.speed_delta_mps,z.ego_mps-r.speed_reference_mps))
        }
      }
    }
    return d
  }
  function chart({create,button,M},main,d,jump){
    const board=create(main,'div',null,'p2-follow-plot')
    const legend=create(board,'div',null,'p2-follow-legend')
    for(const [k,label] of [['lead','前车速度'],['ego','主车速度'],['gap','纵向净距']]){
      const s=create(legend,'span',label)
      s.dataset.line=k
    }
    create(legend,'span','竖虚线标记前车实测变速')
    const canvas=create(board,'canvas')
    canvas.setAttribute('role','img')
    canvas.setAttribute('aria-label','九十秒跟车曲线，按下方滑块逐帧查看准确读数')
    const rows=d.samples
    const last=rows.length-1,W=900,H=165,left=60,right=880,span=right-left
    const gapCeil=Math.max(1,Math.ceil(d.window.max_gap_m))
    canvas.width=W*2
    canvas.height=H*2
    const ctx=canvas.getContext('2d')
    ctx.scale(2,2)
    const x=i=>left+i/last*span
    function line(x1,y1,x2,y2,color){
      ctx.strokeStyle=color
      ctx.beginPath()
      ctx.moveTo(x1,y1)
      ctx.lineTo(x2,y2)
      ctx.stroke()
    }
    function paint(i){
      ctx.fillStyle='#0c1c2a'
      ctx.fillRect(0,0,W,H)
      ctx.font='12px sans-serif'
      ctx.textBaseline='middle'
      ctx.fillStyle='#b4cadb'
      ctx.textAlign='center'
      ctx.lineWidth=1
      for(let j=0;j<=last;j+=300){
        line(x(j),10,x(j),138,'#20394c')
        ctx.fillText((j/20)+' s',x(j),153)
      }
      ctx.textAlign='right'
      for(const [y,label] of [[11,'1.5 m/s'],[72,'0'],[90,gapCeil+' m'],[138,'0']]){
        line(left,y,right,y,'#345063')
        ctx.fillText(label,left-9,y)
      }
      ctx.setLineDash([3,4])
      for(const c of d.window.changes)line(x(c.ms/50),10,x(c.ms/50),138,'#7894ab')
      ctx.setLineDash([])
      for(const [col,top,bottom,max,color] of [[0,11,72,1.5,'#43dfc6'],[1,11,72,1.5,'#80b6ff'],[2,90,138,gapCeil,'#ffc484']]){
        const y=j=>bottom-rows[j][col]/max*(bottom-top)
        ctx.lineWidth=1.9
        ctx.strokeStyle=color
        ctx.beginPath()
        for(let j=0;j<=last;j++)ctx.lineTo(x(j),y(j))
        ctx.stroke()
        ctx.fillStyle=color
        ctx.beginPath()
        ctx.arc(x(i),y(i),3.5,0,Math.PI*2)
        ctx.fill()
      }
      ctx.lineWidth=1
      line(x(i),7,x(i),140,'#f2f8ff')
    }
    const scrub=create(board,'input')
    Object.assign(scrub,{type:'range',min:'0',max:String(last),step:'1'})
    scrub.setAttribute('aria-label','选择原始跟车帧，每步 50 毫秒')
    const readout=create(board,'div',null,'p2-follow-readout')
    const now=create(readout,'strong')
    const values=create(readout,'span')
    const locate=button(readout,'打开此帧',()=>jump(Number(scrub.value)*50))
    locate.className='primary'
    function select(i){
      const [lead,ego,gap,accel]=rows[i]
      scrub.value=String(i)
      now.textContent=M.time(i*50)
      values.textContent='前车 '+lead.toFixed(3)+' m/s　主车 '+ego.toFixed(3)+' m/s　净距 '+gap.toFixed(3)+
        ' m　主车加速度 '+accel.toFixed(4)+' m/s²'
      scrub.setAttribute('aria-valuetext',now.textContent+' '+values.textContent)
      locate.dataset.followCursor=String(i*50)
      paint(i)
    }
    scrub.addEventListener('input',()=>select(Number(scrub.value)))
    canvas.addEventListener('click',e=>{
      const rect=canvas.getBoundingClientRect()
      const fraction=((e.clientX-rect.left)/rect.width*W-left)/span
      select(Math.round(Math.max(0,Math.min(1,fraction))*last))
    })
    select(d.window.changes[0].ms/50)
  }

  function render(tools,main,d,jump){
    const {create,button,M,details}=tools,w=d.window
    const info=create(main,'div',null,'p2-follow-status')
    create(info,'strong',d.verdict)
    create(info,'span',d.reason)
    const nav=(parent,ms,key)=>{
      const b=button(parent,M.time(ms),()=>jump(ms))
      b.dataset.followAt=String(ms)
      b.dataset.followKind=key
      b.setAttribute('aria-label',key+' · '+M.time(ms))
      return b
    }
    const stats=create(main,'div',null,'p2-follow-stats')
    create(stats,'span','同一前车 '+w.leader+' · '+w.frames+' 帧')
    create(stats,'span','最小净距 '+w.min_gap_m.toFixed(3)+' m')
    create(stats,'span','最大减速度 '+Math.max(0,-w.min_accel_mps2).toFixed(3)+' m/s²')
    create(stats,'span','峰值 |Jerk| '+w.peak_abs_jerk_mps3.toFixed(3)+' m/s³')
    chart(tools,main,d,jump)
    const table=create(main,'table',null,'p2-follow-changes')
    const head=create(table,'tr')
    for(const label of ['前车变速 · m/s','起始实测','原评估指令','原评估响应','指令 / 实测延迟','最小净距'])
      create(head,'th',label)
    for(const [idx,c] of w.changes.entries()){
      const tr=create(table,'tr')
      tr.dataset.followSegment=String(idx+1)
      create(tr,'td',c.from_mps.toFixed(1)+' → '+c.to_mps.toFixed(1))
      nav(create(tr,'td'),c.ms,'前车变速')
      for(const [value,label] of [[c.response_ms,'匹配指令'],[c.applied_ms,'实测响应']]){
        if(value===null)create(tr,'td','未证实','p2-follow-missing')
        else nav(create(tr,'td'),value,label)
      }
      create(tr,'td',c.lag_ms===null?'缺证':c.decision_lag_ms+' / '+c.lag_ms+' ms')
      create(tr,'td',c.min_gap_m.toFixed(3)+' m')
    }
    for(const segment of d.segments){
      const extra=segment.strengthening
      if(!extra)continue
      const note=create(main,'div',null,'p2-follow-extra')
      const title=create(note,'div')
      create(title,'strong','补充观测 · 制动增强')
      nav(title,extra.command.ms,'制动增强指令')
      create(title,'span','下一拍施加')
      nav(title,extra.observed.ms,'制动增强实测')
      create(title,'span','距首次变速 '+extra.measured_lag_ms+' ms')
      const old=extra.command.accel_mps2,actual=extra.observed.accel_mps2
      create(note,'p','变速前已有制动。实测加速度从 '+old.toFixed(7)+' 降至 '+actual.toFixed(7)+
        ' m/s²。原评估未识别新的减速起点，此处保留原判。')
      create(note,'p','单步推算采用同一主车状态、速度控制器积分和末端减速公式。假设前车保持原速 50 ms，'+
        '推算主车加速度为 '+extra.comparison.accel_reference_mps2.toFixed(7)+' m/s²。该值仅供诊断。','p2-help')
    }
    const end=d.samples.at(-1),start=d.samples[1600]
    const note=create(main,'div',null,'p2-follow-tail')
    create(note,'strong',w.stable_since_ms===null?'末 10 秒稳距未证实':'稳定跟车起于 '+M.time(w.stable_since_ms))
    nav(note,80000,'末段起点')
    nav(note,90000,'观察终点')
    create(note,'span','车距 '+start[2].toFixed(4)+' → '+end[2].toFixed(4)+
      ' m · 最大速差 '+w.tail_speed_error_max_mps.toExponential(3)+' m/s')
    create(main,'p','前车末速 '+end[0].toFixed(3)+' m/s，主车末速 '+end[1].toFixed(3)+' m/s。'+
      '主车巡航上限 '+w.cruise_limit_mps+' m/s，道路限速 '+w.road_limit_mps+' m/s。观察终点未申报到达或停稳。','p2-help')
    const {samples,...trace}=d
    details(main,'逐段实收回执、计算依据与原件摘要',trace).dataset.followRaw=d.run_id
  }
  function link(tools,parent,run,open){
    const {M,ui,create,button,dialog,request}=tools
    if(ui.historical||run?.follow_review!==true||run.engineering!==true)return
    const meta=M.info(run)
    const action=button(parent,'变速跟车',async()=>{
      const {root,main,message}=dialog('product-follow-review','变速跟车 · 位置 '+meta.slot,
        '工程复核 · '+run.ego+' · '+run.run_id.slice(0,12)+' · 逐帧实录')
      let busy=false
      message.textContent='正在核对前车、逐帧控制回执与原始评估…'
      async function read(){
        const result=await request('/api/p2/report')
        const matches=result.runs.filter(r=>r.run_id===run.run_id)
        check(result.engineering===true&&matches.length===1&&!window.t100P2.checkRun(run,matches[0]))
        const data=await request('/api/p2/follow-review?run_id='+encodeURIComponent(run.run_id))
        return verify(data,run,matches[0],meta)
      }
      function missing(e){
        if(!root.open)return
        root.removeAttribute('data-follow-verified')
        main.replaceChildren()
        create(main,'h3','跟车复核缺证','p2-attention')
        create(main,'p',String(e.message||'没有匹配的原件'))
        message.textContent='无法从此处定位，原报告和回放入口保留。'
      }
      try{
        const data=await read()
        if(!root.open)return
        async function jump(ms){
          if(!root.open||busy)return
          busy=true
          message.textContent='正在重新核对原件与选择的时刻…'
          try{
            check(tick(ms))
            const now=await read()
            if(!root.open)return
            check(equal(now,data))
            root.close()
            await open(ms)
          }catch(e){
            if(!root.open)throw e
            missing(e)
          }finally{busy=false}
        }
        render(tools,main,data,jump)
        root.dataset.followVerified=run.run_id
        message.textContent=data.clause+' · 点击曲线或拖动滑块选帧，点击时刻打开原始回放。工程记录不计正式验收。'
      }catch(e){missing(e)}
    })
    action.dataset.followRun=run.run_id
    return action
  }
  return {verify,link}
})()
