"""Small checked hooks into S v1's native editor, applied to a private copy only."""


def entry_editor(source, replace):
    source = replace(source, '  const pendingSaves=new Map()', """
  const pendingSaves=new Map()
  let variant=null
  window.t100SaveVersion=async(name,update)=>{
    const native=store()
    if(variant||Number(native.state.scenario.currentScenario?.id)!==update.scene_id)
      throw Error('原场景已改变或正在另存，请先重新打开主车配置')
    const copy={name,update,result:null}
    variant=copy
    try{
      await native.dispatch('scenario/saveAs',{name,ext:'sim'})
      const saved=copy.result
      if(!saved||saved.scene_id===update.scene_id||saved.source_id!==update.scene_id||
          saved.ego!==update.ego||!saved.configurations[update.ego])
        throw Error('未核实另存结果。请检查场景库，不会自动重试')
      return saved
    }finally{variant=null}
  }""")
    source = replace(source, "    const {ticket}=await geometry({action:'begin',id:key,name})", """
    if(variant){
      if(key>0||variant.name!==name||variant.update.scene_id!==original)
        throw Error('另存的主车、名称或场景已变化')
      const {ticket}=await geometry({action:'begin',id:key,name,module_copy:variant.update})
      pendingSaves.set(ticket,variant)
      return ticket
    }
    const ordinary=key<=0&&original>0?{copy_from:original}:{}
    const {ticket,copy_groups}=await geometry({action:'begin',id:key,name,...ordinary})
    if(copy_groups){
      pendingSaves.set(ticket,{source_id:original,copy_groups})
      return ticket
    }""")
    return replace(source, "    if(result.status==='valid')await ensureConfig(id,source?", """
    if(source?.copy_groups||result.group_copy){
      const copy=result.group_copy
      if(!source?.copy_groups||copy?.source_id!==source.source_id||copy.scene_id!==Number(id)||
          copy.scene_id===source.source_id||!copy.configurations||
          Object.keys(copy.configurations).length!==source.copy_groups.length||
          !source.copy_groups.every(ego=>/^[0-9a-f]{64}$/.test(copy.configurations[ego])))
        throw Error('未核实所有已保存主车的另存结果，请检查场景库')
    }else if(result.version_copy){
      if(!variant||source!==variant||result.version_copy.scene_id!==Number(id))throw Error('另存回执不属于当前请求')
      variant.result=result.version_copy
    }else if(result.status==='valid')await ensureConfig(id,source?""")


def modules_editor(source, replace):
    source = replace(source, "    const parts=[]", """
    const parts=[
      '可继承 '+diff.compatible.length+'　新增 '+diff.added.length+'　删除 '+diff.removed.length+
        '　变化 '+diff.changed.length+'　不可继承 '+diff.incompatible.length,
      '原插件   '+pretty(a.plugins), '目标插件   '+pretty(b.plugins),
      diff.compatible.length?'按名称、类型、单位、含义和范围核对，勾选后才继承。':
        '没有已核实可继承的参数。保留原版本已保存的设置。'
    ]""")
    source = replace(source, r"return parts.join('\n')+'\n插件   '+pretty(a.plugins)+' → '+pretty(b.plugins)",
                     r"return parts.join('\n')")
    source = replace(source, """      const input=field('input')
      input.setAttribute('aria-label',caption.textContent)""", """
      const input=Array.isArray(rule?.choices)?select(caption.textContent,rule.choices,values[key]):field('input')
      input.setAttribute('aria-label',caption.textContent)""")
    source = replace(source, "id.frozen?'冻结交付':'导入版本'",
                     "id.engineering?'工程构建 · 未发布':id.frozen?'冻结交付':'导入版本'")
    source = replace(source, "const {packages}=await request('/api/modules/scan',{directory})", """
        const {packages}=await request('/api/modules/scan',directory===null?{engineering:true}:{directory})""")
    source = replace(source, "      const chosen=library.config.selected[role]", """
      if(role==='planning'&&library.engineering){
        main.insertBefore(row(act('核对本机工程包',()=>scan(null),'product-engineering-scan'),
          field('small','P2.0.0 · 仅本次工作台，未发布')),candidates)
        if(library.engineering_error)main.append(field('p',library.engineering_error,'module-warning'))
      }
      const chosen=library.config.selected[role]""")
    source = replace(source, "field('span',v===chosen?'默认':'已安装')",
                     "field('span',(v===chosen?'默认':'已安装')+(item.engineering?' · 工程构建':''))")
    source = replace(source, """      if(source&&!draft.blockers[kind]&&!draft.config.versions[version]){
        const d=await modules({action:'compare',source,version})
        const from=await describe(source),to=await describe(version)""", """
      if(Object.keys(changes[kind]?.values||{}).length||changes[kind]?.inherit?.length)
        throw Error('请先保存当前模块的参数，或关闭配置窗口以放弃修改')
      const old=draft.config.versions[source],previous=draft.config.versions[version]
      if(source&&old&&source!==version&&(draft.blockers[kind]||!previous)){
        const missing=!!draft.blockers[kind]
        const from=missing?{plugins:'原包缺失或不兼容，无法复核'}:await describe(source)
        from.values=old.values
        const to=await describe(version)
        to.values=previous?.values||defaultValues(to)
        const d=missing?window.t100Engineering.unknown(from.values,to.values):
          await modules({action:'compare',source,version})
        d.changed=window.t100Engineering.changed(d.changed,from.values,to.values)""")
    source = replace(source, "        box.body.append(field('pre',difference(from,to,d)))", """
        box.body.append(field('p',previous?'恢复已保存的目标版本参数。':'首次切换，从目标版本的默认参数开始。'),
          field('pre',difference(from,to,d)))""")
    source = replace(source, """        patch.values=Object.fromEntries(list.filter(([,c])=>c.checked).map(([name])=>
          [name,draft.config.versions[source].values[name]]))
        patch.inherit=Object.keys(patch.values)""", """
        const inherit=list.filter(([,c])=>c.checked).map(([name])=>name)
        if(inherit.length)patch.inherit=inherit""")
    return replace(source, "      if(Object.keys(blockers).length)content.append", """
      if(library.frozen_readback&&ego==='Ego_001'&&config.selected.planning==='P1.0.0'&&
          config.selected.control==='C1.0.0'){
        const original=saved,current=ego
        const check=()=>{
          ensureActive()
          if(saved!==original||ego!==current||Object.keys(changes).length)
            throw Error('主车或修订变化，请先保存并重新打开配置')
        }
        const load=act('核验原包实际加载',()=>{
          check()
          window.t100Engineering.loadOriginal({popup,field,button,request,token,check,scene_id,ego,
            sceneName:active.name,saved:original,vehicles:[...vehicles]})
        },'product-check-frozen')
        load.disabled=!saved.revision||!!Object.keys(changes).length||!!Object.keys(blockers).length
        content.append(row(load),field('small',load.disabled?'请先恢复原包并保存本车设置。':'仅独立读取原车参数，不发车。'))
      }
      if(library.engineering){
        const tools=window.t100Engineering
        const switching=Object.keys(roles).some(kind=>saved.config.selected[kind]!==config.selected[kind])
        if(switching&&!Object.keys(blockers).length&&Object.keys(changes).every(k=>k in roles)){
          const requestCopy={scene_id,ego,changes,revision:saved.revision,defaults_revision:library.revision}
          content.append(row(act('更换版本并另存为新场景',()=>{
            ensureActive()
            tools.copy({popup,field,button,ensureActive,active,requestCopy,say})
          },'product-copy-version')))
        }
        if(library.module_binding&&vehicles.length===1&&ego==='Ego_001'&&
           config.selected.planning==='P2.0.0'&&config.selected.control==='C1.0.0'){
          const bind=act('将本车算法用于工程任务',async()=>{
            ensureActive()
            if(Object.keys(changes).length)throw Error('请先保存本车算法')
            await tools.select({request,scene_id,ego,saved,ensureActive})
            say('已选本车保存的算法。进入播放 → 任务配置，勾选「使用已保存算法」。')
          },'product-bind-modules')
          const unsupported=config.versions['P2.0.0']?.values['p2_product/speed']!=='envelope.v1'
          bind.disabled=!!Object.keys(changes).length||!!Object.keys(blockers).length||unsupported
          if(unsupported)content.append(field('p','工程位置 1 不支持限速插件。请改用默认速度插件并保存。','module-warning'))
          content.append(row(bind),field('small','仅带入算法，地图、目标、感知和天气仍取自工程位置 1。场景有未保存编辑时，请先另存副本，再从副本选择算法。'))
        }
      }
      if(Object.keys(blockers).length)content.append""")


def save_as_patches():
    """The stock form first validates an existing name. Keep the validation error
    on the form, catch only its rejected promise, and retain handleOK's full check.
    """
    old = 'validateForm(){this.$nextTick(()=>{try{this.$refs.form.validate()}catch{}})},async handleOK(){'
    new = ('validateForm(){this.$nextTick(async()=>{if(!this.$refs.form)return;'
           'try{await this.$refs.form.validate()}catch(err){'
           'if(!Array.isArray(err?.name)||Object.keys(err).length!==1)throw err'
           '}})},async handleOK(){')
    return [(old,new)]
