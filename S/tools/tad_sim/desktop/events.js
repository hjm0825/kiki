// One event program for both editors. Execution views only consume the selected recorded frame.
window.t100Events=(()=>{
  const entries=Object.entries,keys=Object.keys,copy=v=>JSON.parse(JSON.stringify(v))
  const kinds={time:'仿真时间',distance:'相对距离',line:'经过触发线',region:'进出区域',speed:'车辆速度',
    state:'车辆状态',complete:'事件完成',manual:'人工触发',all:'全部满足',any:'任一满足'}
  const operations={add:'放置路障',move:'移动路障',remove:'撤除路障',velocity:'脚本调速',permit:'区域许可',perception:'感知干预',weather:'天气调整'}
  const actors={ego:'主车',vehicle:'车辆',pedestrian:'行人',static:'静物'}
  const element=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n}
  const fresh=(type='time')=>({type,...({time:{ms:1000},state:{hold_ms:3000,value:.05},
    distance:{value:15,points:[]},region:{edge:'enter',points:[]},speed:{value:1,compare:'ge'},
    complete:{event:''},line:{points:[]},all:{items:[]},any:{items:[]}}[type]||{})})
  const command=(op,id=1)=>op==='permit'?{op,target:'',mode:'once'}:op==='velocity'?{op,actor:null,speed:1.5}:
    op==='weather'?{op,action:'set',values:{rain_mmh:30,visibility_m:120,sun_lux:5000},duration_ms:10000}:
    op==='perception'?{op,ego:'Ego_001',action:'interrupt'}:
    {op,id,...(op==='remove'?{}:{x:0,y:0,yaw:0}),...(op==='add'?{length:2,width:2,height:1}:{})}
  const action=()=>({command:command('add')})
  function unique(obj,prefix){let i=1;while(Object.hasOwn(obj,prefix+i))i++;return prefix+i}
  const activeColor={触发:'#ffd286',计时:'#ffd286',执行中:'#4ee3ee',已完成:'#76e2af',失败:'#ff8c78',阻断:'#ff8c78'}
  function graph(e,record,ms){
    const nodes=new Map(),edges=[]
    function add(id,label,desc,col,row,detail={},status=''){
      nodes.set(id,{id,label,desc,x:26+col*187,y:28+row*94,...detail,status})
    }
    const triggered=record&&record.trigger_ms<=ms
    let line=0
    function condition(c,id,depth,parent){
      const children=(c.items||[]).map((item,i)=>condition(item,id+'.'+i,depth+1,c))
      const col=children.length?Math.max(...children.map(n=>n.col))+1:0
      const row=children.length?(children[0].row+children[children.length-1].row)/2:line++
      const desc=c.target||c.event||(c.type==='time'?c.ms+' ms':c.value!=null?c.value+(c.type==='distance'?' m':' m/s'):'')
      add(id,kinds[c.type],desc,col,row,{c,parent},id==='c'&&triggered?'触发':'')
      for(const child of children)edges.push([child.id,id])
      return {col,row,id}
    }
    const root=condition(e.condition||{},'c',0)
    let start='c',base=root.col+1
    if(e.delay_ms){
      start='start'
      add(start,'事件延时',e.delay_ms+' ms',base++,root.row,{},triggered?(ms<record.trigger_ms+e.delay_ms?'计时':'已完成'):'')
      edges.push(['c',start])
    }
    const actions=e.actions||{},depths=new Map(),lanes=new Map(),visiting=new Set()
    function position(key){
      if(depths.has(key))return depths.get(key)
      if(visiting.has(key)||!Object.hasOwn(actions,key))return base
      visiting.add(key)
      const a=actions[key]
      const col=Math.max(base,...[...a.after||[],...a.wait||[]].map(k=>position(k)+1+(actions[k]?.until?1:0)))
      visiting.delete(key)
      const pos=col+(a.delay_ms?1:0)
      depths.set(key,pos)
      return pos
    }
    for(const [key,a] of entries(actions)){
      const r=triggered&&record.actions[key],id='a:'+key,col=position(key)
      const span=[col]
      if(a.delay_ms)span.push(col-1)
      if(a.until)span.push(col+1)
      const row=Math.max(...span.map(i=>lanes.get(i)||0))
      for(const i of span)lanes.set(i,row+1)
      const status=({sent:'执行中',done:'已完成',failed:'失败',blocked:'阻断'})[r?.status]||''
      add(id,key,operations[a.command?.op]||'待配置',col,row,{key,a,r},status)
      let first=id
      if(a.delay_ms){
        first='d:'+key
        add(first,'延时',a.delay_ms+' ms',col-1,row,{key,a,r},r?.sent_ms!=null?'已完成':
          r?.status==='waiting'&&r.requested_ms!=null&&ms>=r.requested_ms-a.delay_ms?'计时':'')
        edges.push([first,id])
      }
      if(a.until){
        add('u:'+key,'等待完成',kinds[a.until.type],col+1,row,{key,a,r,c:a.until},
          r?.status==='sent'?'执行中':status)
        edges.push([id,'u:'+key])
      }
      if(!a.after?.length&&!a.wait?.length)edges.push([start,first])
      for(const k of a.after||[])edges.push(['a:'+k,first,'下发'])
      for(const k of a.wait||[])edges.push([(actions[k]?.until?'u:':'a:')+k,first,'完成'])
    }
    // Keep long chains readable by putting the action sequence below the conditions.
    if(Math.max(0,...lanes.keys())>=4){
      for(const n of nodes.values())if(n.a){
        n.x-=base*187;n.y+=line*94
      }
    }
    for(const [id,point] of entries(e.layout||{})){
      if(!Array.isArray(point))continue
      const [x,y]=point
      const node=nodes.get(id)
      if(node&&Number.isFinite(x)&&Number.isFinite(y))Object.assign(node,{x,y})
    }
    return {nodes,edges}
  }

  let live=null,transfer=null
  async function open(request,scene,latest,locate){
    if(document.querySelector('#t100-event-panel'))return
    const readonly=!!latest
    if(!readonly&&!scene)throw Error('请先打开已保存的场景')
    const call=(action,args={})=>request('/api/v2/scenes',{action,scene_id:scene,...args})
    const src=readonly?latest.record.snapshot?.business||{}:await call('elements')
    const rows=src.elements||{},people=src.actors||[],draft=copy(src.draft||{})
    draft.events??={}
    if(readonly)Object.assign(draft.events,latest.packet.frame?.world?.event_overrides||{})
    const panel=element('dialog')
    panel.id='t100-event-panel'
    panel.classList.toggle('trace',readonly)
    panel.innerHTML='<header><strong></strong></header><main><nav></nav><svg xmlns="http://www.w3.org/2000/svg"></svg><aside></aside></main><footer><output></output></footer>'
    const find=s=>panel.querySelector(s),svg=find('svg'),nav=find('nav'),aside=find('aside'),head=find('header')
    const tell=(text,bad=false)=>{find('output').textContent=text;find('output').className=bad?'bad':''}
    const guard=fn=>async()=>{try{await fn()}catch(err){tell(err.message,true)}}
    function button(parent,label,fn,id='',cls=''){
      const b=element('button',label)
      b.type='button';b.onclick=guard(fn);b.id=id;b.className=cls;parent.append(b)
      return b
    }
    let selected=keys(draft.events)[0]||'',focus='c',canvas=readonly,view,drag,pick,link,model
    if(locate&&Object.hasOwn(draft.events,locate))selected=locate
    let issues=src.issues||[],undo=[],redo=[],dirty=false,occurrence=null
    const current=()=>draft.events[selected]
    const state=()=>copy({events:draft.events,selected,focus})
    const change=(fn,before=state())=>{
      if(readonly)return
      fn();undo.push(before);if(undo.length>100)undo.shift()
      redo=[];dirty=true;issues=[];link=pick=null
      tell('尚未保存');render()
    }
    function restore(from,to){
      if(!from.length)return
      to.push(state())
      const old=from.pop()
      draft.events=old.events;selected=old.selected;focus=old.focus
      issues=[];dirty=true;link=pick=null;render(true);tell('尚未保存')
    }
    function select(id,node='c'){
      selected=id;focus=node;pick=link=null;occurrence=null;render(true)
    }
    function create(duplicate){
      const id=find('#name').value.trim()||unique(draft.events,'事件')
      if(!/^[\p{L}\p{N}_.-]{1,64}$/u.test(id)||id in draft.events||id==='prototype')throw Error('请输入未占用的事件编号')
      change(()=>{
        draft.events[id]=duplicate?copy(current()):{condition:fresh(),actions:{动作1:action()},limit:1}
        selected=id;focus='c'
      })
      fit()
    }
    async function check(save=false){
      panel.setAttribute('aria-busy','true')
      try{
        const data=await call(save?'save_elements':'check_elements',{draft,revision:src.revision,bundle:src.bundle})
        issues=data.issues
        if(save){dirty=false;src.revision=data.revision}
        render()
        tell((save?'已保存草稿 · ':'')+(issues.length?issues.length+' 项待修复，禁止运行':'逻辑检查通过'),!!issues.length)
      }finally{panel.removeAttribute('aria-busy')}
    }
    const tool=(label,id,fn)=>button(head,label,fn,id)
    const sendPermit=readonly&&tool('手动触发放行事件','send-permit',async()=>{
      const result=await latest.trigger(selected)
      tell('已受理 '+result.event+' · 请核对实际发送与应答')
    })
    if(!readonly){
      if(transfer){
        const source=transfer
        const load=tool('导入干预 · '+source.rows.length,'import-actions',()=>{
          if(src.bundle!==source.bundle)throw Error('干预记录与当前地图不同')
          change(()=>{
            for(const r of source.rows){
              selected=unique(draft.events,'干预'+r.effective_ms+'_')
              draft.events[selected]={condition:{type:'time',ms:r.effective_ms},limit:1,
                actions:{执行:{command:copy(r.command)}}}
            }
            focus='c'
          })
          load.disabled=true;transfer=null
          tell('已导入运行 '+source.run+' 的执行坐标。请核对对象编号、触发条件与顺序后保存。')
        })
        load.title='从 '+source.scene+' 的运行 '+source.run+' 复制已勾选的操作到当前编辑草稿'
      }
      tool('地图与属性','map',()=>{canvas=false;pick=link=null;render(true)})
      tool('节点画布','graph',()=>{canvas=true;pick=link=null;render(true)})
      tool('撤销','undo',()=>restore(undo,redo))
      tool('重做','redo',()=>restore(redo,undo))
      tool('自动排列','arrange',()=>{change(()=>delete current().layout);fit()})
      tool('逻辑检查','check',()=>check())
      tool('保存','save',()=>check(true))
    }
    tool('适应窗口','fit',()=>fit())
    tool('关闭','close',()=>{
      if(dirty&&find('#close').textContent==='关闭'){find('#close').textContent='放弃修改';return}
      panel.close()
    })
    function field(label,key,value,fn,options){
      const line=element('label',label),input=element(options?'select':'input')
      if(options){
        for(const [id,text] of entries(options))input.add(new Option(text,id))
        if(!Object.hasOwn(options,String(value)))input.add(new Option('缺失 · '+value,value))
      }else if(typeof value==='number'){input.type='number';input.step='any'}
      input.value=value??'';input.dataset.field=key
      input.onchange=guard(()=>{
        let v=input.value
        if(typeof value==='number'&&!options){
          if(!v.trim()||!Number.isFinite(+v)){input.value=value;throw Error('请输入有效数字')}
          v=+v
        }
        change(()=>fn(v))
      })
      line.append(input);aside.append(line)
    }
    function toggle(label,value,fn){
      const line=element('label'),input=element('input')
      input.type='checkbox';input.checked=value
      input.onchange=()=>change(()=>fn(input.checked))
      line.append(input,document.createTextNode(' '+label));aside.append(line)
    }
    function chooseActor(obj){
      const list=Object.fromEntries(people.filter(o=>obj.op!=='velocity'||['vehicle','pedestrian'].includes(o.kind))
        .map(o=>[o.id,actors[o.kind]+' '+(o.native_id??'')]))
      if(obj.op==='velocity')list['']='请选择对象'
      field('关联对象','actor',obj.actor??(obj.op?'':'ego'),v=>obj.actor=v==='ego'?v:v?+v:null,list)
      button(aside,'地图选对象',()=>picking('actor',obj))
    }
    function picking(type,obj){
      canvas=false;link=null;pick={type,obj,points:[]};render(true)
      tell(({actor:'点击路线起点标记选择对象',target:'点击地图上的业务元素',line:'点击触发线的两个端点',
        region:'依次点击区域顶点，右键完成',distance:'点击地图选择目标位置',place:'点击地图设置路障中心'})[type]+' · Esc 取消')
    }
    function editCondition(c){
      if(c.clearance){
        const cfg=c.clearance
        aside.append(element('strong','起步后接近路障 '+cfg.barrier.id+' 并停稳'))
        field('后轴至近端 m','approach_m',cfg.approach_m,v=>cfg.approach_m=v)
        field('实速绝对值上限 m/s','value',c.value,v=>c.value=v)
        field('连续低速确认 ms','hold_ms',c.hold_ms,v=>c.hold_ms=v)
        field('确认后等待 ms','wait_ms',cfg.wait_ms,v=>cfg.wait_ms=v)
        return
      }
      field('条件类型','type',c.type,t=>{
        for(const k of keys(c))delete c[k]
        Object.assign(c,fresh(t))
        if(c.items)c.items.push(fresh())
      },kinds)
      if(c.items){
        button(aside,'添加子条件',()=>change(()=>c.items.push(fresh())))
      }else if(c.type==='time')field('仿真时刻 ms','ms',c.ms,v=>c.ms=v)
      else if(c.type==='complete'){
        const opts=Object.fromEntries(keys(draft.events).map(k=>[k,k]))
        field('前置事件','event',c.event,v=>c.event=v,{'':'请选择事件',...opts})
      }else if(c.type!=='manual')chooseActor(c)
      if(['distance','region','line'].includes(c.type)){
        const opts=Object.fromEntries(entries(rows).filter(([,r])=>c.type==='distance'||
          (c.type==='line'?['trigger','stop_line','dock'].includes(r.kind):['traffic','obs_check','speed','no_bypass','location'].includes(r.kind))).map(([k])=>[k,k]))
        field('业务元素','target',c.target||'',v=>{if(v)c.target=v;else delete c.target},{'':'地图坐标',...opts})
        button(aside,'地图选元素',()=>picking('target',c))
        button(aside,'绘制位置',()=>picking(c.type,c))
        if(!c.target)aside.append(element('small',(c.points||[]).map(p=>p.map(x=>x.toFixed(2)).join(', ')).join(' / ')||'尚未指定位置'))
      }
      if(c.type==='region')field('区域关系','edge',c.edge,v=>c.edge=v,{enter:'进入',exit:'离开',inside:'位于区内'})
      if(['distance','speed','state'].includes(c.type)){
        field('比较','compare',c.compare||'le',v=>c.compare=v,{le:'不超过',ge:'至少'})
        field(c.type==='distance'?'距离 m':'实速绝对值 m/s','value',c.value,v=>c.value=v)
        if(c.type==='distance')toggle('正在接近',c.approaching,v=>c.approaching=v)
      }
      field('持续满足 ms','hold_ms',c.hold_ms||0,v=>c.hold_ms=v)
    }
    function editAction(a,key){
      const cmd=a.command
      if(cmd.kind)aside.append(element('b','临时'+actors[cmd.kind]+' · '+({add:'加入',move:'移动',remove:'移除',script:'脚本'}[cmd.op])))
      else field('执行动作','op',cmd.op,v=>{a.command=command(v,cmd.id);if(['permit','weather'].includes(v))delete a.until},operations)
      if(cmd.op==='permit'){
        const areas=entries(rows).filter(([,r])=>r.kind==='traffic'&&r.enabled!==false)
        field('目标区域','target',cmd.target,v=>cmd.target=v,{'':'请选择区域',...Object.fromEntries(
          areas.map(([k,r])=>[k,k+' · s_'+r.zone]))})
        field('发送方式','mode',cmd.mode||'once',mode=>{
          a.command={op:'permit',target:cmd.target,mode}
          if(['periodic','count','reply'].includes(mode))a.command.interval_ms=100
          if(mode==='periodic')a.command.duration_ms=1000
          if(mode==='count')a.command.count=3
          delete a.until
        },{once:'单发',none:'不发送',periodic:'周期',count:'限次',reply:'至对应回显'})
        for(const [k,label] of entries({interval_ms:'间隔 ms',duration_ms:'持续 ms',count:'总次数'})){
          if(k in cmd)field(label,k,cmd[k],v=>cmd[k]=v)
        }
        if(cmd.mode!=='none'){
          if(cmd.mode==='once'&&cmd.send_zone==null){
            toggle('重播旧许可原文',cmd.replay_seq!=null,v=>{if(v)cmd.replay_seq=1;else delete cmd.replay_seq})
            if(cmd.replay_seq!=null)field('原文序号','replay_seq',cmd.replay_seq,v=>cmd.replay_seq=v)
          }
          if(cmd.replay_seq==null){
            toggle('指定发送编号',cmd.send_zone!=null,v=>{if(v)cmd.send_zone=rows[cmd.target]?.zone??0;else delete cmd.send_zone})
            if(cmd.send_zone!=null)field('发送编号','send_zone',cmd.send_zone,v=>cmd.send_zone=v)
          }
          toggle('标记过期时刻',cmd.metadata?.expires_ms!=null,v=>{
            if(v)(cmd.metadata??={}).expires_ms=0
            else delete cmd.metadata.expires_ms
          })
          if(cmd.metadata?.expires_ms!=null)field('过期仿真 ms','expires_ms',cmd.metadata.expires_ms,v=>cmd.metadata.expires_ms=v)
        }
        aside.append(element('small','P1 仅识别区域编号。访问与有效期由 S 记录。完成表示发送流程结束。'))
      }else if(cmd.op==='weather'){
        field('天气来源','action',cmd.action,v=>a.command=v==='set'?command('weather'):{op:'weather',action:v},
          {set:'S 模拟',native:'恢复原生读回'})
        if(cmd.action==='set'){
          for(const [k,label] of entries({rain_mmh:'降雨 mm/h',visibility_m:'能见度 m',sun_lux:'照度 lx'}))
            field(label,k,cmd.values[k],v=>cmd.values[k]=v)
          field('渐变 ms','duration_ms',cmd.duration_ms,v=>cmd.duration_ms=v)
        }
        aside.append(element('small','仅驱动已开启的影响。渐变按 50 ms 步进，到达目标后保持至下次调整。原生天气独立记录。'))
      }else if(cmd.op==='perception'){
        field('Ego_001 感知','action',cmd.action,action=>{
          a.command={...command('perception'),action}
          if(action==='perturb')a.command.values={miss_rate:1}
        },{interrupt:'断流',recover:'恢复场景配置',perturb:'模拟扰动'})
        if(cmd.action==='perturb'){
          toggle('指定对象漏检',cmd.target_id!=null,v=>{
            if(v){cmd.target_id=1;cmd.values={miss_rate:1}}else delete cmd.target_id
          })
          if(cmd.target_id!=null)field('完整对象编号','target_id',cmd.target_id,v=>cmd.target_id=v)
          for(const [k,name] of entries({miss_rate:'漏检率 0–1',noise_m:'位置标准差 m',false_rate:'误检率 0–1',
            delay_ms:'感知延迟 ms',seed:'随机种子'})){
            if(cmd.target_id!=null&&!['miss_rate','seed'].includes(k))continue
            toggle(name, k in cmd.values,v=>{if(v)cmd.values[k]=0;else delete cmd.values[k]})
            if(k in cmd.values)field(name,k,cmd.values[k],v=>cmd.values[k]=v)
          }
        }
        if(cmd.action!=='recover'){
          toggle('按更新周期恢复',cmd.frames!=null,v=>{if(v)cmd.frames=1;else delete cmd.frames})
          if(cmd.frames!=null)field('更新周期数','frames',cmd.frames,v=>cmd.frames=v)
        }
        aside.append(element('small','完成表示 S 已应用配置。实际采样、交付与算法接收分别核对。'))
      }else if(cmd.op==='velocity'){
        chooseActor(cmd)
        field('脚本速度 m/s','speed',cmd.speed,v=>cmd.speed=v)
        aside.append(element('small','动态调速仅作草稿。原生脚本在场景中配置。'))
      }else{
        field(cmd.kind?'脚本编号':'路障编号','id',cmd.id,v=>cmd.id=v)
        if(cmd.kind&&'speed' in cmd)field('速度 m/s','speed',cmd.speed,v=>cmd.speed=v)
        if(cmd.kind&&cmd.route)cmd.route.forEach((pt,i)=>pt.forEach((v,j)=>
          field('目标 '+(i+1)+' · '+(j?'Y':'X'),'pt'+i+'_'+j,v,n=>pt[j]=n)))
        if(cmd.op!=='remove'){
          if('x' in cmd)button(aside,'地图放置',()=>picking('place',cmd))
          for(const [k,label] of entries({x:'中心 X · m',y:'中心 Y · m',yaw:'朝向 rad',length:'长 m',width:'宽 m',height:'高 m'})){
            if(k in cmd)field(label,k,cmd[k],v=>cmd[k]=v)
          }
        }
      }
      field('前置满足后延时 ms','delay_ms',a.delay_ms||0,v=>a.delay_ms=v)
      if(!['permit','weather'].includes(cmd.op)||cmd.mode==='periodic')
        toggle(cmd.op==='permit'?'设置停止条件':'等待指定结果',!!a.until,v=>{if(v)a.until=fresh('region');else delete a.until})
      toggle('设置反馈超时',a.timeout_ms!=null,v=>{if(v)a.timeout_ms=5000;else delete a.timeout_ms})
      if(a.timeout_ms!=null)field('超时 ms','timeout_ms',a.timeout_ms,v=>a.timeout_ms=v)
      aside.append(element('b','动作依赖 · 无依赖时并行'))
      for(const k of keys(current().actions)){
        if(k===key)continue
        field(k,'dep-'+k,a.after?.includes(k)?'after':a.wait?.includes(k)?'wait':'',v=>dependency(k,a,v),
          {'':'无','after':'下发后','wait':'完成后'})
      }
      button(aside,'删除动作',()=>change(()=>{
        delete current().actions[key]
        for(const other of Object.values(current().actions))dependency(key,other,'')
        focus='c'
      }))
    }
    function dependency(key,dest,type){
      for(const t of ['after','wait']){
        if(dest[t])dest[t]=dest[t].filter(k=>k!==key)
        if(t===type)(dest[t]??=[]).push(key)
      }
    }
    function connect(node){
      const src=model.nodes.get(link.id)
      if(!src||!node.a||node.key===src.key)throw Error('请选择另一动作节点')
      change(()=>{
        if(src.c)node.a.until=copy(src.c)
        else dependency(src.key,node.a,link.type)
        focus='a:'+node.key
      })
    }
    function addAction(){
      change(()=>{
        const obj=current().actions??={},key=unique(obj,'动作')
        obj[key]=action();focus='a:'+key
      })
    }
    function library(e,n){
      nav.append(element('hr'),element('b','节点库'))
      button(nav,'触发条件',()=>change(()=>{
        if(!e.condition.items)e.condition={type:'all',items:[e.condition]}
        e.condition.items.push(fresh());focus='c.'+(e.condition.items.length-1)
      }))
      for(const t of ['all','any'])button(nav,t==='all'?'与':'或',()=>change(()=>{
        const c=n?.c||e.condition
        const old=copy(c)
        for(const k of keys(c))delete c[k]
        Object.assign(c,{type:t,items:[old,fresh()]})
      }))
      button(nav,'动作',addAction)
      button(nav,'延时',()=>change(()=>{
        if(n?.a){n.a.delay_ms=2000;focus='d:'+n.key}
        else{e.delay_ms=2000;focus='start'}
      }))
      button(nav,'等待完成',()=>change(()=>{
        if(!n?.a)throw Error('请先选择动作节点')
        if(n.a.command.op==='weather')throw Error('天气动作自动等待渐变结束')
        n.a.until??=fresh('region');focus='u:'+n.key
      }))
      if(!canvas)return
      nav.append(element('hr'),element('b','连接到动作'))
      for(const [type,label] of entries(n?.c?{until:'复制为完成条件'}:n?.a?{after:'下发后连接',wait:'完成后连接'}:{})){
        button(nav,label,()=>{link={id:focus,type};tell('点击目标动作 · Esc 取消')})
      }
      nav.append(element('small','拖动节点排版，拖动空白处平移，滚轮缩放。触发条件适用于所有并行动作。'))
    }
    function details(e,n,record){
      aside.append(element('b',selected+' · '+(e.enabled===false?'已禁用':readonly?'执行记录':'事件属性')))
      if(readonly){
        const f=latest.packet.frame,p=f.world?.permits
        const manual=c=>c?.type==='manual'||c?.items?.some(manual)
        const permits=Object.values(e.actions||{}).filter(a=>a.command?.op==='permit')
        sendPermit.hidden=!(permits.length&&e.enabled!==false&&manual(e.condition)&&latest.trigger)
        for(const a of permits){
          const id=a.command.target,v=p?.visits[id]
          if(!v)continue
          aside.append(element('div',id+' · '+(v.inside?'区内':'区外')+' · 访问 '+v.visit),
            element('div','入口 '+(v.entry??'未确认')+' · 配置停车点 '+(v.stop??'未匹配')))
        }
        if(permits.length&&p){
          const s=p.last_send,r=p.last_reply,nav=f.navigation?.latest
          const check=f.navigation?.last_check
          if(check)aside.append(element('div','P1 日志 · '+(check.kind==='allow'?'允许通行':'等待许可')+' · '+check.read_ms+' ms 读取'))
          const states=['定位异常','行驶状态','暂停','初始','障碍','区域等待','定位等待','导航暂停','避障','交叉检查']
          aside.append(element('small',s?'最近发送 #'+s.seq+' · s_'+s.raw.point.x+' · '+s.sent_ms+' ms':'尚未发送'),
            element('small',r?'最近回显 '+(r.seq?'#'+r.seq:'无法唯一关联')+' · '+r.observed_ms+' ms':'尚无回显'),
            element('div',nav?'P1 '+(states[nav.run_state]||nav.run_state)+' · '+nav.observed_ms+' ms':'缺少 P1 状态'),
            element('div','实速 '+f.speed.toFixed(3)+' m/s'),
            element('small','回显仅证编号匹配。P1 单一状态可能遮蔽其他停因。'))
        }
        aside.append(element('small',record?'第 '+record.occurrence+' 次 · '+record.trigger_ms+' ms 触发':'此帧无触发记录'))
        if(n?.r){
          const r=n.r
          for(const [k,name] of entries({requested_ms:'计划',sent_ms:'下发',effective_ms:'生效',observed_ms:'首次观测',completed_ms:'完成'})){
            aside.append(element('div',name+'　'+(r[k]==null?'未确认':r[k]+' ms')))
          }
          aside.append(element('small',r.error||r.waiting_for||''))
        }
      }else{
        field('触发次数上限','limit',e.limit??1,v=>e.limit=v)
        field('触发后延时 ms','event-delay',e.delay_ms||0,v=>e.delay_ms=v)
        for(const k of keys(draft.events))if(k!==selected){
          toggle('依赖事件 '+k,e.requires?.includes(k),v=>{
            e.requires=(e.requires||[]).filter(key=>key!==k)
            if(v)e.requires.push(k)
          })
        }
      }
      aside.append(element('hr'),element('b','节点与关联对象'))
      for(const [id,item] of model.nodes){
        const obj=item.c||item.a?.command
        const target=obj?.target??obj?.actor??obj?.id
        const b=button(aside,item.label+(target!=null?' · '+target:''),()=>activate(id,true),'','row'+(id===focus?' chosen':''))
        b.dataset.item=id
      }
      if(readonly||!n)return
      aside.append(element('hr'),element('b',n.label))
      if(n.c){
        editCondition(n.c)
        if(n.parent)button(aside,'删除条件',()=>change(()=>{
          n.parent.items.splice(n.parent.items.indexOf(n.c),1);focus='c'
        }))
        else if(n.a)button(aside,'取消等待',()=>change(()=>{delete n.a.until;focus='a:'+n.key}))
      }else if(n.a)editAction(n.a,n.key)
    }
    function activate(id,center=false){
      if(link)return guard(()=>connect(model.nodes.get(id)))()
      focus=id;render()
      const n=model.nodes.get(id)
      if(center&&canvas&&n&&(Math.abs(n.x+72-view.x)+72>svg.clientWidth*view.m/2||
         Math.abs(n.y+31-view.y)+31>svg.clientHeight*view.m/2)){
        view.x=n.x+72;view.y=n.y+31;paint()
      }
      if(center&&!canvas&&n){
        const pts=geometry(n)
        if(pts.length)extent(pts)
      }
    }
    function recorded(){
      const world=latest?.packet.frame?.world
      if(!world)return []
      const all=(world.events||[]).filter(r=>r.event===selected)
      const last=world.latest_events?.[selected]
      if(last&&!all.some(r=>r.occurrence===last.occurrence))all.push(last)
      return all.sort((a,b)=>b.occurrence-a.occurrence)
    }
    function render(reset=false){
      if(sendPermit)sendPermit.hidden=true
      const e=current(),ms=latest?.packet.sample_ms
      const records=recorded(),record=records.find(r=>r.occurrence===occurrence)||records[0]
      const scroll=aside.scrollTop,navScroll=nav.scrollTop
      find('strong').textContent=readonly?'执行节点 · '+ms+' ms':'场景事件 · v'+src.revision
      nav.replaceChildren();aside.replaceChildren()
      if(!readonly){
        find('#undo').disabled=!undo.length;find('#redo').disabled=!redo.length
        find('#arrange').disabled=!canvas||!e
        for(const id of ['graph','map'])find('#'+id).classList.toggle('chosen',canvas===(id==='graph'))
        const name=element('input');name.id='name';name.placeholder='新编号 · 可自动生成'
        nav.append(name)
        button(nav,'新增',()=>create(false),'new')
        if(e)button(nav,'复制',()=>create(true),'copy')
      }
      nav.append(element('b','场景事件 · '+keys(draft.events).length))
      for(const [id,item] of entries(draft.events)){
        button(nav,(item.enabled===false?'○ ':'● ')+id,()=>select(id),'','row'+(id===selected?' chosen':'')).dataset.event=id
      }
      if(readonly&&records.length>1)for(const r of records){
        button(nav,'第 '+r.occurrence+' 次',()=>{occurrence=r.occurrence;render()})
      }
      model=graph(e||{},record,ms)
      if(e){
        if(!model.nodes.has(focus))focus='c'
        const n=model.nodes.get(focus)
        if(!readonly){
          button(nav,e.enabled===false?'启用':'禁用',()=>change(()=>e.enabled=e.enabled===false),'toggle')
          button(nav,'删除',()=>change(()=>{
            delete draft.events[selected];selected=keys(draft.events)[0]||'';focus='c'
          }),'delete')
          library(e,n)
        }
        details(e,n,record)
      }else{
        aside.append(element('small',readonly?'该录制没有场景事件程序':'新建事件后选择触发条件与动作'))
      }
      if(!readonly){
        for(const p of issues)button(nav,p.object+' · '+p.error,()=>{
          if(p.object.startsWith('event/'))select(p.object.slice(6))
          else tell('请在业务元素中检查 '+p.object,true)
        },'','bad row')
      }else tell('黄色 · 已触发或计时　青色 · 执行中　绿色 · 已完成　红色 · 失败或阻断　灰色 · 未执行或缺记录')
      if(!reset){aside.scrollTop=scroll;nav.scrollTop=navScroll}
      if(!view||reset)fit();else paint()
    }
    function geometry(n){
      const c=n.c||n.a?.command
      if(!c)return []
      if(c.target)return rows[c.target]?.points||[]
      if(c.points)return c.points
      if(c.x!=null)return [[c.x,c.y]]
      return people.filter(o=>o.id===c.actor&&o.xy).map(o=>o.xy)
    }
    function extent(pts){
      let l=Infinity,t=Infinity,r=-Infinity,b=-Infinity
      for(const [x,y] of pts){l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y)}
      if(!pts.length){l=t=0;r=b=1}
      view={x:(l+r)/2,y:(b+t)/2,m:Math.max(canvas ? .78 : .06,1.15*(r-l)/(svg.clientWidth||1),1.15*(b-t)/(svg.clientHeight||1))}
      paint()
    }
    function fit(){
      extent(canvas?[...model.nodes.values()].flatMap(n=>[[n.x,n.y],[n.x+144,n.y+62]]):
        [...Object.values(src.paths).flat(),...people.filter(o=>o.xy).map(o=>o.xy)])
    }
    function shape(tag,attrs,text,parent=svg){
      const n=document.createElementNS(svg.namespaceURI,tag)
      for(const [k,v] of entries(attrs))n.setAttribute(k,v)
      if(text!=null)n.textContent=text
      parent.append(n);return n
    }
    function paint(){
      if(!view)return
      const {x,y,m}=view,w=svg.clientWidth*m,h=svg.clientHeight*m
      svg.setAttribute('viewBox',[x-w/2,(canvas?y:-y)-h/2,w,h].join(' '))
      svg.replaceChildren()
      if(!canvas){drawMap(m);return}
      if(!current())return
      for(const [from,to,label] of model.edges){
        const a=model.nodes.get(from),b=model.nodes.get(to)
        if(!a||!b)continue
        if(!a.a&&b.a&&a.x>=b.x){
          const x=a.x+72,y=a.y+62,u=b.x+72,v=b.y,mid=v-20
          shape('path',{d:'M'+x+' '+y+'V'+mid+'H'+u+'V'+v,fill:'none',stroke:'#62869f','stroke-width':2})
          shape('path',{d:'M'+u+' '+v+'l-5 -8h10z',fill:'#62869f'})
          continue
        }
        const x=a.x+144,y=a.y+31,u=b.x,v=b.y+31,mid=(x+u)/2
        const stroke=label==='完成'?'#eebd72':'#62869f'
        shape('path',{d:'M'+x+' '+y+' C'+mid+' '+y+' '+mid+' '+v+' '+u+' '+v,fill:'none',stroke,'stroke-width':2})
        shape('path',{d:'M'+u+' '+v+'l-8 -5v10z',fill:stroke})
        if(label)shape('text',{x:mid-12,y:(y+v)/2-7,fill:stroke,'font-size':11},label)
      }
      for(const n of model.nodes.values()){
        const g=shape('g',{transform:'translate('+n.x+','+n.y+')','data-node':n.id,'data-status':n.status})
        const color=activeColor[n.status]||(n.id===focus?'#79d6ff':'#9bb5c9')
        shape('rect',{width:144,height:62,rx:7,fill:n.status?'#223b44':'#203041',stroke:color,
          'stroke-width':n.id===focus?3:1},null,g)
        shape('text',{x:10,y:24,fill:color,'font-size':14},String(n.label||'待配置').slice(0,9),g)
        shape('text',{x:10,y:46,fill:color,'font-size':12},n.status||String(n.desc||'').slice(0,10),g)
      }
    }
    const points=pts=>pts.map(([x,y])=>x+','+(-y)).join(' ')
    const path=readonly?'':Object.values(src.paths).filter(a=>a.length).map(a=>'M'+points(a)).join(' ')
    function drawMap(m){
      shape('path',{d:path,stroke:'#607388',fill:'none','stroke-width':Math.max(.2,2*m)})
      const active=new Set(),who=new Set()
      for(const n of model.nodes.values())if(current()){
        const c=n.c||n.a?.command
        if(!c)continue
        if(c.target)active.add(c.target)
        if(c.actor!=null)who.add(c.actor)
        const pts=geometry(n)
        if(c.target||!pts.length)continue
        const color=focus===n.id?'#ffd381':'#64e3cc'
        if(c.points)shape(c.type==='region'?'polygon':'polyline',{points:points(pts),stroke:color,fill:'none','stroke-width':3*m})
        for(const [x,y] of pts)shape('circle',{cx:x,cy:-y,r:5*m,fill:color,'data-node':n.id})
      }
      for(const [id,row] of entries(rows)){
        const color=active.has(id)?'#ffd381':'#56a2b4'
        const area=['traffic','obs_check','speed','no_bypass','location'].includes(row.kind)
        const attr={stroke:color,'stroke-width':3*m,'data-target':id}
        shape(area?'polygon':'polyline',{...attr,points:points(row.points||[]),fill:area?color+'38':'none'})
        for(const [x,y] of row.points||[])shape('circle',{...attr,cx:x,cy:-y,r:4*m,fill:color})
      }
      for(const o of people)if(o.xy){
        const [x,y]=o.xy,color=who.has(o.id)?'#ffd381':'#a1c3ec'
        shape('circle',{cx:x,cy:-y,r:7*m,stroke:color,fill:'#132636','stroke-width':3*m,'data-actor':o.id})
        shape('text',{x:x+10*m,y:-y-9*m,fill:color,'font-size':13*m},actors[o.kind]+(o.native_id??'')+' · 路线起点')
      }
      if(pick){
        shape('polyline',{points:points(pick.points),fill:'none',stroke:'#ffd381','stroke-width':2*m})
        for(const [x,y] of pick.points)shape('circle',{cx:x,cy:-y,r:m*4,fill:'#ffd381'})
      }
    }
    function locate(e){
      const r=svg.getBoundingClientRect()
      return [view.x+view.m*(e.clientX-r.left-r.width/2),view.y+view.m*(canvas?1:-1)*(e.clientY-r.top-r.height/2)]
    }
    function finishPoints(){
      if(pick.type==='region'&&pick.points.length<3){tell('请至少选择三个顶点',true);return}
      change(()=>{delete pick.obj.target;pick.obj.points=pick.points})
    }
    svg.oncontextmenu=e=>{e.preventDefault();if(pick?.type==='region')finishPoints()}
    svg.onwheel=e=>{
      e.preventDefault()
      const [x,y]=locate(e)
      view.m=Math.max(.001,Math.min(1e5,view.m*Math.exp(Math.sign(e.deltaY)*.18)))
      const [a,b]=locate(e)
      view.x+=x-a;view.y+=y-b;paint()
    }
    svg.onpointerdown=e=>{
      if(e.button!==0&&e.button!==1)return
      const {target,actor}=e.target.dataset,id=e.target.closest('[data-node]')?.dataset.node
      const [x,y]=locate(e)
      if(pick&&e.button===0){
        const {obj,type}=pick
        if(type==='actor'){
          if(actor==null||obj.op==='velocity'&&!people.some(o=>String(o.id)===actor&&['vehicle','pedestrian'].includes(o.kind))){
            tell('请选择有效的对象标记',true);return
          }
          change(()=>obj.actor=actor==='ego'?actor:+actor)
        }else if(type==='target'){
          if(!target){tell('请选择已有的业务元素',true);return}
          change(()=>{obj.target=target;delete obj.points})
        }else if(type==='place')change(()=>Object.assign(obj,{x,y}))
        else{
          pick.points.push([x,y])
          if(type==='distance'||(type==='line'&&pick.points.length===2))finishPoints()
          else paint()
        }
        return
      }
      if(id&&link){activate(id);return}
      if(id)activate(id)
      const node=canvas&&!readonly&&id?model.nodes.get(id):null
      drag={node,x:e.clientX,y:e.clientY,origin:{...(node||view)}}
      svg.setPointerCapture(e.pointerId)
    }
    svg.onpointermove=e=>{
      if(!drag)return
      const {origin,node}=drag,dx=(e.clientX-drag.x)*view.m,dy=(e.clientY-drag.y)*view.m
      if(node){node.x=origin.x+dx;node.y=origin.y+dy}
      else{view.x=origin.x-dx;view.y=origin.y+(canvas?-dy:dy)}
      paint()
    }
    svg.onpointerup=e=>{
      if(!drag)return
      const {node,origin}=drag
      if(node&&(node.x!==origin.x||node.y!==origin.y))change(()=>(current().layout??={})[node.id]=[node.x,node.y])
      drag=null
    }
    svg.onpointercancel=()=>{drag=null;render()}
    panel.onkeydown=e=>{
      e.stopPropagation()
      if(e.key==='Escape'&&(link||pick)){e.preventDefault();link=pick=null;tell('已取消');render()}
      else if(e.key==='Escape'&&readonly)panel.close()
    }
    panel.oncancel=e=>{e.preventDefault();find('#close').click()}
    const resize=new ResizeObserver(paint)
    panel.onclose=()=>{if(live?.panel===panel)live=null;resize.disconnect();panel.remove()}
    document.body.append(panel)
    if(readonly){
      live={panel,update:(packet,record,trigger)=>{
        if(record.run_id!==latest.record.run_id||record.request_id!==latest.record.request_id){panel.close();return}
        latest={packet,record,trigger}
        draft.events=copy({...src.draft?.events,...packet.frame?.world?.event_overrides})
        if(!current())selected=keys(draft.events)[0]||''
        render()
      }}
      panel.show()
    }else panel.showModal()
    resize.observe(svg);render(true)
    if(!readonly)tell(issues.length?'草稿有 '+issues.length+' 项待修复':'已读取保存的场景 · 对象标记为路线起点',!!issues.length)
  }
  return {open,trace:latest=>open(null,null,latest),frame:(...args)=>live?.update(...args),
    transfer:source=>{transfer=copy(source)},closeTrace:()=>live?.panel.close()}
})()
