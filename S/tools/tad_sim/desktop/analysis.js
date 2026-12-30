'use strict'

// Read-only view. Seeking a recording and reviewing a running session use distinct transports.
window.t100Analysis=(()=>{
  const lanes=['场景事件','感知输入','NAV 导航','GP 路径','LD 决策','LP 轨迹','C 控制']
  const fields={
    speed:['实速','m/s','仿真'],target:['目标速度','m/s','S 轨迹投影复算'],maximum:['合并上限','m/s','LD 输出'],
    acceleration:['加速度','m/s²','仿真'],jerk:['Jerk','m/s³','连续帧加速度差分复算'],
    yaw:['航向','rad','仿真'],yaw_rate:['横摆角速度','rad/s','仿真'],lat_acc:['横向加速度','m/s²','速度 × 横摆角速度复算'],
    curvature:['曲率','1/m','横摆角速度 ÷ 速度复算'],lateral:['横偏','m','轨迹投影复算'],
    heading_error:['航向偏差','rad','轨迹切向复算'],speed_error:['速度偏差','m/s','实速 − 目标复算'],
    throttle:['油门','比例','应用指令'],brake:['制动','比例','应用指令'],steer:['转向角','°','仿真右正'],
    clearance:['最小净距','m','S 复算'],target_steer:['目标转向角','°'],lead:['前车距离','m'],
    relative:['相对速度','m/s'],ttc:['TTC','s'],gp_ms:['GP 耗时','ms'],ld_ms:['LD 耗时','ms'],
    lp_ms:['LP 耗时','ms'],c_ms:['C 耗时','ms']
  }
  const colors=['#57dfd0','#ffba78','#9ebdff','#e990c2','#d3e991']
  const sec=t=>Number.isFinite(t)?(t/1000).toFixed(2)+' s':'缺失'
  const nav=()=>window.t100Navigation
  const el=(parent,tag,label)=>{
    const n=document.createElement(tag)
    if(label!=null)n.textContent=label
    parent.append(n)
    return n
  }
  const button=(parent,name,fn)=>{
    const b=el(parent,'button',name);b.onclick=fn;return b
  }
  let active
  async function seek(at){
    const a=active
    if(!a)return
    a.open()
    try{
      if(window.t100Native.desktop.history)window.t100HistoryPlayback.seek(at)
      else await nav().review(at)
    }catch(e){a.message.textContent=e.message}
  }
  function mount(id,api){
    const box=el(document.body,'aside');box.id='t100-analysis'
    const bar=el(box,'header'),panel=el(box,'div')
    const toggle=button(bar,'运行分析',()=>panel.hidden?open():collapse())
    const wide=button(bar,'展开',()=>{
      wide.textContent=box.classList.toggle('wide')?'还原':'展开'
      draw()
    })
    const back=button(bar,'返回实时',()=>record?.p2_live?window.t100HistoryPlayback.follow():seek(null))
    const clock=el(panel,'strong'),message=el(panel,'output')
    const controls=el(panel,'div')
    const prev=button(controls,'上一帧',()=>seek(now-step)),next=button(controls,'下一帧',()=>seek(now+step))
    const cursor=el(controls,'input');cursor.type='range';cursor.min=0;cursor.setAttribute('aria-label','分析查看时刻')
    let sliding=false
    cursor.onpointerdown=()=>sliding=true
    cursor.onpointercancel=cursor.onpointerup=()=>sliding=false
    cursor.onchange=()=>{sliding=false;seek(Number(cursor.value))}
    const config=el(panel,'details');el(config,'summary','模块筛选与曲线设置')
    const enabled=lanes.map(label=>{
      const item=el(config,'label'),input=el(item,'input')
      input.type='checkbox';input.checked=true;input.onchange=draw;item.append(label)
      return input
    })
    const menu=el(config,'div'),choice=el(menu,'select')
    for(const [k,[name,unit]] of Object.entries(fields))el(choice,'option',name+' · '+unit).value=k
    const key='t100.analysis.curves.1'
    let chosen=['speed','acceleration','jerk'],solo
    try{
      const saved=JSON.parse(localStorage.getItem(key))
      if(Array.isArray(saved))chosen=[...new Set(saved.filter(k=>Object.prototype.hasOwnProperty.call(fields,k)))]
    }catch{}
    button(menu,'添加',()=>{if(!chosen.includes(choice.value)){chosen.push(choice.value);edit()}})
    const order=el(config,'div')
    function edit(){
      order.replaceChildren()
      chosen.forEach((k,i)=>{
        const row=el(order,'div',fields[k][0])
        const move=j=>{[chosen[i],chosen[j]]=[chosen[j],chosen[i]];edit()}
        button(row,'↑',()=>move(i-1)).disabled=i===0
        button(row,'↓',()=>move(i+1)).disabled=i===chosen.length-1
        button(row,solo===k?'还原':'放大',()=>{solo=solo===k?null:k;edit()})
        button(row,'删',()=>{chosen.splice(i,1);if(solo===k)solo=null;edit()})
      })
      try{localStorage.setItem(key,JSON.stringify(chosen))}catch{}
      draw()
    }
    const canvas=el(panel,'canvas'),hint=el(panel,'output'),marks=el(panel,'div')
    el(panel,'small','圆点表示状态切换，灰色断点表示未记录或无有效样本。滚轮缩放，拖动平移。')
    const trace=el(panel,'section')
    let packet,record,now=0,end=0,step=50,rows=[],start=0,span=200,offset=0,request=0,drag,lastLoad=0
    const archive=()=>window.t100Native.desktop.history
    const current=()=>archive()?now:nav().current()?.sample_ms??now
    function times(){
      const live=current()
      clock.textContent=(archive()?'单条回放':(nav().reviewing()?'历史事件帧':'实时')+' · 仿真 '+sec(live))+' · 查看 '+sec(now)
      if(record.p2_live)clock.textContent=(record.following?'P2 实况':'P2 实况回看')+' · 查看 '+sec(now)
      back.hidden=record.p2_live?record.following:!nav().reviewing()
      toggle.disabled=!back.hidden
      if(!archive())end=live
      cursor.step=step;cursor.max=end;if(!sliding)cursor.value=now
      prev.disabled=now<step||record.record===false
      next.disabled=now>=end||record.record===false
      cursor.disabled=record.record===false
    }
    function collapse(){
      if(nav().reviewing())return
      toggle.textContent='运行分析';panel.hidden=true;wide.hidden=true
      box.classList.remove('wide');wide.textContent='展开'
    }
    function open(){
      if(!panel.hidden)return
      window.t100Intervention.close()
      toggle.textContent='收起分析';panel.hidden=false;wide.hidden=false
      edit();times();details();load()
    }
    async function get(path){
      const r=await fetch(api+path)
      const data=await r.json()
      if(!r.ok)throw Error(data.error||'分析数据缺失')
      return data
    }
    async function load(){
      if(panel.hidden)return
      const ticket=++request
      if(record.record===false){
        message.textContent='本次不录制，只显示当前诊断，无法回溯'
        return
      }
      start=Math.max(0,Math.min(Math.round((now/step-span/2)+offset)*step,end-span*step))
      const finish=Math.min(end,start+span*step)
      lastLoad=performance.now()
      try{
        const page=await get('/api/v2/runs/'+id+'?analysis=1&start='+start+'&end='+finish)
        if(ticket!==request||!box.isConnected)return
        rows=page.rows;step=page.step
        message.textContent=page.event_gaps.length?'部分事件缺失':''
        marks.replaceChildren()
        for(const row of rows)for(const m of row.marks){
          const name=m.name==='native_time_condition'?'脚本触发':m.name
          button(marks,sec(m.at_ms??row.t)+' '+name+(m.object_id?' #'+m.object_id:'')+(m.elapsed_ms!=null?' · 距同号脚本 '+m.elapsed_ms+' ms':''),()=>seek(row.t))
        }
        draw()
        events()
      }catch(e){if(ticket===request){message.textContent=e.message;rows=[];marks.replaceChildren();draw()}}
    }
    const xAt=i=>60+(canvas.width-65)*i/Math.max(1,rows.length-1)
    const index=e=>Math.max(0,Math.min(rows.length-1,Math.round((e.offsetX-60)*(rows.length-1)/(canvas.width-65))))
    function read(row){
      if(!row)return
      const shown=solo?[solo]:chosen
      hint.textContent=[sec(row.t),...Object.values(row.gaps),
        ...lanes.flatMap((l,i)=>enabled[i].checked&&row.states[i]!=null?[l+' '+row.states[i]]:[]),
        ...shown.map(k=>fields[k][0]+' '+(row.values[k]!=null?row.values[k].toFixed(3)+' '+fields[k][1]:'不可用')+
          (fields[k][2]?' · '+fields[k][2]:''))].join(' ｜ ')
    }
    function draw(){
      if(panel.hidden||!rows.length){canvas.height=0;hint.textContent='';return}
      const groups=new Map()
      for(const k of solo?[solo]:chosen){
        const unit=fields[k][1]
        if(!groups.has(unit))groups.set(unit,[])
        groups.get(unit).push(k)
      }
      const h=solo?174:64
      canvas.width=panel.clientWidth-16
      canvas.height=24+enabled.filter(b=>b.checked).length*19+groups.size*h
      const c=canvas.getContext('2d')
      c.font='11px sans-serif';c.fillStyle='#c8d8e5'
      c.fillText(sec(rows[0].t),60,12);c.fillText(sec(rows.at(-1).t),canvas.width-51,12)
      let y=17
      lanes.forEach((name,i)=>{
        if(!enabled[i].checked)return
        c.fillStyle='#bfd0dc';c.fillText(name,0,y+11)
        c.fillStyle='#35454e';c.fillRect(60,y+6,canvas.width-65,1)
        let last
        rows.forEach((r,j)=>{
          const state=r.states[i]
          if(state!=null){
            c.fillStyle=colors[i%colors.length]
            c.fillRect(xAt(j),y+5,Math.max(1,xAt(j+1)-xAt(j)),5)
            if(last!==state||i===0){c.beginPath();c.arc(xAt(j),y+7,4,0,Math.PI*2);c.fill()}
          }
          last=state
        })
        y+=19
      })
      for(const [unit,keys] of groups){
        const all=rows.flatMap(r=>keys.map(k=>r.values[k])).filter(Number.isFinite)
        const lo=Math.min(...all),hi=Math.max(...all)
        c.fillStyle='#bfd0dc';c.fillText(unit,0,y+13)
        if(all.length){c.fillText(hi.toFixed(2),0,y+28);c.fillText(lo.toFixed(2),0,y+h-5)}
        let x=60
        keys.forEach((k,i)=>{
          c.strokeStyle=c.fillStyle=colors[i%colors.length]
          const name=fields[k][0]+(rows.some(r=>r.values[k]!=null)?'':' 缺失')
          c.fillText(name,x,y+13);x+=c.measureText(name).width+8
          c.beginPath()
          let gap=true
          rows.forEach((r,j)=>{
            const v=r.values[k]
            if(v==null){gap=true;return}
            const at=y+21+(hi===lo ? .5 : (hi-v)/(hi-lo))*(h-28)
            if(gap){c.moveTo(xAt(j),at);c.fillRect(xAt(j)-1,at-1,2,2)}
            else c.lineTo(xAt(j),at)
            gap=false
          })
          c.stroke()
        })
        y+=h
      }
      const pos=rows.findIndex(r=>r.t===now)
      if(pos>=0){c.fillStyle='#fff';c.fillRect(xAt(pos),16,1,y-16)}
      if(pos>=0)read(rows[pos]);else hint.textContent='查看时刻在当前时间窗外'
    }
    canvas.onwheel=e=>{e.preventDefault();span=Math.min(399,Math.max(10,Math.round(span*(e.deltaY>0?1.5:.67))));offset=0;load()}
    canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=e.clientX}
    canvas.onpointermove=e=>read(rows[index(e)])
    canvas.onpointerleave=draw
    canvas.onpointerup=e=>{
      if(drag==null||!rows.length)return
      const delta=drag-e.clientX;drag=null
      if(Math.abs(delta)<4)seek(rows[index(e)].t)
      else{offset+=Math.round(delta*rows.length/(canvas.width-65));load()}
    }
    canvas.onpointercancel=()=>drag=null
    function events(){
      const target=trace.querySelector('[data-events]')
      if(!target)return
      const row=rows.find(r=>r.t===now)
      target.textContent=row?.marks.length?JSON.stringify(row.marks,null,2):'本帧未见事件记录'
    }
    function details(){
      const expanded=[...trace.children].map(d=>d.open)
      trace.replaceChildren()
      const f=packet.frame
      if(!f){el(trace,'output','该时刻缺帧');return}
      if(record.snapshot?.p2_mvp){
        window.t100P2.evidence(trace,f,expanded)
        events()
        return
      }
      const out=f.outputs||{},ld=out.ld,c=f.control||{},p=packet.observed_plan||{}
      const sdk=t=>Number.isFinite(t)?t-f.sdk_ms+f.sim_ms:null
      function part(label,source,data,stamps,topics){
        const group=el(trace,'details')
        group.open=!!expanded[trace.children.length-1]
        el(group,'summary',label)
        el(group,'small',source)
        for(const [k,t] of Object.entries(stamps)){
          if(Number.isFinite(t)&&t>=0&&record.record!==false)button(group,k+' '+sec(t),()=>seek(Math.round(t/step)*step))
          else el(group,'small',k+' '+sec(t))
        }
        el(group,'pre',JSON.stringify(data,null,2))
        const raw=el(group,'details');el(raw,'summary','本帧原始消息')
        raw.ontoggle=()=>{
          if(!raw.open||raw.children.length>1)return
          const messages={...f.wire,...f.observation?.cdr_zlib}
          const weather=f.weather?.algorithm
          if(weather?.cdr)messages[weather.topic]=weather
          const found=Object.entries(messages).filter(([name])=>topics.includes(name))
          el(raw,'pre',found.length?JSON.stringify(Object.fromEntries(found),null,2):
            !archive()&&!nav().reviewing()&&record.record?'实况未传原文，请回溯本帧查看':'该通道未录制或此帧未发布')
        }
        return group
      }
      const scene=part('场景输入','S 动作及仿真交通观测，缺少执行回执时无法确认生效',
        {events:f.world?.events,results:f.world?.results,changes:f.traffic_changes,manual:f.manual_requests},
        {'查看':now},['/environment/context','/sim/environment/context'])
      el(scene,'pre').dataset.events=''
      events()
      for(const a of f.objects||[])button(scene,'定位 '+a.id,()=>window.t100Layers.highlight({
        name:'对象 '+a.id,key:'trace'+a.id,points:[[a.x,a.y]]}))
      part('感知输入','S 采样与旁路观测，规划首次接收缺证',
        {sensor:f.observation?{...f.observation,cdr_zlib:undefined}:null,observed:f.perception_rx},{'采样':sdk(f.observation?.sample_ms),'交付':sdk(f.observation?.delivered_ms)},
        ['/perception/prediction/objects','/occupancy_grid','/segmented_cloud_pure','/perception/obstacle_map'])
      part('LD 场景决策',ld?'LD 输出 · 与 LP 输入关联缺证':'LD 输出缺失',
        {ld,constraints:f.constraints},{'报告':sdk(ld?.sdk_ms)},['/local_decision/local_decision_frame'])
      part('LP 行为与轨迹','S 观测 · 目标和横偏由轨迹投影复算',p,{'观测轨迹':p.plan_ms},
        ['/trajectory_infos','/local_planner/planning_result','/local_planner/planning_input'])
      part('C 执行控制',out.tracker?'C1 任务及指令序号匹配':'缺少关联，同帧报告不能解释已应用指令',
        {applied:c,matched:out.tracker,unlinked:out.recent_tracker,legacy_report:f.outputs?undefined:f.tracker_reason},
        {'指令来源':c.source_ms,'记录':now},['/sim/control_cmd','/sim/tracker_status','/sim/applied_control'])
      part('车辆实际响应','仿真实测 · 净距为 S 复算，未确认停车原因',
        {speed:f.speed,acceleration:f.acceleration,clearance:f.clearance,sdk_ms:f.sdk_ms},{'车态':now},['/chassis/odom','/chassis/state'])
      el(trace,'small','选定 '+[record.selected?.planning||record.version?.name,record.selected?.control||record.control?.name].join(' / ')+
        ' · 未记录的门限、耗时和上下游关联均缺证')
    }
    function update(p,r){
      const previous=now
      packet=p;record=r;now=p.sample_ms??Number(document.querySelector('.t100-history-control')?.value??0)
      end=r.last_ms??now;step=r.step_ms||step
      times()
      if(!panel.hidden){
        details()
        if(!rows.length||now<rows[0].t||now>rows.at(-1).t||(!archive()&&performance.now()-lastLoad>950)){
          offset=0
          if(archive()&&!record.following||nav().reviewing()||performance.now()-lastLoad>500)load()
        }else if(now!==previous&&(archive()||nav().reviewing())){
          // A drag can return to the cached page while an intermediate seek is in flight.
          ++request
        }
        draw()
      }
    }
    panel.hidden=true;wide.hidden=true;back.hidden=true
    return {id,box,update,times,open,message}
  }
  function close(){active?.box.remove();active=null}
  function frame(p,r,api){
    if(active?.id!==r.run_id){close();active=mount(r.run_id,api)}
    active.update(p,r)
  }
  window.addEventListener('t100-navigation',()=>active?.times())
  return {frame,close,seek,fields,lanes,open:()=>active?.open(),refresh:()=>active?.times()}
})()
