import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const window={}
vm.runInNewContext(readFileSync(new URL('../desktop/ego-editor.js',import.meta.url),'utf8'),{window})
const resolve=window.t100EditorEgos
function pair(){
  const objects=[{type:'planner',name:'T100',id:12,routeId:'7'},
    {type:'planner',name:'T100',id:3,routeId:0},{type:'car',id:3}]
  const egolist=[{name:'T100',group:'Ego_003',routeID:'0'},
    {name:'T100',group:'Ego_012',routeID:'7'}]
  const scenario={currentScenario:{id:41},objects}
  const parser={sceneID:'41',sceneData:{sim:{planner:{egolist}}}}
  return {objects,egolist,scenario,parser,read:()=>Array.from(resolve(scenario,parser))}
}
test('从原始 group 校验主车，允许列表顺序不同和非连续编号',()=>{
  const p=pair()
  assert.deepEqual(p.read(),['Ego_012','Ego_003'])
  p.objects.reverse()
  assert.deepEqual(p.read(),['Ego_003','Ego_012'])
  p.objects.pop()
  p.egolist.pop()
  assert.deepEqual(p.read(),['Ego_003'])
})
test('忽略非主车对象，拒绝缺少主车或原生来源的编辑',()=>{
  for(const alter of [p=>p.objects.splice(0,2),p=>p.egolist.length=0,
       p=>delete p.parser.sceneData,p=>delete p.scenario.currentScenario,
       p=>p.parser.sceneID=42,p=>p.parser.sceneID=[41],p=>p.egolist.pop(),p=>p.objects.shift()]){
    const p=pair()
    alter(p)
    assert.throws(p.read,/主车/)
  }
})
test('不从 id 推断 group，不接受另一车型、错路、重复或冲突编号',()=>{
  for(const alter of [p=>delete p.egolist[0].group,p=>p.egolist[0].group='prefix_Ego_003',
      p=>p.egolist[0].group='Ego_012',p=>p.egolist[0].group='Ego_001',
      p=>p.egolist[0].name='Sedan',p=>p.objects[1].name='Sedan',
      p=>p.objects[0].group='Ego_003',p=>p.egolist[0].routeID='9',
      p=>delete p.objects[1].routeId,p=>p.objects[1].routeId=[0],p=>p.objects[1].id=12,
      p=>p.objects[1].id='3',p=>delete p.objects[1].id]){
    const p=pair()
    alter(p)
    assert.throws(p.read,/主车/)
  }
})
