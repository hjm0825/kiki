// Run with node --test test-entry-playlist.mjs. No browser, network or simulator.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {setImmediate as flush} from 'node:timers/promises'
import test from 'node:test'
import {runInNewContext} from 'node:vm'

const source=readFileSync(new URL('entry.js',import.meta.url),'utf8')
const runs=Array.from({length:36},(_,i)=>({
  run_id:'recording-'+i,first_ms:0,status:'complete',frame_count:131,
  snapshot:{p2_mvp:{case_id:'M'+String(1+Math.floor(i/3)).padStart(2,'0'),repeat:i%3+1,complete:true}}
}))
class Element {
  constructor(tag){
    Object.assign(this,{tag,children:[],dataset:{},style:{},classList:{toggle(k,on){this[k]=on},contains(k){return this[k]===true}},isConnected:true})
  }
  get childElementCount(){return this.children.length}
  querySelector(key){
    if(key==='#'+this.id)return this
    for(const c of this.children){const node=c.querySelector(key);if(node)return node}
  }
  contains(n){return this.children.includes(n)}
  append(...children){this.children.push(...children)}
  prepend(child){this.children.unshift(child)}
  replaceChildren(){this.children=[]}
  remove(){this.isConnected=false}
  setAttribute(){}
}

// Use the same live validators as the desktop. Only button installation is
// stubbed so report, playlist and live all enter the real openHistory().
const p2Window={}
runInNewContext(readFileSync(new URL('p2.js',import.meta.url),'utf8'),{window:p2Window})
const init='/api/scenes/initialize'
const catalogs='planners/getAllCatalogs',scenes='scenario/getScenarioList'
const sample=(ms,id='recording-20')=>({
  run:{...structuredClone(runs[20]),run_id:id,status:'recording',ego:'Ego_001'},
  packet:{sample_ms:ms,native:{ego:[1,2,0]},frame:{sim_ms:ms,
    p2:{case_id:runs[20].snapshot.p2_mvp.case_id,context:{task:id,ego:'Ego_001'}}}}
})

async function mount(initial=runs,readonly=true,{delayed=false,refresh=sample(7250)}={}){
  const playlist=new Element('div'),stage=new Element('section'),pending=[],opened=[]
  const calls=[],gates=[],liveReads=[]
  const wait=label=>{
    calls.push(label)
    if(delayed)return new Promise((resolve,reject)=>gates.push({label,resolve,reject}))
  }
  const advance=async (label,failure)=>{
    const gate=gates.shift()
    assert.equal(gate?.label,label,'wrong initialization stage')
    if(failure)gate.reject(new Error(failure))
    else gate.resolve()
    await flush()
  }
  const app={__vue_app__:{config:{globalProperties:{$store:{state:{scenario:{}},dispatch:wait}}}}}
  const document={createElement:tag=>new Element(tag),addEventListener(){},querySelectorAll:()=>[],
    querySelector:q=>({'#app':app,'.left-bar .playlist':playlist,'.stage':stage}[q]||playlist.querySelector(q))}
  const reply=body=>({ok:true,json:async()=>body})
  const fetch=async url=>{
    if(url.endsWith('/api/runs'))
      return new Promise(resolve=>pending.push(body=>resolve(reply(structuredClone(body)))))
    if(url.endsWith(init)){
      await wait(init)
      return reply({ok:true})
    }
    if(url.endsWith('/api/p2/live')){
      liveReads.push(url)
      return reply(structuredClone(refresh))
    }
    return reply({})
  }
  let opts
  const window={t100Workspace:{cancelPick(){},mode(){}},
    t100Replay:{mount(host,options){opened.push(options);return {dispose(){}}}},
    t100P2:{...p2Window.t100P2,install:async options=>{
      opts=options;opts.batches.hidden=true;return true
    }}}
  // No 27-second wall wait. Every retry still executes the real entry.js loop.
  runInNewContext(source,{document,window,fetch,setTimeout:fn=>queueMicrotask(fn),
    MutationObserver:class {observe(){}}})
  const respond=async (data,index=0)=>{
    assert(pending[index],'expected a fresh listing request')
    pending.splice(index,1)[0]({readonly,runs:data})
    await flush()
  }
  await respond(initial)
  const list=document.querySelector('#t100-project-recordings')
  const button=i=>list.children[i].children[0]
  const open=()=>opts.openHistory(runs[20].run_id,5050,'',runs[20].snapshot.p2_mvp)
  const close=async()=>{
    await open()
    await opened.at(-1).close()
  }
  const start=entry=>{
    if(entry==='playlist')return button(20).onclick()
    if(entry==='report')return opts.guard(open)
    // p2.js supplies a valid packet on the initial click. Only the refresh
    // requested by entry.js after the scene is ready reaches fetch above.
    if(entry==='live')return opts.guard(()=>opts.openLive(sample(1750)))
    throw Error('unknown entry')
  }
  return {button,list,opened,close,respond,start,calls,advance,liveReads,
    status:stage.querySelector('#t100-status')}
}

test('M07 #3 exit between report and playlist preserves pressed button, menu and focus target',async()=>{
  const e=await mount()
  await e.close()
  const down=e.button(20),menu=e.list.children[20].children[1]
  menu.open=true
  await e.respond(runs)
  assert.equal(e.button(20),down,'unchanged readonly run replaced between pointerdown and pointerup')
  assert.equal(e.list.children[20].children[1],menu)
  assert(menu.open)
  await down.onclick()
  assert.deepEqual(e.opened.map(o=>[o.baselineId,o.initialTime]),[['recording-20',5050],['recording-20',0]])
})

test('new status, order, empty lists and stale out-of-order replies',async()=>{
  const e=await mount()
  await e.close()
  await e.close()
  const changed=structuredClone(runs)
  changed[20].snapshot.p2_mvp.complete=false
  await e.respond(changed,1)
  assert(e.button(20).disabled)
  await e.respond(runs)
  assert(e.button(20).disabled)
  await e.close()
  await e.respond([...runs].reverse())
  assert.equal(e.button(0).dataset.runId,runs.at(-1).run_id)
  await e.close()
  await e.respond([])
  assert.equal(e.list.children[0].textContent,'暂无录制')
  await e.close()
  await e.respond([...runs].reverse())
  assert.equal(e.button(0).dataset.runId,runs.at(-1).run_id)
})

test('writable, mixed and non-P2 lists retain the original refresh path',async()=>{
  const old={run_id:'legacy',status:'complete'}
  for(const [data,readonly] of [[runs,false],[[old],true],[[runs[0],old],true]]){
    const e=await mount(data,readonly),before=e.button(0)
    await e.close()
    await e.respond(data)
    assert.notEqual(e.button(0),before)
    assert.equal(e.button(0).dataset.runId,before.dataset.runId)
  }
})

function noPlayer(e){
  assert.equal(e.opened.length,0,'mounted a player before a usable scene and recording')
  assert.equal(e.liveReads.length,0,'refreshed the live packet before the scene was ready')
}
function visibleFailure(e){
  assert.equal(e.opened.length,0)
  assert.equal(e.status.hidden,false,'failure was hidden from the operator')
  assert.match(e.status.textContent,/\S/)
  assert(e.status.classList.contains('t100-error'),'failure did not use the error status')
}
async function releaseScene(e){
  await flush()
  noPlayer(e)
  await e.advance(init)
  noPlayer(e)
  await e.advance(catalogs)
  noPlayer(e)
  await e.advance(scenes)
}

for(const entry of ['report','playlist','live']){
  test(entry+' waits for map upload, catalog and scenario list; live uses a fresh packet',async()=>{
    const e=await mount(runs,true,{delayed:true})
    const opening=e.start(entry)
    await releaseScene(e)
    await opening
    assert.deepEqual(e.calls,[init,catalogs,scenes])
    assert.equal(e.opened.length,1)
    const player=e.opened[0]
    assert.equal(player.baselineId,runs[20].run_id)
    assert.equal(player.initialTime,entry==='report'?5050:0)
    assert.equal(e.liveReads.length,entry==='live'?1:0)
    if(entry==='live'){
      assert.equal(player.live.run.run_id,runs[20].run_id)
      assert.equal(player.live.packet.sample_ms,7250)
      assert.equal(player.live.packet.frame.sim_ms,7250)
    }
  })

  test(entry+' cannot mount when all 45 scene initialization attempts fail',async()=>{
    const e=await mount(runs,true,{delayed:true})
    const opening=e.start(entry)
    for(let n=0;n<45;n++){
      noPlayer(e)
      await e.advance(init,'测试地图初始化失败')
    }
    await opening
    assert.deepEqual(e.calls,Array(45).fill(init))
    noPlayer(e)
    visibleFailure(e)
    await e.start(entry)
    noPlayer(e)
    visibleFailure(e)
    assert.equal(e.calls.length,45,'a click silently started another retry loop')
  })
}

test('a waiting live click survives failed upload and dispatch retries exactly once',async()=>{
  const e=await mount(runs,true,{delayed:true})
  const opening=e.start('live')
  await e.advance(init,'第一次上传失败')
  noPlayer(e)
  await e.advance(init)
  await e.advance(catalogs,'目录尚未就绪')
  noPlayer(e)
  await e.advance(init)
  await e.advance(catalogs)
  await e.advance(scenes,'场景列表尚未就绪')
  noPlayer(e)
  await releaseScene(e)
  await opening
  assert.deepEqual(e.calls,[init,init,catalogs,init,catalogs,scenes,init,catalogs,scenes])
  assert.equal(e.opened.length,1)
  assert.equal(e.liveReads.length,1)
  assert.equal(e.opened[0].live.packet.sample_ms,7250)
})

for(const [reason,change] of [
  ['no active recording',p=>{p.run=null;p.packet=null}],
  ['same recording completed',p=>{p.run.status='complete'}],
  ['another recording of the same case',p=>Object.assign(p,sample(7250,'replacement'))],
  ['repeat changed despite same id',p=>{p.run.snapshot.p2_mvp.repeat++}],
  ['live clock rollback within one run',p=>Object.assign(p,sample(1500))],
  ['cross-run frame',p=>{p.packet.frame.p2.context.task='other'}],
  ['wrong frame time',p=>{p.packet.frame.sim_ms=7200}],
  ['missing native position',p=>{p.packet.native.ego=null}],
  ['missing current packet',p=>{p.packet=null}]
]){
  test('live refresh refuses '+reason+' instead of opening the old packet',async()=>{
    const refresh=sample(7250)
    change(refresh)
    const e=await mount(runs,true,{delayed:true,refresh})
    const opening=e.start('live')
    await releaseScene(e)
    await opening
    assert.equal(e.liveReads.length,1)
    visibleFailure(e)
  })
}

test('ordinary legacy history does not wait for the P2 scene gate',async()=>{
  const e=await mount([{run_id:'legacy',status:'complete'}],true,{delayed:true})
  const opening=e.button(0).onclick()
  await flush()
  assert.equal(e.opened.length,1)
  assert.equal(e.opened[0].baselineId,'legacy')
  assert.equal(e.liveReads.length,0)
  await opening
  for(const stage of [init,catalogs,scenes])await e.advance(stage)
  assert.equal(e.opened.length,1)
})
