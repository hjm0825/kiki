import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {test} from 'node:test'
import assert from 'node:assert/strict'

const env={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/model.js',import.meta.url),'utf8'),env)
const M=env.window.t100ProductModel
const run='4'.repeat(32),id='b'.repeat(32),actions=['preview_pedestrian','undo_pedestrian']
const freeze={run_id:run,epoch:7,revision:2,frozen:true,source_ms:500,can_edit:true}
const ctx={live:true,following:true,run,t:500,p:{context:{epoch:7}},product:{freeze}}
const staged={...ctx,product:{freeze:{...freeze,draft:{preview_id:id}}}}

test('only a current frozen engineering frame can stage or undo one crossing',()=>{
  for(const [n,action] of actions.entries()){
    assert.equal(!M.canUse(action,ctx,actions),n===0)
    assert.equal(!M.canUse(action,staged,actions),n===1)
    const frame=n?staged:ctx
    for(const change of [{live:false},{ended:true},{following:false},{t:550},
      {product:{...frame.product,operator_actions:['confirm']}},
      {product:{freeze:{...frame.product.freeze,can_edit:false}}}])
      assert.ok(M.canUse(action,{...frame,...change},actions))
  }
})

test('the original preview or undo must be confirmed at the same instant without application',()=>{
  for(const [n,action] of actions.entries()){
    const body={run_id:run,request_id:n?'c'.repeat(32):id,action,ego:'Ego_001',at_ms:500,
                payload:n?{revision:3,preview_id:id}:{revision:2}}
    const reply={...body,source_ms:500,status:'applied',phase:n?'withdrawn':'previewed',preview_id:id,reason:'ok'}
    assert.equal(M.receipt(body,reply),reply)
    for(const bad of [{source_ms:550},{phase:'committed'},{preview_id:'other'},{edit_result:{}}])
      assert.throws(()=>M.receipt(body,{...reply,...bad}))
  }
})
