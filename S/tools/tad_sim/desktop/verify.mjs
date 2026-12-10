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
const range=q('#t100-replay-time')
async function seek(t){
  const max=Number(await wait(range+'.max'))
  assert(t>=0 && t<=max)
  await mouseClick(range)
  await evaluate('('+range+').focus()')
  const begin=await hit(range,.04),end=await hit(range,Math.max(.001,Math.min(.999,t/max)))
  await cmd('Input.dispatchMouseEvent',{type:'mousePressed',...begin,button:'left',clickCount:1})
  await cmd('Input.dispatchMouseEvent',{type:'mouseMoved',...end,button:'left',buttons:1})
  await cmd('Input.dispatchMouseEvent',{type:'mouseReleased',...end,button:'left',clickCount:1})
  const correction=(t-Number(await evaluate(range+'.value')))/50
  assert(Math.abs(correction)<50,'鼠标拖动未命中仿真时间轴')
  for(let i=0;i<Math.abs(correction);i++)await press(correction>0?'ArrowRight':'ArrowLeft',correction>0?'ArrowRight':'ArrowLeft')
  await wait(q('.native-viewports')+'.dataset.time==='+JSON.stringify(String(t)))
}
async function runIds(){
  return evaluate('(async()=>(await(await fetch("http://127.0.0.1:8786/api/runs")).json()).runs.map(r=>r.run_id).sort())()')
}
function historyActive(){return evaluate(q('#t100-history-open')+'.getAttribute("aria-pressed")')}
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
  await wait(store+' && '+state)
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
  }else if(action==='configure'){
    await click(q('#shortcut-planner-config'))
    await set(q('#t100-planning'),version);await set(q('#t100-control'),control)
    await click(q('#t100-apply'))
    await wait(q('#t100-apply')+'.textContent==="已应用"')
    await screenshot('主车配置-'+version+'-'+control)
    const info=await status();assert.equal(info.controller,version+' + '+control)
    // Native mission close, as used by the dialog's close button.
    await evaluate(store+'.commit("mission/updateState",{currentMission:null})')
    await record(info)
  }else if(action==='open'){
    await openScene(arg);await screenshot('编辑器-'+arg);await record(await status())
  }else if(action==='stop'){
    assert.equal((await status()).run_id,arg)
    if(await evaluate(q('.t100-stop')+'?.hidden===false'))await mouseClick(q('.t100-stop'))
    await wait(q('.t100-stop')+'.hidden',60000)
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
    assert.equal((await status()).controller,version+' + '+control)
    await dismissSaved()
    await mouseClick(q('#shortcut-play'))
    await wait('!!document.querySelector("dialog[open] #t100-save-now") || !!document.querySelector(".stage.t100-player-visible") || !!document.querySelector(".t100-status.t100-error")',90000)
    if(await evaluate('!!'+q('#t100-save-now')))await mouseClick(q('#t100-save-now'))
    const id=await wait(q('#t100-status')+'.dataset.sampleMs && '+q('#t100-status')+'.dataset.runId',120000)
    await wait('Number('+q('#t100-status')+'.dataset.sampleMs)>1500')
    await screenshot('原生播放-'+arg+'-'+version+'-'+control+'-'+id.slice(0,8))
    await record({run:id,...await status()})
  }else if(action==='history'){
    const before=await runIds()
    const button=q('#t100-history-open')
    assert.equal(await evaluate(q('#shortcut-play')+'.nextElementSibling.id'),'t100-history-open')
    assert.equal(await evaluate(button+'.textContent'),'历史回放')
    if(!await evaluate('!!'+q('#t100-history')))await mouseClick(button)
    await wait(q('#t100-baseline')+'.options.length')
    const after=await runIds();assert.deepEqual(after,before);assert.equal(await historyActive(),'true')
    await screenshot('原生历史入口');await record({label:'历史回放',adjacent:true,recordings:after.length,created:0})
  }else if(action==='edit'){
    await dismissSaved()
    if(await evaluate('!!'+q('#t100-history')))await mouseClick(find('button','退出回放'))
    else if(await evaluate('!!document.querySelector(".stage.t100-player-visible")'))await mouseClick(q('#shortcut-scenario-edit'))
    await wait('!document.querySelector(".stage.t100-player-visible") && !'+q('#t100-history'))
    assert.equal(await historyActive(),'false')
    await openScene(arg)
    await record(await status())
  }else if(action==='legacy'){
    await dismissSaved()
    if(!await evaluate('!!'+q('#t100-history')))await mouseClick(q('#t100-history-open'))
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
    if(!await evaluate('!!'+q('#t100-history')))await mouseClick(q('#t100-history-open'))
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
    if(!await evaluate('!!'+q('#t100-history')))await mouseClick(q('#t100-history-open'))
    if(await evaluate(q('#t100-replay-play')+'?.textContent==="暂停"'))await mouseClick(q('#t100-replay-play'))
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
      const range=q('#t100-replay-time')
      await wait(range+'.max>='+t)
      await wait(q('.native-viewports')+'.dataset.time!==undefined && document.querySelectorAll(".t100-compare-view canvas").length>=2')
      await wait('document.querySelectorAll(".run-metrics button").length===2 && '+q('.run-metrics')+'.innerText.includes("（0–")',60000)
      const markers=[]
      for(let index=0;index<2;index++){
        await mouseClick(q('#t100-replay-play'))
        const button='document.querySelectorAll(".run-metrics button")['+index+']'
        const label=await evaluate(button+'.textContent')
        const markerTime=Math.round(Number(label.match(/([\d.]+) s/)[1])*1000)
        await mouseClick(button)
        await wait(q('.native-viewports')+'.dataset.time==='+JSON.stringify(String(markerTime)))
        const clocks=await evaluate('Array.from(document.querySelectorAll(".identity"),e=>Number(e.dataset.simMs))')
        assert.deepEqual(clocks,[markerTime,markerTime])
        assert.equal(await evaluate(q('#t100-replay-play')+'.textContent'),'播放')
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
      await mouseClick(q('#t100-replay-play'));await wait('Number('+range+'.value)!=='+t)
      if(await evaluate(q('#t100-replay-play')+'.textContent==="暂停"'))await mouseClick(q('#t100-replay-play'))
      const paused=await evaluate(range+'.value')
      await new Promise(ok=>setTimeout(ok,250));assert.equal(await evaluate(range+'.value'),paused)
      await record({sides,raw,meshes,paused,markers,metrics})
    }
  }else throw Error('未知验收动作 '+action)
}catch(e){console.error(e.message,JSON.stringify(await status().catch(()=>null)));process.exitCode=1}
finally{ws.close()}
