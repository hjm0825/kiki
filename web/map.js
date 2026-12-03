const ns = 'http://www.w3.org/2000/svg';
export const $ = id => document.getElementById(id);
export const fixedEnvironment=o=>o.id.startsWith('site.')||['factory','wall'].includes(o.shape_type);
export function svg(tag, attrs = {}) {
  const node = document.createElementNS(ns, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}
export function pose(value) {
  if (!value) return null;
  if (Number.isFinite(value.x) && Number.isFinite(value.y)) return value;
  const p = value.pose?.pose ?? value.pose ?? value;
  if (!p.position || !p.orientation) return null;
  const q = p.orientation;
  return {x:p.position.x,y:p.position.y,yaw:Math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))};
}
const deg = a => (a || 0)*180/Math.PI;
const xy = p => Array.isArray(p) ? p : [p.x,p.y];
const points = a => a.map(p=>xy(p).join(',')).join(' ');
export function outline(edge) {
  const left=[],right=[], ps=edge.points.map(xy);
  for(let i=0;i<ps.length;i++) {
    const [x,y]=ps[i],a=ps[Math.max(0,i-1)],b=ps[Math.min(ps.length-1,i+1)];
    const dx=b[0]-a[0],dy=b[1]-a[1],length=Math.hypot(dx,dy)||1;
    left.push([x-dy/length*edge.left_width,y+dx/length*edge.left_width]);
    right.push([x+dy/length*edge.right_width,y-dx/length*edge.right_width]);
  }
  return [...left,...right.reverse()];
}
export class NavigationView {
  constructor() {
    this.follow=true; this.track=true; this.scale=1; this.center={x:0,y:0}; this.angle=0;
    this.map=null;this.state={};this.adjustable=false;
    new ResizeObserver(()=>this.transform()).observe($('map'));
  }
  load(map) {
    this.map=map;
    const road=new DocumentFragment();
    for(const e of map.edges||[]) {
      if(e.points.length<2)continue;
      road.append(svg('polygon',{points:points(outline(e)),fill:'#355054',stroke:'#93aaa1','stroke-width':.13,'data-surface':e.id}));
      road.append(svg('polyline',{points:points(e.points),fill:'none',stroke:'#a1b6ab','stroke-width':.09,'stroke-dasharray':'1.4 1.4','data-edge':e.id}));
    }
    for(const n of map.nodes||[])road.append(svg('circle',{cx:n.x,cy:n.y,r:.23,fill:'#f0c877','data-node':n.id}));
    $('road-layer').replaceChildren(road);this.fit();
  }
  fit() {
    const ps=(this.map?.edges||[]).flatMap(e=>e.points.map(xy));
    if(!ps.length)return;
    let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
    for(const [x,y] of ps){minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);}
    this.center={x:(minX+maxX)/2,y:(minY+maxY)/2};this.angle=0;
    const r=$('map').getBoundingClientRect();
    this.scale=Math.min(30,Math.max(.02,Math.min(r.width/(maxX-minX+12),r.height/(maxY-minY+12))*.85));this.transform();
  }
  transform() {
    const r=$('map').getBoundingClientRect();
    const unit=Math.pow(10,Math.floor(Math.log10(80/this.scale)));
    const metres=[1,2,5,10].map(n=>n*unit).reduce((a,b)=>Math.abs(a*this.scale-80)<Math.abs(b*this.scale-80)?a:b);
    $('ruler').innerHTML='<i style="width:'+metres*this.scale+'px"></i>'+metres+' m';
    const eye=this.follow&&!this.gesture&&this.track&&this.state.ego_placed!==false ? this.state.ego : null;
    if(eye){this.center={x:eye.x,y:eye.y};this.angle=Math.PI/2-(eye.yaw||0);}
    $('map-space').setAttribute('transform',`translate(${r.width/2} ${r.height/2}) scale(${this.scale} ${-this.scale}) rotate(${deg(this.angle)}) translate(${-this.center.x} ${-this.center.y})`);
  }
  world(x,y) {
    const m=$('map-space').getScreenCTM();
    const p=new DOMPoint(x,y).matrixTransform(m.inverse());return {x:p.x,y:p.y};
  }
  insideRoad(p) {
    return [...$('road-layer').querySelectorAll('[data-surface]')].some(n=>n.isPointInFill(new DOMPoint(p.x,p.y)));
  }
  nearestYaw(p) {
    let distance=Infinity,yaw=0;
    for(const e of this.map?.edges||[])for(let i=1;i<e.points.length;i++) {
      const [x,y]=xy(e.points[i-1]),[u,v]=xy(e.points[i]),dx=u-x,dy=v-y;
      const t=Math.max(0,Math.min(1,((p.x-x)*dx+(p.y-y)*dy)/(dx*dx+dy*dy||1)));
      const d=Math.hypot(p.x-x-dx*t,p.y-y-dy*t);
      if(d<distance){distance=d;yaw=Math.atan2(dy,dx);}
    }
    return yaw;
  }
  anchor(p,target) {return svg('g',{transform:`translate(${p.x} ${p.y}) rotate(${deg(p.yaw)})`,...target});}
  render(state) {
    this.state=state;
    this.transform();
    const group=new DocumentFragment(),site=new DocumentFragment();
    for(const obj of state.objects||[]) {
      const p=obj.pose;if(!p)continue;
      const fixed=fixedEnvironment(obj);
      const g=this.anchor(p,fixed?{'data-fixed-object':obj.id}:{'data-object':obj.id});
      const l=obj.dimensions?.x||1,w=obj.dimensions?.y||1;
      g.append(svg('rect',{x:-l/2,y:-w/2,width:l,height:w,rx:.12,fill:fixed?'#65706b':'transparent',stroke:'#d4d5ad','stroke-width':.09}));
      if(!fixed&&this.selected===obj.id&&this.selectedActor===obj.actor_id){
        const gap=Math.max(.12,3/this.scale);
        g.append(svg('rect',{'data-selection-outline':'',x:-l/2-gap,y:-w/2-gap,width:l+gap*2,height:w+gap*2,
          rx:gap,fill:'none',stroke:'#59ff91','stroke-width':3,'vector-effect':'non-scaling-stroke','pointer-events':'none'}));
      }
      if(obj.motion) {
        const start=l/2+.1, length=start+Math.max(.65,16/this.scale);
        const head=Math.min(.3,(length-start)/2);
        g.append(svg('path',{d:`M${start} 0H${length}m${-head} ${-head*.55}L${length} 0l${-head} ${head*.55}`,stroke:'#f9de91','stroke-width':.1,fill:'none'}));
        if(this.selected===obj.id && this.adjustable)g.append(svg('circle',{'data-motion-turn':obj.id,cx:length,r:Math.max(.2,6/this.scale),fill:'#ffcb71'}));
      }
      (fixed?site:group).append(g);
    }
    $('site-layer').replaceChildren(site);
    const goal=pose(state.goal);
    if(goal) {
      const g=svg('g',{transform:`translate(${goal.x} ${goal.y}) rotate(${-deg(this.angle)}) scale(${1/this.scale} ${-1/this.scale})`,'data-marker':'goal'});
      g.append(svg('path',{d:'M0 0V-28M0-27 Q6-30 12-26L22-27L17-20L21-17Q12-15 7-18L0-18Z',stroke:'#ffce69',fill:'#ffce69','stroke-width':2}),svg('circle',{r:4,fill:'#fff3c7'}));
      const title=svg('title');title.textContent='右键清除终点';g.append(title);group.append(g);
    }
    if(state.ego && state.ego_placed!==false){
      const g=this.anchor(state.ego,{'data-marker':'ego'});
      const spec=state.ego.spec||state.ego_geometry||{};
      const dims=spec.dimensions||spec;
      const rear=spec.rear_axle_actor_x_m??spec.runtime_measurements?.rear_axle_actor_x_m;
      const tail=spec.rear_m??spec.rear_overhang_m??(Number.isFinite(rear)?dims.length_m/2+rear:null);
      if(Number.isFinite(tail) && dims.width_m>0 && dims.length_m>0)
        g.append(svg('rect',{x:-tail,y:-(spec.right_m??dims.width_m/2),width:dims.length_m,height:dims.width_m,rx:.14,fill:'#90b8a8',stroke:'#dfeddb','stroke-width':.1,'data-ego-outline':''}));
      const radius=Math.max(.13,3/this.scale);
      g.append(svg('circle',{r:radius,fill:'#f6d388',stroke:'#284943','stroke-width':.12}),svg('path',{d:`M0 ${-radius}L${radius*2.3} 0L0 ${radius}Z`,fill:'#c1e6ce'}));
      if(this.adjustable){const h=svg('g',{'data-turn':'true'}),x=Math.max(radius*4,2.8);h.append(svg('path',{d:`M0 0H${x}`,stroke:'#f9c15a','pointer-events':'none','stroke-width':Math.max(.1,2/this.scale)}),svg('circle',{cx:x,r:Math.max(.3,7/this.scale),fill:'#ffcb71'}));g.append(h);}
      group.append(g);
    }
    $('actor-layer').replaceChildren(group);
    const paths=new DocumentFragment();
    for(const [k,color] of [['global','#88baf9'],['local','#f0a0c1'],['actual','#83d7aa']]){
      const pp=state.paths?.[k]||[];if(pp.length>1)paths.append(svg('polyline',{points:points(pp),fill:'none',stroke:color,'vector-effect':'non-scaling-stroke','stroke-width':k==='global'?3:2,'stroke-dasharray':k==='local'?'5 3':k==='global'?'10 2':'none'}));
    }
    $('path-layer').replaceChildren(paths);
    this.grid(state.grid,state.connected,state.scene_epoch,state.session_id);
  }
  grid(grid,connected,epoch,session) {
    const layer=$('grid-layer'), canvas=$('grid-cells'), now=performance.now();
    if(this.gridEpoch!==epoch||this.gridSession!==session){
      this.gridEpoch=epoch;this.gridSession=session;this.gridStamp=null;this.gridReceipt=null;
    }
    if(grid && this.gridReceipt?.stamp!==grid.stamp_ns){
      this.gridReceipt={stamp:grid.stamp_ns,at:now-(grid.age_s||0)*1000};
    }
    const age=grid?Math.max(grid.age_s||0,(now-this.gridReceipt.at)/1000):0;
    const stale=!connected||(grid&&age>2);
    $('grid-status').textContent=stale?'栅格输入中断':grid?'仿真输入 · 有效栅格':'等待栅格输入';
    const local=grid?.frame_id==='base_link';
    const base=local?pose(grid?.base_pose):null;
    if(!grid||stale||!grid.width||!grid.height||grid.data?.length!==grid.width*grid.height||(local&&!base)){
      layer.style.display='none';delete layer.dataset.stampNs;this.gridStamp=null;
      if(grid&&!stale&&local&&!base)$('grid-status').textContent='等待同帧自车位姿';
      return;
    }
    if(grid.stamp_ns===this.gridStamp)return;
    if(canvas.width!==grid.width)canvas.width=grid.width;
    if(canvas.height!==grid.height)canvas.height=grid.height;
    const ctx=canvas.getContext('2d'),rgba=ctx.createImageData(grid.width,grid.height);
    for(let i=0;i<grid.data.length;i++){
      const v=grid.data[i];if(v<=0)continue;
      const p=i*4;rgba.data[p]=238;rgba.data[p+1]=160;rgba.data[p+2]=100;
      rgba.data[p+3]=Math.round(255*Math.min(100,v)/100);
    }
    ctx.putImageData(rgba,0,0);
    const origin=pose(grid.origin)||{x:0,y:0,yaw:0};
    layer.setAttribute('transform',`${base?`translate(${base.x} ${base.y}) rotate(${deg(base.yaw)})`:''} translate(${origin.x} ${origin.y}) rotate(${deg(origin.yaw)}) scale(${grid.resolution})`);
    layer.setAttribute('width',grid.width);layer.setAttribute('height',grid.height);
    layer.style.display='';layer.dataset.stampNs=String(grid.stamp_ns);this.gridStamp=grid.stamp_ns;
  }
}
