'use strict'

// Q16.6–7. A comparison window has a separate entry and never supplies a whole-run result.
window.t100LPReport=(()=>{
  const labels={
    completion:'到达标记',arrival_error:'到达误差',recovery:'恢复义务',collision:'碰撞区间',
    clearance:'最小障碍物净距',boundary:'越界区间',unauthorized:'违规通行',response:'决策响应',
    wrong_decision:'决策矛盾',wrong_restart:'错误复行',invalid_stop:'不必要停车',switches:'左右决策切换',
    mean_speed:'平均速度',wait:'等待时长',duration:'任务耗时',detour:'绕行增量',accel:'纵向加速度峰值',
    jerk:'Jerk 峰值',lat_acc:'横向加速度峰值',curvature_change:'曲率变化',steer_jitter:'转向抖动',
    cpu_pct:'CPU 占用率',rss_mib:'常驻内存'
  }
  const roles={planning:'SDK 规划',control:'SDK 控制',planner_compute_ms:'规划进程计算',
    planner_round_trip_ms:'规划进程往返',c1_processing_ms:'C1 服务处理',c1_round_trip_ms:'C1 服务往返'}
  const stats={max:'最大值',mean:'均值',timeout:'超时',p95:'P95',p99:'P99'}
  const sides={left:'左侧',right:'右侧',avoid_left:'左绕',avoid_right:'右绕'}
  const finite=Number.isFinite
  const onFrame=(ms,first,last)=>Number.isSafeInteger(ms)&&ms>=first&&ms<=last&&ms%50===0
  const digest=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v)
  const metricName=key=>{
    const [type,stat]=key.split('.')
    return labels[key]||(roles[type]&&stats[stat]?roles[type]+' '+stats[stat]:key)
  }
  function verify(data,item,run,meta){
    function check(ok){if(!ok)throw Error('原件、身份、指标或关联帧不符，已停止明细回放')}
    check(item.complete===true&&item.engineering===false&&!item.scope_issue&&!item.condition_issue&&!item.receipt_issue&&
      data?.run_id===run.run_id&&run.status==='complete'&&meta?.complete===true&&meta.acceptance===true&&
      data.ego===meta.ego&&meta.ego===run.ego&&meta.version==='P2.0.0'&&data.control==='C1.0.0'&&
      data.control===meta.controller_version&&data.build===meta.build&&digest(data.build))
    for(const k of ['run_id','slot','repeat','case_id','condition_hash','at_ms','verdict'])check(data[k]===item[k])
    for(const k of ['slot','repeat','case_id','condition_hash'])check(data[k]===meta[k])
    for(const k of ['freeze','rules','assessment'])check(digest(data.proof?.[k]))
    const archive=item.evidence?.archive
    check(archive&&archive['manifest.json']&&archive['sdk.blocks']&&archive['history.db']&&
      Object.keys(archive).length===Object.keys(data.proof.archive).length&&
      Object.entries(archive).every(([k,hash])=>digest(hash)&&hash===data.proof.archive[k]))
    const all=data.whole
    check(all.first_ms===run.first_ms&&run.first_ms===0&&all.last_ms===run.last_ms&&
      all.frames===run.frame_count&&onFrame(data.at_ms,0,run.last_ms)&&Array.isArray(data.events))
    let prev=-1
    for(const part of [all,...data.events]){
      const {first_ms:a,last_ms:b,objects,clearance:c,timing:t}=part
      const within=ms=>onFrame(ms,a,b)
      check(onFrame(a,0,run.last_ms)&&onFrame(b,a,run.last_ms)&&part.frames===(b-a)/50+1)
      if(part!==all){
        check(a>prev&&(part.returned_ms===null?b===run.last_ms:b===part.returned_ms&&a<b))
        prev=b
        check(part.changes.every(o=>within(o.ms))&&(part.switches===null||part.changes.length===part.switches))
      }
      check(Array.isArray(objects)&&new Set(objects.map(o=>o.id)).size===objects.length)
      for(const o of objects)check(Number.isSafeInteger(o.id)&&finite(o.value)&&o.value>=0&&
        within(o.first_ms)&&within(o.last_ms)&&within(o.ms)&&o.first_ms<=o.ms&&o.ms<=o.last_ms)
      if(objects.length){
        const sorted=objects.slice().sort((x,y)=>x.value-y.value||x.ms-y.ms)
        const ids=objects.filter(o=>o.value===c?.value&&o.ms===c?.ms).map(o=>o.id)
        check(c&&sorted[0].ms===c.ms&&sorted[0].value===c.value&&ids.length===c.ids.length&&
          ids.every(id=>c.ids.includes(id)))
      }else check(c===null)
      if(part.lat_acc)check(within(part.lat_acc.ms)&&finite(part.lat_acc.value))
      const other=[...t.missing,...t.skipped,...t.timeout]
      check(Number.isSafeInteger(t.samples)&&t.samples>=0&&t.samples+other.length===part.frames&&
        new Set(other).size===other.length&&other.every(within))
      for(const stat of ['p95','p99','max']){
        const m=t[stat]
        check(t.samples?m&&within(m.ms)&&!other.includes(m.ms)&&finite(m.value)&&m.value>0:!m)
      }
    }
    for(const key of ['clearance','lat_acc','detour','switches']){
      const m=item.metrics[key]
      if(m?.value==null)continue
      if(key==='clearance'||key==='lat_acc')check(m.value===all[key]?.value&&m.ms===all[key].ms)
      else check(data.events.length===1&&m.value===data.events[0][key]&&m.ms===data.events[0].returned_ms)
    }
  }
  // No acceptance threshold is borrowed from SDK aggregates, another interval or an example.
  function assess(m,paired=[]){
    const value=finite(m?.value)
    const limit=finite(m?.limit)&&['lower','higher'].includes(m.direction)
    const pass=m?.verdict==='不适用'?'不适用':!value?'证据不足':m.verdict==='失败'?'失败':
      !limit?'待判定':m.verdict==='通过'?'通过':m.verdict==='缺证'?'证据不足':'待判定'
    const result={pass,threshold:limit?(m.direction==='lower'?'≤ ':'≥ ')+m.limit:'—',
      change:'证据不足',baseline:null,delta:null}
    const related=paired.filter(p=>p?.unit===m?.unit&&p?.candidate===m?.value&&finite(p?.baseline)&&finite(p?.delta))
    if(!value||related.length!==1||related[0].candidate-related[0].baseline!==related[0].delta)return result
    const p=related[0]
    result.baseline=p.baseline;result.delta=p.delta
    result.change=finite(m.tolerance)&&m.tolerance>=0&&['lower','higher'].includes(m.direction)&&
      ['改善','持平','退化'].includes(p.verdict)?p.verdict:'待判定'
    return result
  }
  function show(tools,item,run,open,initial='lp'){
    const {M,ui,create,button,dialog,details,request}=tools
    const meta=M.info(run)
    if(!meta||window.t100P2.checkRun(run,item)||run.status!=='complete'||item.complete!==true||
       meta.slot!==item.slot||meta.condition_hash!==item.condition_hash||run.ego!==meta.ego)
      throw Error('运行号或场景与报告不符')
    const box=dialog('product-run-report','闭环评测 · 位置 '+item.slot+' · '+meta.ego,
      [item.label,'第 '+item.repeat+' 次',meta.version,meta.controller_version,'候选 '+M.val(meta.build).slice(0,12)].join(' · '))
    const {main,root,message}=box
    const analysis=M.audit(item,'')
    const canAudit=!ui.historical&&item.engineering===false&&meta.acceptance===true&&
      !item.scope_issue&&!item.condition_issue&&!item.receipt_issue&&item.evidence?.archive&&!!item.obligations
    const nav=create(main,'nav',null,'p2-eval-nav')
    const tabs=[['six','六维报告'],['lp','局部规划专项']].map(([key,title])=>{
      const b=button(nav,title,()=>select(key))
      b.dataset.page=key
      return b
    })
    if(canAudit&&!item.supplement)button(nav,'P1 与 P2 同窗观测',()=>window.t100CommonWindow.show(tools,item,go))
    create(main,'p',['原判 '+M.val(item.verdict),analysis.violation?'安全违规，场景失败':analysis.uncertain?'安全证据不足':'',
      item.reason,item.engineering?'工程记录不计验收':''].filter(Boolean).join(' · '),
      analysis.violation||analysis.uncertain?'p2-attention':'')
    const panel=create(main,'section',null,'p2-eval-panel')
    const fmt=(v,unit='')=>finite(v)?String(Number(v.toFixed(6)))+(unit?' '+unit:''):'—'
    const valid=ms=>onFrame(ms,run.first_ms,run.last_ms)
    let page='',query,selection=0
    async function go(ms,target){
      if(!valid(ms))throw Error('超出实录时间轴')
      ui.lpTarget=target?{...target,run_id:run.run_id,ms}:null
      root.close()
      await open(ms)
    }
    function jump(host,label,ms,target){
      if(!valid(ms)){create(host,'small',label+'缺证');return}
      const b=button(host,label+' '+M.time(ms),()=>go(ms,target))
      b.dataset.at=String(ms)
      return b
    }
    function table(host,headers){
      const scroller=create(host,'div',null,'p2-eval-scroll')
      const node=create(scroller,'table')
      const tr=create(create(node,'thead'),'tr')
      for(const name of headers)create(tr,'th',name)
      return create(node,'tbody')
    }
    function source(tr,label,value){
      const content=details(create(tr,'td'),label,value)
      return content
    }
    function values(tr,items){
      for(const text of items){
        const td=create(tr,'td',text)
        if(text==='失败'||text==='退化')td.className='p2-attention'
      }
    }
    function tableHead(host){
      return table(host,['指标 / 单位','基线','候选','差值','门限','达标情况','表现变化','关联帧'])
    }
    function metric(body,key,m,label,extra,original=false){
      const row=create(body,'tr')
      row.dataset.metric=key
      const related=original&&analysis.eligible?analysis.paired.filter(p=>p?.key===key):[]
      const a=assess(m,related)
      const cell=source(row,label+(m.unit?' / '+m.unit:''),{指标:key,依据:m,关联对照:related})
      if(m.reason)create(cell,'p',m.reason)
      if(m.method)create(cell,'p',m.method)
      if(m.samples!=null)create(cell,'p','样本 '+m.samples)
      values(row,[fmt(a.baseline),fmt(m.value),fmt(a.delta),a.threshold,a.pass,a.change])
      const frame=create(row,'td')
      if(extra)extra(frame)
      else if(valid(m.ms))jump(frame,'定位',m.ms)
      else create(frame,'small','无关联帧')
      if(Array.isArray(m.frames))for(const t of m.frames)if(t!==m.ms&&valid(t))jump(cell,'事件',t)
    }
    function six(){
      const groups=new Map()
      for(const [key,m] of Object.entries(item.metrics||{})){
        const label=m.reference?'服务分段诊断 · 独立口径':m.dimension||'维度缺证'
        if(!groups.has(label))groups.set(label,[])
        groups.get(label).push([key,m])
      }
      if(!groups.size)create(panel,'p','未提供正式指标，保留原判与实录入口。')
      for(const [label,metrics] of groups){
        create(panel,'h3',label+' · '+metrics.length)
        const body=tableHead(panel)
        for(const [key,m] of metrics)metric(body,key,m,metricName(key),null,true)
      }
      details(panel,'原始结果与安全依据',item)
    }
    function gapButton(host,o,id,whole){
      const b=jump(host,fmt(o.value,'m')+' ·',o.ms,{object_id:id,value:o.value})
      if(b){
        b.dataset.object=String(id)
        if(whole)b.dataset.wholeMin=String(id)
      }
    }
    function obstacles(host,part){
      if(!part.objects.length){create(host,'p','此区间未记录真值对象，净距无数据。');return}
      const body=table(host,['真值对象','有效区间','最小净距 · 关联帧','观测、响应与过车'])
      for(const obj of part.objects){
        const row=create(body,'tr')
        row.dataset.obstacle=String(obj.id)
        const label=obj.kind==='static'?'静态':M.val(obj.kind)
        source(row,label+' · '+obj.id,obj)
        const time=create(row,'td')
        create(time,'p',M.time(obj.first_ms)+' – '+M.time(obj.last_ms))
        create(time,'small',obj.samples+' 帧 · T100 单车身')
        gapButton(create(row,'td'),obj,obj.id)
        const cell=create(row,'td')
        for(const [name,title] of [['first_observation_ms','首次观测'],['first_response_ms','首次响应'],['rear_passed_ms','车尾通过']])
          if(valid(obj[name]))jump(cell,title,obj[name])
        if(obj.section){
          jump(cell,(sides[obj.section.side]||'侧别待核')+'进入断面',obj.section.first_ms)
          jump(cell,'末次断面',obj.section.last_ms)
        }
        if(!cell.childElementCount)create(cell,'small',part.returned_ms===undefined?'缺少逐对象过车依据':'见整场对象记录')
      }
    }
    function part(host,data,all){
      const body=tableHead(host)
      const events=item.evidence?.events||{}
      function measured(key,title,unit,obs,method,original=false,extra){
        const m=original?item.metrics[key]:{unit,method,...obs}
        metric(body,key,m,title,extra,original)
      }
      const result=create(body,'tr')
      const closure=data.returned_ms!=null
      const outcome=all?item.verdict:closure?'已回归':'未完成'
      source(result,all?'场景义务':'绕行区间',all?{原判:item.verdict,义务:item.obligations,安全:item.safety}:
        {驶出:data.first_ms,回归:data.returned_ms,说明:'区间闭合不替代场景义务。'})
      values(result,['—',outcome,'—',all?'全部义务':'—',all?analysis.verdict:closure?'待判定':'证据不足','证据不足'])
      const door=create(result,'td')
      if(all)jump(door,'原判',item.at_ms)
      else{
        jump(door,'驶出',data.first_ms)
        if(closure)jump(door,'回归',data.returned_ms)
      }
      const c=data.clearance
      measured('clearance',labels.clearance,'m',{...c,samples:data.observed_frames},
        '冻结车身外廓至同帧真值对象的最小间距，碰撞单列。',all,cell=>{
          if(c)for(const id of c.ids){
            create(cell,'small','对象 '+id)
            gapButton(cell,c,id,all)
          }else create(cell,'small','无有效净距')
        })
      if(all)metric(body,'collision',item.metrics.collision,labels.collision,null,true)
      const motion=all?data.events?.length===1?data.events[0]:null:data
      const target=motion?.returned_ms
      measured('arc','绕行实驶弧长','m',{value:motion?.distance,ms:target,
        verdict:all&&item.obligations.bypass===false?'不适用':null},
        motion?.reference!=null?'逐帧后轴位移之和。'+motion.basis+' '+fmt(motion.reference,'m'):'缺同范围的闭合绕行区间')
      for(const key of ['detour','switches']){
        const original=all||closure&&data.single===true
        measured(key,labels[key],key==='switches'?'次':'m',{value:motion?.[key],ms:target},
          key==='switches'?'只计 C1 接受的左右侧变更，排除试算与回正。':'实驶弧长减同段参考进度。',original)
      }
      measured('lat_acc',labels.lat_acc,'m/s²',{...data.lat_acc,samples:data.frames},
        '各帧实速与横摆角速度乘积的绝对值峰值。',all)
      const t=data.timing
      for(const stat of ['p95','p99','max'])measured('lp.'+stat,'LP 耗时 '+stats[stat],'ms',
        {...t[stat],samples:t.samples},'LP 调用计时 elapsed_us.lp 换算为毫秒。按有效回执升序最近秩取值，缺测与超时独列。')
      measured('lp.timeout','LP 超时','次',{value:!t.timeout.length&&(t.missing.length||!t.samples)?null:t.timeout.length,ms:t.timeout[0]},
        '仅计 LP 原始状态 PlanStatus::Timeout。缺测时仅列已确认次数。')
      create(host,'p','LP 计时 '+t.samples+' / '+data.frames+' 帧 · 已确认未调用 '+t.skipped.length+
        ' · 超时 '+t.timeout.length+' · 缺证 '+t.missing.length+(t.missing.length?'，分位数只含可核对样本。':''),
        t.missing.length||t.timeout.length?'p2-attention':'p2-help')
      const basis=details(host,'LP 计时与超时依据',t)
      for(const ms of t.timeout)jump(basis,'超时',ms)
      if(t.missing.length)jump(basis,'首次缺证',t.missing[0])
      if(all){
        for(const [key,label] of [['visible','首次可见'],['trigger','场景触发'],['response','决策响应'],['arrived','到达']])
          if(valid(events[key]))jump(host,label,events[key])
        const plan=item.obligations.events?.avoid_plan_ms
        if(valid(plan))jump(host,'首次绕行规划',plan)
      }
      if(data.missing_receipt_ms!=null)jump(host,'缺同源轨迹或 C1 回执',data.missing_receipt_ms)
      for(const change of data.changes||[]){
        const row=create(host,'div')
        jump(row,sides[change.previous]+' → '+sides[change.behavior],change.ms)
        create(row,'span',M.val(change.reason)+' · 位置 ('+fmt(change.x)+', '+fmt(change.y)+') m · 授权 '+change.grant+
          ' · C1 序号 '+change.sequence)
        details(row,'生效轨迹与回执关联',change)
      }
    }
    function render(data){
      const {whole,events}=data
      create(panel,'h3','整场汇总 · '+whole.frames+' 帧 · '+M.time(whole.first_ms)+' – '+M.time(whole.last_ms))
      create(panel,'p','仿真步长 50 ms · 车节 T100 单车身 · '+whole.objects.length+' 个真值对象 · '+data.status)
      if(whole.clearance){
        const bar=create(panel,'div',null,'p2-lp-min')
        create(bar,'strong','整场最小净距')
        for(const id of whole.clearance.ids){
          create(bar,'span','对象 '+id)
          const b=jump(bar,fmt(whole.clearance.value,'m')+' ·',whole.clearance.ms,
            {object_id:id,value:whole.clearance.value})
          b.dataset.nearest=String(id)
        }
      }
      const index=create(panel,'section',null,'p2-lp-events')
      for(const [i,event] of events.entries()){
        const row=create(index,'details')
        row.dataset.event=String(i+1)
        create(row,'summary','绕行 '+(i+1)+' · '+M.time(event.first_ms)+' – '+
          (event.returned_ms==null?'未完成':M.time(event.returned_ms))+' · '+event.objects.length+' 个真值对象')
        create(row,'p','按原评估实际驶出和回归帧统计。连续区域内逐个查看对象，未完成时仅列截至末帧的观测。','p2-help')
        jump(row,'回放本次过程',event.first_ms).dataset.eventStart=String(i+1)
        obstacles(row,event)
        part(row,{...event,single:events.length===1},false)
      }
      if(!events.length)create(index,'p','无可展开的实际绕行区间 · '+data.status)
      const list=create(index,'details')
      list.dataset.obstacles='all'
      create(list,'summary','整场逐对象记录 · '+whole.objects.length)
      obstacles(list,whole)
      part(panel,{...whole,events},true)
      details(panel,'来源、外廓与逐项复算记录',data)
      message.textContent='已核对 '+data.proof.campaign+' · '+data.run_id
    }
    async function select(key){
      const seq=++selection
      page=key
      main.scrollTop=0;panel.replaceChildren()
      for(const tab of tabs)tab.setAttribute('aria-pressed',String(tab.dataset.page===key))
      create(panel,'p',analysis.eligible?'显示已关联、同单位且可核对的原始比较结果。':
        '整场与同窗分开核对。缺少同条件整场配对，基线、差值与表现变化证据不足。','p2-help')
      message.textContent=run.run_id
      if(key==='six'){six();return}
      if(!canAudit){
        create(panel,'p',item.scope_issue||item.condition_issue||item.receipt_issue||
          '缺少正式批次的完整原评估，无法核对局部规划区间。','p2-attention')
        return
      }
      message.textContent='正在核对原始帧、车身与世界对象…'
      try{
        query??=request('/api/p2/lp-report?run_id='+encodeURIComponent(run.run_id))
        const data=await query
        if(!root.open||page!==key||seq!==selection)return
        verify(data,item,run,meta)
        render(data)
      }catch(e){
        query=null
        if(!root.open||page!==key||seq!==selection)return
        panel.replaceChildren()
        create(panel,'p','局部规划证据不足 · '+e.message,'p2-attention')
        message.textContent='保留原判与原始录制'
      }
    }
    jump(box.footer,'原判帧',item.at_ms)
    button(box.footer,'返回',()=>root.close())
    select(initial)
    return box
  }
  return {show,verify,assess}
})()
