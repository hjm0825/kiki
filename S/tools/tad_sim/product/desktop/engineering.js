'use strict'

// A saved profile in this renderer is a reference. The server rereads the
// private DB and both installations at check and start, without trusting values.
window.t100Engineering=(()=>{
  let selected=null
  function unknown(a,b){
    const only=(first,second)=>Object.keys(first).filter(k=>!Object.hasOwn(second,k)).sort()
    return {added:only(b,a),removed:only(a,b),changed:[],compatible:[],
      incompatible:Object.keys(a).filter(k=>Object.hasOwn(b,k)).sort()}
  }
  function changed(original,a,b){
    const result=new Set(original)
    for(const k of Object.keys(a))if(Object.hasOwn(b,k)&&JSON.stringify(a[k])!==JSON.stringify(b[k]))result.add(k)
    return [...result].sort()
  }
  function copy({popup,field,button,ensureActive,active,requestCopy,say}){
    const box=popup('更换版本并另存 · '+requestCopy.ego)
    const label=field('label','新场景名称 ')
    const name=field('input')
    name.id='product-variant-name'
    name.value=active.name+'-换版'
    label.append(name)
    box.body.append(label,field('p','原场景和全部主车配置保持不变。新场景只更换当前主车的算法。'))
    const save=button('另存为新场景',async()=>{
      if(save.disabled)return
      try{
        ensureActive()
        const value=name.value.trim()
        if(!value||value===active.name||/[\\/]/.test(value))throw Error('请使用不同的新场景名称')
        save.disabled=name.disabled=true
        box.actions.querySelector('#t100-dismiss').disabled=true
        box.dialog.oncancel=e=>e.preventDefault()
        box.status.textContent='等待原生场景和主车配置保存…'
        const result=await window.t100SaveVersion(value,requestCopy)
        box.dialog.dataset.copied=String(result.scene_id)
        box.status.textContent='已另存到 '+value+'。请关闭配置窗口，重新打开新场景。'
        say(box.status.textContent)
      }catch(e){box.status.textContent=e.message}
      finally{
        if(save.disabled){
          // An uncertain native write is never retried from the same dialog.
          const close=box.actions.querySelector('#t100-dismiss')
          close.disabled=false
          close.textContent='关闭'
          box.dialog.oncancel=null
        }
      }
    },'product-variant-save')
    box.actions.append(save)
    name.focus()
    name.select()
  }
  async function select({request,scene_id,ego,saved,ensureActive}){
    selected=null
    const reply=await request('/api/p2/module-profile',{scene_id,ego})
    ensureActive()
    const {ref,settings}=reply
    if(ego!=='Ego_001'||ref?.scene_id!==scene_id||ref.revision!==saved.revision||
      !/^[0-9a-f]{64}$/.test(ref.config_sha256)||settings?.ego!==ego||settings.scene_id!==scene_id||
      settings.config_sha256!==ref.config_sha256||settings.revision!==ref.revision||
      settings.speed!==saved.config.versions['P2.0.0'].values['p2_product/speed']||
      Object.keys(settings.parameters).length!==7||Object.entries(settings.parameters).some(
        ([k,v])=>v!==saved.config.versions['C1.0.0'].values['c1_control/'+k]))
      throw Error('实装配置与当前主车不一致，请重新打开并核查')
    selected=reply
  }
  function checkedOriginal(reply,{request_id,scene_id,ego,sceneName,saved,vehicles}){
    const hash=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)
    const ref=reply?.reference
    const exact=(a,b)=>a===b||(a!==null&&b!==null&&typeof a==='object'&&typeof b==='object'&&
      Array.isArray(a)===Array.isArray(b)&&Object.keys(a).length===Object.keys(b).length&&
      Object.keys(a).every(k=>Object.hasOwn(b,k)&&exact(a[k],b[k])))
    const nodes=['route_map_server','route_planner_node','move_base','local_decision_node',
                 'local_path_planner','c1_control'].sort()
    if(reply?.scope!=='independent-ros-parameters-v1'||reply.request_id!==request_id||
       !/^[0-9a-f]{32}$/.test(reply.token)||reply.token===request_id||!hash(reply.readback_sha256)||
       reply.closed!==true||reply.dispatch!==false||reply.tad_reset!==false||reply.processes!==6||
       !exact(reply.nodes,nodes)||ref?.scene_id!==scene_id||ref.ego!==ego||ego!=='Ego_001'||
       ref.scene_name!==sceneName||ref.revision!==saved.revision||!hash(ref.config_sha256)||
       !hash(ref.scene_sha256)||!hash(ref.capture_sha256)||!hash(ref.map_sha256)||!hash(ref.vehicle_sha256)||
       !exact(Object.keys(ref.groups).sort(),[...vehicles].sort())||!vehicles.includes(ego)||
       !exact(Object.keys(reply.roles).sort(),['control','planning'])||!Array.isArray(reply.issues)||
       (vehicles.length>1?(reply.issues.length!==1||reply.issues[0]?.target!=='scene'||
          !reply.issues[0]?.error?.includes('T100 · Ego_001')):reply.issues.length!==0))
      throw Error('实收请求、主车、六节点进程或回收状态不符')
    for(const [role,version] of [['planning','P1.0.0'],['control','C1.0.0']]){
      const row=reply.roles[role],original=saved.config.versions[version]
      if(saved.config.selected[role]!==version||row?.identity?.version!==version||
         row.identity.frozen!==true||row.identity.role!==role||!exact(row.identity,original.identity)||
         !hash(row.values_sha256)||row.count<1||row.count!==Object.keys(original.values).length||
         !exact(row.values,original.values))throw Error('实收与本车保存的原包或参数不一致 · '+version)
    }
    return reply
  }
  function loadOriginal({popup,field,button,request,token,check,scene_id,ego,sceneName,saved,vehicles}){
    const box=popup('原包实际加载 · '+sceneName+' · '+ego)
    const close=box.actions.lastChild
    box.dialog.id='product-frozen-load'
    box.body.append(field('strong','P1.0.0 规划　·　C1.0.0 控制　·　已保存修订 '+saved.revision),
      field('p','将在独立回环网络启动原包，通过六个节点的参数服务逐项核对，随后结束进程。'),
      field('p','只核验已保存的算法参数。未执行 TAD Reset，不派发任务，不验证运动。','module-warning'))
    if(vehicles.length>1)box.body.append(field('p','双主车发车仍被阻断，仅核验所选原车。','module-warning'))
    const submit=button('独立加载并核验',async()=>{
      if(submit.disabled)return
      submit.disabled=close.disabled=true
      box.dialog.oncancel=e=>e.preventDefault()
      box.status.textContent='正在启动并核对原包，等待进程回收…'
      try{
        check()
        const request_id=token()
        const raw=await request('/api/p2/frozen-load',{request_id,scene_id,ego,revision:saved.revision})
        check()
        const result=checkedOriginal(raw,{request_id,scene_id,ego,sceneName,saved,vehicles})
        const {planning,control}=result.roles
        const details=field('details')
        details.append(field('summary','原车、进程和全部实收值'),field('pre',JSON.stringify(result,null,2)))
        box.body.append(field('strong','6 个节点参数已逐项核对，独立进程已回收。','compatible'),
          field('p','规划 '+planning.count+' 项　·　动态规划保持距离 '+
            planning.values['route_planner_node/route_planner.d_line']+' m'),
          field('p','控制 '+control.count+' 项　·　基础前视距离 '+
            control.values['c1_control/lookahead_base']+' m'),
          field('p','工作台回执　original-load/'+result.token+'/confirmed.json'),details)
        box.status.textContent=''
        box.dialog.dataset.originalLoad='verified'
      }catch(e){
        box.status.textContent='未确认原包实收 · '+e.message
        box.dialog.dataset.originalLoad='failed'
      }finally{
        close.disabled=false
        close.textContent='关闭'
        box.dialog.oncancel=null
      }
    },'product-confirm-frozen')
    box.actions.append(submit)
  }
  return {unknown,changed,copy,select,checkedOriginal,loadOriginal,read:()=>selected}
})()
