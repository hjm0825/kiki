import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

const window={}
vm.runInNewContext(readFileSync(new URL('../desktop/engineering.js',import.meta.url),'utf8'),{window})
const {checkedOriginal}=window.t100Engineering

test('原生参数实收窗口拒绝错误范围、旧请求、串车和漏值',()=>{
  // Validation only. These incomplete rows contain no real launch or module proof.
  const ego='Ego_001',vehicles=[ego,'Ego_002'],scene_id=3,sceneName='原场景',revision=7
  const hash='3'.repeat(64),request_id='a'.repeat(32)
  const selected={planning:'P1.0.0',control:'C1.0.0'},versions={},roles={}
  for(const [role,version] of Object.entries(selected)){
    const identity={role,version,frozen:true}
    const values=role==='planning'?{'route_planner_node/route_planner.d_line':1.25}:{'c1_control/lookahead_base':.6}
    versions[version]={identity,values}
    roles[role]={identity,count:1,values,values_sha256:hash}
  }
  const ref={request_id,scene_id,ego,sceneName,vehicles,saved:{revision,config:{selected,versions}}}
  const input={scope:'independent-ros-parameters-v1',request_id,token:'b'.repeat(32),readback_sha256:hash,
    closed:true,dispatch:false,tad_reset:false,processes:6,roles,issues:[{target:'scene',error:'仅 T100 · Ego_001'}],
    nodes:['route_map_server','route_planner_node','move_base','local_decision_node','local_path_planner','c1_control'].sort(),
    reference:{scene_id,ego,revision,scene_name:sceneName,groups:{Ego_001:'0',Ego_002:'1'},
      config_sha256:hash,capture_sha256:hash,scene_sha256:hash,map_sha256:hash,vehicle_sha256:hash}}
  for(const edit of [v=>v.scope='reset',v=>v.request_id='d'.repeat(32),v=>v.reference.ego='Ego_002',
    v=>v.reference.revision--,v=>v.reference.scene_id++,v=>v.nodes.pop(),v=>v.processes--,
    v=>v.issues.pop(),v=>v.dispatch=true,v=>v.tad_reset=true,v=>v.closed=false]){
    const bad=structuredClone(input)
    edit(bad)
    assert.throws(()=>checkedOriginal(bad,ref),/实收请求/)
  }
  for(const edit of [v=>v.roles.planning.identity.version='P2.0.0',v=>v.roles.control.count--,
    v=>v.roles.control.values['c1_control/lookahead_base']=.5,
    v=>delete v.roles.planning.values['route_planner_node/route_planner.d_line']]){
    const bad=structuredClone(input)
    edit(bad)
    assert.throws(()=>checkedOriginal(bad,ref),/实收与本车/)
  }
})
