'use strict'

// Display only. The common-window reader and its caller own eligibility.
// This projection never joins two events by label, proximity or frame number.
window.t100CommonDecision=(()=>{
  const sides=['p1','p2']
  const lanes={scene:'场景事件',perception:'感知输入',nav:'NAV 导航管理',gp:'GP 全局规划',
    ld:'LD 场景决策',lp:'LP 行为决策',control:'C 执行控制'}
  const stages={scene:'场景输入',perception:'感知输入',ld:lanes.ld,lp:'LP 行为与轨迹',
    control:lanes.control,response:'车辆实际响应'}
  const motion={speed:['实速','m/s'],acceleration:['纵向加速度','m/s²'],jerk:['Jerk','m/s³'],clearance:['离散净距','m']}
  const unavailable={scene:'无场景动作生效记录',perception:'无逐拍实收记录',
    nav:'无 NAV 消息',gp:'路线或有效时刻缺证',control:'无请求、施加及回执'}
  const codes={aligned:'相同目标 · 对齐点',missing:'数据缺失',different:'原字段不同 · 未配对',unpaired:'无对应关系证据'}
  const text=x=>typeof x==='string'&&x.trim().length>0
  const digest=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x)
  const tick=t=>Number.isSafeInteger(t)&&t>=0&&t%50===0
  const scalar=x=>text(x)||Number.isSafeInteger(x)
  const raw=x=>scalar(x)?x:null
  const stamp=x=>Number.isFinite(x)&&x>=0&&x<=Number.MAX_SAFE_INTEGER
  const empty=reason=>({ok:false,why:reason,signature:null})
  const fixed=Object.fromEntries(Object.entries(unavailable).map(([k,v])=>[k,empty(v)]))
  const fieldPath=(side,lane)=>side==='p2'?'p2.product.'+lane:
    lane==='ld'?'outputs.ld.behavior / sdk_ms':'plan_status / plan_ms'
  function decision(f,side,lane){
    const q=f[lane],state=q?.state,reason=raw(q?.reason),t=q?.source_ms
    const checked=side==='p1'&&lane==='ld'
    const fields={state:raw(state),reason,source_ms:stamp(t)?t:null}
    if(checked)fields.valid=typeof q?.valid==='boolean'?q.valid:null
    let why=''
    if(!q)why='无本帧记录'
    else if(checked&&q.valid!==true)why=q.valid===false?'输出无效':'有效标记缺失'
    else if(!scalar(state)||state==='missing')why='状态缺失'
    else if(!stamp(t))why='来源时间缺失'
    else if(t>f.ms)why='来源晚于本帧'
    if(why)return {...empty(why),fields}
    return {ok:true,state,reason,t,fields,label:JSON.stringify(state)+(reason!==null?' · '+reason:''),
      signature:JSON.stringify([state,reason])}
  }
  function checkWindow(d){
    const w=d?.window,p=d?.proof,c=p?.comparison,s=c?.scene
    if(d?.status!=='同窗观测'||d.sample_ms!==50||d.control!=='C1.0.0'||c?.control?.version!==d.control||
      ![d.p1_id,d.run_id].every(id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id))||d.p1_id===d.run_id||
      ![p?.assessment,p?.freeze,c?.p1_manifest,c?.p2_manifest,s?.bundle,s?.observation,s?.barriers].every(digest)||
      w?.anchor!=='first_received_objects'||!Array.isArray(w.objects)||!w.objects.length||
      new Set(w.objects).size!==w.objects.length||!w.objects.every(text)||
      !Number.isSafeInteger(w.samples)||w.samples<2||!tick(w.duration_ms)||w.duration_ms!==(w.samples-1)*50)
      throw Error('同窗锚点、双方来源或版本缺证')
    for(const side of sides){
      const t=w[side+'_start_ms'],rows=d.samples?.[side]
      if(!tick(t)||!tick(t+w.duration_ms)||!Array.isArray(rows)||rows.length!==w.samples)
        throw Error('决策时间轴缺证')
      for(let i=0;i<w.samples;i++)if(rows[i]?.ms!==t+50*i)throw Error('决策时间轴不连续')
    }
  }
  function classify(lane,a,b){
    if(!a.ok||!b.ok)return 'missing'
    if(lane==='perception')return 'aligned' // exact target set at the verified origin only
    if((lane==='ld'||lane==='lp')&&(a.state!==b.state||
      (a.reason!==null&&b.reason!==null&&a.reason!==b.reason)))return 'different'
    return 'unpaired'
  }
  function prepare(d,{routeAt,planAt,curveSamples}){
    checkWindow(d)
    const w=d.window,n=w.samples,channels={},tracks={},switches={}
    for(const k of Object.keys(motion))channels[k]=curveSamples(d,k)
    function at(side,t){
      if(!sides.includes(side)||!tick(t))return null
      const i=(t-w[side+'_start_ms'])/50
      return Number.isSafeInteger(i)&&i>=0&&i<n&&d.samples[side][i].ms===t?i:null
    }
    for(const lane of Object.keys(lanes)){
      tracks[lane]={}
      const changes=new Set()
      for(const side of sides){
        const rows=d.samples[side],samples=[]
        let previous=null,path,route
        for(let i=0;i<n;i++){
          const f=rows[i]
          let v=fixed[lane]
          if(lane==='perception'&&i===0){
            v={ok:true,t:f.ms,label:'首次实收 '+w.objects.join('、'),signature:'anchor'}
          }else if(lane==='ld'||lane==='lp'){
            v=decision(f,side,lane)
          }else if(lane==='gp'){
            // Reuse only the identical validated record. Every sample must
            // reference it, in sequence, within its own delivery interval.
            const ref=Number.isSafeInteger(f.gp)&&f.gp>=0?d.gp_paths?.[side]?.[f.gp]:null
            if(!ref||f.gp_issue||path!==ref||!route||f.ms<route.committed_ms||
              (side==='p2'&&f.ms>=route.expires_ms)){
              path=ref
              route=ref&&!f.gp_issue?routeAt(d,side,i):null
            }
            if(route&&route===ref){
              v={ok:true,t:route.source_ms,label:(side==='p1'?'S 旁路 ':'交付 ')+route.sequence,
                route,signature:JSON.stringify([route.sha256,route.sequence,route.committed_ms])}
            }else if(text(f.gp_issue))v=empty(f.gp_issue)
          }
          if(previous?.ok&&v.ok&&previous.signature!==v.signature)changes.add(i)
          samples.push(v)
          previous=v
        }
        tracks[lane][side]=samples
      }
      const track=tracks[lane]
      track.status=track.p1.map((a,i)=>classify(lane,a,track.p2[i]))
      switches[lane]=[...changes].sort((a,b)=>a-b)
    }
    function select(i){
      if(!Number.isSafeInteger(i)||i<0||i>=n)throw Error('无对应的同窗帧')
      const out={i,relative_ms:i*50,delta:{}}
      for(const side of sides){
        const f=d.samples[side][i]
        const sample={ms:f.ms,id:side==='p1'?d.p1_id:d.run_id,plan:planAt(f),motion:{}}
        for(const lane of Object.keys(lanes))sample[lane]=tracks[lane][side][i]
        for(const k of Object.keys(motion))sample.motion[k]=channels[k][side][i]
        out[side]=sample
      }
      for(const k of Object.keys(motion))out.delta[k]=channels[k].delta[i]
      return out
    }
    return {at,select,tracks,switches}
  }

  function number(v,unit,signed=false){
    if(!Number.isFinite(v))return '数据缺失'
    const n=v.toFixed(3)
    return (signed&&v>0?'+':'')+(v!==0&&Number(n)===0?v.toExponential(2):n)+' '+unit
  }
  // Show exactly the subset exported by common_window._samples. A plan
  // sample and an LD/LP state on the same frame are separate observations.
  function detail(d,view,side,stage){
    const f=view[side],v=f[stage],scene=d.proof.comparison.scene
    const pre={run_id:f.id,sim_ms:f.ms}
    let source='',fact='',missing='',fields={}
    if(stage==='scene'){
      source='平台核验 · 固定世界配置'
      fact='场地与投放脚本摘要可核对'
      missing='事件条件、实际动作及生效时刻'
      fields={bundle:scene.bundle,barriers:scene.barriers,traffic:digest(scene.traffic)?scene.traffic:null}
    }else if(stage==='perception'){
      source='平台核验 · '+(side==='p1'?'perception_rx':'p2.input.observations')
      fact=v.ok?v.label:'本帧无逐拍实收记录'
      missing='目标位置、速度、时效'+(v.ok?'':'及本帧实收目标')
      fields={observation_config:scene.observation,first_received_objects:v.ok?d.window.objects:null}
    }else if(stage==='ld'||stage==='lp'){
      source=(side==='p1'&&stage==='lp'?'平台记录 · ':'算法字段 · ')+fieldPath(side,stage)
      fact=v.ok?'原值 '+v.label:v.why
      fields={record:v.fields}
      missing=(v.ok?'':'有效状态或来源时间、')+(v.fields?.reason==null?'原因字段、':'')
      if(stage==='ld')missing+='命中规则、约束及解除条件'
      else{
        const p=f.plan
        if(p){
          fact+='。平台另录 LP 抽样 '+p.points.length+' / '+p.total+' 点，来源 '+p.ms+' ms'
          fields.plan={ms:p.ms,total:p.total,points:p.points}
        }else missing+='有效轨迹、'
        missing+='目标速度及行为与轨迹的关联'
      }
    }else if(stage==='control'){
      source='控制版本 · '+d.control
      fact='请求、实际施加、回执均未提供'
      missing='各指令内容、来源时刻及对应关系'
      fields={request:null,applied:null,receipt:null}
    }else{
      source='平台实测 · Jerk 由连续加速度复算'
      fact=Object.entries(motion).map(([k,[name,u]])=>name+' '+number(f.motion[k],u)).join('　')
      missing=(view.i?'':'首帧 Jerk、')+'停稳时刻、停车净距及对应控制指令'
      fields=f.motion
    }
    return {source,fact,missing,raw:{...pre,...fields}}
  }
  function evidence(parent,tools,d,model,jump){
    const {create,button,M}=tools
    const cards={}
    create(parent,'h3','六环节对照 · P1 基线与 P2 候选')
    create(parent,'p','各环节仅列同帧可核字段。完整原始消息、触发条件、参数门限和模块耗时缺证。同帧出现不能证明因果关系。','p2-help')
    const heading=create(parent,'div',null,'p2-decision-pair')
    const times={}
    for(const side of sides)times[side]=create(heading,'strong',null,'p2-decision-'+side)
    for(const [stage,title] of Object.entries(stages)){
      const row=create(parent,'details',null,'p2-decision-stage')
      row.dataset.decisionStage=stage
      const summary=create(row,'summary',title)
      const pair=create(row,'div',null,'p2-decision-pair')
      const card={row,summary}
      for(const side of sides){
        const section=create(pair,'article')
        const source=create(section,'strong',null,'p2-decision-'+side)
        const fact=create(section,'p')
        const missing=create(section,'small')
        const clocks=create(section,'div',null,'p2-decision-sources')
        const links={}
        if(['perception','ld','lp'].includes(stage)){
          for(const key of stage==='lp'?['state','plan']:['state']){
            const b=button(clocks,'',()=>{
              if(!row.open||row.hidden||b.disabled||b.targetIndex==null)return
              jump(b.targetIndex)
              if(b.disabled&&!row.hidden)summary.focus({preventScroll:true})
            })
            b.dataset.decisionSource=side+'-'+stage+'-'+key
            links[key]=b
          }
        }
        const box=create(section,'details')
        create(box,'summary','查看原始字段')
        const raw=create(box,'pre')
        raw.tabIndex=0
        raw.setAttribute('aria-label',side.toUpperCase()+' '+title+'原始字段')
        card[side]={source,fact,missing,raw,links,box}
      }
      if(stage==='response')card.delta=create(row,'output',null,'p2-decision-delta')
      cards[stage]=card
    }
    let selected
    function updateStage(stage){
      const card=cards[stage]
      if(!selected||!card.row.open||card.row.hidden)return
      for(const side of sides){
        const v=selected[side],c=card[side],info=detail(d,selected,side,stage)
        c.source.textContent=side.toUpperCase()+' · '+M.time(v.ms)+'　'+info.source
        c.fact.textContent=info.fact
        c.missing.textContent='数据缺失 · '+info.missing
        c.raw.textContent=JSON.stringify(info.raw,null,2)
        for(const [key,b] of Object.entries(c.links)){
          const t=key==='plan'?v.plan?.ms:v[stage].t
          b.targetIndex=model.at(side,t)
          b.disabled=b.targetIndex===null
          b.textContent=(key==='plan'?'轨迹来源 ':'字段来源 ')+(stamp(t)?t+' ms':'缺证')
          b.title=!b.disabled?'跳至来源帧 · 相对 +'+M.time(50*b.targetIndex):
            stamp(t)?'窗外或无精确对应帧':'未提供有效来源时间'
        }
      }
      if(card.delta)card.delta.textContent='同刻差 P2−P1　'+Object.entries(motion)
        .map(([k,[title,u]])=>title+' '+number(selected.delta[k],u,true)).join('　')
    }
    for(const [stage,card] of Object.entries(cards))card.row.ontoggle=()=>updateStage(stage)
    return {
      show(lane,focus){
        const card=cards[lane]
        if(!card)return
        card.row.open=true
        updateStage(lane)
        if(focus){card.summary.focus();card.summary.scrollIntoView({block:'center'})}
      },
      update(view,only,focusFallback){
        selected=view
        for(const side of sides)times[side].textContent=side.toUpperCase()+'.0.0 · '+M.time(view[side].ms)
        for(const [key,title] of Object.entries(stages)){
          const c=cards[key]
          const hidden=only&&key==='perception'&&view.i===0
          if(hidden&&c.row.contains(c.row.ownerDocument.activeElement))focusFallback.focus({preventScroll:true})
          c.row.hidden=hidden
          c.summary.textContent=title+'　'+(key==='response'?'实测与复算 · 同刻差':codes[model.tracks[key].status[view.i]])
          updateStage(key)
        }
      }
    }
  }

  const tint={p1:['#317fba','#4f9bd3'],p2:['#ba712b','#d7934b']}
  // The axis measures observation time, not the source clock on a message.
  // Missing samples interrupt the band, including isolated one-frame gaps.
  function paint(c,track,side,from,to,selected,only){
    const w=c.clientWidth,h=c.clientHeight
    if(!w||!h)return
    const scale=Math.min(window.devicePixelRatio||1,2)
    c.width=Math.round(w*scale);c.height=Math.round(h*scale)
    const g=c.getContext('2d'),samples=track[side],step=(w-4)/(to-from)
    const x=i=>2+(i-from)*step
    g.scale(scale,scale)
    let tone=0
    for(let i=from;i<=to;i++){
      const a=samples[i]
      if(!a.ok||only&&track.status[i]==='aligned')continue
      const changed=i>0&&samples[i-1].ok&&samples[i-1].signature!==a.signature
      if(changed)tone=1-tone
      const left=Math.max(0,x(i)-step/2),right=Math.min(w,x(i)+step/2)
      g.fillStyle=tint[side][tone]
      if(a.signature==='anchor')g.fillRect(x(i)-2,2,5,h-4)
      else g.fillRect(left,5,right-left,h-10)
      if(track.status[i]==='different'){
        g.fillStyle='#ddaaff';g.fillRect(left,h-4,right-left,2)
      }
      if(changed){
        g.fillStyle='#43dfc6';g.fillRect(x(i)-1,1,3,h-2)
      }
    }
    // At low zoom a narrow missing sample must still interrupt the band.
    if(step<1){
      g.fillStyle='#0b1724'
      for(let i=from;i<=to;i++)if(!samples[i].ok&&(samples[i-1]?.ok||samples[i+1]?.ok))
        g.fillRect(Math.floor(x(i)),4,1,h-8)
    }
    if(selected>=from&&selected<=to){
      g.fillStyle='#fff';g.fillRect(x(selected)-1,0,2,h)
    }
    c.dataset.frameIndex=String(selected)
    c.dataset.from=String(from);c.dataset.to=String(to)
  }
  function timeline(panel,bar,tools,d,model,seek,enabled){
    const {create,button,M}=tools,end=d.window.samples-1
    let selected=0,from=0,to=end,last=-1,only=false,filter='all',drag=null
    const clock=create(bar,'output',null,'p2-decision-clock')
    const modules=create(bar,'select')
    modules.setAttribute('aria-label','筛选决策模块')
    modules.add(new Option('全部模块','all'))
    for(const [k,title] of Object.entries(lanes))modules.add(new Option(title,k))
    function action(id,title,fn){
      const b=button(bar,title,()=>{if(enabled())fn()})
      b.dataset.decisionAction=id
      return b
    }
    const difference=action('differences','仅看差异',()=>{only=!only;stopDrag();redraw()})
    function matches(key){return filter==='all'||filter===key}
    function moveChange(sign){
      let found=null
      for(const [key,indices] of Object.entries(model.switches)){
        if(!matches(key))continue
        for(const i of indices)if((i-selected)*sign>0&&(found===null||(found-i)*sign>0))found=i
      }
      return found
    }
    const prev=action('prev','上次变化',()=>{const i=moveChange(-1);if(i!=null)seek(i)})
    const next=action('next','下次变化',()=>{const i=moveChange(1);if(i!=null)seek(i)})
    function range(start,size){
      const span=Math.min(end,Math.max(1,Math.round(size)))
      from=Math.max(0,Math.min(end-span,Math.round(start)));to=from+span
    }
    function zoom(factor,anchor){
      const size=Math.min(end,Math.max(1,Math.round((to-from)*factor)))
      if(size===to-from)return
      range(anchor-(anchor-from)*size/(to-from),size)
      redraw()
    }
    const plus=action('in','放大',()=>zoom(.5,(from+to)/2))
    const minus=action('out','缩小',()=>zoom(2,(from+to)/2))
    action('reset','全窗',()=>{range(0,end);redraw()})
    const axis=create(panel,'div',null,'p2-decision-axis')
    const context=create(axis,'span','相对时间')
    const ticks=create(axis,'div')
    const left=create(ticks,'span'),center=create(ticks,'span'),right=create(ticks,'span')
    create(axis,'span','本帧字段 · 来源钟')
    create(axis,'span','对应关系')
    const rows={}
    const guard=()=>enabled()&&!panel.hidden
    function stopDrag(){
      const prior=drag
      drag=null
      if(prior?.c.hasPointerCapture?.(prior.pointer))prior.c.releasePointerCapture(prior.pointer)
    }
    function choose(key,i,focus=false){
      if(!guard()||!matches(key)||!Number.isSafeInteger(i)||i<0||i>end)return
      const status=model.tracks[key].status[i]
      if(only&&status==='aligned')return
      seek(i)
      if(key==='gp'||key==='nav'){
        route.open=true
        updateRoutes(model.select(i))
        if(focus){routeTitle.focus();routeTitle.scrollIntoView({block:'center'})}
      }else details.show(key,focus)
    }
    function bind(c,key,side){
      c.dataset.decisionSide=side
      c.setAttribute('role','slider')
      c.setAttribute('aria-label',lanes[key]+' · '+side.toUpperCase()+' 时间线')
      c.setAttribute('aria-valuemin','0');c.setAttribute('aria-valuemax',String(end))
      c.tabIndex=0
      function position(e){
        const width=c.clientWidth-4
        if(width<=0||!Number.isFinite(e.offsetX))return null
        return Math.max(0,Math.min(1,(e.offsetX-2)/width))
      }
      c.onwheel=e=>{
        if(!guard()||!matches(key)||e.ctrlKey||e.metaKey||e.altKey||!Number.isFinite(e.deltaY)||
          !e.deltaY||drag||c.ownerDocument.activeElement!==c)return
        const fraction=position(e)
        if(fraction===null)return
        const size=to-from
        if((size===1&&e.deltaY<0)||(size===end&&e.deltaY>0))return
        e.preventDefault();zoom(e.deltaY<0 ? .5 : 2,from+fraction*size)
      }
      c.onpointerdown=e=>{
        if(!guard()||!matches(key)||e.button!==0||!Number.isFinite(e.clientX)||drag||position(e)===null)return
        e.preventDefault();c.focus({preventScroll:true});c.setPointerCapture(e.pointerId)
        drag={c,pointer:e.pointerId,x:e.clientX,from,size:to-from,moved:false}
      }
      c.onpointermove=e=>{
        if(!guard()||drag?.c!==c||drag.pointer!==e.pointerId||!Number.isFinite(e.clientX)||c.clientWidth<=4)return
        const dx=e.clientX-drag.x
        if(Math.abs(dx)<4&&!drag.moved)return
        drag.moved=true
        range(drag.from-dx*drag.size/(c.clientWidth-4),drag.size)
        redraw()
      }
      c.onpointerup=e=>{
        if(drag?.c!==c||drag.pointer!==e.pointerId)return
        const click=!drag.moved&&Math.abs(e.clientX-drag.x)<4
        stopDrag()
        const fraction=position(e)
        if(click&&fraction!==null)choose(key,from+Math.round(fraction*(to-from)))
      }
      c.onpointercancel=c.onlostpointercapture=e=>{
        if(drag?.c===c&&drag.pointer===e.pointerId)stopDrag()
      }
      c.onkeydown=e=>{
        if(!guard()||!matches(key)||e.ctrlKey||e.altKey||e.metaKey||drag)return
        let i=selected
        switch(e.key){
          case 'ArrowLeft':i--;break
          case 'ArrowRight':i++;break
          case 'Home':i=0;break
          case 'End':i=end;break
          case 'PageUp':i-=to-from;break
          case 'PageDown':i+=to-from;break
          case 'Enter':case ' ':break
          default:return
        }
        e.preventDefault();e.stopPropagation()
        i=Math.max(0,Math.min(i,end))
        if(only&&model.tracks[key].status[i]==='aligned'){seek(i);return}
        choose(key,i,e.key==='Enter'||e.key===' ')
      }
    }
    for(const [key,title] of Object.entries(lanes)){
      const row=create(panel,'article',null,'p2-decision-row')
      row.dataset.decisionLane=key
      create(row,'strong',title)
      const card={row}
      for(const side of sides){
        const label=create(row,'span',side.toUpperCase(),'p2-decision-'+side)
        const c=create(row,'canvas')
        bind(c,key,side)
        const value=create(row,'span',null,'p2-decision-value')
        card[side]={c,value,label}
      }
      card.status=button(row,'',()=>choose(key,selected,true))
      rows[key]=card
    }
    const help=create(panel,'p',null,'p2-help')
    create(panel,'p','首次实收相同目标定义为 +0，任务派发与场景动作对齐缺证。白线为选中帧，青线为相邻有效帧的原字段变化，紫线为双侧原字段差异。蓝色 P1 与橙色 P2 的状态带按观测帧绘制。未提供共用码表与跨侧事件标识，不判定提前、延后或单侧执行。','p2-help')
    create(panel,'p','点击轨道或用方向键核对同帧，回车展开详情。聚焦后滚轮缩放，左右拖动平移。状态来源时间可能早于观测帧，时差与因果关系缺证。','p2-help')
    const route=create(panel,'details',null,'p2-decision-route')
    const routeTitle=create(route,'summary','NAV 与 GP · 来源对照')
    const pair=create(route,'div',null,'p2-decision-pair'),routes={}
    for(const side of sides){
      const column=create(pair,'article')
      create(column,'strong',side.toUpperCase()+(side==='p1'?' · S 旁路观测':' · GP 交付'),'p2-decision-'+side)
      create(column,'p','NAV 导航消息 · 数据缺失')
      const caption=create(column,'p')
      const links=create(column,'div',null,'p2-decision-sources')
      const stamps={source_ms:'来源',committed_ms:'归档'}
      if(side==='p1')stamps.observed_ms='旁路观测'
      const clocks={}
      for(const [field,name] of Object.entries(stamps)){
        const b=button(links,'',()=>{
          if(!route.open||b.disabled||b.targetIndex==null||!guard())return
          seek(b.targetIndex)
          if(b.disabled)routeTitle.focus({preventScroll:true})
        })
        b.dataset.decisionSource=side+'-gp'+(field==='source_ms'?'':'-'+field)
        clocks[field]={b,name}
      }
      const raw=create(column,'pre')
      raw.tabIndex=0
      raw.setAttribute('aria-label',side.toUpperCase()+' GP 原始字段')
      routes[side]={caption,clocks,raw}
    }
    const details=evidence(panel,tools,d,model,i=>{if(guard())seek(i)})
    function updateRoutes(view){
      if(!route.open)return
      for(const side of sides){
        const v=view[side].gp,r=v.route,card=routes[side]
        card.caption.textContent=r?'来源 '+r.source_ms+' ms　'+(side==='p1'?'旁路观测 '+r.observed_ms+' ms　':'')+
          '归档 '+r.committed_ms+' ms　'+r.points.length+' 点':'数据缺失 · '+v.why
        for(const [field,{b,name}] of Object.entries(card.clocks)){
          const t=r?.[field]
          b.targetIndex=model.at(side,t)
          b.disabled=b.targetIndex===null
          b.textContent=name+(r?' '+t+' ms':'缺证')
          b.title=!r?'无有效记录':b.disabled?'无窗内对应帧':'定位至'+name+'帧'
        }
        card.raw.textContent=r?JSON.stringify({run_id:r.run_id,source:r.source,sha256:r.sha256,sequence:r.sequence,
          source_ms:r.source_ms,observed_ms:r.observed_ms,committed_ms:r.committed_ms,expires_ms:r.expires_ms},null,2):''
      }
    }
    route.ontoggle=()=>updateRoutes(model.select(selected))
    function redraw(){
      if(!guard())return
      const view=model.select(selected)
      panel.dataset.index=String(selected)
      panel.dataset.from=String(from);panel.dataset.to=String(to)
      clock.textContent='+'+M.time(view.relative_ms)+'　P1 '+M.time(view.p1.ms)+'　P2 '+M.time(view.p2.ms)
      context.textContent='相对时间'+(selected<from||selected>to?' · 帧在窗外':'')
      left.textContent='+'+M.time(50*from)
      center.textContent=(to-from<2?'':'+'+M.time(50*Math.floor((from+to)/2)))
      right.textContent='+'+M.time(50*to)
      difference.setAttribute('aria-pressed',String(only))
      prev.disabled=moveChange(-1)===null;next.disabled=moveChange(1)===null
      plus.disabled=to-from===1;minus.disabled=to-from===end
      help.textContent=only?'仅隐藏可确认相同的首次实收目标对齐点，缺证和未配对记录仍保留。':
        '选择右侧对应关系可查看原始字段。灰色空白表示数据缺失。'
      for(const [key,card] of Object.entries(rows)){
        const track=model.tracks[key],status=track.status[selected]
        const hidden=!matches(key)||only&&status==='aligned'
        if(hidden&&card.row.contains(card.row.ownerDocument.activeElement))modules.focus({preventScroll:true})
        if(hidden&&drag&&card.row.contains(drag.c))stopDrag()
        card.row.hidden=hidden
        card.row.dataset.comparison=status
        if(hidden)continue
        card.status.textContent=codes[status]
        card.status.setAttribute('aria-label',lanes[key]+' · '+codes[status]+'，查看详情')
        for(const side of sides){
          const {value,c}=card[side],f=view[side][key]
          value.dataset.valid=String(f.ok)
          value.textContent=f.ok?f.label+' · '+f.t+' ms':'数据缺失 · '+f.why
          value.title=value.textContent
          c.setAttribute('aria-valuenow',String(selected))
          c.setAttribute('aria-valuetext','+'+M.time(selected*50)+' · '+value.textContent)
          c.title=side.toUpperCase()+' '+M.time(view[side].ms)+' · '+value.textContent
          paint(c,track,side,from,to,selected,only)
        }
      }
      updateRoutes(view)
      details.update(view,only,difference)
    }
    modules.onchange=()=>{
      if(!guard())return
      stopDrag()
      filter=Object.hasOwn(lanes,modules.value)?modules.value:'all'
      redraw()
    }
    return {stopDrag,update(i){
      selected=i
      if(last!==i&&!drag&&(i<from||i>to))range(i-(to-from)/2,to-from)
      last=i
      redraw()
    }}
  }

  function mount({tabsHost,area,tools,d,seek,draw,curve,toggle,plots,routeAt,planAt,curveSamples}){
    const {create,button}=tools
    const head=area.querySelector('.p2-window-plot-tools')
    const list=area.querySelector('.p2-window-plots')
    const tablist=create(tabsHost,'div',null,'p2-decision-tabs')
    tablist.setAttribute('role','tablist')
    tablist.setAttribute('aria-label','同窗核对方式')
    const bar=create(tabsHost,'div',null,'p2-decision-tools')
    const panel=create(area,'section',null,'p2-decision-panel')
    const tabs={},panels={motion:list,decision:panel}
    let active='motion',timelineUI=null,initialized=false
    const enabled=()=>active==='decision'
    function layout(){
      for(const [key,tab] of Object.entries(tabs)){
        const on=key===active
        tab.setAttribute('aria-selected',String(on));tab.tabIndex=on?0:-1
        panels[key].hidden=!on
        panels[key].inert=!on
      }
      head.inert=head.hidden=enabled()
      bar.inert=bar.hidden=!enabled()
      toggle.disabled=curve.disabled=enabled()
    }
    function change(key){
      tabs[key].focus({preventScroll:true})
      if(key===active)return
      plots.leave();timelineUI?.stopDrag()
      active=key
      if(enabled()&&!initialized){
        initialized=true
        try{
          const model=prepare(d,{routeAt,planAt,curveSamples})
          timelineUI=timeline(panel,bar,tools,d,model,seek,enabled)
        }catch(error){
          bar.replaceChildren()
          panel.replaceChildren()
          create(panel,'p','决策数据缺失 · '+error.message,'p2-help')
        }
      }
      layout()
      draw()
      area.scrollIntoView({block:'start'})
    }
    for(const [key,title] of Object.entries({motion:'运动曲线',decision:'决策对比'})){
      const tab=button(tablist,title,()=>change(key))
      tab.dataset.windowTab=key
      tab.id='p2-window-tab-'+key
      tab.setAttribute('role','tab')
      const content=panels[key]
      content.id='p2-window-panel-'+key
      content.setAttribute('role','tabpanel')
      content.setAttribute('aria-labelledby',tab.id)
      tab.setAttribute('aria-controls',content.id)
      tab.onkeydown=e=>{
        if(e.ctrlKey||e.altKey||e.metaKey)return
        const other=key==='motion'?'decision':'motion'
        const next={ArrowLeft:other,ArrowRight:other,Home:'motion',End:'decision'}[e.key]
        if(!next||!Object.hasOwn(panels,next))return
        e.preventDefault();e.stopPropagation();change(next)
      }
      tabs[key]=tab
    }
    layout()
    return {update(i){if(enabled())timelineUI?.update(i);return enabled()},dispose(){timelineUI?.stopDrag()}}
  }
  return {mount,prepare,detail}
})()
