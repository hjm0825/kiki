'use strict'

window.t100SequenceReview=(()=>{
  const tick=(v,end)=>Number.isInteger(v)&&v>=0&&v<=end&&v%50===0
  const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
  const near=(x,y)=>Number.isFinite(x)&&Number.isFinite(y)&&Math.abs(x-y)<=1e-7
  const cases={2020:['Q22.7',150000],2092:['Q22.9',90000],2119:['Q22.9',90000],2149:['Q22.10',90000],2194:['Q22.11',180000]}
  const names=['lead_mps','ego_mps','clearance_m','longitudinal_m','accel_mps2',
    'ld_mps','original_mps','limited_mps','behavior_mps','terminal_s_m','lp_first_mps','lp_peak_mps','lp_last_mps',
    'target_mps','requested_throttle','requested_brake','applied_source_ms','applied_throttle','applied_brake',
    'travel_m','holding','c1_stopped','feedback_stopped','accepted','tracker','lead_zero_elapsed_ms','c1_stationary_ms',
    'projected_lead_mps','available_m','headway_s','guard_mps','path_m','approach_mps']
  function check(ok){
    if(!ok)throw new Error('逐帧跟车、运行身份、控制回执或原始判读不匹配')
  }
  function equal(x,y){
    if(x===y)return true
    if(!x||!y||typeof x!=='object'||typeof y!=='object'||Array.isArray(x)!==Array.isArray(y))return false
    return Object.keys(x).length===Object.keys(y).length&&
      Object.keys(x).every(k=>Object.hasOwn(y,k)&&equal(x[k],y[k]))
  }
  function verify(d,run,item,meta){
    const p=d.proof,a=d.audit,w=d.window,review=item.evidence?.review
    const base=d.slot-d.repeat+1
    check(d.scope==='engineering_sequence_only'&&d.acceptance===false&&d.passed===false&&
      run.status==='complete'&&run.engineering===true&&run.sequence_review===true&&
      /^[0-9a-f]{32}$/.test(d.run_id)&&run.run_id===d.run_id&&d.run_id===item.run_id&&
      d.complete===true&&d.step_ms===50&&run.first_ms===0&&d.last_ms===run.last_ms&&
      tick(d.last_ms,d.expected_ms)&&[1,2,3].includes(d.repeat)&&
      equal(cases[base],[d.clause,d.expected_ms])&&d.last_ms>0&&
      meta?.acceptance===false&&meta.complete===true&&meta.version==='P2.0.0'&&
      meta.controller_version==='C1.0.0'&&meta.variant==='S04'&&meta.layer==='核心'&&
      hash(d.build)&&meta.build===d.build&&d.ego===run.ego&&d.ego===meta.ego&&d.ego==='Ego_001'&&
      item.passed===false&&item.recomputed===true&&!item.scope_issue&&!item.condition_issue&&
      !item.receipt_issue&&!run.condition_issue&&item.verdict===d.verdict&&item.reason===d.reason&&
      ['slot','repeat','case_id','condition_hash'].every(k=>d[k]!=null&&d[k]===item[k]&&d[k]===meta[k])&&
      review?.mode==='engineering-only'&&p.freeze===review.freeze_sha256&&p.case===review.case_sha256&&
      [p.freeze,p.case,p.dispatch,p.permit,p.reviewer,p.report,p.route,p.presentation,d.condition_hash].every(hash)&&
      p.reviewer===review.sources['sequence_follow.py']&&p.report===review.sources['sequence_report.py']&&
      p.route===review.sources['follow_route.py']&&equal(p.archive,item.evidence.archive)&&
      ['history.db','sdk.blocks','diagnostics.blocks','audit.json','trigger.json','manifest.json',
       'sdk-members.json','route.json','sdk-execution.json'].every(k=>hash(p.archive[k])))
    const rows=d.samples,end=d.last_ms,n=1+end/50
    check(equal(d.names,names)&&Array.isArray(rows)&&rows.length===n&&a.checked_frames===n&&
      typeof d.reviewed==='boolean'&&Array.isArray(a.issues)&&equal(w,item.obligations?.events?.timed_follow??null)&&
      d.reviewed===!!(w&&a.ok===true&&!a.issues.length&&a.accepted_frames===n&&a.native_frames===n&&
        a.unconfirmed_frames===0&&a.applied_pairs===n-1&&a.tracking_frames===w.tracker_frames))
    let still=null,low=null,holds=0
    for(let i=0;i<n;i++){
      const r=rows[i],t=i*50
      check(r.length===names.length&&r.every(x=>x===null||typeof x==='boolean'||Number.isFinite(x)))
      check(Number.isFinite(r[1])&&r[1]>=0&&Number.isFinite(r[4]))
      if(!w)continue
      if(r[0]===0)still=still??t
      else still=null
      if(r[1]<=.005)low=low??t
      else low=null
      check([0,2,3,14,15].every(k=>Number.isFinite(r[k])&&r[k]>=0)&&r[1]<=1.5&&
        r[2]>=.1&&r[3]>=.1&&r[23]===true&&r[25]===(still===null?null:t-still)&&
        r[26]===(low===null?0:t-low)&&r[21]===(r[26]>=1000)&&r[14]<=.15&&r[15]<=1&&
        (!r[14]||!r[15])&&r[24]===(i>0&&!r[20]))
      if(!i){
        check(r[16]===null&&r[19]===null&&r[1]===0&&r[13]===null)
        continue
      }
      const b=rows[i-1]
      check([5,6,7,8,9,10,11,12,13,17,18,19,27,28,29,30].every(k=>Number.isFinite(r[k]))&&
        r[19]>=0&&r[19]<=Math.max(b[1],r[1])*.05+1e-7&&
        r[22]===(b[21]&&r[1]<=.005)&&r[16]===t-50&&r[17]===b[14]&&r[18]===b[15]&&near(r[4],(r[1]-b[1])*20)&&
        r[5]===1.5&&r[29]===1.5&&near(r[6],Math.max(0,r[27]+.45*(r[28]-r[29]*r[27])))&&
        near(r[6],r[7])&&r[8]>=0&&r[8]<=Math.min(r[7],r[30],1.2)+1e-8&&
        r[11]>=r[10]&&r[11]<=r[8]+1e-8&&r[12]===0&&r[13]>=0&&r[13]<=r[11]+1e-7)
      if(r[20]===true){
        holds++
        check(!r[14]&&r[15]===1&&!r[10]&&!r[11]&&!r[13]&&!r[9]&&r[31]===null&&r[32]===null)
      }else{
        check(r[20]===false&&r[13]>0&&near(r[28],r[9])&&Number.isFinite(r[31])&&r[31]>0&&
          near(r[32],Math.max(.01,.6*(r[31]-.05)))&&r[10]<=r[32]+1e-7)
      }
    }
    if(!w){
      check(!d.reviewed&&d.increments.length===0)
      return d
    }
    const stationary=d.clause==='Q22.9'
    check(w.observed_ms===end&&end===d.expected_ms&&w.frames===n&&w.hold_frames===holds&&
      w.follow_samples===n-1&&w.tracker_frames+holds===n-1&&w.applied_pairs===n-1&&
      d.outcome.measured_stop===stationary&&d.outcome.status===(stationary?'observed_stop':'observed_follow')&&
      !d.outcome.collision&&!d.outcome.arrived&&(rows[n-1][1]===0)===stationary)
    if(base===2020){
      check(w.kind==='curve'&&w.leader==='3221225473'&&!holds&&d.increments.length===0&&
        near(Math.min(...rows.map(r=>r[2])),w.min_clearance_m)&&near(Math.min(...rows.map(r=>r[3])),w.min_longitudinal_m))
      for(const segments of [w.lead_segments,w.ego_segments]){
        let next=0
        for(const s of segments){
          check(['entry','bend','exit'].includes(s.phase)&&s.start_ms===next&&tick(s.end_ms,end)&&
            s.end_ms>=next&&s.samples===1+(s.end_ms-next)/50)
          next=s.end_ms+50
        }
        check(next===end+50)
      }
    }else{
      check(w.kind==='stop'&&w.leader==='3221225494'&&w.cycles.length===(base===2194?3:1)&&
        d.increments.length===w.cycles.length&&near(Math.min(...rows.map(r=>r[2])),w.gap_min_m))
      let limit=0
      w.cycles.forEach((c,i)=>{
        const inc=d.increments[i],lo=c.brake_ms,zero=c.stop_ms,up=c.restart_ms
        check(c.cycle===i+1&&tick(lo,end)&&lo>0&&lo>=limit&&tick(zero,end)&&zero>lo&&
          rows[lo/50][0]<rows[lo/50-1][0]&&rows[zero/50][0]===0&&rows[zero/50-1][0]>0&&
          tick(c.until_exclusive_ms,end+50)&&c.until_exclusive_ms>zero)
        limit=c.until_exclusive_ms
        if(inc){
          const j=inc.command_ms/50
          check(tick(inc.command_ms,end)&&inc.command_ms>=lo&&inc.applied_ms===inc.command_ms+50&&
            inc.applied_ms<=zero&&inc.sequence===j+1&&inc.brake_before===rows[j-1][15]&&inc.brake===rows[j][15]&&
            rows[j+1][18]===inc.brake&&inc.brake>inc.brake_before&&inc.accel_before===rows[j][4]&&
            inc.accel_after===rows[j+1][4]&&inc.accel_after<Math.min(0,inc.accel_before))
        }
        if(c.measured_brake_ms!==null){
          check(tick(c.measured_brake_ms,end)&&c.measured_brake_ms>c.first_command_ms&&
            c.measured_brake_ms<limit&&c.measured_brake_ms===c.applied_brake_source_ms+50&&
            c.measured_lag_ms===c.measured_brake_ms-lo)
        }else check(c.measured_lag_ms===null)
        if(c.ego_zero_ms!==null)check(tick(c.ego_zero_ms,end)&&rows[c.ego_zero_ms/50][1]===0)
        if(stationary)check(up===null&&c.restart_delay_ms===null)
        else{
          check(tick(up,end)&&zero<up&&up<limit&&rows[up/50][0]>0&&rows[up/50-1][0]===0&&rows[up/50][25]===null)
          if(c.restart_delay_ms!==null){
            check(c.ego_at_restart_stopped===true&&rows[up/50][1]===0&&c.ego_restart_ms>up&&c.ego_restart_ms<limit&&
              c.restart_delay_ms===c.ego_restart_ms-up&&rows[c.ego_restart_ms/50][1]>0)
          }
        }
      })
      check(limit===end+50)
    }
    return d
  }
  const value=(n,p=3)=>Number.isFinite(n)?n.toFixed(p):'—'
  const sec=n=>Number.isFinite(n)?value(n/1000,3)+' s':'未证实'
  const state=v=>v===true?'是':v===false?'否':'—'
  const amount=n=>n===null?'—':n!==0&&Math.abs(n)<.0001?n.toExponential(3):value(n,6)
  const whole=x=>Number.isFinite(x)?x+' ms':'未证实'
  const phases={entry:'入弯前',bend:'弯中',exit:'出弯后'}
  const restart={stationary:'已停稳',moving:'仍在行驶',decelerating:'仍在减速',unconfirmed:'未确认'}
  function chart(tools,root,d,markers,jump){
    const {create,button}=tools,rows=d.samples,last=rows.length-1
    const board=create(root,'section',null,'sequence-chart')
    const cursor=create(board,'div',null,'sequence-cursor')
    const at=create(cursor,'strong')
    const legend=create(cursor,'div',null,'sequence-legend')
    const lanes=[[0,'前车实速','#43dfc6'],[1,'主车实速','#80b6ff'],[13,'C1 目标','#ffc484'],
                 [2,'轮廓净距','#d59cff']]
    if(d.clause==='Q22.7')lanes.push([3,'弧长净距','#64ccec'])
    for(const [k,label,color] of lanes){
      const name=create(legend,'span',label)
      name.style.setProperty('--line',color)
    }
    const canvas=create(board,'canvas')
    canvas.width=1880
    canvas.height=348
    canvas.setAttribute('aria-label','双方实速、控制目标和实际净距随时间变化。可用下方滑块选择一拍。')
    canvas.setAttribute('role','img')
    const ctx=canvas.getContext('2d')
    ctx.scale(2,2)
    const W=940,H=174,x=i=>60+858*i/last
    const maxGap=Math.max(1,Math.ceil(Math.max(...rows.flatMap(r=>[r[2]||0,r[3]||0]))))
    const maxV=Math.max(1.5,Math.ceil(Math.max(...rows.map(r=>r[1]))*2)/2)
    const y=(k,v)=>k===2||k===3?144-v*52/maxGap:76-v*61/maxV
    function line(a,b,c,e,color){
      ctx.strokeStyle=color
      ctx.beginPath()
      ctx.moveTo(a,b)
      ctx.lineTo(c,e)
      ctx.stroke()
    }
    function paint(i){
      ctx.clearRect(0,0,W,H)
      ctx.font='12px sans-serif'
      ctx.lineWidth=1
      ctx.fillStyle='#a7bccc'
      ctx.textAlign='right'
      for(const [k,n,unit] of [[1,maxV,'m/s'],[2,maxGap,'m']]){
        for(const v of [0,n/2,n]){
          const py=y(k,v)
          line(60,py,918,py,'#30485d')
          ctx.fillText(value(v,v%1?2:0)+' '+unit,53,py+4)
        }
      }
      ctx.textAlign='center'
      for(let t=0;t<=6;t++)ctx.fillText(value(d.last_ms/6000*t,0)+' s',x(last*t/6),164)
      ctx.setLineDash([3,4])
      for(const ms of markers)line(x(ms/50),10,x(ms/50),144,'#899dae')
      ctx.setLineDash([])
      ctx.lineWidth=1.65
      for(const [k,label,color] of lanes){
        ctx.strokeStyle=color
        ctx.beginPath()
        let first=true
        if(k===3||k===13)ctx.setLineDash([5,4])
        for(let j=0;j<=last;j++){
          const v=rows[j][k]
          if(!Number.isFinite(v)){first=true;continue}
          ctx[first?'moveTo':'lineTo'](x(j),y(k,v))
          first=false
        }
        ctx.stroke()
        ctx.setLineDash([])
      }
      line(x(i),9,x(i),145,'#e4edf6')
      for(const [k,label,color] of lanes){
        if(!Number.isFinite(rows[i][k]))continue
        ctx.fillStyle=color
        ctx.beginPath()
        ctx.arc(x(i),y(k,rows[i][k]),3,0,Math.PI*2)
        ctx.fill()
      }
    }
    const nav=create(board,'div',null,'sequence-slider')
    const back=button(nav,'上一拍',()=>select(+scrub.value-1))
    const scrub=create(nav,'input')
    scrub.type='range'
    scrub.min=0
    scrub.max=last
    scrub.step=1
    scrub.setAttribute('aria-label','选择跟车实录时刻')
    const forward=button(nav,'下一拍',()=>select(+scrub.value+1))
    const locate=button(nav,'播放所选帧',()=>jump(+scrub.value*50))
    locate.className='primary'
    const output=create(board,'div',null,'sequence-readout')
    const v=(k,r,u,p)=>Number.isFinite(r[k])?value(r[k],p)+u:'—'
    function select(j){
      const i=Math.max(0,Math.min(last,j)),r=rows[i],ms=i*50
      scrub.value=String(i)
      at.textContent=sec(ms)
      back.disabled=i===0
      forward.disabled=i===last
      locate.dataset.sequenceCursor=String(ms)
      output.dataset.sequenceMs=String(ms)
      output.replaceChildren()
      const add=(label,text)=>{
        const slot=create(output,'div')
        create(slot,'span',label)
        create(slot,'b',text)
      }
      const pair=(a,b,p=4)=>value(r[a],p)+' / '+value(r[b],p)
      add('实速　前车 / 主车　m/s',pair(0,1,6))
      add(d.clause==='Q22.7'?'净距　轮廓 / 弧长　m':'净距　轮廓 / 纵向　m',pair(2,3))
      add('主车加速度 / 本拍位移',amount(r[4])+' m/s² · '+v(19,r,' m',6))
      add('LD 限速 / 保护上限　m/s',pair(5,30))
      add('前车投影速度 / 跟车时距',v(27,r,' m/s',4)+' · '+v(29,r,' s',2))
      add('原始 / 修正跟车上限　m/s',pair(6,7,6))
      add('预留后余距 / 终点站距差　m',pair(28,9))
      add('行为上限 / 末端包络首点　m/s',pair(8,32))
      add('LP 首点 / 峰值 / 末点　m/s',pair(10,11)+' / '+value(r[12],4))
      add('C1 控制目标',v(13,r,' m/s',6))
      add('当拍请求　油门 / 制动',amount(r[14])+' / '+amount(r[15]))
      add('本拍施加　油门 / 制动',amount(r[17])+' / '+amount(r[18]))
      add('实际施加的来源时刻',r[16]===null?'无前拍接受记录':sec(r[16]))
      add('轨迹保持 / C1 停稳 / 反馈停稳',[20,21,22].map(k=>state(r[k])).join(' / '))
      add('前车静止 / C1 低速累计', (r[25]===null?'—':whole(r[25]))+' / '+whole(r[26]))
      scrub.setAttribute('aria-valuetext',at.textContent+'，前车 '+value(r[0])+'，主车 '+value(r[1])+' 米每秒')
      paint(i)
    }
    scrub.addEventListener('input',()=>select(+scrub.value))
    canvas.addEventListener('click',e=>{
      const b=canvas.getBoundingClientRect()
      select(Math.round(((e.clientX-b.left)*W/b.width-60)*last/858))
    })
    select((markers[0]??d.at_ms??0)/50)
    return select
  }
  function render(tools,main,d,jump){
    const {create,button}=tools,w=d.window
    const curve=d.clause==='Q22.7'
    const head=create(main,'div',null,'sequence-status')
    create(head,'strong',d.verdict)
    create(head,'span',d.reason==='follow_window_complete'?'已到观察终点':d.reason)
    create(head,'b',d.samples.length+' 帧 · '+sec(d.last_ms))
    if(!d.reviewed)create(main,'p','记录可查看，完整观察窗或控制链仍缺证。','p2-attention')
    const markers=!w?[]:curve?w.lead_segments.slice(1).map(x=>x.start_ms):
      w.cycles.flatMap(c=>[c.brake_ms,c.stop_ms,c.restart_ms]).filter(Number.isFinite)
    const select=chart(tools,main,d,markers,jump)
    const chips=(box,entries)=>{
      const nav=create(box,'div',null,'sequence-jumps')
      for(const [label,ms] of entries){
        if(!tick(ms,d.last_ms))continue
        const b=button(nav,label+' '+sec(ms),()=>jump(ms))
        b.dataset.sequenceAt=String(ms)
        b.dataset.sequenceKey=label
        b.title='打开原始回放 · '+d.run_id
      }
    }
    const block=(title,ms)=>{
      const part=create(main,'section',null,'sequence-part')
      const line=create(part,'div',null,'sequence-heading')
      create(line,'h3',title)
      if(tick(ms,d.last_ms)){
        const inspect=button(line,'在图中查看',()=>{
          select(ms/50)
          main.querySelector('.sequence-chart').scrollIntoView({block:'start'})
        })
        inspect.dataset.sequenceInspect=String(ms)
      }
      return part
    }
    if(w&&curve){
      const box=block('前车与主车分段跟随',w.lead_segments[1]?.start_ms)
      create(box,'p','前车 '+w.leader+' · 最小弧长净距 '+value(w.min_longitudinal_m)+' m · 轮廓净距 '+
        value(w.min_clearance_m)+' m · 扫掠下界 '+value(w.min_swept_clearance_m)+' m')
      const list=create(box,'div',null,'sequence-phases')
      for(const [who,segments] of [['前车',w.lead_segments],['主车',w.ego_segments]]){
        for(const s of segments){
          const cell=create(list,'div')
          create(cell,'b',who+' · '+phases[s.phase])
          create(cell,'span',sec(s.start_ms)+' 至 '+sec(s.end_ms))
          create(cell,'span','主车 '+value(s.min_ego_mps)+' – '+value(s.max_ego_mps)+' m/s')
          create(cell,'span','最小弧长 / 轮廓 '+value(s.min_longitudinal_m)+' / '+value(s.min_clearance_m)+' m')
          create(cell,'span','制动请求 '+s.braking_samples+' 拍 · 最低加速度 '+amount(s.minimum_accel_mps2)+' m/s²')
        }
      }
      const nearest=d.samples.reduce((best,s,i)=>s[2]<d.samples[best][2]?i:best,0)
      chips(box,[...w.lead_segments.slice(1).map(s=>['前车'+(s.phase==='bend'?'入弯':'出弯'),s.start_ms]),
        ...w.ego_segments.slice(1).map(s=>['主车'+(s.phase==='bend'?'入弯':'出弯'),s.start_ms]),
        ['轮廓最近',nearest<0?null:nearest*50],['稳定跟随',w.post_exit_stable_ms]])
      create(box,'p','出弯后连续同速且双净距稳定的起点 '+sec(w.post_exit_stable_ms)+
        ' · 末 '+value(w.tail_ms/1000,0)+' 秒最大速差 '+amount(w.tail_speed_error_max_mps)+' m/s')
    }else if(w){
      for(const [j,c] of w.cycles.entries()){
        const inc=d.increments[j]
        const box=block('第 '+(j+1)+' 轮 · '+(c.restart_ms===null?'持续停车':'停车后再起步'),c.brake_ms)
        create(box,'p','制动前实速　前车 '+value(c.before_lead_mps)+' m/s · 主车 '+value(c.before_mps,6)+
          ' m/s · 净距 '+value(c.before_gap_m)+' m · 本轮最小净距 '+value(c.gap_min_m)+' m')
        chips(box,[['脚本触发',c.trigger_ms],['前车减速',c.brake_ms],['降速指令',c.first_command_ms],
          ['增强制动',inc?.command_ms],['实际施加',inc?.applied_ms],['前车零速',c.stop_ms]])
        create(box,'p','新减速起点 '+sec(c.measured_brake_ms)+' · 响应延迟 '+whole(c.measured_lag_ms)+
          ' · 最低加速度 '+amount(c.min_accel_mps2)+' m/s² · 最大绝对加加速度 '+value(c.peak_abs_jerk_mps3)+' m/s³')
        if(inc){
          create(box,'p','制动由 '+amount(inc.brake_before)+' 增至 '+amount(inc.brake)+
            '，下一拍加速度由 '+amount(inc.accel_before)+' 变为 '+amount(inc.accel_after)+
            ' m/s²。增强记录单列，保留原响应判读。','sequence-note')
        }
        chips(box,[['业务停稳',c.ego_stop_ms],['保持轨迹',c.hold_ms],['主车零速',c.ego_zero_ms],
          ['C1 停稳',c.c1_stop_ms],['跟停反馈',c.feedback_stop_ms],['最近净距',c.gap_min_ms]])
        create(box,'p','前车静止期间　业务停稳后位移 '+amount(c.post_stop_travel_m)+' m · 精确零速后 '+
          amount(c.post_zero_travel_m)+' m · C1 停稳后 '+amount(c.post_c1_travel_m)+
          ' m · 主车零速时净距 '+value(c.ego_zero_gap_m)+' m')
        if(c.restart_ms!==null){
          create(box,'p','前车起步时主车'+restart[c.restart_state]+' · 主车首次移动延迟 '+
            (c.restart_delay_ms===null?'未计入':whole(c.restart_delay_ms))+
            ' · 越过 0.05 m/s 延迟 '+(c.resume_05_delay_ms===null?'未计入':whole(c.resume_05_delay_ms)))
          chips(box,[['前车起步',c.restart_ms],['主车起步',c.ego_restart_ms],['实际复行',c.recovered_ms],
                     ['前车恢复匀速',c.restored_ms],['稳定跟随',c.stable_since_ms]])
          create(box,'p','匀速后观察 '+sec(c.cruise_observed_ms)+' · 最大速差 '+amount(c.cruise_speed_error_max_mps)+
            ' m/s · 净距变化范围 '+amount(c.cruise_gap_range_m)+' m · 持续稳定起点 '+sec(c.stable_since_ms))
        }
      }
    }else{
      const box=block('实录边界',d.last_ms)
      chips(box,[['首帧',0],['报告定位',d.at_ms],['末帧',d.last_ms]])
    }
    const explain=create(main,'details',null,'sequence-help')
    create(explain,'summary','判读口径与原件摘要')
    create(explain,'p','各项速度单位为 m/s。原始与修正跟车上限取自 LP。末端包络首点按实际轨迹长度和 FOLLOW 末端规则复算。保持轨迹的 10 cm 辅助锚点不计位移。')
    create(explain,'p','当拍请求属于当前 C1 回执，本拍实际施加对应上一拍接受的请求。第一拍没有前序回执。仪表上的短横线表示不适用或缺证。')
    create(explain,'p','业务停稳按行驶后实速连续 1 秒不超过 0.05 m/s 记录，C1 停稳按连续 1 秒不超过 0.005 m/s 记录。精确零速、前车起步、主车首次移动均按实录逐拍区分。')
    create(explain,'p','末段稳定的补充核验沿用末 10 秒和 10⁻⁷ 数值精度。匀速观察不足单独保留时长。工程观察不改变正式验收分母。')
    for(const [label,hash] of [['实录',d.run_id],['程序',d.build],['冻结输入',d.proof.freeze],
        ['派发',d.proof.dispatch],['原始路线',d.proof.archive['route.json']],['SDK 轨迹',d.proof.archive['sdk.blocks']],
        ['权限',d.proof.permit],['跟车核验',d.proof.reviewer],['GP 投影',d.proof.route],['判读',d.proof.report]]){
      create(explain,'code',label+'　'+hash)
    }
  }

  function link(tools,parent,run,open){
    const {M,dialog,button,request,create}=tools
    const meta=M.info(run)
    const action=button(parent,'跟车逐帧',async()=>{
      const {root,main,message}=dialog('product-sequence-review','跟车逐帧 · 位置 '+meta.slot,
        '工程复核 · '+run.ego+' · '+run.run_id.slice(0,12)+' · 50 ms')
      let busy=false
      message.textContent='正在核对原始路线、前车身份和逐帧控制回执…'
      async function read(){
        const result=await request('/api/p2/report')
        const matches=result.runs.filter(r=>r.run_id===run.run_id)
        check(result.engineering===true&&matches.length===1&&!window.t100P2.checkRun(run,matches[0]))
        return verify(await request('/api/p2/sequence-review?run_id='+encodeURIComponent(run.run_id)),
                      run,matches[0],meta)
      }
      function missing(e){
        if(!root.open)return
        root.removeAttribute('data-sequence-verified')
        main.replaceChildren()
        create(main,'h3','跟车原件核验未完成','p2-attention')
        create(main,'p',String(e.message||'无法核验'))
        message.textContent='未开放此处定位，原有报告和回放入口保留。'
      }
      try{
        const data=await read()
        if(!root.open)return
        async function jump(ms){
          if(!root.open||busy)return
          busy=true
          message.textContent='正在复核原件和目标帧…'
          try{
            check(tick(ms,data.last_ms))
            const other=await read()
            if(!root.open)return
            check(equal(other,data))
            root.close()
            await open(ms)
          }catch(e){
            if(!root.open)throw e
            missing(e)
          }finally{busy=false}
        }
        render(tools,main,data,jump)
        root.dataset.sequenceVerified=run.run_id
        message.textContent=data.clause+' · 选择曲线或拖动滑块逐帧查看，点击事件时刻直接播放。工程记录不计正式验收。'
      }catch(e){missing(e)}
    })
    action.dataset.sequenceRun=run.run_id
    return action
  }
  return {verify,link}
})()

