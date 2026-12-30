'use strict'

// Read-only S integration. A recording, a task result and a control receipt are
// independent facts. In particular an independent stop is never a NAV result.
window.t100P2=(()=>{
  const el=(parent,tag,value)=>{
    const n=document.createElement(tag)
    if(value!=null)n.textContent=value
    parent.append(n)
    return n
  }
  const button=(parent,label,fn)=>{
    const b=el(parent,'button',label)
    b.type='button';b.onclick=fn
    return b
  }
  const text=(n,v)=>{if(n.textContent!==v)n.textContent=v}
  const value=v=>v==null||v===''?'缺测':typeof v==='object'?JSON.stringify(v):String(v)
  const flag=(v,yes,no)=>v===true?yes:v===false?no:'缺测'
  const num=(v,unit,n=2)=>Number.isFinite(v)?v.toFixed(n)+' '+unit:'缺测'
  const time=t=>Number.isFinite(t)?num(t/1000,'s'):'缺测'
  const name=p=>[p.case_id,p.label,p.repeat!=null?'第 '+p.repeat+' 次':''].filter(Boolean).join(' · ')
  const phases={idle:'空闲',preparing:'准备中',running:'导航中',stopping:'正在停车',held:'已暂停',
    cancelling:'正在取消',cancelled:'已取消',arrived:'已到达',rejected:'已拒绝',fault:'故障锁定'}
  const behaviors={follow:'跟踪',avoid_left:'左绕',avoid_right:'右绕',stop:'停车',invalid:'不可执行'}
  function checkRun(run,expected,live=false){
    const m=run?.snapshot?.p2_mvp
    if(!run?.run_id||!m)return '无对应 P2 录制'
    if(expected?.run_id&&expected.run_id!==run.run_id)return '运行编号不一致'
    if(!m.case_id||m.repeat==null||m.case_id!==expected?.case_id||m.repeat!==expected?.repeat)
      return '场景或重复次数不一致'
    // The live endpoint returns run.listing() directly, before catalog verification.
    if(live)return run.status==='recording'?'':'该运行未在录制'
    if(run.status!=='complete'||m.complete!==true||!Number.isSafeInteger(run.frame_count)||run.frame_count<=0)
      return '目录未确认完整录制或有效帧数'
    return ''
  }
  function checkFrame(packet,run){
    if(!packet?.frame)return '该时刻缺帧'
    const p=packet.frame.p2
    if(!p||!Number.isFinite(packet.sample_ms))return '缺少 P2 帧或时间戳'
    if(p.case_id!==run.snapshot.p2_mvp.case_id||p.context?.task!==run.run_id||
        (run.ego&&run.ego!==p.context?.ego))
      return '帧与运行编号或场景不匹配'
    if(packet.frame.sim_ms!=null&&packet.frame.sim_ms!==packet.sample_ms)return '原始帧时刻不匹配'
    if(!Array.isArray(packet.native?.ego)||packet.native.ego.length!==3||
        !packet.native.ego.every(Number.isFinite))return '缺少原生主车位置'
    return ''
  }
  // P2 uses the delivered planning input, never scene truth or P1 wire topics.
  function layers(packet){
    const p=packet.frame.p2,obs=p.input?.observations,h=obs?.header,ctx=p.context
    const result={gp:packet.layers?.gp,state:'missing'}
    if(obs?.complete!==true||h?.source!=='perception'||!ctx?.task||h.instance!==ctx.task||
        !Object.keys(ctx).every(key=>ctx[key]===h.context?.[key])||
        !Number.isSafeInteger(h.stamp_ms)||!Number.isSafeInteger(h.expires_ms)||
        h.stamp_ms<0||h.stamp_ms>packet.sample_ms||h.expires_ms<=h.stamp_ms||
        !Array.isArray(obs.objects)||!obs.objects.every(o=>o?.pose&&
          [o.pose.x,o.pose.y,o.pose.yaw,o.length,o.width].every(Number.isFinite)&&o.length>0&&o.width>0))
      return result
    const expired=packet.sample_ms>=h.expires_ms
    return {...result,state:expired?'expired':'ok',expired,sample:h.stamp_ms,expires:h.expires_ms,
      objects:obs.objects.map(o=>({...o.pose,length:o.length,width:o.width}))}
  }
  function routeNote(p,gp){
    if(p.gp?.ok===false)return 'P2 · GP 已拒绝 · '+value(p.gp.reason)
    if(!gp?.points?.length)return p.gp?.ok===true?'P2 · GP 路线几何缺失':'GP 缺失'
    const stamp=gp.observed??gp.sample
    return 'P2 · GP '+(Number.isFinite(stamp)?time(stamp):'路线时刻缺测')
  }

  function locate(item,run){
    const t=item.at_ms
    return Number.isSafeInteger(t)&&t>=(run.first_ms??0)&&t<=(run.last_ms??-1)&&t%(run.step_ms||50)===0?
      t:run.first_ms??0
  }

  const units={
    collision:'碰撞',boundary:'越界',clearance:'最小净距',unauthorized:'未经授权通行',wrong_restart:'错误恢复',
    arrival_error:'终点误差',completion:'任务完成',recovery:'恢复',response:'决策响应',duration:'行驶时长',
    mean_speed:'平均速度',detour:'绕行增量',switches:'行为切换',invalid_stop:'无故停滞',wrong_decision:'决策矛盾',
    wait:'等待时长',accel:'纵向加速度',lat_acc:'横向加速度',jerk:'Jerk',curvature_change:'曲率变化',
    steer_jitter:'转向抖动',cpu_pct:'进程 CPU',rss_mib:'进程内存',
    planning:'规划 SDK',control:'控制 SDK',c1_round_trip_ms:'C1 往返',c1_processing_ms:'C1 处理',
    planner_compute_ms:'规划计算',planner_round_trip_ms:'规划往返',
    mean:'均值',max:'峰值',timeout:'超时率',p95:'P95',p99:'P99'
  }
  const label=key=>key.split('.').map(k=>units[k]||k).join(' ')
  // Translate only known decisions. Module details and raw evidence keep the wire value.
  const reasons=new Map(Object.entries({
    route_activated:'路线已生效',resume_revalidated:'恢复条件已复核','unreachable:B':'目标不可达',
    pause_received:'收到暂停请求',stopping_for_pause:'暂停制动中',pause_stopped:'暂停已停稳',
    'cancellation_pending:cancel':'正在取消任务',cancel_stopped:'停稳后取消',
    perception_invalid_or_expired:'感知无效或过期',goal_stopped:'已到达并停稳',
    clear:'本帧未检出目标',constraints_checked:'已核对障碍约束',
    static_clear_pending:'等待确认路障清除',crossing_clear_pending:'等待确认横穿区域清空',
    route_follow:'沿路线行驶',goal_hold:'目标处保持停车',tracking:'跟踪轨迹',
    arrived:'到达处理',cancelling:'取消制动',cancelled:'已取消',held:'保持暂停',
    stopping:'制动中',rejected:'任务被拒',fault:'故障保护',brake:'制动',
    'ui:user':'用户暂停','operator:user':'用户暂停','supervisor:upstream':'上游暂停',
    release_received:'收到解除暂停请求',cancel_received:'收到取消请求',
    dispatched:'任务已下发',validated:'轨迹已校验',validated_stop_approach:'减速停车轨迹已校验',
    initial_idle:'初始驻车',accepted:'租约消息已接收',
    c1_lease_expired_or_withheld:'运动租约已过期或未获放行',
    'control_rejected:c1_lease_expired_or_withheld':'C1 拒绝执行，运动租约已过期或未获放行',
    stale_perception:'规划输入过期',planner_timeout:'规划超时',planner_exit:'规划进程退出',
    planner_wait:'等待规划回执',module_exit:'模块退出'
  }))
  const objectReasons=new Map(Object.entries({
    left_entry:'开始绕行',left_pass:'正在通过障碍',left_return:'正在回归原路线',
    retained_footprint:'沿用静障占用轮廓',
    road_blocked:'道路阻塞',crossing:'横穿冲突',crossing_unobserved:'暂未观测到横穿目标',
    left_not_permitted:'未获左绕许可'
  }))
  function explain(code){
    if(typeof code!=='string')return value(code)
    if(reasons.has(code))return reasons.get(code)
    const retained=/^(left_entry|left_pass|left_return):(\d+):retained_footprint$/.exec(code)
    if(retained)return objectReasons.get(retained[1])+' #'+retained[2]+'（沿用静障占用轮廓）'
    const match=/^(?:(approach_stop|scene_stop):)?([a-z_]+):(\d+)$/.exec(code)
    if(match&&objectReasons.has(match[2])){
      const location=objectReasons.get(match[2])+' #'+match[3]
      if(!match[1])return location
      if(['road_blocked','crossing','crossing_unobserved','left_not_permitted'].includes(match[2]))
        return location+(match[1]==='approach_stop'?' · 减速接近停车点':' · 请求停车')
    }
    if(code==='scene_stop:crossing_clear_pending'||code==='scene_stop:static_clear_pending')
      return '保持停车，'+reasons.get(code.slice('scene_stop:'.length))
    return value(code)
  }
  function withCode(code){
    const label=explain(code),raw=value(code)
    return label===raw?raw:label+' · '+raw
  }
  const outcomes=new Map(Object.entries({
    goal_stopped:'到达目标并停稳','unreachable:B':'目标不可达，已拒绝',
    cancel_stopped:'已确认停稳，任务取消',planner_timeout:'规划超时，已撤权',planner_exit:'规划退出，已撤权',
    perception_invalid_or_expired:'感知无效或过期，进入故障保护'
  }))
  function reasonText(reason){
    if(!reason)return '未提供原因'
    return value(reason).split(' · ').map(part=>outcomes.get(part)||
      explain(part).replace('planning.timeout, control.timeout','规划与控制 SDK 的逐周期超时标志')).join(' · ')
  }
  const delay=ns=>Number.isFinite(ns)&&ns>=0?num(ns/1e6,'ms',3):'缺测'
  const scalar=v=>Number.isFinite(v)?String(Number(v.toPrecision(7))):'缺测'
  const modes={controlled:'受控停车',held:'零速持停',hard:'全制动'}
  const stopReasons={braking:'制动中',zero_speed:'实测零速',stop_unauthorized:'无受控停车授权',
    invalid_clearance:'净距证据无效',invalid_stop_time:'时间不连续',invalid_speed_pair:'速度对无效',
    discontinuous_measurement:'实测不连续',motion_after_stop:'停后再次运动',
    unexpected_brake_response:'实测响应偏离',impossible_acceleration:'加速度异常',
    no_braking_envelope:'停车包络无解',no_hold_envelope:'持停包络无解',insufficient_clearance:'净距不足'}
  function stopMode(p){
    const stop=p.control?.diagnostics?.stop
    if(p.control?.receipt?.accepted===false)return 'C1 拒绝执行'
    if(!stop){
      if(p.control?.receipt?.accepted!==true)return 'C1 回执缺测'
      if(p.decision?.permission?.move!==true)return '停车模式缺测'
      if(p.control?.diagnostics?.lease_enabled!==true)
        return p.control?.diagnostics?.lease_enabled===false?'运动租约未启用':'运动租约状态缺测'
      return p.decision?.trajectory?.behavior==='stop'?'规划请求停车':'规划允许运动'
    }
    return (Object.prototype.hasOwnProperty.call(modes,stop.mode)?modes[stop.mode]:'未知停车模式')+' · '+value(stop.mode)
  }
  function leaseGap(diag,ms){
    const gap=diag?.lease_gap_s
    return Number.isFinite(gap)&&gap>=0?num(gap*1000,'ms',3):
      ms===0&&gap===null?'首拍无前值':'缺测'
  }
  function planningInput(f){
    if(!f.p2)return '规划输入　缺测'
    const obs=layers({frame:f,sample_ms:f.sim_ms})
    if(obs.state==='missing')return '规划输入　缺测或身份不符'
    return '规划输入　'+(obs.expired?'已过期':'有效期内')+' · '+time(obs.sample)+' 至 '+time(obs.expires)
  }
  // Show only the independently delivered S view here. It must never
  // supply missing perception to NAV, LD, LP or the object overlay.
  function witness(f){
    const p=f.p2||{},v=p.stop_view,h=v?.header,ctx=p.context,t=f.sim_ms
    const raw=f.observation,cap=raw?.capture,u=p.decision?.permission
    if(!v)return u?.move===true?'运动帧未请求':'缺证'
    const empty=a=>Array.isArray(a)&&a.length===0
    if(!Number.isSafeInteger(t)||t<0||!ctx?.task||u?.move!==false||
        h?.source!=='stop_monitor'||h.instance!==ctx.task||h.version!==1||
        !Object.keys(ctx).every(k=>ctx[k]===h.context?.[k])||
        h.stamp_ms!==t||h.expires_ms!==t+100||h.sequence!==t/50+1||
        !Number.isSafeInteger(v.grant)||v.grant!==u.grant||v.sample_expires_ms!==t+500||
        !/^[a-f0-9]{64}$/.test(v.profile_sha256)||raw?.source!=='S'||raw.mode!=='ideal'||
        raw.state!=='empty'||raw.override!==null||!empty(raw.objects)||!empty(raw.discarded)||
        raw.sample_ms!==t||raw.delivered_ms!==t||raw.expires_ms!==v.sample_expires_ms||
        cap?.ms!==t||cap.due_ms!==t||cap.expires_ms!==raw.expires_ms||
        !empty(cap.ids)||!empty(cap.false_ids)||!empty(cap.missed)||!cap.offsets_m||
        Object.keys(cap.offsets_m).length!==0||!empty(raw.transitions)||raw.sample_event!==null||
        !['x','y','yaw'].every(k=>Number.isFinite(f[k])&&f[k]===v.pose?.[k]&&f[k]===raw.pose?.[k]))
      return '缺证或时刻、身份、空域记录不符'
    return 'S 同拍空观测 · '+time(t)+' · 仅供停车'
  }
  function appliedLine(f){
    const a=f.control
    if(!a||!Number.isFinite(a.brake))return '本拍实际制动　缺测'
    const initial=f.sim_ms===0&&a.source_ms===null&&a.reason==='initial_idle'
    const source=initial?'初始驻车':a.source_ms===f.sim_ms-50&&Number.isSafeInteger(a.source_ms)?
      '来自 '+time(a.source_ms):'来源缺证或非相邻拍'
    return '本拍实际制动　'+scalar(a.brake)+' · '+source
  }
  function eventNote(p){
    const events=p.input?.events,results=p.decision?.event_results
    if(!Array.isArray(results)||!results.length)return ''
    const aligned=Array.isArray(events)&&events.length===results.length
    return results.map((result,i)=>{
      const event=aligned&&events[i]
      const source=event?.header?.source
      const actor=source==='operator'?'用户':source==='supervisor'?'上游':source
      const outcome=flag(result?.ok,'已受理','未受理')
      return '\n请求回执　'+(actor?actor+' · ':'')+explain(result?.reason)+' · '+outcome
    }).join('')
  }
  function faultNote(fault){
    if(!fault||typeof fault!=='object')return value(fault)
    const code=fault.observed||fault.kind
    return [code&&withCode(code),fault.detail&&withCode(fault.detail),Number.isFinite(fault.observed_ms??fault.at_ms)&&
      time(fault.observed_ms??fault.at_ms)].filter(Boolean).join(' · ')||value(fault)
  }
  function deadline(item,run,issue){
    const proof=item.deadline_evidence,s=proof?.summary
    const flags={absent:'未提供',partial:'部分缺失或异常',complete:'完整'}
    const status=Object.prototype.hasOwnProperty.call(flags,proof?.native_flags)?flags[proof.native_flags]:'未知'
    const bound=!issue&&proof?.verified===true&&s?.run_id===item.run_id&&
      Number.isSafeInteger(s?.steps)&&s.steps>0&&s.steps===run?.frame_count
    const state=bound?'已核验 '+s.steps+' 拍':proof?.verified===false?
      '未核验 · '+(proof.error||'缺少有效证据'):proof?.verified===true?
      '缺证 · 运行或帧数无法核对':'缺证'
    return '原生逐周期超时字段　'+status+'\n独立时限回执　'+state
  }
  function reportMetrics(proof,item,open){
    if(!item.metrics||!item.evidence)return
    const details=el(proof,'details')
    el(details,'summary','六维指标与分段诊断')
    const groups=new Map()
    for(const [key,m] of Object.entries(item.metrics)){
      if(!m||!m.dimension)continue
      const title=m.reference?'分段诊断 · 不替代 SDK 指标':m.dimension
      if(!groups.has(title)){
        const g=el(details,'section')
        g.className='p2-metrics'
        el(g,'strong',title)
        groups.set(title,g)
      }
      const row=el(groups.get(title),'div')
      const applicable=m.verdict!=='不适用'
      const val=applicable&&Number.isFinite(m.value)?String(Number(m.value.toPrecision(6)))+' '+m.unit:'—'
      const bound=applicable?(m.direction==='lower'?'≤ ':'≥ ')+m.limit+' '+m.unit:''
      const name=el(row,'span',label(key)+'　'+val+'　'+bound)
      name.title=key+' · '+m.method+' · '+m.samples+' 个样本'
      const state=el(row,'b',m.verdict)
      state.dataset.status=m.verdict
      if(m.reason)el(row,'small',m.reason)
      if(open&&Number.isSafeInteger(m.ms)&&m.verdict==='失败')open(row,key,m.ms)
    }
  }

  let showReport
  async function install({list,batches,request,guard,openHistory,openLive}){
    let cfg
    try{cfg=await request('/api/config?roads=0')}catch{return}
    if(cfg?.p2_mvp!==true||!list.isConnected)return false
    if(batches)batches.hidden=true
    const menu=document.createElement('div')
    menu.className='t100-p2-actions'
    list.before(menu)
    showReport=()=>guard(async()=>{
      const [report,index]=await Promise.all([request('/api/p2/report'),request('/api/runs')])
      if(!Array.isArray(report.runs)||!Array.isArray(index.runs))throw Error('P2 报告或录制目录缺失')
      show(report,index.runs,(r,t)=>guard(()=>openHistory(r.run_id,t,'',r.snapshot.p2_mvp)))
    })
    button(menu,'P2 MVP 验收报告',showReport).id='t100-p2-report'
    button(menu,'查看 P2 实况',()=>guard(async()=>{
      const live=await request('/api/p2/live')
      if(!live.run||!live.packet)throw Error('暂无正在录制的 P2 运行')
      const issue=checkRun(live.run,live.run.snapshot?.p2_mvp,true)||checkFrame(live.packet,live.run)
      if(issue)throw Error(issue)
      return openLive(live)
    })).id='t100-p2-live'
    return true
  }

  function show(report,runs,open){
    const dialog=el(document.body,'dialog')
    dialog.id='t100-p2-dialog';dialog.setAttribute('aria-label','P2 MVP 验收报告')
    dialog.onclose=()=>dialog.remove()
    const top=el(dialog,'header')
    el(top,'strong',report.title||'P2 MVP 验收报告')
    button(top,'关闭',()=>dialog.close())
    const indexed=new Map()
    for(const r of runs)if(r?.run_id)indexed.set(r.run_id,indexed.has(r.run_id)?null:r)
    const records=report.runs.map(item=>{
      const run=indexed.get(item.run_id),claimed=item.complete===true
      const issue=claimed?(run===null?'目录中运行编号重复':checkRun(run,item)):item.reason||'无完整录制'
      const reason=claimed?reasonText(item.reason):issue
      // The report and catalog are read independently. Do not credit an unbound result.
      let verdict=item.verdict||'未判定'
      if(issue&&(claimed||/^(功能符合|通过|已通过|合格)/.test(verdict)))
        verdict=/^(失败|未通过|未触发|不通过)/.test(verdict)?verdict+' · 缺证':'缺证'
      return {item,run,issue,reason,verdict}
    })
    const count=records.filter(r=>!r.issue).length
    const filter=el(dialog,'nav')
    el(filter,'span','共 '+records.length+' 条 · 可回放 '+count+' 条 · 无可用回放 '+(records.length-count)+' 条')
    const search=el(filter,'input')
    search.type='search';search.placeholder='场景、结论、原因或运行编号';search.setAttribute('aria-label',search.placeholder)
    const select=el(filter,'select');select.setAttribute('aria-label','筛选回放状态')
    for(const s of ['全部记录','可回放','无可用回放'])el(select,'option',s)
    const area=el(dialog,'div'),table=el(area,'table'),head=el(el(table,'thead'),'tr')
    for(const x of ['场景 / 次数','逐次结论','原因与证据','原生回放'])el(head,'th',x)
    const body=el(table,'tbody')
    const empty=el(area,'p','暂无匹配记录')
    function update(){
      body.replaceChildren()
      const q=search.value.trim().toLowerCase()
      for(const {item,run,issue,reason,verdict} of records){
        if(select.selectedIndex===1&&issue||select.selectedIndex===2&&!issue)continue
        const timing=issue?'':deadline(item,run,issue)
        if(![name(item),verdict,item.reason,reason,item.run_id,issue,timing].join(' ').toLowerCase().includes(q))continue
        const row=el(body,'tr')
        el(row,'td',name(item))
        el(row,'td',verdict)
        const proof=el(row,'td',reason)
        proof.title=item.reason||''
        const atState=el(row.children[1],'small',!issue?'实录完整':
          item.complete===true?'录制目录复核缺证':'无完整实录')
        atState.dataset.recording=issue?'missing':'complete'
        if(timing){
          const line=el(proof,'small',timing)
          line.style.whiteSpace='pre-line'
          line.dataset.deadline=''
        }
        if(!issue)reportMetrics(proof,item,(parent,key,ms)=>{
          if(locate({at_ms:ms},run)!==ms)return
          const go=button(parent,'定位 · '+time(ms),()=>{dialog.close();open(run,ms)})
          go.dataset.metric=key
        })
        const more=el(proof,'details')
        el(more,'summary','运行编号与原始指标')
        const raw={run_id:item.run_id??null,reason:item.reason??null,complete:!issue,
          recording_error:item.recording_error,dispatch_error:item.dispatch_error}
        if(issue)raw.issue=issue
        else Object.assign(raw,{at_ms:item.at_ms??null,metrics:item.metrics??null,
          evidence:item.evidence??null,deadline_evidence:item.deadline_evidence??null})
        el(more,'pre',JSON.stringify(raw,null,2))
        const action=el(row,'td'),at=issue?null:locate(item,run)
        const jump=button(action,issue?'不可回放':'回放 · '+time(at),()=>{
          if(issue)return
          dialog.close()
          open(run,at)
        })
        jump.disabled=!!issue
        if(item.run_id)jump.dataset.p2Run=item.run_id
        if(issue)el(action,'small',issue)
        else {
          jump.dataset.at=String(at)
          if(item.at_ms!==at)el(action,'small','定位时间缺证，从起点查看')
          const markers=item.evidence?.markers
          if(Array.isArray(markers)&&markers.length) {
            const group=el(proof,'details')
            el(group,'summary','关键时刻与超限项')
            for(const point of markers) {
              const ms=point?.at_ms
              if(!Number.isSafeInteger(ms)||locate(point,run)!==ms||!point.label)continue
              const go=button(group,point.label+' · '+time(ms),()=>{
                dialog.close()
                open(run,ms)
              })
              go.dataset.p2At=String(ms)
            }
          }
        }
      }
      empty.hidden=body.children.length>0
    }
    search.oninput=select.onchange=update
    el(dialog,'footer','完整录制包含失败运行。点击回放后，可从「时间线与证据」核查时间线、车辆曲线与原始帧。')
    update();dialog.showModal()
  }

  function decision(host){
    const panel=el(host,'aside');panel.id='t100-decision';panel.className='p2'
    const top=el(panel,'header'),identity=el(top,'strong')
    const fold=button(top,'收起',()=>{
      fold.textContent=panel.classList.toggle('compact')?'展开':'收起'
      window.t100Layers.redraw()
    })
    const versions=el(panel,'small'),content=el(panel,'div')
    function group(label,open=true){
      const d=el(content,'details')
      d.open=open;el(d,'summary',label)
      return el(d,'section')
    }
    const summary=group('当前决策及原因'),intent=el(summary,'p'),execution=el(summary,'p'),
      warning=el(summary,'p'),limits=el(summary,'strong')
    execution.className='execution';warning.className='p2-alert'
    const statuses=group('模块状态')
    const modules=['任务管理','NAV 导航','地图','GP 全局规划','LD 场景约束','LP 行为与轨迹','C1 执行控制'].map(label=>{
      const d=el(statuses,'details'),head=el(d,'summary'),body=el(d,'p')
      return (state,description,us)=>{
        text(head,label+' · '+state)
        text(body,description+(Number.isFinite(us)?'\n耗时　'+num(us,'μs',1):''))
      }
    })
    const protection=el(statuses,'details'),protectionLabel=el(protection,'summary')
    const authority=el(protection,'p'),monitor=el(protection,'p'),braking=el(protection,'p')
    const applied=el(summary,'p'),pair=el(summary,'p')
    let prior,seekAt
    const next=button(summary,'查看下一拍实际',()=>{
      if(!next.disabled&&Number.isSafeInteger(seekAt))window.t100HistoryPlayback?.seek?.(seekAt)
    })
    el(statuses,'small','作业管理 · 本阶段未启用')
    const measurements=el(group('车辆状态'),'dl')
    const fields=['实际速度','C1 目标速度','加速度','Jerk','横向偏差','制动','油门','障碍物净距','路界净距下界','两帧间路界下界','碰撞'].map(label=>{
      el(measurements,'dt',label)
      return el(measurements,'dd')
    })
    const footer=el(panel,'footer')
    button(footer,'时间线与证据',()=>window.t100Analysis.open())
    if(showReport)button(footer,'验收报告',showReport)
    el(content,'small','单 T100 仿真 · 只读。设备作业、改路授权与多车联动尚未接入。')
    function update(packet,record){
      const f=packet.frame||{},p=f.p2||{},d=p.decision||{},independent=d.origin==='independent_guard'
      const c=p.control||{},r=c.receipt,a=independent?null:d.permission,ld=independent?null:d.constraints
      const lp=independent?null:d.trajectory,ctx=p.context||{},gp=p.gp,map=p.map
      const mission=independent?null:d.mission,diag=c.diagnostics
      const ms=f.sim_ms,u=d.permission,stop=diag?.stop
      const phase=independent?'独立保护':phases[a?.phase]||value(a?.phase)
      const behavior=behaviors[lp?.behavior]||value(lp?.behavior)
      const missing=independent?'规划进程无本帧回执':'缺测'
      const elapsed=independent?{}:d.elapsed_us||{}
      const pauses=Array.isArray(d.pauses)?d.pauses.map(withCode).join('、')||'无':'缺测'
      text(identity,(ctx.ego||'主车')+' · '+phase+' · '+time(packet.sample_ms))
      const selection=[record.selected?.planning||record.version?.name||record.version?.id,
        record.selected?.control||record.control?.name||record.control?.id].map(value).join(' / ')
      text(versions,name(record.snapshot.p2_mvp)+'\n录制版本　'+selection)
      const pauseLabels=Array.isArray(d.pauses)?d.pauses.map(explain).join('、')||'无':'缺测'
      const planLabel=a?.move===false&&lp===null?'已撤权或未授权，无执行轨迹':
        lp==null?missing:behavior+' · '+explain(lp.reason)
      text(intent,independent?'NAV、LD、LP 缺测 · 由独立保护层处理':
        'NAV　'+explain(a?.reason)+'\n暂停来源　'+pauseLabels+'\nLD　'+explain(ld?.reason)+'\nLP　'+planLabel+eventNote(p))
      const lease='租约　'+flag(diag?.lease_received,'已实收','未实收')+' · '+
        flag(diag?.lease_enabled,'已启用','未启用')
      text(execution,'C1　'+explain(c.reason)+' · 指令'+flag(r?.accepted,'已受理','未受理')+
        (r?.accepted===false||u?.move===true&&diag?.lease_enabled===false?'\n'+lease:'')+
        '\n停稳　'+flag(r?.stopped,'已确认','未停稳')+' · 到位　'+flag(r?.at_goal,'已确认','未确认'))
      const state=stopMode(p)
      text(protectionLabel,'保护与制动 · '+state)
      text(authority,'权限 #'+value(u?.grant)+' · '+flag(u?.move,'允许运动','禁止运动')+
        '\n授权原因　'+withCode(u?.reason)+'\n独立保护　'+(independent?withCode(p.protection||u?.reason):
          p.protection?withCode(p.protection):'本帧未记录触发'))
      const inputState=planningInput(f),viewState=witness(f)
      text(monitor,inputState+'\n停车见证　'+viewState)
      text(braking,'制动模式　'+state+(stop?'\n原因　'+
        (Object.prototype.hasOwnProperty.call(stopReasons,stop.reason)?stopReasons[stop.reason]+' · ':'')+
        value(stop.reason)+'\n剩余　'+value(stop.remaining_steps)+' 拍 · 需 '+num(stop.required_m,'m',3)+
        '\n可用净距　'+num(stop.available_m,'m',3):'')+
        '\n实际施加　'+flag(f.control?.accepted,'采纳指令','未采纳指令')+' · '+withCode(f.control?.reason))
      text(applied,'本拍制动指令　'+scalar(c.brake)+(stop?' · '+state:'')+'\n'+appliedLine(f))
      // Pair only frames that were actually rendered in sequence for this
      // recording. A seek across a gap must not inherit an earlier command.
      const valid=Number.isSafeInteger(ms)&&ms>=0&&packet.sample_ms===ms&&
        record.run_id&&ctx.task===record.run_id&&p.case_id===record.snapshot.p2_mvp.case_id
      const paired=valid&&prior?.id===record.run_id&&prior.ms+50===ms
      let note=''
      if(paired){
        const a=f.control
        if(a?.source_ms!==prior.ms||!Number.isFinite(a.brake)||!Number.isFinite(prior.brake))
          note='相邻拍制动证据缺失或来源不符'
        else if(prior.accepted!==true||a.accepted!==true)
          note='前拍指令未确认采纳 · 以本拍实际为准'
        else note='前拍指令 '+scalar(prior.brake)+' · '+(prior.brake===a.brake?'制动量一致':'制动量不符')
      }
      text(pair,note)
      prior=valid?{id:record.run_id,ms,brake:c.brake,accepted:r?.accepted}:null
      seekAt=valid&&Number.isSafeInteger(record.last_ms)&&ms+50<=record.last_ms?ms+50:null
      next.disabled=seekAt==null||typeof window.t100HistoryPlayback?.seek!=='function'
      text(next,seekAt==null?(record.p2_live?'下一拍待录制':'无下一拍实录'):'查看下一拍实际 · '+time(seekAt))
      const rejection='control_rejected:'+diag?.fault
      const hasRejection=!!diag?.fault&&(p.protection===rejection||f.failed===rejection)
      const failures=[f.failed,p.fault&&faultNote(p.fault),p.protection,!hasRejection&&diag?.fault,independent&&d.permission?.reason,
        r?.accepted===false&&!hasRejection&&'C1 拒绝执行',
        f.p2&&typeof r?.accepted!=='boolean'&&'C1 回执缺测',
        Array.isArray(packet.gaps)&&packet.gaps.length&&'帧缺口 · '+value(packet.gaps),
        inputState.includes('已过期')&&inputState,
        stop?.mode==='controlled'&&viewState.startsWith('缺证')&&'独立停车见证缺证',
        stop&&stop.brake!==c.brake&&'停车诊断与指令制动量不符',
        !independent&&d.validation?.ok===false&&d.validation.reason,
        ...(Array.isArray(d.event_results)?d.event_results:[]).filter(e=>e?.ok===false).map(e=>e.reason)].filter(Boolean)
      text(warning,failures.length?[...new Set(failures.map(explain))].join(' · '):!f.p2?'该帧无 P2 证据':'')
      const boundary=Number.isFinite(ld?.stop_before_s)?'停车界限 s ≤ '+num(ld.stop_before_s,'m'):''
      text(limits,['LD 限速　'+num(ld?.speed_limit,'m/s'),boundary].filter(Boolean).join(' · '))
      modules[0](flag(mission?.active,'执行中','无活动任务'),
        independent?missing:'任务　'+value(ctx.task)+'\n阶段　'+value(ctx.stage)+' · 运行代次 '+value(ctx.epoch)+
        (mission?'\n待处理　'+value(mission.pending)+' · 已结案　'+value(mission.completed)+'（含取消、失败和拒绝）'+
        '\n原因　'+withCode(mission.reason):'\n无任务队列回执')+'\n结果登记　'+flag(d.settled,'已登记','未登记'))
      modules[1](independent?'缺测':phase,a?'授权 #'+value(a.grant)+' · '+flag(a.move,'允许运动','禁止运动')+
        '\n原因　'+withCode(a.reason)+'\n暂停来源　'+pauses:missing,elapsed.nav)
      modules[2](map?.id?value(map.id).slice(0,12):'缺测','地图　'+value(map?.id)+'\n基础图版本　'+value(ctx.map)+' · 场景版本 '+value(ctx.scene)+
        '\n边　'+value(map?.edges),gp?.elapsed_us?.map)
      modules[3](flag(gp?.ok,'已规划','已拒绝'),'路线版本　'+value(gp?.route_rev)+
        '\n边序　'+value(gp?.edges)+'\n原因　'+withCode(gp?.reason),gp?.elapsed_us?.gp)
      modules[4](flag(ld?.stop,'要求停车',boundary?'前方限停':'未要求停车'),ld?'原因　'+withCode(ld.reason)+
        '\n速度上限　'+num(ld.speed_limit,'m/s')+(boundary?'\n'+boundary:''):missing,elapsed.ld)
      const checked=d.validation?.reason||lp?flag(d.validation?.ok,'通过','未通过'):'无结果'
      modules[5](behavior,independent?missing:'原因　'+withCode(lp?.reason)+'\n轨迹点　'+value(lp?.points?.length)+
        '\n校验　'+checked+' · '+withCode(d.validation?.reason),elapsed.lp)
      modules[6](flag(r?.accepted,'已受理','未受理'),'回执　'+time(r?.header?.stamp_ms)+' · 授权 #'+value(r?.grant)+
        '\n原因　'+withCode(c.reason)+'\n转向输入　'+value(c.steer)+
        '\n处理耗时　'+delay(diag?.processing_ns)+'\n服务往返　'+delay(diag?.round_trip_ns)+
        '\n'+lease+' · '+withCode(diag?.lease_reason)+
        '\n实收间隔　'+leaseGap(diag,ms)+'\n实收轨迹　'+value(diag?.trajectory_points)+' 点 · '+
        flag(diag?.tracker_executed,'已跟踪','未跟踪')+
        '\n测量　'+time(diag?.measurement_stamp_ms)+' · 请求 #'+value(diag?.request_seq)+
        '\n连续低速　'+num(diag?.stationary_ms,'ms',0))
      const values=[num(f.speed,'m/s'),num(c.target_speed,'m/s'),num(f.acceleration,'m/s²'),
        Number.isFinite(f.jerk)?num(f.jerk,'m/s³'):'见运行分析',num(c.cte,'m',3),num(c.brake,''),num(c.throttle,''),num(f.clearance,'m'),
        num(f.road_margin,'m',3),num(f.swept_road_lower_m,'m',3),flag(f.collision,'已检测到','未检测到')]
      fields.forEach((n,i)=>text(n,values[i]))
      panel.dataset.run=record.run_id
      panel.dataset.origin=d.origin||''
      return null
    }
    return {panel,update}
  }

  function evidence(trace,f,expanded){
    const p=f.p2||{},d=p.decision||{},guard=d.origin==='independent_guard'
    const group=(title,source,data)=>{
      const n=el(trace,'details')
      n.open=!!expanded[trace.children.length-1]
      el(n,'summary',title)
      el(n,'small',source)
      // Do not serialise thousands of unopened trajectory points on each live update.
      let loaded=false
      const populate=()=>{if(n.open&&!loaded){el(n,'pre',JSON.stringify(data??null,null,2));loaded=true}}
      n.ontoggle=populate;populate()
      return n
    }
    const stage=group('场景与触发','S 仿真输入及本帧事件记录',
      {case_id:p.case_id,context:p.context,events:p.input?.events,world:f.world?.events,event_results:d.event_results})
    el(stage,'pre').dataset.events=''
    group('感知输入',planningInput(f)+' · 物体真值不能证明感知接收',
      {observations:p.input?.observations,objects:f.objects})
    const source=guard?'规划进程缺测，保护响应单列':'P2 规划输出'
    group('任务与 NAV 导航',source,guard?null:{mission:d.mission,permission:d.permission,settled:d.settled,pauses:d.pauses})
    group('地图与 GP 路径','当前运行绑定的地图与全局路线',{map:p.map,gp:p.gp})
    group('LD 场景约束',source,guard?null:d.constraints)
    group('LP 行为与轨迹',source,guard?null:{trajectory:d.trajectory,validation:d.validation})
    const diag=p.control?.diagnostics
    group('C1 执行控制','指令 '+scalar(p.control?.brake)+' · '+appliedLine(f)+
      ' · 实收间隔 '+leaseGap(diag,f.sim_ms),
      {control:p.control,applied:f.control,previous_receipt:p.input?.receipt})
    group('制动与停车见证',stopMode(p)+' · '+witness(f),
      {sim_ms:f.sim_ms,permission:d.permission,stop:diag?.stop??null,stop_view:p.stop_view??null,
        s_observation:f.observation??null,planning_observation_header:p.input?.observations?.header??null,
        command_brake:p.control?.brake??null,applied:f.control??null,
        lease_received:diag?.lease_received??null,lease_receive_s:diag?.lease_receive_s??null,
        lease_gap_s:diag?.lease_gap_s??null,trajectory_points:diag?.trajectory_points??null})
    group('故障与保护',guard?'独立保护层输出，规划进程无回执':'按帧记录故障与保护',
      {failed:f.failed,fault:p.fault,protection:p.protection,permission:d.permission,
        independent_guard:guard?d:undefined,control_fault:p.control?.diagnostics?.fault})
    group('车辆实际响应','仿真车体实测与 S 复算数据',
      {sim_ms:f.sim_ms,sdk_ms:f.sdk_ms,x:f.x,y:f.y,yaw:f.yaw,speed:f.speed,acceleration:f.acceleration,
        jerk:f.jerk,clearance:f.clearance,collision:f.collision,road_margin:f.road_margin,
        swept_road_lower_m:f.swept_road_lower_m,swept_clearance_lower_m:f.swept_clearance_lower_m})
    group('本帧原始证据','完整 S 帧，保留来源标识与缺失字段',f)
  }
  return {install,checkRun,checkFrame,name,decision,evidence,layers,routeNote}
})()
