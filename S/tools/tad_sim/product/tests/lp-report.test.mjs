import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const environment={
  window:{},
  Option:class Option{constructor(label,value=label){this.label=label;this.value=value}}
}
for(const file of ['../../desktop/p2.js','../desktop/model.js','../desktop/archive.js','../desktop/lp-report.js','../desktop/reports.js']){
  let source=readFileSync(new URL(file,import.meta.url),'utf8').replaceAll('p2_mvp','p2_product')
  vm.runInNewContext(source,environment)
}
const {window}=environment
const {show,verify,assess}=window.t100LPReport
const M=window.t100ProductModel

// Minimal DOM for testing the actual button actions without starting the simulator.
function create(parent,tag,text='',cls=''){
  const node={tag,textContent:text,dataset:{},children:[],attributes:{},className:cls,value:'',
    setAttribute(k,v){this.attributes[k]=v},
    append(...kids){this.children.push(...kids)},
    add(option){this.append(option);if(this.children.length===1)this.value=option.value},
    replaceChildren(...kids){this.children=kids},
    get childElementCount(){return this.children.length},
    classList:{add(){}},
    close(){this.open=false},
    querySelector(){return null},
  }
  parent?.append(node)
  return node
}
function all(node){return [node,...node.children.flatMap(n=>n.children?all(n):[n])]}
const find=(node,key,value)=>all(node).find(n=>n.dataset?.[key]===value)
function tools(request){
  const boxes={}
  const dialog=id=>{
    const root=create(null,'dialog')
    root.open=true
    const main=create(root,'section'),footer=create(root,'footer'),message=create(footer,'output')
    return boxes[id]={root,main,footer,message}
  }
  const button=(parent,title,onclick)=>Object.assign(create(parent,'button',title),{onclick})
  const details=(parent,title,data)=>Object.assign(create(parent,'details',title),{data})
  return {ui:{actions:[],historical:false},M,request,create,dialog,button,details,boxes}
}
function fixture(){
  const archive={'manifest.json':'c'.repeat(64),'sdk.blocks':'d'.repeat(64),'history.db':'e'.repeat(64)}
  const binding={slot:1,repeat:1,case_id:'S02-x',condition_hash:'c'.repeat(64)}
  const meta={...binding,build:'a'.repeat(64),version:'P2.0.0',controller_version:'C1.0.0',ego:'Ego_001',complete:true,acceptance:true}
  const run={run_id:'a'.repeat(32),status:'complete',first_ms:0,last_ms:100,frame_count:3,ego:meta.ego,snapshot:{p2_product:meta}}
  const metrics={clearance:{value:.25,ms:50,verdict:'通过',limit:.1,direction:'higher',unit:'m',dimension:'安全性'},
    collision:{value:0,ms:100,verdict:'通过',limit:0,direction:'lower',unit:'次',dimension:'安全性'},
    lat_acc:{value:.1,ms:0,dimension:'运动平顺性'},detour:{value:1,ms:100},switches:{value:0,ms:100}}
  const item={...binding,run_id:run.run_id,verdict:'失败',complete:true,engineering:false,
    at_ms:100,safety:{known:true,observed:false},metrics,obligations:{bypass:true,bypass_ms:0,returned_ms:100},
    evidence:{archive:structuredClone(archive),events:{}},layer:'核心'}
  const timing={p95:{value:2,ms:100},p99:{value:2,ms:100},max:{value:2,ms:100},missing:[],skipped:[],timeout:[],samples:3}
  const whole={first_ms:0,last_ms:100,frames:3,timing,observed_frames:3,lat_acc:{value:.1,ms:0},
    clearance:{value:.25,ms:50,ids:[2]},
    objects:[{id:1,value:.5,ms:0,first_ms:0,last_ms:100,samples:3},{id:2,value:.25,ms:50,first_ms:0,last_ms:100,samples:3}]}
  const event={...structuredClone(whole),returned_ms:100,switches:0,detour:1,distance:3,reference:2,changes:[]}
  const data={...binding,run_id:run.run_id,verdict:item.verdict,at_ms:100,ego:meta.ego,control:meta.controller_version,
    build:meta.build,whole,events:[event],proof:{archive,assessment:'1'.repeat(64),freeze:'2'.repeat(64),rules:'3'.repeat(64)}}
  return {item,run,data}
}
const tick=()=>new Promise(resolve=>setImmediate(resolve))

test('original verdict, candidate limit and comparable change remain independent',()=>{
  const m={value:20,limit:25,unit:'ms',verdict:'通过',direction:'lower',tolerance:.5}
  const pair=[{candidate:20,baseline:18,delta:2,unit:'ms',verdict:'退化'}]
  assert.equal(assess(m,pair).pass,'通过')
  assert.equal(assess(m,pair).change,'退化')
  assert.equal(assess({...m,limit:null},pair).pass,'待判定')
  assert.equal(assess({...m,limit:null},pair).change,'退化')
  assert.equal(assess({...m,tolerance:null},pair).change,'待判定')
  assert.equal(assess({...m,verdict:'失败'},pair).pass,'失败')
  assert.equal(assess({...m,value:null},pair).pass,'证据不足')
  for(const invalid of [[],pair.concat(pair),[{...pair[0],unit:'s'}],[{...pair[0],delta:-2}]]){
    assert.equal(assess(m,invalid).change,'证据不足')
  }
})

test('foreign runs, changed source, duplicate actors, swapped minima and cut samples fail closed',()=>{
  const {data,item,run}=fixture()
  const verifyData=d=>verify(d,item,run,M.info(run))
  assert.doesNotThrow(()=>verifyData(data))
  for(const change of [d=>d.run_id='0'.repeat(32),d=>d.slot=2,d=>d.verdict='符合',d=>d.build='b'.repeat(64),
    d=>d.ego='Ego_002',d=>d.proof.archive['history.db']='f'.repeat(64),d=>d.whole.frames=2,
    d=>d.whole.objects[1].id=1,d=>d.whole.clearance.ids=[1],d=>d.whole.clearance.ms=0,
    d=>d.events[0].first_ms=50,d=>d.events.push(d.events[0]),d=>d.whole.timing.max.ms=101,
    d=>d.whole.timing.timeout=[100],d=>d.events[0].switches=1]){
    const bad=structuredClone(data)
    change(bad)
    assert.throws(()=>verifyData(bad))
  }
})

test('whole minimum opens the actual object frame even when the verdict frame differs',async()=>{
  await checkUI(fixture())
})
async function checkUI({data,item,run}){
  const requests=[],seek=[]
  const api=tools(async url=>{requests.push(url);return data})
  const box=show(api,item,run,t=>seek.push(t),'six')
  const byKey=key=>find(box.root,'page',key)
  assert.equal(all(box.root).filter(n=>n.dataset?.metric).length,Object.keys(item.metrics).length)
  await byKey('lp').onclick()
  assert.equal(requests.length,1)
  assert.equal(requests[0],'/api/p2/lp-report?run_id='+item.run_id)
  assert.equal(all(box.main).filter(n=>n.dataset?.event).length,data.events.length)
  assert.equal(all(find(box.main,'obstacles','all')).filter(n=>n.dataset?.obstacle).length,data.whole.objects.length)
  for(let i=0;i<data.events.length;i++){
    const event=find(box.main,'event',String(i+1))
    assert.equal(Number(find(event,'eventStart',String(i+1)).dataset.at),data.events[i].first_ms)
  }
  if(data.whole.clearance){
    const {ms,ids}=data.whole.clearance
    const nearest=find(box.main,'wholeMin',String(ids[0]))
    assert.equal(nearest.dataset.at,String(ms))
    await nearest.onclick()
    assert.deepEqual(seek,[ms])
    assert.equal(api.ui.lpTarget.object_id,ids[0])
    assert.equal(api.ui.lpTarget.run_id,run.run_id)
    assert.equal(box.root.open,false)
  }
}

test('pending reply cannot overwrite another page or revive a closed dialog',async()=>{
  const {data,item,run}=fixture()
  let resolve
  const api=tools(()=>new Promise(done=>{resolve=done}))
  const box=show(api,item,run,()=>assert.fail())
  await find(box.root,'page','six').onclick()
  resolve(data)
  await tick()
  assert.equal(find(box.root,'wholeMin','2'),undefined)
  const a=find(box.root,'page','lp').onclick(),b=find(box.root,'page','lp').onclick()
  await Promise.all([a,b])
  assert.equal(all(box.root).filter(n=>n.dataset?.wholeMin).length,1)
  box.root.close()
  await find(box.root,'page','lp').onclick()
  assert.equal(find(box.root,'wholeMin','2'),undefined)
})

test('missing assessment or changed archive retains original frame without invented LP links',async()=>{
  for(const missing of [true,false]){
    const {data,item,run}=fixture()
    if(missing)delete item.obligations
    else data.proof.archive['sdk.blocks']='changed'
    const api=tools(async()=>{assert.equal(missing,false);return data})
    const box=show(api,item,run,()=>assert.fail())
    await tick()
    assert.equal(find(box.root,'wholeMin','2'),undefined)
    assert.ok(find(box.footer,'at','100'))
    assert.ok(all(box.main).some(n=>n.className==='p2-attention'))
  }
})

test('batch links filter only recording-confirmed vehicles and preserve nonplayable slots',async()=>{
  const {data,item,run}=fixture()
  const second=structuredClone(run)
  second.run_id='b'.repeat(32)
  second.ego=second.snapshot.p2_product.ego='Ego_002'
  const mismatch=structuredClone(run)
  mismatch.run_id='c'.repeat(32)
  mismatch.ego='Ego_002'
  const cases=[item,{...item,run_id:second.run_id,verdict:'符合'},{...item,run_id:mismatch.run_id},
               {...item,run_id:null,complete:false,verdict:'未执行'}]
  const api=tools(async url=>url==='/api/p2/report'?{title:'检查',runs:cases}:
      url==='/api/runs'?{runs:[run,second,mismatch]}:data)
  const menu=create(null,'nav')
  const open=[]
  window.t100ProductReports(api,{}).install({
    list:{previousElementSibling:menu},request:api.request,guard:fn=>fn(),openHistory:(...args)=>open.push(args)
  })
  await menu.children.find(x=>x.id==='product-batch').onclick()
  const box=api.boxes['product-batch-dialog']
  const filter=find(box.root,'filter','ego')
  assert.deepEqual(filter.children.map(x=>x.value),['*','','Ego_001','Ego_002'])
  for(const [value,count] of [['*',4],['',2],['Ego_002',1],['Ego_001',1]]){
    filter.value=value
    filter.onchange()
    assert.ok(box.message.textContent.startsWith(count+' / 4 条'))
    const group=all(box.root).find(n=>n.ontoggle)
    group.open=true
    group.ontoggle()
    assert.equal(all(box.main).filter(n=>n.dataset?.lpRun).length,value==='*'?2:value?1:0)
  }
  await find(box.main,'lpRun',run.run_id).onclick()
  await tick()
  const lp=api.boxes['product-run-report']
  await find(lp.root,'nearest','2').onclick()
  assert.equal(box.root.open,false)
  assert.equal(open.length,1)
  assert.deepEqual(open[0].slice(0,3),[run.run_id,50,''])
  const direct=create(null,'nav')
  window.t100ProductRunLinks(direct,item,run,t=>open.push(t))
  assert.ok(find(direct,'dimensionsRun',run.run_id))
  assert.ok(find(direct,'lpRun',run.run_id))
})

if(process.argv.includes('--review-stdin')){
  const sample=JSON.parse(readFileSync(0,'utf8'))
  test('locally supplied existing recording through both actual report pages',async()=>checkUI(sample))
}
