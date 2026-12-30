'use strict'

window.t100Product = (() => {
  const M=window.t100ProductModel
  const P=window.t100P2
  const ui={actions:[], historical:false, issue:null, context:null, report:null}
  const create=(parent,tag,text,cls)=>{
    const element=document.createElement(tag)
    if(text!=null)element.textContent=text
    if(cls)element.className=cls
    if(parent)parent.append(element)
    return element
  }
  const button=(parent,title,action,cls)=>{
    const b=create(parent,'button',title,cls)
    b.type='button'
    b.onclick=async()=>{
      try{await action(b)}catch(e){ui.report(e.message,true)}
    }
    return b
  }
  function dialog(id,heading,subtitle,dock){
    const old=document.getElementById(id)
    if(old?.open)old.close()
    const root=create(document.body,'dialog',null,'p2-dialog')
    root.id=id;root.setAttribute('aria-label',heading)
    const title=create(root,'header')
    const titles=create(title,'div')
    create(titles,'strong',heading)
    if(subtitle)create(titles,'p',subtitle)
    button(title,'关闭',()=>root.close(),'p2-close')
    const main=create(root,'section'),footer=create(root,'footer')
    const message=create(footer,'output')
    message.setAttribute('aria-live','polite')
    root.addEventListener('close',()=>root.remove(),{once:true})
    if(dock){
      root.dataset.dock=dock;root.show()
      // The native transport can wrap. Keep the actual exit and follow buttons clear.
      const history=document.querySelector('#t100-history')
      if(history){
        const position=()=>{
          const anchor=history.querySelector('.history-actions')
          if(!anchor||!root.open)return
          const top=Math.ceil(anchor.getBoundingClientRect().bottom)+10
          if(top<100)return
          if(dock==='left'){
            const left=Math.floor(anchor.getBoundingClientRect().left)
            root.style.width=left>=225&&left<=410?(left-20)+'px':''
          }
          root.style.top=top+'px'
          root.style.maxHeight='calc(100vh - '+(top+48)+'px)'
        }
        const observer=new ResizeObserver(position)
        observer.observe(history)
        for(const item of history.querySelectorAll('.history-actions,.native-viewports'))observer.observe(item)
        window.addEventListener('resize',position)
        root.addEventListener('close',()=>{
          observer.disconnect()
          window.removeEventListener('resize',position)
        },{once:true})
        position()
      }
      const escape=event=>{
        if(event.defaultPrevented||event.key!=='Escape'||document.querySelector('#product-placement-preview,dialog.p2-dialog[open]:not([data-dock])'))return
        root.close()
      }
      window.addEventListener('keydown',escape)
      root.addEventListener('close',()=>window.removeEventListener('keydown',escape),{once:true})
    }else root.showModal()
    return {root,main,footer,message}
  }
  function details(parent,title,data,open=false){
    const section=create(parent,'details')
    create(section,'summary',title)
    section.open=open
    const show=()=>{
      if(section.open&&!section.querySelector(":scope > pre")){
        const value=typeof data==='function'?data():data
        create(section,'pre',typeof value==='string'?value:JSON.stringify(value??null,null,2))
      }
    }
    section.ontoggle=show;show()
    return section
  }
  const tools={M,ui,create,button,dialog,details}
  const controls=window.t100ProductActions(tools)
  const inspector=window.t100ProductInspector(tools,controls)
  const reports=window.t100ProductReports(tools,controls)
  function connect({request,openHistory,guard,token,store,report}){
    Object.assign(ui,{request,openHistory,guard,token,store,report})
    document.body.classList.add('p2-workbench')
    ui.ready=request('/api/config?roads=0').then(data=>{
      const config=data.product_ui
      if(!config)throw Error('独立桌面数据源未接入')
      Object.assign(ui,config)
      document.body.dataset.p2Mode=ui.historical?'historical':ui.actions.length?'interactive':'readonly'
      return config
    }).catch(error=>{ui.issue=error.message;report(error.message,true)})
  }
  const compatible=P.install
  P.install=async args=>{
    const active=await compatible(args)
    if(!active)return false
    await ui.ready
    ui.openLive=args.openLive
    reports.install(args)
    return true
  }
  const previousDecision=P.decision
  P.decision=host=>inspector.mount(previousDecision(host))
  const previousEvidence=P.evidence
  P.evidence=(node,frame,expanded)=>{
    previousEvidence(node,frame,expanded)
    inspector.evidence(node,frame,expanded)
  }
  function icon(){
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
    svg.setAttribute('width','22');svg.setAttribute('height','22')
    svg.setAttribute('aria-hidden','true');svg.setAttribute('viewBox','0 0 24 24')
    svg.innerHTML='<g fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="2">'+
      '<path d="M5.5 5.4A9.4 9.4 0 0 1 18.5 5.4M20.5 8A9.4 9.4 0 0 1 13.7 21.2M10.3 21.2A9.4 9.4 0 0 1 3.5 8"/>'+
      '<path d="M12 7v9m-4-4 4 4 4-4"/></g>'
    return svg
  }
  function vehicles(){
    const scenario=ui.store?.()?.state.scenario
    // An engineering slot has its own single-ego binding, outside the editor.
    if(!scenario?.currentScenario?.id)return ['Ego_001']
    return window.t100EditorEgos(scenario,window.t100Native?.editor?.wrapper?.simuScene?.sceneParser)
  }
  async function pickOrConfigure(pick){
    await ui.ready
    if(ui.store?.()?.state.scenario?.currentScenario?.id)return pick()
    return controls.mission()
  }
  window.addEventListener('t100-history-time',({detail})=>{
    if(!detail.active){ui.context=null;ui.trace=null;controls.refresh(null);return}
    if(ui.context?.live&&!ui.context.ended&&ui.context.following&&!detail.playing){
      ui.context.following=false
      ui.context.operatorUntil=0
      controls.refresh(ui.context)
    }
  })
  window.addEventListener('p2-refresh-failed',({detail})=>{
    if(!ui.context?.live||ui.context.run!==detail.run)return
    ui.context.operatorUntil=0
    controls.refresh(ui.context)
  })
  window.addEventListener('t100-live-end',({detail})=>{
    if(!ui.context?.live||ui.context.run!==detail.run)return
    ui.context.ended=true
    ui.context.following=false
    controls.refresh(ui.context)
  })
  function trace(data){
    if(ui.historical||!data?.run_id||!Array.isArray(data.trace))return
    ui.trace=data
    window.dispatchEvent(new CustomEvent('p2-product-trace',{detail:data}))
  }
  const restartLink=(parent,run,open)=>window.t100RestartReview.link({...tools,request:ui.request},parent,run,open)
  const driveLink=(parent,run,open)=>window.t100DriveReview.link({...tools,request:ui.request},parent,run,open)
  const queueLink=(parent,run,open)=>window.t100QueueReview.link({...tools,request:ui.request},parent,run,open)
  const sequenceLink=(parent,run,open)=>window.t100SequenceReview.link({...tools,request:ui.request},parent,run,open)
  const followLink=(parent,run,open)=>window.t100FollowReview.link({...tools,request:ui.request},parent,run,open)
  const speedLink=(parent,run,open)=>window.t100SpeedTimeline.link({...tools,request:ui.request},parent,run,open)
  return {connect,icon,vehicles,pickOrConfigure,candidates:M.candidates,mission:controls.mission,trace,speedLink,followLink,sequenceLink,queueLink,driveLink,restartLink}
})()
