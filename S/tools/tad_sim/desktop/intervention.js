'use strict'

window.t100Intervention=(()=>{
  const nav=()=>window.t100Navigation
  const packet=()=>nav().current(),frame=()=>packet()?.frame
  const stage=()=>document.querySelector('.stage'),scene=()=>window.t100Native.player.wrapper.playerScene
  const phase=()=>window.t100Native.desktop.phase
  const live=()=>!nav().reviewing()&&!window.t100Native.desktop.history&&['running','paused'].includes(phase())&&frame()?.world
  const types={static:'路障',vehicle:'车辆',pedestrian:'行人'}
  const labels={add:'添加',script:'调整脚本',move:'移动',remove:'删除'}
  const channel=c=>c.op==='weather'?(c.action==='native'?'恢复原生读回':
    'S 模拟天气 '+c.values.rain_mmh+' mm/h · '+c.duration_ms+' ms 渐变'):c.op==='perception'?({interrupt:'感知断流',recover:'恢复感知',perturb:'模拟扰动'}[c.action]):null
  const el=(tag,text)=>{const n=document.createElement(tag);n.textContent=text??'';return n}
  const local=(o,u,v)=>[o.x+Math.cos(o.yaw)*u-Math.sin(o.yaw)*v,o.y+Math.sin(o.yaw)*u+Math.cos(o.yaw)*v]
  const inverse=(o,x,y)=>[(x-o.x)*Math.cos(o.yaw)+(y-o.y)*Math.sin(o.yaw),(y-o.y)*Math.cos(o.yaw)-(x-o.x)*Math.sin(o.yaw)]
  const corners=o=>[[1,1],[-1,1],[-1,-1],[1,-1]].map(([u,v])=>local(o,u*o.length/2,v*o.width/2))
  function ego(){
    const {dimensions,boundingBoxCenter:p}=nav().record().snapshot.ego_geometry
    const [x,y]=local(frame(),p.x,p.y)
    return {...dimensions,x,y,yaw:frame().yaw,front:dimensions.length/2+p.x,rear:dimensions.length/2-p.x}
  }
  function distance(a,b){
    const span=(o,t)=>(o.length*Math.abs(Math.cos(t-o.yaw))+o.width*Math.abs(Math.sin(t-o.yaw)))/2
    const separated=[a.yaw,a.yaw+Math.PI/2,b.yaw,b.yaw+Math.PI/2].some(t=>
      Math.abs((a.x-b.x)*Math.cos(t)+(a.y-b.y)*Math.sin(t))>span(a,t)+1e-8+span(b,t))
    if(!separated)return 0
    const nearest=(p,q)=>Math.min(...corners(p).map(pt=>{
      const [x,y]=inverse(q,...pt)
      return Math.hypot(Math.max(0,Math.abs(x)-q.length/2),Math.max(0,Math.abs(y)-q.width/2))
    }))
    return Math.min(nearest(a,b),nearest(b,a))
  }
  // The native top camera uses local ENU. Use the SDK grid orientation at this ego pose.
  function map(){
    const view=stage().querySelector('.player'),r=view.getBoundingClientRect()
    const player=scene(),cam=player.cameraTop
    if(cam!==player.curCamera)throw Error('请先切换俯视图')
    const [lon,lat,yaw]=packet().native.ego,[x,y]=player.hadmap.ct.lonlat2xyz(lon,lat,0)
    const f=frame(),origin={x,y,yaw:yaw-f.yaw}
    return {r,screen:(u,v)=>{
      const p=cam.position.clone().set(...local(origin,u-f.x,v-f.y),0).project(cam)
      return [r.left+r.width*(1+p.x)/2,r.top+r.height*(1-p.y)/2]
    },world:(px,py)=>{
      const p=cam.position.clone().set((px-r.left)*2/r.width-1,1-(py-r.top)*2/r.height,0).unproject(cam)
      const [dx,dy]=inverse(origin,p.x,p.y)
      return [f.x+dx,f.y+dy]
    }}
  }
  let panel,overlay,menu,session,direct,point,choice,review,log,warning,lastHistory
  const selected=new Set()
  const get=id=>panel.querySelector('#'+id)
  const show=text=>get('iv-message').textContent=text
  const guard=fn=>async e=>{try{await fn(e)}catch(error){if(panel)show(error.message)}}
  const button=(p,text,fn,id)=>{
    const n=el('button',text),owner=panel,epoch=frame().world.epoch
    n.type='button';n.onclick=guard(e=>{
      if(owner!==panel||!n.isConnected||n.disabled||frame()?.world?.epoch!==epoch)return
      return fn(e)
    })
    if(id)n.id='iv-'+id;p.append(n);return n
  }
  function cancel(){
    direct=null;point=null;menu?.remove();menu=null
    overlay?.remove();overlay=null
    if(panel&&get('iv-direct'))get('iv-direct').textContent='地图直接放置'
  }
  function close(){
    cancel();panel?.remove();review?.remove();warning?.remove()
    selected.clear();lastHistory=null
    session=panel=review=warning=choice=null
  }
  function check(){
    if(!live()||session!==frame().world.token)throw Error('须返回当前运行的实时画面')
  }
  async function submit(data){
    check()
    const result=await nav().intervene(data)
    const state={preview:'冻结预览 · 可撤销',queued:'已受理 · 等待执行',saved:'已保存到当前场景',withdrawn:'已撤销'}
    show(state[result.status]||result.status)
    return result
  }
  function val(id){
    const v=get('iv-'+id).valueAsNumber
    if(!Number.isFinite(v))throw Error('请填写完整数值')
    return v
  }
  function plan(){
    const f=frame(),a=ego(),kind=get('iv-kind').value
    const old=direct?.actor
    const obj=old?{...old}:{kind,length:val('length'),width:val('width'),height:val('height')}
    if(Math.min(obj.length,obj.width,obj.height)<=0)throw Error('尺寸应大于零')
    const ref=direct?'world':get('iv-reference').value
    const angle=val('yaw')*Math.PI/180
    const x=val('x'),y=val('y')
    obj.yaw=direct?direct.yaw:f.yaw+angle
    const delta=obj.yaw-f.yaw
    const radius=(obj.length*Math.abs(Math.cos(delta))+obj.width*Math.abs(Math.sin(delta)))/2
    const offset=x>=0?a.front+radius:-a.rear-radius
    ;[obj.x,obj.y]=direct?point:local(f,x+(ref==='boundary'?offset:0),y)
    const [u,v]=inverse(f,obj.x,obj.y),gap=Math.abs(u)-(u>=0?a.front:a.rear)-radius
    const d=distance(a,obj)
    const blocked=!d||f.objects.some(b=>b.id!==old?.id&&!distance(b,obj))
    return {obj,ref,x,y,angle,u,v,gap,d,blocked}
  }
  function draw(){
    if(!panel||panel.hidden||!live())return
    if(direct&&!point)return
    try{
      const {obj,gap,d,blocked,u}=plan()
      const label=get('iv-measure')
      label.textContent=(blocked?'重叠 · ':'')+'间距 '+gap.toFixed(3)+' m　净距 '+d.toFixed(3)+' m　中心 '+u.toFixed(3)+' m'
      label.classList.toggle('bad',blocked)
      if(!direct)return
      const {screen,r}=map()
      const ctx=overlay.getContext('2d')
      overlay.width=Math.round(r.width);overlay.height=Math.round(r.height)
      overlay.style.left=r.left+'px';overlay.style.top=r.top+'px'
      ctx.translate(-r.left,-r.top)
      const path=corners(obj).map(p=>screen(...p))
      ctx.lineWidth=2;ctx.strokeStyle=blocked?'#ff5252':'#39e89c';ctx.fillStyle=ctx.strokeStyle+'66'
      ctx.beginPath();path.forEach(p=>ctx.lineTo(...p));ctx.closePath();ctx.stroke();ctx.fill()
      ctx.beginPath();ctx.moveTo(...screen(...point));ctx.lineTo(...screen(...local(obj,obj.length/2,0)));ctx.stroke()
    }catch(e){get('iv-measure').textContent=e.message}
  }
  function edit(actor){
    check();cancel()
    if(scene().curCamera!==scene().cameraTop)scene().change2TopCamera()
    direct={actor,yaw:actor?.yaw??frame().yaw+val('yaw')*Math.PI/180}
    overlay=el('canvas');overlay.id='t100-placement';document.body.append(overlay)
    get('iv-direct').textContent='取消放置 · Esc'
    show('滚轮旋转 15°，左键提交。以执行帧校验为准。')
  }
  async function place(){
    const {obj,ref,x,y,angle}=plan(),old=direct?.actor
    const cmd={op:old?'move':'add',id:old?.script_id??old?.native_id??1,
      x:direct?obj.x:x,y:direct?obj.y:y,yaw:direct?obj.yaw:angle}
    if(obj.kind!=='static')cmd.kind=obj.kind
    const args={command:cmd}
    if(old)args.target_created_ms=old.created_ms
    else{
      const taken=o=>(o.kind??'static')===obj.kind&&(o.script_id??o.native_id??o.id)===cmd.id
      while(frame().objects.some(taken)||nav().previews().some(v=>v.command&&taken(v.command)))cmd.id++
      for(const k of ['length','width','height'])cmd[k]=obj[k]
      if(ref!=='world')args.reference=ref
      if(cmd.kind){
        cmd.speed=val('speed')
        const len=val('travel')
        if(len<=0)throw Error('行程应大于零')
        cmd.route=[direct?local(obj,len,0):[len*Math.cos(angle),len*Math.sin(angle)]]
      }
    }
    cancel()
    await submit(args)
  }
  function objectChoices(box,a){
    box.replaceChildren()
    if(!a)return
    const kind=a.kind
    box.append(el('b',(a.source==='S'?'S':'Traffic')+' · '+(types[kind]||kind)+' '+(a.script_id??a.native_id??a.id)))
    if(a.source!=='S'){box.append(el('small','原有对象由 Traffic 管理。当前未提供运行时接管接口。'));return}
    const send=async(op,fields={})=>{
      menu?.remove()
      const command={op,id:a.script_id??a.native_id,...fields}
      if(kind!=='static')command.kind=kind
      await submit({command,target_created_ms:a.created_ms})
    }
    button(box,'移动',()=>edit(a))
    button(box,'删除',()=>send('remove'))
    if(kind!=='static'){
      const input=el('input');input.type='number';input.min='0';input.step='.1';input.value=a.speed||1
      input.setAttribute('aria-label','目标速度 m/s');box.append(input,el('span',' m/s'))
      const speed=()=>{if(!(input.valueAsNumber>0))throw Error('请输入正速度');return send('script',{speed:input.valueAsNumber})}
      button(box,'停车',()=>send('script',{speed:0}))
      button(box,'启动',speed);button(box,'调速',speed)
    }
  }
  const consume=e=>{e.stopImmediatePropagation();e.preventDefault()}
  function pointer(e){
    if(!live()||!e.target.closest('.stage .player'))return
    if(e.type==='contextmenu'){
      consume(e);cancel()
      const [x,y]=map().world(e.clientX,e.clientY)
      const a=frame().objects.find(o=>{const [u,v]=inverse(o,x,y);return Math.abs(u)<=o.length/2&&Math.abs(v)<=o.width/2})
      if(!a)return
      open()
      menu=el('aside');menu.id='t100-action-menu'
      menu.style.left=Math.min(innerWidth-238,e.clientX)+'px';menu.style.top=Math.min(innerHeight-175,e.clientY)+'px'
      document.body.append(menu);objectChoices(menu,a)
    }else if(direct){
      consume(e)
      point=map().world(e.clientX,e.clientY)
      if(e.type==='wheel')direct.yaw-=Math.sign(e.deltaY)*Math.PI/12
      draw()
      if(e.type==='pointerdown'&&e.button===0)return place()
    }else if(e.type==='pointerdown')menu?.remove()
  }
  for(const type of ['pointerdown','pointermove','wheel','contextmenu'])
    document.addEventListener(type,guard(pointer),{capture:true,passive:false})
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&(direct||menu)){consume(e);cancel();show('已取消');draw()}
  },true)

  function tune(){
    const [role,key]=JSON.parse(get('iv-key').value),member=nav().record().binding[role]
    const rule=member.rules[key],value=member.values[key],version=member.identity.version
    const row=frame().tuning.latest.find(r=>r.tune.key===key&&r.tune.role===role)
    return {role,key,rule,value,version,row}
  }
  function updateTuning(){
    const {row,rule,version,value}=tune()
    const label={next_start:'下次发车',immediate:'即时',conditional:'条件 · '+rule.condition}
    const status={effective:'已回读',waiting_condition:'等待条件',rejected:'已拒绝',unchanged:'值未变化',
      next_start:'未下发 · 可主动保存',unconfirmed:'未确认'}
    const saved=row&&nav().savedTuning().find(r=>r.source_event===row.event)
    get('iv-info').textContent=version+' · '+label[rule.effect]+' · 发车值 '+value+' '+rule.unit+
      (row?'\n'+row.before+' → '+row.after+' · '+status[row.status]+(row.error?' · '+row.error:'')+
        '\n申请 '+row.requested_ms+' ms · 生效 '+(row.effective_ms==null?'无证据':row.effective_ms+' ms'):'')+
      (saved?'\n已存场景修订 '+saved.revision:'')
    get('iv-save').disabled=!!saved||!['effective','next_start'].includes(row?.status)
    get('iv-tune').disabled=!frame().tuning.ready
  }
  function configure(){
    const select=get('iv-key')
    for(const role of ['control','planning']){
      const m=nav().record().binding[role]
      for(const [k,r] of Object.entries(m.rules))
        select.add(new Option(r.label+' · '+k,JSON.stringify([role,k])))
    }
    if(!select.length){get('iv-params').textContent='此版本无可调参数';return}
    select.onchange=()=>{
      const {value,row,rule}=tune()
      get('iv-value').value=row?.after??value
      get('iv-value').title=rule.meaning
      updateTuning()
    }
    button(get('iv-params'),'申请调参',()=>{
      const {role,version,key,value}=tune(),raw=get('iv-value').value
      const parsed=typeof value==='string'?raw:typeof value==='number'?Number(raw):JSON.parse(raw)
      if(typeof value==='number'&&(!raw.trim()||!Number.isFinite(parsed)))throw Error('请输入有效数值')
      return submit({tune:{role,version,key,value:parsed}})
    },'tune')
    button(get('iv-params'),'保存到当前场景',async()=>{
      const {row}=tune(),b=nav().record().binding,owner=panel
      const revision=nav().savedTuning().at(-1)?.revision??b.revision
      const cfg=await nav().sceneConfig({scene_id:b.scene_id})
      if(panel!==owner||cfg.revision!==revision||row.event!==tune().row?.event)throw Error('配置或申请已变化，请重新核对')
      await submit({save_tuning:row.event,revision,defaults_revision:cfg.defaults_revision})
    },'save')
    select.onchange()
  }
  function open(){
    if(!live())throw Error('请先返回实时画面')
    if(panel){panel.hidden=false;refresh();return}
    session=frame().world.token
    panel=el('aside');panel.id='t100-intervention'
    panel.innerHTML=`<header>运行干预 <span>Ego_001</span><button id="iv-close">收起</button></header>
      <output id="iv-message">操作仅限本次运行，冻结期间可撤销预览。</output>
      <details open><summary>场景对象</summary>
        <select id="iv-kind"><option value="static">静态路障</option><option value="vehicle">临时车辆</option><option value="pedestrian">临时行人</option></select>
        <select id="iv-reference"><option value="boundary">车体边界</option><option value="axle">后轴中心</option></select>
        <div id="iv-fields"></div><small>距离 m，前、左为正。朝向相对主车，逆时针为正。</small>
        <output id="iv-measure"></output><div id="iv-place"></div>
      </details>
      <details><summary>交通控制</summary><select id="iv-objects"></select><div id="iv-target"></div><small>启动与调速沿原脚本剩余路线执行。到站后须另设路线。</small></details>
      <details><summary>场景事件与 Traffic 放行</summary><select id="iv-events"></select><div id="iv-commands"></div>
        <textarea id="iv-patch" aria-label="冻结事件修改" rows="5"></textarea></details>
      <details><summary>环境与感知</summary>
        <output id="iv-weather-status"></output><div id="iv-weather"></div>
        <small>模拟值仅作用于已开启项，持续至下次调整或恢复原生。渐变以 50 ms 为步长，0 表示立即切换。模型未标定。</small>
        <div id="iv-climate"></div><hr>
        <output id="iv-sample"></output><div id="iv-sensor"></div>
        <small>周期数为 0 时持续至恢复。指定对象仅影响该对象漏检，使用完整编号。恢复后核对首次新观测。</small>
        <div id="iv-inject"></div></details>
      <details><summary>算法调试</summary><div id="iv-params"><select id="iv-key"></select>
        <small id="iv-info"></small><input aria-label="参数目标值" id="iv-value"></div></details>
      <details><summary>改路与异常</summary><small>实况 · 冻结 P1 缺候选授权、三级确认与四级复位回执。模拟演示独立于运行，不向主车发送指令。</small><div id="iv-demo"></div></details>
      <details open><summary>本次干预记录</summary><div id="iv-history"></div><div id="iv-export"></div></details>`
    document.body.append(panel)
    get('iv-close').onclick=()=>{cancel();panel.hidden=true}
    const fields=get('iv-fields')
    for(const [key,name] of Object.entries({x:'纵向',y:'横向',yaw:'朝向 °',length:'长',width:'宽',height:'高',speed:'速度 m/s',travel:'行程'})){
      const l=el('label',name),n=el('input')
      n.type='number';n.id='iv-'+key;n.step='any';l.append(n);fields.append(l)
    }
    const kind=get('iv-kind')
    kind.onchange=()=>{
      cancel()
      const dims={static:[2,1,1],vehicle:[3,1.4,1.5],pedestrian:[.45,.55,1.7]}[kind.value]
      ;[5,0,0,...dims,1,10].forEach((v,i)=>{
        fields.children[i].hidden=i>=6&&kind.value==='static'
        fields.children[i].querySelector('input').value=v
      })
      draw()
    }
    fields.oninput=draw;get('iv-reference').onchange=draw;kind.onchange()
    button(get('iv-place'),'立即放置',()=>{cancel();return place()},'relative')
    button(get('iv-place'),'地图直接放置',()=>direct?cancel():edit(),'direct')
    const sel=get('iv-objects')
    sel.onchange=()=>{choice=frame().objects.find(o=>String(o.id)===sel.value);objectChoices(get('iv-target'),choice)}
    button(sel.parentNode,'冻结时编辑脚本路线',()=>document.querySelector('#t100-temporary-edit').click())
    const events=get('iv-events')
    events.onchange=()=>{get('iv-patch').value=JSON.stringify({[events.value]:definitions()[events.value]},null,2)}
    button(get('iv-commands'),'手动触发',()=>submit({trigger:events.value}))
    button(get('iv-commands'),'查看执行节点',()=>document.querySelector('#t100-event-trace').click())
    button(events.parentNode,'冻结修改未触发事件',()=>submit({event_edit:JSON.parse(get('iv-patch').value)}))
    const weather=get('iv-weather')
    for(const [key,label] of Object.entries({rain_mmh:'降雨 mm/h',visibility_m:'能见度 m',sun_lux:'照度 lx',duration_ms:'渐变 ms'})){
      const line=el('label',label),input=el('input')
      input.type='number';input.step=key==='duration_ms'?50:'any';input.id='iv-'+key
      input.value=key==='duration_ms'?0:frame().weather?.current?.values[key]??''
      line.append(input);weather.append(line)
    }
    button(get('iv-climate'),'应用 S 模拟天气',()=>submit({command:{op:'weather',action:'set',
      duration_ms:val('duration_ms'),values:{rain_mmh:val('rain_mmh'),visibility_m:val('visibility_m'),sun_lux:val('sun_lux')}}}),'simulate')
    button(get('iv-climate'),'恢复原生读回',()=>submit({command:{op:'weather',action:'native'}}),'native')
    const sensor=get('iv-sensor')
    for(const [k,label] of Object.entries({frames:'更新周期数',delay_ms:'延迟 ms',noise_m:'标准差 m',
      miss_rate:'漏检率 0–1',false_rate:'误检率 0–1',seed:'随机种子',target_id:'对象编号（可空）'})){
      const line=el('label',label),n=el('input')
      n.type='number';n.step='any';n.id='iv-'+k
      if(k!=='target_id')n.value=k==='seed'?frame().observation.seed:0
      line.append(n);sensor.append(line)
    }
    for(const action of ['perturb','interrupt','recover']){
      const base={op:'perception',ego:'Ego_001',action}
      button(get('iv-inject'),channel(base),()=>{
        const command={...base}
        if(action!=='recover'&&val('frames'))command.frames=val('frames')
        if(action==='perturb'){
          const keys=['miss_rate','seed']
          if(get('iv-target_id').value)command.target_id=val('target_id')
          else keys.push('delay_ms','noise_m','false_rate')
          command.values=Object.fromEntries(keys.map(k=>[k,val(k)]))
        }
        return submit({command})
      },action)
    }
    configure()
    button(get('iv-export'),'将所选操作转为事件',()=>{
      check()
      const rows=nav().interventions().filter(i=>['barrier','script_actor','perception','weather'].includes(i.action)&&
        selected.has(i.data.event)&&i.data.effective_ms!=null).map(i=>i.data)
      if(!rows.length)throw Error('请勾选已生效的操作')
      const snap=nav().record().snapshot
      window.t100Events.transfer({rows,run:session,bundle:snap.bundle_id,scene:snap.scene_name})
      show('已选 '+rows.length+' 条。停止后在原场景或同图另存副本点「事件 → 导入干预」，调整后主动保存。')
    },'export')
    log=[]
    demoButtons()
    refresh()
  }
  const definitions=()=>({...nav().record().snapshot.business?.draft?.events,...frame().world.event_overrides})
  function list(node,items){
    const prev=node.value
    if(node.dataset.options===JSON.stringify(items))return
    node.dataset.options=JSON.stringify(items)
    node.replaceChildren(...items.map(([id,label])=>new Option(label,id)))
    if(items.some(([id])=>id===prev))node.value=prev
    if(node.value)node.onchange()
  }
  function refresh(){
    if(!panel)return
    if(session!==frame()?.world?.token||phase()==='idle'){close();return}
    panel.inert=!live()
    if(!live()){cancel();return}
    updateReview()
    if(panel.hidden)return
    const bounds=document.querySelector('#main>.left-bar')?.getBoundingClientRect()
    const area=bounds?.width>=210?bounds:stage().getBoundingClientRect()
    Object.assign(panel.style,{left:area.left+'px',top:area.top+'px',width:Math.min(area.width,282)+'px',height:area.height+'px'})
    const f=frame(),sel=get('iv-objects')
    const w=f.weather
    const channels={visual:'二维示意',perception:'感知',physics:'物理',algorithm:'P1 输入'}
    get('iv-weather-status').textContent=w?
      '原生降雨 '+(w.native.values?.rain_mmh??'—')+' mm/h · '+w.native.quality+' ｜ '+
      (w.override?'S 模拟':'原生读回')+' '+(w.current?.values.rain_mmh?.toFixed(2)??'未知')+' mm/h · '+
      (Object.keys(channels).filter(k=>w.effects[k]).map(k=>channels[k]).join('、')||'四项影响均关闭'):'天气通道未接入'
    const s=f.observation
    if(s)get('iv-sample').textContent='S · '+({observed:'有目标',empty:'空观测',pending:'等待交付',
      expired:'已过期',interrupted:'断流',between_samples:'采样间隔'}[s.state])+
      ' · 采样 '+(s.sample_ms??'—')+' / 交付 '+(s.delivered_ms??'—')+' ms'+
      (s.override?' · '+channel(s.override.command)+' '+s.override.effective_ms+' ms 起':'')
    list(sel,f.objects.map(a=>[String(a.id),(a.source||'Traffic')+' · '+types[a.kind]+' '+(a.script_id??a.native_id??a.id)+(a.created_ms!=null?' · '+a.created_ms+' ms':'')]))
    if(!sel.value)get('iv-target').replaceChildren()
    list(get('iv-events'),Object.keys(definitions()).map(k=>[k,k]))
    if(get('iv-key')?.value)updateTuning()
    const signature=JSON.stringify([nav().interventions().length,nav().previews(),nav().savedTuning().length,log.length])
    if(signature!==lastHistory){
      lastHistory=signature
      const entries=[...nav().interventions(),...nav().savedTuning().map(data=>({ms:data.saved_ms,action:'save',data}))]
      const nodes=entries.sort((a,b)=>a.ms-b.ms).map(({ms,action,data:r})=>{
        let detail
        const c=r.command,m=r.placement
        if(action==='navigation')detail=(r.request.navigation==='pause'?'暂停导航':'继续导航')+' · '+(r.error||'已下发')
        else if(action==='save')detail=r.tune.key+' · 已存修订 '+r.revision
        else if(action==='tuning')detail=r.tune.key+' → '+r.after+' · '+({next_start:'下次发车',effective:'已回读',
          waiting_condition:'等待条件',unconfirmed:'未确认',rejected:'已拒绝',unchanged:'值未变化'}[r.status])+(r.error||'')
        else if(r.undo)detail='撤销冻结申请 '+r.undo
        else if(r.trigger)detail='已请求触发 '+r.trigger+' · 结果见执行节点'
        else if(r.event_edit)detail='修改事件 '+Object.keys(r.event_edit).join('、')
        else if(c&&channel(c))detail=channel(c)+' · '+(r.error||'S 已应用配置')
        else if(c)detail=labels[c.op]+types[c.kind||'static']+' '+c.id+' · '+
          (r.error?'拒绝 · '+r.error:'已生效')+(m?' · 间距 '+m.projected_gap_m.toFixed(3)+' / 净距 '+m.clearance_m.toFixed(3)+' m':'')
        const line=el('div',ms+' ms · '+(detail||'未执行'))
        if(c&&r.effective_ms!=null){
          const cb=el('input');cb.type='checkbox';cb.checked=selected.has(r.event)
          cb.setAttribute('aria-label','选择 '+detail)
          cb.onchange=()=>cb.checked?selected.add(r.event):selected.delete(r.event)
          line.prepend(cb)
        }
        return line
      })
      for(const r of nav().previews())nodes.push(el('div','冻结预览 · '+(r.command?channel(r.command)||labels[r.command.op]+types[r.command.kind||'static']+' '+r.command.id:r.tune?.key||r.navigation||r.trigger||'修改事件')))
      get('iv-history').replaceChildren(...nodes.reverse(),...log.map(v=>el('div',v)))
    }
    draw()
  }

  let demo,sequence=0
  function demoButtons(){
    demo=null
    for(const [i,title] of ['改路候选','一级等待','二级重试','三级确认','四级复位'].entries()){
      button(get('iv-demo'),title,()=>begin(i),'demo-'+i)
    }
  }
  function identity(){
    const s=nav().record().snapshot
    return JSON.stringify([session,frame().world.epoch,frame().navigation.task,s.bundle_id,s.business_sha256])
  }
  function begin(level){
    check()
    if(demo)throw Error('请先结束当前演示')
    demo={level,id:++sequence,context:identity(),time:packet().sample_ms,attempts:0,route:'R18'}
    warning=el('button');warning.id='t100-warning';stage().append(warning)
    review=el('aside');review.id='t100-review';document.body.append(review)
    warning.onclick=()=>{review.hidden=false}
    renderReview()
  }
  function updateReview(){
    if(!demo)return
    if(demo.context!==identity()&&!demo.invalid){
      demo.invalid=true;demo.pending=null;renderReview()
    }
    const reading=review.querySelector('output')
    reading.textContent='实况 · 主车 '+frame().speed.toFixed(3)+' m/s · '+(phase()==='paused'?'仿真冻结':'世界运行中')
  }
  function renderReview(){
    const d=demo,level=d.level,id=d.id,reroute=!level
    const title=['南直道受阻 · 绕行增加 '+(d.route==='R18'?56:94)+' m','一级 · 等待行人','二级 · 短时缺帧','三级 · 持续定位丢失','四级 · 碰撞锁定'][level]
    warning.dataset.level=level
    warning.textContent='模拟 · '+title+(reroute?'　查看改路方案':'　查看处置')
    review.replaceChildren(el('b','独立模拟 · '+(reroute?'改路授权':'异常处置')),el('small',d.time+' ms · '+title),
      el('output'),el('small','不改变真实路线、故障状态或主车控制'))
    function action(label,key,fn,disabled=false){
      const btn=button(review,label,()=>{
        check()
        if(d!==demo||id!==demo.id||d.context!==identity()||d.invalid||d.done||!review.contains(btn))throw Error('原申请已失效')
        const result=fn()
        log.unshift(packet().sample_ms+' ms · 模拟 · '+result)
        d.result=result
        renderReview();refresh()
      },key)
      btn.disabled=disabled
    }
    if(d.invalid)review.append(el('p','任务或场景已变化，原申请失效'))
    else if(d.done)review.append(el('p',d.done))
    else if(reroute){
      const other=d.route==='R18'
      const chart=el('canvas');chart.width=242;chart.height=93
      const ctx=chart.getContext('2d')
      ctx.lineWidth=3;ctx.setLineDash([7,4])
      function line(color,pts){
        ctx.strokeStyle=color;ctx.beginPath();pts.forEach(p=>ctx.lineTo(...p));ctx.stroke()
      }
      line('#b98dff',[[6,55],[236,55]])
      line('#ffa455',[[6,55],[40,55],[66,other?15:85],[174,other?15:85],[198,55],[236,55]])
      ctx.fillStyle='#ff6565';ctx.fillRect(113,48,14,14)
      review.append(chart,el('div','原路线 R17 · 186 m　南直道阻塞'),
        el('div','候选 '+d.route+' · '+(other?'242 m · 106 s':'280 m · 耗时未知')),
        el('small','模拟申请 #'+d.id+' · '+(d.pending?'已同意，等待复核':'未授权')))
      action('暂不处理','later',()=>{d.pending=null;review.hidden=true;return '保留申请'})
      action('拒绝','deny',()=>d.done='已放弃候选，原路仍受阻')
      action('同意并复核','agree',()=>{d.pending=id;return '仅授权 '+d.route+'，待检查可行性、LD、LP 和执行条件'},!!d.pending)
      action('更新候选','replace',()=>{d.id=++sequence;d.route=other?'R19':'R18';d.pending=null;return '候选变化，旧授权失效'})
      action('原路恢复','restored',()=>{d.pending=null;return d.done='原申请作废，仍须复核其他停因'})
      action('模拟复核通过','pass',()=>d.done='复核通过，模拟切换至 '+d.route,d.pending!==id)
      action('模拟复核失败','fail',()=>{d.pending=null;return '复核失败，保持原路停车'},d.pending!==id)
    }else if(level===1){
      review.append(el('p','行人占用，等待全部停因解除'))
      action('模拟停因全部解除','clear',()=>d.done='自动复核通过')
    }else if(level===2){
      review.append(el('p','停车重试 '+d.attempts+' / 2 · 模拟预算'))
      action('重试成功','retry-ok',()=>d.done='重试成功，自动复核通过')
      action('重试失败','retry',()=>{
        if(++d.attempts>=2){d.level=3;return '重试耗尽，升级为三级'}
        return '重试失败，保持停车'
      })
    }else{
      const emergency=level===4
      review.append(el('p',emergency?'任务和队列锁定 · 普通继续无效':'禁止运动 · 等待停稳和排障'))
      for(const [key,label] of [['stopped','模拟停稳证据'],['clear','故障已解除'],['contextReady','上下文已重建']]){
        action((d[key]?'已核实 · ':'待核实 · ')+label,key,()=>{d[key]=!d[key];d.confirmed=d.assessed=false;return label+(d[key]?'已核实':'已失效')})
      }
      action('普通继续','continue',()=> '普通继续无效，保留锁定')
      action(emergency?'人工复位':'确认恢复导航','confirm',()=>{
        d.confirmed=true;return emergency?'已复位，待重评任务':'用户已确认，待复核执行条件'
      },!d.stopped||!d.clear||!d.contextReady||d.confirmed)
      if(emergency)action('重评任务','assess',()=>{d.assessed=true;return '任务重评通过，仍待复核'},!d.confirmed||d.assessed)
      const blocked=!d.confirmed||emergency&&!d.assessed
      action('模拟状态、轨迹与权限复核通过','pass',()=>d.done='复核通过，解除本次模拟锁定',blocked)
      action('模拟复核失败','fail',()=>{d.confirmed=d.assessed=false;return '复核失败，保留锁定'},blocked)
    }
    if(d.result)review.append(el('p',d.result))
    button(review,'收起',()=>{review.hidden=true},'hide')
    button(review,'结束模拟',()=>{warning.remove();review.remove();demo=null},'end')
    updateReview()
  }
  return {open,refresh,close}
})()
