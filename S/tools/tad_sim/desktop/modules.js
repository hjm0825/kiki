// The native editor owns the vehicle, scenario and Save / Restore buttons.
window.t100Modules = (() => {
  'use strict'
  const roles={planning:'规划',control:'控制'}
  const modes={ideal:'理想感知',simulated:'模拟感知',truth:'全局真值 · 调试',real:'真实感知 · 未接入'}
  const field=(tag,text,cls)=>{
    const item=document.createElement(tag)
    if(text!==undefined)item.textContent=text
    if(cls)item.className=cls
    return item
  }
  const row=(...items)=>{
    const line=field('div','','module-row')
    line.append(...items)
    return line
  }
  const button=(text,run,id)=>{
    const el=field('button',text)
    if(id)el.id=id
    el.type='button'
    el.onclick=run
    return el
  }
  const select=(title,list,value)=>{
    const el=field('select')
    el.setAttribute('aria-label',title)
    for(const item of list)el.add(new Option(item,item))
    el.value=value
    return el
  }
  const pretty=v=>typeof v==='string'?v:JSON.stringify(v)
  function popup(title){
    const dialog=field('dialog','','t100-parameters')
    const heading=field('h3',title)
    const status=field('output','','module-feedback')
    status.setAttribute('role','alert')
    const close=()=>dialog.close()
    const body=field('section'),actions=row(status,button('取消',close,'t100-dismiss'))
    dialog.append(heading,body,actions)
    document.body.append(dialog)
    dialog.onclose=()=>dialog.remove()
    dialog.showModal()
    return {dialog,body,actions,close,status}
  }
  function observation(title,initial,submit){
    const {body,actions,status,close}=popup(title)
    const values=JSON.parse(JSON.stringify(initial))
    const mode=field('select')
    mode.id='sensor-mode'
    for(const [k,label] of Object.entries(modes)){
      const item=new Option(label,k)
      item.disabled=k==='real'
      mode.add(item)
    }
    mode.value=values.mode
    const opaque=field('input')
    opaque.type='checkbox';opaque.checked=values.occlusion
    body.append(row(field('b','模式'),mode,opaque,field('span','物理遮挡')),
      field('p','安装位置相对后轴，朝向逆时针为正。范围和方形盲区沿传感器轴线。全局真值忽略视野与遮挡。'))
    const inputs=[]
    function group(label,model,fields){
      body.append(field('strong',label))
      const grid=field('div','','sensor-fields')
      for(const [k,name] of Object.entries(fields)){
        const el=field('input'),label=field('label',name)
        el.type='number';el.step='any';el.value=model[k];el.id='sensor-'+k
        label.append(el);grid.append(label)
        inputs.push(()=>{if(!Number.isFinite(el.valueAsNumber))throw Error(name+' 需要数字')
          model[k]=el.valueAsNumber})
      }
      body.append(grid)
    }
    group('传感器',values,{x_m:'向前 m',y_m:'向左 m',yaw_deg:'朝向 °',hz:'更新频率 Hz',
      front_m:'前向 m',rear_m:'后向 m',left_m:'左侧 m',right_m:'右侧 m',fov_deg:'视场角 °',
      blind_m:'盲区半边长 m',ttl_ms:'有效期 ms'})
    group('后轴栅格 · 横向居中',values.grid,{resolution:'分辨率 m',width:'纵向格数',height:'横向格数',origin_x:'纵向起点 m'})
    group('模拟感知 · 其他模式忽略扰动',values,{seed:'随机种子',noise_m:'位置标准差 m',delay_ms:'延迟 ms',
      miss_rate:'逐目标漏检率 0–1',false_rate:'每帧误检率 0–1'})
    const accept=button('确定',async()=>{
      accept.disabled=true
      try{
        inputs.forEach(read=>read())
        values.mode=mode.value;values.occlusion=opaque.checked
        values.grid.origin_y=-values.grid.height*values.grid.resolution/2
        await submit(values);close()
      }catch(e){status.textContent=e.message}
      finally{accept.disabled=false}
    },'sensor-accept')
    actions.append(accept)
  }
  function weatherDialog(initial,submit){
    const {body,actions,status,close}=popup('场景天气 · 确定后请保存主车配置')
    const cfg=JSON.parse(JSON.stringify(initial))
    const flags=row()
    for(const [k,name] of Object.entries({visual:'视觉',perception:'感知',physics:'车辆物理',algorithm:'P1 输入'})){
      const label=field('label',name),el=field('input')
      el.type='checkbox';el.id='weather-'+k;el.checked=cfg.effects[k]
      el.onchange=()=>cfg.effects[k]=el.checked
      label.prepend(el);flags.append(label)
    }
    const override=field('input')
    override.type='checkbox';override.id='weather-override';override.checked=cfg.override_file
    override.onchange=()=>cfg.override_file=override.checked
    const choice=field('label','已有原生天气文件时，仅覆盖运行副本（保留原文件）')
    choice.prepend(override)
    body.append(flags,row(choice),field('p','各项独立。原生渲染无反馈，视觉仅供二维模拟预览。P1 输入会隔离默认天气。模型未经标定，附着系数为推算值。'))
    const inputs=[]
    function group(title,model,fields){
      const grid=field('div','','sensor-fields')
      for(const [key,name] of Object.entries(fields)){
        const label=field('label',name),el=field('input')
        el.type='number';el.step='any';el.id='weather-'+key;el.value=model[key]
        inputs.push(()=>{
          if(!Number.isFinite(el.valueAsNumber))throw Error(name+' 需要数字')
          model[key]=el.valueAsNumber
        })
        label.append(el);grid.append(label)
      }
      body.append(field('strong',title),grid)
    }
    group('原生初值 · 白昼',cfg.initial,{rain_mmh:'降雨 mm/h',visibility_m:'能见度 m',sun_lux:'光照 lx'})
    group('线性模型 v1 · 以下前四项为降雨达到参考值时的参数',cfg.model,
      {full_rain_mmh:'参考降雨 mm/h',range_ratio:'距离倍率',noise_m:'附加标准差 m',miss_rate:'附加漏检率',
        dry_mu:'无雨附着系数',wet_mu:'参考雨量附着系数'})
    const points=field('textarea')
    points.rows=4;points.id='weather-timeline';points.style.width='100%'
    points.value=cfg.timeline.map(({at_ms,values:v,duration_ms})=>[at_ms,v.rain_mmh,v.visibility_m,v.sun_lux,duration_ms||0].join(', ')).join('\n')
    body.append(field('strong','原生定时切换 · 每行依次填仿真毫秒、降雨、能见度、光照、渐变毫秒'),points,
      field('small','例如 4000, 30, 120, 5000, 10000。时间为 50 ms 的整数倍。原生生效以消息回读为准。'))
    actions.append(button('确定',async()=>{
      try{
        inputs.forEach(read=>read())
        cfg.timeline=points.value.split('\n').filter(s=>s.trim()).map(line=>{
          const cols=line.split(',').map(s=>s.trim())
          if(cols.length!==5||cols.some(s=>!s||!Number.isFinite(Number(s))))throw Error('每行需要五个数字，用英文逗号分隔')
          const [at_ms,rain_mmh,visibility_m,sun_lux,duration_ms]=cols.map(Number)
          return {at_ms,duration_ms,values:{rain_mmh,visibility_m,sun_lux}}
        })
        await submit(cfg);close()
      }catch(e){status.textContent=e.message}
    },'weather-accept'))
  }
  function info(title,content){
    const box=popup(title)
    box.body.append(field('pre',content))
    box.actions.lastChild.textContent='关闭'
  }
  function difference(a,b,diff){
    const parts=[]
    for(const [key,label] of Object.entries({added:'新增',removed:'删除',changed:'变化',incompatible:'不可继承'})){
      parts.push(label+'  '+diff[key].length)
      for(const name of diff[key])parts.push(name+'   '+(pretty(a.values[name])??'—')+' → '+(pretty(b.values[name])??'—'))
    }
    return parts.join('\n')+'\n插件   '+pretty(a.plugins)+' → '+pretty(b.plugins)
  }
  const limits=rule=>Object.entries(rule.limits).map(([key,v])=>({gt:'>',ge:'≥',lt:'<',le:'≤'})[key]+' '+v).join('，')||'按声明类型'
  function parameters(title,entry,defaults,initial,submit){
    const {body,actions,status,close}=popup(title)
    const values={...initial}
    const search=field('input'),only=field('input'),label=field('label')
    search.type='search'
    search.placeholder='中文名称或原始参数名'
    search.id='t100-search'
    only.type='checkbox'
    only.id='t100-changed'
    label.append(only,' 仅显示修改项')
    const clear=()=>{Object.assign(values,defaults);render()}
    const tools=row(search,label,button('恢复本模块默认',clear,'t100-reset-module'))
    const heading=field('div','','param-row')
    for(const text of ['参数','默认值','当前值','单位',''])heading.append(field('span',text))
    const list=field('section','','param-list'),detail=field('p','','param-detail')
    body.append(tools,heading,list,detail)
    const items=[]
    function render(){
      const query=search.value.toLowerCase().trim()
      status.textContent=''
      for(const item of items){
        const {key,line,input}=item,changed=pretty(values[key])!==pretty(defaults[key])
        if(input!==document.activeElement)input.value=pretty(values[key])
        line.classList.toggle('difference',changed)
        line.hidden=!!((only.checked&&!changed)||!item.words.includes(query))
      }
      for(const group of list.children){
        group.hidden=!group.querySelector('.param-row:not([hidden])')
        if(query||only.checked)group.open=!group.hidden
      }
      const first=items.find(i=>!i.line.hidden)
      detail.textContent=first?first.text:'没有匹配的参数'
    }
    const groups=new Map()
    const keys=Object.keys(values).sort((a,b)=>Number(!!entry.rules[b])-Number(!!entry.rules[a])||a.localeCompare(b))
    for(const key of keys){
      const [node,name]=key.split('/'),rule=entry.rules[key]
      const groupName=(rule?'可编辑':'只读')+' · '+node+' · '+(name.includes('.')?name.split('.')[0]:'基础参数')
      if(!groups.has(groupName)){
        const group=field('details')
        group.open=!!rule
        group.append(field('summary',groupName))
        list.append(group)
        groups.set(groupName,group)
      }
      const line=field('div','','param-row')
      line.dataset.key=key
      const caption=field('span',rule?.label||name)
      caption.title=key
      const base=field('span',pretty(defaults[key]))
      base.title=base.textContent
      const input=field('input')
      input.setAttribute('aria-label',caption.textContent)
      input.readOnly=!rule
      const type=typeof defaults[key]
      if(rule&&type==='number'){input.type='number';input.step='any'}
      const effect={next_start:'下次发车',immediate:'即时',conditional:'满足条件后'}[rule?.effect]
      const text=key+'   '+(rule?[rule.meaning,limits(rule),effect,rule.condition].filter(Boolean).join(' · '):'未声明可调范围')+
        '   来源 '+entry.sources[key].map(x=>x.source).join(' → ')
      const show=()=>{detail.textContent=text}
      input.onfocus=show
      line.onclick=show
      input.oninput=()=>{
        values[key]=type==='number'?(input.value===''?null:Number(input.value)):type==='boolean'?
          ({true:true,false:false}[input.value]??null):input.value
        render();show()
      }
      const reset=button('恢复',()=>{values[key]=defaults[key];render()})
      reset.disabled=!rule
      line.append(caption,base,input,field('span',rule?.unit||'—'),reset)
      groups.get(groupName).append(line)
      items.push({line,input,key,text,words:(key+' '+caption.textContent).toLowerCase()})
    }
    search.oninput=only.onchange=render
    render()
    const ok=button('确定',async()=>{
      ok.disabled=true
      try{
        const changed=Object.fromEntries(keys.filter(k=>pretty(values[k])!==pretty(initial[k])).map(k=>[k,values[k]]))
        await submit(changed)
        close()
      }catch(error){status.textContent=error.message}
      finally{ok.disabled=false}
    },'t100-accept')
    actions.append(ok)
    search.focus()
  }

  let current=null
  function mount(host,{request,token,scene,sceneConfig,ensureConfig,running}){
    if(host.querySelector('.t100-settings'))return
    const full=host.classList.contains('module-management')
    const panel=field('section','','t100-settings')
    const status=field('output','','module-feedback')
    status.setAttribute('role','status')
    const content=field('div','','module-content')
    panel.append(content,status)
    host.prepend(panel)
    const modules=data=>request('/api/v2/modules',data)
    const describe=version=>modules({action:'describe',version})
    const say=(msg,error=false)=>{status.textContent=msg;status.dataset.error=String(error)}
    const guard=fn=>async()=>{
      if(panel.hasAttribute('aria-busy'))return
      panel.setAttribute('aria-busy','true')
      content.inert=true
      say('正在核对…')
      try{await fn();if(status.textContent==='正在核对…')say('')}
      catch(e){say(e.message,true)}
      finally{panel.removeAttribute('aria-busy');content.inert=false}
    }
    const act=(label,fn,id)=>button(label,guard(fn),id)
    let library,role='planning'
    const versions=role=>library.versions.filter(x=>x.role===role&&x.version).map(x=>x.version)
    const defaultValues=entry=>library.config.versions[entry.identity.version]?.values||entry.values
    const detail=async version=>{
      const entry=await describe(version),id=entry.identity
      info(roles[id.role]+' · '+version,[id.frozen?'冻结交付':'导入版本',entry.notes||'未提供版本说明',
        '注册名  '+id.registration,'启动入口  '+id.launch_package+'/'+id.launch_file,
        '协议  '+id.interface,'构建  '+id.build_sha256,'源码  '+id.source_sha256,
        '参数  '+id.parameter_sha256,'消息  '+id.protocol_sha256,
        '插件  '+(Object.keys(entry.plugins).length?pretty(entry.plugins):'未声明'),
        '未由节点声明  '+(Object.keys(entry.unused).join('、')||'无')].join('\n'))
    }
    const refresh=async()=>{library=await modules({action:'list'})}
    const changeDefaults=async(kind,patch,action='save')=>{
      const result=await modules({action,revision:library.revision,request_id:token(),changes:{[kind]:patch}})
      if(action==='save'){
        Object.assign(library,result)
        renderLibrary()
        say('已保存版本默认配置')
      }
    }
    function renderLibrary(){
      const categories=field('nav'),main=field('div','','version-list')
      content.replaceChildren(categories,main)
      main.append(row(field('strong','T100'),field('span',modes[library.config.observation.mode]),
        button('车型感知默认值',()=>observation('T100 · 仅影响新增主车和主动恢复默认',library.config.observation,
          async observation=>{
            const reply=await modules({action:'save',revision:library.revision,request_id:token(),changes:{observation}})
            Object.assign(library,reply)
            renderLibrary();say('已保存车型默认值，既有场景未改动')
          }),'sensor-defaults')))
      for(const [kind,label] of Object.entries(roles)){
        const tab=button(label,()=>{role=kind;renderLibrary();say('')},'t100-tab-'+kind)
        tab.setAttribute('aria-pressed',String(role===kind))
        categories.append(tab)
      }
      const candidates=field('div','','package-list')
      const scan=async directory=>{
        say('正在校验交付包…')
        const {packages}=await request('/api/modules/scan',{directory})
        candidates.replaceChildren()
        for(const item of packages){
          const load=act('导入 '+roles[item.kind]+' · '+item.file,async()=>{
            await request('/api/modules/import',{token:item.token})
            role=item.kind
            await refresh();renderLibrary()
            say('已导入 '+item.name)
          })
          load.dataset.package=item.name
          candidates.append(load)
        }
        say(packages.length?'选择已校验的模块包':'没有兼容的模块包')
      }
      main.append(row(field('strong',roles[role]+'模块'),act('选择文件夹',async()=>{
        const path=await window.t100Native.chooseModuleFolder()
        if(path)await scan(path)
      },'t100-scan-packages'),act('发行版模块包',()=>scan(''),'t100-scan-default')),candidates)
      const chosen=library.config.selected[role]
      if(!versions(role).includes(chosen))main.append(field('p',chosen+' 缺包，请导入原包','module-warning'))
      for(const item of library.versions.filter(x=>x.role===role)){
        const v=item.version
        if(!v){main.append(field('p',item.registration+' · 旧包未确认完整版本'));continue}
        const selectDefault=act('设为默认',()=>changeDefaults(role,{version:v,select:true}))
        selectDefault.disabled=v===chosen
        const edit=act('参数管理',async()=>{
          const entry=await describe(v),kind=item.role
          parameters('版本默认参数 · '+roles[kind]+' · '+v,entry,entry.values,defaultValues(entry),
            values=>changeDefaults(kind,{version:v,select:false,values}))
        })
        const line=row(field('strong',v),field('span',v===chosen?'默认':'已安装'),
          act('版本详情',()=>detail(v)),edit,selectDefault)
        line.dataset.module=item.registration
        main.append(line)
      }
      const list=versions(role)
      if(list.length>1){
        const a=select('对照版本',list,list[0]),b=select('目标版本',list,list[1])
        main.append(row(a,field('span','→'),b,act('版本对比',async()=>{
          if(a.value===b.value)throw Error('请选择两个不同的版本')
          const d=await modules({action:'compare',source:a.value,version:b.value})
          info(a.value+' → '+b.value,difference(await describe(a.value),await describe(b.value),d))
        },'t100-compare-versions')))
      }else main.append(field('p','导入同类的另一完整版本后可对比参数和插件。'))
    }
    if(full){guard(async()=>{await refresh();renderLibrary()})();return}

    const active=scene(),scene_id=Number(active?.id)
    let saved,draft,changes={}
    const ensureActive=()=>{
      if(!host.isConnected||Number(scene()?.id)!==scene_id)throw Error('场景已切换，请重新打开配置')
      if(running())throw Error('请先结束当前运行')
      if(!saved)throw Error('当前场景主车配置尚未加载')
    }
    const update=async(next,action='preview')=>{
      ensureActive()
      const reply=await sceneConfig({scene_id,action,changes:next,revision:saved.revision,
        defaults_revision:library.revision,request_id:token()})
      if(action==='save'){saved=reply;changes={}}else changes=next
      draft=reply
      renderScene()
      say(action==='save'?'已保存到 '+active.name+' · Ego_001':'尚未保存')
    }
    const choose=async(kind,version)=>{
      const source=draft.config.selected[kind]
      const patch={version}
      if(source&&!draft.blockers[kind]&&!draft.config.versions[version]){
        const d=await modules({action:'compare',source,version})
        const from=await describe(source),to=await describe(version)
        const box=popup('换版 · '+source+' → '+version)
        box.body.append(field('pre',difference(from,to,d)))
        const list=[]
        for(const name of d.compatible){
          const check=field('input'),label=field('label')
          check.type='checkbox'
          label.append(check,' 继承 '+name)
          box.body.append(row(label))
          list.push([name,check])
        }
        const accepted=await new Promise(resolve=>{
          box.dialog.addEventListener('close',()=>resolve(false))
          box.actions.append(button('确定',()=>{resolve(true);box.close()}))
        })
        if(!accepted)return renderScene()
        patch.values=Object.fromEntries(list.filter(([,c])=>c.checked).map(([name])=>
          [name,draft.config.versions[source].values[name]]))
        patch.inherit=Object.keys(patch.values)
      }
      await update({...changes,[kind]:patch})
    }
    function renderScene(){
      content.replaceChildren(field('strong',active.name),field('small','T100 · Ego_001'))
      const {config,blockers}=draft
      if(config.legacy_error&&Object.keys(blockers).length)
        content.append(field('p',config.legacy_error,'module-warning'))
      for(const [kind,label] of Object.entries(roles)){
        const v=config.selected[kind],available=versions(kind)
        if(!available.includes(v))available.unshift(v||'请选择')
        const picker=select(label+'版本',available,v||'请选择')
        picker.id='t100-version-'+kind
        picker.onchange=guard(async()=>{
          try{await choose(kind,picker.value)}
          catch(e){renderScene();throw e}
        })
        const edit=act('参数',async()=>{
          const entry=await describe(v)
          parameters('当前场景主车参数 · '+active.name+' · Ego_001 · '+label+' · '+v,
            entry,defaultValues(entry),config.versions[v].values,async values=>{
              const patch=changes[kind]||{version:v}
              await update({...changes,[kind]:{...patch,values:{...patch.values,...values}}})
            })
        },'t100-params-'+kind)
        const details=act('详情',()=>detail(v))
        edit.disabled=details.disabled=!v||!versions(kind).includes(v)
        const status=field('small',blockers[kind]||'兼容',blockers[kind]?'module-warning':'compatible')
        content.append(row(field('b',label),picker,edit),row(status,details))
      }
      if(Object.keys(blockers).length)content.append(field('p','请在主车算法管理导入原包或手动选择其他版本。'))
      content.append(row(field('b',modes[config.observation.mode]),button('感知配置',()=>
        observation('当前主车 · '+active.name+' · 确定后请保存主车配置',config.observation,
          observation=>update({...changes,observation})),'sensor-edit')))
      content.append(row(field('b',config.weather.initial.rain_mmh+' mm/h'),button('场景天气',()=>
        weatherDialog(config.weather,weather=>update({...changes,weather})),'weather-edit')))
    }
    current={
      save:guard(()=>update(changes,'save')),
      restore:guard(async()=>{
        ensureActive()
        await refresh()
        await update({observation:library.config.observation,...Object.fromEntries(Object.entries(library.config.selected)
          .map(([k,v])=>[k,{version:v,reset:true}]))})
      })
    }
    guard(async()=>{
      if(!scene_id)throw Error('请先保存或打开一个 T100 场景')
      await refresh()
      saved=draft=await ensureConfig(scene_id)
      renderScene()
    })()
  }
  return {mount,save:()=>current?.save(),restore:()=>current?.restore()}
})()
