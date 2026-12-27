// Desktop acceptance driver for the pinned official Electron renderer.
import assert from 'node:assert/strict'
import {createHash,randomUUID} from 'node:crypto'
import fs from 'node:fs/promises'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {execFileSync} from 'node:child_process'

const [action='catalog',arg='',version='',control='',port='8791']=process.argv.slice(2)
const formalReview=['formal-report','formal-sample','formal-gap','formal-evidence','formal-interruption'].includes(action)
const targets=await (await fetch('http://127.0.0.1:'+Number(port)+'/json/list')).json()
const target=targets.find(t=>t.url.includes('/resources/app/build/electron/index.html'))
assert(target,'TAD Sim 场景编辑器未打开')
if(formalReview){
  assert(/^s-replay-[a-z0-9_]{8}$/.test(path.basename(process.cwd())))
  assert.equal(fileURLToPath(target.url),path.resolve('S/runs/tad-sim/desktop/application/resources/app/build/electron/index.html'),'点验窗口与回放副本不符')
}
const ws=new WebSocket(target.webSocketDebuggerUrl)
await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no})
const calls=new Map();let seq=0
const messages=[]
ws.onmessage=e=>{const r=JSON.parse(e.data);if(r.method==='Runtime.consoleAPICalled'&&['error','warning'].includes(r.params.type))messages.push(r.params.args.map(a=>a.description||a.value).join(' ').slice(0,700));if(r.method==='Log.entryAdded')messages.push(r.params.entry.text+' '+(r.params.entry.url||''));if(r.method==='Runtime.exceptionThrown')messages.push(r.params.exceptionDetails.exception?.description||r.params.exceptionDetails.text);const f=calls.get(r.id);if(f){calls.delete(r.id);r.error?f[1](Error(r.error.message)):f[0](r.result)}}
ws.onclose=()=>{for(const [,reject] of calls.values())reject(Error('TAD Sim 窗口已关闭'));calls.clear()}
function cmd(method,params={}){return new Promise((ok,no)=>{calls.set(++seq,[ok,no]);ws.send(JSON.stringify({id:seq,method,params}))})}
async function evaluate(expression){const r=await cmd('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value}
async function wait(expression,ms=30000){const end=Date.now()+ms;do{const r=await evaluate(expression);if(r)return r;await new Promise(f=>setTimeout(f,formalReview?50:200))}while(Date.now()<end);throw Error('等待超时 '+expression)}
const out=path.resolve('S/runs/tad-sim/desktop-verification')
if(formalReview)assert.equal(await fs.realpath(path.dirname(out)),path.dirname(out))
await fs.mkdir(out,{recursive:true})
if(formalReview)assert.equal(await fs.realpath(out),out)
const screenshots={}
async function saveEvidence(file,data){
  if(!formalReview)return fs.writeFile(file,data)
  assert.equal(path.dirname(file),out)
  const part=file+'.'+randomUUID()+'.part'
  await fs.writeFile(part,data,{flag:'wx'})
  await fs.rename(part,file)
}
async function screenshot(name){
  if((action.startsWith('q18')||action==='pilot-replay'||action.startsWith('formal-'))&&await evaluate('document.hidden'))await cmd('Page.bringToFront')
  const {data}=await cmd('Page.captureScreenshot',{format:'png'})
  const png=Buffer.from(data,'base64'),filename=name+'.png'
  if(formalReview){
    assert.equal(png.subarray(0,16).toString('hex'),'89504e470d0a1a0a0000000d49484452')
    assert.equal(png.subarray(-12).toString('hex'),'0000000049454e44ae426082')
    const width=png.readUInt32BE(16),height=png.readUInt32BE(20)
    assert(width&&height&&!screenshots[filename])
    screenshots[filename]={width,height,sha256:createHash('sha256').update(png).digest('hex')}
  }
  await saveEvidence(path.join(out,filename),png)
}
async function record(value){
  const run=(action==='drive'||action==='rerun')&&value.run?value.run.slice(0,8):''
  const filename=[action,arg.slice(0,8),version.slice(0,12),control,run].filter(Boolean).join('-')
  if(formalReview){
    assert.equal(Object.keys(screenshots).length,['formal-gap','formal-interruption'].includes(action)?1:2)
    value.screenshots=screenshots
    value.heapBytes=await evaluate('performance.memory?.usedJSHeapSize')
  }
  await saveEvidence(path.join(out,filename+'.json'),JSON.stringify(value,null,2))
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
  const max=Number(await wait(range+'.max')),min=Number(await evaluate(range+'.min'))
  assert(t>=0 && t<=max)
  await mouseClick(range)
  await evaluate('('+range+').focus()')
  const begin=await hit(range,.04),end=await hit(range,Math.max(.001,Math.min(.999,(t-min)/(max-min))))
  await cmd('Input.dispatchMouseEvent',{type:'mousePressed',...begin,button:'left',clickCount:1})
  await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...end,button:'left',buttons:1})
  await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',...end,button:'left',clickCount:1})
  const value=Number(await evaluate(range+'.value')),width=await evaluate(range+'.clientWidth')
  assert(Math.abs(t-value)<=Math.max(200,(max-min)*18/width),'原生进度条落点超出滑块半径 '+JSON.stringify({t,value,width,max}))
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
async function focusRoute(){
  await wait('!'+q('.scenario-management')+'&&!'+q('.el-loading-mask'),60000)
  // A saved zone may open at city scale. Frame the route in the native top camera.
  return evaluate(`(()=>{
    const s=t100Native.editor.wrapper.simuScene,cam=s.cameraTop,curve=s.sceneParser.planners[0].route.curve.Points()
    const p=curve[0].clone().lerp(curve[curve.length-1],.5)
    const h=40/Math.tan(cam.fov*Math.PI/360)
    s.editorControls.target.copy(p)
    cam.position.set(p.x,p.y-1e-10,p.z+h)
    s.editorControls.update();s.onTopCameraChange(true)
    cam.updateMatrixWorld(true);s.renderScene()
    return s.sceneParser.planners[0].route.curve.Boxes().length
  })()`)
}
async function readyNavigation(policy='auto'){
  const select=q('#t100-record'),confirm=q('#t100-confirm-goal')
  await wait(select,120000)
  assert.equal(await evaluate(select+'.value'),'auto')
  if(policy!=='auto')await pick(select,policy)
  if(await evaluate('!!'+q('#t100-save-now'))){
    await mouseClick(q('#t100-save-now'))
    await wait('!'+state+'.isDirty')
    await dismissSaved()
  }
  await wait(confirm+' && (!'+confirm+'.disabled || '+q('.t100-check.blocked')+')')
  assert.equal(await evaluate(confirm+'.disabled'),false,await evaluate(q('.t100-check')+'.innerText'))
  assert.equal(await evaluate(select+'.value'),policy)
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
// The v1 viewer places each recorded wall at its own geodetic anchor.
// Compare native triangles in world coordinates against the archived faces.
function measureWalls(scene,objects) {
  const walls=objects.filter(o=>o.analytic_wall)
  const meshes=scene.scene.children.filter(m=>m.userData?.recordedWall)
  if(meshes.length!==walls.length)throw Error('回放墙体数量不符')
  const ids=new Set(), triangles=[4,5,6,4,6,7,3,2,1,3,1,0]
  for(let i=0;i<4;i++){
    const j=(i+1)%4
    triangles.push(i,j,4+j,i,4+j,4+i)
  }
  return walls.map(o=>{
    const id=String(o.id)
    const found=meshes.filter(m=>m.userData.recordedObjectId===id)
    if(ids.has(id)||found.length!==1)throw Error('回放墙体编号不符 '+id)
    ids.add(id)
    const m=found[0],g=m.geometry
    const p=g.getAttribute('position'), normals=g.getAttribute('normal')
    const kind=o.analytic_wall.kind
    const count=kind==='sector'?192:kind==='polygon'?1:0
    if(!count||!m.visible||!m.material.visible||!g.isBufferGeometry||g.index!==null||
       !p||p.itemSize!==3||p.count!==36*count||normals?.count!==p.count||
       !(g.boundingSphere?.radius>0)||o.wall_faces?.length!==count||!(o.height>0))
      throw Error('原生墙体或面数不符 '+id)
    m.updateMatrixWorld(true)
    const w=m.position.clone()
    let worst=0, i=0
    for(const face of o.wall_faces){
      if(face.length!==4)throw Error('原始端面不完整 '+id)
      const points=face.map(([lon,lat])=>scene.hadmap.ct.lonlat2xyz(lon,lat,0))
      for(const k of triangles){
        w.set(p.getX(i),p.getY(i),p.getZ(i)).applyMatrix4(m.matrixWorld)
        const [x,y]=points[k%4]
        worst=Math.max(worst,Math.hypot(w.x-x,w.y-y,w.z-(k<4?0:o.height)))
        i++
      }
    }
    if(i!==p.count||!(worst<.02))throw Error('回放墙体顶点位置不符 '+id)
    return {id,kind,parts:count,vertices:i,error_m:worst,visible:m.visible}
  })
}
async function geometry(sceneExpr,runExpr,timeExpr) {
  return evaluate('(async()=>{const scene='+sceneExpr+',run='+runExpr+',t=Number('+timeExpr+');'+
    'const ego=Array.from(scene.egoMap.values())[0],position=ego.model.position.toArray();'+
    'const actors=[...scene.trafficVMap,...scene.trafficPMap,...scene.trafficOMap].map(([id,a])=>({id,position:a.model?.position?.toArray()}));'+
    'for(const m of scene.scene.children)if(m.userData?.recordedObjectId!=null)actors.push({id:m.userData.recordedObjectId,position:m.position.toArray(),size:m.scale.toArray(),visible:m.visible,recordedBox:!m.userData.recordedWall,recordedWall:!!m.userData.recordedWall});'+
    'const r=await(await fetch("http://127.0.0.1:8786/api/runs/"+run+"/frame?native=1&sim_ms="+t)).json();'+
    'const xyz=(lon,lat)=>scene.hadmap.ct.lonlat2xyz(lon,lat,0),delta=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);'+
    'const walls=('+measureWalls.toString()+')(scene,r.native.objects);'+
    'const expected=xyz(r.native.ego[0],r.native.ego[1]);const camera={position:scene.cameraTop.position.toArray(),rotation:scene.cameraTop.quaternion.toArray(),zoom:scene.topSceneZoomFactor};return {t,camera,walls,sample:r.sample_ms,position,expected,error_m:delta(position,expected),objectIds:r.native.objects.map(o=>String(o.id)),actors:actors.map(a=>{const o=r.native.objects.find(x=>String(a.recordedBox||a.recordedWall?x.id:x.native_id??x.id)===String(a.id));if(!o||!a.position)return a;const p=a.recordedBox||a.recordedWall?xyz(o.lon,o.lat):xyz(o.native_lon??o.lon,o.native_lat??o.lat);return {...a,expected:p,error_m:delta(a.position,p),expectedSize:[o.length,o.width,o.height]}})}})()')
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
  if(action==='review-state'){
    console.log(await evaluate('({layers:document.querySelector("#t100-layers")?.dataset.run,baseline:document.querySelector("#t100-baseline")?.value,max:document.querySelector("#t100-native-seek")?.max,playing:!!window.t100HistoryPlayback,nav:window.t100Native.desktop.nav,phase:window.t100Native.desktop.phase})'))
  }else if(action==='rollback'){
    assert(process.cwd().startsWith('/tmp/s-return-'))
    const before=await runIds()
    await openScene('横车穿行');await saveCurrent();await dismissSaved()
    assert(!await evaluate('!!window.t100Batches||!!window.t100Analysis'))
    await openRecording(arg)
    await wait('Number('+range+'.max)>4000')
    await seek(4000)
    assert.deepEqual(await runIds(),before)
    await screenshot('关闭新入口-旧版回放')
    await record({before,scene:(await status()).scene,run:arg,ms:4000,newEntry:false})
  }else if(formalReview){
    const sample=action==='formal-sample', gap=action==='formal-gap', evidence=action==='formal-evidence'
    assert((gap?/^S0[1-9]$/:/^[a-f0-9]{32}$/).test(arg)&&/^\d+$/.test(version)&&/^\d+$/.test(control))
    const at=Number(version)
    if(await evaluate('!!'+q('#t100-batch'))){
      await wait('!'+q('#t100-batch button:disabled'),90000)
      if(await evaluate('!!'+q('#t100-batch[open]'))){
        await evaluate(q('#bc-close')+'.scrollIntoView({block:"center"})')
        await mouseClick(q('#bc-close'))
      }
      await wait('!'+q('#t100-batch'))
    }
    if(await evaluate('!!'+q('#t100-history'))){
      await wait('!'+q('#t100-batch'),90000)
      await mouseClick(find('.history-actions button','退出回放'))
      await wait('!'+q('#t100-history')+'&&!window.t100HistoryPlayback')
    }
    if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
    if(!await evaluate('!!'+q('#t100-batch'))){
      // A read-only list hides the settings button and moves this control.
      // Wait for the list response before sampling the mouse coordinates.
      await wait(q('#t100-batches')+'?.textContent==="正式基线报告与回放"&&'+q('#t100-project-recordings [data-run-id]'))
      await evaluate(q('#t100-batches')+'.scrollIntoView({block:"center"})')
      await mouseClick(q('#t100-batches'))
    }
    await wait(q('#bc-type')+'?.options.length===6&&!'+q('#bc-load')+'?.disabled||'+q('#bc-message')+'?.textContent',90000)
    assert.equal(await evaluate(q('#bc-message')+'.textContent'),'')
    const review=await evaluate(q('#t100-batch')+'.dataset.review')
    assert(/^[a-f0-9]{64}$/.test(review),'正式点验须使用 --snapshot 绑定快照')
    if(process.argv[7])assert.equal(review,process.argv[7],'点验副本或报告摘要不同')
    const binding={review,reused:await evaluate(q('#t100-batch')+'.dataset.reused==="true"')}
    assert(await evaluate(q('#bc-resume')+'.hidden'))
    for(const name of ['name','start','limit','choice']){
      assert(await evaluate(q('#bc-'+name)+'.getClientRects().length===0'),name+' 应在正式回放中隐藏')
    }
    const batch=await evaluate(q('#bc-batch')+'.value')
    assert.equal(batch,'Q28-formal-6da29a8093aa3406')
    const types=await evaluate('Array.from('+q('#bc-type')+'.options,o=>o.value).sort()')
    assert.deepEqual(types,['九类专项','基线总览','基线版本','失败用例','稳定性','能力缺口'].sort())
    const key='#bc-results [data-slot="'+control+'"]'
    const center=async expr=>{
      await wait(expr)
      await evaluate(expr+'.scrollIntoView({block:"center",inline:"nearest"})')
    }
    if(gap){
      await set(q('#bc-type'),'能力缺口')
      await center(q(key+' strong'))
      const description=await evaluate(q(key)+'.innerText')
      assert(description.includes(arg+' · 位置 '+control+' · ')&&description.includes('不支持')&&description.includes('未执行'))
      assert(!await evaluate('!!'+q(key+' button[data-run]')))
      await screenshot('正式缺口-'+control)
      await record({batch,types,slot:Number(control),category:arg,description,...binding})
    }else if(action==='formal-interruption'){
      const expected={
        '3943':['b1ce8fcbe04d4344a180e614390b39f0',1,1032,51550],
        '3945':['48cb581621e84bc8875648d9d2b3d8eb',3,724,36150],
        '4276':['1203a2c8e4204101a8d750908cf80d2e',2,763,38100,'补测',3945]
      }
      assert(Object.hasOwn(expected,control))
      const [token,rep,frames,last,kind='原始',parent]=expected[control]
      assert.equal(arg,token)
      assert.equal(at,last)
      await set(q('#bc-type'),'失败用例')
      const marker=q(key+' [data-interruption="'+arg+'"]')
      await center(marker)
      const description=await evaluate(q(key)+'.innerText')
      const origin=parent?' · 来源位置 '+parent:''
      assert(description.includes('S09 · 位置 '+control+' · '+kind+' #'+rep+origin+' · 执行中断'))
      assert.equal(await evaluate(marker+'.innerText'),'锁定中断前缀 · '+frames+' 帧 · 0–'+last+' ms · 缺失 '+(last+50)+' ms 末帧 · 无完整回放')
      assert(!await evaluate('!!'+q(key+' button[data-run]')))
      await screenshot('正式中断-'+control)
      await record({batch,types,slot:Number(control),interruption:arg,lastMs:at,description,...binding})
    }else{
    await set(q('#bc-type'),sample?'九类专项':evidence?'能力缺口':'失败用例')
    let section=''
    if(sample){
      const group='#bc-results details[data-positions~="'+control+'"]'
      await wait(q(group))
      assert.equal(await evaluate('document.querySelectorAll('+JSON.stringify(group)+').length'),1)
      section=await evaluate(q(group)+'.closest("[data-section]").dataset.section')
      assert(/^S0[1-9]$/.test(section))
      for(const sel of ['#bc-results [data-section="'+section+'"]',group,key+' details[data-moments="'+arg+'"]']){
        await wait(q(sel))
        if(!await evaluate(q(sel)+'.open')){
          const summary=q(sel+'>summary')
          await center(summary)
          await mouseClick(summary)
          await wait(q(sel)+'.open')
        }
      }
    }
    const jump=q(key+(sample?' details[data-moments="'+arg+'"]':evidence?' >':'')+' button[data-run="'+arg+'"][data-at="'+at+'"]')
    await wait(jump)
    await evaluate(jump+'.scrollIntoView({block:"center"})')
    const description=await evaluate(q(key)+'.innerText')
    assert(description.includes('位置 '+control+' · '))
    if(evidence){
      const detail={
        report:await evaluate(q('#bc-type')+'.value'),
        heading:await evaluate(q(key+' > strong')+'.innerText'),
        reason:await evaluate(q(key+' > p:first-of-type')+'.innerText'),
        follow:await evaluate(q(key+' > p:last-of-type')+'.innerText'),
        entry:await evaluate(jump+'.innerText')
      }
      assert.equal(detail.report,'能力缺口')
      assert(detail.heading.includes(' · 位置 '+control+' · ')&&detail.heading.includes(' · 证据不足'))
      assert(detail.reason.trim()&&detail.reason!=='缺少原因'&&detail.follow.startsWith('证据复查 · '))
      assert(detail.entry==='回放判定帧'||(detail.entry==='查看原始录制'&&at===0))
      binding.evidence=detail
    }
    const tag=sample?section+'-'+control+'-'+at:control
    await screenshot((sample?'专项报告-':evidence?'缺证报告-':'正式报告-')+tag)
    await mouseClick(jump)
    await wait('!'+q('#t100-batch')+'||'+q('#bc-message')+'?.textContent',90000)
    assert.equal(await evaluate(q('#bc-message')+'?.textContent||""'),'')
    assert.equal(await evaluate(q('#t100-history .history-actions [role=alert]')+'?.textContent'),'')
    await wait('!!window.t100HistoryPlayback&&'+q('#t100-baseline')+'?.value==='+JSON.stringify(arg),90000)
    await wait(q('#t100-layers')+'?.dataset.time==="'+at+'" && '+q('#t100-history .identity')+'?.dataset.simMs==="'+at+'"',90000)
    const observed=await evaluate('({identity:'+q('#t100-history .identity')+'.dataset.runId,status:'+
      q('#t100-history .identity')+'.dataset.status,layers:'+q('#t100-layers')+'.dataset.run,readonly:'+q('#t100-rerun')+'.hidden})')
    assert.deepEqual(observed,{identity:arg,status:'ok',layers:arg,readonly:true})
    const measured=await geometry('t100Native.player.wrapper.playerScene',JSON.stringify(arg),String(at))
    assert(Number.isFinite(measured.error_m)&&measured.error_m<.02&&measured.sample===at,JSON.stringify(measured))
    await wait('!'+q('#t100-batch'),90000)
    const egoCount=await evaluate('t100Native.player.wrapper.playerScene.egoMap.size')
    assert.equal(egoCount,1)
    await screenshot((sample?'专项回放-':evidence?'缺证回放-':'正式回放-')+tag)
    await record({batch,types,section,slot:Number(control),run:arg,ms:at,description,measured,egoCount,observed,...binding})
    }
  }else if(action==='batch-open'){
    assert(process.cwd().startsWith('/tmp/s-batch-'))
    if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
    if(!await evaluate('!!'+q('#t100-batch'))){
      await wait(q('#t100-batches'))
      await evaluate(q('#t100-batches')+'.scrollIntoView({block:"center"})')
      await mouseClick(q('#t100-batches'))
    }
    await wait(q('#bc-batch'))
    await set(q('#bc-batch'),'city-tool-check')
    await mouseClick(q('#bc-load'))
    await wait(q('#bc-results')+'?.innerText.includes("1 组")')
    await mouseClick(q('#bc-results>details>summary'))
    const line=q('#bc-results>details>details:last-child>summary')
    await evaluate(line+'.scrollIntoView({block:"center"})');await mouseClick(line)
    const jump=find('#bc-results button','回放')
    await wait(jump)
    await evaluate(jump+'.scrollIntoView({block:"center"})')
    await screenshot('城区日常批次')
    await mouseClick(jump)
    await wait('!!window.t100HistoryPlayback&&'+q('#t100-baseline')+'?.value==='+JSON.stringify(arg),90000)
    await seek(4000)
    await screenshot('城区批次回放')
    await record({run:arg,ms:4000})
    await mouseClick(find('button','退出回放'))
  }else if(action==='six-views'){
    assert(process.cwd().startsWith('/tmp/s-batch-'))
    const views=[],before=await runIds()
    const first=before.find(x=>x.startsWith('b074981e')),second=before.find(x=>x.startsWith('bba24769'))
    assert(first&&second)
    let size
    const resize=async(width,height)=>{
      size=width+'x'+height
      await cmd('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
      await wait('innerWidth==='+width+'&&innerHeight==='+height)
      await evaluate('new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(1))))')
    }
    const capture=async(group,controls,source)=>{
      const points={}
      for(const selector of controls)points[selector]=await hit(q(selector))
      const shot=group+'-'+size
      await screenshot(shot)
      views.push({shot,source,points})
    }
    const sizes=[[1200,720],[1600,900]]
    const exit=async()=>{
      if(await evaluate('!!'+q('#t100-history'))){
        await mouseClick(find('button','退出回放'))
        await wait('!'+q('#t100-history'))
      }
      if(await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-scenario-edit'))
    }
    try{
      if(arg==='edit'){
        await exit()
        await openScene('横车穿行')
        await saveCurrent();await dismissSaved()
        for(const s of sizes){
          await resize(...s)
          const bar=q('#t100-fold-left')
          await mouseClick(bar);await mouseClick(bar)
          await capture('01-原生场景',['#t100-events','#t100-business','#t100-zone'],(await status()).scene)
          await mouseClick(q('#t100-events'))
          await wait(q('#t100-event-panel output')+'?.textContent')
          await capture('01-事件',['#t100-event-panel #close','#t100-event-panel #new'],'场景事件配置')
          await mouseClick(q('#t100-event-panel #close'))
          await openAlgorithms()
          await capture('06-主车',['#t100-version-planning','#t100-version-control'],(await sceneVersion()).selected)
          await closeConfig()
          await mouseClick(q('#t100-nav-goal'));await readyNavigation()
          await capture('02-导航',['#t100-confirm-goal','#t100-record'],await evaluate(q('.t100-goal-panel')+'.innerText'))
          await mouseClick(q('#t100-cancel-goal'))
          await wait('!'+q('.t100-goal-panel'))
        }
      }else if(arg==='replay'){
        await saveCurrent()
        await dismissSaved()
        if(await evaluate(q('#t100-analysis canvas')+'?.clientWidth>0'))await mouseClick(find('#t100-analysis button','收起分析'))
        for(const s of sizes){
          await resize(...s)
          const choose=async id=>{
            if(await evaluate(q('#t100-baseline')+'?.value')!==id)await openRecording(id)
            await wait(q('#t100-layers')+'?.dataset.run==='+JSON.stringify(id)+'&&Number('+range+'.max)>4000',90000)
            await wait(q('.native-viewports')+'?.dataset.time!==undefined && !'+q('.el-loading-mask'))
            await new Promise(resolve=>setTimeout(resolve,900))
          }
          await choose(second);await choose(first)
          await seek(4000)
          const layer=q('#t100-layers')
          await wait(layer+'.dataset.time==="4000"')
          const sc='t100Native.player.wrapper.playerScene'
          const zoom=await evaluate(sc+'.topSceneZoomFactor')
          await cmd('Input.dispatchMouseEvent',{type:'mouseWheel',...await hit(q('.stage>.player')),deltaX:0,deltaY:-105})
          await wait(sc+'.topSceneZoomFactor<'+zoom)
          const measured=await geometry(sc,JSON.stringify(first),'4000')
          assert(measured.error_m<.02)
          await capture('05-录制切换',['#t100-native-seek','#t100-rerun'],{first,second,ms:4000,error:measured.error_m,zoom})
          if(!await evaluate(q('#t100-analysis canvas')+'?.clientWidth>0'))await mouseClick(find('#t100-analysis button','运行分析'))
          await wait(q('#t100-analysis canvas')+'?.clientWidth>0 && '+q('#t100-analysis canvas')+'.height>300')
          await new Promise(resolve=>setTimeout(resolve,600))
          await mouseClick(find('#t100-analysis button','下一帧'))
          await wait(layer+'.dataset.time==="4050"')
          await capture('03-分析',['#t100-analysis input[type=range]'],{first,ms:4050})
          await mouseClick(find('#t100-analysis button','收起分析'))
          if(s===sizes.at(-1)){
            await mouseClick(find('button','退出回放'))
            await wait('!'+q('#t100-history'))
          }
        }
      }else if(arg==='live'){
        await exit()
        await openScene('横车穿行')
        if(!await evaluate('t100Native.desktop.nav')){
          await mouseClick(q('#t100-nav-goal'))
          await readyNavigation('off')
          await mouseClick(q('#t100-confirm-goal'))
          await wait('t100Native.desktop.phase==="running"&&t100Navigation.current()?.sample_ms>2500',190000)
        }
        if(await evaluate('t100Native.desktop.phase==="running"'))await mouseClick(q('#player-controls-pause'))
        await wait('t100Native.desktop.phase==="paused"')
        for(const s of sizes){
          await resize(...s)
          const source=await evaluate('({run:t100Navigation.current().frame.world.token,ms:t100Navigation.current().sample_ms})')
          await capture('02-实况',['#t100-intervene','#t100-single-step'],source)
          await mouseClick(q('#t100-intervene'))
          await wait(q('#iv-measure')+'?.textContent')
          await fill(q('#iv-yaw'),'90')
          await capture('04-干预',['#iv-yaw','#iv-close'],source)
          await mouseClick(q('#iv-close'))
          await mouseClick(q('#t100-single-step'))
          await wait('t100Navigation.current().sample_ms==='+String(source.ms+50))
        }
        await evaluate('t100Navigation.stop()')
        await wait('!t100Native.desktop.nav',90000)
      }else throw Error('未知六组检查')
      assert.deepEqual(await runIds(),before)
      await record({views,before})
    }finally{await cmd('Emulation.clearDeviceMetricsOverride')}
  }else if(action==='batch-report'){
    assert(process.cwd().startsWith('/tmp/s-batch-'))
    if(await evaluate('document.body.innerText.includes("继续播放会自动保存场景")')){
      await mouseClick(find('.el-message-box button','取消'))
      await wait('!document.body.innerText.includes("继续播放会自动保存场景")')
    }
    await saveCurrent()
    await dismissSaved()
    if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
    if(!await evaluate('!!'+q('#t100-batch')))await mouseClick(q('#t100-batches'))
    await wait(q('#bc-batch'))
    await set(q('#bc-batch'),'demo')
    await mouseClick(q('#bc-load'))
    await wait(q('#bc-results')+'.innerText.includes("计划配对 60")')
    const text=await evaluate(q('#bc-results')+'.innerText')
    for(const s of ['46/60','50/60','可比 55','分母 55','分母 53','条件不同 2','场景未触发 1','数据缺失 2'])assert(text.includes(s),text)
    await screenshot('批量总览')
    await set(q('#bc-filter'),'不一致')
    const section=q('#bc-results>details>summary'),row=q('#bc-results>details>details:last-child>summary')
    await mouseClick(section)
    await evaluate(row+'.scrollIntoView({block:"center"})')
    await mouseClick(row)
    await wait(q('#bc-results')+'.innerText.includes("碰撞")')
    const detail=await evaluate(q('#bc-results')+'.innerText')
    assert(detail.includes('400 ms'))
    await screenshot('批量失败明细')
    await evaluate(q('#bc-export')+'.scrollIntoView({block:"center"})')
    await mouseClick(q('#bc-export'))
    const exported=await wait(q('#bc-message')+'.innerText.includes("已导出")&&'+q('#bc-message')+'.innerText')
    const files=await fs.readdir(exported.split(' · ')[1])
    assert.equal(files.length,6)
    await record({source:'test_campaign_reports.example · Q16.9 合成',text,detail,exported,files})
    await evaluate(q('#bc-close')+'.scrollIntoView({block:"center"})')
    await mouseClick(q('#bc-close'))
  }else if(action==='inspect-config'){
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
  }else if(action==='refresh-layers'){
    assert(!await evaluate('t100Native.desktop.nav||t100Native.desktop.history'))
    await evaluate('document.querySelector("link[href*=t100-native-shell]").href="./t100-native-shell.css?v="+Date.now()')
    await evaluate('(async()=>{await new Promise((ok,fail)=>{const e=document.createElement("script");e.onload=ok;e.onerror=fail;e.src="./t100-layers.js?v="+Date.now();document.head.append(e)})})()')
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
    await focusRoute()
    // The bundled city example ships only a start and end. Add two points
    // with native clicks on the fresh copy before exercising deletion.
    if((await snapshot()).find(o=>o[0]==='planner')[1].length===2){
      await evaluate(store+'.dispatch("scenario/selectObject",{type:"planner",id:'+state+'.objects.find(o=>o.type==="planner").id})')
      await enter()
      for(const [n,t] of [[4,.28],[5,.73]]){
        const pt=await read('const b=s.wrapper.getBoundingClientRect(),c=p.planners[0].route.curve.Points(),v=c[0].clone().lerp(c[1],'+t+').project(s.curCamera);return {x:b.left+(1+v.x)*b.width/2,y:b.top+(1-v.y)*b.height/2}')
        await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...pt})
        for(const type of ['mousePressed','mouseReleased'])await cmd('Input.dispatchMouseEvent',{type,...pt,button:'left',clickCount:1})
        await wait(scene+'.curPlannerPathEditCurve?.Boxes().length==='+n)
      }
      await right(await hit(q('.stage>.editor'),.75));await exited()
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
    await focusRoute()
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
    assert.equal(await evaluate(q('#t100-record')+'.value'),'auto')
    await mouseClick(q('#t100-cancel-goal'));await wait('!'+q('.t100-goal-panel'))
    await record({sizes,routeCount,suppressedStarts:routeState.length,existingGoal:existing,recording:'auto',cancelled:true})
  }else if(action==='nav-live'){
    await evaluate(store+'.dispatch("scenario/getScenarioList")')
    if(await evaluate(state+'.currentScenario?.name')!==arg)await evaluate(store+'.dispatch("scenario/openScenario",'+state+'.scenarioList.find(r=>r.name==='+JSON.stringify(arg)+'))')
    await openAlgorithms()
    await selectVersions(version,control)
    const scheme=(await sceneVersion()).selected
    await closeConfig()
    await mouseClick(q('#t100-nav-goal'));await readyNavigation('off')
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
    await mouseClick(q('#t100-nav-goal'));await readyNavigation('off');await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    const id=await evaluate(q('#t100-status')+'.dataset.runId')
    assert.equal(await evaluate('t100Native.desktop.phase'),'loading')
    await mouseClick(q('#player-controls-stop'));await wait('!t100Native.desktop.nav',100000)
    assert.deepEqual(await runIds(),before);await record({id,before:before.length,after:(await runIds()).length})
  }else if(['rerun-keep','rerun-check','rerun-off','rerun-original','rerun'].includes(action)){
    if(await evaluate('!!t100Native.desktop.nav'))await evaluate('t100Navigation.stop()')
    if(await evaluate(state+'.isDirty')){
      assert(process.cwd().startsWith('/tmp/s-window-'))
      await saveCurrent();await dismissSaved()
    }
    if(!await evaluate('!!'+q('#t100-history')))await openRecording(arg)
    await wait(q('#t100-baseline')+'?.value==='+JSON.stringify(arg)+' && '+q('.native-viewports')+'.dataset.time!==undefined',90000)
    const choose=q('#t100-rerun-record'),start=q('#t100-rerun-start'),summary=q('#t100-rerun-dialog pre')
    if(!await evaluate(q('#t100-rerun-dialog')+'?.open'))await mouseClick(q('#t100-rerun'))
    await wait(summary+'.innerText && !'+summary+'.innerText.includes("正在核对")',120000)
    assert.equal(await evaluate(choose+'.value'),'auto')
    const original=await evaluate(summary+'.innerText')
    if(action==='rerun-check'){
      assert(await evaluate(start+'.disabled'))
      await screenshot('重跑阻断-'+arg.slice(0,8))
      await record({original})
      await mouseClick(find('#t100-rerun-dialog button','取消'))
    }else{
      assert(!await evaluate(start+'.disabled'),original)
      if(action==='rerun-keep'||action==='rerun'){
        await set(q('#t100-rerun-mode'),'custom')
        await wait('!'+start+'.disabled',120000)
        await set(q('#t100-candidate-planning'),version)
        await set(q('#t100-candidate-control'),control)
        await wait('!'+start+'.disabled',120000)
        if(action==='rerun-keep'){
          await evaluate('(()=>{const i=document.querySelector("#t100-rerun-dialog [data-event]");i.value="null";i.dispatchEvent(new Event("input",{bubbles:true}))})()')
          await set(choose,'locked')
        }
      }
      if(action==='rerun-off')await set(choose,'off')
      await wait('!'+start+'.disabled',120000)
      const preview=await evaluate(summary+'.innerText')
      await screenshot('重跑检查-'+action)
      const before=await runIds()
      await mouseClick(start)
      if(action==='rerun-off'){
        await wait(q('.history-actions output')+'.innerText.includes("实时重跑")',120000)
        assert.deepEqual(await runIds(),before)
        await record({baseline:arg,preview,live:await evaluate(q('.history-actions output')+'.innerText')})
      }else{
        const id=await wait(q('#t100-candidate')+'.value && !'+JSON.stringify(before)+'.includes('+q('#t100-candidate')+'.value) && '+q('#t100-candidate')+'.value',120000)
        assert((await runIds()).includes(id))
        await record({id,baseline:arg,preview})
      }
    }
  }else if(action==='exit-replay'){
    await mouseClick(find('.history-actions button','退出回放'))
    await wait('!'+q('#t100-history'),90000)
    await record({runs:await runIds()})
  }else if(action==='restart-history'){
    await openRecording(arg)
    assert.equal(await evaluate(q('#t100-baseline')+'.value'),arg)
    await wait('Number('+range+'.max)>3000 && '+q('.native-viewports')+'.dataset.time!==undefined',90000)
    await seek(3000)
    const ids=await runIds();assert(ids.includes(arg)&&ids.includes(version)&&!ids.includes(control))
    const layers=await evaluate('Array.from(document.querySelectorAll(".identity"),s=>[s.dataset.runId,s.dataset.simMs])')
    assert.equal(layers[0][0],arg);assert.equal(layers[0][1],'3000')
    await screenshot('重启后持久候选单独回看');await record({candidate:arg,baseline:version,deleted:control,layers})
  }else if(action==='retention'){
    assert(process.cwd().startsWith('/tmp/s-window-'),'只验证独立窗口副本')
    const before=await runIds()
    assert.deepEqual(before,[arg])
    if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
    const lock=q('[data-lock-run="'+arg+'"]'),del=q('[data-delete-run="'+arg+'"]')
    await wait(lock)
    await mouseClick(lock)
    await wait(del+'.disabled && '+lock+'.getAttribute("aria-label")==="解锁录制"')
    await screenshot('历史录制锁定')
    await menu('4.retention')
    const fields='[...document.querySelectorAll("#t100-retention input")].map(i=>i.type==="checkbox"?i.checked:i.value)'
    await wait(q('#t100-retention'))
    assert.deepEqual(await evaluate(fields),[true,'7','20'])
    await evaluate('document.querySelector("#t100-retention form").days.value=9;document.querySelector("#t100-retention form").gb.value=24')
    await mouseClick(q('#t100-retention button[value=save]'))
    await wait('(async()=>(await (await fetch("http://127.0.0.1:8786/api/v2/retention")).json()).revision===1)()')
    await mouseClick(q('#t100-retention-settings'))
    await wait(q('#t100-retention'))
    const settings=await evaluate(fields)
    assert.deepEqual(settings,[true,'9','24'])
    await screenshot('历史留存设置')
    await mouseClick(q('#t100-retention button[value=cancel]'))
    await mouseClick(lock)
    await mouseClick(q('#t100-unlock-now'))
    await wait('!'+del+'.disabled && '+lock+'.getAttribute("aria-label")==="锁定录制"')
    assert.deepEqual(await runIds(),before)
    await record({id:arg,settings,lockedThenUnlocked:true})
  }else if(action==='delete-short'){
    const before=await runIds();assert(before.includes(arg)&&before.includes(version))
    if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
    const del=q('[data-delete-run="'+arg+'"]')
    await wait(del);await evaluate('('+del+').scrollIntoView({block:"nearest"})');await mouseClick(del);await mouseClick(q('#t100-delete-now'))
    await wait('!'+del);const after=await runIds()
    assert.deepEqual(after,before.filter(id=>id!==arg));assert(after.includes(version));await record({deleted:arg,kept:version,count:after.length})
  }else if(action==='nav-drift'){
    assert(process.cwd().startsWith('/tmp/s-window-'),'仅允许在临时验收副本复测')
    const scene_id=Number(arg),goal_wgs84=[-30.561,51.17357],token=()=>crypto.randomUUID().replaceAll('-','')
    const send=async(route,data)=>{
      const r=await fetch('http://127.0.0.1:8786/api/'+route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
      return {code:r.status,data:await r.json()}
    }
    const config=async opts=>{
      const r=await send('v2/scenes',{scene_id,ego:'Ego_001',...opts})
      assert.equal(r.code,200,r.data.error)
      return r.data
    }
    const before=await runIds(),saved=await config({}),check=await config({action:'check_navigation',goal_wgs84})
    assert.deepEqual(check.issues,[])
    assert.equal(check.summary.name,'横车穿行')
    const job=await send('v2/prepare',{scene_id,goal_wgs84,request_id:token(),mode:'manual',
      revision:saved.revision,recording:'off',checked_digest:check.checked_digest})
    assert.equal(job.code,200,job.data.error)
    const handle={token:job.data.token}
    try{
      const next=await config({action:'save',request_id:token(),revision:saved.revision,
        defaults_revision:saved.defaults_revision,changes:{}})
      assert.deepEqual(next.config,saved.config)
      const rejected=await send('start',handle)
      assert.equal(rejected.code,400)
      assert.match(rejected.data.error,/修订已变化/)
      assert.deepEqual(await runIds(),before)
      await record({...handle,from:saved.revision,to:next.revision,rejected,created:0})
    }finally{assert.equal((await send('release',handle)).code,200)}
  }else if(action==='nav-blocked'){
    // Use a disposable profile with a scene pinned to an unavailable planning version.
    await dismissSaved()
    await focusRoute()
    if(await evaluate(state+'.isDirty')){
      await saveCurrent()
      await dismissSaved()
    }
    const before=await runIds(),old=await sceneVersion()
    assert.equal(old.selected.planning,arg)
    if(!await evaluate('!!'+q('.t100-goal-panel')))await mouseClick(q('#t100-nav-goal'))
    const issue=q('.t100-check [data-target="planning"]')
    await wait(issue,60000)
    assert(await evaluate(q('#t100-confirm-goal')+'.disabled'))
    const reason=await evaluate(issue+'.innerText')
    assert(reason.includes(arg))
    await screenshot('导航阻断')
    await mouseClick(issue)
    const selector=q('#t100-version-planning')
    await wait(selector+'?.value==='+JSON.stringify(arg),30000)
    assert(!await evaluate('!!'+q('.t100-goal-panel')))
    assert.deepEqual(await sceneVersion(),old)
    await screenshot('导航定位版本')
    await selectVersions(version,control)
    await closeConfig()
    await mouseClick(q('#t100-nav-goal'));await readyNavigation()
    await mouseClick(q('#t100-cancel-goal'))
    assert.deepEqual(await runIds(),before)
    await record({reason,unchangedBeforeRepair:true,repaired:(await sceneVersion()).selected,created:0})
  }else if(action==='nav-picked'){
    await dismissSaved()
    const before=await runIds()
    if(await evaluate('!!'+q('.t100-goal-panel')))await mouseClick(q('#t100-cancel-goal'))
    await focusRoute()
    await mouseClick(q('#t100-nav-goal'))
    await readyNavigation('off')
    assert.equal(await evaluate(q('#t100-nav-goal')+'.innerText.trim()'),'导航')
    assert.equal(await evaluate(q('.t100-goal-panel details')+'.open'),false)
    assert.equal(await evaluate(q('.t100-check')+'.innerText'),'自动检查通过')
    await mouseClick(q('#t100-cancel-goal'))
    assert.deepEqual(await runIds(),before)
    await mouseClick(q('#t100-nav-goal'));await readyNavigation('locked')
    const old=await evaluate(q('.t100-goal-panel p')+'.innerText')
    const miss=await evaluate('(()=>{const s=t100Native.editor.wrapper.simuScene,b=s.wrapper.getBoundingClientRect();for(let x=b.left+30;x<b.right;x+=25)for(let y=b.top+50;y<b.bottom;y+=35)if(s.wrapper.closest(".editor").contains(document.elementFromPoint(x,y))&&!s.getPointerPosInLane(x-b.left,y-b.top))return {x,y}})()')
    assert(miss,'须找到非道路位置')
    for(const type of ['mousePressed','mouseReleased'])await cmd('Input.dispatchMouseEvent',{type,button:'left',clickCount:1,...miss})
    const kept=await evaluate(q('.t100-goal-panel p')+'.innerText')
    assert(kept.includes('保留目标 '+old.split(' · ')[0]),kept)
    await screenshot('导航无效点保留')
    const pt=await evaluate('(()=>{const s=t100Native.editor.wrapper.simuScene,p=s.sceneParser.planners[0],b=s.wrapper.getBoundingClientRect(),curve=p.route.curve.Points(),v=curve[0].clone().lerp(curve[curve.length-1],.91).project(s.curCamera),cx=b.left+(v.x+1)*b.width/2,cy=b.top+(1-v.y)*b.height/2;for(let x=cx-12;x<=cx+12;x+=3)for(let y=cy-12;y<=cy+12;y+=3){const e=document.elementFromPoint(x,y);if(e&&s.wrapper.closest(".editor").contains(e)&&s.getPointerPosInLane(x-b.left,y-b.top))return {x,y}}})()')
    assert(pt,'缺少有效地图拾取')
    for(const type of ['mousePressed','mouseReleased'])await cmd('Input.dispatchMouseEvent',{type,button:'left',clickCount:1,...pt})
    const picked=await evaluate(q('.t100-goal-panel p')+'.innerText');assert.notEqual(picked,old)
    assert(picked.includes('可点击车道改选'))
    await wait('!'+q('#t100-confirm-goal')+'.disabled')
    assert.equal(await evaluate(q('#t100-record')+'.value'),'locked')
    await mouseClick(q('.t100-goal-panel summary'))
    const summary=await evaluate(q('.t100-goal-panel dl')+'.innerText')
    for(const field of ['T100','P1.0.0','C1.0.0','感知','地图版本','已启用事件','初始天气'])assert(summary.includes(field),summary)
    await screenshot('改选目标确认录制')
    await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    await wait('t100Native.desktop.phase==="running"&&t100Native.desktop.time>650',150000)
    const id=await evaluate(q('#t100-status')+'.dataset.runId')
    const live=await (await fetch('http://127.0.0.1:8786/api/live/'+id)).json()
    const archive=await (await fetch('http://127.0.0.1:8786/api/runs/'+id)).json()
    const coords=picked.match(/-?[0-9]+[.][0-9]+/g).slice(0,2).map(Number)
    assert(live.record.snapshot.goal_wgs84.every((v,i)=>Math.abs(v-coords[i])<.00000006))
    assert.deepEqual(live.record.snapshot.goal_wgs84,archive.snapshot.goal_wgs84)
    assert.equal(live.record.recording,'locked')
    assert.equal(live.record.locked,true)
    for(const role of ['planning','control'])assert.deepEqual(live.record.sdk_members[role],live.record.binding[role].identity)
    await mouseClick(q('#t100-vehicle-states'))
    const actual=await wait(q('.t100-vehicle-panel')+'?.innerText')
    assert(actual.includes('P1.0.0 / P1.0.0')&&actual.includes('C1.0.0 / C1.0.0'),actual)
    await screenshot('导航实际加载')
    await record({id,old,kept,picked,summary,actual,exact:archive.snapshot.goal_wgs84,recording:live.record.recording})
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
  }else if(action==='q18-view'){
    await cmd('Page.bringToFront')
    console.log(await evaluate('({visibility:document.visibilityState,phase:t100Native.desktop.phase,q18:t100Navigation.current()?.frame.q18})'))
  }else if(action==='q18'){
    assert(/^首测[ABC]/.test(arg))
    if(await evaluate('!!'+q('#t100-cancel-goal')))await mouseClick(q('#t100-cancel-goal'))
    await openScene(arg)
    await dismissSaved()
    await focusRoute()
    await screenshot(arg+'-编辑')
    await mouseClick(q('#t100-nav-goal'))
    const confirm=q('#t100-confirm-goal')
    await wait(confirm+' && (!'+confirm+'.disabled || '+q('.t100-check.blocked')+' || '+q('#t100-save-now')+')',90000)
    if(await evaluate('!!'+q('#t100-save-now'))){
      await mouseClick(q('#t100-save-now'))
      await wait('!'+state+'.isDirty',30000)
      await dismissSaved()
      await wait('!'+confirm+'.disabled || '+q('.t100-check.blocked'),60000)
    }
    const check=await evaluate(q('.t100-check')+'.innerText')
    await screenshot(arg+'-导航')
    assert(check.includes('首测 '+arg[2])&&check.includes('独立授权未通过'),check)
    assert(await evaluate(q('#t100-record')+'.disabled && '+q('#t100-record')+'.value==="locked"'))
    await mouseClick(confirm)
    const id=await wait(q('#t100-status')+'.dataset.sampleMs && '+q('#t100-status')+'.dataset.runId',120000)
    await wait('Number('+q('#t100-status')+'.dataset.sampleMs)>3500',60000)
    await screenshot(arg+'-实况-'+id.slice(0,8))
    await record({run:id,check,...await status()})
  }else if(action==='q18-freeze'||action==='q18-stop'){
    const read='(()=>{const p=t100Navigation.current();if(!p)return null;const f=p.frame;return {id:f.world.token,ms:p.sample_ms,speed:f.speed,clear:f.world.clearances?.q18_clear,phase:t100Native.desktop.phase,timeout:f.q18?.timeouts}})()'
    const live=async()=>{
      const state=await evaluate(read)
      assert.equal(state?.id,arg,'首测运行已结束或已切换')
      return state
    }
    const until=async condition=>{
      const end=Date.now()+1800000
      while(Date.now()<end){
        const state=await live()
        if(condition(state))return state
        await new Promise(r=>setTimeout(r,200))
      }
      throw Error('首测事件等待超时')
    }
    const initial=await live()
    if(action==='q18-stop'){
      const last=await until(s=>s.timeout?.total_ms!=null)
      await cmd('Page.bringToFront')
      await screenshot('首测总时限-'+arg.slice(0,8))
      await mouseClick(q('#player-controls-stop'))
      await wait('!t100Native.desktop.nav',120000)
      await record({initial,last})
    }else{
      assert(initial.clear)
      const request=await until(s=>s.clear.confirmed_ms!=null&&s.ms-s.clear.confirmed_ms>=1800)
      assert.equal(request.clear.trigger_ms,null)
      await cmd('Page.bringToFront')
      await mouseClick(q('#player-controls-pause'))
      await wait('t100Native.desktop.phase==="paused"')
      let before,after,wallMs
      try{
        await new Promise(r=>setTimeout(r,800))
        before=await live()
        const wall=Date.now()
        await new Promise(r=>setTimeout(r,2100))
        after=await live()
        wallMs=Date.now()-wall
        await screenshot('首测暂停-'+arg.slice(0,8))
      }finally{
        await mouseClick(q('#player-controls-play'))
      }
      assert.deepEqual(after,before)
      assert.equal(before.clear.confirmed_ms,request.clear.confirmed_ms)
      assert.equal(before.clear.trigger_ms,null)
      const resumed=await until(s=>s.ms>after.ms)
      const cleared=await until(s=>s.clear.trigger_ms!=null)
      await record({request,before,after,wallMs,resumed,cleared})
      assert.equal(cleared.clear.trigger_ms,before.clear.confirmed_ms+5000)
    }
  }else if(action==='q18-replay'||action==='pilot-replay'){
    if(!await evaluate('!!'+q('#t100-history')))await openRecording(arg)
    assert.equal(await evaluate(q('#t100-baseline')+'.value'),arg)
    await wait(q('#t100-layers')+'?.dataset.time',90000)
    if(!await evaluate(q('#t100-analysis canvas')+'?.clientWidth>0'))await mouseClick(find('#t100-analysis button','运行分析'))
    await wait(q('#t100-analysis canvas')+'?.clientWidth>0',60000)
    await mouseClick(find('#t100-layers button','全局路线'))
    for(const key of ['objects','grid','cloud','prediction','sparse']){
      const box=q('[data-layer="mini-'+key+'"]')
      if(!await evaluate(box+'.checked'))await click(box)
      assert(await evaluate(box+'.checked'))
    }
    // Fit the 25 m forward range and the far edge of a newly detected barrier.
    const inset=q('#t100-inset canvas')
    if(Number(await evaluate(inset+'.dataset.zoom'))>.65)
      await cmd('Input.dispatchMouseEvent',{type:'mouseWheel',...await hit(inset),deltaX:0,deltaY:205})
    await wait('Number('+inset+'.dataset.zoom)<=.65')
    const frames=[]
    for(const ms of version.split(',').map(Number)){
      await seek(ms)
      await wait(q('#t100-layers')+'?.dataset.time==="'+ms+'" && '+q('.identity')+'?.dataset.simMs==="'+ms+'"')
      const stamp=(ms/1000).toFixed(2)+' s'
      await wait(q('#t100-analysis canvas + output')+'?.textContent.startsWith('+JSON.stringify(stamp)+')',90000)
      const measured=await geometry('t100Native.player.wrapper.playerScene',JSON.stringify(arg),String(ms))
      assert(measured.error_m<.02 && measured.sample===ms,JSON.stringify(measured))
      const info=await evaluate(`(()=>{
        const el=s=>document.querySelector(s),host=el('#t100-analysis')
        const groups=[...host.querySelectorAll('section>details')]
        const group=name=>groups.find(g=>g.querySelector('summary').textContent===name)
        const data=name=>JSON.parse(group(name).querySelector('pre').textContent)
        group('C 执行控制').querySelector('details').open=true
        return {ms:el('.identity').dataset.simMs,id:el('.identity').dataset.runId,
          title:el('.record-title strong').innerText,decision:el('#t100-decision').textContent,
          inset:el('#t100-inset').innerText,insetZoom:Number(el('#t100-inset canvas').dataset.zoom),
          curve:host.querySelector('canvas + output').textContent,
          cursor:Number(host.querySelector('input[type=range]').value),
          applied:data('C 执行控制').applied,motion:data('车辆实际响应'),events:host.querySelector('[data-events]').textContent}
      })()`)
      assert.equal(info.id,arg)
      assert.equal(info.cursor,ms)
      assert.equal(info.motion.sdk_ms,ms)
      assert(info.decision.includes(stamp))
      assert.deepEqual(measured.actors.map(a=>String(a.id)).sort(),[...measured.objectIds].sort())
      for(const actor of measured.actors){
        assert(actor.error_m<.02,JSON.stringify(actor))
        if(actor.recordedBox){
          assert(actor.visible)
          assert.deepEqual(actor.size,actor.expectedSize)
        }
      }
      assert(info.inset.includes('主车感知 '+stamp),info.inset)
      const raw=await wait(`[...document.querySelectorAll('#t100-analysis section>details')].find(g=>g.querySelector('summary').textContent==='C 执行控制').querySelector(':scope > details > pre')?.textContent`)
      const receipt=JSON.parse(raw)['/sim/applied_control']
      assert(receipt?.length===1 && receipt[0].cdr_zlib,JSON.stringify({ms,keys:Object.keys(JSON.parse(raw)),length:receipt?.length,fields:Object.keys(receipt?.[0]||{}),start:raw.slice(0,145)}))
      assert.equal(receipt[0].sdk_ms,ms)
      await screenshot((action==='pilot-replay'?'试跑回放-':'首测回放-')+arg.slice(0,8)+'-'+ms)
      frames.push({...info,measured,receipt})
    }
    await record({frames,run:arg})
    await mouseClick(find('#t100-analysis button','收起分析'))
    await mouseClick(find('button','退出回放'))
    await wait('!'+q('#t100-history'))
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
  }else if(['drive','zone-drive','event-drive','pause-drive','temporary-drive','intervention-drive','sensor-drive','weather-drive','layers-drive','analysis-drive'].includes(action)){
    if(action==='layers-drive'&&await evaluate('!!'+q('#t100-history'))){
      await mouseClick(find('button','退出回放'));await wait('!'+q('#t100-history'))
    }
    if(action==='layers-drive'&&await evaluate('!!'+q('#t100-cancel-goal')))await mouseClick(q('#t100-cancel-goal'))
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
    await mouseClick(q('#t100-nav-goal'));await readyNavigation();await mouseClick(q('#t100-confirm-goal'))
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    const id=await wait(q('#t100-status')+'.dataset.sampleMs && '+q('#t100-status')+'.dataset.runId',120000)
    await wait('Number('+q('#t100-status')+'.dataset.sampleMs)>1500',120000)
    if(action==='analysis-drive'){
      const t='t100Navigation.current().sample_ms',layer=q('#t100-layers')+'.dataset.time'
      try{
        await wait(t+'>3000')
        const start=await evaluate(t)
        await evaluate('t100Analysis.seek(1200)')
        await wait(layer+'==="1200" && t100Navigation.reviewing()')
        await wait(t+'>'+String(start+500))
        const live=await evaluate(t)
        assert.equal(await evaluate(layer),'1200')
        const rejected=await evaluate('t100Navigation.intervene({steps:1}).then(()=>false,e=>e.message)')
        assert.equal(rejected,'请先返回实时画面')
        await click(find('#t100-analysis button','下一帧'))
        await wait(layer+'==="1250"')
        await mouseClick(q('#player-controls-pause'))
        await wait('t100Native.desktop.phase==="paused"')
        const paused=await evaluate(t)
        assert.equal(await evaluate(layer),'1250')
        await screenshot('实时回溯')
        await click(find('#t100-analysis button','返回实时'))
        await wait('!t100Navigation.reviewing() && '+layer+'===String('+t+')')
        assert.equal(await evaluate(t),paused)
        assert.equal(await evaluate('t100Native.desktop.phase'),'paused')
        await screenshot('返回冻结帧')
        await record({id,start,live,paused,rejected})
      }finally{
        await evaluate('t100Navigation.stop()')
        await wait('!t100Native.desktop.nav',90000)
      }
    }else if(action==='layers-drive'){
      try{
        await wait('t100Navigation.current()?.layers?.gp?.points.length && t100Navigation.current().layers.sparse?.cells && t100Navigation.current().layers.grid && t100Navigation.current().frame.plan_valid',90000)
        await mouseClick(q('#player-controls-pause'))
        await wait('t100Native.desktop.phase==="paused"')
        await wait(q('#t100-layers')+'?.dataset.time===String(t100Navigation.current().sample_ms)')
        await mouseClick(q('.world-tools summary'))
        await hit(q('[data-layer=main-world]'))
        await mouseClick(q('.world-tools summary'))
        const values=await evaluate('(()=>{const p=t100Navigation.current(),d=p.layers;return {time:p.sample_ms,sample:d.sample,bridge:d.sparse.sample,observed:d.sparse.observed,gp:d.gp.points.length,stamp:d.gp.sample,plan:p.plan_ms,lp:p.frame.trajectory.length,path:p.actual_path.length,info:document.querySelector("#t100-inset output").textContent}})()')
        const replay=await (await fetch('http://127.0.0.1:8786/api/runs/'+id+'/frame?native=1&sim_ms='+values.time)).json()
        assert.deepEqual(replay.layers,await evaluate('t100Navigation.current().layers'))
        assert.equal(replay.frame.trajectory.length,values.lp)
        assert.equal(replay.plan_ms,values.plan)
        await screenshot('实况主图与感知')
        await record({id,...values,same:true})
      }finally{
        await evaluate('t100Navigation.stop()')
        await wait('!t100Native.desktop.nav',90000)
      }
    }else if(action==='weather-drive'){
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
  }else if(action==='failure-marker'){
    assert.equal((await status()).scene,'路口转弯')
    if(await evaluate(state+'.isDirty')){
      assert(process.cwd().startsWith('/tmp/s-window-'))
      await saveCurrent();await dismissSaved()
    }
    const before=await runIds()
    const current=ms=>wait(q('#t100-layers')+'?.dataset.time==="'+ms+'" && '+q('.identity')+'?.dataset.simMs==="'+ms+'" && !t100Native.desktop.playing',90000)
    if(!await evaluate('!!'+q('#t100-history')))await openRecording(arg)
    await current(0)
    const title=q('.record-title strong'),marker=q('#t100-marker')
    await wait(marker+'?.options.length>=5')
    await hit(title)
    const label=await evaluate(title+'.textContent')
    assert(label.includes('横车穿行')&&label.includes('腾讯城区')&&!label.includes('路口转弯'),label)
    await mouseClick(find('.record-title button','下一事件'))
    const states=[]
    for(const ms of [3900,3950,4000]){
      if(ms!==3900)await mouseClick(find('.record-title button','下一事件'))
      await current(ms)
      states.push(await evaluate(q('#t100-decision')+'.textContent'))
    }
    assert(states.at(-1).includes('0.534 m · 轨迹投影复算')&&states.at(-1).includes('3.95 s 指令'))
    await mouseClick(find('.record-title button','上一事件'))
    await current(3950)
    await set(marker,'4000')
    await current(4000)
    await screenshot('录制标题与失败事件')
    await set(marker,'3900');await current(3900)
    const menu=q('[data-run-id="'+arg+'"] + button + button + .t100-record-events')
    await click(menu+'.querySelector("summary")')
    await wait(menu+'.querySelector("[data-at]")')
    await click(menu+'.querySelector(\'[data-at="4000"]\')')
    await wait(q('#t100-history')+' && '+q('#t100-baseline')+'?.value==='+JSON.stringify(arg))
    await current(4000)
    assert.equal(await evaluate(title+'.textContent'),label)
    assert.equal((await status()).scene,'路口转弯')
    assert.deepEqual(await runIds(),before)
    await record({id:arg,label,states,created:0})
  }else if(action==='analysis-curves'){
    const before=await runIds()
    assert.equal(await evaluate(q('#t100-baseline')+'.value'),arg)
    await seek(4000)
    const result=await evaluate(`(()=>{
      const host=document.querySelector('#t100-analysis')
      const toggle=host.querySelector('header button')
      if(toggle.textContent==='运行分析')toggle.click()
      const menu=host.querySelector('select'),cfg=menu.closest('details'),canvas=host.querySelector('canvas')
      const order=menu.parentNode.nextElementSibling
      const row=k=>[...order.children].find(n=>n.firstChild.textContent===k)
      const list=()=>[...order.children].map(r=>r.firstChild.textContent)
      const initial=list()
      cfg.open=true
      for(const k of ['target','maximum','lateral']){
        menu.value=k;menu.nextElementSibling.click()
      }
      const height=canvas.height
      row('横偏').children[0].click()
      const changed=list()
      row('横偏').children[2].click()
      const enlarged=canvas.height
      row('横偏').children[2].click()
      toggle.click();toggle.click()
      const saved=JSON.parse(localStorage.getItem('t100.analysis.curves.1'))
      const reopened=list()
      cfg.open=false
      return {initial,height,enlarged,changed,reopened,saved,hint:canvas.nextElementSibling.textContent}
    })()`)
    assert.deepEqual(result.changed,result.reopened)
    assert(result.enlarged<result.height&&result.hint.includes('横偏 0.534')&&result.hint.includes('合并上限 不可用'),JSON.stringify(result))
    assert(result.saved.indexOf('lateral')<result.saved.indexOf('maximum'))
    await screenshot('自定义曲线')
    await evaluate(`(()=>{const host=document.querySelector('#t100-analysis')
      for(const item of [...host.querySelector('select').parentNode.nextElementSibling.children].reverse())
        if(['目标速度','合并上限','横偏'].includes(item.firstChild.textContent))item.lastElementChild.click()
      host.querySelector('header button').click()})()`)
    assert.deepEqual(await runIds(),before)
    await record(result)
  }else if(action==='analysis'){
    const before=await runIds()
    if(!await evaluate(q('#t100-baseline')+'?.value==='+JSON.stringify(arg)))await openRecording(arg)
    await wait(q('#t100-layers')+'?.dataset.run==='+JSON.stringify(arg),90000)
    await seek(4000)
    const panel='#t100-analysis',text=()=>evaluate(q(panel)+'.textContent')
    await click(find(panel+' header button','运行分析'))
    await wait(q(panel+' canvas')+'.height>300')
    const state=await text()
    for(const part of ['0.534','3.95 s','缺少关联','LD 输出缺失','3.90 s','脚本触发','100 ms'])assert(state.includes(part),state)
    assert.equal(await evaluate(q(panel+' section')+'.children.length'),7)
    await screenshot('旧档运行分析')
    const move=async (button,t)=>{
      await click(find(panel+' button',button))
      await wait(q('#t100-layers')+'.dataset.time==="'+t+'"')
      assert(await evaluate(q('#t100-decision')+'.textContent.includes("'+(t/1000).toFixed(2)+' s")'))
    }
    await move('指令来源 3.95 s',3950)
    await move('下一帧',4000)
    await move('8.10 s 交通对象运动 · 仿真观测 #1 · 距同号脚本 100 ms',8100)
    await screenshot('横车运动时刻')
    await click(find(panel+' header button','收起分析'))
    assert.deepEqual(await runIds(),before)
    await record({id:arg,created:0,state})
  }else if(action==='decision-links'){
    const before=await runIds()
    if(!await evaluate(q('#t100-baseline')+'?.value==='+JSON.stringify(arg)))await openRecording(arg)
    await wait(q('#t100-layers')+'?.dataset.run==='+JSON.stringify(arg),90000)
    await seek(5050)
    // Inject only into a presentation copy. Never modify a run, world or algorithm input.
    const panel=q('#t100-decision')
    const checks=await evaluate(`(async()=>{
      const api='http://127.0.0.1:8786/api/runs/'+${JSON.stringify(arg)}
      const p=await(await fetch(api+'/frame?native=1&sim_ms=5050')).json(),r=await(await fetch(api)).json()
      const f=p.frame,actor=f.objects[0],x=f.x,y=f.y
      const elem={zone:{points:[[x-3,y-3],[x+3,y-3],[x+3,y+3],[x-3,y+3]]},stop:{points:[[x+1,y]]}}
      const test={...r,ego:'交互样例',snapshot:{...r.snapshot,business:{elements:elem}}}
      const row=(key,name,info)=>({key,name,start:4700,source:'样例',trigger:'显示测试',release:'单独解除',...info})
      const wait=row('traffic','Traffic 等待',{element:'zone',point:'stop'})
      const active=[row('ped','行人横穿',{object:String(actor.id)}),row('time','路口强停',{until:8050}),
        row('road','道路',{value:3}),row('weather','天气',{value:2}),row('dock','月台',{value:1})]
      const panel=document.querySelector('#t100-decision'),h=panel.parentElement
      const frames=[],hits=[]
      function draw(items,released){
        t100Layers.frame({...p,frame:{...f,constraints:{active:items,released,gaps:['仅界面样例']}}},test)
        frames.push(panel.querySelector('section>strong').textContent+' '+[...panel.querySelectorAll('[data-id] strong')].map(e=>e.textContent).join('/'))
      }
      try{
        draw([wait,...active],[])
        draw(active,[{...wait,end:5050}])
        for(const b of panel.querySelectorAll('[data-id] button:not([data-start])')){
          b.closest('details').open=true;b.click()
          const c=h.querySelector(':scope>canvas'),ctx=c.getContext('2d')
          const pixels=ctx.getImageData(c.width/2-17,c.height/2-17,34,34).data
          let gold=0
          for(let i=0;i<pixels.length;i+=4)if(pixels[i]===255&&pixels[i+1]===207&&pixels[i+2]===80)gold++
          hits.push({id:h.dataset.highlight,gold})
        }
        draw(active.filter(i=>i.key!=='weather'),[])
        draw(active.slice(0,3),[])
      }finally{t100Layers.frame(p,r)}
      return {frames,hits}
    })()`)
    assert.equal(checks.hits.length,3,JSON.stringify(checks))
    assert(checks.hits.every(v=>v.gold>20),JSON.stringify(checks))
    assert(checks.frames[1].includes('余 3.00 s')&&checks.frames[1].includes('行人横穿'))
    assert(checks.frames[2].includes('1.00 m/s')&&checks.frames[3].includes('3.00 m/s'))
    await mouseClick(q('[data-mode=follow]'))
    await evaluate(panel+'.querySelectorAll("details").forEach(d=>d.open=false);'+panel+'.querySelector("div>details:nth-child(3)").open=true')
    await screenshot('车辆状态-'+arg.slice(0,8))
    assert.deepEqual(await runIds(),before)
    await record({viewOnly:true,checks,created:0})
  }else if(action==='decision'){
    if(await evaluate('document.body.innerText.includes("继续播放会自动保存场景")')){
      await mouseClick(find('.el-message-box button','取消'))
      await wait('!document.body.innerText.includes("继续播放会自动保存场景")')
    }
    if(!await evaluate('!!'+q('#t100-history'))&&await evaluate(state+'.isDirty')){
      assert(process.cwd().startsWith('/tmp/s-window-'),'只允许保存隔离窗口的测试场景')
      await saveCurrent();await dismissSaved()
    }
    const before=await runIds()
    if(!await evaluate(q('#t100-baseline')+'?.value==='+JSON.stringify(arg)))await openRecording(arg)
    const h=q('#t100-layers'),panel=q('#t100-decision'),sc='t100Native.player.wrapper.playerScene'
    await wait(h+'?.dataset.run==='+JSON.stringify(arg),90000)
    const view=async mode=>mouseClick(q('#t100-views [data-mode="'+mode+'"]'))
    const camera=()=>evaluate('(()=>{const s='+sc+',h='+h+',c=s.cameraTop;return {mode:h.dataset.camera,x:c.position.x,y:c.position.y,zoom:s.topSceneZoomFactor,time:h.dataset.time,inset:h.querySelector("#t100-inset canvas").dataset.transform}})()')
    const samples=[]
    const legacy=arg.startsWith('b074981e')
    for(const ms of legacy?[3900,3950,4000]:[4500,5050,5650,5050]){
      await seek(ms)
      const state=await evaluate(panel+'.textContent')
      assert(state.includes((ms/1000).toFixed(2)+' s')&&state.includes('场景决策')&&state.includes('执行控制'),state)
      assert(await evaluate('[...'+panel+'.querySelectorAll("footer button")].every(b=>b.disabled)'))
      samples.push({ms,state})
    }
    await screenshot('决策面板-'+arg.slice(0,8))
    if(legacy){
      await evaluate('(()=>{const s='+panel+'.querySelector(":scope>div");s.scrollTop=s.scrollHeight})()')
      await screenshot('旧档车态-'+arg.slice(0,8))
      await evaluate(panel+'.querySelector(":scope>div").scrollTop=0')
      for(const part of ['3.90 s','3.95 s','4.00 s','轨迹有效','0.534 m · 轨迹投影复算','横向偏差超过 0.5 m','0.20 m/s · S 复算','0.00 m/s · 仿真'])
        assert(samples.at(-1).state.includes(part),samples.at(-1).state)
    }else{
      assert(samples[1].state.includes('天气上限')&&samples[1].state.includes('决策停车'),samples[1].state)
      assert.equal(samples[1].state,samples.at(-1).state)
    }
    await view('follow')
    const first=await camera(),pt=await hit(q('.stage>.player'),.5)
    await cmd('Input.dispatchMouseEvent',{type:'mouseWheel',...pt,deltaX:0,deltaY:-105})
    await wait(sc+'.topSceneZoomFactor<'+first.zoom)
    const zoomed=await camera()
    assert.equal(zoomed.mode,'follow')
    await cmd('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',clickCount:1,...pt})
    const end={x:pt.x+31,y:pt.y+12}
    await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',buttons:1,...end})
    await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',clickCount:1,...end})
    const free=await camera()
    assert.equal(free.mode,'free');assert.notEqual(free.x,first.x)
    await view('route')
    const route=await camera()
    assert.equal(route.mode,'route')
    await screenshot('全局视角-'+arg.slice(0,8))
    await view('follow')
    const back=await camera()
    assert.deepEqual(back,zoomed)
    for(const c of [zoomed,free,route,back]){
      assert.equal(c.time,first.time);assert.equal(c.inset,first.inset)
    }
    await mouseClick(q('#t100-decision details summary'))
    assert.equal(await evaluate(panel+'.querySelectorAll("details:first-child>section>details").length'),6)
    assert.deepEqual(await runIds(),before)
    await record({run:arg,samples,first,zoomed,free,route,back,created:0})
  }else if(action==='layers-quality'){
    const before=await runIds()
    if(!await evaluate(q('#t100-baseline')+'?.value==='+JSON.stringify(arg)))await openRecording(arg)
    await wait(q('#t100-layers')+'?.dataset.run==='+JSON.stringify(arg),90000)
    await seek(1200)
    // View-only fault injection into copies, never submit these packets to the SDK or archive.
    const checks=await evaluate(`(async()=>{
      const api='http://127.0.0.1:8786/api/runs/'+${JSON.stringify(arg)}
      const p=await(await fetch(api+'/frame?native=1&sim_ms=1200')).json()
      const r=await(await fetch(api)).json(),out=[]
      const c=document.querySelector('#t100-inset canvas')
      const read=k=>document.querySelector('[data-layer=mini-'+k+']').parentNode.textContent
      try{
        for(const expired of [true,false]){
          const packet=JSON.parse(JSON.stringify(p))
          packet.layers.expired=expired;packet.layers.sparse.expired=!expired
          if(!expired)delete packet.layers.cloud
          packet.frame.yaw+=Math.PI/2;packet.native.ego[2]+=Math.PI/2
          t100Layers.frame(packet,r)
          const m=new DOMMatrix(JSON.parse(c.dataset.transform)),f=packet.frame
          const center=new DOMPoint(f.x,f.y).matrixTransform(m)
          const head=new DOMPoint(f.x+Math.cos(f.yaw),f.y+Math.sin(f.yaw)).matrixTransform(m)
          out.push({grid:read('grid'),sparse:read('sparse'),cloud:read('cloud'),
            center:Math.hypot(center.x-c.width/2,center.y-c.height/2),
            forward:head.y<center.y&&Math.abs(head.x-center.x)<1e-5})
        }
        t100Layers.frame({frame:null,native:{},status:'missing'},r)
        out.push({missing:read('grid'),cleared:!c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(x=>x)})
      }finally{t100Layers.frame(p,r)}
      return out
    })()`)
    assert(checks[0].grid.includes('过期')&&!checks[0].sparse.includes('地图过期'))
    assert(!checks[1].grid.includes('过期')&&checks[1].sparse.includes('地图过期')&&checks[1].cloud.includes('缺失'),JSON.stringify(checks))
    assert(checks.slice(0,2).every(x=>x.center<.1&&x.forward),JSON.stringify(checks))
    assert(checks[2].missing.includes('缺失')&&checks[2].cleared)
    assert.deepEqual(await runIds(),before)
    await record({viewOnly:true,checks,created:0})
  }else if(action==='layers-turn'){
    const before=await runIds()
    if(!await evaluate(q('#t100-baseline')+'?.value==='+JSON.stringify(arg)))await openRecording(arg)
    await wait(q('#t100-layers')+'?.dataset.run==='+JSON.stringify(arg),90000)
    const samples=[]
    for(const ms of [5350,49500,5350]){
      await seek(ms)
      const p=await (await fetch('http://127.0.0.1:8786/api/runs/'+arg+'/frame?native=1&sim_ms='+ms)).json()
      const {x,y,yaw}=p.frame
      for(const heading of ['front','map']){
        const item=await evaluate('(()=>{const c=document.querySelector("#t100-inset canvas");return {w:c.width,h:c.height,transform:JSON.parse(c.dataset.transform),heading:c.dataset.heading,info:c.parentNode.querySelector("output").textContent,notes:c.parentNode.querySelector("details div").textContent}})()')
        const [a,b,,,c,d]=item.transform,[tx,ty]=item.transform.slice(12)
        const center=Math.hypot(a*x+c*y+tx-item.w/2,b*x+d*y+ty-item.h/2)
        const angle=Math.atan2(-b*Math.cos(yaw)-d*Math.sin(yaw),a*Math.cos(yaw)+c*Math.sin(yaw))
        const diff=angle-(heading==='front'?Math.PI/2:p.native.ego[2])
        assert.equal(item.heading,heading)
        // Chromium Canvas2D rounds translations at city coordinates (~28 km). Units here are pixels.
        assert(center<.1&&Math.abs(Math.sin(diff/2))<1e-6,JSON.stringify({ms,heading,center,angle,diff,item}))
        assert(item.notes.includes('缺失')&&item.notes.includes('LP 未输出')&&item.notes.includes('LP '+(p.plan_ms/1000).toFixed(2)))
        samples.push({ms,yaw,heading,center,angle,info:item.info})
        await mouseClick(q('#t100-inset header button:first-of-type'))
      }
    }
    await mouseClick(q('#t100-inset summary'))
    await screenshot('旧录制缺层与朝向')
    await mouseClick(q('#t100-inset summary'))
    assert.deepEqual(await runIds(),before)
    await record({samples,created:0})
  }else if(action==='layers'){
    const before=await runIds(),root=q('#t100-layers'),canvas=q('#t100-inset canvas')
    if(!await evaluate('!!'+q('#t100-history')))await openRecording(arg)
    await wait(root+'?.dataset.run==='+JSON.stringify(arg),90000)
    const read=()=>evaluate('(()=>{const h='+root+',c='+canvas+',s=t100Native.player.wrapper.playerScene;return {time:h.dataset.time,path:Number(h.dataset.path),zoom:c.dataset.zoom,heading:c.dataset.heading,info:h.querySelector("#t100-inset output").innerText,width:c.clientWidth,height:c.clientHeight,scale:s.topSceneZoomFactor,camera:s.cameraTop.position.toArray(),gp:h.querySelector("[data-layer=main-gp]").parentNode.textContent}})()')
    const toggle=async(group,key,enabled)=>{
      const check=q('[data-layer="'+group+'-'+key+'"]')
      if(await evaluate(check+'.checked')===enabled)return
      const button=q(group==='main'?'.world-tools summary':'#t100-inset summary')
      await mouseClick(button)
      await evaluate(check+'.scrollIntoView({block:"nearest"})')
      await mouseClick(check)
      await mouseClick(button)
      assert.equal(await evaluate(check+'.checked'),enabled)
    }
    await seek(1200)
    await toggle('mini','sparse',true)
    await toggle('mini','cloud',true)
    await toggle('mini','prediction',true)
    await toggle('main','path',false)
    await toggle('main','debug',true)
    assert(await evaluate(q('[data-layer=mini-path]')+'.checked'))
    const first=await read(),point=await hit(canvas)
    await cmd('Input.dispatchMouseEvent',{type:'mouseWheel',...point,deltaX:0,deltaY:-180})
    await wait(canvas+'.dataset.zoom!=="1"')
    const heading=q('#t100-inset header button:first-of-type'),fold=q('#t100-inset header button:last-of-type')
    await mouseClick(heading)
    const second=await read()
    assert.equal(second.heading,'map')
    await mouseClick(heading)
    const double=async()=>{
      const point=await hit(canvas)
      for(const type of ['mousePressed','mouseReleased'])
        await cmd('Input.dispatchMouseEvent',{type,...point,button:'left',clickCount:2})
    }
    await double()
    const large=await read()
    assert(large.width>first.width)
    await screenshot('感知小窗放大')
    await double();assert.equal((await read()).width,first.width)
    const corner=await hit(q('#t100-inset i'))
    await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...corner})
    await cmd('Input.dispatchMouseEvent',{type:'mousePressed',...corner,button:'left',clickCount:1})
    for(let i=1;i<=5;i++)
      await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',x:corner.x+i*8,y:corner.y-i*4,button:'left',buttons:1})
    await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',x:corner.x+40,y:corner.y-20,button:'left',clickCount:1})
    const resized=await read();assert(resized.width>first.width,JSON.stringify({first,resized,corner}))
    await mouseClick(fold);assert.equal((await read()).width,0)
    await mouseClick(fold)
    for(const item of [second,large,resized,await read()]){
      assert.deepEqual(item.camera,first.camera);assert.equal(item.scale,first.scale)
      assert.equal(item.time,first.time)
    }
    await screenshot('双层栅格')
    await mouseClick(q('#t100-inset summary'))
    await screenshot('感知图层来源')
    await mouseClick(q('#t100-inset summary'))
    await toggle('main','debug',false)
    const samples=[]
    for(const ms of [4000,1650,1200,4000]){
      await seek(ms)
      samples.push(await read())
      if(ms===1650)await screenshot('感知断流')
    }
    assert(samples[0].path>samples[2].path)
    assert.deepEqual(samples[0],samples[3])
    assert(samples[0].gp.includes('move_base')&&samples[2].gp.includes('缺失'))
    if(arg.startsWith('7f82'))assert(samples[1].info.includes('断流'))
    await mouseClick(find('button','退出回放'))
    await wait('!'+root)
    await openRecording(arg);await wait(root+'?.dataset.time==="0"',90000)
    for(const key of ['main-path','mini-sparse','mini-cloud','mini-prediction'])
      assert.equal(await evaluate(q('[data-layer="'+key+'"]')+'.checked'),key!=='main-path')
    await toggle('main','path',true)
    await seek(4000)
    await screenshot('世界主图与感知')
    assert.deepEqual(await runIds(),before)
    await record({first,second,large,resized,samples,created:0})
  }else if(action==='history'||action==='nav-history'){
    const before=await runIds()
    if(action==='nav-history'){
      await mouseClick(q('#t100-nav-goal'))
      await wait(q('.t100-goal-panel'))
    }
    await openRecording(arg)
    await wait(q('#t100-baseline')+'.options.length')
    assert(!await evaluate('!!'+q('.t100-goal-panel')+'||t100Native.desktop.nav'))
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
    await wait('Number('+range+'.max)>20000')
    await mouseClick(q('#t100-rerun'))
    await wait(q('#t100-rerun-dialog pre')+'.innerText.includes("旧录制")')
    assert(await evaluate(q('#t100-rerun-start')+'.disabled'))
    await mouseClick(find('#t100-rerun-dialog button','取消'))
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
    const info=await evaluate('({label:'+q('.t100-replay .identity')+'.innerText,rerunDisabled:'+q('#t100-rerun-start')+'.disabled,candidateCanvases:document.querySelectorAll(".t100-compare-view").length,map:window.t100Native.player.wrapper.playerScene.sceneParser.mapName,central:!!document.querySelector(".stage.t100-player-visible")})')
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
    if(!await evaluate('!!'+q('.pair-tools'))){
      if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
      await mouseClick(q('[data-compare-run="'+version+'"]'))
    }
    await wait(q('[aria-label="对齐"]')+'?.options.length')
    await set(q('[aria-label="对齐"]'),'task')
    await wait(q('.native-viewports')+'.dataset.time==="0"')
    const starts=await evaluate('Array.from(document.querySelectorAll(".identity"),e=>Number(e.dataset.simMs))')
    await wait('document.querySelectorAll(".t100-compare-view canvas").length>=2 && '+q('.native-viewports')+'.dataset.time!==undefined')
    async function sides(){
      return evaluate('Array.from(document.querySelectorAll(".t100-compare-view"),(v,i)=>{const scene=v.t100PlayerScene,label=document.querySelectorAll(".identity")[i];return {status:label.dataset.status,name:label.textContent,t:Number(label.dataset.simMs),ego:[...scene.egoMap.values()].some(o=>o.model.visible),vehicles:[...scene.trafficVMap.values()].filter(o=>o.model?.visible).length}})')
    }
    const listings=(await (await fetch('http://127.0.0.1:8786/api/runs')).json()).runs
    const ends=[arg,version].map((id,i)=>listings.find(r=>r.run_id===id).last_ms-starts[i])
    const first=ends[0]<ends[1]?0:1
    assert(Math.abs(ends[0]-ends[1])>=50)
    await seek(ends[first]+Math.max(50,Math.floor(Math.abs(ends[0]-ends[1])/100)*50))
    const ended=await sides()
    assert(ended[first].status==="ended"&&!ended[first].ego&&!ended[first].vehicles&&ended[1-first].status==="ok"&&ended[1-first].ego,JSON.stringify(ended))
    await screenshot('双窗-提前结束-'+arg.slice(0,8))
    // All production archives sampled every 50ms. Supply the actual archive reader's
    // missing packet from an isolated copy with just one sample omitted.
    assert(/^[a-f0-9]{32}$/.test(arg))
    const t=20000+starts[0]
    const fixture=JSON.parse(execFileSync('python3',['-c',`
import json, pathlib, shutil, sqlite3, sys, tempfile
sys.path[:0]=['S','S/maps','S/tools/tad_sim']
from history import RecordedRun
source=pathlib.Path('S/runs/tad-sim/runs') / sys.argv[1]
with tempfile.TemporaryDirectory() as tmp:
    dest=pathlib.Path(tmp)
    shutil.copyfile(source/'manifest.json',dest/'manifest.json')
    for item in source.glob('*.blocks'):
        shutil.copyfile(item,dest/item.name)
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
      await seek(t-starts[0]);missing=await sides()
      assert(missing[0].status==="missing"&&!missing[0].ego&&!missing[0].vehicles&&missing[1].status==="ok"&&missing[1].ego,JSON.stringify(missing))
      await screenshot('双窗-隔离缺帧样本-'+arg.slice(0,8))
    }finally{await evaluate('window.fetch=window.'+key+';delete window.'+key)}
    await seek(t-starts[0]+50)
    const restored=await sides();assert(restored.every(o=>o.status==="ok"&&o.ego&&o.vehicles===1),JSON.stringify(restored))
    await fs.writeFile(path.join(out,'回放边界-'+arg.slice(0,8)+'.json'),JSON.stringify({ended,missing,sampleFixture:"在临时副本中删去一个50ms样本",restored},null,2))
    console.log(JSON.stringify({ended,missing,restored}))
  }else if(action==='pair'||action==='compare'){
    if(!await evaluate('!!'+q('.pair-tools'))){
      await dismissSaved()
      if(!await evaluate('!!'+q('#t100-project-recordings')))await mouseClick(q('#shortcut-play'))
      await mouseClick(q('[data-compare-run="'+version+'"]'))
    }
    const camera=q('[aria-label="视角联动"]'),anchor=q('[aria-label="对齐"]'),tracks=q('[aria-label="叠加对比"]')
    const time=q('.native-viewports')+'.dataset.time'
    const sample=async t=>{
      await evaluate('t100HistoryPlayback.seek('+t+')')
      await wait(time+'==="'+t+'"',40000)
      return evaluate('Array.from(document.querySelectorAll(".identity"),e=>({status:e.dataset.status,t:Number(e.dataset.simMs)}))')
    }
    await wait(camera+' && '+time+'!==undefined',90000)
    assert.equal(await evaluate(q('#t100-baseline')+'.value'),arg)
    assert.equal(await evaluate(q('#t100-candidate')+'.value'),version)
    if(!await evaluate(find('.pair-tools button','运动曲线')+'.disabled'))await mouseClick(find('.pair-tools button','运动曲线'))
    await set(anchor,'task')
    const zero=await sample(0),at=await sample(300)
    assert.deepEqual(at.map(s=>s.t),zero.map(s=>s.t+300))
    await wait(q('.pair-panel output')+'.innerText.includes("实速")')
    const values=await evaluate(q('.pair-panel output')+'.innerText')
    if(action==='compare'){
      const times=await sample(Number(control))
      const meshes=await Promise.all([arg,version].map((id,index)=>geometry('document.querySelectorAll(".t100-compare-view")['+index+'].t100PlayerScene',JSON.stringify(id),String(times[index].t))))
      for(const side of meshes)assert(side.error_m<.02,JSON.stringify(side))
      await mouseClick(q('#player-controls-play,#player-controls-pause'))
      await wait('Number('+range+'.value)!=='+Number(control))
      if(await evaluate('t100Native.desktop.playing'))await mouseClick(q('#player-controls-play,#player-controls-pause'))
      const paused=await evaluate(range+'.value')
      await new Promise(ok=>setTimeout(ok,250));assert.equal(await evaluate(range+'.value'),paused)
      await sample(300)
    }
    if(!await evaluate(q('.pair-review input[type="checkbox"]')+'.checked'))await mouseClick(q('.pair-review input[type="checkbox"]'))
    await screenshot('对照-运动曲线')
    const views='Array.from(document.querySelectorAll(".t100-compare-view"),v=>v.t100PlayerScene)'
    const pose=()=>evaluate(views+'.map(s=>[...s.cameraTop.position.toArray(),s.topSceneZoomFactor])')
    await set(camera,'follow')
    const cameras={follow:await pose()}
    assert.equal(cameras.follow[0][3],cameras.follow[1][3])
    await set(camera,'area');cameras.area=await pose()
    assert.deepEqual(...cameras.area)
    await set(camera,'free')
    const prior=await pose()
    await evaluate('document.querySelectorAll(".t100-compare-view")[1].dispatchEvent(new WheelEvent("wheel",{deltaY:100}))')
    cameras.free=await pose()
    assert.deepEqual(prior[0],cameras.free[0]);assert.notDeepEqual(prior[1],cameras.free[1])
    for(const k of ['gp','trajectory','','actual_path'])await set(tracks,k)
    assert.equal(await evaluate(time),'300')
    const choices=await evaluate('Array.from('+anchor+'.options,o=>[o.value,o.textContent])')
    const valid=choices.slice(1).find(([,v])=>!v.includes('未触发')&&!v.includes('不同'))
    let aligned
    if(valid){
      await set(anchor,valid[0]);await wait(time+'==="0"')
      aligned=await sample(300)
    }
    await mouseClick(find('.pair-tools button','决策对比'))
    await wait(q('.pair-detail summary')+'?.textContent.includes("基线")')
    await evaluate(q('.pair-detail summary')+'.scrollIntoView({block:"nearest"})')
    await mouseClick(q('.pair-detail summary'))
    await screenshot('对照-决策时间线')
    await mouseClick(find('.pair-tools button','绕障明细'))
    await screenshot('对照-绕障明细')
    await record({zero,at,values,cameras,choices,aligned})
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
  const changes=[]
  try{
    await mouseClick(q('#t100-intervene'))
    await click(find('#t100-intervention summary','场景对象'))
    await click(find('#t100-intervention summary','环境与感知'))
    await fill(q('#iv-rain_mmh'),'0')
    for(const [key,source,rain,label] of [['simulate','S_simulated',0,'S 模拟天气'],['native','ENVIRONMENTAL',30,'原生读回']]){
      await click(q('#iv-'+key))
      await wait('t100Navigation.previews().length===1')
      await mouseClick(q('#t100-single-step'))
      await wait('t100Native.desktop.phase==="paused" && t100Navigation.previews().length===0 && '+w+'.current?.source==='+JSON.stringify(source))
      await wait(q('#t100-weather-view')+'.innerText.includes('+JSON.stringify(label)+')')
      const row=await evaluate('({ms:'+f+'.sdk_ms,weather:'+w+',badge:'+q('#t100-weather-view')+'.innerText,panel:'+q('#t100-decision')+'.innerText})')
      assert.equal(row.weather.native.values.rain_mmh,30)
      assert.equal(row.weather.current.values.rain_mmh,rain)
      assert.equal(row.weather.algorithm.weather_source,source)
      assert.equal(row.weather.perception.source,source)
      assert.equal(row.weather.next_motion.source,source)
      assert(row.panel.includes('当前决策及原因'))
      changes.push(row)
      await screenshot('手动天气-'+key)
    }
  }finally{
    await evaluate('t100Navigation.stop()')
    await wait('!t100Native.desktop.nav',90000)
  }
  await record({id,sample,changes})
}
