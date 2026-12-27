// Pure fixture. Only the formal replay branch is evaluated. No network, native app, or disk evidence.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
const source=fs.readFileSync(process.argv[2]||new URL('../../../../S/tools/tad_sim/desktop/verify.mjs',import.meta.url),'utf8')
const flags=source.match(/^const formalReview=.*$/m)[0]+'\n'+source.match(/    const sample=action==='formal-sample'.*/)[0]
const start=source.indexOf("    await set(q('#bc-type'),sample?")
const end=source.indexOf('\n    }\n  }else if(action===',start)
assert(start>0 && end>start)
const branch=source.slice(start,end)
const arg='a'.repeat(32),control='4249',slot=Number(control),key='#bc-results [data-slot="'+control+'"]'
const proof={report:'能力缺口',heading:'S08 · 位置 4249 · 诊断 #2 · 证据不足',
  reason:'两份原始控制、错误与等待日志不符',follow:'证据复查 · 保留停派原判，核实原始录制、补测关联及控制恢复。',entry:'查看原始录制'}
async function run(at,change={},action='formal-evidence'){
  const d={...proof,...change}
  const collected=[],clicks=[],selected=[],binding={}
  const evidence=action==='formal-evidence'
  const selector=key+(evidence?' >':'')+' button[data-run="'+arg+'"][data-at="'+at+'"]'
  const ui={
    '#bc-type.value':d.report,[key+' > strong.innerText']:d.heading,[key+' > p:first-of-type.innerText']:d.reason,
    [key+' > p:last-of-type.innerText']:d.follow,[key+'.innerText']:[d.heading,d.reason,d.follow,d.entry].join('\n'),
    [selector+'.innerText']:d.entry
  }
  const result={}
  const context=vm.createContext({assert,key,arg,action,control,binding,at,q:s=>s,batch:'test',types:[],
    wait:async s=>{if(s.startsWith(key))assert.equal(s,selector)},set:async(k,v)=>selected.push([k,v]),
    screenshot:async s=>collected.push(s),mouseClick:async s=>clicks.push(s),record:async e=>Object.assign(result,e),
    evaluate:async s=>{
      if(s in ui)return ui[s]
      if(s.endsWith('.scrollIntoView({block:"center"})'))return
      if(s.includes('#bc-message') || s.includes('[role=alert]'))return ''
      if(s.startsWith('({identity:'))return vm.runInContext("({identity:arg,status:'ok',layers:arg,readonly:true})",context)
      if(s.endsWith('egoMap.size'))return 1
      throw Error('Unexpected '+s)
    },geometry:async()=>({error_m:.001,sample:at})})
  await vm.runInContext('(async()=>{'+flags+'\nassert(formalReview)\n'+branch+'})()',context)
  assert.deepEqual(selected,[['#bc-type',evidence?'能力缺口':'失败用例']])
  assert.deepEqual(clicks,[selector])
  assert.deepEqual(collected,[evidence?'缺证报告-4249':'正式报告-4249',evidence?'缺证回放-4249':'正式回放-4249'])
  assert.equal(result.run,arg)
  assert.equal(result.ms,at)
  if(evidence)assert.deepEqual({...result.evidence},d)
  else assert(!result.evidence)
}
await run(0)
await run(0,{entry:'回放判定帧'})
await run(182300,{entry:'回放判定帧',heading:proof.heading+' · 182300 ms'})
await run(150,{entry:'回放判定帧',heading:'S08 · 位置 4249 · 诊断 #2 · 失败'},'formal-report')
for(const change of [{report:'失败用例'},{heading:'S08 · 位置 4249 · 原始 #1 · 不支持'},{heading:'S08 · 位置 424 · 诊断 #2 · 证据不足'},{reason:''},{reason:'缺少原因'},{follow:'P2 对照 · 禁止替换'},{entry:'回放'}])
  await assert.rejects(run(0,change),{name:'AssertionError'})
await assert.rejects(run(50),{name:'AssertionError'})
console.log('Driver branch PASS: 4 positive and 8 negative cases')
