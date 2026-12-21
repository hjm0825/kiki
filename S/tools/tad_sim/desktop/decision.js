'use strict'

// All times presented here share the SDK first-step origin. Keep each signal's own stamp.
window.t100Decision=(()=>{
  const fmt=(value,unit='',n=2)=>Number.isFinite(value)?value.toFixed(n)+' '+unit:'缺失'
  const time=ms=>Number.isFinite(ms)?fmt(ms/1000,'s'):'缺失'
  const text=(node,value)=>{if(node.textContent!==value)node.textContent=value}
  const node=(tag,parent,value)=>{
    const n=document.createElement(tag)
    if(value)n.textContent=value
    parent.append(n)
    return n
  }
  const reason=r=>({'cross-track error exceeds 0.5 m':'横向偏差超过 0.5 m，保护制动',
    tracking:'跟踪轨迹',planner_stop:'规划停车指令',stale_trajectory:'轨迹缺失或过期',
    trajectory_stop:'轨迹停车',waiting:'等待',stage_arrived:'本段到达',no_task_lease:'无任务许可'})[r]||r||'缺失'
  const behaviors=['未知','保持或通行','跟车','停车或请求重规划','绕障或换道']

  function mount(host,highlight){
    const panel=node('aside',host);panel.id='t100-decision'
    const title=node('header',panel),identity=node('strong',title),fold=node('button',title,'收起')
    fold.onclick=()=>{
      fold.textContent=panel.classList.toggle('compact')?'展开':'收起'
      window.t100Layers.redraw()
    }
    const versions=node('small',panel),content=node('div',panel)
    const timing=node('strong',content)
    timing.hidden=true
    function group(name,open=true){
      const g=node('details',content)
      node('summary',g,name);g.open=open
      return node('section',g)
    }
    const modules=group('模块状态',false)
    const cards=['任务管理','导航管理','全局规划','场景决策','局部规划','执行控制'].map(label=>{
      const detail=node('details',modules),summary=node('summary',detail),body=node('p',detail)
      return (status,source,when,input,output,error)=>{
        text(summary,label+' · '+status)
        text(body,['来源　'+source,'更新　'+time(when),'输入　'+input,'输出　'+output,'异常　'+(error||'未报告')].join('\n'))
      }
    })
    const section=group('当前决策及原因'),intent=node('p',section),execution=node('p',section)
    execution.className='execution'
    const cap=node('strong',section),limits=node('div',section)
    const lists=['生效约束','已解除约束'].map(label=>{
      const box=node('details',section),header=node('summary',box),list=node('section',box)
      return (items,draw)=>{
        text(header,label+'　'+(items?items.length:'—'))
        items??=[]
        const existing=new Map([...list.children].map(el=>[el.dataset.id,el]))
        for(const item of items){
          const row=existing.get(item.key)||node('div',list)
          existing.delete(item.key);row.dataset.id=item.key
          draw(row,item)
        }
        for(const row of existing.values())row.remove()
      }
    })
    const missing=node('small',section)
    const metrics=group('车辆状态'),readings=node('dl',metrics)
    const fields=['实际速度','轨迹目标','加速度','转向角','横向偏差','剩余距离'].map(label=>{
      node('dt',readings,label);return node('dd',readings)
    })
    const clocks=node('small',metrics)
    const footer=node('footer',panel)
    const actions=['改路授权','异常处置'].map((label,i)=>{
      const btn=node('button',footer,label)
      btn.onclick=()=>{
        window.t100Intervention.open()
        const target=document.querySelector('#iv-demo')
        target.closest('details').open=true
        target.querySelectorAll('button')[i].focus()
        target.scrollIntoView({block:'nearest'})
      }
      return btn
    })
    function update(p,record,selected){
      const f=p.frame||{},t=p.sample_ms,o=f.outputs||{},ld=o.ld,c=f.control||{},nav=f.navigation||{}
      const offset=f.sdk_ms-f.sim_ms,relative=t=>Number.isFinite(t)?t-offset:undefined
      const valid=ld?.valid&&f.sdk_ms-ld.sdk_ms>=0&&f.sdk_ms-ld.sdk_ms<=500
      const plan=p.observed_plan||{},tracker=o.tracker,report=tracker||o.recent_tracker
      const why=report?.reason||(!f.outputs?f.tracker_reason:null)
      const attempt=f.outputs?o.attempt_sdk_ms:f.task_start_ms
      const active=nav.active?'导航中':attempt!=null?'已派发':'等待派发'
      const q=f.q18
      timing.hidden=!q
      if(q){
        const notices=Object.entries(q.timeouts).map(([key,ms])=>
          (key==='start_ms'?'起步等待超时':'总时限已到')+' '+time(relative(ms)))
        text(timing,[q.elapsed_ms==null?'等待派发':'派发后 '+time(q.elapsed_ms),
          q.started_ms==null?'尚未起步':'起步 '+time(relative(q.started_ms)),
          ...q.business_wait,...notices,notices.length?(q.batch?'批量结束':'仅提示'):null,
          q.algorithm_failure].filter(Boolean).join(' · '))
      }
      const state=!p.frame?'缺帧':f.arrived?'已到达':f.failed?'失败':nav.requested?.op==='pause'?'已请求暂停':active
      const title=record.binding?.ego||record.ego||'T100 主车'
      text(identity,title+' · '+state+' · '+time(t))
      const roles=['planning','control']
      const selectedVersion=(k,i)=>record.binding?.[k]?.identity.version||record.selected?.[k]||
        (i?record.control:record.version)?.name||'缺失'
      const name=roles.map(selectedVersion).join(' / '),received=roles.map(k=>record.sdk_members?.[k]?.version||'缺失').join(' / ')
      text(versions,(received===name&&record.sdk_members?.planning?'SDK 回执 '+received:'选定 '+name+'　SDK 回执 '+received))
      const planTitle={valid:'轨迹有效',waiting:'等待轨迹',protective:'保护状态',missing:'轨迹缺失'}[plan.status]||'缺失'
      const behavior=valid?behaviors[ld.behavior]||String(ld.behavior):ld?'无效或过期':'缺失'
      const gp=p.layers?.gp,stage=nav.latest
      const speed=fmt(f.speed,'m/s'),target=fmt(plan.target,'m/s')
      const actual=c.accepted?'应用 #'+c.sequence:c.reason?'门控拒绝 · '+c.reason:'应用回执缺失'
      const rx=tracker?'序号匹配':why?'最近报告，未关联指令':'状态缺失'
      const reported=Number.isFinite(report?.sim_time)?relative(report.sim_time*1000-o.clock_origin_ms):undefined
      const sources=valid?[ld.reason,ld.object?'对象 '+ld.object:'',ld.stop?'停车距离 '+fmt(ld.stop_distance,'m'):''].filter(Boolean):[]
      const candidates=valid?[ld.narrow?'窄道 '+ld.conflict:'',ld.intersection!=null?'路口 '+ld.intersection+' · 停车线距离未核实':''].filter(Boolean):[]
      cards[0](state,'S 任务派发',relative(attempt),'快照 · '+(record.snapshot.scene_name||'缺失'),
        nav.task||'未录制任务号',f.failed)
      cards[1](stage?'状态码 '+stage.run_state:state,'P1 /vehicle_state · S 旁路',relative(stage?.observed_ms),
        nav.requested?.op||'导航请求缺失','状态码 '+(stage?.run_state??'缺失')+' · 许可回显不证明通行',
        f.constraints?.active.some(item=>item.key==='traffic')?'日志报告等待':null)
      cards[2](gp?gp.points.length+' 点':'缺失','move_base /GlobalPlanner/plan',gp?.sample,
        '轨迹输入接收缺失','GP 全局路径 '+(gp?.points.length??'缺失'),gp?null:'无路径证据')
      cards[3](behavior,'LD /local_decision/local_decision_frame',relative(ld?.sdk_ms),
        '路径 s '+fmt(ld?.matched_s,'m')+' · 场景候选 '+(candidates.join('、')||'未报告'),
        '目标 '+fmt(ld?.target,'m/s')+' · '+(ld?.reason||'缺失'),!valid?'决策缺失、无效或超过 500 ms':ld.road_error)
      cards[4](planTitle,'S 同时戳匹配 /trajectory_infos 和计算结果',plan.plan_ms,
        'LD 消费证据缺失','轨迹目标 '+target+' · S 投影复算',plan.status==='valid'?null:planTitle)
      cards[5](reason(why),'C1 /sim/tracker_status · '+rx+' · '+time(reported)+'\nS /sim/applied_control · '+time(t),c.source_ms,
        'C1 轨迹戳 '+time(Number.isFinite(report?.trajectory_stamp)?report.trajectory_stamp*1000-o.clock_origin_ms-offset:null),
        actual+' · 制动 '+fmt(c.brake)+' · 油门 '+fmt(c.throttle),report?.fault||(why==='tracking'?null:why))
      text(intent,'LD '+behavior+(valid?' · 合并上限 '+fmt(ld.maximum,'m/s'):'')+(sources.length?' · '+sources.join(' · '):'')+'\nLP '+planTitle+' · '+time(plan.plan_ms))
      text(execution,'C1 '+(why?reason(why)+'（'+rx+'）':rx)+'\n'+time(c.source_ms)+' 指令 · '+actual+' · 制动 '+fmt(c.brake))
      const data=f.constraints,rows=data?.active||[],caps=rows.filter(r=>r.key!=='maximum'&&Number.isFinite(r.value)&&r.value>=0)
      const ceiling=Math.min(...caps.map(r=>r.value))
      text(cap,'已知限速最小值　'+fmt(ceiling,'m/s'))
      text(limits,caps.map(r=>(r.value===ceiling?'◆ ':'')+r.name+' '+fmt(r.value,'m/s')).join(' · '))
      let next=null
      function draw(row,item){
        const {source,name,trigger,release,start,end}=item
        const id=item.key+'@'+start
        const timer=Number.isFinite(item.until)&&end==null?' · 余 '+time(Math.max(0,item.until-t)):''
        const title=source+' · '+name+(item.value!=null?' '+fmt(item.value,'m/s'):'')
        if(!row.firstChild){node('strong',row);node('small',row);node('div',row)}
        text(row.firstChild,title+timer)
        text(row.children[1],time(start)+(end!=null?' 至 '+time(end):'')+' · 触发 '+trigger+' · 解除 '+release)
        const obj=end==null&&item.object&&f.objects?.find(a=>String(a.id)===item.object)
        const el=record.snapshot.business?.elements||{}
        const targets=[[end==null?'障碍物':'末次位置',obj?[[obj.x,obj.y]]:item.location?[item.location]:null],['区域',el[item.element]?.points],['停车点',el[item.point]?.points]]
        const buttons=row.lastChild
        let jump=buttons.querySelector('[data-start]')
        if(!jump){jump=node('button',buttons,'首次触发');jump.dataset.start=''}
        jump.disabled=record.record===false||!Number.isFinite(start)
        jump.onclick=()=>window.t100Analysis.seek(start)
        for(const [label,points] of targets){
          const key=id+label
          let b=[...buttons.children].find(x=>x.textContent===label)
          if(!points?.length){b?.remove();continue}
          const mark={key,points,name:label+' · '+name}
          if(selected?.key===key)next=mark
          if(!b)b=node('button',buttons,label)
          b.onclick=()=>highlight(mark)
        }
      }
      lists[0](data?.active,draw);lists[1](data?.released,draw)
      text(missing,data?data.gaps.join(' · '):'约束明细缺失，数量未知')
      const goal=record.snapshot.goal_pose
      const range=valid&&Number.isFinite(ld.remaining)?fmt(ld.remaining,'m')+' · S 路径复算':
        goal&&p.frame?fmt(Math.hypot(goal[0]-f.x,goal[1]-f.y),'m')+' · S 直线复算':'缺失'
      const values=[speed+' · 仿真',Number.isFinite(plan.target)?target+' · S 复算':'缺失',fmt(f.acceleration,'m/s²'),
        Number.isFinite(o.steer_deg)?fmt(o.steer_deg,'°')+' · 仿真右正':'缺失',Number.isFinite(plan.lateral)?fmt(plan.lateral,'m',3)+' · 轨迹投影复算':'缺失',range]
      fields.forEach((el,i)=>text(el,values[i]))
      text(clocks,'轨迹 '+time(plan.plan_ms)+' · 车态 '+time(t)+(p.plan_ms!==plan.plan_ms?' · 图层按发布时间 '+time(p.plan_ms):''))
      for(const btn of actions){
        btn.disabled=!!window.t100Native.desktop.history||!f.world||p!==window.t100Navigation?.current()
        btn.title=btn.disabled?'仅实时画面可操作':'冻结 P1 缺回执，查看能力与独立模拟'
      }
      return next
    }
    return {panel,update}
  }
  return {mount}
})()
