// Desktop acceptance driver for the pinned official Electron renderer.
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import {execFileSync} from 'node:child_process'

const [action='catalog',arg='',version='',control='',port='8791']=process.argv.slice(2)
const targets=await (await fetch('http://127.0.0.1:'+Number(port)+'/json/list')).json()
const target=targets.find(t=>t.url.includes('/resources/app/build/electron/index.html'))
assert(target,'TAD Sim 场景编辑器未打开')
const ws=new WebSocket(target.webSocketDebuggerUrl)
await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no})
const calls=new Map();let seq=0
const messages=[]
ws.onmessage=e=>{const r=JSON.parse(e.data);if(r.method==='Runtime.consoleAPICalled'&&['error','warning'].includes(r.params.type))messages.push(r.params.args.map(a=>a.description||a.value).join(' ').slice(0,700));if(r.method==='Log.entryAdded')messages.push(r.params.entry.text+' '+(r.params.entry.url||''));if(r.method==='Runtime.exceptionThrown')messages.push(r.params.exceptionDetails.exception?.description||r.params.exceptionDetails.text);const f=calls.get(r.id);if(f){calls.delete(r.id);r.error?f[1](Error(r.error.message)):f[0](r.result)}}
ws.onclose=()=>{for(const [,reject] of calls.values())reject(Error('TAD Sim 窗口已关闭'));calls.clear()}
function cmd(method,params={}){return new Promise((ok,no)=>{calls.set(++seq,[ok,no]);ws.send(JSON.stringify({id:seq,method,params}))})}
async function evaluate(expression){const r=await cmd('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value}
async function wait(expression,ms=30000){const end=Date.now()+ms;do{const r=await evaluate(expression);if(r)return r;await new Promise(f=>setTimeout(f,200))}while(Date.now()<end);throw Error('等待超时 '+expression)}
const out=path.resolve('S/runs/tad-sim/desktop-verification')
await fs.mkdir(out,{recursive:true})
async function screenshot(name){const {data}=await cmd('Page.captureScreenshot',{format:'png'});await fs.writeFile(path.join(out,name+'.png'),Buffer.from(data,'base64'))}
async function record(value){
  const run=(action==='drive'||action==='rerun')&&value.run?value.run.slice(0,8):''
  const filename=[action,arg.slice(0,8),version.slice(0,12),control,run].filter(Boolean).join('-')
  await fs.writeFile(path.join(out,filename+'.json'),JSON.stringify(value,null,2))
  console.log(JSON.stringify(value))
}
const store="document.getElementById('app').__vue_app__.config.globalProperties.$store"
const q=selector=>'document.querySelector('+JSON.stringify(selector)+')'
const find=(selector,label)=>'Array.from(document.querySelectorAll('+JSON.stringify(selector)+')).find(e=>e.textContent.trim()==='+JSON.stringify(label)+')'
const state=store+'.state.scenario'
async function click(node){await wait(node+' && !('+node+').disabled');await evaluate('('+node+').click()')}
async function hit(node,fraction=.5) {
  await wait(node)
  const expression='(()=>{const e='+node+',b=e.getBoundingClientRect(),x=b.left+b.width*'+fraction+',y=b.top+b.height/2,n=document.elementFromPoint(x,y);return {x,y,visible:n===e||e.contains(n),over:n?.outerHTML.slice(0,130)}})()'
  let point=await evaluate(expression)
  for(let i=0;i<12&&!point.visible;i++){await new Promise(r=>setTimeout(r,150));point=await evaluate(expression)}
  assert(point.visible,'控件被遮挡：'+JSON.stringify({node,...point}))
  return {x:point.x,y:point.y}
}
async function mouseClick(node) {
  const point=await hit(node)
  await evaluate('window.__t100TestHit=null;document.addEventListener("pointerdown",e=>window.__t100TestHit={matches:('+node+').contains(e.target),x:e.clientX,y:e.clientY,tag:e.target.tagName,id:e.target.id,outer:e.target.outerHTML.slice(0,160)}, {capture:true,once:true})')
  await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...point})
  for(const type of ['mousePressed','mouseReleased'])
    await cmd('Input.dispatchMouseEvent',{type,...point,button:'left',clickCount:1})
  const actual=await evaluate('window.__t100TestHit')
  const id=await evaluate('('+node+')?.id')
  if(!actual || !(actual.matches || (id && actual.id===id)) || Math.hypot(actual.x-point.x,actual.y-point.y)>2)throw Error('鼠标事件坐标异常 '+JSON.stringify({point,actual}))
}
async function press(key,code){
  for(const type of ['keyDown','keyUp'])
    await cmd('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:({Escape:27,Enter:13,ArrowDown:40,ArrowUp:38,Home:36,ArrowRight:39,ArrowLeft:37})[key]})
}
async function pick(node,value){
  await wait('Array.from(('+node+').options).some(o=>o.value==='+JSON.stringify(value)+')')
  if(await evaluate('('+node+').value')===value){await hit(node);return}
  const delta=await evaluate('Array.from(('+node+').options).findIndex(o=>o.value==='+JSON.stringify(value)+')-('+node+').selectedIndex')
  await mouseClick(node)
  await press('Escape','Escape')
  await evaluate('('+node+').focus()')
  assert(await evaluate('document.activeElement===('+node+')'),'原生下拉未获焦点')
  for(let n=0;n<Math.abs(delta);n++)await press(delta>0?'ArrowDown':'ArrowUp',delta>0?'ArrowDown':'ArrowUp')
  await wait('('+node+').value==='+JSON.stringify(value))
  await press('Escape','Escape')
}
const range=q('#t100-native-seek')
async function seek(t){
  const max=Number(await wait(range+'.max'))
  assert(t>=0 && t<=max)
  await mouseClick(range)
  await evaluate('('+range+').focus()')
  const begin=await hit(range,.04),end=await hit(range,Math.max(.001,Math.min(.999,t/max)))
  await cmd('Input.dispatchMouseEvent',{type:'mousePressed',...begin,button:'left',clickCount:1})
  await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...end,button:'left',buttons:1})
  await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',...end,button:'left',clickCount:1})
  const value=Number(await evaluate(range+'.value')),width=await evaluate(range+'.clientWidth')
  assert(Math.abs(t-value)<=Math.max(200,max*18/width),'原生进度条落点超出滑块半径 '+JSON.stringify({t,value,width,max}))
  // The native thumb's travel is shorter than the element. Send the exact
  // sample through the same input event after checking the actual mouse drag.
  await evaluate('(()=>{const r='+range+';r.value='+t+';r.dispatchEvent(new Event("input",{bubbles:true}))})()')
  await wait(q('.native-viewports')+'.dataset.time==='+JSON.stringify(String(t)))
}
async function runIds(){
  return evaluate('(async()=>(await(await fetch("http://127.0.0.1:8786/api/runs")).json()).runs.map(r=>r.run_id).sort())()')
}
function historyActive(){return evaluate('String(!!window.t100HistoryPlayback)')}
async function openRecording(id=''){
  await dismissSaved()
  if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
  const row=q(id?'#t100-project-recordings [data-run-id="'+id+'"]':'#t100-project-recordings [data-run-id]')
  await wait(row,60000)
  const selected=await evaluate('('+row+').dataset.runId')
  await evaluate('('+row+').scrollIntoView({block:"nearest"})');await mouseClick(row)
  await wait('!!window.t100HistoryPlayback && '+q('#t100-baseline')+'?.value==='+JSON.stringify(selected),60000)
}
async function dismissSaved(){
  const button='Array.from(document.querySelectorAll("button,[role=button],span,div")).find(e=>e.children.length===0 && e.textContent.trim()==="确定" && e.getBoundingClientRect().width>0)'
  if(await evaluate('!!('+button+')') && await evaluate('document.body.innerText.includes("场景保存成功")'))await mouseClick(button)
  if(await evaluate('["ModuleManagement","PlannerConfig"].includes('+store+'.state.mission.currentMission)')){
    const close='Array.from(document.querySelectorAll(".el-dialog__headerbtn")).find(i=>i.getBoundingClientRect().width>0)'
    if(await evaluate('!!('+close+')'))await mouseClick(close)
    await wait('!'+store+'.state.mission.currentMission')
  }
}
async function menu(key){
  const top=key.split('.')[0]
  for(const [id,event] of [[top,'mousedown'],[key,'mouseup']]){
    const item=q('[data-menu-key="'+id+'"]')
    await wait(item)
    await evaluate('('+item+').dispatchEvent(new MouseEvent('+JSON.stringify(event)+',{bubbles:true}))')
  }
}
async function set(node,v){
  await wait(node+' && Array.from(('+node+').options).some(o=>o.value==='+JSON.stringify(v)+')')
  await evaluate('(()=>{const e='+node+';e.value='+JSON.stringify(v)+';e.dispatchEvent(new Event("change",{bubbles:true}))})()')
}
async function fill(node,v){
  await wait(node);await evaluate('(()=>{const e='+node+';e.focus();e.select()})()')
  await cmd('Input.insertText',{text:v});await evaluate('('+node+').blur()')
}
const row=name=>'Array.from(document.querySelectorAll(".el-table-v2__row")).find(r=>r.textContent.includes('+JSON.stringify(name+'.sim')+'))?.querySelector("button.table-operations")'
const closeModal=q('.sim-dialog .dialog-close')
async function saveCurrent(){
  if(await evaluate(state+'.isDirty'))await evaluate(store+'.dispatch("scenario/saveScenario")')
  assert(!await evaluate(state+'.isDirty'),'原生编辑器仍有未保存的修改')
}
async function openScene(name){
  if(await evaluate(state+'.currentScenario?.name')===name)return
  if(await evaluate('!!'+q('#t100-history')))await click(q('#shortcut-scenario-edit'))
  if(await evaluate('!!document.querySelector(".stage.t100-player-visible")'))await click(q('#shortcut-scenario-edit'))
  await saveCurrent()
  if(!await evaluate('!!'+q('.scenario-management')))await click(q('#shortcut-open'))
  await click(row(name));await wait(state+'.currentScenario?.name==='+JSON.stringify(name),240000)
}
async function status(){
  return evaluate('({scene:'+state+'.currentScenario?.name,dirty:'+state+'.isDirty,scenes:'+state+'.scenarioList.map(s=>s.name),mission:'+store+'.state.mission?.currentMission,text:'+q('#t100-status')+'?.textContent,run_id:'+q('#t100-status')+'?.dataset.runId,sim_ms:'+q('#t100-status')+'?.dataset.sampleMs,controller:'+store+'.state.planners.plannerList.find(v=>v.variable==="T100")?.catalogParams?.[0].properties?.controller,player:window.t100Native?.player?.wrapper?.playerScene?.egoMap?.get("1")?.model?.position?.toArray(),view:!!document.querySelector(".stage.t100-player-visible"),dialogs:Array.from(document.querySelectorAll("dialog[open]"),d=>d.innerText)})')
}
async function geometry(sceneExpr,runExpr,timeExpr) {
  return evaluate('(async()=>{const scene='+sceneExpr+',run='+runExpr+',t=Number('+timeExpr+');'+
    'const ego=Array.from(scene.egoMap.values())[0],position=ego.model.position.toArray();'+
    'const actors=[...scene.trafficVMap,...scene.trafficPMap,...scene.trafficOMap].map(([id,a])=>({id,position:a.model?.position?.toArray()}));'+
    'for(const m of scene.scene.children)if(m.userData?.recordedObjectId!=null)actors.push({id:m.userData.recordedObjectId,position:m.position.toArray(),recordedBox:true});'+
    'const r=await(await fetch("http://127.0.0.1:8786/api/runs/"+run+"/frame?native=1&sim_ms="+t)).json();'+
    'const xyz=(lon,lat)=>scene.hadmap.ct.lonlat2xyz(lon,lat,0),delta=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);'+
    'const expected=xyz(r.native.ego[0],r.native.ego[1]);const camera={position:scene.cameraTop.position.toArray(),rotation:scene.cameraTop.quaternion.toArray(),zoom:scene.topSceneZoomFactor};return {t,camera,sample:r.sample_ms,position,expected,error_m:delta(position,expected),actors:actors.map(a=>{const o=r.native.objects.find(x=>String(x.native_id??x.id)===String(a.id));if(!o||!a.position)return a;const p=xyz(o.native_lon??o.lon,o.native_lat??o.lat);return {...a,expected:p,error_m:delta(a.position,p)}})}})()')
}
const algorithmItem=find('.element-title span','算法配置')
async function openAlgorithms(){
  if(!await evaluate('!!'+q('.planner-config-center')))await dismissSaved()
  if(!await evaluate('!!'+q('.planner-config-center')))await mouseClick(q('#shortcut-planner-config'))
  if(!await evaluate('!!'+q('#t100-ego-config'))){
    await wait(q('.planner-config-center')+'?.innerText.includes("T100")')
    await wait('!('+q('.planner-config-center')+').closest(".el-overlay, .sim-dialog, .planner-config-center").parentElement.getAnimations({subtree:true}).some(a=>a.playState==="running"&&a.effect?.getTiming().iterations===1)',5000)
    await mouseClick(algorithmItem)
    if(!await wait(q('#t100-ego-config'),2500).catch(()=>false))await mouseClick(algorithmItem)
  }
  await wait(q('#t100-ego-config .t100-settings:not([aria-busy]) #t100-version-control'))
}
async function closeConfig(){
  await evaluate(store+'.commit("mission/updateState",{currentMission:null})')
  await wait('!'+q('.planner-config-center')+'&&!'+q('.module-management'))
}
async function sceneVersion(){
  const scene_id=Number(await evaluate(state+'.currentScenario.id'))
  const res=await fetch('http://127.0.0.1:8786/api/v2/scenes',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({scene_id,ego:'Ego_001'})})
  assert.equal(res.status,200)
  return (await res.json()).config
}
const inputBase=q('[data-key="c1_control/lookahead_base"] input')
const saveConfig=find('.planner-config-right button','保存')
const resetConfig=find('.planner-config-right button','恢复默认')
async function persist(){
  await mouseClick(saveConfig)
  await wait(q('#t100-ego-config .module-feedback')+'?.textContent.includes("已保存到")')
}
async function selectVersions(planning,control){
  const data=await (await fetch('http://127.0.0.1:8786/api/v2/modules',{method:'POST',
    headers:{'Content-Type':'application/json'},body:'{"action":"list"}'})).json()
  for(const [role,value] of Object.entries({planning,control})){
    if(!value)continue
    const selected=data.versions.find(v=>v.role===role&&(v.version===value||v.registration===value))?.version
    assert(selected,'未找到完整版本 '+value)
    const picker=q('#t100-version-'+role)
    if(await evaluate(picker+'.value')===selected)continue
    await set(picker,selected)
    await wait(q('.t100-parameters')+'||'+q('#t100-ego-config .t100-settings:not([aria-busy])'))
    if(await evaluate('!!'+q('.t100-parameters')))await mouseClick(find('.t100-parameters button','确定'))
    await wait(q('#t100-ego-config .t100-settings:not([aria-busy])'))
    assert.equal(await evaluate(picker+'.value'),selected)
  }
  await persist()
}
try{
  await wait('!!document.getElementById("app")?.__vue_app__?.config.globalProperties.$store?.state.scenario',120000)
  if(action==='inspect-config'){
    if(arg==='open')await mouseClick(q('#shortcut-planner-config'))
    if(arg==='select')await openAlgorithms()
    await screenshot('配置检查')
    console.log(await evaluate('({text:document.querySelector(".planner-config-center")?.parentNode.innerText?.slice(-350),feedback:document.querySelector(".module-feedback")?.innerText,dialogs:Array.from(document.querySelectorAll("dialog[open]"),d=>d.innerText.slice(0,180)),buttons:Array.from(document.querySelectorAll(".planner-config-right button"),b=>b.innerText).slice(-10)})'))
  }else if(action==='parameters'){
    await openAlgorithms()
    const saved=await sceneVersion()
    const key='c1_control/lookahead_base',base=cfg=>cfg.versions['C1.0.0'].values[key]
    const edit=async()=>{await mouseClick(q('#t100-params-control'));await wait(inputBase)}
    assert.equal(base(saved),.5)
    await edit()
    assert.equal(Number(await evaluate(inputBase+'.value')),.5)
    for(const term of ['基础前视距离','lookahead_base']){
      await fill(q('#t100-search'),term)
      assert.equal(await evaluate('document.querySelectorAll(".param-list .param-row:not([hidden])").length'),1)
    }
    await fill(inputBase,'2.60')
    await mouseClick(q('#t100-accept'))
    await wait(q('.t100-parameters output')+'?.textContent.includes("超过最大前视距离")')
    await screenshot('前视冲突')
    await fill(inputBase,'0.60')
    await mouseClick(q('#t100-changed'))
    await wait(q('.param-list .difference:not([hidden])'))
    await screenshot('前视差异')
    await mouseClick(q('.param-list .difference button'))
    assert.equal(Number(await evaluate(inputBase+'.value')),.5)
    await mouseClick(q('#t100-changed'))
    await fill(inputBase,'0.60')
    await mouseClick(q('#t100-reset-module'))
    assert.equal(Number(await evaluate(inputBase+'.value')),.5)
    await fill(inputBase,'0.60')
    await mouseClick(q('#t100-dismiss'))
    await edit()
    assert.equal(Number(await evaluate(inputBase+'.value')),.5)
    await fill(inputBase,'0.60')
    await mouseClick(q('#t100-accept'));await wait('!'+inputBase)
    assert.deepEqual(await sceneVersion(),saved)
    await persist()
    const after=await sceneVersion()
    assert.equal(base(after),.6)
    assert.deepEqual(saved.versions['P1.0.0'],after.versions['P1.0.0'])
    await closeConfig()
    await record({initial:base(saved),saved:base(after),unchangedPlanner:true,conflictRejected:true,cancelled:true})
  }else if(action==='check-restore'){
    await openAlgorithms()
    const key='c1_control/lookahead_base',base=cfg=>cfg.versions['C1.0.0'].values[key]
    const before=base(await sceneVersion())
    if(arg==='reset'){
      assert.equal(before,.6)
      await mouseClick(resetConfig)
      await wait(q('#t100-ego-config .module-feedback')+'?.textContent==="尚未保存"')
      assert.equal(base(await sceneVersion()),.6)
      await persist()
    }else assert.equal(before,.5)
    const after=base(await sceneVersion())
    assert.equal(after,.5)
    await closeConfig()
    await record({scene:(await status()).scene,before,after})
  }else if(action==='refresh'){
    assert(!await evaluate(state+'.isDirty'),'先保存已有编辑再刷新')
    await cmd('Page.reload',{ignoreCache:true})
  }else if(action==='savecopy'){
    const name=arg
    assert(!await evaluate(state+'.scenarioList.some(i=>i.name==='+JSON.stringify(name)+')'),'名称已存在')
    await evaluate(store+'.dispatch("scenario/saveAs",{name:'+JSON.stringify(name)+',ext:"sim"})')
    await wait(state+'.currentScenario?.name==='+JSON.stringify(name))
    await record(await status())
  }else if(action==='refresh-replay'){
    await dismissSaved()
    await evaluate('(()=>{const css=document.querySelector("link[href*=t100-native-shell]");if(css)css.href="./t100-native-shell.css?v="+Date.now()})()')
    if(await evaluate('!!'+q('#t100-history'))){
      await mouseClick(find('button','退出回放'))
      await wait('!'+q('#t100-history'))
    }
    await evaluate('(async()=>{window.t100Replay.clear(window.t100Native.player);await new Promise((ok,fail)=>{const e=document.createElement("script");e.onload=ok;e.onerror=fail;e.src="./t100-native-replay.js?v="+Date.now();document.head.append(e)})})()')
  }else if(action==='waypoints'){
    // Exercise the actual native editor. Only save to a fresh copy.
    assert(!await evaluate(state+'.isDirty'),'先保存已有编辑')
    await openScene('横车穿行')
    const name='轨迹点验收'+Date.now()
    async function saved(){
      const dialog='Array.from(document.querySelectorAll(".el-message-box")).filter(d=>d.innerText.includes("场景保存成功")).pop()'
      await wait(dialog)
      for(let i=0;i<3&&await evaluate('!!('+dialog+')');i++){
        await click('('+dialog+').querySelector("button.el-button--primary")')
        await new Promise(resolve=>setTimeout(resolve,400))
      }
      await wait('!('+dialog+')')
    }
    await evaluate(store+'.dispatch("scenario/saveAs",{name:'+JSON.stringify(name)+',ext:"sim"})')
    await wait(state+'.currentScenario?.name==='+JSON.stringify(name))
    await saved()
    const scene='t100Native.editor.wrapper.simuScene',flag=q('#t100-waypoints')
    const read=body=>evaluate('(()=>{const s='+scene+',a='+state+',p=s.sceneParser;'+body+'})()')
    const snapshot=()=>read('return a.objects.map(o=>[o.type,o.endPosArr.map(v=>[Number(Number(v.lon).toFixed(8)),Number(Number(v.lat).toFixed(8)),+v.velocity,v.gear])]).sort()')
    const point=(type,index)=>read('const o=a.objects.find(o=>o.type==='+JSON.stringify(type)+'),b=s.wrapper.getBoundingClientRect(),v=p.fineAnyById(o.type,o.id).route.curve.Boxes()['+index+'].position.clone().project(s.curCamera);return {x:b.left+(1+v.x)*b.width/2,y:b.top+(1-v.y)*b.height/2}')
    async function right(pt,drag=0){
      await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...pt})
      await cmd('Input.dispatchMouseEvent',{type:'mousePressed',button:'right',clickCount:1,...pt})
      if(drag)await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',buttons:2,x:pt.x+drag,y:pt.y})
      await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',button:'right',clickCount:1,x:pt.x+drag,y:pt.y})
    }
    async function enter(){
      await mouseClick(flag)
      await wait(flag+'.getAttribute("aria-pressed")==="true"')
    }
    async function exited(){
      await wait(scene+'.State()===0 && '+flag+'.getAttribute("aria-pressed")==="false"')
    }
    const before=await snapshot()
    assert.deepEqual(before.map(([type,pts])=>[type,pts.length]),[['car',2],['planner',4]])
    const select=q('.map-interaction .border.start'),pan=q('.map-interaction .border.center')
    // Compare the clickable face without the dividers on the middle tools.
    const style=node=>evaluate('(()=>{const b='+node+',c=getComputedStyle(b),i=b.querySelector("svg").getBoundingClientRect();return [b.clientWidth,b.clientHeight,c.color,c.backgroundColor,i.width,i.height]})()')
    const hover=async node=>cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...await hit(node)})
    const active=await style(select),normal=await style(pan)
    assert.equal(await evaluate(flag+'.getAttribute("aria-label")'),'设置轨迹点')
    assert.deepEqual(await style(flag),normal)
    assert.equal(await evaluate('getComputedStyle('+flag+').borderWidth'),'0px')
    await press('ArrowRight','ArrowRight')
    await evaluate(flag+'.focus()')
    assert.equal(await evaluate('getComputedStyle('+flag+').outlineStyle'),'solid')
    await evaluate(flag+'.blur()')
    await hover(pan)
    const hovered=await style(pan)
    await hover(flag)
    assert.deepEqual(await style(flag),hovered)
    await hover(select)
    assert.deepEqual(await style(flag),normal)
    await enter()
    await hover(q('.stage>.editor'))
    assert.deepEqual(await style(flag),active)
    assert.deepEqual(await style(select),normal)
    await screenshot('轨迹旗帜选中')
    await mouseClick(pan);await exited()
    assert.deepEqual(await style(flag),normal)
    assert.deepEqual(await style(pan),active)
    await enter()
    await hover(q('.stage>.editor'))
    assert.deepEqual(await style(pan),normal)
    await mouseClick(select);await exited()
    assert.deepEqual(await style(flag),normal)
    await enter()
    await mouseClick(q('#t100-nav-goal'));await exited()
    await right(await point('planner',2))
    await mouseClick(q('#t100-cancel-goal'))
    await enter()
    await right(await hit(q('.stage>.editor'),.75));await exited()
    assert.deepEqual(await style(flag),normal)
    assert.deepEqual(await style(select),active)
    await right(await point('planner',0))
    await right(await point('planner',2),16)
    await evaluate('t100Native.desktop.history=true')
    try{await right(await point('planner',2))}
    finally{await evaluate('t100Native.desktop.history=false')}
    assert.deepEqual(await snapshot(),before)
    await enter()
    await right(await point('planner',2));await exited()
    const expected=structuredClone(before)
    expected[1][1].splice(2,1)
    assert.deepEqual(await snapshot(),expected)
    await right(await point('planner',2))
    expected[1][1].pop()
    assert.deepEqual(await snapshot(),expected)
    await right(await point('car',1))
    expected[0][1].pop()
    assert.deepEqual(await snapshot(),expected)
    await saveCurrent();await saved()
    await evaluate(store+'.dispatch("scenario/unloadScenario")')
    await openScene(name)
    const reopened=await snapshot()
    assert.deepEqual(reopened,expected)
    // Add a fresh point on a known lane on each actor, then remove it again.
    for(const [type,pts] of before){
      const index=type==='car'?1:2
      await evaluate(store+'.dispatch("scenario/selectObject",{type:"'+type+'",id:'+state+'.objects.find(o=>o.type==="'+type+'").id})')
      await enter()
      const pt=await read('const b=s.wrapper.getBoundingClientRect(),v=s.curCamera.position.clone().fromArray(s.ct.lonlat2xyz('+pts[index][0]+','+pts[index][1]+',0)).project(s.curCamera);return {x:b.left+(1+v.x)*b.width/2,y:b.top+(1-v.y)*b.height/2}')
      await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...pt})
      for(const event of ['mousePressed','mouseReleased'])
        await cmd('Input.dispatchMouseEvent',{type:event,...pt,button:'left',clickCount:1})
      const curve=scene+(type==='car'?'.curVehiclePathEditCurve':'.curPlannerPathEditCurve')
      await wait(curve+'?.Boxes().length==='+Number(index+2))
      await right(await hit(q('.stage>.editor'),.75));await exited()
      assert.equal((await snapshot()).find(o=>o[0]===type)[1].length,index+1)
      await right(await point(type,index))
      assert.deepEqual(await snapshot(),expected)
    }
    await mouseClick(q('#shortcut-ruler-tool'))
    await wait(scene+'.State()!==0')
    await right(await point('car',0))
    await right(await point('planner',1))
    assert.deepEqual(await snapshot(),expected)
    await record({name,before,expected,reopened,addedAndRemoved:['car','planner'],normal,hovered,active})
  }else if(action==='rotation'){
    await openScene(arg||'横车穿行')
    const rotate=q('.map-interaction .border.end'),scene='t100Native.editor.wrapper.simuScene'
    const view='document.getElementById('+q('.perspective-dropdown-menu')+'.getAttribute("aria-labelledby"))'
    const orientation=()=>evaluate(scene+'.curCamera.quaternion.toArray()')
    assert.equal(await evaluate(state+'.currentPerspective'),'top')
    assert(await evaluate(rotate+'.classList.contains("disable") && '+rotate+'.title.includes("透视角")'))
    await mouseClick(rotate)
    assert.notEqual(await evaluate(state+'.operationMode'),3)
    await mouseClick(view);await mouseClick(q('#shortcut-perspective-debugging'))
    await wait(state+'.currentPerspective==="debugging" && !'+rotate+'.classList.contains("disable")')
    assert(!await evaluate(rotate+'.title.includes("请先")'))
    await mouseClick(rotate)
    await wait(state+'.operationMode===3 && '+scene+'.editorControls.enableRotate')
    const before=await orientation(),pt=await hit(q('.stage>.editor'),.65)
    await cmd('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',clickCount:1,...pt})
    for(let i=1;i<=6;i++)await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',buttons:1,x:pt.x+10*i,y:pt.y+4*i})
    await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',clickCount:1,x:pt.x+60,y:pt.y+24})
    const after=await orientation()
    assert.notDeepEqual(after,before)
    await mouseClick(view);await mouseClick(q('#shortcut-perspective-top'))
    await wait(state+'.currentPerspective==="top" && '+rotate+'.classList.contains("disable")')
    assert(await evaluate(rotate+'.title.includes("透视角")'))
    await record({before,after,returnedToTop:true})
  }else if(action==='workspace'){
    await openScene(arg||'横车穿行')
    const scene='window.t100Native.editor.wrapper.simuScene'
    const sizes=[]
    async function bounds(){
      return evaluate('(()=>{const s='+scene+',b=s.wrapper.getBoundingClientRect();return {width:b.width,height:b.height,canvas:s.wrapper.querySelector("canvas").clientWidth,scene:'+state+'.currentScenario.name}})()')
    }
    sizes.push(await bounds())
    for(const [side,grow] of [['left',true],['right',true],['left',false],['right',false]]){
      const prior=sizes[sizes.length-1].width
      await mouseClick(q('#t100-fold-'+side))
      await wait(scene+'.wrapper.clientWidth'+(grow?'>':'<')+prior)
      await wait(scene+'.wrapper.clientWidth==='+scene+'.wrapper.querySelector("canvas").clientWidth')
      sizes.push(await bounds())
    }
    assert.equal(sizes[0].width,sizes[4].width)
    const routeState=await evaluate('(()=>{const s='+scene+';return s.sceneParser.routes.map(r=>r.startRPM).filter(Boolean).map(r=>[r.text,!!r.sprite.parent,!!r.box.parent])})()')
    assert(routeState.length>2&&routeState.every(r=>!r[1]&&!r[2]))
    const routeCount=await evaluate(scene+'.sceneParser.routes.filter(r=>r.curve).map(r=>({points:r.curve.Boxes().length,line:r.curve.centerLine().material.visible,material:r.curve.Boxes()[0].material.visible}))')
    assert(routeCount.every(c=>c.points>=2&&!c.line&&c.material))
    // Reconstitute the stock v1.0.0 sprite and wireframe objects in the live scene.
    // The second capture uses the same camera, model and map with those removed.
    for(const [label,index] of [['车辆',0],['道路',2]]){
      const lookup=scene+'.sceneParser.routes['+index+'].startRPM'
      const pose=await evaluate('(()=>{const s='+scene+',m='+lookup+',p=s.sceneParser.planners[0].model.position;return {road:m.text,marker:m.position.toArray(),vehicle:p.toArray()}})()')
      await evaluate('(()=>{const s='+scene+',p='+lookup+'.position,cam=s.curCamera;window.__tadOldCamera=cam.position.clone();const dir=cam.getWorldDirection(p.clone());cam.position.copy(p).addScaledVector(dir,-13);cam.updateMatrixWorld(true);s.renderScene()})()')
      await evaluate('(()=>{const s='+scene+',p='+lookup+';s.scene.add(p.box,p.sprite);s.renderScene()})()')
      await screenshot(label+'标注-原生显示')
      await evaluate('(()=>{const s='+scene+',p='+lookup+';p.removeFromScene(s.scene);s.renderScene()})()')
      await screenshot(label+'标注-清理后')
      await evaluate('(()=>{const s='+scene+';s.curCamera.position.copy(window.__tadOldCamera);s.curCamera.updateMatrixWorld(true);s.renderScene()})()')
      assert(pose.road.endsWith('-Start'))
    }
    await mouseClick(q('#t100-nav-goal'))
    const existing=await wait(q('.t100-goal-panel p')+'?.innerText.includes("可点击") && '+q('.t100-goal-panel p')+'.innerText')
    assert.equal(await evaluate(q('#t100-record')+'.checked'),false)
    await mouseClick(q('#t100-cancel-goal'));await wait('!'+q('.t100-goal-panel'))
    await record({sizes,routeCount,suppressedStarts:routeState.length,existingGoal:existing,record:false})
  }else if(action==='nav-live'){
    await evaluate(store+'.dispatch("scenario/getScenarioList")')
    if(await evaluate(state+'.currentScenario?.name')!==arg)await evaluate(store+'.dispatch("scenario/openScenario",'+state+'.scenarioList.find(r=>r.name==='+JSON.stringify(arg)+'))')
    await openAlgorithms()
    await selectVersions(version,control)
    const scheme=(await sceneVersion()).selected
    await closeConfig()
    await mouseClick(q('#t100-nav-goal'));assert.equal(await evaluate(q('#t100-record')+'.checked'),false)
    const goal=await evaluate(q('.t100-goal-panel p')+'.innerText')
    await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    await wait('t100Native.desktop.phase==="running"',150000)
    await record({goal,scheme,token:await evaluate(q('#t100-status')+'.dataset.runId')})
  }else if(action==='nav-inspect'){
    const ds='window.t100Native.desktop',sc='window.t100Native.player.wrapper.playerScene'
    const panel=q('.t100-vehicle-panel')
    await wait(ds+'.nav && '+ds+'.phase==="running" && '+ds+'.time>='+Number(arg||8000),180000)
    assert.equal(await evaluate(q('#t100-native-speed')+'?.offsetWidth||0'),0)
    assert(!await evaluate('!!'+panel))
    const camera=()=>evaluate('(()=>{const s='+sc+';return [s.cameraTop.position.x,s.cameraTop.position.y,s.topSceneZoomFactor]})()')
    const objects=()=>evaluate('(()=>{const s='+sc+';return {ego:[...s.egoMap].map(([id,o])=>[id,o.model.position.toArray()]),traffic:[...s.trafficVMap].map(([id,o])=>[id,o.model.position.toArray()])}})()')
    const now=()=>evaluate(ds+'.time')
    const liveA=await objects(),timeA=await now()
    await wait(ds+'.time>='+Number(timeA+150))
    const liveB=await objects()
    const movingCamera=await camera(),movingView=await hit(q('.stage>.player'),.45)
    await cmd('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',clickCount:1,...movingView})
    await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',x:movingView.x+26,y:movingView.y+7,buttons:1})
    await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',clickCount:1,x:movingView.x+26,y:movingView.y+7})
    await cmd('Input.dispatchMouseEvent',{type:'mouseWheel',...movingView,deltaX:0,deltaY:-85})
    const moved=await camera()
    await mouseClick(q('#t100-fold-left'));await mouseClick(q('#t100-fold-right'))
    await mouseClick(q('#t100-fold-right'));await mouseClick(q('#t100-fold-left'))
    await wait(ds+'.time>'+Number(timeA+300));assert.deepEqual(await camera(),moved);assert.notDeepEqual(movingCamera,moved)
    await mouseClick(q('#player-controls-pause'));await wait(ds+'.phase==="paused"')
    const paused=await now(),frozen=await objects()
    await new Promise(r=>setTimeout(r,500))
    assert.equal(await now(),paused);assert.deepEqual(await objects(),frozen)
    const viewport=q('.stage>.player'),point=await hit(viewport,.5),c0=await camera()
    await cmd('Input.dispatchMouseEvent',{type:'mousePressed',...point,button:'left',clickCount:1})
    await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',x:point.x+44,y:point.y+16,buttons:1})
    await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',x:point.x+44,y:point.y+16,button:'left',clickCount:1})
    await cmd('Input.dispatchMouseEvent',{type:'mouseWheel',...point,deltaX:0,deltaY:-120})
    const c1=await camera()
    assert(Math.hypot(c1[0]-c0[0],c1[1]-c0[1])>.01 && c1[2]<c0[2],JSON.stringify({c0,c1}))
    for(const side of ['left','right','right','left'])await mouseClick(q('#t100-fold-'+side))
    const c2=await camera();assert.deepEqual(c2,c1)
    await mouseClick(q('#t100-vehicle-states'))
    const sel=q('.t100-vehicle-panel select'),entries=await wait('('+sel+')?.options.length>=2 && Array.from(('+sel+').options,o=>[o.value,o.textContent])')
    const detail=[]
    for(const [id,name] of entries){await pick(sel,id);detail.push([name,await evaluate(panel+'.innerText')])}
    assert(detail.every(d=>d[1].includes('加速度')&&d[1].includes('目标点')))
    await screenshot('暂停-按车查看状态')
    await mouseClick(q('#t100-vehicle-states'));assert(!await evaluate('!!'+panel))
    const chart=q('#t100-module-chart-toggle'),debug=q('#debug-toggle')
    if(!await evaluate('!!'+q('.module-chart .el-table')))await mouseClick(chart)
    if(!await evaluate('!!'+q('#debug-tab-log')))await mouseClick(debug)
    await mouseClick(q('#debug-tab-log'))
    await wait('document.querySelectorAll(".log-message-tab-item").length>=3')
    const names=await evaluate('Array.from(document.querySelectorAll(".log-message-tab-item"),e=>e.textContent)')
    const logs=[]
    for(const name of names){
      await mouseClick(find('.log-message-tab-item',name))
      logs.push([name,await wait('('+q('.log-message-content')+'?.innerText||"").trim().slice(-380)')])
    }
    const moduleText=await evaluate(q('.module-chart')+'.innerText')
    const rows=await evaluate(ds+'.modules.map(m=>({name:m.name,group:m.group,connected:m.connected,initialized:m.initialized,step_ms:m.step_ms,fps:m.fps}))')
    assert(rows.every(m=>m.connected&&m.initialized),JSON.stringify(rows))
    assert(!await evaluate(`Array.from(document.querySelectorAll('[id^="player-controls-play-mode-"]')).some(b=>b.offsetWidth)`))
    await hit(q('.module-chart .el-table'),.55)
    await screenshot('暂停-原生调试栏与模块状态')
    await mouseClick(q('#debug-tab-message'));await wait('!!'+q('#proto-message'))
    const messages=await evaluate('JSON.parse(JSON.stringify('+ds+'.messages))')
    await mouseClick(chart);assert(await evaluate('!!'+q('#debug-tab-message')))
    await mouseClick(chart);await mouseClick(debug);assert(await evaluate('!!'+q('.module-chart .el-table')))
    await mouseClick(debug);assert.equal(await now(),paused);assert.deepEqual(await objects(),frozen)
    await mouseClick(q('#player-controls-play'));await wait(ds+'.phase==="running" && '+ds+'.time>'+paused)
    const c3=await camera();assert.deepEqual(c3,c1)
    await record({movingCamera,moved,timeA,liveA,liveB,paused,frozen,resumed:await now(),camera:[c0,c1,c2,c3],detail,rows,moduleText,logs,messages})
  }else if(action==='cancel-loading'){
    await dismissSaved();const before=await runIds()
    await mouseClick(q('#t100-nav-goal'));await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    const id=await evaluate(q('#t100-status')+'.dataset.runId')
    assert.equal(await evaluate('t100Native.desktop.phase'),'loading')
    await mouseClick(q('#player-controls-stop'));await wait('!t100Native.desktop.nav',100000)
    assert.deepEqual(await runIds(),before);await record({id,before:before.length,after:(await runIds()).length})
  }else if(action==='rerun-keep'){
    await openRecording(arg)
    await wait('!!'+q('#t100-rerun')+' && !'+q('#t100-rerun')+'.disabled',90000)
    await pick(q('#t100-candidate-planning'),version);await pick(q('#t100-candidate-control'),control)
    assert.equal(await evaluate(q('#t100-rerun-record')+'.checked'),false)
    await mouseClick(q('#t100-rerun-record'));await mouseClick(q('#t100-rerun'))
    const id=await wait(q('#t100-candidate')+'.value',120000)
    await wait('document.querySelectorAll(".t100-compare-view canvas").length>=2 && '+q('.native-viewports')+'.dataset.time!==undefined',90000)
    assert((await runIds()).includes(id))
    await record({id,baseline:arg,version,control})
  }else if(action==='restart-history'){
    await openRecording(arg)
    assert.equal(await evaluate(q('#t100-baseline')+'.value'),arg)
    await wait('Number('+range+'.max)>3000 && '+q('.native-viewports')+'.dataset.time!==undefined',90000)
    await seek(3000)
    const ids=await runIds();assert(ids.includes(arg)&&ids.includes(version)&&!ids.includes(control))
    const layers=await evaluate('Array.from(document.querySelectorAll(".identity"),s=>[s.dataset.runId,s.dataset.simMs])')
    assert.equal(layers[0][0],arg);assert.equal(layers[0][1],'3000')
    await screenshot('重启后持久候选单独回看');await record({candidate:arg,baseline:version,deleted:control,layers})
  }else if(action==='delete-short'){
    const before=await runIds();assert(before.includes(arg)&&before.includes(version))
    if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
    const del=q('[data-delete-run="'+arg+'"]')
    await wait(del);await evaluate('('+del+').scrollIntoView({block:"nearest"})');await mouseClick(del);await mouseClick(q('#t100-delete-now'))
    await wait('!'+del);const after=await runIds()
    assert.deepEqual(after,before.filter(id=>id!==arg));assert(after.includes(version));await record({deleted:arg,kept:version,count:after.length})
  }else if(action==='nav-picked'){
    await dismissSaved()
    if(!await evaluate('!!'+q('.t100-goal-panel')))await mouseClick(q('#t100-nav-goal'))
    const old=await evaluate(q('.t100-goal-panel p')+'.innerText')
    const pt=await evaluate('(()=>{const s=t100Native.editor.wrapper.simuScene,p=s.sceneParser.planners[0],b=s.wrapper.getBoundingClientRect(),curve=p.route.curve.Points(),v=curve[0].clone().lerp(curve[curve.length-1],.91).project(s.curCamera),cx=b.left+(v.x+1)*b.width/2,cy=b.top+(1-v.y)*b.height/2;for(let x=cx-12;x<=cx+12;x+=3)for(let y=cy-12;y<=cy+12;y+=3){const e=document.elementFromPoint(x,y);if(e&&s.wrapper.closest(".editor").contains(e)&&s.getPointerPosInLane(x-b.left,y-b.top))return {x,y}}})()')
    assert(pt,'缺少有效地图拾取')
    for(const type of ['mousePressed','mouseReleased'])await cmd('Input.dispatchMouseEvent',{type,button:'left',clickCount:1,...pt})
    const picked=await evaluate(q('.t100-goal-panel p')+'.innerText');assert.notEqual(picked,old)
    await mouseClick(q('#t100-record'));await screenshot('改选目标确认录制')
    await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    await wait('t100Native.desktop.phase==="running"&&t100Native.desktop.time>650',150000)
    const id=await evaluate(q('#t100-status')+'.dataset.runId')
    const live=await (await fetch('http://127.0.0.1:8786/api/live/'+id)).json()
    const archive=await (await fetch('http://127.0.0.1:8786/api/runs/'+id)).json()
    const coords=picked.match(/-?[0-9]+[.][0-9]+/g).slice(0,2).map(Number)
    assert(live.record.snapshot.goal_wgs84.every((v,i)=>Math.abs(v-coords[i])<.00000006))
    assert.deepEqual(live.record.snapshot.goal_wgs84,archive.snapshot.goal_wgs84)
    await record({id,old,picked,exact:archive.snapshot.goal_wgs84,record:live.record.record})
    await mouseClick(q('#player-controls-stop'));await wait('!t100Native.desktop.nav',100000)
  }else if(action==='diag-proof'){
    const id=await evaluate(q('#t100-status')+'.dataset.runId')
    assert.equal(id,arg)
    if(await evaluate('t100Native.desktop.phase==="running"'))await mouseClick(q('#player-controls-pause'))
    await wait('t100Native.desktop.phase==="paused"')
    const api=await (await fetch('http://127.0.0.1:8786/api/live/'+id+'/diagnostics')).json()
    const summary=m=>[m.name,m.group,m.connected,m.initialized,m.step_ms,m.fps]
    const rows=api.modules.map(summary)
    await wait('JSON.stringify(t100Native.desktop.modules.map(m=>[m.name,m.group,m.connected,m.initialized,m.step_ms,m.fps]))==='+JSON.stringify(JSON.stringify(rows)))
    const messages=(api.messages||[]).map(m=>({topic:m.topic,timestamp:m.timestamp,keys:Object.keys(m.content||{})}))
    if(!await evaluate('!!'+q('.module-chart .el-table')))await mouseClick(q('#t100-module-chart-toggle'))
    if(!await evaluate('!!'+q('#debug-tab-message')))await mouseClick(q('#debug-toggle'))
    await mouseClick(q('#debug-tab-message'));await screenshot('消息与模块实测-'+id.slice(0,8))
    await record({id,rows,messages,ui:await evaluate(q('#proto-message')+'.innerText.slice(0,1600)')})
    await mouseClick(q('#player-controls-stop'));await wait('!t100Native.desktop.nav',120000)
  }else if(action==='status'){
    const config=await evaluate('(async()=>await(await fetch("http://127.0.0.1:8786/api/config?roads=0")).json())()')
    console.log(JSON.stringify({...await status(),native_map:config.native_map,central:await evaluate('!!window.t100Native?.player')}))
  }else if(action==='inspect'){
    await cmd('Runtime.enable');await cmd('Log.enable')
    console.log(JSON.stringify({status:await status(),body:await evaluate('document.body.innerText.slice(-2500)'),messages:messages.slice(-10)}))
    await screenshot('当前原生视图')
  }else if(action==='inspect-form'){
    const current=await evaluate('({mission:'+store+'.state.mission.currentMission,input:document.querySelector(".property-scenario .scenario-name")?.outerHTML,alerts:Array.from(document.querySelectorAll("[role=alert],.el-message-box"),e=>e.innerText).filter(Boolean),body:document.body.innerText.slice(-820)})')
    console.log(JSON.stringify(current))
  }else if(action==='layout'){
    const layout=await evaluate('(()=>{let n=document.querySelector(".stage"),anc=[];while(n&&anc.length<7){anc.push([n.className,[...n.parentElement?.children||[]].map(i=>i.className)]);n=n.parentElement}return {anc,buttons:Array.from(document.querySelectorAll(".el-overlay *")).filter(e=>e.children.length===0 && e.textContent.trim()==="确定").map(e=>[e.outerHTML.slice(0,280),e.parentElement.outerHTML.slice(0,200)]),overlays:Array.from(document.querySelectorAll(".el-overlay"),e=>[e.innerText.slice(0,220),e.style.display]),titleAt:document.elementFromPoint(310,111)?.outerHTML.slice(0,180)}})()')
    console.log(JSON.stringify(layout))
  }else if(action==='dialogs'){
    const details=await evaluate('({buttons:Array.from(document.querySelectorAll("button,span,[role=button]")).filter(e=>e.children.length===0&&["确定","关闭","×"].includes(e.textContent.trim())&&e.getBoundingClientRect().width>0).map(e=>[e.tagName,e.className,e.textContent,e.parentElement.className]),modal:Array.from(document.querySelectorAll(".el-overlay"),e=>e.getBoundingClientRect().width?e.innerHTML.slice(0,1050):"隐藏"),dims:[innerWidth,innerHeight,devicePixelRatio],focus:document.activeElement.outerHTML.slice(0,160),titles:Array.from(document.querySelectorAll("[title=关闭]"),e=>e.outerHTML.slice(0,100))})')
    console.log(JSON.stringify({details,targets:targets.map(t=>[t.title,t.url])}))
  }else if(action==='trace'){
    await evaluate('(()=>{if(window.t100Trace)return;window.t100Trace=[];const log=x=>{t100Trace.push([Date.now(),...x]);if(t100Trace.length>70)t100Trace.shift()};'+
      store+'.subscribe((m,s)=>{if(m.type.startsWith("mission/"))log([m.type,m.payload,new Error().stack.slice(0,980)])});for(const t of ["keydown","mousedown","mouseup","click","change"]){document.addEventListener(t,e=>log([t,e.key,e.clientX,e.clientY,e.target.tagName,e.target.id,e.target.className?.baseVal||String(e.target.className||"").slice(0,70),e.isTrusted]),true)}})()')
    console.log(JSON.stringify(await evaluate('window.t100Trace.slice(-22)')))
  }else if(action==='bounds'){
    console.log(JSON.stringify(await evaluate('Object.fromEntries([".stage",".status-bar",".intersection-position","#t100-history",".t100-replay","#t100-candidate-control","#t100-rerun"].map(s=>{const n=document.querySelector(s),r=n?.getBoundingClientRect();return [s,n?[r.x,r.y,r.width,r.height,getComputedStyle(n).position,getComputedStyle(n).top,getComputedStyle(n).zIndex,document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.tagName]:null]}))')))
  }else if(action==='draft-gate'){
    const scene_id=Number(await evaluate(state+'.currentScenario.id'))
    const send=async(path,body)=>{
      const res=await fetch('http://127.0.0.1:8786/api/v2/'+path,{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
      return {status:res.status,...await res.json()}
    }
    const token=()=>crypto.randomUUID().replaceAll('-','')
    const scene=data=>send('scenes',{scene_id,ego:'Ego_001',...data})
    let config=await scene({})
    if(!config.revision)config=await scene({action:'migrate',request_id:token(),revision:0,
      defaults_revision:config.defaults_revision,legacy:'P1_Planning + C1_Control'})
    assert.deepEqual(config.blockers,{})
    const old=await scene({action:'elements'})
    assert(old.draft.added['停车'])
    const copy=structuredClone(old.draft)
    copy.added['停车'].enabled=false
    const save=(draft,revision)=>scene({action:'save_elements',revision,bundle:old.bundle,draft})
    const before=await runIds(),draft=await save(copy,old.revision)
    try{
      assert(draft.issues.length)
      const response=await send('prepare',{request_id:token(),scene_id,mode:'manual',recording:'off',revision:config.revision})
      assert.match(response.error||'',/业务草稿/,JSON.stringify(response.error))
      assert.equal(response.status,400)
      assert.deepEqual(await runIds(),before)
      await record({scene_id,response,created:0})
    }finally{
      assert.deepEqual((await save(old.draft,draft.revision)).issues,[])
    }
  }else if(action==='events'){
    await openScene(arg||'横车穿行')
    await dismissSaved()
    await wait('!'+q('.scenario-management')+'&&!'+q('.el-loading-mask'),45000)
    const root='#t100-event-panel ',sel=s=>q(root+s),field=id=>sel('[data-field="'+id+'"]')
    const item=id=>sel('[data-item="'+id+'"]')
    const pressNode=async node=>{
      await wait(node,5000)
      await evaluate('('+node+').scrollIntoView({block:"nearest"})')
      await mouseClick(node)
    }
    const btn=name=>pressNode(find(root+'button',name))
    const open=async()=>{
      await mouseClick(q('#t100-events'))
      await wait(sel('output')+'?.textContent',8000)
    }
    const save=async expected=>{
      await mouseClick(sel('#save'))
      await wait(sel('output')+'.textContent.includes("已保存") && !'+q('#t100-event-panel[aria-busy]'),6000)
      assert.match(await evaluate(sel('output')+'.textContent'),expected)
    }
    await hit(q('#t100-business'));await open()
    await mouseClick(sel('#new'))
    await mouseClick(sel('#graph'));await btn('触发条件')
    await set(field('type'),'distance')
    await btn('绘制位置')
    await mouseClick(sel('svg'))
    await fill(field('value'),'2000')
    await mouseClick(sel('#graph'))
    await pressNode(item('a:动作1'));await btn('等待完成')
    await set(field('type'),'time');await fill(field('ms'),'2000')
    await btn('动作');await set(field('op'),'remove')
    await pressNode(item('a:动作1'));await btn('完成后连接')
    await mouseClick(sel('g[data-node="a:动作2"]'))
    await btn('延时');await mouseClick(sel('#arrange'))
    await mouseClick(sel('#map'));await pressNode(item('c.1'))
    await fill(field('value'),'1900')
    await mouseClick(sel('#undo'));assert.equal(await evaluate(field('value')+'.value'),'2000')
    await mouseClick(sel('#redo'));assert.equal(await evaluate(field('value')+'.value'),'1900')
    await mouseClick(sel('#copy'));await pressNode(item('c.1'))
    await set(field('type'),'line');await btn('绘制位置')
    for(const f of [.32,.65])await mouseClickAt(sel('svg'),f)
    await set(field('actor'),'1')
    await mouseClick(sel('#toggle'));await save(/通过/)
    await screenshot('事件副本');await mouseClick(sel('#close'));await open()
    await pressNode(sel('[data-event="事件2"]'));await pressNode(item('c.1'))
    assert.equal(await evaluate(field('actor')+'.value'),'1')
    assert.equal(await evaluate(sel('#toggle')+'.textContent'),'启用')
    await mouseClick(sel('#delete'))
    await pressNode(item('a:动作1'));await set(field('dep-动作2'),'wait')
    await save(/待修复/);assert.match(await evaluate(sel('nav')+'.textContent'),/成环/)
    await screenshot('循环动作草稿');await mouseClick(sel('#close'));await open()
    assert.match(await evaluate(sel('nav')+'.textContent'),/成环/)
    await pressNode(item('a:动作1'));await set(field('dep-动作2'),'')
    await save(/通过/);await mouseClick(sel('#close'));await open()
    await pressNode(item('c.1'));assert.equal(await evaluate(field('value')+'.value'),'1900')
    await mouseClick(sel('#graph'));await pressNode(item('a:动作2'))
    assert.equal(await evaluate(field('dep-动作1')+'.value'),'wait')
    assert.equal(await evaluate(field('delay_ms')+'.value'),'2000')
    await screenshot('事件节点重开')
    await record({nodes:await evaluate('Array.from(document.querySelectorAll("'+root+'g"),n=>n.dataset.node)')})
    await mouseClick(sel('#close'))
    async function mouseClickAt(node,f){
      const p=await hit(node,f)
      for(const type of ['mousePressed','mouseReleased'])await cmd('Input.dispatchMouseEvent',{type,...p,button:'left',clickCount:1})
    }
  }else if(action==='elements'){
    await openScene(arg||'横车穿行')
    await wait('!'+q('.scenario-management')+'&&!'+q('.el-loading-mask'),45000)
    await dismissSaved()
    await screenshot('业务元素入口')
    const pick=sel=>q('#t100-elements '+sel)
    const ready=q('#t100-elements:not([aria-busy])')
    const field=name=>pick('[data-field="'+name+'"]')
    const item=name=>pick('[data-key="'+name+'"]')
    async function open(){
      await mouseClick(q('#t100-business'))
      await wait(ready+'&&'+pick('output')+'.textContent')
    }
    await open()
    const draw=async(id,kind,n)=>{
      await set(pick('#kind'),kind);await fill(pick('#key'),id)
      await mouseClick(pick('#draw'))
      const center=await hit(pick('svg'))
      for(let i=0;i<n;i++){
        const x=center.x+(i-1)*67+(kind==='stop'?-30:0),y=center.y+(i-1)*91
        for(const type of ['mousePressed','mouseReleased'])
          await cmd('Input.dispatchMouseEvent',{type,x,y,button:'left',clickCount:1})
      }
      if(kind==='trigger')await mouseClick(pick('#finish'))
      await wait(item(id),3000)
    }
    await draw('入口','trigger',2)
    await draw('停车','stop',1);await fill(field('distance'),'3')
    await draw('许可','traffic',2);await fill(field('zone'),'48')
    await fill(field('entries'),'{"入口":"停车"}')
    await mouseClick(pick('#check'))
    await wait(pick('output')+'.textContent.includes("通过")',4000)
    await screenshot('业务元素绘制')
    await mouseClick(item('停车'))
    await mouseClick(find('#t100-elements button','禁用'))
    await wait(pick('#impact')+'.textContent.includes("影响 1 项")')
    await screenshot('禁用引用')
    await mouseClick(find('#t100-elements button','保留问题'))
    await mouseClick(pick('#save'))
    await wait(ready+'&&'+pick('output')+'.textContent.includes("已保存草稿")',6000)
    await mouseClick(pick('#close'));await open()
    assert.match(await evaluate(pick('#issues')+'.textContent'),/停车/)
    await screenshot('业务草稿')
    await mouseClick(item('停车'));await mouseClick(find('#t100-elements button','启用'))
    await mouseClick(pick('#save'));await wait('!'+q('#t100-elements'),6000)
    await open()
    assert.equal(await evaluate(pick('#issues')+'.textContent'),'')
    await mouseClick(item('许可'))
    assert.deepEqual(JSON.parse(await evaluate(field('entries')+'.value')),{'入口':'停车'})
    await record({items:await evaluate(pick('#list')+'.innerText'),issues:await evaluate(pick('#issues')+'.innerText')})
    await mouseClick(pick('#close'))
  }else if(action==='zones'){
    await openScene(arg||'横车穿行')
    await dismissSaved()
    const bar=q('#t100-zone'),item=id=>q('#t100-zone-panel #'+id)
    await wait(bar+'.dataset.scene=='+state+'.currentScenario.id && !'+q('.scenario-management'),45000)
    if(await evaluate('!!'+item('cancel')))await click(item('cancel'))
    await wait('!'+item('cancel'))
    await hit(bar)
    const create=async(name,draw)=>{
      const exists=await evaluate(find('#t100-zone option',name)+'?.value')
      if(exists)return exists
      await set(bar,'+');await wait(q('#t100-zone-panel[open]'))
      await fill(item('name'),name)
      assert.equal(await evaluate(item('name')+'.value'),name)
      if(draw){
        await mouseClick(item('draw'))
        const {x,y}=await hit(q('#t100-zone-box'))
        for(const [type,dx,dy] of [['mousePressed',-110,-80],['mouseMoved',80,60],['mouseReleased',80,60]])
          await cmd('Input.dispatchMouseEvent',{type,x:x+dx,y:y+dy,button:'left',clickCount:1})
      }else await mouseClick(item('here'))
      await mouseClick(item('save'))
      const id=await wait(find('#t100-zone option',name)+'?.value',5000)
      if(draw){
        await set(item('assigned'),id);await mouseClick(item('assign'))
        await wait(bar+'.dataset.assigned==='+JSON.stringify(id))
      }
      await screenshot(name)
      await mouseClick(item('cancel'))
      await wait('!'+item('cancel'))
      return id
    }
    const first=await create('全区浏览',false),second=await create('路段框选',true)
    await set(bar,first)
    assert.equal(await evaluate(bar+'.dataset.assigned'),second)
    await evaluate(store+'.dispatch("scenario/unloadScenario")')
    await openScene(arg||'横车穿行')
    await wait(bar+'.value==='+JSON.stringify(second))
    await screenshot('重开测试区')
    await record({first,second,reopened:await evaluate(bar+'.value'),...await status()})
  }else if(action==='yard'||action==='yard-zone'){
    const item=id=>q('#t100-map-dialog #'+id)
    if(await evaluate(q('#t100-map-dialog')+'!==null'))await click(item('close'))
    await mouseClick(q('#t100-map-edit'))
    const ready=q('#t100-map-dialog:not([aria-busy])')
    await wait(ready)
    await mouseClick(item('yard'))
    await wait(ready+'&&'+item('generate'))
    await screenshot('园区参数')
    if(action==='yard-zone')await fill(item('yard-channel'),'1.8')
    await mouseClick(item('generate'))
    await wait(ready+'&&'+item('version')+'.textContent.includes("65 段")')
    await mouseClick(item('publish'))
    await wait(ready+'&&'+item('version')+'.textContent.includes("已发布")')
    await screenshot('园区路网')
    if(action==='yard-zone'){
      const name='窄道通行'+Date.now().toString().slice(-6)
      await mouseClick(item('versions'))
      await wait(q('.map-versions:not([aria-busy])')+'&&'+ready)
      await fill(item('sceneName'),name)
      await set(item('origin'),'channel');await set(item('destination'),'channel')
      await set(item('sceneZone'),'yard_3')
      await mouseClick(item('createScene'))
      await wait(q('.map-versions:not([aria-busy])'),45000)
      assert(!await evaluate(item('notice')+'.classList.contains("warn")'),await evaluate(item('notice')+'.textContent'))
      await mouseClick(item('back'));await mouseClick(item('close'))
      await openScene(name)
      const bar=q('#t100-zone')
      await wait(bar+'.value==="yard_3"&&!'+q('.scenario-management'),45000)
      await set(bar,'yard_6')
      await screenshot('浏览月台')
      await evaluate(store+'.dispatch("scenario/unloadScenario")')
      await openScene(name)
      await wait(bar+'.value==="yard_3"&&!'+q('.scenario-management'),45000)
      await screenshot('园区归属复验')
      await record({name,zone:await evaluate(bar+'.value'),assigned:await evaluate(bar+'.dataset.assigned')})
    }else{
    await mouseClick(item('close'))
    }
  }else if(action==='map-versions'){
    const item=id=>q('#t100-map-dialog #'+id)
    if(await evaluate(q('.map-versions')+'!==null'))await click(item('back'))
    if(await evaluate(q('#t100-map-dialog')+'!==null'))await click(item('close'))
    await mouseClick(q('#t100-map-edit'))
    const ready=q('#t100-map-dialog:not([aria-busy])')
    const panel=q('.map-versions:not([aria-busy])')
    await wait(ready)
    const file=path.join(out,'roads.json')
    const source=execFileSync('venv/bin/python',['-B','tools/tad_sim/probes/editing.py'],
      {cwd:path.resolve('S'),env:{...process.env,PYTHONPATH:'maps:tools/tad_sim'}})
    await fs.writeFile(file,source)
    const {root}=await cmd('DOM.getDocument')
    const {nodeId}=await cmd('DOM.querySelector',{nodeId:root.nodeId,selector:'#t100-map-dialog #file'})
    await cmd('DOM.setFileInputFiles',{nodeId,files:[file]})
    await wait(ready+'&&'+item('version')+'.textContent.startsWith("v1 ")')
    async function publish(){
      await mouseClick(item('publish'));await wait(ready+'&&'+item('version')+'.textContent.includes("已发布")')
      await mouseClick(item('versions'));await wait(panel+'&&'+ready)
    }
    async function actionButton(id){
      await mouseClick(item(id));await wait(panel)
      assert(!await evaluate(item('notice')+'.classList.contains("warn")'),await evaluate(item('notice')+'.textContent'))
    }
    await publish()
    const name='路段复验'+Date.now().toString().slice(-6)
    for(const suffix of ['甲','乙']){
      await fill(item('sceneName'),name+suffix)
      await actionButton('createScene')
    }
    await mouseClick(item('back'))
    await fill(item('lanewidth'),'2.5')
    await mouseClick(item('save'));await wait(ready)
    await publish()
    const delta=await evaluate(item('delta')+'.textContent')
    assert(delta.includes('4 → 2.5'),delta)
    const check=q('#refs input[type=checkbox]')
    await mouseClick(check)
    await actionButton('preview')
    await screenshot('场景版本预览')
    await actionButton('upgrade')
    const refs=await evaluate('Array.from(document.querySelectorAll("#refs label:first-child"),el=>el.textContent)')
    assert.deepEqual(refs,[name+'甲 · v4',name+'乙 · v2'])
    await screenshot('单个场景更新')
    await mouseClick(item('back'));await mouseClick(item('close'))
    await record({name,delta,refs})
    await openScene(name+'甲')
    await wait('!'+q('.scenario-management')+' && !'+q('.el-loading-mask'))
    await screenshot('新版道路场景')
  }else if(action==='map-edit'){
    const item=id=>q('#t100-map-dialog #'+id)
    if(await evaluate(q('#t100-map-dialog')+'!==null'))await click(item('close'))
    await mouseClick(q('#t100-map-edit'))
    const ready=q('#t100-map-dialog:not([aria-busy])')
    await wait(ready)
    const source=execFileSync('venv/bin/python',['-B','tools/tad_sim/probes/editing.py'],
      {cwd:path.resolve('S'),env:{...process.env,PYTHONPATH:'maps:tools/tad_sim'}})
    const file=path.join(out,'sample.json')
    await fs.writeFile(file,source)
    const attach=async files=>{
      const {root}=await cmd('DOM.getDocument')
      const {nodeId}=await cmd('DOM.querySelector',{nodeId:root.nodeId,selector:'#t100-map-dialog #file'})
      await cmd('DOM.setFileInputFiles',{nodeId,files})
    }
    const revision=async n=>{
      await wait(ready+' && ('+item('version')+'.textContent.startsWith("v'+n+' ·") || '+q('#t100-map-dialog output.warn')+')',7000)
      assert(!(await evaluate(q('#t100-map-dialog output.warn')+'?.textContent')),await evaluate(q('#t100-map-dialog output')+'.textContent'))
    }
    await attach([file]);await revision(1)
    await set(item('roads'),'road')
    assert.equal(await evaluate(item('lanewidth')+'.value'),'4')
    await fill(item('lanewidth'),'2.5');await fill(item('maxspeed'),'0.8')
    await set(item('mark'),'broken')
    await mouseClick(item('save'));await revision(2)
    await set(item('roads'),'bend')
    const cp=await hit(q('#board [data-control="0"]'))
    const mouse=(type,point)=>cmd('Input.dispatchMouseEvent',{type,...point,button:'left',clickCount:1,buttons:type==='mouseReleased'?0:1})
    await mouse('mousePressed',cp);await mouse('mouseMoved',{x:cp.x-30,y:cp.y-12})
    await mouse('mouseReleased',{x:cp.x-30,y:cp.y-12});await revision(3)
    const controlPoint=await evaluate(q('#board [data-control="0"]')+'.getAttribute("cx")')
    assert(+controlPoint<77)
    await mouseClick(q('#t100-map-dialog [data-tool=building]'))
    const xy=await hit(item('board'))
    for(const [x,y] of [[-150,-40],[-70,-40],[-70,30],[-150,30]]){
      const p={x:x+xy.x,y:y+xy.y}
      await mouse('mousePressed',p);await mouse('mouseReleased',p)
    }
    await mouseClick(item('finish'));await revision(4)
    await set(item('roads'),'bridge');await mouseClick(item('drop'));await revision(5)
    const disconnected=await evaluate(item('topology')+'.textContent')
    assert.match(disconnected,/断路/)
    await mouseClick(item('publish'));await wait(q('#t100-map-dialog output.warn'))
    await screenshot('删除连接边')
    await mouseClick(item('undo'));await revision(6)
    await mouseClick(item('publish'));await revision(7)
    await set(item('roads'),'road')
    const published=await evaluate(item('version')+'.textContent')
    assert.match(published,/已发布/)
    const dir=await fs.mkdtemp(path.join(out,'export-'))
    await cmd('Page.setDownloadBehavior',{behavior:'allow',downloadPath:dir})
    try{
      await mouseClick(item('export'));await wait(ready)
      await mouseClick(item('supplement'));await wait(ready)
      const files=['map.json','simulation.json'].map(f=>path.join(dir,f))
      for(let i=0;i<40&&(await fs.readdir(dir)).filter(f=>f.endsWith('.json')).length<2;i++)await new Promise(r=>setTimeout(r,100))
      await attach(files);await revision(1)
      await set(item('roads'),'road')
      assert.equal(await evaluate(item('lanewidth')+'.value'),'2.5')
      assert.equal(await evaluate(item('maxspeed')+'.value'),'0.8')
      assert.equal(await evaluate(item('mark')+'.value'),'broken')
      const reloaded=await evaluate(item('version')+'.textContent')
      assert.equal(reloaded.split(' · ')[2],published.split(' · ')[2])
      await screenshot('地图副本重导')
      await set(item('roads'),'bend')
      assert.equal(await evaluate(q('#board [data-control="0"]')+'.getAttribute("cx")'),controlPoint)
      assert.deepEqual(await fs.readFile(file),source)
      await screenshot('曲线控制点')
      await record({disconnected,published,reloaded,controlPoint,dir})
    }finally{await cmd('Page.setDownloadBehavior',{behavior:'default'})}
    await mouseClick(item('close'))
  }else if(action==='catalog'){
    await saveCurrent()
    await mouseClick(q('#shortcut-open'));await wait(row('路口转弯'))
    const getRows=()=>evaluate('Array.from(document.querySelectorAll(".el-table-v2__row"),s=>s.innerText.split(/\\s+/).find(v=>v.endsWith(".sim"))).filter(Boolean)')
    const a=await getRows();assert(a.includes("路口转弯.sim")&&a.includes("横车穿行.sim"),JSON.stringify(a));await screenshot('快捷打开场景')
    await click(find('.scenario-management button','关闭'))
    await menu('1.2');await wait(row('路口转弯'))
    const b=await getRows();assert.deepEqual(a,b);await screenshot('文件菜单打开场景')
    await click(find('.scenario-management button','关闭'));await record({a,b})
  }else if(action==='defaults-test'){
    assert(process.cwd().startsWith('/tmp/s-window-'),'只在隔离副本验证默认值')
    await dismissSaved()
    const before=await sceneVersion()
    await menu('3.3')
    const edit=find('[data-module="P31_Planning"] button','参数管理')
    const makeDefault=find('[data-module="P31_Planning"] button','设为默认')
    const oldDefault=find('[data-module="P1_Planning"] button','设为默认')
    const distance=q('[data-key="route_planner_node/route_planner.d_line"] input')
    await mouseClick(edit);await wait(distance)
    await fill(distance,'3.6')
    await mouseClick(q('#t100-accept'));await wait('!'+distance)
    await mouseClick(makeDefault);await wait('('+makeDefault+').disabled')
    const read=async()=>await (await fetch('http://127.0.0.1:8786/api/v2/modules',{method:'POST',
      headers:{'Content-Type':'application/json'},body:'{"action":"list"}'})).json()
    const cfg=(await read()).config
    assert.equal(cfg.versions['P3.1.0'].values['route_planner_node/route_planner.d_line'],3.6)
    assert.deepEqual(cfg.selected,{planning:'P3.1.0',control:'C1.0.0'})
    assert.deepEqual(await sceneVersion(),before)
    await screenshot('默认版本隔离')
    await mouseClick(oldDefault);await wait('('+oldDefault+').disabled')
    assert.equal((await read()).config.selected.planning,'P1.0.0')
    await closeConfig()
    await record({selected:cfg.selected,original:before.selected,unchanged:true,restored:true})
  }else if(action==='modules'||action==='repair'){
    await dismissSaved()
    if(action==='repair'){
      await openAlgorithms()
      assert.match(await evaluate(q('#t100-ego-config')+'.innerText'),/缺失|缺包/)
      await screenshot('缺包提示')
      await closeConfig()
    }
    await menu('3.3')
    await wait(q('.module-management .t100-settings:not([aria-busy]) #t100-tab-control'))
    assert.equal(await evaluate('!!document.querySelector("#t100-apply,#t100-schemes,#t100-save-scheme,#t100-use-scheme")'),false)
    await mouseClick(q('#t100-scan-default'))
    await wait(q('[data-package="C1_Control"]'),90000)
    const packages=await evaluate('Array.from(document.querySelectorAll("[data-package]"),b=>b.dataset.package)')
    await mouseClick(q('[data-package="C1_Control"]'))
    await wait(q('.module-feedback')+'?.textContent.includes("已导入 C1_Control")',60000)
    await screenshot('分类管理')
    await mouseClick(find('[data-module="C1_Control"] button','版本详情'))
    await wait(q('.t100-parameters pre')+'?.textContent.includes("c1_control/control.launch.py")')
    await screenshot('版本详情')
    await mouseClick(q('#t100-dismiss'))
    await mouseClick(find('[data-module="C1_Control"] button','参数管理'))
    await wait(inputBase)
    assert.equal(Number(await evaluate(inputBase+'.value')),.5)
    await screenshot('版本默认')
    await mouseClick(q('#t100-dismiss'))
    await mouseClick(q('#t100-tab-planning'))
    if(packages.includes('P31_Planning')){
      await mouseClick(q('#t100-scan-default'))
      await wait(q('[data-package="P31_Planning"]'),90000)
      await mouseClick(q('[data-package="P31_Planning"]'))
      await wait(q('#t100-compare-versions'))
      await mouseClick(q('#t100-compare-versions'))
      await wait(q('.t100-parameters pre')+'?.textContent.includes("插件")')
      await screenshot('版本对比')
      await mouseClick(q('#t100-dismiss'))
    }
    await closeConfig()
    if(action==='repair'){
      await openAlgorithms()
      assert.equal(await evaluate('document.querySelectorAll("#t100-ego-config .compatible").length'),2)
      await closeConfig()
    }
    await record({packages,repair:action==='repair'})
  }else if(action==='configure'){
    await openAlgorithms()
    await selectVersions(version,control)
    await screenshot('主车配置-'+version+'-'+control)
    await closeConfig()
    await record(await status())
  }else if(action==='open'){
    await openScene(arg);await screenshot('编辑器-'+arg);await record(await status())
  }else if(action==='stop'){
    assert.equal((await status()).run_id,arg)
    await mouseClick(q('#player-controls-stop'));await wait('!t100Native.desktop.nav',90000)
    console.log(JSON.stringify(await status()))
  }else if(action==='position'){
    const frame=await geometry('window.t100Native.player.wrapper.playerScene',q('#t100-status')+'.dataset.runId',q('#t100-status')+'.dataset.sampleMs')
    assert(frame.error_m<.02)
    await record(frame)
  }else if(action==='unload-fixtures'){
    await dismissSaved()
    if(await evaluate('!!'+q('#t100-history')))await mouseClick(find('button','退出回放'))
    assert(!await evaluate(state+'.isDirty'),'当前编辑需要保存')
    await evaluate(store+'.dispatch("scenario/unloadScenario")')
    const owned=await evaluate(state+'.scenarioList.find(i=>i.id===43)?.name')
    if(owned==='路口实测')await evaluate(store+'.dispatch("scenario/delScenarios",[43])')
    await record(await status())
  }else if(action==='edit-fixture'){
    const backup=JSON.parse(await fs.readFile(path.join(out,'original-41','index.json'),'utf8'))
    assert.equal(backup.row.name,'横车穿行')
    if(await evaluate(store+'.state.mission.currentMission==="ModuleManagement"'))
      await evaluate(store+'.commit("mission/updateState",{currentMission:null})')
    if(await evaluate('!!document.querySelector(".stage.t100-player-visible")'))await click(q('#shortcut-scenario-edit'))
    await openScene('横车穿行')
    assert.equal(await evaluate(state+'.currentScenario?.id'),41)
    await fill(q('.property-scenario .scenario-name input'),'横车改道')
    await wait(state+'.currentScenario?.name==="横车改道"')
    const car=state+'.objects.find(o=>o.type==="car")'
    assert(await evaluate('!!('+car+')'))
    await evaluate(store+'.dispatch("scenario/removeObject",'+car+')')
    await wait('!('+car+') && '+state+'.isDirty')
    await click(q('#shortcut-play'));await click(q('dialog[open] button[value=cancel]'))
    assert(await evaluate(state+'.isDirty'))
    await saveCurrent()
    assert.equal(await evaluate(state+'.currentScenario.id'),41)
    await screenshot('同一场景改名并删除横车')
    await record({id:41,name:'横车改道',cars:await evaluate(state+'.objects.filter(o=>o.type==="car").length'),cancelRetained:true})
  }else if(action==='event-replay'){
    await openRecording(arg)
    await wait(q('.native-viewports')+'?.dataset.time!==undefined',45000)
    await mouseClick(q('#t100-event-trace'))
    const states=()=>evaluate('Object.fromEntries(Array.from(document.querySelectorAll("#t100-event-panel g"),g=>[g.dataset.node,g.dataset.status]))')
    const frames={}
    for(const t of [1500,2500,4050,950]){
      await seek(t)
      await wait(q('#t100-event-panel strong')+'?.innerText.includes(" '+t+' ms")',5000)
      frames[t]=await states()
      if(t!==950)await screenshot('事件回放'+t)
    }
    await record(frames)
    assert.equal(frames[1500]['a:动作1'],'执行中')
    assert.equal(frames[1500]['d:动作2'],'')
    assert.equal(frames[2500]['d:动作2'],'计时')
    assert.equal(frames[2500]['a:动作2'],'')
    assert.equal(frames[4050]['a:动作2'],'已完成')
    assert(Object.values(frames[950]).every(v=>!v))
    await mouseClick(q('#t100-event-panel #close'))
  }else if(action==='weather-current'){
    const id=await evaluate(q('#t100-status')+'.dataset.runId')
    assert.equal(id,arg)
    await weatherSample(id)
  }else if(['drive','zone-drive','event-drive','pause-drive','temporary-drive','intervention-drive','sensor-drive','weather-drive'].includes(action)){
    await openScene(arg)
    if(action==='weather-drive')await dismissSaved()
    if(['temporary-drive','intervention-drive','sensor-drive','weather-drive'].includes(action)){
      await wait('!Array.from(document.querySelectorAll(".el-overlay-dialog")).some(n=>n.offsetWidth)',30000)
      await new Promise(r=>setTimeout(r,850))
    }
    if(action==='weather-drive'){
      await openAlgorithms()
      await click(q('#weather-edit'))
      for(const k of ['visual','perception','physics','algorithm','override']){
        if(!await evaluate(q('#weather-'+k)+'.checked'))await click(q('#weather-'+k))
      }
      await fill(q('#weather-timeline'),'4500,30,120,5000,1000')
      await screenshot('场景天气')
      await click(q('#weather-accept'))
      await wait('!'+q('#weather-accept'))
      await persist()
      await closeConfig()
      const cfg=(await sceneVersion()).weather
      assert(Object.values(cfg.effects).every(Boolean))
      assert.equal(cfg.timeline[0].duration_ms,1000)
    }
    if(action==='sensor-drive'){
      await openAlgorithms()
      await click(q('#sensor-edit'))
      await set(q('#sensor-mode'),'simulated')
      await fill(q('#sensor-front_m'),'20')
      await fill(q('#sensor-seed'),'17')
      await screenshot('主车感知配置')
      await click(q('#sensor-accept'))
      await wait('!'+q('#sensor-accept'))
      await persist()
      await closeConfig()
      const observation=(await sceneVersion()).observation
      assert.equal(observation.mode,'simulated')
      assert.equal(observation.front_m,20)
      assert.equal(observation.seed,17)
    }
    if(!(await sceneVersion()).selected.planning){
      await openAlgorithms()
      if(!(await sceneVersion()).selected.planning)await selectVersions(version,control)
      await closeConfig()
    }
    const config=await sceneVersion()
    for(const [role,value] of Object.entries({planning:version,control})){
      const selected=config.versions[config.selected[role]].identity
      assert([selected.version,selected.registration].includes(value))
    }
    await dismissSaved()
    await mouseClick(q('#t100-nav-goal'));await mouseClick(q('#t100-record'));await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    const id=await wait(q('#t100-status')+'.dataset.sampleMs && '+q('#t100-status')+'.dataset.runId',120000)
    await wait('Number('+q('#t100-status')+'.dataset.sampleMs)>1500',120000)
    if(action==='weather-drive'){
      await weatherSample(id)
    }else if(action==='sensor-drive'){
      const f='t100Navigation.current().frame',s=f+'.observation'
      await wait('t100Navigation.current().sample_ms>5000 && '+f+'.navigation.active',30000)
      await mouseClick(q('#player-controls-pause'))
      await wait('t100Native.desktop.phase==="paused"')
      const initial=await evaluate(f+'.sdk_ms')
      await mouseClick(q('#t100-intervene'))
      await click(find('#t100-intervention summary','场景对象'))
      await click(find('#t100-intervention summary','环境与感知'))
      const inject=async key=>{
        await click(q('#iv-'+key))
        await wait('t100Navigation.previews().length===1')
        await mouseClick(q('#t100-single-step'))
        await wait('t100Native.desktop.phase==="paused" && t100Navigation.previews().length===0')
      }
      await inject('relative')
      await wait(s+'.state==="observed"')
      const visible=await evaluate(s+'.capture.ids')
      assert(visible.length)
      await inject('interrupt')
      await wait(s+'.state==="interrupted"')
      await screenshot('感知断流')
      await inject('recover')
      await wait(s+'.recovered_delivery_ms==='+String(initial+150))
      assert.deepEqual(await evaluate(s+'.capture.ids'),visible)
      await fill(q('#iv-miss_rate'),'1')
      await inject('perturb')
      await wait(s+'.state==="empty" && '+s+'.override.command.values.miss_rate===1')
      assert.deepEqual(await evaluate(s+'.capture.missed'),visible)
      await screenshot('感知漏检')
      const history=await evaluate(q('#iv-history')+'.innerText')
      assert.equal(await evaluate(f+'.sdk_ms'),initial+200)
      await evaluate('t100Navigation.stop()')
      await record({id,initial,history,visible,config:config.observation})
    }else if(action==='intervention-drive'){
      const f='t100Navigation.current().frame',ms='t100Navigation.current().sample_ms'
      const iv=k=>q('#iv-'+k)
      const use=async key=>{
        const item=iv(key)
        await wait(item)
        await evaluate(item+'.scrollIntoView({block:"nearest"})')
        await mouseClick(item)
      }
      const group=async label=>mouseClick(find('#t100-intervention summary',label))
      await wait(ms+'>5000 && '+f+'.navigation.active',30000)
      await mouseClick(q('#player-controls-pause'))
      await wait('t100Native.desktop.phase==="paused"')
      const initial=await evaluate(ms)
      await mouseClick(q('#t100-intervene'))
      await wait(iv('measure')+'.textContent.includes("7.768")',3000)
      await fill(iv('yaw'),'90')
      await wait(iv('measure')+'.textContent.includes("7.268")',3000)
      await screenshot('旋转后相对间距')
      await use('relative')
      await wait('t100Navigation.previews().length===1')
      await mouseClick(q('#t100-single-step'))
      await wait(f+'.world.entities.length===1')
      const relative=await evaluate(f+'.world.results[0]')
      assert(Math.abs(relative.placement.forward_m-7.268)<1e-5)
      await fill(iv('yaw'),'0')
      await set(iv('reference'),'axle')
      await wait(iv('measure')+'.textContent.includes("2.232")',3000)
      const p=await evaluate('(()=>{const r=document.querySelector(".stage .player").getBoundingClientRect();return {x:r.right-130,y:r.top+r.height*.45}})()')
      const pointer=(type,extra={})=>cmd('Input.dispatchMouseEvent',{type,...p,...extra})
      await use('direct')
      await pointer('mouseMoved')
      await pointer('mouseWheel',{deltaX:0,deltaY:-100})
      await screenshot('地图直接放置')
      await press('Escape','Escape')
      assert.equal(await evaluate('t100Navigation.previews().length'),0)
      await set(iv('kind'),'vehicle')
      await use('direct')
      await pointer('mouseMoved')
      await pointer('mouseWheel',{deltaX:0,deltaY:-100})
      await new Promise(r=>setTimeout(r,200))
      for(const type of ['mousePressed','mouseReleased'])await pointer(type,{button:'left',clickCount:1})
      await wait('t100Navigation.previews().length===1',3000)
      await mouseClick(q('#t100-single-step'))
      await wait(f+'.world.entities.length===2',4000)
      const direct=await evaluate(f+'.world.results[0]')
      for(const type of ['mousePressed','mouseReleased'])await pointer(type,{button:'right',clickCount:1})
      await wait(q('#t100-action-menu'),3000)
      await screenshot('车辆右键菜单')
      await mouseClick(find('#t100-action-menu button','停车'))
      await wait('t100Navigation.previews().length===1')
      await mouseClick(q('#t100-single-step'))
      await wait(f+'.world.entities[1].speed===0',3000)
      await group('场景对象')
      await group('算法调试')
      await fill(iv('value'),'0.6')
      await use('tune')
      await wait('t100Navigation.previews().length===1')
      await mouseClick(q('#t100-single-step'))
      await wait(iv('info')+'.textContent.includes("未下发")',4000)
      await use('save')
      await wait(iv('info')+'.textContent.includes("已存场景")',30000)
      await screenshot('调参主动保存')
      await group('算法调试')
      await group('改路与异常')
      const disabled=key=>evaluate(iv(key)+'.disabled')
      await use('demo-0');await use('agree');assert(!await disabled('pass'))
      await evaluate('window.oldPass='+iv('pass')+'.onclick')
      await use('replace');assert(await disabled('pass'))
      await evaluate('window.oldPass()');assert(await disabled('pass'))
      await screenshot('模拟候选更新')
      await use('agree');await use('fail');assert(await disabled('pass'));await use('end')
      for(const level of [3,4]){
        await use('demo-'+level);await use('hide')
        assert(await evaluate(q('#t100-warning')+'.offsetWidth>0'))
        await mouseClick(q('#t100-warning'))
        await use('continue');assert(await disabled('confirm'))
        for(const k of ['clear','contextReady','stopped'])await use(k)
        await use('confirm')
        if(level===4){assert(await disabled('pass'));await use('assess')}
        await screenshot('模拟恢复等级'+level)
        await use('pass');await use('end')
      }
      const history=await evaluate(iv('history')+'.innerText')
      await group('改路与异常')
      await click('Array.from(document.querySelectorAll("#iv-history input")).find(n=>n.parentElement.innerText.includes("添加路障"))')
      await use('export')
      assert.equal(await evaluate(ms),initial+200)
      await evaluate('t100Navigation.stop()')
      await mouseClick(q('#t100-events'))
      await wait(q('#import-actions'))
      await mouseClick(q('#import-actions'))
      await wait(q('#t100-event-panel nav')+'.textContent.includes("干预")')
      await screenshot('干预导入草稿')
      const triggerMs=q('#t100-event-panel [data-field="ms"]')
      await fill(triggerMs,String(initial+1050))
      await mouseClick(q('#t100-event-panel #save'))
      await wait(q('#t100-event-panel output')+'.innerText.includes("逻辑检查通过")',12000)
      await mouseClick(q('#t100-event-panel #close'))
      await mouseClick(q('#t100-events'))
      await wait(triggerMs+'?.value==="'+(initial+1050)+'"')
      await screenshot('干预改时重开')
      await record({id,initial,relative,direct,history})
    }else if(action==='pause-drive'||action==='temporary-drive'){
      const frame='t100Navigation.current()?.frame',ms='t100Navigation.current()?.sample_ms'
      await wait(ms+'>5500 && '+frame+'?.navigation.active',30000)
      await mouseClick(q('#t100-nav-pause'))
      await wait(frame+'?.navigation.latest?.run_state===2 && Math.abs('+frame+'.speed)<.05',10000)
      await mouseClick(q('#player-controls-pause'))
      await wait('t100Native.desktop.phase==="paused"')
      const initial=await evaluate(ms)
      const temporary='t100Navigation.current().frame.world.entities.filter(a=>a.script_id!=null)'
      if(action==='temporary-drive'){
        const add=async(kind,count)=>{
          await mouseClick(q('#t100-temporary-edit'))
          await wait(q('#t100-temporary #participant'))
          if(kind==='vehicle')await set(q('#t100-temporary #participant'),kind)
          else await screenshot('冻结预览横穿行人')
          await mouseClick(q('#t100-temporary #preview'))
          await wait('!'+q('#t100-temporary')+' && t100Navigation.previews().length==='+count)
        }
        await add('pedestrian',1)
        await mouseClick(q('#t100-preview-undo'))
        await wait('t100Navigation.previews().length===0')
        await add('pedestrian',1)
        await add('vehicle',2)
        assert.equal(await evaluate(temporary+'.length'),0)
      }
      await mouseClick(q('#t100-single-step'))
      await wait(ms+'==='+String(initial+50),5000)
      await mouseClick(q('#t100-multi-step'))
      await wait(ms+'==='+String(initial+550),8000)
      assert.equal(await evaluate(frame+'.navigation.latest.run_state'),2)
      if(action==='temporary-drive'){
        assert.deepEqual(await evaluate(temporary+'.map(o=>o.kind)'),['pedestrian','vehicle'])
        assert.equal(await evaluate('t100Navigation.previews().length'),0)
        await mouseClick(q('#t100-vehicle-states'))
        await wait('Array.from(document.querySelectorAll(".t100-vehicle-panel option")).some(o=>o.text.includes("临时行人"))')
        await screenshot('冻结步进两路交通')
        await mouseClick(q('#t100-vehicle-states'))
      }
      await screenshot('导航暂停与世界步进')
      await mouseClick(q('#player-controls-play'))
      await wait(ms+'>'+String(initial+1000))
      assert.equal(await evaluate(frame+'.navigation.latest.run_state'),2)
      if(action==='temporary-drive')await wait(ms+'>'+String(initial+3200))
      await mouseClick(q('#t100-nav-pause'))
      await wait(frame+'?.navigation.latest?.run_state===1 && '+frame+'.speed>.05',12000)
      const end=await evaluate(ms)
      await evaluate('t100Navigation.stop()')
      await record({id,initial,step:initial+50,batch:initial+550,end})
    }else if(action==='event-drive'){
      await mouseClick(q('#t100-event-trace'))
      await wait(q('#t100-event-panel [data-node="d:动作2"]')+'?.dataset.status==="计时"',7000)
      await screenshot('事件运行计时')
      await wait('Number('+q('#t100-status')+'.dataset.sampleMs)>4500',9000)
      assert.equal(await evaluate(q('#t100-event-panel [data-node="a:动作2"]')+'.dataset.status'),'已完成')
      await evaluate('t100Navigation.stop()')
      await record({id})
    }else if(action==='zone-drive'){
      const bar=q('#t100-zone')
      const player='t100Native.player.wrapper.playerScene'
      const measure=()=>evaluate('(()=>{const s='+player+',d='+q('#t100-status')+'.dataset;return {map:s.sceneParser.mapName,scene:'+state+'.currentScenario.id,run:d.runId,t:+d.sampleMs,cam:s.cameraTop.position.toArray(),height:s.cameraTop.top,owned:'+bar+'.dataset.assigned}})()')
      await evaluate('window.zoneMapBefore='+player+'.hadmap;true')
      const rows=[await measure()]
      for(const key of ['','custom_2','custom_1']){
        await set(bar,key)
        await wait('Number('+q('#t100-status')+'.dataset.sampleMs)>'+rows.at(-1).t,7000)
        rows.push(await measure())
        assert.equal(await evaluate(bar+'.value'),key)
        assert.equal(await evaluate('window.zoneMapBefore==='+player+'.hadmap'),true)
      }
      await screenshot('运行中切换测试区')
      await evaluate('t100Navigation.stop()')
      await record({rows})
      for(const row of rows)for(const field of ['run','map','scene','owned'])assert.equal(row[field],rows[0][field])
      assert(rows.at(-2).height<rows.at(-1).height)
    }else{
    await screenshot('原生播放-'+arg+'-'+version+'-'+control+'-'+id.slice(0,8))
    await record({run:id,...await status()})
    }
  }else if(action==='history'){
    const before=await runIds()
    await openRecording(arg)
    await wait(q('#t100-baseline')+'.options.length')
    assert.deepEqual(await runIds(),before);assert.equal(await historyActive(),'true')
    await screenshot('原生历史入口');await record({recordings:before.length,created:0})
  }else if(action==='edit'){
    await dismissSaved()
    if(await evaluate('!!'+q('#t100-history')))await mouseClick(find('button','退出回放'))
    else if(await evaluate('!!document.querySelector(".stage.t100-player-visible")'))await mouseClick(q('#shortcut-scenario-edit'))
    await wait('!document.querySelector(".stage.t100-player-visible") && !'+q('#t100-history'))
    assert.equal(await historyActive(),'false')
    await openScene(arg)
    await record(await status())
  }else if(action==='history-viewport'){
    await wait('document.querySelectorAll(".t100-compare-view canvas").length===2 && '+q('.native-viewports')+'.dataset.time!==undefined',90000)
    const candidate=await evaluate(q('#t100-candidate')+'.value')
    await seek(3500)
    const cameras=()=>evaluate('Array.from(document.querySelectorAll(".t100-compare-view"),v=>{const s=v.t100PlayerScene;return [s.cameraTop.position.x,s.cameraTop.position.y,s.topSceneZoomFactor]})')
    const before=await cameras(),point=await hit(q('.t100-compare-view'),.35)
    await cmd('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',clickCount:1,...point})
    await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',x:point.x+45,y:point.y+10,buttons:1})
    await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',clickCount:1,x:point.x+45,y:point.y+10})
    await cmd('Input.dispatchMouseEvent',{type:'mouseWheel',...point,deltaX:0,deltaY:-100})
    await wait('document.querySelector(".t100-compare-view").t100PlayerScene.topSceneZoomFactor<'+before[0][2])
    const after=await cameras();assert.deepEqual(after[0],after[1]);assert.notDeepEqual(before[0],after[0])
    const times=await evaluate('Array.from(document.querySelectorAll(".identity"),e=>e.dataset.simMs)')
    assert.deepEqual(times,['3500','3500'])
    await pick(q('#t100-native-speed'),'2');await mouseClick(q('#player-controls-play'))
    await wait('Number('+range+'.value)>3750');await mouseClick(q('#player-controls-pause'))
    await screenshot('历史双窗联动-原生底栏')
    await mouseClick(q('#player-controls-stop'));await wait('!'+q('#t100-history'))
    await record({candidate,before,after,times})
  }else if(action==='legacy'){
    await dismissSaved()
    await openRecording(arg)
    await pick(q('#t100-baseline'),arg)
    await wait('Number('+range+'.max)>20000 && '+q('#t100-rerun')+'.disabled')
    const roads=await (await fetch('http://127.0.0.1:9000/hadmapdata?cmd=getallroaddata&mapname=t100_ring.xodr&sampleDistance=20')).json()
    const roadway=roads.array.find(r=>r.roadid===5).array
    function distanceToRoad([x,y]){
      return Math.min(...roadway.slice(1).map((b,i)=>{
        const a=roadway[i],dx=b.x-a.x,dy=b.y-a.y
        const u=Math.max(0,Math.min(1,((x-a.x)*dx+(y-a.y)*dy)/(dx*dx+dy*dy||1)))
        return Math.hypot(x-a.x-u*dx,y-a.y-u*dy)
      }))
    }
    const samples=[]
    for(const t of [5000,20000,10000]){
      await seek(t)
      const measured=await geometry('window.t100Native.player.wrapper.playerScene',JSON.stringify(arg),String(t))
      assert(measured.error_m<.02)
      measured.road5Distance=distanceToRoad(measured.position)
      assert(measured.road5Distance<.02,JSON.stringify(measured))
      assert(measured.actors.length>0 && measured.actors.every(a=>a.error_m<.02),JSON.stringify(measured.actors))
      samples.push(measured)
    }
    const info=await evaluate('({label:'+q('.t100-replay .identity')+'.innerText,rerunDisabled:'+q('#t100-rerun')+'.disabled,candidateCanvases:document.querySelectorAll(".t100-compare-view").length,map:window.t100Native.player.wrapper.playerScene.sceneParser.mapName,central:!!document.querySelector(".stage.t100-player-visible")})')
    assert(info.rerunDisabled&&info.central&&!info.candidateCanvases)
    assert.equal(await historyActive(),'true')
    await screenshot('旧园区单窗回看');await record({...info,samples})
  }else if(action==='editor-final'){
    const info=await status()
    assert.equal(info.scene,arg)
    assert(!info.dirty&&!info.view&&!info.mission&&!info.dialogs.length)
    assert.deepEqual([...info.scenes].sort(),['横车穿行','路口转弯'].sort())
    const pressed=await historyActive()
    assert.equal(pressed,'false')
    await screenshot('最终桌面-'+arg)
    await record({...info,historyPressed:pressed})
  }else if(action==='history-edge'){
    await dismissSaved()
    await openRecording(arg)
    await pick(q('#t100-baseline'),arg)
    await pick(q('#t100-candidate'),version)
    await wait('document.querySelectorAll(".t100-compare-view canvas").length>=2 && '+q('.native-viewports')+'.dataset.time!==undefined')
    async function sides(){
      return evaluate('Array.from(document.querySelectorAll(".t100-compare-view"),(v,i)=>{const scene=v.t100PlayerScene,label=document.querySelectorAll(".identity")[i];return {status:label.dataset.status,name:label.textContent,t:Number(label.dataset.simMs),ego:[...scene.egoMap.values()].some(o=>o.model.visible),vehicles:[...scene.trafficVMap.values()].filter(o=>o.model?.visible).length}})')
    }
    const listings=(await (await fetch('http://127.0.0.1:8786/api/runs')).json()).runs
    const ends=[arg,version].map(id=>listings.find(r=>r.run_id===id).last_ms)
    const first=ends[0]<ends[1]?0:1
    assert(Math.abs(ends[0]-ends[1])>=50)
    await seek(ends[first]+Math.max(50,Math.floor(Math.abs(ends[0]-ends[1])/100)*50))
    const ended=await sides()
    assert(ended[first].status==="ended"&&!ended[first].ego&&!ended[first].vehicles&&ended[1-first].status==="ok"&&ended[1-first].ego,JSON.stringify(ended))
    await screenshot('双窗-提前结束-'+arg.slice(0,8))
    // All production archives sampled every 50ms. Supply the actual archive reader's
    // missing packet from an isolated copy with just one sample omitted.
    assert(/^[a-f0-9]{32}$/.test(arg))
    const t=20000
    const fixture=JSON.parse(execFileSync('python3',['-c',`
import json, pathlib, shutil, sqlite3, sys, tempfile
sys.path.insert(0, 'S/tools/tad_sim')
from history import RecordedRun
source=pathlib.Path('S/runs/tad-sim/runs') / sys.argv[1]
with tempfile.TemporaryDirectory() as tmp:
    dest=pathlib.Path(tmp)
    shutil.copyfile(source/'manifest.json',dest/'manifest.json')
    with sqlite3.connect((source/'history.db').resolve().as_uri()+'?mode=ro',uri=True) as src, sqlite3.connect(dest/'history.db') as db:
        src.backup(db)
        assert db.execute('delete from frames where t=?',(int(sys.argv[2]),)).rowcount == 1
    print(json.dumps(RecordedRun(dest).at(int(sys.argv[2]))))
`,arg,String(t)],{encoding:'utf8'}))
    assert.equal(fixture.status,'missing')
    const route='/api/runs/'+arg+'/frame?native=1&sim_ms='+t
    const key='__t100AcceptanceFetch'
    await evaluate('(()=>{const original=window.fetch;window.'+key+'=original;window.fetch=(input,...args)=>String(input).endsWith('+JSON.stringify(route)+')?Promise.resolve(new Response('+JSON.stringify(JSON.stringify(fixture))+',{headers:{"Content-Type":"application/json"}})):original.call(window,input,...args)})()')
    let missing
    try{
      await seek(t);missing=await sides()
      assert(missing[0].status==="missing"&&!missing[0].ego&&!missing[0].vehicles&&missing[1].status==="ok"&&missing[1].ego,JSON.stringify(missing))
      await screenshot('双窗-隔离缺帧样本-'+arg.slice(0,8))
    }finally{await evaluate('window.fetch=window.'+key+';delete window.'+key)}
    await seek(t+50)
    const restored=await sides();assert(restored.every(o=>o.status==="ok"&&o.ego&&o.vehicles===1),JSON.stringify(restored))
    await fs.writeFile(path.join(out,'回放边界-'+arg.slice(0,8)+'.json'),JSON.stringify({ended,missing,sampleFixture:"在临时副本中删去一个50ms样本",restored},null,2))
    console.log(JSON.stringify({ended,missing,restored}))
  }else if(action==='rerun'||action==='compare'){
    await dismissSaved()
    await openRecording(arg)
    if(await evaluate('t100Native.desktop.playing'))await mouseClick(q('#player-controls-play,#player-controls-pause'))
    if(action==='compare')await pick(q('#t100-baseline'),arg)
    else await pick(q('#t100-baseline'),arg)
    if(action==='rerun'){
      await pick(q('#t100-candidate-planning'),version)
      await pick(q('#t100-candidate-control'),control)
      const existing=await evaluate('Array.from('+q('#t100-candidate')+'.options,o=>o.value)')
      await mouseClick(q('#t100-rerun'))
      const chosen=q('#t100-candidate')+'.value'
      const run=await wait(chosen+' && !'+JSON.stringify(existing)+'.includes('+chosen+') && '+chosen,120000)
      await record({baseline:arg,run,version,control})
    }else{
      await pick(q('#t100-candidate'),version)
      const t=Number(control)
      const range=q('#t100-native-seek')
      await wait(range+'.max>='+t)
      await wait(q('.native-viewports')+'.dataset.time!==undefined && document.querySelectorAll(".t100-compare-view canvas").length>=2')
      await wait('document.querySelectorAll(".run-metrics button").length===2 && '+q('.run-metrics')+'.innerText.includes("（0–")',60000)
      const markers=[]
      for(let index=0;index<2;index++){
        await mouseClick(q('#player-controls-play,#player-controls-pause'))
        const button='document.querySelectorAll(".run-metrics button")['+index+']'
        const label=await evaluate(button+'.textContent')
        const markerTime=Math.round(Number(label.match(/([\d.]+) s/)[1])*1000)
        await mouseClick(button)
        await wait(q('.native-viewports')+'.dataset.time==='+JSON.stringify(String(markerTime)))
        const clocks=await evaluate('Array.from(document.querySelectorAll(".identity"),e=>Number(e.dataset.simMs))')
        assert.deepEqual(clocks,[markerTime,markerTime])
        assert.equal(await evaluate('t100Native.desktop.playing'),false)
        markers.push({label,clocks,paused:true})
      }
      const metrics=await evaluate(q('.run-metrics')+'.innerText')
      await seek(t)
      assert.equal(await historyActive(),'true')
      const sides=await evaluate('Array.from(document.querySelectorAll(".t100-replay .identity"),e=>({label:e.innerText,status:e.dataset.status,t:e.dataset.simMs}))')
      assert.deepEqual(sides.map(s=>s.t),[String(t),String(t)])
      const raw=await evaluate('(async()=>Promise.all('+JSON.stringify([arg,version])+'.map(async id=>{const r=await(await fetch("http://127.0.0.1:8786/api/runs/"+id+"/frame?native=1&sim_ms='+t+'")).json();return {id,status:r.status,t:r.sample_ms,x:r.frame?.x,y:r.frame?.y,actors:r.frame?.objects?.length}})))()')
      const meshes=await Promise.all([arg,version].map((id,index)=>geometry('document.querySelectorAll(".t100-compare-view")['+index+'].t100PlayerScene',JSON.stringify(id),String(t))))
      for(const side of meshes)assert(side.error_m<.02,JSON.stringify(side))
      assert.deepEqual(meshes[0].camera,meshes[1].camera)
      await screenshot('双窗-'+arg.slice(0,8)+'-'+version.slice(0,8))
      await mouseClick(q('#player-controls-play,#player-controls-pause'));await wait('Number('+range+'.value)!=='+t)
      if(await evaluate('t100Native.desktop.playing'))await mouseClick(q('#player-controls-play,#player-controls-pause'))
      const paused=await evaluate(range+'.value')
      await new Promise(ok=>setTimeout(ok,250));assert.equal(await evaluate(range+'.value'),paused)
      await record({sides,raw,meshes,paused,markers,metrics})
    }
  }else throw Error('未知验收动作 '+action)
}catch(e){console.error(e.message,JSON.stringify(await status().catch(()=>null)));process.exitCode=1}
finally{ws.close()}

async function weatherSample(id){
  const f='t100Navigation.current().frame',w=f+'.weather'
  await wait('t100Navigation.current().sample_ms>6000 && '+w+'.current?.values.rain_mmh===30',30000)
  if(await evaluate('t100Native.desktop.phase!=="paused"'))await mouseClick(q('#player-controls-pause'))
  await wait('t100Native.desktop.phase==="paused"')
  await wait(q('#t100-weather-view')+'?.innerText.includes("30.00 mm/h")')
  const sample=await evaluate('({time:'+f+'.sdk_ms,weather:'+w+',sensor:'+f+'.observation.capture.weather})')
  assert.equal(sample.sensor.front_m,12.5)
  assert.equal(sample.weather.applied_motion.mu,.25)
  assert.equal(sample.weather.algorithm.message.weather_type,2)
  await screenshot('天气联动')
  await evaluate('t100Navigation.stop()')
  await record({id,sample})
}
