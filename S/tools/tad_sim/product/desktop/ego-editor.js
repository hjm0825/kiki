'use strict'

// The pinned renderer drops group from plannerFormData(). Only the native
// scene parser has the original group. Never construct one from a row index.
window.t100EditorEgos = (scenario,parser) => {
  const fail=()=>{throw Error('当前场景与主车编号、车型或路线不一致。刚另存时请从场景库重新打开副本，再打开主车配置。')}
  const scalar=value=>typeof value==='string'&&value.trim()!==''||Number.isSafeInteger(value)
  const matches=(a,b)=>scalar(a)&&scalar(b)&&String(a)===String(b)
  const id=scenario?.currentScenario?.id
  const source=parser?.sceneData?.sim?.planner?.egolist
  const actors=Array.isArray(scenario?.objects)&&scenario.objects.filter(item=>item?.type==='planner')
  if(!matches(id,parser?.sceneID)||!/^[1-9][0-9]*$/.test(String(id))||
      !Array.isArray(source)||!actors.length||source.length!==actors.length)fail()
  const groups=new Map()
  for(const item of source){
    if(item?.name!=='T100'||typeof item.group!=='string'||!/^Ego_[0-9]{3}$/.test(item.group)||
       !scalar(item.routeID))fail()
    const key=Number(item.group.slice(4))
    if(groups.has(key))fail()
    groups.set(key,item)
  }
  const ids=new Set()
  return actors.map(actor=>{
    const item=groups.get(actor.id)
    if(!item||ids.has(actor.id)||item.name!==actor.name||!matches(item.routeID,actor.routeId)||
        (actor.group!=null&&actor.group!==item.group))fail()
    ids.add(actor.id)
    return item.group
  })
}
