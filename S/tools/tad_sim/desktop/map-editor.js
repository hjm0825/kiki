// Editable copies of the business graph. SVG uses metres with north up.
(() => {
  'use strict'
  const digest=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),
    b=>b.toString(16).padStart(2,'0')).join('')
  function download(name,bytes) {
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([bytes],{type:'application/json'}))
    a.download=name
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),30000)
  }

  // Insert boundary stations on straight stretches too. The station fraction
  // measures distance along the sampled centreline, not the curve parameter.
  function outline(road,markIndex=null){
    const stations=road.width.stations
    if(!stations.length)return []
    const length=[0],path=road.path
    for(let i=1;i<path.length;i++)
      length.push(length[i-1]+Math.hypot(path[i][0]-path[i-1][0],path[i][1]-path[i-1][1]))
    const total=length.at(-1)
    if(!total)return []
    const left=[],right=[]
    let s=1,j=1
    for(const f of [...new Set([...length.map(d=>d/total),...stations.map(r=>r[0])])].sort((a,b)=>a-b)){
      while(j<path.length-1&&(length[j]<f*total||length[j]===length[j-1]))j++
      while(stations[s][0]<f)s++
      const [a,b]=[path[j-1],path[j]],len=length[j]-length[j-1]
      if(!len)continue
      const dx=(b[0]-a[0])/len,dy=(b[1]-a[1])/len
      const [p,q]=[stations[s-1],stations[s]],ratio=(f-p[0])/(q[0]-p[0])
      const edge=(k,sign)=>{
        const w=sign*(p[k]+ratio*(q[k]-p[k])),d=f*total-length[j-1]
        return [a[0]+d*dx-w*dy,a[1]+d*dy+w*dx]
      }
      left.push(edge(1,1));right.push(edge(2,-1))
    }
    if(markIndex!==null){
      const fraction=(markIndex+1)/(1+road.properties.leftlanenum+road.properties.rightlanenum)
      return left.map((pt,i)=>pt.map((v,k)=>v+(right[i][k]-v)*fraction))
    }
    return left.concat(right.reverse())
  }
  function open({request,token,current,refresh}){
    if(document.querySelector('#t100-map-dialog'))return
    const box=document.createElement('dialog')
    box.id='t100-map-dialog'
    box.innerHTML=`
      <header><b>业务地图</b><select id="copies" aria-label="地图副本"></select>
        <input type="file" id="file" accept=".json" multiple hidden>
        <button id="import" title="可同时选取 map.json 和 simulation.json">导入副本</button>
        <button id="yard">新建园区</button>
        <button id="export">导出地图</button><button id="supplement">导出补充配置</button>
        <button id="publish" class="primary">发布版本</button><button id="versions">版本与场景</button>
        <button id="close" aria-label="关闭地图">×</button></header>
      <section><div class="drawing"><nav>
        <button data-tool="select">选择</button><button data-tool="line">直线</button>
        <button data-tool="arc">圆弧</button><button data-tool="bezier">贝塞尔</button>
        <button data-tool="building">建筑</button><button id="finish" hidden>闭合建筑</button><button id="fit">全图</button>
        <button id="undo" title="将上一版恢复为新版本">恢复上一版</button>
        <button id="elements">业务元素</button></nav>
        <svg id="board" tabindex="0" aria-label="业务路网" xmlns="http://www.w3.org/2000/svg"></svg>
        <p id="hint"></p></div>
        <aside><b>道路属性</b><select id="roads" aria-label="参考线"></select>
        <small id="ends"></small>
        <label>车道宽度 m<input id="lanewidth" type="number" min="0.01" step=".1"></label>
        <label>限速 m/s<input id="maxspeed" type="number" min="0.01" step=".1"></label>
        <label>左侧附加车道<input id="leftlanenum" type="number" min="0"></label>
        <label>右侧附加车道<input id="rightlanenum" type="number" min="0"></label>
        <label>方向编码<input id="direct" type="number" min="100" max="115"></label>
        <label>首车道右界<select id="mark"><option value="">无</option><option value="broken">虚线</option><option value="solid">实线</option></select></label>
        <div><button id="save" class="primary">保存属性</button> <button id="drop">删除道路</button></div>
        <b>连通性</b><div id="topology"></div><div id="issues"></div>
        <small>建筑和标线保存在补充配置中。建筑仅作参照。拖动空白处平移，滚轮缩放。</small></aside>
      </section><footer><span id="version"></span><output role="status"></output></footer>`
    document.body.append(box)
    const $=id=>box.querySelector('#'+id),board=$('board'),msg=box.querySelector('output')
    let model,tool='select',pick=[],drag=null,busy=false,view=[0,0,1]
    const fields=['lanewidth','maxspeed','leftlanenum','rightlanenum','direct']
    const selected=()=>model?.roads.find(r=>r.id===$('roads').value)
    const api=(action,data={})=>request('/api/v2/maps',{map_id:model?.map_id,revision:model?.revision,
      action,request_id:token(),...data})
    function run(fn){
      return async(...args)=>{
        if(busy)return
        busy=true;box.setAttribute('aria-busy','true')
        msg.textContent='处理中…';msg.className=''
        try{msg.textContent=await fn(...args)||'已保存新版本'}
        catch(e){msg.textContent=e.message;msg.className='warn'}
        finally{busy=false;box.removeAttribute('aria-busy')}
      }
    }
    const size=()=>[board.clientWidth,board.clientHeight]
    function frame(){
      const [w,h]=size(),[x,y,k]=view
      board.setAttribute('viewBox',[x-w*k/2,-y-h*k/2,w*k,h*k].join(' '))
    }
    function fit(){
      let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity
      const include=([x,y])=>{xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y)}
      Object.values(model.nodes).forEach(include)
      for(const road of model.roads){road.points.forEach(include);outline(road).forEach(include)}
      for(const b of model.simulation.buildings||[])b.outline.forEach(include)
      const [w,h]=size()
      view=isFinite(xmin)?[(xmin+xmax)/2,(ymin+ymax)/2,1.16*Math.max((xmax-xmin)/w,(ymax-ymin)/h,.01)]:[0,0,.2]
      render()
    }
    function render(){
      if(!model)return
      frame()
      const group=document.createElementNS(board.namespaceURI,'g')
      group.setAttribute('transform','scale(1,-1)')
      function shape(type,attrs){
        const element=document.createElementNS(board.namespaceURI,type)
        for(const [k,v] of Object.entries(attrs))element.setAttribute(k,v)
        group.append(element)
        return element
      }
      const points=pts=>pts.map(([x,y])=>x+','+y).join(' ')
      const dot=([cx,cy],color,attrs={})=>shape('circle',{cx,cy,r:view[2]*4,fill:color,...attrs})
      const line=(pts,stroke,attrs={})=>shape('polyline',{points:points(pts),stroke,fill:'none','stroke-width':view[2]*1.5,...attrs})
      const choice=selected()
      for(const b of model.simulation.buildings||[])shape('polygon',{points:points(b.outline),fill:'#594d40',stroke:'#c2976d','stroke-width':view[2]})
      for(const road of model.roads){
        const active=road===choice,vertices=outline(road)
        if(vertices.length)shape('polygon',{points:points(vertices),fill:active?'#235c72':'#404e5c','data-edge':road.id})
      }
      for(const road of model.roads){
        const color=model.issues[road.id]?'#ff906c':road===choice?'#5be6ff':'#9eb1c7'
        line(road.path,color,{'data-edge':road.id})
        road.markings.forEach((mark,i)=>{
          if(mark!=='none')line(outline(road,i),'#ffe290',{'stroke-dasharray':mark.startsWith('broken')?'1 .6':'none','data-edge':road.id})
        })
      }
      if(choice?.geometry==='MultiPoint'){
        line(choice.points,'#b4986d',{'stroke-dasharray':view[2]*5,'pointer-events':'none'})
        choice.points.slice(1,-1).forEach((p,i)=>dot(p,'#ffc873',{'data-control':i}))
      }
      for(const [id,pt] of Object.entries(model.nodes))
        dot(pt,model.topology.isolated.includes(id)?'#ff735c':'#98e8de',{'data-node':id})
      if(pick.length){line(pick.map(p=>p.pt),'#ffcf7c');pick.forEach(p=>dot(p.pt,'#ffcf7c'))}
      board.replaceChildren(group)
    }
    function select(id){
      $('roads').value=id
      const road=selected()
      for(const field of fields)$(field).value=road?.properties[field]??''
      $('mark').value=road?.markings[0]||''
      $('ends').textContent=road?road.start+' → '+road.end:'暂无道路'
      $('drop').disabled=$('save').disabled=!road
      render()
    }
    function choose(next){
      tool=next;pick=[];drag=null
      $('finish').hidden=tool!=='building'
      for(const b of box.querySelectorAll('[data-tool]'))b.classList.toggle('active',b.dataset.tool===tool)
      $('hint').textContent=({select:'点选道路 · 拖动黄色控制点或绿色节点后自动保存',line:'依次点击起点、终点',arc:'依次点击起点、经过点、终点',bezier:'依次点击起点、两个控制点、终点',building:'点击建筑轮廓各顶点，按回车闭合'})[tool]
      if(tool!=='select')$('hint').textContent+=' · Esc 取消'
      render()
    }
    async function load(id,focus,reset=false){
      const {maps}=await api('list')
      $('copies').replaceChildren(...maps.map(m=>new Option(m.name+'  ·  v'+m.revision+'  ·  '+m.map_id.slice(0,6),m.map_id)))
      const current=maps.find(m=>m.map_id===id)||maps[0]
      if(!current)return '导入 map.json 开始编辑，可同时选择 simulation.json'
      model=await api('read',{map_id:current.map_id,revision:current.revision})
      $('copies').value=current.map_id
      $('roads').replaceChildren(...model.roads.map(r=>new Option(r.id,r.id)))
      const t=model.topology
      $('topology').textContent=(t.disconnected?'断路':'已连通')+' · '+t.components.length+' 个连通分量，'+t.isolated.length+' 个孤立点'+
        (t.disconnected?' '+[...t.components.map(c=>c.slice(0,3).join('、')),...t.isolated].join(' / '):'')
      $('topology').className=t.disconnected?'warn':''
      $('issues').textContent=Object.entries(model.issues).map(([id,list])=>id+' '+list.join('，')).join('\n')
      $('version').textContent='v'+model.revision+' · '+model.roads.length+' 段 · '+model.source_id.slice(0,12)+(model.bundle_id?' · 已发布':'')
      $('undo').disabled=model.revision===1
      choose('select')
      select(model.roads.some(r=>r.id===focus)?focus:model.roads[0]?.id)
      if(reset)fit()
      return '已加载副本'
    }
    async function edit(change){
      const result=await api('edit',{changes:[change]})
      await load(result.map_id,change.op==='draw'?change.id:selected()?.id)
    }
    $('elements').onclick=()=>{
      if(model)window.t100Elements.open({request,model,edit}).catch(e=>{msg.textContent=e.message})
      else msg.textContent='请先选择地图'
    }
    $('import').onclick=()=>$('file').click()
    $('file').onchange=run(async()=>{
      const files=Array.from($('file').files)
      $('file').value=''
      if(!files.length)return '取消导入'
      const extra=files.find(f=>f.name==='simulation.json'),main=files.filter(f=>f!==extra)
      if(main.length!==1)throw Error('选择一份地图，可附带 simulation.json')
      const simulation=extra?JSON.parse(await extra.text()):undefined
      const data=new Uint8Array(await main[0].arrayBuffer()),map_id=token(),upload=token()
      let count=0
      for(let i=0;i<data.length;i+=42000){
        const part=data.subarray(i,i+42000)
        await api('part',{map_id,revision:0,upload,part:count++,sha256:await digest(part),data:btoa(String.fromCharCode(...part))})
      }
      await api('import',{map_id,revision:0,upload,name:main[0].name,count,sha256:await digest(data),simulation})
      return load(map_id,null,true)
    })
    $('export').onclick=run(async()=>{
      const result=await api('export')
      const bytes=Uint8Array.from(atob(result.data),x=>x.charCodeAt(0))
      if(await digest(bytes)!==result.sha256)throw Error('导出摘要不符')
      download('map.json',bytes)
      return '已请求下载 map.json · '+result.sha256.slice(0,12)
    })
    $('supplement').onclick=run(async()=>{download('simulation.json',JSON.stringify(model.simulation,null,2));return '已请求下载 simulation.json'})
    $('publish').onclick=run(async()=>{await api('publish');await load(model.map_id,selected()?.id);return '已发布，已有场景保留原版本'})
    $('undo').onclick=run(async()=>{await api('revert',{target:model.revision-1});await load(model.map_id,selected()?.id,true)})
    $('copies').onchange=run(()=>load($('copies').value,null,true))
    $('roads').onchange=()=>select($('roads').value)
    $('fit').onclick=()=>model&&fit()
    $('save').onclick=run(()=>{
      const properties=Object.fromEntries(fields.map(k=>[k,$(k).valueAsNumber]))
      if(!Object.values(properties).every(Number.isFinite))throw Error('请补全道路数值')
      const value=$('mark').value
      const other=selected().markings.slice(1)
      const simulation=value===(selected().markings[0]||'')?{}:{markings:value||other.length?[value||'none',...other]:[]}
      return edit({op:'edit',id:selected().id,properties,simulation})
    })
    $('drop').onclick=run(()=>edit({op:'drop',id:selected().id}))
    for(const btn of box.querySelectorAll('[data-tool]'))btn.onclick=()=>choose(btn.dataset.tool)
    const position=e=>{
      const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(board.getScreenCTM().inverse())
      return [p.x,-p.y]
    }
    board.onwheel=e=>{
      e.preventDefault()
      if(!model||drag)return
      const [x,y]=position(e),scale=Math.max(.0001,Math.min(1000,view[2]*Math.exp(e.deltaY*.001)))/view[2]
      view=[x+(view[0]-x)*scale,y+(view[1]-y)*scale,view[2]*scale]
      render()
    }
    board.onpointerdown=e=>{
      if(!model||busy||e.button!==0)return
      const {node,edge,control}=e.target.dataset
      board.focus()
      board.setPointerCapture(e.pointerId)
      drag={node,edge,control,x:e.clientX,y:e.clientY,view}
    }
    board.onpointermove=e=>{
      if(!drag||tool!=='select'||drag.node||drag.control!=null||drag.edge)return
      const [x,y,k]=drag.view
      view=[x-(e.clientX-drag.x)*k,y+(e.clientY-drag.y)*k,k];frame()
    }
    board.onpointercancel=()=>{drag=null}
    board.onpointerup=run(e=>{
      if(!drag)return '请选择道路'
      const {node,edge,control,x,y}=drag
      drag=null
      const pt=position(e).map(n=>+n.toFixed(4))
      if(tool==='select'){
        if(Math.hypot(x-e.clientX,y-e.clientY)>2){
          if(node)return edit({op:'move_node',id:node,point:[...pt,model.nodes[node][2]]})
          if(control!=null){
            const road=selected(),controls=road.points.slice(1,-1)
            controls[control]=[...pt,controls[control][2]]
            return edit({op:'edit',id:road.id,controls})
          }
        }
        if(edge)select(edge)
        return selected()?.id||'请选择道路'
      }
      pick.push({node,pt:node?model.nodes[node]:pt});render()
      if(pick.length!==({line:2,arc:3,bezier:4})[tool])return '已选 '+pick.length+' 个点'
      const a=pick[0],b=pick.at(-1),id='l_'+token().slice(0,8)
      const command={op:'draw',shape:tool,id,start:a.node||id+'_a',end:b.node||id+'_b',
        a:a.pt,b:b.pt,via:pick[1].pt,controls:pick.slice(1,-1).map(p=>p.pt),
        width:$('lanewidth').valueAsNumber||3,speed:$('maxspeed').valueAsNumber||1.5,direct:$('direct').valueAsNumber||108}
      pick=[]
      return edit(command)
    })
    const addBuilding=run(()=>{
      if(pick.length<3)throw Error('建筑至少需要三个点')
      return edit({op:'building',id:'building_'+token().slice(0,8),solid:false,outline:pick.map(p=>p.pt)})
    })
    $('finish').onclick=addBuilding
    $('yard').onclick=run(async()=>{
      const defaults=(await api('yard_defaults')).parameters
      const panel=document.createElement('dialog')
      panel.className='map-versions'
      panel.innerHTML=`<header><b>综合测试场 · 新建独立副本</b><button id="cancelYard">取消</button></header>
        <div class="version-body"><div></div><div></div></div>
        <footer><output>长度单位为米，角度单位为度</output><button id="generate" class="primary">生成园区</button></footer>`
      box.append(panel)
      const labels={straight:'静障直道长度',lane_width:'单车道宽度',lanes:'车道数',bend_radius:'东北弯道半径',
        bend_degrees:'首段弯道角度',entrance:'窄道入口宽度',channel:'内部通道宽度',taper:'渐变段长度',cross_degrees:'路口交角',
        turn_radius:'转弯半径',dock_offset:'月台边缘距离',dock_width:'靠台通道宽度',door_width:'门洞宽度',door_depth:'门洞深度'}
      const fields={}
      Object.entries(labels).forEach(([name,title],i)=>{
        const lbl=document.createElement('label'),field=document.createElement('input')
        field.type='number';field.step=name==='lanes'?'1':'any';field.min='0'
        field.value=model?.yard?.parameters?.[name]??defaults[name]
        field.id='yard-'+name;fields[name]=field
        lbl.append(title,field)
        panel.querySelectorAll('.version-body>div')[i%2].append(lbl)
      })
      panel.onclose=()=>panel.remove()
      $('cancelYard').onclick=()=>panel.close()
      $('generate').onclick=run(async()=>{
        const parameters=Object.fromEntries(Object.entries(fields).map(([k,field])=>[k,field.valueAsNumber]))
        try{
          const result=await api('yard',{map_id:token(),revision:0,name:'综合测试场 '+parameters.channel+' m',parameters})
          panel.close()
          await load(result.map_id,'static',true)
          return '已生成九区连通路网，过渡段宽度与借道权限需另核对'
        }catch(e){panel.querySelector('output').textContent=e.message;throw e}
      })
      panel.showModal()
      return '生成操作将保留原图'
    })
    $('versions').onclick=run(async()=>{
      if(!model)throw Error('请先导入地图')
      const panel=document.createElement('dialog')
      panel.className='map-versions'
      panel.innerHTML=`
        <header><b>地图版本与场景</b><button id="back">返回地图</button></header>
        <div class="version-body"><div>
          <b>与当前地图相比</b> <select id="base" aria-label="旧版"></select>
          <div id="delta"></div>
          <b>在最新发布版新建场景</b>
          <label>场景名 <input id="sceneName" maxlength="80" placeholder="输入名称"></label>
          <label>所属测试区 <select id="sceneZone"></select></label>
          <label>起点道路 <select id="origin"></select></label>
          <label>起点纵距 m <input type="number" id="from" min="0" value="10"></label>
          <label>终点道路 <select id="destination"></select></label>
          <label>终点纵距 m <input type="number" id="to" min="0" value="30"></label>
          <button id="createScene">创建场景</button>
        </div><div>
          <b id="target"></b><div id="refs"></div>
          <button id="preview">预览更新</button> <button id="upgrade" class="primary" disabled>更新所选场景</button>
          <div id="proposal"></div>
        </div></div><footer><output id="notice"></output></footer>`
      box.append(panel)
      panel.onclose=()=>panel.remove()
      $('back').onclick=()=>panel.close()
      panel.showModal()
      let scenes,previewed=null,zoneRevision,resolutions={}
      async function areas(){
        const data=await api('zones')
        zoneRevision=data.revision
        $('sceneZone').replaceChildren(new Option('全景',''),...data.zones.map(z=>new Option(z.name,z.id)))
        $('sceneZone').value=window.t100Zones.current(data.scope)
      }
      function act(fn){
        return async()=>{
          if(panel.hasAttribute('aria-busy'))return
          panel.setAttribute('aria-busy','true')
          const notice=$('notice')
          notice.className='';notice.textContent='正在检查…'
          try{notice.textContent=await fn()||''}
          catch(e){notice.textContent=e.message;notice.className='warn'}
          finally{panel.removeAttribute('aria-busy')}
        }
      }
      function reset(){
        previewed=null;$('upgrade').disabled=true;$('proposal').textContent=''
      }
      function showRefs(list){
        reset()
        resolutions={}
        scenes=list
        $('refs').replaceChildren()
        for(const scene of scenes){
          const row=document.createElement('div'),title=document.createElement('label')
          const check=document.createElement('input')
          check.type='checkbox';check.value=scene.scene_id;check.disabled=!!scene.error||scene.scene_id===current()
          title.append(check,scene.name+' · v'+scene.map_revision)
          row.append(title)
          if(check.disabled)row.append(scene.error||'请先切换到其他场景，避免覆盖已打开的内容')
          for(const [key,item] of Object.entries(scene.objects)){
            const label=document.createElement('label'),mode=document.createElement('select')
            mode.append(new Option('道路相对','road'),new Option('世界坐标','world'))
            mode.value=item.mode;mode.disabled=check.disabled
            mode.dataset.key=key
            mode.onchange=()=>{check.checked=true}
            label.append(({start:'主车起点',goal:'终点'})[key]||key,mode)
            row.append(label)
          }
          $('refs').append(row)
        }
        if(!list.length)$('refs').textContent='还没有场景引用这份地图'
      }
      $('refs').onchange=reset
      async function loadRefs(){
        const refs=await api('references')
        const target=refs.published[0]
        $('target').textContent='引用场景 · '+refs.scenes.length+(target?'　更新至 v'+target:'　请先发布')
        $('createScene').disabled=!model.bundle_id
        if(!model.bundle_id)$('createScene').textContent='请先发布当前地图'
        showRefs(refs.scenes)
      }
      async function diff(){
        const base=Number($('base').value)
        const delta=await api('diff',{base})
        const descriptions=[]
        const labels={lanewidth:'车道宽度',maxspeed:'限速',direct:'方向',roadwidth:'总宽度'}
        for(const [kind,title] of [['roads','道路'],['buildings','建筑']]){
          const data=delta[kind]
          if(data.added.length)descriptions.push('新增'+title+' '+data.added.join('、'))
          if(data.removed.length)descriptions.push('删除'+title+' '+data.removed.join('、'))
          for(const [key,change] of Object.entries(data.changed)){
            for(const [field,pair] of Object.entries(change)){
              if(field==='properties'){
                const names=new Set([...Object.keys(pair.before),...Object.keys(pair.after)])
                for(const name of names)if(JSON.stringify(pair.before[name])!==JSON.stringify(pair.after[name]))
                  descriptions.push(key+' '+(labels[name]||name)+' '+JSON.stringify(pair.before[name])+' → '+JSON.stringify(pair.after[name]))
              }else descriptions.push(key+' '+({geometry:'线形',simulation:'补充配置',outline:'轮廓'}[field]||field)+' 已变化')
            }
          }
        }
        if(delta.changed_nodes.length)descriptions.push('节点变动 '+delta.changed_nodes.join('、'))
        if(delta.other_changes.length)descriptions.push('配置变动 '+delta.other_changes.join('、'))
        $('delta').textContent=descriptions.join('\n')||'未发现道路和建筑差异'
      }
      $('base').onchange=act(diff)
      function choices(){
        return Array.from($('refs').querySelectorAll('input:checked'),checkbox=>{
          const scene=scenes.find(s=>s.scene_id===Number(checkbox.value))
          const positions={}
          for(const select of checkbox.parentNode.parentNode.querySelectorAll('select')){
            const key=select.dataset.key
            if(select.value!==scene.objects[key].mode)positions[key]={mode:select.value}
          }
          return {scene_id:scene.scene_id,revision:scene.revision,ego_revision:scene.ego_revision||0,positions,
            business_revision:scene.business_revision||0,resolutions:resolutions[scene.scene_id]||{}}
        })
      }
      $('preview').onclick=act(async()=>{
        reset()
        const list=choices()
        const result=await api('preview_upgrade',{scenes:list})
        const errors=result.proposals.some(p=>p.conflicts.length)
        $('proposal').className=errors?'warn':''
        $('proposal').textContent=result.proposals.map(p=>p.scene.name+' · v'+p.scene.map_revision+' → v'+result.target+'\n'+
          (p.conflicts.length?p.conflicts.map(c=>c.object+' '+c.error):Object.entries(p.objects).map(([k,v])=>
            k+'  ('+v.pose.map(n=>n.toFixed(2)).join(', ')+')')).join('\n')).join('\n')
        for(const p of result.proposals)for(const c of p.conflicts.filter(x=>x.field)){
          const line=document.createElement('label'),decision=document.createElement('select')
          line.textContent=c.object+' · '+c.field+' · 原 '+JSON.stringify(c.old??'已删除')
          decision.add(new Option('请选择',''))
          if(c.field!=='*')decision.add(new Option('保留场景 '+JSON.stringify(c.scene),'scene'))
          decision.add(new Option('采用地图 '+JSON.stringify(c.map??'移除覆盖'),'map'))
          decision.onchange=()=>{
            const answers=resolutions[p.scene.scene_id]??={}
            ;(answers[c.object]??={})[c.field]=decision.value
          }
          line.append(decision);$('proposal').append(line)
        }
        if(errors)return '存在冲突，保留全部原版本。处理后重新预览'
        previewed=list;$('upgrade').disabled=false
        return '坐标为 x、y、朝向，单位为米和弧度'
      })
      $('upgrade').onclick=act(async()=>{
        if(!previewed||previewed.some(s=>s.scene_id===current()))throw Error('请重新预览')
        const result=await api('upgrade',{scenes:previewed})
        if(!result.applied)throw Error('出现新冲突，未更新场景，请重新预览')
        await loadRefs();await refresh()
        return '已更新 '+result.scenes.length+' 个场景，旧录制保留原图'
      })
      $('createScene').onclick=act(async()=>{
        const anchor=(kind,road,s)=>({kind,anchor:{road:$(road).value,s:$(s).valueAsNumber,d:0,relative_yaw:0}})
        const result=await api('new_scene',{name:$('sceneName').value,zone:$('sceneZone').value,zone_revision:zoneRevision,objects:{
          start:anchor('start','origin','from'),goal:anchor('goal','destination','to')}})
        await areas()
        await loadRefs();await refresh()
        return '已创建 '+result.name+'，可从场景列表打开'
      })
      for(const id of ['origin','destination']){
        $(id).replaceChildren(...model.roads.map(r=>new Option(r.id,r.id)))
        $(id).value=$('roads').value
      }
      await act(async()=>{
        const {versions}=await api('history')
        if(versions.some(v=>v.bundle_id))await areas()
        $('base').replaceChildren(...versions.map(v=>new Option('v'+v.revision+(v.bundle_id?' · 已发布':''),v.revision)))
        $('base').value=versions.slice(1).find(v=>v.bundle_id)?.revision||versions.at(-1).revision
        await diff();await loadRefs()
        return '未选场景继续使用原版'
      })()
      return '已打开版本管理'
    })
    box.onkeydown=e=>{
      e.stopPropagation()
      if(e.key==='Escape'&&tool!=='select'){e.preventDefault();choose('select')}
      if(e.key==='Enter'&&tool==='building'){e.preventDefault();addBuilding()}
    }
    const resize=new ResizeObserver(render)
    box.onclose=()=>{resize.disconnect();box.remove()}
    $('close').onclick=()=>box.close()
    box.showModal()
    resize.observe(board)
    choose(tool)
    run(()=>load(null,null,true))()
  }
  window.t100MapEditor={open}
})()
