// 批量入口只读取批次账本，单条与双窗共用项目录制播放器。
// 仅保存同一只读副本最近一次核对过的六份报告，不保留对话框、播放状态或帧。
const t100ReviewCache=new WeakMap()
window.t100Batches=async function(request,token,openHistory){
  const call=(action,data={})=>request('/api/v2/batches',{action,...data})
  const node=(tag,text='')=>Object.assign(document.createElement(tag),{textContent:text})
  const dialog=node('dialog')
  dialog.id='t100-batch'
  dialog.innerHTML=`
    <header><strong>批量测试与报告</strong><span>独立初始化 · 锁定录制与人工调参</span><button id="bc-close">关闭</button></header>
    <div class="bc-row"><label>配置 <select id="bc-saved"></select></label>
    <input id="bc-name" aria-label="批次名称" placeholder="批次名称">
    <select id="bc-by" aria-label="范围"><option value="id">手选场景</option><option value="zone">测试区</option><option value="category">分类</option></select>
    <label>重复 <input id="bc-times" type="number" min="1" value="3"></label>
    <label><input id="bc-dual" type="checkbox"> 双版本</label></div>
    <div id="bc-choice"></div>
    <div class="bc-row"><span>基线</span><select id="bc-p"></select><select id="bc-c"></select>
    <span id="bc-other">候选 <select id="bc-p2"></select> <select id="bc-c2"></select></span>
    <button id="bc-preview">预览</button><button id="bc-save">保存配置</button><output id="bc-count"></output></div>
    <div class="bc-row"><label>每批 <input type="number" min="1" id="bc-limit" value="1"> 次</label>
    <label>预留 <input type="number" min="1" id="bc-reserve"> MiB</label>
    <label>单次估算 <input type="number" min="1" id="bc-estimate"> MiB</label>
    <button id="bc-start">开始新批次</button></div>
    <div class="bc-row"><select id="bc-batch" aria-label="查看批次"></select><button id="bc-resume">续跑</button>
    <button id="bc-load">查看报告</button><button id="bc-export">导出六份报告</button></div>
    <div id="bc-progress"></div><output id="bc-message" role="status"></output>
    <div class="bc-row"><select id="bc-type"></select><select id="bc-filter"></select></div><section id="bc-results"></section>`
  const get=id=>dialog.querySelector('#bc-'+id)
  const tell=text=>get('message').textContent=text
  const run=fn=>async e=>{
    const button=e.currentTarget
    button.disabled=true
    try{tell('');await fn()}catch(err){tell(err.message)}finally{button.disabled=false}
  }
  const set=(key,items)=>get(key).replaceChildren(...items.map(([label,id])=>new Option(label,id)))
  let list, report
  function choices(values=[]){
    const field=get('by').value,seen=new Set()
    get('choice').replaceChildren()
    for(const row of list.scenes){
      const v=row[field]
      if(seen.has(v))continue
      seen.add(v)
      const label=node('label'), box=node('input')
      box.type='checkbox';box.checked=values.includes(v);box.key=v
      label.append(box,field==='id'?row.name+' · '+v:v)
      get('choice').append(label)
    }
  }
  function edit(){
    const opts=list.configs.find(x=>x.key===get('saved').value)?.options
    get('name').value=opts?.name||''
    get('by').value=opts?.by||'id'
    get('times').value=opts?.repeats||3
    get('dual').checked=opts?.versions.length===2
    get('dual').onchange()
    for(const [key,role] of [['p','planning'],['c','control']]){
      for(const suffix of ['','2']){
        const items=list.versions.filter(v=>v.role===role&&v.version).map(v=>[v.version,v.version])
        const v=opts?.versions[suffix?1:0]?.[role]
        if(v&&!items.some(x=>x[1]===v))items.push([v+' · 缺包',v])
        set(key+suffix,items)
        if(v)get(key+suffix).value=v
      }
    }
    choices(opts?.selected)
  }
  async function reload(config='',batch=''){
    list=await call('list')
    if(list.readonly){
      dialog.querySelector('header strong').textContent='正式基线报告'
      dialog.querySelector('header span').textContent='已锁定的批次快照 · 只读回放'
      for(const id of ['saved','p','limit'])get(id).closest('.bc-row').style.display='none'
      get('choice').style.display='none'
      get('resume').hidden=true
      batch=list.batches[0]?.batch||''
    }
    set('saved',[['新建配置',''],...list.configs.map(x=>[x.options.name+' · '+x.key.slice(0,6),x.key])])
    set('batch',[['选择批次',''],...list.batches.map(x=>[x.name+' · '+x.stage+' · '+x.batch.slice(0,8),x.batch])])
    get('saved').value=config;get('batch').value=batch
    edit()
    get('progress').textContent='可用空间 '+(list.free/2**30).toFixed(1)+' GiB'
  }
  function options(){
    const versions=['',...(get('dual').checked?['2']:[])].map(k=>({planning:get('p'+k).value,control:get('c'+k).value}))
    return {name:get('name').value,by:get('by').value,repeats:+get('times').value,versions,
      selected:Array.from(get('choice').querySelectorAll(':checked'),box=>box.key)}
  }
  async function save(op){
    const r=await call(op,{options:options()})
    if(r.config)await reload(r.config,get('batch').value)
    get('count').textContent='计划 '+r.planned+' 次'+(r.pairs?' · '+r.pairs+' 对':'')
    return r.config
  }
  async function progress(){
    const batch=get('batch').value
    if(!batch)return
    const p=await call('progress',{batch})
    if(get('batch').value===batch)get('progress').textContent=
      (list.readonly?'已登记 ':'完成 ')+p.completed+'/'+p.planned+' · 通过 '+p.passed+' · 失败 '+p.failed+' · 剩余 '+p.remaining+
      ' · 追加 '+p.extra+' · 可用 '+(p.free/2**30).toFixed(1)+' GiB '+(p.current?' · '+p.current.scene+' 第 '+p.current.rep+' 次':'')+p.warning
  }
  async function dispatch(fresh){
    const args={request_id:token(),limit:+get('limit').value,reserve:get('reserve').value*2**20,estimate:get('estimate').value*2**20}
    if(!args.limit||!args.reserve||!args.estimate)throw Error('请填写批次大小、预留量和估算容量')
    const batch=fresh?token():get('batch').value
    if(!batch)throw Error('请先选择批次')
    const config=fresh?await save('save'):get('saved').value
    await call(fresh?'start':'resume',{...args,batch,config})
    if(fresh)await reload(config,batch)
    clearReport();await progress()
  }
  function details(label,content){
    const d=node('details')
    d.append(node('summary',label))
    if(content)d.append(node('pre',JSON.stringify(content,null,2)))
    return d
  }
  function stats(x){
    const s=node('div')
    if(x.coverage){
      const c=x.coverage,o=c.original
      if(x.representative){
        const r=x.representative,v=r.selected
        s.append(node('strong',r.version+' 代表性基线 · 新增实跑 '+v.executed+'/'+v.planned+'　有效 '+v.valid+
          '　已触发 '+v.triggered+'　通过 '+v.passed))
        const a=r.access?.positions
        const pending=a?'实际待跑 '+(a['已绑定待跑'].length+a['专项重开待绑定'].length+a['待原生预检'].length)+
          '　待接入 '+a['待接入'].length:'首段待跑 '+r.pending_first.length+'　后续段待跑 '+r.pending_later.length
        s.append(node('p',pending+
          '　待复核 '+r.needs_review.length+'　延期 '+r.deferred+'（不计作失败或通过）'))
        if(a){
          s.append(node('p',Object.entries(a).map(([name,slots])=>name+' '+slots.length).join('　')))
          if(a['待接入'].length)s.append(details('待接入位置与缺少的依据',r.access.reasons))
        }
        if(r.investigations?.length){
          const tracking=details('未触发和缺证追查 · '+r.investigations.length+' 组')
          const bySlot=new Map(Object.entries(report['基线版本'].recordings||{}).map(([id,x])=>[x.slot,[id,x]]))
          const stops=new Map(Object.values(report['基线版本'].interruptions||{}).map(x=>[x.slot,x]))
          for(const item of r.investigations){
            const rec=details(item.category+' · 原始位置 '+item.original.join('、')+' · '+item.state)
            rec.append(node('p','条件 · '+item.trigger),node('p','所需证据 · '+item.evidence))
            for(const [kind,slots] of [['原始',item.original],['诊断',item.diagnostics],['补测',item.retests]]){
              for(const slot of slots){
                const pair=bySlot.get(slot)
                if(pair)jump(rec,kind+' '+slot,pair[0],pair[1].decision_ms)
                else if(stops.has(slot))rec.append(node('span',kind+' '+slot+' 执行中断 · 无完整回放'))
                else rec.append(node('span',kind+' '+slot+' 待核对'))
              }
            }
            tracking.append(rec)
          }
          s.append(tracking)
        }
        if(r.static_receipts?.length){
          const box=details('静障逐目标回读 · 新增原始位置')
          box.append(node('p','按场景判触发。下表分别列出传感器可见和 P1 消息转发时刻，决策是否采用需另查。'))
          box.append(node('p','首次停稳为绝对速度 ≤ 0.05 m/s 连续满 1 s 的确认时刻。末段低速起点为持续至录制末帧的低速区间起点，晚于首次停稳表示其后曾再次超过门限。'))
          const table=node('table'), header=node('tr')
          for(const title of ['位置','触发','目标编号','首次可见','P1 转发','首次停稳','末段低速起点','净距下界'])header.append(node('th',title))
          table.append(header)
          for(const v of r.static_receipts){
            const row=node('tr')
            row.append(node('td',String(v.slot)),node('td',v.triggered===true?'是':v.triggered===false?'否':'未知'),
              node('td',v.target))
            for(const [ms,label] of [[v.visible_ms,''],[v.forwarded_ms,''],
              [v.first_stop_ms,''],[v.final_low_since_ms,''],
              [v.clearance_lower_m?.ms,v.clearance_lower_m?.value?.toFixed(3)+' m · ']]){
              const cell=node('td',ms==null?'未见记录':'')
              if(ms!=null)jump(cell,label+ms+' ms',v.token,ms)
              row.append(cell)
            }
            table.append(row)
          }
          box.append(table)
          s.append(box)
        }
        s.append(details('历史位置、选样与延期优先级',r))
      }else if(x.collection)s.append(node('strong',x.collection+' · 原始、诊断、复测合计待登记 '+x.unresolved_positions+' 次'))
      s.append(node('p','原始已登记 '+o.recorded+'/'+o.planned+'　有据未执行 '+o.unexecuted+
        '　诊断已执行 '+c.diagnostic.executed+'/'+c.diagnostic.planned+
        '　补测已执行 '+c.retest.executed+'/'+c.retest.planned))
      const modes=details('按触发模式核对原始位置')
      for(const [key,row] of Object.entries(c.trigger_modes)){
        modes.append(node('p',key+' · 计划 '+row.planned+'　已执行 '+row.executed+
          '　有效 '+row.valid+'　触发 '+row.triggered+'　通过 '+row.passed))
      }
      s.append(modes,details('原始、诊断与补测明细',c))
    }
    for(const [i,v] of x.sides.entries()){
      s.append(node('p',(i?'候选':'基线')+' · '+Object.values(v.versions).join(' / ')+'　通过 '+v.passed+'/'+v.planned+
        ' ('+v.rate.toFixed(2)+'%)　已执行 '+v.executed+'　有效 '+v.valid+'　触发 '+v.triggered))
    }
    if(x.pairs)s.append(node('p','计划配对 '+x.pairs+' · 可比 '+x.comparable+' · 通过率差 '+x.points.toFixed(2)+' 个百分点 · '+
      Object.entries(x.excluded).map(([k,v])=>k+' '+v).join(' / ')))
    for(const [name,v] of Object.entries(x.changes||{})){
      s.append(node('span',name+' · 分母 '+v.denominator+'　改善 '+(v.改善||0)+' / 持平 '+(v.持平||0)+' / 退化 '+(v.退化||0)+'　'))
    }
    s.append(details('结果分布、未执行原因与触发条件',{各版本:x.sides,触发条件:x.modes}))
    return s
  }
  function interruption(host,v){
    const item=report['基线版本']?.interruptions?.[v.run_id]
    if(!item)return false
    const p=node('p','锁定中断前缀 · '+item.frames+' 帧 · '+item.first_ms+'–'+item.last_ms+
      ' ms · 缺失 '+item.missing_ms+' ms 末帧 · 无完整回放')
    p.dataset.interruption=v.run_id
    host.append(p,details('中断原件与核验依据',item))
    return true
  }
  function jump(host,label,id,ms=0,other=''){
    if(!id||report['基线版本']?.interruptions?.[id])return
    const b=node('button',label)
    b.dataset.run=id
    b.dataset.at=String(ms||0)
    b.onclick=run(async()=>{await openHistory(id,ms||0,other);dialog.close()})
    host.append(b)
  }
  const trialKind={original:'原始',diagnostic:'诊断',retest:'补测'}
  const eventName={
    dispatch:'任务派发',trigger:'触发',event_forwarded:'事件目标转发',event_braking:'事件后制动',started:'起步',
    accepted:'接受控制',moving:'开始运动',braking:'运动后制动',visible:'首次可见',forwarded:'首次转发',
    planner_stop:'规划停车',stopped:'首次停稳',deceleration:'减速',returned:'回归',last:'末帧',arrived:'到达',
    collision:'碰撞',final_low_since:'末段低速起点',both_in:'同时进入',s03_clear:'通道清空',crossed:'越过断面',
    observed_objects:'感知交付',target_stop:'目标停车',resume:'恢复运动','ld.stop':'局部决策停车',
    area:'进入月台区',parallel:'平行段',closest:'最近距离',platform_contact:'月台接触',over_limit:'超过限速',
    measured_stopped:'车体停稳',distance_missing:'距离中断',person:'行人出现',occupied:'占用',
    pedestrian_crossing:'行人横穿',renamed:'观测编号变化',active:'规则生效',side_contact:'侧方接触',
    wait_source:'等待源时刻',wait_callback:'等待消息',remove:'清障',empty_after_remove:'清障后空观测',
    resumed_after_remove:'清障后起步',fault:'异常开始',fault_brake:'异常后制动',interrupt:'中断',
    input_restored:'输入恢复',fresh_plan:'新轨迹',moving_after_input:'输入恢复后运动',
    emergency_pressed:'模拟急停',emergency_braking:'按下后制动',emergency_stopped:'急停后停稳',
    ordinary_continue:'普通继续申请','link.cut':'执行接收中断','link.timeout':'执行超时',
    'link.emergency':'叠加急停','locate.enter':'进入切换区','locate.input':'定位候选输入',
    'plan.pause':'导航暂停请求','plan.continue':'继续请求','plan.held':'旧轨迹控制帧'
  }
  function moments(host,v){
    if(!v.run_id||!v.review?.frames)return
    const points={...v.review.frames}
    if(v.review.final_low_since!=null)points.final_low_since=v.review.final_low_since
    const times=new Map()
    for(const [key,ms] of Object.entries(points)){
      if(!Number.isFinite(ms)||ms<0)continue
      if(!times.has(ms))times.set(ms,[])
      times.get(ms).push(eventName[key]||key)
    }
    if(!times.size)return
    const status=v.triggered===true?'已触发':v.triggered===false?'未触发':'触发待核'
    const card=details('实录关键帧 · '+status+' · '+times.size+' 个时刻')
    card.dataset.moments=v.run_id
    card.ontoggle=()=>{
      if(!card.open||card.dataset.loaded)return
      card.dataset.loaded='1'
      if(v.review.issues?.length)card.append(node('p',v.review.issues.join('。')))
      for(const [ms,labels] of [...times].sort(([a],[b])=>a-b)){
        const item=node('div')
        jump(item,(ms/1000).toFixed(2)+' s',v.run_id,ms)
        item.append(node('span','  '+labels.join(' · ')))
        card.append(item)
      }
    }
    host.append(card)
  }
  const position=r=>trialKind[r.kind]+' #'+r.rep+(r.retest_of?' · 来源位置 '+r.retest_of:'')
  const metricName={cpu_pct:'规划 SDK 进程 CPU 峰值',jerk:'加加速度',accel:'加速度',lat_acc:'横向加速度',
    'planning.p95':'规划耗时 P95','planning.p99':'规划耗时 P99','planning.max':'规划最大耗时',
    'control.p95':'控制耗时 P95','control.p99':'控制耗时 P99','control.max':'控制最大耗时',
    clearance:'最小净距',collision:'碰撞',boundary:'越界',duration:'总耗时',arrival_error:'到达误差',
    completion:'完成率',recovery:'恢复成功率',invalid_stop:'无效停车',wait:'等待时间',response:'响应时间',
    wrong_restart:'错误恢复',unauthorized:'违规通行',mean_speed:'平均速度',rss_mib:'常驻内存'}
  function failedMetrics(host,r){
    const v=r.result
    const version=report['基线版本']
    const entry=version.recordings?.[v.run_id]
    if(!entry?.failed_metrics?.length)return
    const table=node('table')
    table.className='bc-metrics'
    const head=node('tr')
    for(const label of ['超限项','实测','门限','回放'])head.append(node('th',label))
    table.append(head)
    for(const k of entry.failed_metrics){
      const m=v.metrics[k], rule=version.rules.metrics[k]
      const row=node('tr'), actual=node('td',Number(m.value.toPrecision(6))+' '+m.unit)
      actual.title=String(m.value)+' '+m.unit+' · '+m.method
      const frame=node('td',m.ms==null?'无定位帧':'')
      if(m.ms!=null)jump(frame,m.ms+' ms',v.run_id,m.ms)
      row.append(node('td',metricName[k]||k),actual,node('td',(rule.direction==='lower'?'≤ ':'≥ ')+rule.limit+' '+rule.unit),frame)
      table.append(row)
    }
    host.append(table)
  }
  function stability(view,groups){
    const unstable=groups.filter(g=>g.tags.includes('不一致'))
    const changed=groups.filter(g=>g.tags.includes('单项差异'))
    view.append(node('p','原始结果不一致 '+unstable.length+' 组 · 单项差异 '+changed.length+' 组 · 另列补测和诊断'))
    for(const g of groups){
      const labels=g.tags.filter(x=>x==='不一致'||x==='单项差异')
      const block=details(g.condition.name+' · '+(labels.join(' · ')||'补测记录'))
      if(g.metric_differences){
        const table=node('table'),header=node('tr')
        const runs=g.slots.filter(s=>s.kind==='original').sort((a,b)=>a.rep-b.rep)
        header.append(node('th','指标'),...runs.map(s=>node('th','位置 '+s.slot)))
        table.append(header)
        for(const [key,verdicts] of Object.entries(g.metric_differences)){
          const row=node('tr')
          row.append(node('td',metricName[key]||key))
          runs.forEach(({result:v},i)=>{
            const m=v.metrics?.[key],cell=node('td',verdicts[i])
            if(m?.ms!=null)jump(cell,m.ms+' ms',v.run_id,m.ms)
            row.append(cell)
          })
          table.append(row)
        }
        block.append(table)
      }
      const summary=node('p')
      for(const [kind,label] of Object.entries(trialKind)){
        const rows=g.slots.filter(r=>r.kind===kind)
        if(rows.length)summary.append(node('span',label+' '+rows.filter(r=>r.result).length+'/'+rows.length+'　'))
      }
      block.append(summary)
      for(const r of g.slots){
        const v=r.result||{}, record=node('article')
        record.append(node('strong','位置 '+r.slot+' · '+position(r)+' · 平台 '+(v.platform||'待执行')+
          ' · 算法 '+(v.algorithm||'待执行')))
        if(v.reason)record.append(node('p',brief(v.reason)))
        if(v.run_id&&!interruption(record,v))jump(record,v.ms==null?'查看录制':'查看 '+v.ms+' ms',v.run_id,v.ms)
        if(r.result)failedMetrics(record,r)
        block.append(record)
      }
      view.append(block)
    }
  }
  function versions(view,v){
    const frozen=v.frozen
    view.append(node('strong',Object.values(v.options.versions[0]).join(' / ')+' · '+frozen.simulation.simulator),
      node('p','步长 '+frozen.step_ms+' ms　交通种子 '+frozen.traffic_seed+'　感知种子 '+frozen.sensor_seed+
        '　锁定录制 '+Object.keys(v.recordings).length+' 次'),
      details('计划、场景与规则版本',{计划:v.config,来源:v.source,审批:v.approval,规则:v.rules}),
      details('原始参数与运行环境',frozen))
    const index=details('实际运行与历史场景绑定')
    for(const [id,r] of Object.entries(v.recordings).sort((a,b)=>a[1].slot-b[1].slot)){
      const row=node('article')
      row.append(node('strong','位置 '+r.slot+' · '+position(r)+' · '+r.name),
        node('p',r.frame_count+' 帧 · '+r.mode+' · '+id))
      jump(row,'查看录制',id,r.decision_ms??0)
      row.append(details('地图、场景与实录索引',r))
      index.append(row)
    }
    for(const [id,r] of Object.entries(v.interruptions||{})){
      const row=node('article')
      const stop=report['失败用例'].find(s=>s.slot===r.slot&&s.result.run_id===id&&s.kind===r.kind)
      if(!stop)throw Error('中断原件与失败记录不符')
      row.append(node('strong','位置 '+r.slot+' · '+position(stop)+' · 执行中断 · '+id))
      interruption(row,{run_id:id})
      index.append(row)
    }
    view.append(index)
    for(const [name,items] of [['条件与参数',v.conditions],['全部尝试及中断',v.attempts]]){
      const section=details(name)
      section.ontoggle=()=>{
        if(!section.open||section.dataset.loaded)return
        section.dataset.loaded='1'
        for(const [key,value] of Object.entries(items)){
          const obj=details(value.name||(value.id?'位置 '+value.slot+' · '+value.id:key))
          obj.ontoggle=()=>{
            if(obj.open&&!obj.querySelector('pre'))obj.append(node('pre',JSON.stringify(value,null,2)))
          }
          section.append(obj)
        }
      }
      view.append(section)
    }
  }
  function brief(reason){
    const lines=reason.trim().split('\n')
    return lines.length>1?lines.at(-1).replace(/^ValueError: /,''):reason
  }
  function incidents(view,type){
    const rows=report[type]
    if(!rows.length)view.append(node('p','暂无记录'))
    for(const r of rows){
      const v=r.result, time=v.ms!=null?' · '+v.ms+' ms':''
      const host=node('article')
      host.dataset.slot=r.slot
      host.append(node('strong',r.data.category+' · 位置 '+r.slot+' · '+position(r)+' · '+v.algorithm+time))
      const reason=v.reason||v.basis||'缺少原因'
      host.append(node('p',brief(reason)))
      if(r.verification){
        if(v.component)host.append(node('small','归属 · '+v.component))
        host.append(node('p',r.verification.target+' · '+r.verification.requirement))
      }
      if(v.run_id){
        if(!interruption(host,v))jump(host,v.ms!=null?'回放判定帧':'查看原始录制',v.run_id,v.ms)
        if(v.algorithm==='失败')failedMetrics(host,r)
        const markers={visible:'首次可见',forwarded:'已转发',deceleration:'减速',planner_stop:'规划停车',stopped:'停稳',returned:'回归'}
        for(const [key,label] of Object.entries(markers)){
          const at=v.review?.frames?.[key]
          if(at!=null)jump(host,label+' · '+at+' ms',v.run_id,at)
        }
        moments(host,v)
      }else host.append(node('small','未执行 · 无录制'))
      const detail=details('条件、原始证据与指标')
      detail.ontoggle=()=>{
        if(!detail.open||detail.dataset.loaded)return
        detail.dataset.loaded='1'
        detail.append(node('pre',JSON.stringify(r,null,2)))
        for(const [key,m] of Object.entries(v.metrics||{})){
          if(m.ms!=null)jump(detail,key+' · '+m.ms+' ms',v.run_id,m.ms)
        }
      }
      host.append(detail)
      view.append(host)
    }
  }
  function render(){
    if(!report)return
    const view=get('results'), filter=get('filter').value,type=get('type').value
    view.replaceChildren()
    get('filter').hidden=type!=='九类专项'&&type!=='基线总览'
    if(type==='失败用例'||type==='能力缺口')return incidents(view,type)
    if(report['基线版本'].recordings){
      if(type==='稳定性')return stability(view,report[type])
      if(type==='基线版本')return versions(view,report[type])
    }
    if(type!=='九类专项'&&type!=='基线总览'){
      view.append(node('pre',JSON.stringify(report[type],null,2)))
      return
    }
    if(type==='基线总览')view.append(stats(report[type]))
    for(const [name,section] of Object.entries(report['九类专项'])){
      const groups=section.groups.filter(g=>!filter||g.tags.includes(filter))
      if(!groups.length)continue
      const panel=details(name+' · '+groups.length+' 组')
      panel.dataset.section=name
      panel.append(stats(section))
      for(const g of groups){
        const row=details(g.condition.name+'　'+g.tags.join(' · '))
        row.dataset.positions=g.slots.map(r=>r.slot).join(' ')
        row.addEventListener('toggle',()=>{
          if(!row.open||row.dataset.loaded)return
          row.dataset.loaded='1'
          row.append(details('条件、版本与种子',g.condition))
          for(const r of g.slots){
            const v=r.result||{}
            const line=node('div',(r.side?'候选':'基线')+' · 位置 '+r.slot+' · '+position(r)+
              '　平台 '+(v.platform||'—')+' · 算法 '+(v.algorithm||'未执行')+'　'+(v.reason||'')+' '+(v.basis||'')+
              (v.ms!=null?' · '+v.ms+' ms':''))
            line.dataset.slot=String(r.slot)
            if(!interruption(line,v))jump(line,'回放',v.run_id,v.ms)
            moments(line,v)
            if(v.algorithm==='失败')failedMetrics(line,r)
            line.append(details('六维指标和依据',v))
            for(const [key,m] of Object.entries(v.metrics||{})){
              if(m.ms!=null)jump(line,key+' · '+m.ms+' ms',v.run_id,m.ms)
            }
            row.append(line)
          }
          for(const p of g.pairs){
            const line=details('配对 #'+p.rep+' · '+(p.reason||'可比'),p.changes)
            if(!p.reason)jump(line,'双窗回放',p.base,0,p.candidate)
            row.append(line)
          }
        })
        panel.append(row)
      }
      view.append(panel)
    }
    if(!view.querySelector(':scope > details'))view.append(node('p','无匹配场景'))
  }
  function clearReport(){report=null;get('results').replaceChildren();set('type',[]);set('filter',[])}
  get('by').onchange=()=>choices()
  get('dual').onchange=()=>get('other').hidden=!get('dual').checked
  get('saved').onchange=edit
  get('batch').onchange=()=>{clearReport();progress().catch(e=>tell(e.message))}
  get('close').onclick=()=>dialog.close()
  get('save').onclick=run(()=>save('save'));get('preview').onclick=run(()=>save('preview'))
  get('start').onclick=run(()=>dispatch(true));get('resume').onclick=run(()=>dispatch(false))
  get('export').onclick=run(async()=>tell('已导出六份报告 · '+(await call('export',{batch:get('batch').value})).directory))
  get('load').onclick=run(async()=>{
    const batch=get('batch').value
    const key=list.readonly&&list.review
    const cache=key&&t100ReviewCache.get(request)
    const same=cache&&cache.key===key&&cache.batch===batch
    const data=await call('report',same?{batch,if_review:key}:{batch})
    if(get('batch').value!==batch)return
    if(data.unchanged&&(!same||data.unchanged!==key))throw Error('点验凭证与本机报告不符')
    report=data.unchanged?cache.report:data
    set('type',Object.keys(report).map(x=>[x,x]))
    const dual=report['基线总览'].sides.length===2
    set('filter',[['全部场景',''],...['失败',...(dual?['退化','新增通过']:[]),'不一致',
      ...(report['基线总览'].representative?['单项差异']:[]),'不支持或证据不足'].map(x=>[x,x])])
    await progress();render()
    if(key){
      t100ReviewCache.set(request,{key,batch,report})
      dialog.dataset.review=key
      dialog.dataset.reused=String(!!data.unchanged)
    }
  })
  get('filter').onchange=get('type').onchange=render
  await reload()
  document.body.append(dialog);dialog.showModal()
  if(list.readonly)get('load').click()
  const timer=list.readonly?null:setInterval(()=>progress().catch(e=>tell(e.message)),1500)
  dialog.onclose=()=>{clearInterval(timer);dialog.remove()}
}
