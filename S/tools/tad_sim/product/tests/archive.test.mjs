import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'

const box={window:{}}
for(const name of ['model','archive']){
  const file=new URL('../desktop/'+name+'.js',import.meta.url)
  vm.runInNewContext(readFileSync(file,'utf8').replaceAll('p2_mvp','p2_product'),box)
}
const view=box.window.t100Archive
test('playlist focus matches a unique real slot at the expected clock',()=>{
  const meta={case_id:'Q',condition_hash:'a',repeat:2,slot:2,complete:true}
  const focus={...meta,at_ms:150,run_id:'id'}
  const run={snapshot:{p2_product:meta},run_id:'id',report_focus:focus,first_ms:0,last_ms:150,status:'complete'}
  assert.equal(view.focus(run),150)
  for(const bad of [{at_ms:140},{at_ms:200},{condition_hash:'b'},{slot:'2'},{run_id:'z'},{repeat:1},{case_id:'Q2'}])
    assert.equal(view.focus({...run,report_focus:{...focus,...bad}}),null)
  assert.equal(view.focus({...run,condition_issue:'drift'}),null)
  assert.equal(view.focus({...run,report_result:{at_ms:0}}),null)
  assert.equal(view.focus({...run,status:'interrupted'}),null)
  const conditions=[{id:'Q',cid:'a',slots:[1,2,3]}]
  const record={verdict:'失败',item:focus,r:run}
  const slots=records=>view.planRows(conditions,records)
  assert.equal(slots([record])[1].run,run)
  assert.equal(slots([record])[0].note,'未列入本批')
  for(const patch of [{layer:'新增'},{supplement:'extra'},{scope_issue:'缺证'}]){
    const extra={...record,item:{...record.item,...patch}}
    assert.equal(slots([extra])[1].run,null)
    assert.equal(slots([record,extra])[1].run,run)
  }
  for(const records of [[record,record],[{...record,error:'无完整实录'}],
    [{...record,item:{...focus,condition_hash:'z'}}],[{...record,item:{...focus,repeat:1}}]])
    assert.equal(slots(records)[1].run,null)
})
test('planned-size UI pagination preserves order, exact positions and incomplete rows',()=>{
  const rows=Array.from({length:4026},(_,i)=>({item:{slot:i+1},issue:i%3===0?'missing':''}))
  const read=(query,filter,page,size)=>view.pages(rows,query,filter,page,size,x=>String(x.item.slot))
  for(const size of [25,50,100]){
    const seen=[]
    for(let i=0;i<Math.ceil(rows.length/size);i++){
      const page=read('',0,i,size)
      assert.equal(page.page,i)
      seen.push(...page.records)
    }
    assert.deepEqual(seen,rows)
  }
  assert.deepEqual(read('#3703',0,1000,25).records,[rows[3702]])
  assert.equal(read('#3703',1,0,25).total,0)
  assert.deepEqual(read('#3703',2,0,25).records,[rows[3702]])
  assert.equal(read('#0',0,0,25).total,0)
  assert.equal(read('',1,0,25).total,2684)
  assert.equal(read('',2,0,25).total,1342)
})
test('arrival never overrides assessment, wrong-run summaries are not consumed',()=>{
  const result={run_id:'a',slot:1,verdict:'失败',passed:false,at_ms:200}
  const entry={run_id:'a',status:'complete',snapshot:{p2_product:{slot:1,complete:true,acceptance:true}},
    outcome:{arrived:true},first_ms:0,last_ms:200,report_result:result}
  assert.equal(view.label(entry),'报告失败')
  for(const change of [{run_id:'b'},{slot:4},{at_ms:201},{at_ms:-1},{at_ms:123}]){
    assert.equal(view.label({...entry,report_result:{...result,...change}}),'')
  }
  assert.equal(view.label({...entry,condition_issue:'mismatch'}),'')
  assert.equal(view.label({...entry,status:'recording'}),'')
})
test('switch hold, pose, requested C1 and earlier applied control remain independent',()=>{
  const frame={ms:200,run_id:'a',receipt_bound:true,speed:0,receipt:{accepted:true,stopped:true,header:{stamp_ms:200}},
    command:{throttle:.072,brake:0},applied:{throttle:0,brake:1,source_ms:150},
    localization:{result:'verified_switch',source_ms:200,confirmed:{rolling:false,context:{task:'a'}}}}
  const item={run_id:'a',at_ms:200,focus_frame:frame,safety:{observed:true}}
  assert.match(view.explain(item),/应保持制动/)
  for(const change of [{speed:.5},{run_id:'b'},{receipt_bound:false},{command:{throttle:0,brake:1}}])
    assert.equal(view.explain({...item,focus_frame:{...frame,...change}}),'')
  const text=view.control(frame)
  assert.match(text,/回执 已停稳/)
  assert.match(text,/油门 0\.072 · 制动 0/)
  assert.match(text,/来源 0\.150 s · 油门 0 · 制动 1/)
  assert.match(view.failure({metrics:{wait:{verdict:'失败',unit:'s',direction:'lower',value:11.6,limit:10}}}),/11\.6 s · 冻结门限 ≤ 10 s/)
})
test('empty results, partial last pages and narrowed filters cannot leave an inaccessible page',()=>{
  const rows=Array.from({length:51},(_,i)=>({item:{slot:i+1},issue:i===50?'本行无可用实录':''}))
  const select=x=>'位置 '+x.item.slot+' · '+(x.issue||'完整')
  const last=view.pages(rows,'',0,99,25,select)
  assert.equal(last.count,3)
  assert.equal(last.page,2)
  assert.deepEqual(last.records,[rows[50]])
  const filtered=view.pages(rows,'无可用实录',2,last.page,25,select)
  assert.equal(filtered.page,0)
  assert.deepEqual(filtered.records,[rows[50]])
  assert.equal(view.pages(rows,'#3',0,2,25,select).records[0].item.slot,3)
  assert.equal(view.pages(rows,'#3',2,2,25,select).total,0)
  const empty=view.pages(rows,'#4123',0,last.page,25,select)
  assert.equal(empty.page,0)
  assert.equal(empty.count,1)
  assert.deepEqual(empty.records,[])
  assert.equal(view.pages(rows,'',1,-1,25,select).records[0].item.slot,1)
})

test('a fresh engineering review is distinct from a formal result and must match every field',()=>{
  const meta={case_id:'Q',condition_hash:'a',repeat:2,slot:2,complete:true,acceptance:false}
  const focus={...meta,at_ms:150,run_id:'id'}
  const review={...focus,verdict:'工程实录 · 缺证',passed:false}
  const run={snapshot:{p2_product:meta},run_id:'id',report_focus:focus,first_ms:0,last_ms:150,status:'complete',
    engineering:true,review_result:review}
  assert.equal(view.label(run),'工程复算 · 缺证')
  for(const bad of [{passed:true},{at_ms:0},{verdict:'符合'},{run_id:'other'},{slot:1},{case_id:'wrong'}])
    assert.equal(view.label({...run,review_result:{...review,...bad}}),'')
  assert.equal(view.label({...run,engineering:false}),'')
  assert.equal(view.label({...run,report_result:{...focus,passed:true,verdict:'符合'}}),'')
})
