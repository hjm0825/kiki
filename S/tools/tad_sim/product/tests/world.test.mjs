import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {test} from 'node:test'
import assert from 'node:assert/strict'

const env={window:{},performance,setTimeout}
for(const name of ['model','session'])
  vm.runInNewContext(readFileSync(new URL('../desktop/'+name+'.js',import.meta.url),'utf8'),env)
const M=env.window.t100ProductModel
const run='4'.repeat(32)
const world={run_id:run,epoch:7,revision:2,frozen:true,source_ms:500}
const ctx={live:true,following:true,run,t:500,p:{context:{epoch:7}},product:{freeze:world}}
const actions=['freeze','unfreeze','step','pause','resume','cancel']
const body={run_id:run,request_id:'3'.repeat(32),action:'step',ego:'Ego_001',at_ms:500,
  payload:{revision:2,duration_ms:100}}
const final={...body,source_ms:600,status:'applied',samples_ms:[550,600],reason:'2 actual steps'}

test('a moving-world freeze requires a current frame and never renews a stale one',()=>{
  const running={...ctx,product:{freeze:{...world,frozen:false}}}
  const now=performance.now()
  assert.equal(M.canUse('freeze',{...running,operatorUntil:now+500},actions),'')
  for(const operatorUntil of [undefined,NaN,0,now])
    assert.ok(M.canUse('freeze',{...running,operatorUntil},actions))
  for(const op of ['step','unfreeze'])
    assert.equal(M.canUse(op,{...ctx,operatorUntil:0},actions),'')
})

test('freeze from a live history cursor is rechecked and playback has no permissions',()=>{
  for(const action of actions){
    assert.ok(M.canUse(action,{...ctx,live:false},actions))
    assert.ok(M.canUse(action,{...ctx,ended:true},actions))
    assert.equal(!M.canUse(action,{...ctx,following:false},actions),action==='freeze')
    assert.equal(!M.canUse(action,ctx,actions),['step','unfreeze'].includes(action))
  }
  for(const change of [{epoch:6},{source_ms:450},{run_id:'old'},{revision:null},{frozen:null}])
    assert.ok(M.canUse('step',{...ctx,product:{freeze:{...world,...change}}},actions))
})

test('invalid native counts, clocks or missing intermediate samples are never applied',()=>{
  assert.equal(M.receipt(body,final),final)
  for(const change of [{samples_ms:[]},{samples_ms:[550,650]},{source_ms:650},{source_ms:601},
    {source_ms:450},{samples_ms:undefined},{request_id:'other'}])
    assert.throws(()=>M.receipt(body,{...final,...change}))
  const unfreeze={...body,action:'unfreeze',payload:{revision:2}}
  assert.throws(()=>M.receipt(unfreeze,{...final,action:'unfreeze',samples_ms:[]}))
})

test('world operations send one POST and poll only the original request',async()=>{
  const log=[]
  const request=async(path,data)=>{
    log.push([path,data])
    if(data)return {...body,source_ms:500,status:'pending',reason:'pending'}
    return {receipt:final}
  }
  const session=env.window.t100ProductSession({M,ui:{request},details(){}})
  const box={message:{dataset:{}}}
  assert.equal(await session.perform(box,body),final)
  assert.equal(log.length,2)
  assert.equal(log[0][1],body)
  assert.equal(log[1][0],'/api/p2/receipt?run_id='+run+'&request_id='+body.request_id)
  assert.equal(log[1][1],undefined)
  assert.equal(box.message.dataset.status,'applied')
  const next={message:{dataset:{}}}
  session.restore(next,ctx)
  assert.equal(next.message.dataset.source,'600')
})
