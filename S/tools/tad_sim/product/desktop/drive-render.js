'use strict'

// Rendering only. The caller verifies archive identity and gates playback.
// The cursor always selects a recorded sample, including across gaps in evidence.
window.t100DriveRender=(()=>{
  const labels={
    lead_mps:'前车实速',ego_mps:'主车实速',side_mps:'侧车实速',clearance_m:'轮廓净距',swept_m:'扫掠下界',
    ego_x_m:'主车后轴 X',lead_x_m:'前车中心 X',side_x_m:'侧车中心 X',target_mps:'C1 目标速度',
    requested_throttle:'请求油门',requested_brake:'请求制动',applied_source_ms:'施加来源时刻',
    applied_throttle:'施加油门',applied_brake:'施加制动',travel_m:'当拍位移',accepted:'C1 接受',
    c1_stopped:'C1 停稳',holding:'停车轨迹',left:'LD 允许左借',right:'LD 允许右借',overtake:'LD 允许超车',
    contact:'实测驱动触点',offer:'实际发送触点',receipt:'原生接收状态',mapped:'原生映射故障',
    cause:'LP 记录停因',intent:'LP 意图',progress:'业务反馈',lp_first_mps:'LP 首点速度',
    station_m:'LD 站距',block:'首项拒因',selected_left:'选中左绕',observed_side:'观测到侧车',
    side_gap_m:'侧车尾至前车头',side_slot_m:'纵向余量',section_blocked:'截面受阻',acceleration:'主车加速度',
    lead_gap_m:'前车间距',elapsed_ms:'前车停驶时长',ld_visit:'LD 访问号',lp_target:'LP 目标 ID'
  }
  // Label, dark and light ink, dash, line width. Draw dashed series last
  // within each scale so equal targets and measured speeds remain visible.
  const series=[
    ['lead_mps','前车','#43dfc6','#006e60',[],2.7],
    ['ego_mps','主车','#80b6ff','#155bb1',[],2.3],
    ['side_mps','侧车','#a7dc74','#4b7110',[2,4],2.1],
    ['target_mps','C1 目标','#ffc484','#a14400',[7,5],1.8],
    ['clearance_m','轮廓净距','#d59cff','#8034a4',[],2.8],
    ['swept_m','扫掠下界','#ff92a7','#a32b53',[6,4],1.7]
  ]
  const time=t=>(t/1000).toFixed(3)+' s'
  const frame=(t,end)=>Number.isInteger(t)&&t>=0&&t<=end&&t%50===0
  const text=(map,key)=>Object.hasOwn(map,key)?map[key]:key
  function format(v,key){
    if(v==null||v==='')return '—'
    if(typeof v==='boolean'){
      if(key==='contact'||key==='offer')return v?'接通':'断开'
      return v?'是':'否'
    }
    if(typeof v==='string'){
      if(key==='receipt')return text({connected:'接通',absent:'无输入',pending:'待确认',open:'断开已确认',rejected:'已拒收'},v)
      if(key==='cause')return text({unknown:'未知',disabled:'故障占道'},v)
      if(key==='block'){
        if(v.startsWith('swept_conflict:'))return '扫掠冲突 · '+v.split(':').pop()
        return text({insufficient_entry_distance:'入口距离不足',sealed_downstream:'下游通道阻塞',
          no_feasible_candidate:'无可行候选',occlusion:'存在遮挡',avoid_forbidden:'未授权绕障'},v)
      }
      return v
    }
    if(!Number.isFinite(v))return '—'
    if(key==='applied_source_ms')return time(v)
    if(key==='elapsed_ms')return v+' ms'
    if(key==='ld_visit')return String(v)
    const unit=key.endsWith('_mps')?' m/s':key.endsWith('_m')?' m':key==='acceleration'?' m/s²':''
    const n=Math.abs(v)
    return (n>0&&n<.0000005?v.toExponential(3):v.toFixed(6))+unit
  }

  function plot(canvas,d,index,lines,select){
    const W=1040,H=169,L=72,R=W-28,rows=d.samples,last=rows.length-1
    const x=i=>last?L+(R-L)*i/last:L
    canvas.width=W*2;canvas.height=H*2
    canvas.setAttribute('role','img')
    canvas.setAttribute('aria-label','上图为实速和控制目标，下图为整车净距和扫掠下界。阴影表示触点实测断开。可用滑块选择原始帧。')
    const c=canvas.getContext('2d')
    c.scale(2,2)
    const speed={top:10,bottom:78,min:0,max:1.5,unit:' m/s'}
    const gap={top:96,bottom:138,min:0,max:1,unit:' m'}
    const lanes=lines.map(([key,,dark,light,dash,width])=>{
      const k=index[key],axis=key.endsWith('_mps')?speed:gap
      for(const r of rows){
        if(!Number.isFinite(r[k]))continue
        axis.min=Math.min(axis.min,Math.floor(r[k]))
        if(r[k]>axis.max)axis.max=Math.ceil(r[k])
      }
      return {k,axis,dark,light,dash,width}
    })
    // Only shade spans covered by consecutive direct readings. A missing
    // contact or offer must never be interpolated into a measured opening.
    const spans=[]
    let start=null
    for(let i=0;i<=rows.length;i++){
      if(rows[i]?.[index.contact]===false){
        if(start===null)start=i
      }else if(start!==null){
        spans.push([start,i-1])
        start=null
      }
    }
    const y=(a,v)=>a.bottom-(v-a.min)*(a.bottom-a.top)/(a.max-a.min)
    function line(a,b,u,v,color){
      c.strokeStyle=color;c.beginPath();c.moveTo(a,b);c.lineTo(u,v);c.stroke()
    }
    canvas.onclick=e=>{
      const r=canvas.getBoundingClientRect()
      if(r.width<=0)return
      const t=((e.clientX-r.left)*W/r.width-L)*last/(R-L)
      select(50*Math.min(last,Math.max(0,Math.round(t))))
    }
    return (ms,light)=>{
      const font=light?'#405871':'#b3cada',grid=light?'#c3d3df':'#314959'
      c.clearRect(0,0,W,H)
      c.fillStyle=light?'#e0ecf5':'#1f3446'
      for(const [a,b] of spans)c.fillRect(x(a),4,Math.max(1,x(b)-x(a)),137)
      c.font='12px sans-serif';c.lineWidth=1;c.textAlign='right';c.fillStyle=font
      for(const a of [speed,gap]){
        for(const v of [a.min,(a.min+a.max)/2,a.max]){
          const py=y(a,v)
          line(L,py,R,py,grid)
          c.fillText(v+a.unit,L-7,py+4)
        }
      }
      c.textAlign='center'
      const step=Math.min(6,last)
      for(let i=0;i<=step;i++){
        const j=step?Math.round(i*last/step):0
        c.fillText(j*50/1000+' s',x(j),160)
      }
      for(const {k,axis,dark,light:bright,dash,width} of lanes){
        c.lineWidth=width;c.strokeStyle=light?bright:dark;c.setLineDash(dash);c.beginPath()
        let fresh=true
        for(let i=0;i<=last;i++){
          const v=rows[i][k]
          if(!Number.isFinite(v)){fresh=true;continue}
          c[fresh?'moveTo':'lineTo'](x(i),y(axis,v));fresh=false
        }
        c.stroke()
      }
      c.setLineDash([]);c.lineWidth=1.2
      const cursor=ms/50
      line(x(cursor),5,x(cursor),141,light?'#132c48':'#f0f7fc')
      for(const {k,axis,dark,light:bright} of lanes){
        const v=rows[cursor][k]
        if(!Number.isFinite(v))continue
        c.fillStyle=light?bright:dark
        c.beginPath();c.arc(x(cursor),y(axis,v),3,0,Math.PI*2);c.fill()
      }
    }
  }

  function events(tools,main,d,w,jump){
    const {button,create}=tools,links=[]
    if(!w){
      create(main,'p','整窗证据未核实。请按原判或选定的实际帧查看，专项事件时刻暂不提供。','drive-incomplete')
      return links
    }
    const g=w.geometry,s=d.stationary,p=w.first_avoid_plan,reasons=w.first_rejections_ms
    const box=create(main,'div',null,'drive-parts')
    box.dataset.driveSide=String(w.side!=null)
    function part(title,note,pairs){
      const card=create(box,'div',null,'drive-part')
      create(card,'h3',title)
      create(card,'p',note)
      const list=create(card,'div',null,'drive-links')
      for(const [key,t] of pairs){
        if(t==null){
          create(list,'span',key+' · 未证实','drive-absent')
          continue
        }
        if(!frame(t,d.last_ms))throw Error('事件没有对应原始帧 · '+key)
        const b=button(list,key,()=>jump(t))
        create(b,'span',time(t))
        b.dataset.driveKey=key;b.dataset.driveAt=String(t)
        b.title='从 '+t+' ms 播放 · '+key
        b.setAttribute('aria-label','从 '+time(t)+' 播放 · '+key)
        links.push(b)
      }
    }
    part('前车 · 故障实收','由驱动触点到原生回执，再查看 LP 对同一辆车的判断。',[
      ['前车减速',w.brake_ms],['前车零速',w.stop_ms],['触点断开',w.actuation_ms],
      ['断开首包',w.first_open_packet_ms],['原生确认',w.native_received_ms],['LP 采用',w.planner_used_ms]])
    const access=(w.borrow_left?'允许左借':'禁止左借')+'，右借和超车均未授权。'
    part('路权 · 绕行与回归',access+(p?'按实测轮廓核对越线及回归。':'单项拒因只说明本次候选。'),[
      ['入口不足',reasons.insufficient_entry_distance],['通道阻塞',reasons.sealed_downstream],
      ['绕行计划',p?.plan_ms],['实测驶出',g.departure_ms],['车尾通过',g.rear_past_ms],
      ['稳定回归',g.stable_return_ms]])
    if(w.side!=null){
      part('侧车 · 占用与扫掠','起步与截面分离分开记录。纵向余量仅反映轴向长度。',[
        ['侧车起步',g.side_start_ms],['侧车位移',g.side_displaced_ms],['车尾越过',g.side_rear_past_lead_front_ms],
        ['截面分离',g.side_section_clear_ms],['纵向余量',g.side_slot_swept_ms],
        ['侧车冲突',w.first_side_conflict_ms],['占用时冲突',w.occupied_side_conflict_ms]])
    }
    const note=s?.already_decelerating?'实收前已在减速。新减速须实测加速度由非负转负。':
      '分别核对当拍接受、下一拍施加与实测停稳。'
    part('主车 · 制动与停稳',note,[
      ['C1 制动',s?.accepted_brake_ms],['下拍施加',s?.applied_brake_ms],['新减速起点',s?.new_deceleration_ms],
      ['主车零速',s?.zero_ms],['C1 停稳',s?.c1_stop_ms],['停稳反馈',s?.business_stop_ms],
      ['最小净距',w.min_clearance_ms],['最小扫掠下界',w.min_swept_clearance_ms]])
    return links
  }

  function sources(create,main,d,w){
    const p=d.proof
    const help=create(main,'details',null,'drive-help')
    create(help,'summary','复核依据与原件摘要 · '+d.run_id)
    create(help,'p','每拍间隔 50 ms。横线表示该拍无对应读数。触点取自 S 驱动回读，实际发送另按当拍可见性记录。'+
      '原生确认与 LP 采用分别核对。只有 C1 接受并在下一拍查到对应指令，才能确定施加时刻。')
    create(help,'p','侧车间距取侧车尾减前车头。纵向余量再减主车长度及前后各 0.1 m。'+
      '截面分离和纵向余量事件均取首个完整区间，仍须核实入口、整段动态扫掠与回归。')
    if(w){
      create(help,'p','前车 ID '+w.leader+(w.side!=null?' · 侧车 ID '+w.side:'')+
        ' · 观察 '+w.frames+' 帧 · 已施加 '+w.applied_pairs+' 对 · 故障采用 '+w.disabled_samples+
        ' 帧 · 绕行 '+w.avoid_samples+' 帧 · 最小净距 '+format(w.min_clearance_m,'clearance_m')+
        ' · 最小扫掠下界 '+format(w.min_swept_clearance_m,'swept_m'))
      const cases=Object.entries(w.rejection_counts)
      if(cases.length){
        create(help,'p','候选首项拒因 · '+cases.map(([why,n])=>why+'（'+n+' 帧）').join('、'))
      }
      const plan=w.first_avoid_plan
      if(plan){
        create(help,'p','首条计划预测 · '+plan.points+' 点 · 整段净距已证实 '+format(plan.predicted_clearance_confirmed)+
          ' · 计划完整回归 '+format(plan.complete_return)+' · 实测稳定回归 '+
          (w.geometry.stable_return_ms==null?'未证实':time(w.geometry.stable_return_ms)))
      }
    }
    const list=create(help,'dl')
    const ids={run_id:d.run_id,case_id:d.case_id,condition_hash:d.condition_hash,build:d.build,
      campaign:p.campaign,freeze:p.freeze,dispatch:p.dispatch,case:p.case,permit:p.permit,
      'drive_window.py':p.reviewer,'queue_actors.py':p.actors,'drive_evidence.py':p.contact,
      'drive_clearance.py':p.geometry,'drive_projection.py':p.projection,'follow_route.py':p.route,
      'drive_report.py':p.report,'drive_review.py':p.presentation}
    if(w?.first_avoid_plan){
      ids.observation=w.first_avoid_plan.observation_sha256
      ids.plan=w.first_avoid_plan.plan_sha256
    }
    for(const [key,value] of [...Object.entries(ids),...Object.entries(p.archive)]){
      create(list,'dt',key);create(list,'dd',value??'—')
    }
  }

  function render(tools,root,main,d,jump){
    const {create,button}=tools
    const index=Object.fromEntries(d.names.map((key,i)=>[key,i]))
    const w=d.reviewed===true?d.window:null
    if(d.step_ms!==50||!frame(d.last_ms,d.last_ms)||d.samples.length!==d.last_ms/50+1||
       d.names.length!==Object.keys(labels).length||!Object.keys(labels).every(k=>Object.hasOwn(index,k))||
       !d.samples.every(row=>Array.isArray(row)&&row.length===d.names.length)){
      throw Error('故障占道采样字段或时间轴不完整')
    }
    const validFocus=frame(d.at_ms,d.last_ms)
    let ms=frame(w?.planner_used_ms,d.last_ms)?w.planner_used_ms:(validFocus?d.at_ms:0)
    const status=create(main,'div',null,'drive-status')
    create(status,'strong',d.verdict)
    create(status,'p',d.reason)
    if(validFocus){
      const focus=button(status,'原判定位',()=>jump(d.at_ms))
      focus.dataset.driveFocus=String(d.at_ms)
    }
    const theme=button(status,'浅色',()=>{
      root.dataset.driveTheme=root.dataset.driveTheme==='light'?'dark':'light'
      select(ms)
    })
    theme.dataset.driveThemeSwitch=''
    if(root.dataset.driveTheme!=='light')root.dataset.driveTheme='dark'
    const chart=create(main,'div',null,'drive-chart')
    const legend=create(chart,'div',null,'drive-legend')
    const lines=series.filter(([key])=>d.samples.some(row=>Number.isFinite(row[index[key]])))
    const values=lines.map(([key,title])=>{
      const cell=create(legend,'span',title+' ')
      cell.dataset.driveSeries=key
      return create(cell,'b')
    })
    const canvas=create(chart,'canvas')
    const controls=create(chart,'div',null,'drive-controls')
    const cursor=create(controls,'output')
    const prev=button(controls,'上一拍',()=>select(ms-50))
    const range=create(controls,'input')
    range.type='range';range.min='0';range.max=String(d.last_ms);range.step='50'
    range.disabled=d.last_ms===0
    range.setAttribute('aria-label','选择 50 ms 实录帧')
    range.oninput=()=>select(Number(range.value))
    const next=button(controls,'下一拍',()=>select(ms+50))
    const play=button(controls,'播放所选帧',()=>jump(ms),'primary')
    play.dataset.drivePlay=''
    const now=create(chart,'div',null,'drive-now')
    const headings=create(now,'div')
    const hint=create(now,'small','阴影为触点实测断开')
    hint.title='上图为速度，下图为净距。缺失读数处断线。'
    const links=events(tools,main,d,w,jump)
    const header=create(main,'h3',null,'drive-heading')
    const readout=create(main,'div',null,'drive-readout')
    const fields=d.names.map(name=>{
      const cell=create(readout,'div')
      create(cell,'span',labels[name])
      const b=create(cell,'b')
      b.dataset.driveField=name
      return b
    })
    sources(create,main,d,w)
    const paint=plot(canvas,d,index,lines,select)
    function select(t){
      if(!frame(t,d.last_ms))return
      ms=t
      const row=d.samples[ms/50],light=root.dataset.driveTheme==='light'
      const get=k=>format(row[index[k]],k)
      theme.textContent=light?'深色':'浅色'
      theme.setAttribute('aria-label','切换到'+theme.textContent+'面板')
      range.value=String(ms)
      range.setAttribute('aria-valuetext',time(ms)+' · 第 '+(ms/50+1)+' 帧')
      prev.disabled=ms===0;next.disabled=ms===d.last_ms
      cursor.dataset.driveCursor=String(ms)
      cursor.textContent=time(ms)+' / '+time(d.last_ms)
      header.textContent='原始帧 · '+time(ms)+' · '+(ms/50+1)+' / '+d.samples.length
      readout.dataset.driveMs=String(ms)
      fields.forEach((b,k)=>{
        b.dataset.driveRaw=JSON.stringify(row[k])
        b.title=d.names[k]+' = '+b.dataset.driveRaw
        b.textContent=get(d.names[k])
      })
      lines.forEach(([k,,dark,bright],i)=>{
        values[i].textContent=get(k)
        values[i].parentNode.style.color=light?bright:dark
      })
      for(const link of links)link.setAttribute('aria-current',String(Number(link.dataset.driveAt)===ms))
      headings.textContent='触点 '+get('contact')+' · 发送 '+get('offer')+' · 原生 '+get('receipt')+
        ' · LP 停因 '+get('cause')+'　｜　左借 '+get('left')+' · 右借 '+get('right')+
        ' · 超车 '+get('overtake')+' · 首项拒因 '+get('block')
      paint(ms,light)
    }
    select(ms)
  }
  return {render}
})()
