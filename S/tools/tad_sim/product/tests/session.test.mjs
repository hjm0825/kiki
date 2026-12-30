import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'
import assert from 'node:assert/strict'

// Transport failure fixtures only. Native verification reads S and C1 receipts separately.
function harness(request){
  const env={window:{},performance,setTimeout}
  for(const name of ['model','session'])
    vm.runInNewContext(readFileSync(new URL('../desktop/'+name+'.js',import.meta.url),'utf8'),env)
  const session=env.window.t100ProductSession({M:env.window.t100ProductModel,ui:{request},details(){}})
  const body={action:'pause',request_id:'4'.repeat(32),run_id:'7'.repeat(32),at_ms:750,ego:'Ego_001',payload:{}}
  const box=()=>({message:{dataset:{}}})
  return {session,body,box}
}

test('a confirmed receipt never advances an older live view or another task',async()=>{
  const {session,body,box}=harness(async()=>({...body,status:'applied',source_ms:1050,reason:'已停稳'}))
  const ctx={live:true,following:true,run:body.run_id,t:1000}
  assert.equal(session.awaitingFrame(ctx),false)
  assert.equal((await session.perform(box(),body)).status,'applied')
  assert.equal(session.awaitingFrame(ctx),true)
  assert.equal(ctx.t,1000)
  for(const next of [{t:1050},{t:1100},{following:false},{ended:true},{run:'8'.repeat(32)}])
    assert.equal(session.awaitingFrame({...ctx,...next}),false)
})

test('reopening the dock preserves an in-flight request and an explicit rejection',async()=>{
  let release
  const paths=[]
  const {session,body,box}=harness((path,data)=>{
    paths.push(path)
    assert.equal(data,body)
    return new Promise(resolve=>{release=resolve})
  })
  const first=box(),second=box()
  const response=session.perform(first,body)
  session.restore(second,{run:body.run_id})
  assert.equal(second.message.dataset.status,'sending')
  assert.equal(second.message.dataset.at,'750')
  await assert.rejects(session.perform(second,body),/等待/)
  release({...body,status:'rejected',source_ms:1350,reason:'已过期'})
  assert.equal((await response).status,'rejected')
  assert.equal(paths.length,1)
  assert.equal(second.message.dataset.status,'rejected')
  assert.match(second.message.textContent,/已过期/)
  assert.equal(second.message.dataset.source,'1350')
  assert.equal(second.message.dataset.at,'750')
  const foreign=box()
  session.restore(foreign,{run:'8'.repeat(32)})
  assert.equal(foreign.message.dataset.status,undefined)
})

test('lost receipt after acceptance is still unknown after reopening and never re-posted',async()=>{
  let count=0
  const {session,body,box}=harness(async(path,data)=>{
    count++
    if(count===1)return {...body,status:'accepted',source_ms:800,reason:'受理'}
    assert.equal(data,undefined)
    assert.equal(path,'/api/p2/receipt?run_id='+body.run_id+'&request_id='+body.request_id)
    throw Error('无连接')
  })
  const first=box(),second=box()
  assert.equal(await session.perform(first,body),null)
  session.restore(second,{run:body.run_id})
  assert.equal(count,2)
  assert.equal(second.message.dataset.status,'unknown')
  assert.match(second.message.textContent,/无连接.*不自动重发/)
  assert.equal(second.message.dataset.at,'750')
  assert.equal(second.message.dataset.source,'')
})

test('reversed receipt time is not execution evidence',async()=>{
  let count=0
  const {session,body,box}=harness(async()=>++count===1?
    {...body,status:'accepted',source_ms:900,reason:'受理'}:
    {receipt:{...body,status:'applied',source_ms:850,reason:'时间无效'}})
  const current=box()
  assert.equal(await session.perform(current,body),null)
  assert.equal(current.message.dataset.status,'unknown')
  assert.match(current.message.textContent,/回退/)
  assert.equal(count,2)
})
