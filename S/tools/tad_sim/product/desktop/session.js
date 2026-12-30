'use strict'

// Each command has one POST. Poll the associated receipt without replaying a request.
window.t100ProductSession=({M,ui,details})=>{
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
  const last=new Map()
  const running=new Set()
  function paint(box,body,reply){
    const {message}=box
    const phase=reply.phase==='previewed'?'已预览':reply.phase==='withdrawn'?'已撤销':M.state(reply.status)
    message.textContent=[phase,reply.reason,M.time(reply.source_ms)].join(' · ')
    Object.assign(message.dataset,{request:body.request_id,status:reply.status,action:body.action,
      source:String(reply.source_ms),at:String(body.at_ms),run:reply.run_id||''})
  }
  function pending({box,body,error}){
    box.message.textContent=error||'正在等待原始回执 · '+body.request_id.slice(0,8)
    Object.assign(box.message.dataset,{status:error?'unknown':'sending',action:body.action,request:body.request_id,
      run:body.run_id||'',at:String(body.at_ms),source:''})
  }
  function restore(box,ctx){
    const prior=last.get(ctx.run)
    if(!prior)return
    prior.box=box
    if(!prior.reply||prior.error)pending(prior)
    else paint(box,prior.body,prior.reply)
    details(box.main,'最近操作与已收到的原始回执', {request:prior.body,receipt:prior.reply,error:prior.error})
  }
  async function perform(box,body){
    const interactive=['pause','resume','cancel','freeze','unfreeze','step','preview_pedestrian','undo_pedestrian','reroute_accept','reroute_reject','confirm','reset'].includes(body.action)
    const key=body.run_id||body.ego
    if(running.has(key))throw Error('正在等待该车回执')
    running.add(key)
    const item={box,body}
    if(interactive)last.set(body.run_id,item)
    pending(item)
    try{
      const update=value=>{
        const reply=M.receipt(body,value)
        if(item.reply&&reply.source_ms<item.reply.source_ms)throw Error('操作回执时钟回退')
        if(reply.status===item.reply?.status&&reply.source_ms===item.reply?.source_ms)return
        item.reply=reply
        paint(item.box,body,reply)
        details(item.box.main,'原始回执 · '+M.state(reply.status),reply)
      }
      update(await ui.request('/api/p2/action',body))
      if(interactive){
        const until=performance.now()+20000
        const api='/api/p2/receipt?run_id='+encodeURIComponent(body.run_id)+'&request_id='+encodeURIComponent(body.request_id)
        while(['accepted','pending'].includes(item.reply.status)){
          if(performance.now()>=until)throw Error('20 秒内未收到执行终态')
          await wait(100)
          const data=await ui.request(api)
          if(data.receipt)update(data.receipt)
        }
      }
      return item.reply
    }catch(error){
      item.error=error.message+'。请核对原始回执，不自动重发。'
      pending(item)
      return null
    }finally{running.delete(key)}
  }
  async function follow(box,reply){
    if(reply?.status!=='accepted')return
    const {root,message}=box
    const until=performance.now()+45000
    const tip='运行 '+reply.run_id.slice(0,8)
    try{
      while(root.open&&performance.now()<until){
        const live=await ui.request('/api/p2/live')
        if(!root.open)return
        if(live.dispatch?.run_id!==reply.run_id)throw Error('调度身份已变化')
        if(live.run){
          const ctx=M.checkedDispatch(reply,live)
          if(!ctx)throw Error('实况与本次批次、版本或运行不符')
          const issue=window.t100P2.checkFrame(live.packet,live.run)
          if(issue)throw Error(issue)
          message.textContent=tip+' · 正在载入核对后的原生画面'
          await ui.openLive(live)
          root.close()
          return
        }
        if(!live.dispatch.active)throw Error(live.dispatch.reason||'实况已结束，请查看录制')
        await wait(200)
      }
      if(root.open)throw Error('尚未取得可核对的实况，请稍后从「查看 P2 实况」进入')
    }catch(e){
      message.dataset.status='unknown'
      message.textContent=tip+' · '+e.message+'。不自动重发。'
    }
  }
  // A command acknowledgement can arrive before the corresponding
  // history transaction. Keep both times visible, never advance the cursor.
  function awaitingFrame(ctx){
    const reply=last.get(ctx?.run)?.reply
    return !!(ctx?.live&&ctx.following&&!ctx.ended&&reply&&reply.run_id===ctx.run&&
      Number.isSafeInteger(reply.source_ms)&&reply.source_ms>ctx.t)
  }
  return {perform,follow,restore,running,awaitingFrame}
}
