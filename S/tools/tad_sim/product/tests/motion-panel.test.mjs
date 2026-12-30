import {test} from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import {readFileSync} from 'node:fs'
const env={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/motion-panel.js',import.meta.url),'utf8'),env)
const M=env.window.t100ProductMotion
const fields={applied_age:['时差'],brake:['制动'],speed:['实速']}
const page=()=>({run_id:'run',step:50,rows:Array.from({length:7},(_,i)=>{
  const t=700+i*50,bound=i===0||i>=5
  return {t,marks:[],states:[null,'visible','nav','gp','ld','lp','control'],
    values:{brake:1,speed:0,...(bound?{applied_age:50}:{})},
    motion:bound?{present:true,state:'bound',source_ms:t-50}:{present:true,state:'unbound'}}
})})
const checked=p=>M.checked(p,'run',700,1000,50)
test('source interval bounded by real samples, brake unaffected, empty event lane uncounted',()=>{
  const rows=checked(page())
  const segments=M.gaps(rows,50,['事件','感知'],['brake','applied_age'],fields)
  assert.equal(segments.length,1)
  const g=segments[0]
  assert.equal(g.first,750);assert.equal(g.last,900)
  assert.equal(g.before,700);assert.equal(g.after,950);assert.equal(g.count,4)
  assert.match(M.hint(rows[2],String),/施加来源时刻缺测/)
  assert.match(M.hint(rows[0],String),/650/)
})
test('whole frame loss breaks the two channel intervals without synthesising neighbours',()=>{
  const p=page()
  p.rows[2]={t:800,marks:[],states:Array(7).fill(null),values:{},motion:{present:false,state:'frame'}}
  const groups=M.gaps(checked(p),50,['事件','感知'],['applied_age','brake'],fields)
  assert.equal(groups.length,3)
  assert.equal(groups[1].key,'frame');assert.equal(groups[1].inside,false)
  assert.equal(groups[0].after,null);assert.equal(groups[2].before,null)
  assert.equal(groups[1].before,750);assert.equal(groups[1].after,850)
})
test('foreign, duplicate, truncated, shifted, forged and source-less ages all fail closed',()=>{
  for(const change of [p=>p.run_id='wrong',p=>p.rows.splice(3,1),p=>p.rows[2].t=750,
    p=>p.rows[0].motion.source_ms=700,p=>p.rows[2].values.applied_age=100,
    p=>p.rows[2].motion.present=false,p=>p.rows[4].motion.source_ms=850,p=>p.rows[6].t=1050]){
    const p=page();change(p);assert.throws(()=>checked(p))
  }
})
test('filtering and solo mode do not count hidden channels',()=>{
  const rows=checked(page());rows[3].states[1]=null
  assert.equal(M.gaps(rows,50,['事件',null],['brake'],fields).length,0)
  const [gap]=M.gaps(rows,50,['事件','感知'],['speed'],fields)
  assert.equal(gap.key,'lane-1')
  assert.equal(gap.first,850);assert.equal(gap.last,850)
})
test('neutral bar marks only missing samples',()=>{
  const cols=[]
  M.strip({save(){},restore(){},fillRect(x){cols.push(x)}},checked(page()),i=>i,'applied_age',117)
  assert.deepEqual(cols,[1,2,3,4])
})

test('a seven-lane link checks the destination, not just the current row',async()=>{
  const p=page()
  p.rows[2]={t:800,marks:[],states:Array(7).fill(null),values:{},motion:{present:false,state:'frame'}}
  const rows=checked(p), calls=[], seeks=[], errors=[]
  const jump=t=>M.followLane(rows,'run',t,50,at=>calls.push(at),()=>true,
    at=>seeks.push(at),msg=>errors.push(msg))
  assert.equal(M.laneTarget(rows,800,50),false)
  assert.equal(M.laneTarget(rows,750,50),true)
  assert.equal(M.laneTarget(rows,600,50),null)
  for(const t of [800,775,-50,1050,750])await jump(t)
  assert.deepEqual(calls,[])
  assert.deepEqual(seeks,[750])
  assert.equal(errors.length,4)
})

test('a cross-window source must have its own frame and the same run, time and live selection',async()=>{
  const rows=checked(page()), calls=[], seeks=[], errors=[]
  const earlier=()=>({run_id:'run',step:50,rows:[{t:0,marks:[],states:Array(7).fill(null),
    values:{},motion:{present:true,state:'initial'}}]})
  const jump=(page,current=true)=>M.followLane(rows,'run',0,50,async at=>{
    calls.push(at);return page
  },()=>current,at=>seeks.push(at),msg=>errors.push(msg))
  let p=earlier();p.rows[0].motion={present:false,state:'frame'};await jump(p)
  p=earlier();p.run_id='other';await jump(p)
  p=earlier();p.rows[0].t=50;await jump(p)
  await jump(earlier(),false)
  assert.equal(errors.length,3)
  assert.deepEqual(seeks,[])
  await jump(earlier())
  assert.deepEqual(seeks,[0])
  assert.deepEqual(calls,[0,0,0,0,0])
})
