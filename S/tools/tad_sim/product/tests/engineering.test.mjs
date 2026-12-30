import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const window={}
vm.runInNewContext(readFileSync(new URL('../desktop/engineering.js',import.meta.url),'utf8'),{window})
const {unknown,changed,read,select}=window.t100Engineering

test('缺包保留差异并禁止无法复核的继承',()=>{
  const left={a:1,b:2},right={b:3,c:4}
  const out=unknown(left,right)
  assert.deepEqual(JSON.parse(JSON.stringify(out)),{added:['c'],removed:['a'],changed:[],compatible:[],incompatible:['b']})
  assert.deepEqual([...changed(['previous'],left,right)],['b','previous'])
})

test('不接受过时修订、错误控制值或非本车实装',async()=>{
  const scene_id=3,ego='Ego_001',speed='envelope.v1'
  const parameters={lookahead_base:.6,b:2,c:3,d:4,e:5,f:6,g:7}
  const values=Object.fromEntries(Object.entries(parameters).map(([k,v])=>['c1_control/'+k,v]))
  const saved={revision:2,config:{versions:{'P2.0.0':{values:{'p2_product/speed':speed}},'C1.0.0':{values}}}}
  const ref={scene_id,revision:2,config_sha256:'9'.repeat(64)}
  const input={name:'source',ref,settings:{...ref,ego,speed,parameters}}
  const load=data=>select({request:async()=>data,scene_id,ego,saved,ensureActive(){}})
  for(const alter of [d=>d.ref.revision++,d=>d.settings.parameters.b++,d=>delete d.settings.parameters.c,
                      d=>d.settings.ego='Ego_002',d=>d.settings.speed='unknown']){
    await load(input)
    assert.equal(read(),input)
    const bad=structuredClone(input)
    alter(bad)
    await assert.rejects(load(bad))
    assert.equal(read(),null)
  }
})
