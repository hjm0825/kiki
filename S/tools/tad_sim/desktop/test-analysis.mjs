// Reproduce the native slider's intermediate seek, followed by a cached frame.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const nodes=[]
function element(tag){
  const node={tag,children:[],isConnected:true,clientWidth:300,dataset:{},
    append(...xs){this.children.push(...xs)},
    replaceChildren(){this.children=[]},
    querySelector(){return nodes.findLast(x=>'events' in x.dataset)},
    setAttribute(){},getContext(){return new Proxy({}, {get:()=>()=>({width:8})})}}
  nodes.push(node)
  return node
}
const window={t100Native:{desktop:{history:true}},t100Navigation:{reviewing:()=>false},
  t100Intervention:{close(){}},addEventListener(){}}
const pending=[]
const fetch=url=>new Promise(resolve=>pending.push({url,resolve}))
runInNewContext(readFileSync(new URL('analysis.js',import.meta.url),'utf8'),
  {window,document:{body:element('body'),createElement:element},performance,fetch})
const frame=t=>window.t100Analysis.frame({sample_ms:t,frame:{sdk_ms:t,sim_ms:t}},
  {run_id:'C',last_ms:98900,step_ms:50},'')
async function finish(...times){
  pending.shift().resolve({ok:true,json:async()=>({event_gaps:[],step:50,
    rows:times.map(t=>({t,values:{},states:[],marks:[{name:String(t)}],gaps:{}}))})})
  await new Promise(resolve=>setImmediate(resolve))
}
frame(30550)
nodes.find(n=>n.textContent==='运行分析').onclick()
await finish(30550,31200)
const hint=nodes[nodes.findIndex(n=>n.tag==='canvas')+1]
frame(0)
assert.match(pending[0].url,/start=0&/)
frame(31200)
assert.match(hint.textContent,/^31\.20 s/)
await finish(0,50)
assert.match(hint.textContent,/^31\.20 s/)
assert.match(nodes.findLast(x=>'events' in x.dataset).textContent,/31200/)
frame(98900)
await finish(98850,98900)
assert.match(hint.textContent,/^98\.90 s/)
