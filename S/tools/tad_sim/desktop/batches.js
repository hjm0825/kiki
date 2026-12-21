// 批量入口只读取批次账本，单条与双窗共用项目录制播放器。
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
      '完成 '+p.completed+'/'+p.planned+' · 通过 '+p.passed+' · 失败 '+p.failed+' · 剩余 '+p.remaining+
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
    for(const [i,v] of x.sides.entries()){
      s.append(node('p',(i?'候选':'基线')+' · '+Object.values(v.versions).join(' / ')+'　通过 '+v.passed+'/'+v.planned+
        ' ('+v.rate.toFixed(2)+'%)　已执行 '+v.executed+'　有效 '+v.valid+'　触发 '+v.triggered))
    }
    if(x.pairs)s.append(node('p','计划配对 '+x.pairs+' · 可比 '+x.comparable+' · 通过率差 '+x.points.toFixed(2)+' 个百分点 · '+
      Object.entries(x.excluded).map(([k,v])=>k+' '+v).join(' / ')))
    for(const [name,v] of Object.entries(x.changes||{})){
      s.append(node('span',name+' · 分母 '+v.denominator+'　改善 '+(v.改善||0)+' / 持平 '+(v.持平||0)+' / 退化 '+(v.退化||0)+'　'))
    }
    s.append(details('结果分布、未执行原因与触发模式',{各版本:x.sides,触发模式:x.modes}))
    return s
  }
  function jump(host,label,id,ms=0,other=''){
    if(!id)return
    const b=node('button',label)
    b.onclick=run(async()=>{await openHistory(id,ms||0,other);dialog.close()})
    host.append(b)
  }
  function render(){
    if(!report)return
    const view=get('results'), filter=get('filter').value,type=get('type').value
    view.replaceChildren()
    if(type!=='九类专项'&&type!=='基线总览'){
      view.append(node('pre',JSON.stringify(report[type],null,2)))
      return
    }
    if(type==='基线总览')view.append(stats(report[type]))
    for(const [name,section] of Object.entries(report['九类专项'])){
      const groups=section.groups.filter(g=>!filter||g.tags.includes(filter))
      if(!groups.length)continue
      const panel=details(name+' · '+groups.length+' 组')
      panel.append(stats(section))
      for(const g of groups){
        const row=details(g.condition.name+'　'+g.tags.join(' · '))
        row.addEventListener('toggle',()=>{
          if(!row.open||row.dataset.loaded)return
          row.dataset.loaded='1'
          row.append(details('条件、版本与种子',g.condition))
          for(const r of g.slots){
            const v=r.result||{}
            const line=node('div',(r.side?'候选':'基线')+' '+({original:'原始',diagnostic:'诊断',retest:'复测'})[r.kind]+' #'+r.rep+
              '　平台 '+(v.platform||'—')+' · 算法 '+(v.algorithm||'未执行')+'　'+(v.reason||'')+' '+(v.basis||'')+
              (v.ms!=null?' · '+v.ms+' ms':''))
            jump(line,'回放',v.run_id,v.ms)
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
    const data=await call('report',{batch})
    if(get('batch').value!==batch)return
    report=data
    set('type',Object.keys(report).map(x=>[x,x]))
    const dual=report['基线总览'].sides.length===2
    set('filter',[['全部场景',''],...['失败',...(dual?['退化','新增通过']:[]),'不一致','不支持或证据不足'].map(x=>[x,x])])
    await progress();render()
  })
  get('filter').onchange=get('type').onchange=render
  await reload()
  document.body.append(dialog);dialog.showModal()
  const timer=setInterval(()=>progress().catch(e=>tell(e.message)),1500)
  dialog.onclose=()=>{clearInterval(timer);dialog.remove()}
}
