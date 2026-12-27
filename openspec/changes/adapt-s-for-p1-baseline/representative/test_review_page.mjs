// 离线索引的交互逻辑测试。只模拟本页用到的 DOM，不代替真实浏览器或原生桌面点验。
import assert from 'node:assert/strict'
import {readFileSync,statSync} from 'node:fs'
import vm from 'node:vm'

const portable=process.argv.includes('--portable')
assert(!(portable&&process.argv.includes('--delivery')),'实机原件审计与 Git 副本核验应分别执行')
const base=new URL(portable?'portable/review.html':'review.html',import.meta.url)
const html=readFileSync(base,'utf8')
const source=html.match(/<script>\s*([\s\S]+?)<\/script>/)[1]
const data=html.match(/id="data">([\s\S]+?)<\/script>/)[1]
const records=JSON.parse(data)
class Node {
  constructor(name) {
    this.name=name
    this.value=''
    this.dataset={}
    this.textContent=''
  }
  set textContent(value){this.content=String(value);this.children=[]}
  get textContent(){return this.content+this.children.map(v=>v.textContent).join('')}
  append(v){this.children.push(v)}
  addEventListener(type,fn){this[type]=fn}
  setAttribute(name,value){this[name]=String(value)}
  querySelector(q){
    assert.equal(q,'[aria-current=true]')
    return this.children.find(v=>v['aria-current']==='true')
  }
  getBoundingClientRect(){return {bottom:100}}
  focus(){}
  scrollIntoView(){}
  locate(type){return [...(this.name===type?[this]:[]),...this.children.flatMap(v=>v.locate(type))]}
}
const nodes=new Map([...html.matchAll(/\sid="([\w-]+)"/g)].map(m=>[m[1],new Node(m[1])]))
const $=id=>{assert(nodes.has(id),id);return nodes.get(id)}
$('data').textContent=data
const location={hash:'#slot=654'}
const page=vm.createContext({
  document:{getElementById:$,createElement:name=>new Node(name),querySelector:k=>new Node(k)},
  innerWidth:1080,location,window:new Node('window'),URLSearchParams,
  history:{replaceState:(a,b,hash)=>location.hash=hash}
})
vm.runInContext(source,page)
const paths=new Set()
function verifyLinks(node){
  for(const a of node.locate('a')){
    assert(!a.href.startsWith('/') && !a.href.includes('://'),a.href)
    if(!paths.has(a.href))assert(statSync(new URL(a.href,base)).isFile(),a.href)
    paths.add(a.href)
  }
}
if(records.rows.find(r=>r.slot===654)?.lease_review){
  assert.match($('detail').textContent,/69100–69200 ms 拒控/)
  assert.match($('detail').textContent,/69100–69300 ms/)
  const choice=$('detail').locate('button').find(b=>b.textContent==='#4111')
  assert(choice)
  choice.onclick()
  assert.equal(location.hash,'#slot=4111')
}
const draw=vm.runInContext('i=>selectRow(rows[i])',page)
for(const [i,r] of records.rows.entries()){
  draw(i)
  assert.equal(location.hash,'#slot='+r.slot)
  const text=$('detail').textContent
  assert(text.startsWith('#'+r.slot+'　'))
  if(r.token)assert(text.includes(r.token)&&text.includes('回放时刻'))
  else if(r.interruption)assert(text.includes(r.interruption.token)&&text.includes('无完整回放')&&!text.includes('回放时刻'))
  else assert(text.includes('该位置无实录'))
  if(r.status==='延期'){
    assert(r.related?.length && text.includes('补测优先级 '+r.priority))
    const buttons=$('detail').locate('button')
    for(const first of r.related)assert(buttons.some(b=>b.textContent==='#'+first))
  }
  if(portable){
    for(const [label,url] of Object.entries(r.links||{}))verifyEvidence($('detail'),r,label,url)
    for(const a of $('detail').locate('a'))assert(!a.href.includes('/runs/'),a.href)
  }
  verifyLinks($('detail'))
}
draw(records.rows.findIndex(r=>r.slot===106))
const related=$('detail').locate('button').find(b=>b.textContent==='#103')
assert(related)
related.onclick()
assert.equal(location.hash,'#slot=103')
verifyLinks($('reports'))
$('clear').onclick()
assert($('prev').disabled)
$('next').onclick()
assert.equal(location.hash,'#slot=37')
$('prev').onclick()
assert.equal(location.hash,'#slot=1')
$('scope').value='selected'
$('scope').change()
assert($('count').textContent.endsWith('/ 311'))
$('clear').onclick()
$('search').value='不存在的条件'
$('search').input()
assert($('detail').textContent.includes('没有匹配的记录'))
$('search').value='#259'
$('search').input()
assert.equal(location.hash,'#slot=259')
function navigate(hash){
  location.hash=hash
  page.window.hashchange()
}
const absent=Math.max(...records.rows.map(r=>r.slot))+1
for(const hash of ['#slot='+absent,'#slot=','#slot=0','#slot=2e2','#slot=abc','#slot=1&slot=2']){
  navigate(hash)
  assert.equal(location.hash,hash)
  assert($('detail').textContent.startsWith('未找到链接中的位置'))
  assert.equal($('detail').locate('a').length,0)
  assert.equal($('list').children.length,0)
  assert($('prev').disabled&&$('next').disabled)
}
$('clear').onclick()
assert.equal(location.hash,'#slot=1')
navigate('')
assert.equal(location.hash,'#slot=259')
assert($('detail').textContent.startsWith('#259　'))
$('search').value='#1'
$('search').input()
navigate('#slot=654')
assert.equal($('search').value,'')
assert($('detail').textContent.startsWith('#654　'))
assert.equal(Number($('list').querySelector('[aria-current=true]').dataset.slot),654)
console.log(records.snapshot,records.rows.length,'条记录',paths.size,'个文件链接，筛选与导航通过')

function verifyEvidence(card,row,label,url){
  if(portable){
    const target=card.locate('a').find(a=>a.textContent===label)
    if(target){
      assert.equal(new URL(target.href,base).href,new URL(url,import.meta.url).href)
    }else{
      assert(card.locate('span').some(s=>s.textContent===label+'（采集机）'&&s.title===url),row.slot+' '+label)
    }
  }else{
    assert(card.locate('a').some(a=>a.textContent===label&&a.href===url),row.slot+' '+label)
  }
}

function checkTarget(row,rows){
  navigate('#slot='+row.slot)
  assert.equal(Number($('list').querySelector('[aria-current=true]').dataset.slot),row.slot)
  const card=$('detail')
  assert(card.textContent.startsWith('#'+row.slot+'　'))
  assert(card.locate('span').some(s=>s.textContent===row.status),row.slot+' 原判错位')
  if(row.interruption){
    assert(card.textContent.includes(row.origin+' / '+row.interruption.token)&&!card.textContent.includes('回放时刻'))
    const expected=({3943:4268,3945:4276,4276:4277})[row.slot]
    const retries=[...rows.values()].filter(r=>r.parent===row.slot)
    assert.deepEqual(retries.map(r=>r.slot),[expected],row.slot+' 无唯一且正确的关联补测')
    const [retry]=retries
    if(row.slot===4276)assert.deepEqual([row.kind,row.rep,row.parent],['补测',2,3945])
    assert(retry.parent===row.slot&&card.textContent.includes('位置 '+retry.slot+' 为同一条件的独立补测'))
    for(const [label,url] of Object.entries(row.links))
      verifyEvidence(card,row,label,url)
  }
  if(row.token){
    assert(card.textContent.includes(row.origin+' / '+row.token))
    for(const [label,url] of Object.entries(row.links))
      verifyEvidence(card,row,label,url)
    const frames=card.locate('tbody').at(-1).locate('tr')
    assert.deepEqual(frames.map(tr=>[Number(tr.children[0].textContent),tr.children.at(-1).title]),
                     row.frames.map(([ms,names])=>[ms,names.join(' · ')]),row.slot+' 关键帧标签错位')
  }
  if(row.parent){
    const parent=rows.get(row.parent)
    const label=(parent.kind==='原始'?'':parent.kind)+'#'+parent.slot
    assert(card.textContent.includes('补测来源 #'+parent.slot+'，'))
    const button=card.locate('button').find(b=>b.textContent===label)
    assert(button&&!button.disabled,row.slot+' 缺补测来源按钮')
    button.onclick()
    assert.equal(location.hash,'#slot='+parent.slot)
    assert(card.textContent.includes(parent.origin+' / '+(parent.token||parent.interruption.token)))
  }
}

// 提前用实际索引点通三条中断边。最终交付还要对照六份报告、原件和桌面回执再核对全部入口。
const indexedRows=new Map(records.rows.map(r=>[r.slot,r]))
if(indexedRows.get(4277)?.token){
  const originals=records.rows.filter(r=>r.kind==='原始'&&(r.token||r.interruption))
  assert.equal(originals.length,records.counts.original.executed)
  assert.deepEqual(originals.filter(r=>r.interruption).map(r=>r.slot),[3943,3945])
  assert($('breakdown').children.some(el=>el.textContent==='执行中断 2'))
  for(const n of [3943,3945,4276]){
    const row=indexedRows.get(n)
    assert(row.interruption&&!row.token)
    checkTarget(row,indexedRows)
  }
  for(const [n,parent,rep] of [[4268,3943,1],[4277,4276,3]]){
    const row=indexedRows.get(n)
    assert(row.token&&!row.interruption)
    assert.deepEqual([row.kind,row.parent,row.rep],['补测',parent,rep])
    checkTarget(row,indexedRows)
  }
  console.log('三份中断、对应后继和反向来源导航通过')
}

if(process.argv.includes('--delivery')){
  const {deliveryLinks}=await import('./delivery_links.mjs')
  const read=name=>readFileSync(new URL(name,import.meta.url),'utf8')
  const json=name=>JSON.parse(read(name))
  const pages=Object.fromEntries(['acceptance.md','failure-review.md','review-guide.md'].map(name=>[name,read(name)]))
  const result=deliveryLinks(records,{
    proof:json('desktop-review.json'),desktop:read('desktop.html'),pages,
    verification:json(records.reports['复算凭证']),checkpoint:json(records.reports['关闭断点'])
  },checkTarget)
  console.log('交付页与原始位置、报告入口和补测关系一致',result)
}
