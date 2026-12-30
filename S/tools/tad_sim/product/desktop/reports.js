'use strict'

window.t100ProductReports=({M,ui,create,button,dialog,details},controls)=>{
  function runLinks(parent,item,run,open,request){
    const m=M.info(run)
    if(ui.historical||!m?.ego||m.ego!==run.ego||m.slot!==item.slot||m.condition_hash!==item.condition_hash)return
    const links=create(parent,'nav')
    if(run.restart_review===true)window.t100Product.restartLink(links,run,open)
    if(run.drive_review===true)window.t100Product.driveLink(links,run,open)
    if(run.queue_review===true)window.t100Product.queueLink(links,run,open)
    if(run.sequence_review===true)window.t100Product.sequenceLink(links,run,open)
    if(run.follow_review===true)window.t100Product.followLink(links,run,open)
    if(run.speed_review===true)window.t100Product.speedLink(links,run,open)
    create(links,'span',m.ego+' · ')
    const show=key=>window.t100LPReport.show({M,ui,create,button,dialog,details,request},item,run,open,key)
    button(links,'六维报告',()=>show('six')).dataset.dimensionsRun=run.run_id
    button(links,'局部规划专项',()=>show('lp')).dataset.lpRun=run.run_id
    button(links,'实际载入',()=>window.t100ModuleEvidence.show(
      {M,ui,create,button,dialog,details,request},item,run,open)).dataset.moduleRun=run.run_id
  }
  function install({list,request,guard,openHistory}){
    window.t100ProductRunLinks=(...args)=>runLinks(...args,request)
    const menu=list.previousElementSibling
    const label=create(menu,'small',ui.historical?'历史回看 · 不计正式验收':ui.actions.length?ui.actions.includes('start')?'工程仿真 · 独立录制':'发车检查 · 不派发':'只读复核 · 操作未开放')
    label.className='p2-profile'
    const live=menu.querySelector('#t100-p2-live')
    if(live&&(ui.historical||ui.issue)){live.disabled=true;live.title=ui.historical?'历史批次没有实况':ui.issue}
    if(ui.issue)label.title=ui.issue
    const launch=button(menu,'专项批次',()=>guard(async()=>{
      const [report,index]=await Promise.all([request('/api/p2/report'),request('/api/runs')])
      summary(report,index.runs,openHistory,request)
    }))
    launch.id='product-batch'
    const compare=button(menu,'闭环回放',()=>guard(async()=>{
      const {runs}=await request('/api/runs')
      pairs(runs,openHistory)
    }))
    compare.id='product-pairs'
    const navigate=button(menu,'任务配置',()=>controls.mission())
    navigate.id='product-config'
  }
  function pairs(runs,open){
    const box=dialog('product-pairs-dialog','闭环回放','按原始派发和条件关联。单条回放或实时运行不提供对比。')
    const {main,message}=box
    const blocks=[]
    for(const run of runs){
      const children=M.candidates(runs,run.run_id)
      for(const candidate of children){
        const row=create(main,'article',null,'p2-pair')
        const a=create(row,'div')
        create(a,'strong',M.info(run).label||M.info(run).case_id)
        create(a,'p',run.run_id.slice(0,8)+' / '+candidate.run_id.slice(0,8))
        const b=button(row,'联动双窗',async()=>{
          box.root.close()
          await open(run.run_id,run.first_ms,candidate.run_id,M.info(run))
        })
        b.dataset.baseline=run.run_id
        b.dataset.candidate=candidate.run_id
        blocks.push(row)
      }
    }
    if(!blocks.length)create(main,'h3','暂无可核验的同条件闭环录制')
    create(main,'p','需同时具备关联运行号、地图、专项条件、主车及控制版本。数据缺失或条件变化时不会计算改善。')
    for(const r of runs.filter(r=>r.baseline_id)){
      const parent=runs.find(b=>b.run_id===r.baseline_id)
      if(!parent||!M.candidates(runs,parent.run_id).includes(r)){
        details(main,'不可比 · '+r.run_id,{baseline_id:r.baseline_id,candidate:M.info(r),baseline:M.info(parent)})
      }
    }
    const choices=runs.filter(r=>r.status==='complete'&&M.info(r)?.complete===true)
    const select=create(main,'select')
    select.setAttribute('aria-label','原始录制')
    for(const r of choices)select.add(new Option((M.info(r).label||M.info(r).case_id)+' · '+r.run_id.slice(0,8),r.run_id))
    button(box.footer,'重跑配置',()=>controls.rerun(choices[select.selectedIndex])).disabled=!choices.length
    message.textContent=blocks.length+' 对同条件录制 · '+choices.length+' 条完整录制'
  }
  function plan(source,valid,open){
    const rows=window.t100Archive.planRows(source.conditions,valid)
    const box=dialog('product-plan-dialog','原计划位置 · 当前批次对照',
      '每个位置保留原始重复号。未列入本批只说明本批范围，不推断其他批次的执行情况。')
    const nav=create(box.main,'nav',null,'p2-fields')
    const search=create(nav,'input')
    search.type='search';search.placeholder='条款、条件、原因或 #位置'
    const filter=create(nav,'select')
    for(const title of ['全部位置','本批可回放','无唯一可用实录'])filter.add(new Option(title))
    const bar=create(box.main,'nav')
    const table=create(box.main,'table')
    const headers=create(create(table,'thead'),'tr')
    for(const title of ['位置','原始条件','重复','本批记录','原生回放'])create(headers,'th',title)
    const body=create(table,'tbody')
    const pager=window.t100Archive.pager(bar,draw,true)
    function draw(){
      box.main.scrollTop=0
      body.replaceChildren()
      const visible=pager.visible(rows,search.value,filter.selectedIndex,
        x=>[x.item.slot,x.c.id,x.c.clause,x.c.name,x.title,x.note].join(' '))
      for(const {item,c,repeat,note,run,title} of visible){
        const tr=create(body,'tr')
        tr.dataset.slot=String(item.slot)
        create(tr,'td',String(item.slot))
        create(tr,'td',c.clause+' · '+c.id).title=[c.name,c.trigger].join(' · ')
        create(tr,'td',String(repeat))
        create(tr,'td',note).title=title||note
        const cell=create(tr,'td')
        if(run){
          const at=window.t100Archive.focus(run)??run.first_ms
          const jump=button(cell,'回放 '+M.time(at),async()=>{
            box.root.close()
            await open(run.run_id,at,'',M.info(run))
          })
          jump.dataset.runId=run.run_id
          jump.dataset.at=String(at)
        }else create(cell,'small','不可回放')
      }
      if(!visible.length)create(body,'tr').append(create(null,'td','无匹配位置'))
    }
    filter.onchange=search.oninput=pager.reset
    box.message.textContent=rows.length+' 个原始位置 · 本批唯一可回放 '+rows.filter(r=>!r.issue).length+' 个'
    draw()
  }
  function summary(report,runs,open,request){
    const box=dialog('product-batch-dialog','专项批次 · '+report.title,'专项 → 条件 → 逐次结果。完整实录与算法结果分列。')
    const {main,message}=box
    const nav=create(main,'nav',null,'p2-fields')
    const search=create(nav,'input')
    search.type='search';search.placeholder='位置、条件编号、运行号、原因'
    const filter=create(nav,'select')
    for(const label of ['全部','失败','未触发','不可比','无完整实录','能力缺口','安全异常','出现退化','新增通过','多次结果不一致',
      '缺证','未执行','中断','被拒绝','工程实录','新增专项'])filter.add(new Option(label,label))
    const total=create(main,'p',null,'p2-batch-summary')
    const table=create(main,'section')
    const map=new Map()
    for(const r of runs)map.set(r.run_id,map.has(r.run_id)?null:r)
    const valid=report.runs.map(item=>{
      const r=map.get(item.run_id)
      const error=item.complete===true&&r?window.t100P2.checkRun(r,item):'无完整实录'
      return {item,r,error,flags:M.reportFlags(item,error),...M.audit(item,error)}
    })
    // A plan slot is not a vehicle identity. Only filter by a bound recording.
    const egoByItem=new Map(valid.map(({item,r,error})=>{
      const m=M.info(r)
      const match=!error&&m?.ego&&m.ego===r.ego&&m.slot===item.slot&&m.condition_hash===item.condition_hash
      return [item,match?m.ego:'']
    }))
    const ego=create(nav,'select')
    ego.setAttribute('aria-label','按实录主车筛选')
    ego.dataset.filter='ego'
    ego.add(new Option('全部主车','*'))
    for(const id of [...new Set(egoByItem.values())].sort())ego.add(new Option(id||'无主车实录依据',id))
    ego.hidden=ui.historical
    if(!ego.hidden)nav.classList.add('p2-by-ego')
    const verdicts=new Map()
    const conditionId=item=>[item.case_id,item.layer,item.supplement,item.condition_hash,
      egoByItem.get(item),M.info(map.get(item.run_id))?.build].join('/')
    for(const {item,verdict} of valid){
      if(!item.complete||item.scope_issue||item.condition_issue||!egoByItem.get(item))continue
      const id=conditionId(item)
      if(!verdicts.has(id))verdicts.set(id,new Set())
      verdicts.get(id).add(verdict)
    }
    function stats(group){
      const rows=group.filter(x=>!x.error)
      const paired=rows.filter(x=>x.eligible)
      const summary=[rows.length+' / '+group.length+' 份完整实录']
      if(!ui.historical&&!report.engineering&&!group.some(x=>x.item.engineering))
        summary.push(rows.filter(x=>x.accepted).length+' / '+group.length+' 通过')
      if(group.some(x=>x.item.comparison))summary.push(paired.length+' 份可比')
      return summary.join(' · ')
    }
    const layers=new Map()
    for(const row of valid){
      const name=row.item.scope_issue?'分层缺证':row.item.supplement?'新增 · '+row.item.supplement:row.item.layer||'当前批次'
      if(!layers.has(name))layers.set(name,[])
      layers.get(name).push(row)
    }
    total.textContent=[...layers].map(([key,rows])=>key+' · '+stats(rows)).join('　|　')
    if(!ui.historical)button(box.footer,'原计划位置',async()=>{
      const source=await request('/api/p2/conditions')
      if(box.root.open)plan(source,valid,(...args)=>{box.root.close();return open(...args)})
    }).id='product-plan'
    function draw(){
      table.replaceChildren()
      const groups=new Map()
      const subset=valid.filter(({text,item,flags})=>{
        if(!ego.hidden&&ego.value!=='*'&&ego.value!==egoByItem.get(item))return false
        const query=search.value.trim().toLowerCase()
        if(/^#\d+$/.test(query)?String(item.slot)!==query.slice(1):!text.toLowerCase().includes(query))return false
        return filter.value==='多次结果不一致'?verdicts.get(conditionId(item))?.size>1:flags[filter.value]
      })
      for(const record of subset){
        const id=record.item.case_id||'条件编号缺失'
        const group=id.split('-')[0]
        if(!groups.has(group))groups.set(group,new Map())
        const cases=groups.get(group)
        if(!cases.has(id))cases.set(id,[])
        cases.get(id).push(record)
      }
      for(const [group,cases] of groups){
        const section=create(table,'details')
        create(section,'summary',group+' · '+cases.size+' 项条件 · '+stats([...cases.values()].flat()))
        section.ontoggle=()=>{
          if(!section.open||section.childElementCount>1)return
          for(const [id,records] of cases){
            const entry=create(section,'details')
            const complete=records.filter(r=>!r.error).length
            create(entry,'summary',[id,records[0].item.label,complete+' / '+records.length+' 份完整实录'].filter(Boolean).join(' · '))
            for(const {item,r,error,verdict,paired,eligible,note,violation,uncertain} of records){
              const row=create(entry,'article',null,'p2-item')
              row.dataset.slot=String(item.slot)
              create(row,'strong',(item.supplement?'新增专项 '+item.supplement+' · 关联':'')+
                '位置 '+M.val(item.slot)+' · 第 '+M.val(item.repeat)+' 次 · '+verdict)
              if(!error)window.t100Archive.detail(row,item)
              if(!error)runLinks(row,item,r,async ms=>{
                box.root.close()
                await open(r.run_id,ms,'',M.info(r))
              },request)
              create(row,'p',[error,item.reason].filter(Boolean).join(' · ')||'未提供判定原因')
              if(item.interruption){
                const proof=item.interruption
                create(row,'p','录制中断 · 控制步数 '+proof.control_steps+' · 无可用帧','p2-attention')
                details(row,'派发与中断依据',proof)
              }
              if(item.receipt_issue)create(row,'p',item.receipt_issue,'p2-attention')
              if(!error&&!item.receipt_issue&&Array.isArray(item.rejections)){
                for(const refusal of item.rejections){
                  const t=refusal.source_ms
                  if(refusal.status!=='rejected'||refusal.run_id!==r.run_id||!refusal.trigger_sha256||
                     refusal.trigger_sha256!==item.evidence?.archive?.['trigger.json']||
                     !M.tick(t)||t<r.first_ms||t>r.last_ms||t%50)continue
                  const line=create(row,'p','操作被拒绝 · '+refusal.op+' · '+refusal.reason+' · ')
                  const go=button(line,'查看回执帧 '+M.time(t),async()=>{
                    box.root.close();await open(r.run_id,t,'',M.info(r))
                  })
                  go.dataset.refusal=refusal.receipt
                  go.dataset.at=String(t)
                  details(row,'拒绝回执来源 · '+refusal.request,refusal)
                }
              }
              if(item.safety){
                const message=violation?'发现安全违规':uncertain?'安全证据不足':item.safety.known===true?'安全证据已核查':'安全状态未知'
                create(row,'p',message+(item.engineering?' · 工程记录不计验收':''),violation||uncertain?'p2-attention':'')
                details(row,'安全项与取证依据',item.safety)
              }
              if(Array.isArray(item.findings)&&item.findings.length){
                const group=create(row,'details')
                create(group,'summary','逐项判定 · '+item.findings.length)
                for(const f of item.findings){
                  const line=create(group,'p',M.val(f.kind)+' · '+M.val(f.reason))
                  if(!error&&M.tick(f.ms)&&f.ms>=r.first_ms&&f.ms<=r.last_ms&&(f.ms-r.first_ms)%50===0)
                    button(line,'定位 '+M.time(f.ms),async()=>{
                      box.root.close();await open(r.run_id,f.ms,'',M.info(r))
                    })
                }
              }
              if(!ui.historical&&!report.engineering&&!item.engineering&&!item.supplement){
                if(error||item.condition_issue||item.scope_issue||item.receipt_issue){
                  create(row,'p','同窗观测缺证 · '+(error||item.condition_issue||item.scope_issue||item.receipt_issue))
                }else{
                  const go=button(row,'P1 与 P2 同窗观测',()=>window.t100CommonWindow.show(
                    {M,create,button,dialog,details,request},item,async t=>{
                      box.root.close()
                      await open(r.run_id,t,'',M.info(r))
                    }))
                  go.dataset.windowRun=r.run_id
                }
              }
              if(item.comparison){
                create(row,'p',[eligible?'同条件对照':'不可比',note].filter(Boolean).join(' · '))
                if(paired.length){
                  const metrics=create(row,'table')
                  const head=create(metrics,'tr')
                  for(const name of ['指标','基线','候选','差值','表现变化','依据'])create(head,'th',name)
                  for(const m of paired){
                    const line=create(metrics,'tr')
                    for(const value of [m.label,m.baseline,m.candidate,m.delta,m.verdict,m.reason])
                      create(line,'td',typeof value==='number'?M.measure(value,m.unit||'',3):M.val(value))
                  }
                }
                details(row,'比较依据与事件明细',item.comparison)
              }
              const at=!error&&M.tick(item.at_ms)&&item.at_ms>=r.first_ms&&item.at_ms<=r.last_ms&&
                (item.at_ms-r.first_ms)%50===0?item.at_ms:r?.first_ms
              if(!error)button(row,'原生回放 · '+M.time(at),async()=>{
                box.root.close();await open(r.run_id,at,'',M.info(r))
              }).dataset.reportRun=r.run_id
              details(row,'原始指标、判定与证据',item)
            }
          }
        }
      }
      message.textContent=subset.length+' / '+valid.length+' 条 · 可回放 '+subset.filter(x=>!x.error).length+' 条'
      if(!subset.length)create(table,'p',report.issue||'暂无符合条件的实际记录')
    }
    ego.onchange=filter.onchange=search.oninput=draw
    draw()
  }
  return {install}
}
