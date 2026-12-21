// Projected map coordinates in metres. The native editor owns actor placement.
window.t100Elements=(()=>{
  const types={traffic:'Traffic 放行区',obs_check:'检测区',speed:'限速区',no_bypass:'禁止绕障区',
    location:'定位切换区',stop:'停车点',wait:'等待点',stop_line:'停止线',dock:'月台边缘',trigger:'触发线'}
  const areas=['traffic','obs_check','speed','no_bypass','location']
  const points=['stop','wait']
  const clone=value=>JSON.parse(JSON.stringify(value))
  const keys=Object.keys
  const node=(tag,label)=>{const e=document.createElement(tag);e.textContent=label;return e}
  async function open({request,scene,model,edit,locate}){
    if(document.querySelector('#t100-elements'))return
    const map=!!model
    if(!map&&!scene)throw Error('请先打开已保存的场景')
    const call=(action,args={})=>request('/api/v2/scenes',{action,scene_id:scene,...args})
    const source=map?{base:model.simulation.elements||{},draft:{},issues:[],
      paths:Object.fromEntries(model.roads.map(r=>[r.id,r.path]))}:await call('elements')
    const base=clone(source.base),draft=clone(source.draft)
    draft.patch??={};draft.added??={};draft.events??={}
    const rows=()=>Object.fromEntries(Object.entries({...base,...draft.added}).map(([id,value])=>
      [id,{...value,...draft.patch[id]}]))
    const inherited=id=>!map&&Object.hasOwn(base,id)
    const panel=document.createElement('dialog')
    panel.id='t100-elements'
    panel.innerHTML=`<header><strong>业务元素</strong><span></span>
      <button id="fit">全图</button><button id="check">检查关联</button>
      <button id="save">保存草稿</button><button id="close">关闭</button></header>
      <main><nav><b>绘制类型</b><select id="kind"></select><input id="key" maxlength="64" placeholder="元素编号">
        <label><input id="rect" type="checkbox" checked> 两角绘制矩形</label>
        <button id="draw">开始绘制</button> <button id="finish">完成</button>
        <hr><b>已有元素</b><section id="list"></section></nav>
        <svg xmlns="http://www.w3.org/2000/svg" tabindex="0"></svg>
        <aside><strong id="title"></strong><div id="props"></div><section id="actions"></section>
        <section id="impact"></section><section id="issues"></section></aside></main>
        <footer><output role="status"></output></footer>`
    const $=id=>panel.querySelector('#'+id),svg=panel.querySelector('svg')
    const tell=(s,bad=false)=>{const msg=panel.querySelector('output');msg.textContent=s;msg.className=bad?'bad':''}
    panel.querySelector('header span').textContent=map?'地图基础配置 · v'+model.revision:'场景覆盖 · v'+source.revision
    if(map)$('save').textContent='保存地图版本'
    for(const [id,name] of Object.entries(types))$('kind').add(new Option(name,id))
    let key='',drawing=null,drag=null,view,dirty=false
    const all=()=>Object.entries(rows())
    const ext=pts=>{
      let l=Infinity,t=Infinity,r=-Infinity,b=-Infinity
      for(const [x,y] of pts){l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y)}
      view=[(l+r)/2,(b+t)/2,1.16*Math.max((r-l)/svg.clientWidth,(b-t)/svg.clientHeight,.045)]
      paint()
    }
    function fit(){ext(Object.values(source.paths).flat())}
    function coord(e){
      const r=svg.getBoundingClientRect()
      return [view[0]+(e.clientX-r.left-r.width/2)*view[2],view[1]-(e.clientY-r.top-r.height/2)*view[2]]
    }
    const geometry=pts=>pts.map(([x,y])=>x+','+(-y)).join(' ')
    const roads=document.createElementNS(svg.namespaceURI,'path')
    roads.setAttribute('d',Object.values(source.paths).map(pts=>'M'+geometry(pts)).join(' '))
    roads.setAttribute('stroke','#637787');roads.setAttribute('fill','none')
    function paint(){
      const [x,y,m]=view,w=svg.clientWidth*m,h=svg.clientHeight*m
      svg.setAttribute('viewBox',[x-w/2,-y-h/2,w,h].join(' '))
      roads.setAttribute('stroke-width',Math.max(.2,2*m));svg.replaceChildren(roads)
      function shape(tag,attrs){
        const n=document.createElementNS(svg.namespaceURI,tag)
        for(const [field,v] of Object.entries(attrs))n.setAttribute(field,v)
        svg.append(n)
      }
      for(const [id,v] of [...all(),...(drawing?[[drawing.id,drawing]]:[])]){
        const active=id===key||drawing?.id===id,color=v.enabled===false?'#ac9da2':active?'#ffcf7b':'#49d8dd'
        const pts=v.points||[],area=areas.includes(v.kind)
        shape(area?'polygon':'polyline',{points:geometry(pts),stroke:color,'stroke-width':m*2,
          fill:area?color+'33':'none','data-id':id})
        pts.forEach(([a,b],i)=>shape('circle',{cx:a,cy:-b,r:m*(active?5:3),fill:color,
          'data-id':id,'data-index':i}))
      }
    }
    function button(parent,label,fn){
      const el=node('button',label)
      el.onclick=async()=>{try{await fn()}catch(e){tell(e.message,true)}}
      parent.append(el)
      return el
    }
    function set(id,f,v){
      if(inherited(id))(draft.patch[id]??={})[f]=v
      else (map?base:draft.added)[id][f]=v
      dirty=true
    }
    function choose(id,focus=false){
      key=id;drawing=null
      const v=rows()[id]
      $('list').replaceChildren()
      for(const [k,item] of all()){
        const btn=button($('list'),k+' · '+types[item.kind],()=>choose(k,true))
        btn.dataset.key=k;btn.classList.toggle('chosen',k===id)
        if(item.enabled===false)btn.classList.add('muted')
      }
      $('props').replaceChildren();$('actions').replaceChildren();$('impact').replaceChildren()
      $('title').textContent=v?id+' · '+(map?'地图基础':inherited(id)?'地图继承':'场景新增'):'选择或绘制元素'
      if(!v){paint();return}
      if(focus&&v.points?.length)ext(v.points)
      function field(f,label,initial,read=value=>value){
        const line=node('label',label),input=document.createElement('input')
        input.value=initial??'';input.dataset.field=f;line.append(input)
        input.onchange=()=>{
          try{
            const val=read(input.value)
            if(f==='points'&&(!Array.isArray(val)||!val.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite))))throw Error('请填写坐标点对')
            if(f==='entries'&&(!val||typeof val!=='object'||Array.isArray(val)))throw Error('请填写入口和停车点配对')
            set(id,f,val);choose(id)
          }catch(e){input.value=initial??'';tell(e.message,true)}
        }
        $('props').append(line)
        if(inherited(id)&&Object.hasOwn(draft.patch[id]||{},f)){
          button($('props'),'场景覆盖 · 恢复 '+JSON.stringify(base[id][f]??'未设'),()=>{
            delete draft.patch[id][f];dirty=true;choose(id)
          }).className='restore'
        }
      }
      const num=s=>{if(!s.trim()||!Number.isFinite(Number(s)))throw Error('请填写数字');return Number(s)}
      field('name','名称',v.name)
      field('points','坐标点列 · 米',JSON.stringify(v.points||[]),JSON.parse)
      field('road','关联道路',v.road)
      if(points.includes(v.kind)){
        field('distance','距入口 m',v.distance,num)
        field('area','关联区域',v.area)
      }
      if(v.kind==='speed')field('speed','限速 m/s',v.speed,num)
      if(v.kind==='traffic'){
        field('zone','区域编号',v.zone,num)
        field('entries','入口与停车点',JSON.stringify(v.entries||{}),JSON.parse)
        field('event','放行事件',v.event)
      }
      if(v.enabled===false)button($('actions'),'启用',()=>{set(id,'enabled',true);choose(id)})
      else button($('actions'),'禁用',()=>impact(id,false))
      if(!inherited(id))button($('actions'),'删除',()=>impact(id,true))
      if(inherited(id)&&draft.patch[id])button($('actions'),'全部恢复',()=>{delete draft.patch[id];dirty=true;choose(id)})
      paint()
    }
    const args=()=>({revision:source.revision,bundle:source.bundle,draft})
    async function check(save=false){
      const data=map?await request('/api/v2/maps',{action:'check_elements',map_id:model.map_id,
        revision:model.revision,elements:base}):await call(save?'save_elements':'check_elements',args())
      $('issues').replaceChildren()
      for(const p of data.issues){
        button($('issues'),p.object+' · '+p.error,()=>{
          if(Object.hasOwn(rows(),p.object))choose(p.object,true)
          else tell('待修复引用 · '+p.object,true)
        })
      }
      tell(data.issues.length?'有 '+data.issues.length+' 项待修复，允许保存草稿':'关联检查通过',!!data.issues.length)
      return data
    }
    async function impact(id,drop){
      const {references}=await check()
      const refs=references[id]||[],box=$('impact')
      box.replaceChildren(node('p','影响 '+refs.length+' 项 · '+refs.join('、')))
      const commit=()=>{
        if(drop)delete (map?base:draft.added)[id]
        else set(id,'enabled',false)
        dirty=true;choose(drop?'':id)
        return check()
      }
      if(!refs.length)return commit()
      for(const ref of refs)button(box,'查看 '+ref,()=>ref.startsWith('event/')?tell(ref):choose(ref,true))
      const to=document.createElement('select')
      for(const [k,v] of all())if(k!==id&&v.enabled!==false&&v.kind===rows()[id].kind)to.add(new Option(k,k))
      box.append(to)
      button(box,'重指并继续',()=>{
        const dest=to.value
        if(!dest)throw Error('请先创建同类型替代元素')
        if(refs.some(ref=>rows()[ref]?.entries?.[id]&&rows()[ref].entries[dest]))
          throw Error('替代入口已有停车点，请在区域属性中逐项处理')
        for(const ref of refs){
          if(ref.startsWith('event/')){
            const e=draft.events[ref.slice(6)]
            const reassign=c=>{
              if(!c)return
              if(c.target===id)c.target=dest
              c.items?.forEach(reassign)
            }
            if(e.targets)e.targets=e.targets.map(k=>k===id?dest:k)
            reassign(e.condition)
            for(const action of Object.values(e.actions||{}))reassign(action.until)
          }else{
            const v=rows()[ref]
            if(v.area===id)set(ref,'area',dest)
            if(v.entries)set(ref,'entries',Object.fromEntries(Object.entries(v.entries).map(([a,b])=>
              [a===id?dest:a,b===id?dest:b])))
          }
        }
        return commit()
      })
      if(refs.some(k=>k.startsWith('event/')))button(box,'同时禁用关联事件',()=>{
        for(const ref of refs)if(ref.startsWith('event/'))draft.events[ref.slice(6)].enabled=false
        return commit()
      })
      button(box,'保留问题',commit);button(box,'取消',()=>choose(id))
    }
    $('draw').onclick=()=>{
      const id=$('key').value.trim()
      if(!/^[\p{L}\p{N}_.-]{1,64}$/u.test(id)||id in rows()){tell('请输入未占用的编号',true);return}
      choose('')
      drawing={id,kind:$('kind').value,points:[]}
      tell('点击地图添加顶点，折线或多边形点完成，Esc 取消')
    }
    function finish(){
      if(!drawing)return
      const {id,kind,points:pts}=drawing
      if(pts.length<(areas.includes(kind)?3:points.includes(kind)?1:2)){tell('请继续添加顶点',true);return}
      ;(map?base:draft.added)[id]={kind,points:pts}
      dirty=true;$('key').value='';choose(id);tell('已绘制，尚未保存')
    }
    $('finish').onclick=finish;$('fit').onclick=fit
    svg.onpointerdown=e=>{
      if(e.button!==0)return
      const p=coord(e),{id,index}=e.target.dataset
      if(drawing){
        const pts=drawing.points
        pts.push(p)
        if(points.includes(drawing.kind))finish()
        else if(areas.includes(drawing.kind)&&$('rect').checked&&pts.length===2){
          const [[x,y],[a,b]]=pts;drawing.points=[[x,y],[a,y],[a,b],[x,b]];finish()
        }else paint()
        return
      }
      if(id)choose(id)
      drag=index!=null?{id,index}:{x:e.clientX,y:e.clientY,start:view.slice()}
      svg.setPointerCapture(e.pointerId)
    }
    svg.onpointermove=e=>{
      if(!drag)return
      if(drag.id){
        const pts=clone(rows()[drag.id].points)
        pts[drag.index]=coord(e);set(drag.id,'points',pts)
      }else{
        const [x,y,m]=drag.start
        view=[x-(e.clientX-drag.x)*m,y+(e.clientY-drag.y)*m,m]
      }
      paint()
    }
    svg.onpointerup=svg.onpointercancel=()=>{if(drag?.id)choose(drag.id);drag=null}
    svg.onwheel=e=>{
      e.preventDefault()
      const before=coord(e)
      view[2]=Math.max(.001,view[2]*Math.exp(Math.sign(e.deltaY)*.22))
      const after=coord(e)
      view[0]+=before[0]-after[0];view[1]+=before[1]-after[1];paint()
    }
    panel.onkeydown=e=>e.stopPropagation()
    panel.oncancel=e=>{e.preventDefault();if(drawing)choose('');else $('close').click()}
    $('close').onclick=()=>{
      if(dirty&&$('close').textContent==='关闭'){$('close').textContent='放弃修改';return}
      panel.close()
    }
    $('check').onclick=()=>check().catch(e=>tell(e.message,true))
    $('save').onclick=async()=>{
      panel.setAttribute('aria-busy','true')
      try{
        const result=await check(!map)
        if(map)await edit({op:'elements',id:'business',elements:base})
        else source.revision=result.revision
        dirty=false
        if(result.issues.length){tell('已保存草稿，仍需修复 '+result.issues.length+' 项',true);if(map)panel.close()}
        else panel.close()
      }catch(e){tell(e.message,true)}
      finally{panel.removeAttribute('aria-busy')}
    }
    const resize=new ResizeObserver(()=>paint())
    panel.onclose=()=>{resize.disconnect();panel.remove()}
    document.body.append(panel);panel.showModal()
    fit();resize.observe(svg)
    if(locate&&Object.hasOwn(rows(),locate))choose(locate,true)
    else choose(keys(rows())[0]||'')
    await check()
  }
  return {open}
})()
