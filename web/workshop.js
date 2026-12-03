import {svg,outline,$} from './map.js';
import {button,esc} from './ui.js';
const NS='http://www.w3.org/2000/svg';
const degrees=r=>r*180/Math.PI;
const nativeEdges=doc=>doc?.features.filter(f=>['LineString','MultiPoint'].includes(f.geometry.type)&&(!f.properties.linetype||f.properties.linetype==='normal')&&!f.properties.type)||[];
function sample(f) {
  const coordinates=f.geometry.coordinates.map(p=>p.slice(0,2));
  if(f.geometry.type!=='MultiPoint')return coordinates;
  return Array.from({length:65},(_,i)=>{
    const t=i/64;
    let level=coordinates;
    while(level.length>1)level=level.slice(1).map((p,j)=>p.map((v,k)=>level[j][k]*(1-t)+v*t));
    return level[0];
  });
}
function graphOf(source){
  const edges=nativeEdges(source).map(f=>{
    const p=f.properties,left=p.leftlanenum??0,right=p.rightlanenum??0,width=p.lanewidth??1.5;
    return {id:p.id,points:sample(f),left_width:(left+.5)*width,right_width:(right+.5)*width,direct:p.direct};
  });
  const nodes=(source?.features||[]).filter(f=>f.geometry.type==='Point').map(f=>({id:f.properties.id,x:f.geometry.coordinates[0],y:f.geometry.coordinates[1]}));
  return {edges,nodes};
}
function direction(raw) {
  if(raw===1||raw===2)return [1,-1];
  if(raw===3)return [1];
  if(raw===4)return [-1];
  const bits=raw-100;
  return bits>=0&&bits<=15?[...(bits&9?[1]:[]),...(bits&6?[-1]:[])]:[];
}
function bounds(graph,env=[],editor=false) {
  const points=graph.edges.flatMap(e=>editor?e.points:outline(e));
  for(const n of graph.nodes)points.push([n.x,n.y]);
  for(const o of env){const p=position(o);if(p)points.push([p.x,p.y]);}
  if(!points.length)return [-35,-20,70,40];
  let x=Infinity,y=Infinity,u=-Infinity,v=-Infinity;
  for(const [a,b] of points){x=Math.min(x,a);y=Math.min(y,b);u=Math.max(u,a);v=Math.max(v,b);}
  const maxHalf=graph.edges.reduce((maximum,e)=>Math.max(maximum,e.left_width||0,e.right_width||0),0);
  const pad=Math.max(editor?10*Math.ceil(maxHalf/10):3,Math.max(u-x,v-y)*.12);
  return [x-pad,-v-pad,Math.max(2,u-x)+2*pad,Math.max(2,v-y)+2*pad];
}
function position(o) {
  if(o.pose && Number.isFinite(o.pose.x))return o.pose;
  if(Array.isArray(o.pose_map_xy_yaw))return {x:o.pose_map_xy_yaw[0],y:o.pose_map_xy_yaw[1],yaw:o.pose_map_xy_yaw[2]};
  if(Number.isFinite(o.x)&&Number.isFinite(o.y))return o;
  return null;
}
function draw(view,graph,env=[],selected='',box=null){
  view.replaceChildren();view.setAttribute('viewBox',(box||bounds(graph,env)).join(' '));
  const group=svg('g',{transform:'scale(1 -1)','data-world':''});view.append(group);
  for(const edge of graph.edges){
    if(edge.points.length<2)continue;
    const surface=svg('g',{'data-segment':edge.id});
    const polygon=outline(edge).map(p=>p.join(',')).join(' ');
    surface.append(svg('polygon',{points:polygon,fill:edge.id===selected?'#5b7166':'#42595a',stroke:'#a1b7ac','stroke-width':.12}));
    surface.append(svg('polyline',{points:edge.points.map(p=>p.join(',')).join(' '),fill:'none',stroke:'#c4d0bd','stroke-width':.1,'stroke-dasharray':'1 .9'}));
    const mid=Math.max(0,Math.floor((edge.points.length-1)/2)),p=edge.points[mid],q=edge.points[mid+1];
    const a=Math.atan2(q[1]-p[1],q[0]-p[0]),mx=(p[0]+q[0])/2,my=(p[1]+q[1])/2,signs=direction(edge.direct);
    for(const sign of signs){
      const offset=signs.length===2?sign*(edge.left_width+edge.right_width)*.16:0;
      surface.append(svg('path',{'data-travel':sign,d:'M-1 0H1m-.65 -.4L1 0l-.65 .4',transform:'translate('+mx+' '+my+') rotate('+degrees(a)+') translate(0 '+offset+') scale('+sign+' '+sign+')',stroke:'#ffda8a','stroke-width':.18,fill:'none'}));
    }
    group.append(surface);
  }
  for(const node of graph.nodes)group.append(svg('circle',{cx:node.x,cy:node.y,r:.32,fill:'#f1cc8c','data-node':node.id}));
  for(const [i,o] of env.entries()){
    const p=position(o);if(!p)continue;
    const length=o.length_m??o.dimensions?.x??1,width=o.width_m??o.dimensions?.y??.5;
    group.append(svg('rect',{x:-length/2,y:-width/2,width:length,height:width,fill:o.kind==='building'?'#a2927d':'#9ba59a',stroke:'#e2dfc1','stroke-width':.09,transform:'translate('+p.x+' '+p.y+') rotate('+degrees(p.yaw||0)+')','data-fixed':i}));
  }
  return group;
}
function drawLayout(group,layout=[]) {
  for(const row of layout||[]){
    const config=row.config,kind=config?.kind||'barrier',p=config?.initial_pose||row;
    if(!Number.isFinite(p.x)||!Number.isFinite(p.y))continue;
    const [length,width]=kind==='vehicle'?[4.792,2.163]:kind==='pedestrian'?[.375,.375]:[1.215,.372];
    const g=svg('g',{'data-layout-object':config?.object_id||row.obstacle_id,transform:'translate('+p.x+' '+p.y+') rotate('+degrees(p.yaw||0)+')'});
    g.append(svg('rect',{x:-length/2,y:-width/2,width:length,height:width,fill:kind==='pedestrian'?'#ffd59c':kind==='vehicle'?'#ecc0a1':'#9dccd0',stroke:'#fff0cd','stroke-width':.15}));
    if(config)g.append(svg('path',{d:'M0 0h2m-.5 -.3L2 0l-.5 .3',fill:'none',stroke:'#f7df92','stroke-width':.13}));
    group.append(g);
  }
}
function elements(response){return Array.isArray(response.environment)?response.environment:(response.environment?.objects||[]);}
function field(label,key,value,step,min){return '<label>'+label+'<input type="number" required step="'+step+'" '+(min!=null?'min="'+min+'"':'')+' data-field="'+key+'" value="'+esc(value)+'"></label>';}
function select(label,key,value,options){
  const choices=options.map(([v,s])=>'<option value="'+v+'" '+(v===value?'selected':'')+'>'+s+'</option>').join('');
  return '<label>'+label+'<select data-field="'+key+'">'+choices+'</select></label>';
}
export class Library{
  constructor(body,send,page,notice) {
    this.body=body;this.send=send;this.page=page;this.notice=notice;this.read=0;this.blank();
    body.addEventListener('change',e=>this.change(e).catch(err=>notice(err.message)));
    body.addEventListener('pointerdown',e=>this.down(e));
    body.addEventListener('pointermove',e=>this.move(e));
    body.addEventListener('pointerup',e=>this.up(e));
    body.addEventListener('pointercancel',()=>{this.drag=null;});
  }
  blank(){this.points=[];this.source=null;this.env=[];this.preserveEnvironment=false;this.layout=null;this.id='';this.name='';this.edge='';this.fixed=-1;this.step='road';this.box=null;this.checked=null;this.drawBox=[-35,-22,70,44];this.closed=false;this.validation=(this.validation||0)+1;}
  cancelRead(){this.read++;}
  async list(){
    const read=++this.read;
    this.body.innerHTML='<div class="buttons">'+button('workshop','创作地图')+'</div><p>正在读取地图库…</p>';
    try{
      const r=await this.send('list_library');if(read!==this.read)return;
      this.entries=r.entries||[];this.maps=r.maps||[];
      const cards=this.entries.map((m,i)=>'<article class="map-card"><h3>'+esc(m.name)+'</h3><svg data-preview="'+i+'" aria-label="地图预览"></svg><div class="buttons">'+button('open-entry','打开地图','data-i="'+i+'"')+button('edit-entry','编辑副本','data-i="'+i+'"')+'</div></article>');
      const files=this.maps.map((m,i)=>'<article class="map-card"><h3>'+esc(m.name)+'</h3>'+button('import-map','打开工作路网','data-i="'+i+'"')+'</article>');
      this.body.innerHTML='<div class="buttons">'+button('workshop','创作地图')+'</div><h2>已入库地图</h2><div class="cardgrid">'+(cards.join('')||'<p>暂无已保存地图</p>')+'</div><h3>工作路网</h3><div class="cardgrid">'+files.join('')+'</div>';
      for(const [i,m] of this.entries.entries()){
        if(read!==this.read)return;
        const el=this.body.querySelector('[data-preview="'+i+'"]');
        try{
          const data=await this.send('library_read',{id:m.id});if(read!==this.read)return;
          const group=draw(el,data.graph||graphOf(data.source),elements(data));
          drawLayout(group,data.layout);
        }catch{el.setAttribute('aria-label','预览未就绪');}
      }
    }catch(e){if(read===this.read)this.notice(e.message);}
  }
  editor(){
    this.cancelRead();
    const generation=this.step==='environment';
    this.body.innerHTML='<div class="buttons">'+button('library','返回地图库')+button('new-road','空白绘制')+'<label>导入工作路网<input type="file" accept=".json,.geojson" id="import-source"></label></div><div class="editor-grid"><section><svg class="canvas" id="draft-map" role="img" aria-label="可编辑的路网与环境"></svg><p id="draft-scale"></p></section><section><h2>'+(generation?'固定环境':'路段配置')+'</h2><div id="properties"></div></section></div><div id="draft-actions" class="buttons"></div>';
    this.redraw();
  }
  redraw(){
    const generation=this.step==='environment',view=$('draft-map');if(!view)return;
    const graph=this.source?graphOf(this.source):{edges:[],nodes:this.points.map((p,i)=>({id:'p_'+(i+1),x:p[0],y:p[1]}))};
    if(!this.source&&this.points.length>1)graph.edges=[{id:'draft',points:this.closed?[...this.points,this.points[0]]:this.points,left_width:.04,right_width:.04,direct:108}];
    const box=this.source?(this.box??=bounds(graph,generation?this.env:[],!generation)):this.drawBox,group=draw(view,graph,generation?this.env:[],this.edge,box);
    if(generation)drawLayout(group,this.layout);
    const edge=nativeEdges(this.source).find(f=>f.properties.id===this.edge);
    if(!generation&&edge?.geometry.type==='MultiPoint'){
      edge.geometry.coordinates.slice(1,-1).forEach(([x,y],i)=>group.append(svg('circle',{cx:x,cy:y,r:.48,fill:'#75b8c5','data-control':i+1})));
    }
    const scale=view.getScreenCTM()?.a||1;
    $('draft-scale').innerHTML='<span class="draft-ruler" style="width:'+Math.abs(5*scale)+'px"></span> 5 m';
    const target=$('properties');
    if(generation){
      const o=this.env[this.fixed],p=o&&position(o);
      target.innerHTML='<label>园区物体<select id="fixed-list"><option value="-1">选择物体</option>'+this.env.map((v,i)=>'<option value="'+i+'" '+(i===this.fixed?'selected':'')+'>'+esc(v.name||v.id||v.kind||i+1)+'</option>').join('')+'</select></label>'+(p?'<div class="fields">'+field('X (m)','fixed_x',p.x,.1)+field('Y (m)','fixed_y',p.y,.1)+field('航向 (°)','fixed_yaw',degrees(p.yaw||0),1)+'</div>'+button('delete-fixed','移除选中物体'):'');
    }else if(edge){
      const p=edge.properties;
      const dirs=[[108,'正向'],[110,'双向'],[102,'反向']];
      if(!dirs.some(([v])=>v===p.direct))dirs.push([p.direct,'原方向 '+p.direct]);
      target.innerHTML='<label>选中路段<select id="edge-list">'+nativeEdges(this.source).map(f=>'<option value="'+esc(f.properties.id)+'" '+(p.id===f.properties.id?'selected':'')+'>'+esc(f.properties.name||f.properties.id)+'</option>').join('')+'</select></label><div class="fields">'+select('通行方向','direct',p.direct,dirs)+field('左车道数','leftlanenum',p.leftlanenum,1,0)+field('右车道数','rightlanenum',p.rightlanenum,1,0)+field('共用车道宽 (m)','lanewidth',p.lanewidth,.1,.1)+field('最大速度 (m/s)','maxspeed',p.maxspeed,.1,.1)+select('遇障策略','obstype',p.obstype,[[0,'停车等待'],[2,'路网绕障'],[1,'车道绕障']])+'</div><p>道路总宽 '+Number((p.leftlanenum+p.rightlanenum+1)*p.lanewidth).toFixed(2)+' m</p>';
    }else target.innerHTML='<p>依次点选环道控制点，拖动已有点调整位置。点击首点闭合后生成路段。</p>';
    const geo=this.checked?.geometry_check;
    if(geo)target.insertAdjacentHTML('beforeend','<details><summary>牵引车几何校核</summary><pre>'+esc(JSON.stringify(geo,null,2))+'</pre></details>');
    $('draft-actions').innerHTML=generation?button('back-road','返回路网')+'<label>地图名称<input id="draft-name" value="'+esc(this.name)+'" maxlength="80"></label>'+button('save-draft','保存到地图库'):button('check-road',this.source?'确认路网并生成工厂环境':'闭合环道并校验');
  }
  async checkDrawing(){
    const revision=++this.validation;
    try{
      const payload=this.source?{source:this.source}:{points:this.points};
      if(this.preserveEnvironment)payload.environment=this.env;
      this.notice('正在按牵引车尺寸校核弯道…');
      const r=await this.send('workshop_preview',payload);
      if(revision!==this.validation || !$('draft-map') || this.step!=='road')return;
      this.source=r.source;this.checked=r;
      if(!nativeEdges(r.source).some(f=>f.properties.id===this.edge))this.edge=nativeEdges(r.source)[0]?.properties.id;
      this.env=elements(r);this.box=null;this.redraw();
      this.notice('弯道校核通过，可检查路宽和方向后生成场地');
    }catch(error){if(revision===this.validation)this.notice(error.message);}
  }
  async change(e){
    const n=e.target;
    if(n.id==='import-source'){
      const file=n.files[0];if(!file)return;
      const source=JSON.parse(await file.text());if(source.type!=='FeatureCollection'||!nativeEdges(source).length)throw Error('文件缺少工作路网节点或路段');
      this.blank();this.source=source;this.edge=nativeEdges(source)[0].properties.id;this.name=file.name.replace(/\.[^.]+$/,'');this.redraw();return;
    }
    if(n.id==='fixed-list'){this.fixed=Number(n.value);this.redraw();return;}
    if(n.id==='edge-list'){this.edge=n.value;this.redraw();return;}
    if(n.id==='draft-name'){this.name=n.value;return;}
    if(!n.dataset.field)return;
    if(!n.checkValidity()){n.reportValidity();return;}
    const key=n.dataset.field,value=Number(n.value);this.validation++;
    if(key.startsWith('fixed_')){
      this.preserveEnvironment=true;
      const o=this.env[this.fixed],p=position(o),prop=key.slice(6);p[prop]=prop==='yaw'?value*Math.PI/180:value;
      if(Array.isArray(o.pose_map_xy_yaw))o.pose_map_xy_yaw=[p.x,p.y,p.yaw];
    }else{
      nativeEdges(this.source).find(f=>f.properties.id===this.edge).properties[key]=value;this.checked=null;
    }
    this.redraw();
  }
  world(e){const m=$('draft-map').querySelector('[data-world]').getScreenCTM();const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());return [p.x,p.y];}
  down(e){
    const view=e.target.closest('#draft-map');if(!view||e.button!==0)return;
    const node=e.target.closest('[data-node]')?.dataset.node,control=e.target.closest('[data-control]')?.dataset.control,fixed=e.target.closest('[data-fixed]')?.dataset.fixed,segment=e.target.closest('[data-segment]')?.dataset.segment;
    this.box=this.source?view.getAttribute('viewBox').split(' ').map(Number):null;
    this.validation++;this.drag={node,control,fixed,segment,start:this.world(e),px:e.clientX,py:e.clientY,moved:false,id:e.pointerId};
    view.setPointerCapture(e.pointerId);
  }
  move(e){
    const d=this.drag;if(!d||e.pointerId!==d.id)return;
    if(Math.hypot(e.clientX-d.px,e.clientY-d.py)<3&&!d.moved)return;
    d.moved=true;const [x,y]=this.world(e);
    if(this.step==='environment'&&d.fixed!=null){
      this.preserveEnvironment=true;this.fixed=Number(d.fixed);const o=this.env[this.fixed],p=position(o);p.x=x;p.y=y;if(Array.isArray(o.pose_map_xy_yaw))o.pose_map_xy_yaw=[x,y,p.yaw];
    }else if(this.step==='road' && this.source && d.control!=null){
      const f=nativeEdges(this.source).find(f=>f.properties.id===this.edge);f.geometry.coordinates[Number(d.control)]=[x,y];this.checked=null;
    }else if(this.step==='road'&&d.node){
      if(this.source){
        const node=this.source.features.find(f=>f.properties.id===d.node);node.geometry.coordinates=[x,y,...node.geometry.coordinates.slice(2)];
        for(const f of nativeEdges(this.source)){
          if(f.properties.startid===d.node)f.geometry.coordinates[0]=[x,y];
          if(f.properties.endid===d.node)f.geometry.coordinates[f.geometry.coordinates.length-1]=[x,y];
        }
      }else this.points[Number(d.node.slice(2))-1]=[x,y];
      this.checked=null;
    }
    this.redraw();
  }
  up(e){
    const d=this.drag;if(!d||e.pointerId!==d.id)return;
    const p=this.world(e);this.drag=null;
    if(d.moved){
      if(this.step==='road' && this.source?.workshop_drawing==='closed-fillet-v1')this.checkDrawing();
      return;
    }
    if(this.step==='environment'){if(d.fixed!=null)this.fixed=Number(d.fixed);}
    else if(this.source){if(d.segment)this.edge=d.segment;}
    else if(d.node==='p_1'&&this.points.length>=3){this.closed=true;this.checkDrawing();}
    else if(!d.node&&!this.closed)this.points.push(p);
    this.redraw();
  }
  async click(action,n){
    const i=Number(n.dataset.i);
    if(action==='new-road'){this.blank();this.editor();return;}
    if(action==='back-road'){this.step='road';this.redraw();return;}
    if(action==='delete-fixed'){this.preserveEnvironment=true;this.env.splice(this.fixed,1);this.fixed=-1;this.redraw();return;}
    n.disabled=true;
    try{
      if(action==='edit-entry'){
        const r=await this.send('library_read',{id:this.entries[i].id});this.blank();
        this.source=r.source;this.name=r.name;this.layout=r.layout;this.env=elements(r);this.preserveEnvironment=true;this.checked=r;this.edge=nativeEdges(this.source)[0]?.properties.id;this.page('workshop');
      }else if(action==='open-entry'||action==='import-map'){
        const args=action==='open-entry'?{id:this.entries[i].id}:{file_path:this.maps[i].file_path,coordinate_system:'map',linear_unit:'m'};
        this.notice('正在换图并核对场景里的实体…');
        const result=await this.send(action==='open-entry'?'library_open':'import_map',args);
        this.page('work');this.notice(result.message||'已提交地图打开请求，等待场景回读');
      }else if(action==='check-road'){
        this.notice('正在校验路网和牵引车转弯半径…');
        if(!this.source&&this.points.length<3)throw Error('请先绘制至少三个不重合的点');
        if(!this.source){this.closed=true;await this.checkDrawing();return;}
        this.validation++;
        const data={source:this.source};
        if(this.preserveEnvironment)data.environment=this.env;
        const r=await this.send('workshop_preview',data);
        this.checked=r;this.source=r.source;this.edge=nativeEdges(r.source)[0]?.properties.id;
        this.env=elements(r);this.box=null;this.step='environment';this.notice('路网校验通过');this.redraw();
      }else if(action==='save-draft'){
        const name=$('draft-name').value.trim();if(!name)throw Error('请输入地图名称');
        await this.send('library_save',{name,source:this.source,environment:this.env,layout:this.layout});this.page('library');
      }
    }finally{n.disabled=false;}
  }
}
