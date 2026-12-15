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
try{
  await wait('!!document.getElementById("app")?.__vue_app__?.config.globalProperties.$store?.state.scenario',120000)
  if(action==='refresh'){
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
    await dismissSaved();await click(q('#shortcut-planner-config'))
    const scheme=version+' + '+control
    await set(q('#t100-schemes'),scheme);await click(q('#t100-apply'))
    await wait(q('.module-feedback')+'.textContent==='+JSON.stringify('已应用 '+scheme))
    await evaluate(store+'.commit("mission/updateState",{currentMission:null})')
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
  }else if(action==='catalog'){
    await saveCurrent()
    await mouseClick(q('#shortcut-open'));await wait(row('路口转弯'))
    const getRows=()=>evaluate('Array.from(document.querySelectorAll(".el-table-v2__row"),s=>s.innerText.split(/\\s+/).find(v=>v.endsWith(".sim"))).filter(Boolean)')
    const a=await getRows();assert(a.includes("路口转弯.sim")&&a.includes("横车穿行.sim"),JSON.stringify(a));await screenshot('快捷打开场景')
    await click(find('.scenario-management button','关闭'))
    await menu('1.2');await wait(row('路口转弯'))
    const b=await getRows();assert.deepEqual(a,b);await screenshot('文件菜单打开场景')
    await click(find('.scenario-management button','关闭'));await record({a,b})
  }else if(action==='modules'){
    await wait('document.getElementById("app")?.__vue_app__?.config.globalProperties.$store && typeof window.t100Modules?.mount==="function"',120000)
    await dismissSaved()
    await menu('3.3')
    await wait(q('.module-management .t100-settings:not([aria-busy]) select option'))
    await mouseClick(q('#t100-scan-default'))
    const available=await wait('document.querySelectorAll("[data-package]").length===4 && Array.from(document.querySelectorAll("[data-package]"),b=>b.dataset.package)')
    const names=['C1_Control','C2_Control','P1_Planning','P2_Planning']
    assert.deepEqual(available.sort(),names)
    for (const name of names) {
      await mouseClick(q('[data-package="'+name+'"]'))
      await wait(q('.module-feedback')+'.textContent==='+JSON.stringify('已导入 '+name))
    }
    const checks=[]
    for(const [label,planning,control] of [['路口试验','P2_Planning','C1_Control'],['另一组合','P1_Planning','C2_Control']]) {
      const dragged=await evaluate(`(()=>{const drag=(id,role)=>{
        const from=document.querySelector('[data-module="'+id+'"]'),to=document.getElementById('t100-slot-'+role)
        const dt=new DataTransfer()
        from.dispatchEvent(new DragEvent('dragstart',{bubbles:true,dataTransfer:dt}))
        to.dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:dt}))
        return to.dataset.member===id
      };return drag(${JSON.stringify(planning)},'planning')&&drag(${JSON.stringify(control)},'control')})()`)
      assert(dragged,'模块拖放失败')
      await fill(q('#t100-scheme-name'),label)
      const exists=await evaluate('Array.from('+q('#t100-schemes')+'.options).some(o=>o.value==='+JSON.stringify(label)+')')
      if(!exists){
        await mouseClick(q('#t100-save-scheme'))
        await wait(q('.module-feedback')+'.textContent==='+JSON.stringify('已保存 '+label))
      }
      const current=await evaluate('(async()=>(await(await fetch("http://127.0.0.1:8786/api/config?roads=0")).json()).schemes.find(v=>v.name==='+JSON.stringify(label)+'))()')
      assert.equal(current.planning,planning);assert.equal(current.control,control)
      checks.push(current)
    }
    const feedback=q('.module-feedback')
    const rejections=[]
    await mouseClick(q('#t100-save-scheme'))
    rejections.push(await wait(feedback+'.dataset.error==="true" && '+feedback+'.textContent.includes("同名") && '+feedback+'.textContent'))
    await mouseClick(q('#t100-slot-control'))
    await evaluate(`(()=>{const dt=new DataTransfer();dt.setData('text/plain','P2_Planning');
      document.getElementById('t100-slot-control').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:dt}))})()`)
    assert.equal(await evaluate(q('#t100-slot-control')+'.dataset.member'),'')
    rejections.push(await wait(feedback+'.textContent.includes("只接受") && '+feedback+'.textContent'))
    await mouseClick(q('#t100-save-scheme'))
    rejections.push(await wait(feedback+'.textContent.includes("各选择") && '+feedback+'.textContent'))
    await mouseClick(q('[data-module="C2_Control"]'))
    await fill(q('#t100-scheme-name'),'')
    await mouseClick(q('#t100-save-scheme'))
    rejections.push(await wait(feedback+'.textContent.includes("名称") && '+feedback+'.textContent'))
    await fill(q('#t100-scheme-name'),'另一组合')
    await mouseClick(q('[data-module="P1_Planning"]'))
    await screenshot('模块包与命名模组')
    await evaluate(store+'.commit("mission/updateState",{currentMission:null})')
    await record({modules:names,schemes:checks,rejections})
  }else if(action==='configure'){
    await click(q('#shortcut-planner-config'))
    const name=arg||version+' + '+control
    await set(q('#t100-schemes'),name)
    await click(q('#t100-apply'))
    await wait(q('.module-feedback')+'.textContent==='+JSON.stringify('已应用 '+name))
    await screenshot('主车配置-'+name)
    const info=await status();assert.equal(info.controller,name)
    // Native mission close, as used by the dialog's close button.
    await evaluate(store+'.commit("mission/updateState",{currentMission:null})')
    await record(info)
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
  }else if(action==='drive'){
    await openScene(arg)
    const selectedName=(await status()).controller
    const config=await (await fetch('http://127.0.0.1:8786/api/config?roads=0')).json()
    const selected=config.schemes.find(s=>s.name===selectedName)
    assert.equal(selected?.planning,version);assert.equal(selected?.control,control)
    await dismissSaved()
    await mouseClick(q('#t100-nav-goal'));await mouseClick(q('#t100-record'));await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    const id=await wait(q('#t100-status')+'.dataset.sampleMs && '+q('#t100-status')+'.dataset.runId',120000)
    await wait('Number('+q('#t100-status')+'.dataset.sampleMs)>1500')
    await screenshot('原生播放-'+arg+'-'+version+'-'+control+'-'+id.slice(0,8))
    await record({run:id,...await status()})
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
