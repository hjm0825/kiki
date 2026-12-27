// 将真实报告入口接到内存 DOM 和请求替身，不创建原生桌面或网络连接。
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

let dialog
const paragraphs=[],buttons=[],headings=[]
class Element {
  constructor(tag){this.tag=tag;this.controls=new Map();this.dataset={};this.style={};this.value=''}
  append(...children){
    for(const node of children){
      if(node?.tag==='strong')headings.push(node.textContent)
      if(node?.tag==='p')paragraphs.push(node.textContent)
      if(node?.tag==='button'&&node.dataset.run)buttons.push(node.dataset.run)
    }
  }
  querySelector(selector){
    if(selector.startsWith(':scope'))return null
    if(!this.controls.has(selector))this.controls.set(selector,new Element())
    return this.controls.get(selector)
  }
  replaceChildren(...children){this.value=children[0]?.value??''}
  closest(){return this}
  click(){this.pending=this.onclick({currentTarget:this})}
  showModal(){}
  close(){this.onclose()}
  remove(){dialog=null}
}
const window={}
const document={createElement:tag=>new Element(tag),body:{append(element){dialog=element}}}
runInNewContext(readFileSync(new URL('../../../../S/tools/tad_sim/desktop/batches.js',import.meta.url),'utf8'),{
  window,document,Option:class {constructor(label,value){this.value=value}},
  setInterval:()=>1,clearInterval:()=>{}
})

let review='a'.repeat(64),batch='first',readonly=true,wrongReply=false
const calls=[]
const waiting=Array.from({length:81},(_,i)=>i+1)
const positions={实跑:[],已绑定待跑:[],专项重开待绑定:[],待原生预检:[],待接入:waiting}
const representative={version:'fixture',selected:{},needs_review:[],deferred:0,pending_first:[],
  pending_later:waiting,access:{positions,reasons:{}}}
async function request(path,body){
  assert.equal(path,'/api/v2/batches')
  calls.push(body.action)
  if(body.action==='list')return {readonly,review,batches:[{batch,name:'test',stage:'formal'}],
    free:0,configs:[],scenes:[],versions:[]}
  assert.equal(body.batch,batch)
  if(body.action==='progress')return {free:0}
  assert.equal(body.action,'report')
  if(wrongReply)return {unchanged:'other'}
  if(body.if_review){
    assert.equal(body.if_review,review)
    return {unchanged:review}
  }
  const coverage={original:{},diagnostic:{},retest:{},trigger_modes:{}}
  return {基线总览:{sides:[],modes:{},coverage,representative},九类专项:{},失败用例:[],
    能力缺口:[],稳定性:[],基线版本:{}}
}

async function open(expected,api=request){
  calls.length=paragraphs.length=0
  await window.t100Batches(api)
  const load=dialog.querySelector('#bc-load')
  if(!readonly){
    dialog.querySelector('#bc-batch').value=batch
    load.click()
  }
  await load.pending
  const message=dialog.querySelector('#bc-message').textContent
  if(wrongReply)assert.match(message,/点验凭证/)
  else {
    assert.equal(message,'')
    assert.deepEqual(calls,['list','report','progress'])
  }
  assert.equal(dialog.dataset.reused,expected)
  dialog.querySelector('#bc-close').click()
  assert.equal(dialog,null)
}

await open('false')
await open('true')
assert(paragraphs.some(line=>line.includes('实际待跑 0　待接入 81')))
assert(!paragraphs.some(line=>line.includes('后续段待跑')))
await open('false',(...args)=>request(...args))
wrongReply=true
await open(undefined)
wrongReply=false
batch='second'
await open('false')
positions.已绑定待跑=[100,101]
positions.专项重开待绑定=[102]
positions.待原生预检=[103,104,105]
review='b'.repeat(64)
await open('false')
assert(paragraphs.some(line=>line.includes('实际待跑 6　待接入 81')))
delete representative.access
review=undefined
await open(undefined)
await open(undefined)
assert(paragraphs.some(line=>line.includes('首段待跑 0　后续段待跑 81')))
readonly=false
review='c'.repeat(64)
await open(undefined)
await open(undefined)

// 失败、稳定性及版本入口逐一核对原始与补测中断。保留其他位置的完整回放。
readonly=true
review='d'.repeat(64)
const id='a'.repeat(32),next='b'.repeat(32)
const item={slot:3943,kind:'original',token:id,frames:1032,first_ms:0,last_ms:51550,missing_ms:51600}
const row={slot:3943,rep:1,kind:'original',data:{category:'S09'},
  result:{run_id:id,reason:'中断',algorithm:'执行中断',platform:'执行中断',audit:'missing'}}
const regular={...row,slot:3944,rep:2,result:{run_id:next,platform:'通过',algorithm:'失败',metrics:{jerk:{ms:0}}}}
const finalId='e'.repeat(32)
const second={slot:3945,kind:'original',token:finalId,frames:724,first_ms:0,last_ms:36150,missing_ms:36200}
const last={...row,slot:3945,rep:3,result:{...row.result,run_id:finalId}}
const retryId='f'.repeat(32)
const third={slot:4276,kind:'retest',token:retryId,frames:763,first_ms:0,last_ms:38100,missing_ms:38150}
const retry={...row,slot:4276,rep:2,kind:'retest',retest_of:3945,result:{...row.result,run_id:retryId}}
const api=async(path,body)=>{
  const res=await request(path,body)
  if(body.action==='report'){
    res.基线版本={recordings:{[next]:{slot:3944,kind:'original',rep:2}},interruptions:{[id]:item,[finalId]:second,[retryId]:third},
      options:{versions:[{planning:'P1.0.0'}]},frozen:{simulation:{simulator:'test'}},conditions:{},attempts:[]}
    res.失败用例=[row,regular,last,retry]
    res.稳定性=[{condition:{name:'重启'},slots:[row,regular,last,retry],tags:['不一致'],
      metric_differences:{jerk:['执行中断，未判定','失败','执行中断，未判定']}}]
  }
  return res
}
await window.t100Batches(api)
await dialog.querySelector('#bc-load').pending
const select=dialog.querySelector('#bc-type')
for(const name of ['失败用例','稳定性','基线版本']){
  headings.length=buttons.length=paragraphs.length=0
  select.value=name
  select.onchange()
  assert(paragraphs.includes('锁定中断前缀 · 1032 帧 · 0–51550 ms · 缺失 51600 ms 末帧 · 无完整回放'))
  assert(paragraphs.includes('锁定中断前缀 · 724 帧 · 0–36150 ms · 缺失 36200 ms 末帧 · 无完整回放'))
  assert(paragraphs.includes('锁定中断前缀 · 763 帧 · 0–38100 ms · 缺失 38150 ms 末帧 · 无完整回放'))
  assert(headings.some(text=>text.includes('位置 4276 · 补测 #2 · 来源位置 3945')))
  assert(!headings.some(text=>text.includes('位置 4276 · 原始')))
  assert(buttons.includes(next)&&!buttons.includes(id)&&!buttons.includes(finalId)&&!buttons.includes(retryId))
}
dialog.querySelector('#bc-close').click()
