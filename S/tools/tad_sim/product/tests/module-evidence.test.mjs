import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const window={}
vm.runInNewContext(readFileSync(new URL('../desktop/module-evidence.js',import.meta.url),'utf8'),{window})
const {sameScene,verifyCandidate,verifyLoaded}=window.t100ModuleEvidence
const control='C1.0.0',planning='P1.0.0'
const identity={version:control,role:'control',registration:'C1_Control',build_sha256:'b'.repeat(64),parameter_sha256:'a'.repeat(64)}
const saved={revision:3,config:{selected:{planning,control},versions:{[control]:{identity,values:{a:.6}},[planning]:{values:{x:1}}}}}

test('只接受保存版本对应的完整身份',()=>{
  verifyCandidate(saved,'control',control,{identity})
  for(const field of Object.keys(identity)){
    assert.throws(()=>verifyCandidate(saved,'control',control,{identity:{...identity,[field]:''}}))
  }
  assert.throws(()=>verifyCandidate(saved,'planning',control,{identity}))
})
test('原包复查不覆盖本车参数或另一角色',()=>{
  sameScene(saved,structuredClone(saved))
  for(const role of [control,planning]){
    const other=structuredClone(saved)
    other.config.versions[role].values.a=2
    assert.throws(()=>sameScene(saved,other))
  }
  assert.throws(()=>sameScene(saved,{...saved,revision:4}))
})
test('保存的主车配置、另一实录或未结束的运行都不能证明实际载入',()=>{
  assert.throws(()=>verifyLoaded(saved,{},{run_id:'1'},{}))
  assert.throws(()=>verifyLoaded({run_id:'1'},{run_id:'1'},{run_id:'2'},{}))
  assert.throws(()=>verifyLoaded({run_id:'1'},{run_id:'1'},{run_id:'1',status:'recording'},{}))
})

function editor(){
  const controls={},imports=[],attributes=new Set()
  const field=(tag,textContent='')=>({tag,textContent,children:[],dataset:{},
    append(...args){this.children.push(...args)},replaceChildren(){this.children=[]},
    get childElementCount(){return this.children.length}})
  const button=(label,onclick,id)=>controls[id||label]={label,onclick,dataset:{}}
  const box={dialog:{open:true,dataset:{},hasAttribute:k=>attributes.has(k),
    setAttribute:k=>attributes.add(k),removeAttribute:k=>attributes.delete(k)},
    actions:{querySelector:()=>({})},body:field('section'),status:{}}
  const state={candidate:{identity,sha256:'c'.repeat(64)},scene:structuredClone(saved),refresh:0}
  const request=async(path,body)=>{
    if(path==='/api/modules/scan')return {packages:[
      {kind:'planning',name:'P1_Planning',file:'p.tadmod',token:'p'},
      {kind:'control',name:'C1_Control',file:'c.tadmod',token:'c'}]}
    if(path==='/api/p2/module-candidate?token=c')return state.candidate
    assert.equal(path,'/api/modules/import')
    assert.equal(body.token,'c')
    imports.push(body.token)
  }
  window.t100ModuleEvidence.recover({role:'control',label:'控制',version:control,ego:'Ego_002',sceneId:41,
    sceneName:'隔离场景',request,saved,sceneConfig:async({scene_id,ego})=>{
      assert.equal(ego,'Ego_002');assert.equal(scene_id,41)
      return {...state.scene,blockers:imports.length?{}:{control:'缺包'}}
    },check:()=>{},refresh:async current=>{sameScene(saved,current);state.refresh++},popup:()=>box,field,button})
  return {box,state,controls,imports,scan:()=>controls['product-recovery-scan'].onclick(),
    install:()=>controls['导入原包 · c.tadmod'].onclick()}
}
test('扫描不会自动导入，确认后重新读取同车并保留原参数',async()=>{
  const view=editor()
  await view.scan()
  assert.equal(view.imports.length,0)
  assert.equal(view.controls['导入原包 · p.tadmod'],undefined)
  await view.install()
  assert.deepEqual(view.imports,['c'])
  assert.equal(view.state.refresh,1)
  assert.equal(view.box.dialog.dataset.restored,'true')
  assert.deepEqual(view.state.scene,saved)
})
test('扫描后替换包、改写原车或取消时不提交导入',async()=>{
  for(const change of [v=>v.state.candidate={identity,sha256:'9'.repeat(64)},
      v=>v.state.scene.revision++,v=>v.box.dialog.open=false]){
    const view=editor()
    await view.scan()
    change(view)
    await view.install()
    assert.equal(view.imports.length,0)
    assert.equal(view.state.refresh,0)
    assert.equal(view.box.dialog.dataset.restored,undefined)
  }
})
test('同名异构建不提供导入入口，重新核对不清除缺包',async()=>{
  const view=editor()
  view.state.candidate={identity:{...identity,build_sha256:'d'.repeat(64)}}
  await view.scan()
  assert.equal(view.controls['导入原包 · c.tadmod'],undefined)
  await view.controls['product-recovery-check'].onclick()
  assert.equal(view.box.dialog.dataset.restored,'false')
  assert.equal(view.imports.length,0)
})
