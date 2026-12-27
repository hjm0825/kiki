// 仅核对已经生成的本地页面。真实点验、截图复核和原始档案验源由对应程序完成。
import assert from 'node:assert/strict'

const kinds={original:'原始',diagnostic:'诊断',retest:'补测'}
const failed=new Set(['失败','场景无效','执行中断'])
const labels=['证据不足','不支持','未触发','待接入','延期','失败']
const slotHash=/^review\.html#slot=([1-9]\d*)$/
const events=(row,label)=>row.frames.filter(f=>f[1].includes(label)).map(f=>f[0])
const hrefs=html=>[...html.matchAll(/<a href="([^"]+)"/g)].map(m=>m[1])

export function deliveryLinks(data, {verification:v,checkpoint:ck,proof,desktop,pages}, visit=()=>{}) {
  const rows=new Map(data.rows.map(r=>[r.slot,r]))
  assert.equal(rows.size,data.rows.length)
  assert.equal(proof.snapshot,data.snapshot)
  assert.equal(proof.signed_off,false)
  assert.equal(proof.ledger,v.ledger)
  assert.deepEqual(proof.report_files,v.files)
  for(const item of [v,ck,proof]){
    assert.equal(item.source,data.source)
    assert.equal(item.batch,data.batch)
  }
  const byToken=new Set(), children=new Map(), targets=new Set()
  for(const r of rows.values()){
    const n=r.slot
    if(r.kind==='补测'){
      const p=rows.get(r.parent)
      assert(p&&p.slot<n&&p.cid===r.cid&&(p.token||p.interruption?.token)&&(p.token||p.interruption?.token)!==r.token&&!children.has(p.slot),n+' 补测关系')
      children.set(p.slot,n)
    }else assert.equal(r.parent,undefined,n+' 非补测位置出现来源')
    if(r.interruption){
      assert.deepEqual(v.interruptions.find(item=>item.slot===n),r.interruption)
      assert.deepEqual(ck.interruptions,v.interruptions)
      assert([3943,3945,4276].includes(n)&&r.status==='执行中断'&&!r.token&&!r.frames&&!v.records[r.interruption.token])
      assert.deepEqual([r.interruption.frames,r.interruption.last_ms,r.interruption.missing_ms],
                       n===3943?[1032,51550,51600]:n===3945?[724,36150,36200]:[763,38100,38150])
      assert(r.links['原始清单'].endsWith('/'+r.interruption.token+'/manifest.json'))
      assert(r.links['中断凭证'].endsWith('/interruption-'+n+'.json')&&!r.links['回放时刻'])
      targets.add(n)
    }
    if(!r.token)continue
    assert(!byToken.has(r.token),n+' 运行号重复')
    byToken.add(r.token)
    const rec=v.records[r.token]
    assert(rec&&rec.position===n&&rec.source===r.origin,n+' 运行号或来源错位')
    const base='/S/runs/'+r.origin+'/S/runs/tad-sim/runs/'+r.token+'/'
    for(const [key,name] of [['原始清单','manifest.json'],['参数回读','module-readback.json']])
      assert(r.links[key].endsWith(base+name),n+' '+key)
    assert(r.links['位置凭证'].endsWith('/position-'+n+'.json'),n+' 位置凭证')
    assert(r.links['回放时刻'].endsWith('/S/runs/'+data.source+'/verified/replay-'+n+'.json'),n+' 回放时刻')
    assert.deepEqual(events(r,'start'),[0])
    assert.deepEqual(events(r,'last'),[(r.count-1)*50])
    if(r.status==='未触发')assert.equal(r.triggered,false,n+' 未触发')
    if(r.kind!=='原始'||data.conditions[r.cid].category==='S09'||r.status==='未触发')targets.add(n)
  }
  assert.deepEqual([...rows.values()].filter(r=>r.interruption).map(r=>r.interruption),v.interruptions||[])
  for(const item of v.interruptions||[]) {
    const retry=({3943:4268,3945:4276,4276:4277})[item.slot]
    assert.equal(children.get(item.slot),retry)
    const links=rows.get(item.slot).links
    if(item.slot===3945)assert(links['后继补测中断'].endsWith('/interruption-4276.json'))
    if(item.slot===4276){
      assert(item.kind==='retest'&&rows.get(4276).parent===3945&&rows.get(4276).rep===2)
      assert(links['原始中断'].endsWith('/interruption-3945.json')&&links['本次拒绝原件'].endsWith('/lp-rejection.json'))
    }
    assert(links['补测与双观察复核'].endsWith('/lp-recovery-'+(retry===4276?4277:retry)+'.json'))
  }
  assert.equal(byToken.size,Object.keys(v.records).length)
  for(const edge of ck.repair_links)assert.equal(children.get(edge.original),edge.retry,'停派补测来源跳号')
  if(rows.has(3801)){
    const r=rows.get(3801)
    assert.equal(r.token,'1ae8b041ad4049129d8491907a9adada')
    assert.equal(r.status,'证据不足')
    assert.deepEqual(events(r,'result'),[])
    assert.deepEqual(events(r,'wait.control_accepted'),[41150])
    assert.deepEqual(events(r,'last'),[182300])
    assert.equal(children.get(3801),4265)
    const old=rows.get(4253)
    assert.deepEqual([old.first,old.kind,old.rep,old.platform,old.status],[3682,'诊断',6,'通过','失败'])
    for(let n=4258;n<=4264;n++){
      const q=rows.get(n)
      assert(q.token&&q.kind==='诊断'&&q.rep===n-4257&&q.cid===r.cid,n+' 3799 组追加诊断')
    }
  }
  function target(url,label=''){
    const match=slotHash.exec(url)
    assert(match,'无效位置链接 '+url)
    const n=Number(match[1]), r=rows.get(n)
    assert(r,'位置不存在 '+url)
    const printed=/(\d+)$/.exec(label)
    if(printed)assert.equal(Number(printed[1]),n,label+' 与链接错位')
    const cat=/^(S0[1-9])\b/.exec(label)
    if(cat)assert.equal(cat[1],data.conditions[r.cid].category,label+' 专项错位')
    for(const status of labels)if(label.includes(status))assert.equal(r.status,status,label)
    for(const kind of ['诊断','补测'])if(label.includes(kind))assert.equal(r.kind,kind,label)
    targets.add(n)
    return r
  }
  const ids=new Set([...desktop.matchAll(/\sid="([^"]+)"/g)].map(m=>m[1]))
  const sections=new Map([...desktop.matchAll(/<section id="([^"]+)">([\s\S]*?)<\/section>/g)]
    .map(m=>[m[1],m[2]]))
  for(const [name,text] of Object.entries(pages)){
    for(const [,label,url] of text.matchAll(/\[([^\]\n]+)\]\(((?:review|desktop)\.html#[^)]+)\)/g)){
      if(url.startsWith('desktop.')){
        assert(ids.has(url.split('#')[1]),name+' 错误实机锚点 '+url)
        if(/^S0[1-9] /.test(label))assert.equal(url,'desktop.html#'+label.slice(0,3))
      }else{
        const r=target(url,label)
        if(name==='failure-review.md')assert(r.token||r.interruption,r.slot+' 失败或时序链接缺少实录')
      }
    }
    for(const [,n,url,ms] of text.matchAll(/\[(\d+)\]\((review\.html#slot=\d+)\) \/ (\d+)/g)){
      const r=target(url,n)
      assert(Object.values(r.flags).some(m=>m.ms===Number(ms)),n+' 极值时刻不属于该次失败指标')
    }
  }
  const failures=pages['failure-review.md'], acceptance=pages['acceptance.md']
  for(const cat of Object.keys(data.categories))assert(acceptance.includes('(desktop.html#'+cat+')'))
  for(const key of ['失败用例','基线版本'])assert(failures.includes(']('+data.reports[key]+')'),key+' 链接指向旧快照')
  const shots=new Map(), cases=new Set(), covered=new Set(), samples=new Map()
  for(const m of desktop.matchAll(/<(tr|article)>([\s\S]*?)<\/\1>/g)){
    const body=m[2]
    if(!body.includes('>凭证</a>'))continue
    const paths=hrefs(body)
    const receipts=paths.filter(x=>x.endsWith('.json'))
    assert.equal(receipts.length,1,'截图块须有一份点验回执')
    assert(!shots.has(receipts[0]),'回执被两个页面入口共用')
    shots.set(receipts[0],{body,paths})
  }
  for(const t of proof.checked){
    const r=rows.get(t.slot), n=t.slot, files=Object.keys(t.files)
    const key=t.action+'-'+t.arg.slice(0,8)+'-'+t.ms+'-'+n+'.json'
    const receipt=files.find(x=>x.endsWith('/'+key))
    assert(receipt&&shots.has(receipt),n+' 实机页缺少对应回执 '+key)
    const {body,paths}=shots.get(receipt)
    shots.delete(receipt)
    assert.deepEqual([...new Set(paths.filter(x=>!x.startsWith('review.html#')))].sort(),files.sort(),n+' 截图错链')
    assert.equal(t.viewer,proof.viewer)
    assert.equal(kinds[t.kind],r.kind)
    assert.equal(data.conditions[r.cid].category,t.category)
    targets.add(n)
    const section=sections.get(t.action==='formal-gap'?'gaps':t.category)
    assert(section?.includes(body),n+' 实机条目位于错误专项')
    if(t.action==='formal-sample'){
      assert(r.kind==='原始'&&r.platform==='通过'&&r.triggered===true&&t.triggered===true)
      assert(r.frames.some(f=>f[0]===t.ms&&f[1].some(k=>k.startsWith('review.'))))
      assert(body.includes('alt="'+t.category+' 位置 '+n+'，'+t.ms+' ms，'))
      const img=body.match(/<img loading="lazy" src="([^"]+)"/)?.[1]
      assert(img&&files.includes(img)&&img.includes('专项回放-'),n+' 专项回放图错链')
      assert(section.includes('href="review.html#slot='+n+'">位置 '+n+' · 原始 #'+r.rep+'</a>'))
      assert(section.includes('<code>'+r.token+'</code>'),n+' 实机样本运行号不同')
      if(samples.has(t.category))assert.equal(samples.get(t.category),n)
      samples.set(t.category,n)
    }else{
      assert(body.includes('href="review.html#slot='+n+'">'+t.category+' · '+n+'</a>'),n+' 实机条目错链')
      assert(!covered.has(n),n+' 重复打开同一报告入口')
      covered.add(n)
      if(t.action==='formal-gap'){
        assert(!r.token&&r.status==='不支持')
        cases.add(t.category+' '+t.label)
        continue
      }
      if(t.action==='formal-interruption'){
        assert([3943,3945,4276].includes(n)&&r.interruption&&r.interruption.token===t.arg&&r.interruption.last_ms===t.ms)
        assert(t.interruption===r.interruption.interruption&&body.includes('无判定帧，无完整回放'))
        assert(body.includes(r.kind+' #'+r.rep),n+' 中断类型或次数错误')
        const ms=v=>v.toLocaleString('en-US')+' ms'
        assert(body.includes('实录止于 '+ms(t.ms)+'，缺 '+ms(r.interruption.missing_ms)+' 末帧'),n+' 中断缺帧时刻错位')
        assert(!body.includes('>回放截图</a>')&&!('error_m' in t)&&!('ego' in t),n+' 中断不应有实车回放定位')
        assert.equal(files.filter(x=>x.endsWith('.png')).length,1)
        continue
      }
      const decision=events(r,'result')
      if(t.action==='formal-evidence'){
        assert.equal(r.status,'证据不足')
        assert.equal(t.label,decision.length?'回放判定帧':'查看原始录制')
        assert.deepEqual(decision.length?decision:[0],[t.ms])
        if(r.parent)assert(t.evidence.heading.includes('来源位置 '+r.parent+' · '))
      }else{
        assert(t.action==='formal-report'&&failed.has(r.status))
        assert.deepEqual(decision,[t.ms],n+' 判定帧错位')
      }
    }
    assert(r.token&&t.arg===r.token&&r.origin===t.origin&&v.records[r.token].recording===t.recording)
  }
  assert.equal(shots.size,0,'实机页多出未经复核的入口')
  assert.equal(cases.size,7)
  assert.deepEqual(new Set(samples.keys()),new Set(Object.keys(data.categories)))
  for(const r of rows.values())if(failed.has(r.status)||r.status==='证据不足')
    assert(covered.has(r.slot),r.slot+' 遗漏失败或缺证入口')
  for(const n of targets)visit(rows.get(n),rows)
  return {targets:targets.size,actions:proof.checked.length,chains:children.size}
}
