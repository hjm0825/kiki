"""Prepare a private overlay of the installed renderer. Never modify S or the G3 launcher."""

import argparse
from pathlib import Path
import sys
from desktop import launch as native
from .module_overlay import modules_editor, entry_editor, save_as_patches

HERE = Path(__file__).resolve().parent/'desktop'
BASE = native.HERE
SCRIPTS = ('native-replay', 'layers', 'decision', 'analysis', 'comparison', 'intervention', 'workspace',
           'modules', 'map-editor', 'zones', 'elements', 'events', 'batches', 'p2', 'entry')


def replace(text, needle, replacement):
    if text.count(needle) != 1:
        raise RuntimeError('S 原生适配点不唯一，请复核桌面版本 · '+needle[:70])
    return text.replace(needle, replacement)


def entry(source, historical=False):
    # Native playback and S drafts remain available. All drive requests must use
    # the product adapter; the G3 review namespace has no command channel.
    source = replace(source, 'async function ensureConfig(id,mode=\'migrate\',source=null)',
                     'async function ensureConfig(id,mode=\'migrate\',source=null,ego="Ego_001")')
    source = replace(source, 'const current=await sceneConfig({scene_id})',
                     'const current=await sceneConfig({scene_id,ego})')
    source = replace(source, 'const args={scene_id,request_id:', 'const args={scene_id,ego,request_id:')
    source = replace(source, 'window.t100Navigation={start,stop:',
                     'window.t100Navigation={start:options=>window.t100Product.mission(options),stop:')
    source = replace(source, 'const observer=new MutationObserver(install)',
                     'window.t100Product.connect({request,openHistory,guard,token,store,report})\n'
                     '  const observer=new MutationObserver(install)')
    source = replace(source, 'async setup(scene,usesT100,nativeSetup,callback){',
                     'async setup(scene,usesT100,nativeSetup,callback){\n'
                     '      if(window.t100Product)throw Error("请通过导航发起经校验的 P2 仿真，原生自动发车已禁用")')
    return source if historical else entry_editor(source, replace)


def modules(source, historical=False):
    # Extend the existing per-scene parameter editor to one editor per real ego.
    source = replace(source, 'let saved,draft,changes={}', '''
    let vehicles,ego,loading=0
    let saved,draft,changes={}''')
    source = replace(source, 'sceneConfig({scene_id,action,changes:next',
                     'sceneConfig({scene_id,ego,action,changes:next')
    # Restore by reference. Sending the observation back through JavaScript
    # converts 25.0 to 25 and silently changes the persisted evidence digest.
    source = replace(source, 'await update({observation:library.config.observation,...',
                     'await update({observation:{from_model_default:true},...')
    source = replace(source, "active.name+' · Ego_001':'尚未保存'", "active.name+' · '+ego:'尚未保存'")
    source = replace(source, "active.name+' · Ego_001 · '+label", "active.name+' · '+ego+' · '+label")
    source = replace(source, "content.replaceChildren(field('strong',active.name),field('small','T100 · Ego_001'))", '''
      const vehicle=select('当前主车',vehicles,ego)
      vehicle.id="product-ego-select";vehicle.disabled=vehicles.length<2
      vehicle.onchange=guard(async()=>{
        if(Object.keys(changes).length){vehicle.value=ego;throw Error('请先保存，或关闭窗口以放弃本车未保存的参数')}
        try{await openVehicle(vehicle.value)}catch(e){vehicle.value=ego;throw e}
      })
      content.replaceChildren(field('strong',active.name),row(field('small','当前主车'),vehicle))
      if(vehicles.length>1)content.append(field('small','仅编辑所选主车。当前运行入口只支持单车场景。'))''')
    source = replace(source, 'config.legacy_error&&Object.keys(blockers).length',
                     'config.legacy_error&&Object.keys(blockers).some(kind=>!config.selected[kind])')
    source = replace(source, 'saved=draft=await ensureConfig(scene_id)\n      renderScene()\n    })()', '''
      vehicles=window.t100Product.vehicles()
      await openVehicle(vehicles[0])
    })()
    async function openVehicle(next){
      const generation=++loading
      const activeVehicle=()=>host.isConnected&&Number(scene()?.id)===scene_id&&
        window.t100Product.vehicles().includes(next)&&generation===loading
      if(!activeVehicle())throw Error('场景或主车已变化，请重新打开配置')
      const model=await ensureConfig(scene_id,next==='Ego_001'?'migrate':'create',null,next)
      if(!activeVehicle())throw Error('场景或主车已变化，请重新打开配置')
      ego=next
      saved=draft=model
      changes={}
      renderScene()
    }''')
    source = replace(source, "      if(!saved)throw Error('当前场景主车配置尚未加载')", """
      if(!saved||!window.t100Product.vehicles().includes(ego))throw Error('当前主车或已保存配置已变化')""")
    source = replace(source, "      if(action==='save'){saved=reply;changes={}}else changes=next", """
      ensureActive()
      if(action==='save'){saved=reply;changes={}}else changes=next""")
    source = replace(source, '        content.append(row(field(\'b\',label),picker,edit),row(status,details))', """
        content.append(row(field('b',label),picker,edit),row(status,details))
        if(v&&blockers[kind]&&saved.config.selected[kind]===v&&saved.config.versions[v]){
          const chosen=ego,original=saved
          const check=()=>{
            ensureActive()
            if(ego!==chosen||saved!==original||Object.keys(changes).length)
              throw Error('请先保存或放弃本车未保存的修改，再核对原版本')
          }
          content.append(row(act('查看原参数与恢复原包',()=>{
            check()
            window.t100ModuleEvidence.recover({role:kind,label,version:v,ego:chosen,sceneId:scene_id,
              sceneName:active.name,request,sceneConfig,saved:original,check,popup,field,button,
              refresh:async current=>{await refresh();check();draft=current;renderScene()}})
          },'product-recover-'+kind)))
        }""")
    return source if historical else modules_editor(source, replace)


def map_editor(source):
    source = replace(source, '<button id="elements">业务元素</button></nav>', """
        <button id="elements">业务元素</button>
        <button id="product-preview" aria-pressed="false">园区总览</button>
        <select id="product-zones" aria-label="定位测试区域" hidden></select></nav>""")
    source = replace(source, 'const choice=selected()', """
      const choice=selected()
      if(atlas.preview()){
        atlas.draw(group,model,choice,outline,view[2])
        board.replaceChildren(group)
        return
      }""")
    source = replace(source, 'async function load(id,focus,reset=false){', """
    const atlas=window.t100DeskMap.attach(box,{choose,fit,select,resize:([x,y,a,b])=>{
      const [w,h]=size()
      view=[(x+a)/2,(y+b)/2,1.16*Math.max((a-x)/w,(b-y)/h,.01)]
      render()
    }})
    async function load(id,focus,reset=false){""")
    source = replace(source, "choose('select')\n      select(model.roads.some", """atlas.update(model)
      choose('select')
      select(model.roads.some""")
    source = replace(source, "$('fit').onclick=()=>model&&fit()", """
    $('fit').onclick=()=>{if(model){atlas.reset();fit()}}""")
    return (HERE/'map.js').read_text()+'\n;\n'+source


def replay(source):
    source = replace(source, "const config = await request(api,'/api/config?roads=0&bundle_id='+encodeURIComponent(bundle))",
                     """const config = await request(api,'/api/config?roads=0&bundle_id='+encodeURIComponent(bundle))
    await window.t100ProductYard.open(bundle,path=>request(api,path))""")
    source = replace(source, 'P2 实况 · 只读 · 暂停查看不影响仿真', 'P2 实况 · 暂停查看不影响仿真')
    source = replace(source, 'follow.disabled=play.disabled=true', '''
          follow.disabled=play.disabled=true
          window.dispatchEvent(new CustomEvent('t100-live-end',{detail:{run:baselineId}}))''')
    # A native pause can be confirmed after its last SDK tick was drawn.
    # Redraw that same sample when the independent world receipt changes.
    source = replace(source, '        live=current', """
        const worldOf=p=>p?.packet?.frame?.p2?.product?.freeze
        const before=worldOf(live),after=worldOf(current)
        const worldChanged=before?.revision!==after?.revision||before?.frozen!==after?.frozen
        live=current""")
    source = replace(source, 'if(playing&&Number(slider.value)!==live.packet.sample_ms){',
                      'if(playing&&(worldChanged||Number(slider.value)!==live.packet.sample_ms)){')
    # A history request may finish after the operator clicks "return to live".
    # Only the packet actually painted from this live response can confer access.
    source = replace(source, 'p2_live:true,following:playing}',
                     'p2_live:true,following:playing&&packets[0]===live.packet}')
    source = replace(source, "const current=await request(api,'/api/p2/live')", """
        const current=await request(api,'/api/p2/live')
        sample.received=performance.now()
        sample.sim_ms=current.packet?.sample_ms
        const budget=current.packet?.operator_window_ms
        if(Number.isInteger(budget)&&budget>0&&budget<=500)
          current.packet.operatorUntil=started+budget""")
    source = replace(source, '}catch(e){showError(e)}finally{seeking=false}', """
      }catch(e){
        if(live)window.dispatchEvent(new CustomEvent('p2-refresh-failed',{detail:{run:baselineId}}))
        showError(e)
      }finally{seeking=false}""")
    source = replace(source, "}catch(e){showError('实况刷新失败，保留上次显示的帧 · '+e.message)}", """
      }catch(e){
        sample.failed=true
        window.dispatchEvent(new CustomEvent('p2-refresh-failed',{detail:{run:baselineId}}))
        showError('实况刷新失败，保留上次显示的帧 · '+e.message)
      }finally{
        sample.finished=performance.now()
        sample.visible_ms=Number(renders.dataset.time)
        if(!Number.isFinite(sample.visible_ms))sample.visible_ms=null
        if(document.body.dataset.p2Mode==='interactive'){
          const log=window.t100P2LiveTimes||(window.t100P2LiveTimes=[])
          if(log.length>=2048)log.shift()
          log.push(sample)
        }
      }""")
    # Refresh the interactive view serially. Subtract draw time instead of
    # idling another 200 ms after rendering. All timestamps still come from S.
    source = replace(source, 'async function pollP2(){', '''
    async function pollP2(){
      const started=performance.now(),sample={run:baselineId,started}''')
    source = replace(source, '      if(!closed)timer=setTimeout(pollP2,200)\n    }', '''
      const following=playing&&document.body.dataset.p2Mode==='interactive'
      const delay=following?Math.max(8,100-(performance.now()-started)):200
      if(!closed)timer=setTimeout(pollP2,delay)
    }''')
    source = replace(source,'        setMarkers(data.markers)',"""
        setMarkers(data.markers)
        if(p2&&data.run_id===base.run_id)window.t100Product.trace(data)""")
    source = replace(source, 'if(p2)return []',
                     'if(p2)return window.t100Product.candidates(runs,baseline.value)')
    source = replace(source, "choice(candidate,[['','单条回放'],...children.map(r=>[r.run_id,runLabel(r)])],candidate.value || candidateId)",
                     """if(p2&&candidateId&&!children.some(c=>c.run_id===candidateId))
        throw Error('闭环对照身份、条件或版本缺证')
      choice(candidate,[['','单条回放'],...children.map(r=>[r.run_id,runLabel(r)])],candidate.value || candidateId)""")
    source = replace(source, 'const issue=window.t100P2.checkFrame(packets[0],selected[0])\n'
                     '        if(issue||packets[0].sample_ms!==t){\n'
                     "          packets[0]={sample_ms:t,status:'missing',frame:null}\n"
                     "          error.textContent=issue||'实测帧与所选时刻不一致'\n"
                     "        }else error.textContent=''", '''
        const problems=[]
        packets.forEach((packet,i)=>{
          if(!packet.frame&&['before_start','ended'].includes(packet.status))return
          const issue=window.t100P2.checkFrame(packet,selected[i])
          if(issue||packet.sample_ms!==times[i]){
            packets[i]={sample_ms:times[i],status:'missing',frame:null}
            problems.push((i?'候选':'录制')+' · '+(issue||'实测帧与所选时刻不一致'))
          }
        })
        error.textContent=problems.join(' / ')''')
    source = replace(source, 'if(p2)title.textContent=', 'if(p2&&selected.length===1)title.textContent=')
    return source


def product_report(source):
    """Keep the native report actions. Expand heavy detail only when requested."""
    source = replace(source, "    function update(){"+chr(10)+"      body.replaceChildren()", """
    search.placeholder='位置、场景、原因、运行号。# 号精确查位置'
    const pages=window.t100Archive.pager(filter,update)
    function update(){
      body.replaceChildren()
      area.scrollTop=0""")
    source = replace(source, '      for(const {item,run,issue,reason,verdict} of records){', """
      const visible=pages.visible(records,q,select.selectedIndex,
        ({item,run,issue,reason,verdict})=>[item.slot,name(item),verdict,item.reason,reason,item.run_id,issue,
          issue?'':deadline(item,run,issue),window.t100Archive.failure(item)].join(' '))
      for(const {item,run,issue,reason,verdict} of visible){""")
    source = replace(source, "        if(![name(item),verdict,item.reason,reason,item.run_id,issue,timing].join(' ').toLowerCase().includes(q))continue",'')
    source = replace(source, "    search.oninput=select.onchange=update","    search.oninput=select.onchange=pages.reset")
    source = replace(source, "        el(row,'td',name(item))", """
        row.dataset.slot=String(item.slot)
        el(row,'td','位置 '+item.slot+' · '+name(item))""")
    source = replace(source, "        const proof=el(row,'td',reason)", """
        const proof=el(row,'td',item.focus_frame?'原报告原因 · '+reason:reason)
        if(!issue)window.t100Archive.detail(proof,item)
        if(issue&&item.interruption)el(row.children[1],'small','录制中断 · 启动阶段')""")
    source = replace(source, "      let verdict=item.verdict||'未判定'", """
      const result=window.t100ProductModel.audit(item,issue)
      let verdict=result.verdict||'未判定'""")
    source = replace(source, "        if(!issue)reportMetrics(proof,item,(parent,key,ms)=>{", """
        if(!issue&&item.safety){
          const safety=item.safety
          const violated=safety.observed===true||safety.violation===true
          const known=safety.known===true&&safety.observed===false
          const msg=violated?'发现安全违规':known?'安全项已核查':'安全项缺证'
          const line=el(row.children[1],'small',msg)
          line.dataset.safety=violated?'violation':known?'known':'unknown'
        }
        if(!issue)reportMetrics(proof,item,(parent,key,ms)=>{""")
    source = replace(source, "          evidence:item.evidence??null,deadline_evidence:item.deadline_evidence??null})", """
          safety:item.safety??null,findings:item.findings??null,obligations:item.obligations??null,
          slot:item.slot,case_id:item.case_id,condition_hash:item.condition_hash,focus_frame:item.focus_frame??null,
          engineering:item.engineering??null,passed:item.passed??null,layer:item.layer??null,supplement:item.supplement??null,
          rejections:item.rejections??null,receipt_issue:item.receipt_issue??null,
          evidence:item.evidence??null,deadline_evidence:item.deadline_evidence??null})""")
    source = replace(source, "        el(more,'pre',JSON.stringify(raw,null,2))", """
        more.ontoggle=()=>{
          if(more.open&&more.children.length===1)el(more,'pre',JSON.stringify(raw,null,2))
        }""")
    source = replace(source, "        if(issue)raw.issue=issue",
                     "        if(issue)Object.assign(raw,{issue,status:item.status,verdict:item.verdict,interruption:item.interruption??null})")
    start = source.index('    const groups=new Map()\n    for(const [key,m] of Object.entries(item.metrics))')
    end = source.index('\n  }\n\n  let showReport', start)
    lines = source[start:end]
    source = replace(source, lines, """    details.dataset.metricCount=String(Object.keys(item.metrics).length)
    details.ontoggle=()=>{
      if(!details.open||details.children.length>1)return
""" + '\n'.join('  '+line for line in lines.splitlines()) + '\n    }')
    source = replace(source, "        if(item.run_id)jump.dataset.p2Run=item.run_id", '''
        if(item.run_id)jump.dataset.p2Run=item.run_id
        if(!issue)window.t100ProductRunLinks(action,item,run,ms=>{dialog.close();return open(run,ms)})''')
    return source


def analysis(source):
    """Keep the seven-lane cursor tied to the selected frame, not pointer hover."""
    source = replace(source, "const canvas=el(panel,'canvas'),hint=el(panel,'output'),marks=el(panel,'div')",
        """const fixed=el(panel,'details')
    fixed.className='p2-fixed-lanes'
    const heading=el(fixed,'summary','七轨核对')
    const grid=el(fixed,'div')
    function selected(row){
      grid.replaceChildren()
      fixed.dataset.run=id
      fixed.dataset.ms=String(now)
      heading.textContent='七轨核对 · '+sec(now)+(row?'':' · 当前窗口缺测')
      if(!row)return
      const model=window.t100ProductModel
      lanes.forEach((name,i)=>{
        const value=row.states[i], source=row.sources?.[i]
        const lane=el(grid,'div')
        lane.dataset.index=String(i)
        lane.dataset.state=JSON.stringify(value??null)
        el(lane,'small',name)
        const status=el(lane,'span',value!=null?model.state(value):i===0?'无事件记录':'缺测')
        status.title=value??''
        if(model.tick(source)&&source<=row.t&&source%step===0){
          const b=button(lane,sec(source),()=>seek(source))
          b.dataset.source=String(source)
          b.title='定位 '+name+' 来源帧'
        }else el(lane,'small',value==null?'—':'来源缺测')
      })
      el(grid,'small','时刻来自各轨原始数据。未关联到同一事件，不计算先后时差。')
    }
    const canvas=el(panel,'canvas'),hint=el(panel,'output'),marks=el(panel,'div')""")
    source = replace(source,"if(panel.hidden||!rows.length){canvas.height=0;hint.textContent='';return}",
                            "if(panel.hidden||!rows.length){canvas.height=0;hint.textContent='';selected(null);return}")
    return replace(source,'const pos=rows.findIndex(r=>r.t===now)',
                   'const pos=rows.findIndex(r=>r.t===now)\n      selected(rows[pos])')


def product_pair(source):
    """Expose P2 messages for each side. Keep traceability of role and raw clock."""
    return replace(source, """            el(col,'pre',f?JSON.stringify({感知:f.observation,事件:f.world?.events,约束:f.constraints,
              决策:f.outputs,控制请求:f.outputs?.tracker,实际应用:f.control,实速:f.speed,原始消息:f.wire},null,2):'数据缺失')""", """
            const side=row.sides[i],run=runs[i]
            const observed=window.t100ProductModel.context(p,run)
            if(!observed||observed.t!==side.t||side.status!=='ok'){
              el(col,'pre','本侧时刻缺证 · '+side.status+' · '+sec(side.t))
              return
            }
            const {p:record,product:modules,meta}=observed
            el(col,'pre',JSON.stringify({运行号:run.run_id,主车:observed.ego,条件:meta.condition_hash,
              规划版本:meta.version,构建:meta.build,控制器:meta.controller_version,时刻:side.t,
              感知:modules.perception,事件:modules.events,场景事件:f.world?.events,
              约束:modules.constraints,模块原始回执:modules,规划决策:record.decision,
              本拍控制与回执:record.control,实际应用:f.control,实速:f.speed,
              加速度:f.acceleration,Jerk:f.jerk,原始规划消息:record,原始消息:f.wire},null,2))""")


def render(staging, historical):
    staging.mkdir(mode=0o700)
    for name in SCRIPTS:
        file = name+'.js'
        source = (BASE/file).read_text()
        if name == 'entry':
            source = entry(source, historical)
            if not historical:
                source = replace(source, "      open.onclick=()=>guard(()=>openHistory(r.run_id,p2?r.first_ms??0:0,'',p2))", """
      const focus=p2?window.t100Archive.focus(r):null
      const initial=p2?(r.first_ms??0):0
      const at=focus??initial
      if(p2&&!open.disabled){
        open.dataset.at=String(at)
        open.title+=' · '+(focus==null?'未绑定判定时刻，从首帧播放':'报告定位 '+window.t100ProductModel.time(at))
        if(focus!=null)open.textContent='定位 '+window.t100ProductModel.time(at)+' · '+open.textContent
      }
      open.onclick=()=>guard(()=>openHistory(r.run_id,at,'',p2))""")
                source = replace(source, "        row.append(open);open.style.gridColumn='1/-1'", """
        row.append(open);open.style.gridColumn='1/-1'
        if(!open.disabled&&r.restart_review===true)
          window.t100Product.restartLink(row,r,ms=>openHistory(r.run_id,ms,'',p2))
        if(!open.disabled&&r.drive_review===true)
          window.t100Product.driveLink(row,r,ms=>openHistory(r.run_id,ms,'',p2))
        if(!open.disabled&&r.queue_review===true)
          window.t100Product.queueLink(row,r,ms=>openHistory(r.run_id,ms,'',p2))
        if(!open.disabled&&r.sequence_review===true)
          window.t100Product.sequenceLink(row,r,ms=>openHistory(r.run_id,ms,'',p2))
        if(!open.disabled&&r.follow_review===true)
          window.t100Product.followLink(row,r,ms=>openHistory(r.run_id,ms,'',p2))
        if(!open.disabled&&r.speed_review===true)
          window.t100Product.speedLink(row,r,ms=>openHistory(r.run_id,ms,'',p2))
        if(!open.disabled&&at!==initial){
          const begin=el('button','从头播放')
          begin.dataset.fromStart=r.run_id
          begin.style.gridColumn='1/-1'
          begin.onclick=()=>guard(()=>openHistory(r.run_id,initial,'',p2))
          row.append(begin)
        }""")
                source = replace(source, "      open.disabled=p2?!!window.t100P2.checkRun(r,p2):r.status==='unreadable'", """
      if(p2){
        const verdict=window.t100Archive.label(r)
        open.dataset.slot=String(p2.slot)
        open.dataset.verdict=verdict
        open.textContent=['播放 · 位置 '+p2.slot,verdict||'未绑定报告','终态 '+state,name].join(' · ')
      }
      open.disabled=p2?!!window.t100P2.checkRun(r,p2):r.status==='unreadable'""")
        elif name == 'modules':
            source = modules(source, historical)
        elif name == 'map-editor':
            source = map_editor(source)
        elif name == 'native-replay':
            source = replay(source)
            if not historical:
                source = replace(source, "kind==='sector'?192:kind==='polygon'?1:0",
                                 "kind==='sector'?(obj.analytic_wall.radii_m[1]>11?384:192):kind==='polygon'?1:0")
                source = replace(source, "name+' · 到达 '", "name+'终态 · 到达 '")
                source = replace(source, "      setMarkers([])", """
      delete events.dataset.indexRun
      delete events.dataset.indexFrames
      delete events.dataset.traceCount
      setMarkers([])
      if(p2&&selected.length===1&&!live)events.options[0].textContent='正在核对全程事件…'""")
                source = replace(source, "      const result=await request(api,'/api/runs/'+base.run_id)", """
      const result=await request(api,'/api/runs/'+base.run_id)
      if(p2&&result.run_id!==base.run_id)throw Error('摘要与当前录制不符')""")
                source = replace(source, "        if(p2&&data.run_id===base.run_id)window.t100Product.trace(data)", """
        if(p2){
          if(data.run_id!==base.run_id||!Array.isArray(data.trace)||
             (data.frames!=null&&data.frames!==result.frame_count)){
            setMarkers([])
            events.options[0].textContent='事件索引来源不符'
            throw Error('事件索引与当前录制不符')
          }
          window.t100Product.trace(data)
          events.dataset.traceCount=String(data.trace.length)
          if(data.frames!=null)events.dataset.indexFrames=String(data.frames)
          events.dataset.indexRun=data.run_id
        }""")
                source = replace(source, ":'规划轨迹缺数'", """:
      packet.frame?.p2?.decision?.permission?.move===false&&!packet.frame?.p2?.decision?.trajectory?
      'LP 未授权运动':'规划轨迹缺数'""")
        elif name == 'intervention':
            source = replace(source, 'return {open,refresh,close}',
                             'return {open,refresh,close,geometry:{local,inverse,corners,distance}}')
        elif name == 'analysis' and not historical:
            from .motion_renderer import integrate as integrate_motion
            source = integrate_motion(analysis(source), replace, (HERE/'motion-panel.js').read_text())
        elif name == 'comparison' and not historical:
            source = product_pair(source)
        elif name == 'layers':
            if not historical:
                from .sensor_renderer import integrate
                source = integrate(source, replace, (HERE/'sensor-layers.js').read_text())
            source = replace(source, "cameraMode='follow';followScale=.25;", "cameraMode='follow';followScale=.13;")
            source = replace(source, "const business=snap.business||{},elements=business.elements||{}",
                             """window.t100ProductYard.draw(ctx,local,scale,snap,f,on,describe)
    const business=snap.business||{},elements=business.elements||{}""")
            source = replace(source, "host.dataset.highlight=selection?.key||''",
                             "window.t100ProductYard.candidate(ctx,local,f)\n    host.dataset.highlight=selection?.key||''")
        elif name == 'workspace':
            if not historical:
                source = replace(source, "      if(sim.isDirty){", """
      if(Array.isArray(sim.objects)&&sim.objects.filter(item=>item?.type==='planner').length>1){
        check.classList.add('blocked')
        check.textContent='多主车场景仅支持编辑，导航仅支持单台 T100 · Ego_001'+
          (sim.isDirty?'。场景尚未保存，可从文件菜单另存':'')
        return
      }
      if(sim.isDirty){""")
            source = replace(source, "icon.replaceChildren(element('span','t100-pin'))",
                             "icon.replaceChildren(window.t100Product.icon())")
            source = replace(source, 'btn.onclick=()=>pickGoal().catch(notice)',
                             'btn.onclick=()=>window.t100Product.pickOrConfigure(pickGoal).catch(notice)')
        elif name == 'p2':
            if not historical:
                source = replace(source, "el(statuses,'small','作业管理 · 本阶段未启用')", '')
                source = replace(source, "el(content,'small','单 T100 仿真 · 只读。设备作业、改路授权与多车联动尚未接入。')", '')
                source = replace(source, "clear:'本帧未检出目标'", "clear:'该项未触发约束'")
                source = replace(source, "road_blocked:'道路阻塞'", "blocked:'路径受阻',road_blocked:'道路阻塞'")
                source = replace(source, "route_activated:'路线已生效',", """
    pose_and_stop_confirmed:'位姿和停稳已确认',avoid_left:'左侧绕行',avoid_right:'右侧绕行',
    route_activated:'路线已生效',""")
                source = replace(source, "text(identity,(ctx.ego||'主车')+' · '+phase", "text(identity,(ctx.ego||'主车')+' · NAV '+phase")
                source = replace(source, "停稳　'+flag(r?.stopped", "C1 停稳　'+flag(r?.stopped")
                source = product_report(source)
                source = source.replace('P2 MVP 验收报告', 'P2 专项报告')
            else:
                source = source.replace('P2 MVP 验收报告', 'MVP 历史报告')
            source += '\n;\n' + '\n;\n'.join((HERE/k).read_text() for k in
                                            ('model.js', 'archive.js', 'yard.js', 'placement.js', 'pedestrian.js', 'session.js', 'trace.js', 'goal-road.js', 'actions.js', 'inspector.js', 'common-decision.js', 'common-window.js', 'lp-report.js', 'storage-timeline.js', 'module-evidence.js', 'speed-timeline.js', 'follow-review.js', 'sequence-review.js', 'queue-review.js', 'drive-render.js', 'drive-review.js', 'restart-review.js', 'ego-editor.js', 'engineering.js', 'reports.js', 'bridge.js')
                                            if not historical or k not in ('engineering.js', 'speed-timeline.js', 'follow-review.js', 'sequence-review.js', 'queue-review.js', 'drive-render.js', 'drive-review.js', 'restart-review.js', 'storage-timeline.js', 'common-decision.js'))
        if not historical:
            source = source.replace('p2_mvp', 'p2_product')
        (staging/file).write_text(source)
    (staging/'native-shell.css').write_text((BASE/'native-shell.css').read_text()+'\n'+(HERE/'product.css').read_text()+'\n'+('' if historical else (HERE/'engineering.css').read_text()+'\n'+(HERE/'common-decision.css').read_text()+'\n'+(HERE/'queue-review.css').read_text()+'\n'+(HERE/'drive-review.css').read_text()+'\n'+(HERE/'restart-review.css').read_text()))
    (staging/'scene-ready.cjs').write_bytes((BASE/'scene-ready.cjs').read_bytes())


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--profile', required=True, type=Path)
    parser.add_argument('--historical', action='store_true')
    args, others = parser.parse_known_args()
    work = args.profile.resolve().parent
    if work != Path.home().parent or not work.name.startswith('p2-workbench-'):
        raise SystemExit('限独立 P2 工作目录')
    staging = work/'renderer-source'
    render(staging, args.historical)
    # Only this short-lived launcher process sees the staged scripts. ROOT remains S.
    native.HERE = staging
    sys.argv = [sys.argv[0], '--profile', str(args.profile), *others]
    original = native.workspace_patches
    if not args.historical:
        native.workspace_patches = lambda: [*original(), *save_as_patches()]
    try:
        native.main()
    finally:
        native.workspace_patches = original


if __name__ == '__main__':
    main()
