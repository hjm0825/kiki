'use strict'

// Read-only projection of the same metric map that the native S editor is editing.
// No display-only lane, signal state, building or object enters the model.
window.t100DeskMap=(()=>{
  const svg='http://www.w3.org/2000/svg'
  const pts=path=>path.map(([x,y])=>x+','+y).join(' ')
  function mark(group,tag,attributes){
    const node=document.createElementNS(svg,tag)
    for(const [key,value] of Object.entries(attributes))node.setAttribute(key,value)
    group.append(node)
    return node
  }
  function label(group,x,y,size,value,color){
    const text=mark(group,'text',{x,y:-y,'font-size':size,fill:color,'text-anchor':'middle',
      'dominant-baseline':'middle',transform:'scale(1,-1)','pointer-events':'none'})
    text.textContent=value
    return text
  }
  function draw(group,model,selected,outline,k){
    const one=Math.max(k*.85,.08)
    const surface=mark(group,'g',{'data-model':model.source_id,'data-revision':model.revision})
    const defs=mark(surface,'defs',{})
    const pattern=mark(defs,'pattern',{id:'p2-roof',patternUnits:'userSpaceOnUse',width:2.5,height:2.5})
    mark(pattern,'rect',{width:2.5,height:2.5,fill:'#354e5d'})
    mark(pattern,'path',{d:'M.2 0 V2.5',stroke:'#496374','stroke-width':.36})
    for(const b of model.simulation.buildings||[]){
      const x=b.outline.map(v=>v[0]),y=b.outline.map(v=>v[1])
      const west=Math.min(...x),east=Math.max(...x),south=Math.min(...y),north=Math.max(...y)
      mark(surface,'polygon',{points:pts(b.outline),stroke:'#84a4ad',fill:'url(#p2-roof)','stroke-width':one,
        'data-building':b.id,'pointer-events':'none'})
      const title=b.id||''
      if((east-west)/k>=title.length*14&&(north-south)/k>21&&title)
        label(surface,(west+east)/2,(north+south)/2,k*12,title,'#daecf7')
    }
    for(const r of model.roads){
      const hasIssue=Object.hasOwn(model.issues,r.id),active=r.id===selected?.id
      const edge={'data-edge':r.id}
      const points=outline(r)
      if(!points.length){
        mark(surface,'polyline',{...edge,points:pts(r.path),fill:'none',stroke:'#f2a772','stroke-width':2*k})
        continue
      }
      const color=hasIssue?'#f7a66b':active?'#5aeddb':'#9baeba'
      const shape=mark(surface,'polygon',{...edge,points:pts(points),fill:active?'#1d696b':'#3b4c5c',
        stroke:color,'stroke-width':active?one*1.8:one,'stroke-linejoin':'round'})
      mark(shape,'title',{}).textContent=[r.id,r.properties.lanewidth+' m',r.properties.maxspeed+' m/s',
        hasIssue?model.issues[r.id].join('、'):''].filter(Boolean).join(' · ')
    }
    for(const r of model.roads){
      r.markings.forEach((m,i)=>{
        if(m==='none')return
        const line=outline(r,i)
        if(line.length)mark(surface,'polyline',{points:pts(line),fill:'none',stroke:'#f1d985',
          'stroke-width':Math.max(.13,k*.8),'stroke-dasharray':m.startsWith('broken')?'1 .6':'none','data-edge':r.id})
      })
    }
    if(model.yard?.generator==='yard-v1'){
      for(const [id,j] of Object.entries(model.yard.junctions||{})){
        if(!j.center||!j.center.slice(0,2).every(Number.isFinite))continue
        const [x,y]=j.center
        const c=mark(surface,'circle',{cx:x,cy:y,r:4.2*k,fill:'#0f1e2b',stroke:'#4fdcc8',
          'stroke-width':1.4*k,'data-junction':id})
        mark(c,'title',{}).textContent=id+' · '+j.kind
        if(k<.42)label(surface,x,y+9*k,11*k,id,'#b3dedb')
      }
    }
  }
  function attach(box,{choose,fit,select,resize}){
    const by=id=>box.querySelector('#'+id)
    const toggle=by('product-preview'),zones=by('product-zones')
    let model
    const preview=()=>box.dataset.preview==='true'
    function switchMode(active){
      box.dataset.preview=String(active)
      for(const input of box.querySelectorAll('aside label input,aside label select'))input.disabled=active
      toggle.setAttribute('aria-pressed',String(active))
      toggle.textContent=active?'返回编辑':'园区总览'
      choose('select')
      if(active)by('hint').textContent='预览 · 海蓝为建筑，琥珀色为待核边界。点选道路查看属性，滚轮缩放。'
    }
    function jump(){
      if(!model)return
      if(!preview())switchMode(true)
      const z=model.yard?.zones?.find(item=>item.id===zones.value)
      if(!z){fit();return}
      if(model.roads.some(r=>r.id===z.road))select(z.road)
      resize(z.bounds)
      by('hint').textContent=z.name+' · 位置来自当前副本的区域配置。修改路网后请复核范围。'
    }
    zones.onchange=jump
    toggle.onclick=()=>{
      if(!model)return
      zones.value=''
      switchMode(!preview())
      fit()
    }
    function update(value){
      model=value
      toggle.disabled=!model
      const list=model?.yard?.generator==='yard-v1'&&Array.isArray(model.yard.zones)?model.yard.zones:[]
      const available=list.filter(z=>Array.isArray(z.bounds)&&z.bounds.length===4&&
        z.bounds.every(Number.isFinite)&&z.bounds[2]>z.bounds[0]&&z.bounds[3]>z.bounds[1])
      zones.replaceChildren(new Option('全园区',''),...available.map(z=>new Option(z.name,z.id)))
      zones.hidden=!available.length
      if(model)switchMode(false)
    }
    update(null)
    return {draw,preview,update,reset:()=>{zones.value=''}}
  }
  return {attach}
})()
