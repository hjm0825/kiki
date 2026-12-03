import {$,svg,pose,NavigationView,fixedEnvironment} from './map.js';
import {api,button,control,esc,icon,installTips} from './ui.js';
import {Terminal} from './terminal.js';
import {Library} from './workshop.js';

const nav=new NavigationView();
const terminal=new Terminal($('sheet-body'));
const library=new Library($('sheet-body'),(action,fields)=>send(action,fields),showPage,feedback);
const names={vehicle:'乘用车',pedestrian:'行人',barrier:'隔离墩'};
const blueprints={vehicle:'vehicle.tesla.model3',pedestrian:'walker.pedestrian.0001',barrier:'static.prop.streetbarrier'};
const phases={IDLE:'待发车',TASK_ACCEPTED:'任务已受理',GLOBAL_PLANNING:'全局规划中',WAITING_LOCAL_TRAJECTORY:'等待局部轨迹',CONTROLLER_ACTIVE:'控制器已接管',VEHICLE_MOVING:'行驶中',OBSTACLE_STOPPED:'遇障停车',STOPPING:'停稳中',SUCCEEDED:'任务完成',FAILED:'任务失败',CANCELED:'已取消',PAUSED:'已暂停',PAUSING:'暂停待停稳',RESUMING:'继续中'};
const motionPhases={IDLE:'待命',STARTING:'启动中',RUNNING:'运动中',STOPPING:'停车中',STOPPED:'已停稳',FINISHED:'已完成',FAULT:'故障'};
let state={connected:false,objects:[],paths:{},operations:[]};
let page='work',main='nav',mode='',selected='',popover=false,drag=null,preview=null;
const overlapSeen=new Set();
let locked=false,pending=null,mapKey='',epoch=null,cameraMode='follow',cameraZoom=1,cameraTop=false;
let cameraJobs=[],sending=false,wantedZoom=null,viewDrag=null,selectedActor=null,selectedWorld=null;
let objectNumbers={scene:'',last:{},byId:{}};
let aligned=null,sessionId,shownAt=0;
let retryCompactAt=0;
let startupErrorShown=false;
function drawing(){return aligned&&aligned.scene_epoch===state.scene_epoch?{...state,...aligned,connected:state.connected}:state;}
let timer,settingsKey='',listKey='',cameraUrl='',cameraMeta=null,sceneRevision=0;
const actNode=id=>document.querySelector('[data-act="'+id+'"]');
const object=()=>state.objects?.find(o=>o.id===selected);
const editing=()=>state.connected&&state.status?.state===1;
const active=()=>[2,3].includes(state.status?.state);
const hasEgo=()=>state.ego_placed===true;
const currentPhase=()=>String(state.task?.phase||'').toUpperCase();
const sameMap=()=>Boolean(mapKey)&&nav.map?.scene_epoch===state.scene_epoch&&!nav.map?.error;
const lockedReason=()=>!state.connected?'仿真连接中断':state.startup_layout_error||(!sameMap()?'等待当前地图':locked||pending?'等待操作回读':'');
function reason(action) {
  if(!state.connected)return '仿真连接中断';
  if(state.ready_services && !state.ready_services.includes(action))return '服务未就绪 '+action;
  return '';
}
function feedback(message) {
  const n=page==='work'?$('notice'):$('sheet-notice');
  n.textContent=message;n.hidden=false;
  if(n===$('notice')){clearTimeout(timer);timer=setTimeout(()=>{n.hidden=true;},5500);}
}
async function send(action,fields={}) {
  const session=state.session_id;
  const result=await api('/api/command',{...fields,action,scene_epoch:state.scene_epoch,session_id:session});
  if(session!=null && session!==state.session_id)throw Error('仿真会话已更改，请核对当前场景');
  return result;
}
function finish(result) {
  const op=pending;
  pending=null;
  if(!op)return;
  if(result.state===3){feedback([result.error_code,result.message].filter(Boolean).join(' · ')||'操作失败');return;}
  if(op.done)op.done(result);
  feedback(result.message||'已收到操作回读');
}
async function write(action,fields={},done) {
  if(locked||pending)return;
  const session=state.session_id;
  locked=true;renderTools();
  try{
    const result=await send(action,fields);
    if(state.session_id!==session)return;
    if(result.operation_id) {
      pending={id:result.operation_id,epoch:state.scene_epoch,done,started:Date.now(),action};
      feedback('已受理，等待现场回读');
      const readback=state.operations?.find(o=>o.operation_id===pending.id&&o.state>=2);
      if(readback)finish(readback);
    }else{done?.(result);feedback(result.message||'已受理，等待现场状态');}
  }catch(e){feedback(e.message);}
  finally{if(state.session_id===session)locked=false;renderTools();}
}
function clearGesture(){
  if(drag && $('map').hasPointerCapture(drag.id))$('map').releasePointerCapture(drag.id);
  drag=null;nav.gesture=false;
}
function setMode(value){
  mode=value;clearGesture();clearPan();preview=null;$('preview-layer').replaceChildren();
  $('picker').hidden=true;$('map').classList.toggle('pick',Boolean(mode));renderTools();
}
function renderTools(){
  const frozen=lockedReason(),edit=frozen||(!editing()?'任务或场景操作中':''),phase=currentPhase();
  const next=active()?(phase==='PAUSED'?'resume_task':'pause_task'):'start_task';
  const go=actNode('start'),label={start_task:'开始任务',pause_task:'暂停自车任务',resume_task:'继续当前任务'}[next];
  if(go.dataset.command!==next)go.innerHTML=icon(next==='pause_task'?'pause':'play');
  go.dataset.command=next;
  const settling=active()&&['SUCCEEDED','FAILED','CANCELED'].includes(phase);
  const waiting=['PAUSING','RESUMING','STOPPING'].includes(phase)||state.status?.state===3||settling;
  control(go,label,frozen||(waiting?'等待自车停稳':next==='start_task'&&(!editing()||!hasEgo()||!state.goal)?'请先摆放自车并设置终点':reason(next)));
  control(actNode('cancel'),'取消当前任务',frozen||(!active()||settling||waiting&&state.status?.state===3?'无可取消任务':reason('cancel_task')));
  for(const [key,service,title] of [['car','set_initial_pose','摆放自车'],['flag','set_goal','设置终点'],['obstacles','','选择要放置的障碍物']]){
    const b=actNode(key);control(b,mode===key?'退出'+title:title,edit||(service?reason(service):''));b.setAttribute('aria-pressed',String(mode===key));
  }
  control(actNode('save'),'将当前布置另存为新地图',edit);
  $('task-tools').hidden=main!=='nav';
  const follow=main==='nav'?nav.follow:cameraMode==='follow';
  const toggle=actNode('follow');toggle.setAttribute('aria-checked',String(follow));control(toggle,follow?'切换为手控镜头':'切换为跟车镜头',main==='camera'&&$('camera').hidden?'等待实时相机':'');
  control(actNode('home'),'回到自车',main==='camera'&&$('camera').hidden?'等待实时相机':main==='nav'&&!hasEgo()?'请先摆放自车':'');
  control(actNode('drawer'),$('drawer').classList.contains('closed')?'展开障碍物管理系统':'收起障碍物管理系统');
  actNode('fit').hidden=main!=='nav';
  const top=actNode('top-view');top.hidden=main!=='camera';top.setAttribute('aria-pressed',String(cameraTop));
  control(top,cameraTop?'退出俯视，恢复原镜头':'切换为正上方俯视',main==='camera'&&$('camera').hidden?'等待实时相机':'');
  $('status').dataset.live=String(Boolean(state.connected));
  $('status').textContent=!state.connected?'仿真连接中断':state.status.state===4?'场景故障':state.status.state===5?'切换地图中':state.status.state===3?'取消待停稳':settling?({SUCCEEDED:'到达待停稳',FAILED:'失败待停稳',CANCELED:'取消待停稳'}[phase]):phases[phase]&&phase!=='IDLE'?phases[phase]:!hasEgo()?'待放置自车':!state.goal?'待设置终点':'待发车';
  $('status').title=state.status?.fault_reason||state.task?.phase_detail||'';
}
function actorName(o){return names[o.kind||o.config?.kind]||(o.motion?'动态对象':'隔离墩');}
function updateNumbers(){
  const scene=JSON.stringify([state.session_id,state.scene_epoch]);
  if(objectNumbers.scene!==scene){
    let cached;
    try{cached=JSON.parse(sessionStorage.getItem('object-numbers'));}catch{}
    objectNumbers=cached?.scene===scene&&cached.last&&cached.byId?cached:{scene,last:{},byId:{}};
  }
  let added=false;
  for(const o of state.objects||[]){
    if(fixedEnvironment(o))continue;
    const type=actorName(o),key=JSON.stringify([type,o.id]);
    if(!Object.hasOwn(objectNumbers.byId,key)){
      const number=(objectNumbers.last[type]||0)+1;
      objectNumbers.last[type]=number;objectNumbers.byId[key]=number;added=true;
    }
  }
  if(added)try{sessionStorage.setItem('object-numbers',JSON.stringify(objectNumbers));}catch{}
}
function displayName(o){const type=actorName(o);return type+' '+objectNumbers.byId[JSON.stringify([type,o.id])]+' 号';}
function panel(o,prefix) {
  if(selected==='@ego')return button('remove-ego','移除自车');
  if(!o)return '';
  const controls=o.motion?'<div class="fields"><label>目标速度 (m/s)<input id="'+prefix+'-speed" type="number" min="0" step=".1" value="'+esc(o.config?.maximum_speed_mps)+'"></label><label>加速度 (m/s²)<input id="'+prefix+'-acc" type="number" min="0" step=".01" value="'+esc(o.config?.acceleration_mps2)+'"></label></div>':'';
  const controls2=o.motion?(editing()&&main==='nav'?button('direction','调整方向'):'')+button('parameters','应用参数','data-prefix="'+prefix+'"')+button(o.phase==='RUNNING'?'motion-stop':'motion-start',o.phase==='RUNNING'?'停止':o.phase==='STOPPED'?'继续':'启动'):'';
  return controls+'<div class="buttons">'+controls2+button('remove-object','删除')+'</div>';
}
function renderSelection(){
  let o=object();const prior=selected;
  if(selected!=='@ego'&&(!o||selectedActor!==o.actor_id)){selected='';selectedActor=null;popover=false;o=null;}
  if(selected==='@ego'&&!hasEgo()){selected='';popover=false;}
  nav.selected=selected;nav.selectedActor=selectedActor;
  if(prior!==selected)nav.render(drawing());
  clearOldHighlight();
  const rows=(state.objects||[]).filter(o=>!fixedEnvironment(o)).map(o=>{
    const name=displayName(o),kind=o.kind||o.config?.kind;
    return '<button type="button" data-act="select-object" data-id="'+esc(o.id)+'" aria-pressed="'+(selected===o.id)+'" aria-label="选择'+esc(name)+'">'+icon(kind==='vehicle'?'car':kind==='pedestrian'?'person':'barrier')+'<strong>'+esc(name)+'</strong><small>'+esc(o.motion?(motionPhases[o.phase]||o.phase||'待回读'):'静态')+'</small></button>';
  }).join('')||'<span class="muted compact">尚无已放置对象</span>';
  if(listKey!==rows){$('actor-list').innerHTML=rows;listKey=rows;}
  const key=[selected,main,editing(),o?.phase,o?.config?.maximum_speed_mps,o?.config?.acceleration_mps2].join('|');
  if(key!==settingsKey){
    $('actor-settings').innerHTML=panel(o,'side');$('object-panel').innerHTML=panel(o,'float');settingsKey=key;
  }
  const floating=$('object-panel');
  floating.hidden=!(popover&&selected&&floating.childElementCount&&main==='nav'&&page==='work');
  if(!floating.hidden){
    const frame=drawing();const p=selected==='@ego'?frame.ego:frame.objects?.find(row=>row.id===selected)?.pose;
    const m=$('map-space').getScreenCTM();
    if(p&&m){const v=new DOMPoint(p.x,p.y).matrixTransform(m),r=$('scene').getBoundingClientRect();
      floating.style.left=Math.min(r.width-floating.offsetWidth-3,Math.max(3,v.x-r.x-floating.offsetWidth/2))+'px';
      floating.style.top=Math.max(4,Math.min(r.height-floating.offsetHeight,v.y-r.y-floating.offsetHeight-16))+'px';}
  }
  for(const node of document.querySelectorAll('#actor-settings button,#object-panel button')){
    const isEgo=node.dataset.act==='remove-ego';
    const action=isEgo?'remove_ego':node.dataset.act==='parameters'?'configure_motion':node.dataset.act==='remove-object'&&!o?.motion?'delete_obstacle':'control_motion';
    const unavailable=isEgo&&!editing()?'任务中锁定自车':reason(action);
    control(node,node.textContent,lockedReason()||unavailable);
  }
}
function resetView(){
  selected='';selectedActor=null;popover=false;aligned=null;cameraMeta=null;cameraJobs=[];wantedZoom=null;cameraTop=false;
  $('camera').hidden=true;setMode('');mapKey='';
  $('camera-events').replaceChildren();
  nav.load({nodes:[],edges:[]});nav.track=true;
}
async function sync() {
  try {
    let next;
    if(page!=='terminal'&&Date.now()>=retryCompactAt){
      try{next=await api('/api/state?view=workbench');}
      catch(error){if(![400,404].includes(error.status))throw error;retryCompactAt=Date.now()+15000;}
    }
    if(!next)next=await api('/api/state');
    if(!Array.isArray(next.objects)) next.objects=[];
    if(sessionId!==next.session_id){
      const previous=sessionId;
      sessionId=next.session_id;
      startupErrorShown=false;
      pending=null;locked=false;epoch=null;aligned=null;cameraMeta=null;overlapSeen.clear();keys.clear();
      nav.follow=true;cameraMode='follow';cameraZoom=1;
      if(previous!==undefined){library.cancelRead();if(page!=='work')showPage('work');feedback('仿真已重新连接到新会话');}
    }
    const newScene=epoch!==next.scene_epoch;
    if(newScene){sceneRevision++;resetView();epoch=next.scene_epoch;}
    state=next;
    updateNumbers();
    if(next.startup_layout_error&&!startupErrorShown){
      startupErrorShown=true;feedback(next.startup_layout_error);
    }
    for(const op of next.operations||[]){
      if(op.scene_epoch===next.scene_epoch && op.error_code==='MOTION_OVERLAP_REMOVED' && !overlapSeen.has(op.operation_id)){
        overlapSeen.add(op.operation_id);
        if(newScene)continue;
        const message=document.createElement('div');
        message.textContent=op.message;$('camera-events').append(message);
        setTimeout(()=>message.remove(),5500);
      }
    }
    if(overlapSeen.size>256)overlapSeen.delete(overlapSeen.values().next().value);
    if(pending) {
      const op=next.operations?.find(o=>o.operation_id===pending.id&&o.state>=2);
      if(op)finish(op);
      else if(pending.epoch!==next.scene_epoch||Date.now()-pending.started>30000){pending=null;feedback('场景已切换或最终回执超时，请核对现场状态');}
    }
    const key=[state.scene_epoch,state.status?.bundle_id,state.status?.map_hash].join('|');
    if(state.connected&&key!==mapKey){
      const map=await api('/api/map');
      if(map.scene_epoch===state.scene_epoch){nav.load(map);mapKey=key;}
    }
    if(!editing() && mode)setMode('');
  }catch(e){state={...state,connected:false};}
  nav.adjustable=editing()&&!lockedReason();
  nav.render(drawing());renderTools();renderSelection();if(page==='terminal')terminal.render(state);
  setTimeout(sync,180);
}
async function matchedFrame(meta,epoch,session) {
  const path='/api/state?frame='+encodeURIComponent(meta.frame)+'&scene_epoch='+encodeURIComponent(epoch);
  let failure;
  for(const wait of [0,35,65,95]){
    if(wait)await new Promise(resolve=>setTimeout(resolve,wait));
    if(session!==state.session_id || epoch!==state.scene_epoch)throw Error('场景变更，等待同帧画面');
    try{
      const frame=await api(path);
      if(frame.carla_frame!==meta.frame)throw Error('导航与相机帧不匹配');
      if(frame.motions===null && state.objects?.some(o=>o.motion))throw Error('等待同帧动态对象位姿');
      return frame;
    }catch(e){failure=e;}
  }
  throw failure;
}
function selectionTarget(){
  const o=object();
  return state.connected&&o&&o.actor_id===selectedActor&&Number.isInteger(o.actor_id)&&o.actor_id>0
    ? JSON.stringify([state.session_id,state.scene_epoch,o.id,o.actor_id]):'';
}
let shownSelection='';
function clearOldHighlight(){
  if(shownSelection&&shownSelection!==selectionTarget()){
    $('camera').hidden=true;$('camera-state').hidden=false;
    $('camera-state').textContent='正在更新实景选择';
  }
}
async function cameraLoop(){
  try{
    const target=selectionTarget(),actor=target?selectedActor:null,revision=sceneRevision;
    const res=await fetch('/api/camera.jpg'+(target?'?actor_id='+actor:''),{cache:'no-store',signal:AbortSignal.timeout(3500)});
    if(!res.ok)throw Error((await res.json()).message||'相机连接中断');
    const meta=JSON.parse(res.headers.get('X-Camera-Metadata'));
    const blob=await res.blob();
    if(!meta||!blob.size)throw Error('等待相机元数据');
    if(target!==selectionTarget()||revision!==sceneRevision){setTimeout(cameraLoop,0);return;}
    if(cameraMeta?.world_id===meta.world_id&&aligned?.scene_epoch===state.scene_epoch&&meta.frame<cameraMeta.frame){
      setTimeout(cameraLoop,65);return;
    }
    if(target&&selectedWorld!=null&&selectedWorld!==meta.world_id){
      select('',false);setTimeout(cameraLoop,0);return;
    }
    if(cameraMeta?.frame!==meta.frame||cameraMeta?.world_id!==meta.world_id||shownSelection!==target||aligned?.scene_epoch!==state.scene_epoch){
      const epoch=state.scene_epoch,session=state.session_id;
      if(!state.connected||!epoch)throw Error('等待同帧导航数据');
      const frame=await matchedFrame(meta,epoch,session);
      if(session!==state.session_id || epoch!==state.scene_epoch)throw Error('场景变更，等待同帧画面');
      if(target!==selectionTarget()){setTimeout(cameraLoop,0);return;}
      if(target&&(meta.selected_actor_id!==actor||meta.instance_frame!==meta.frame||
          !frame.objects?.some(o=>o.id===selected&&o.actor_id===actor)))throw Error('等待所选对象的同帧实景');
      if(target)selectedWorld=meta.world_id;
      aligned=frame;shownAt=performance.now();
      const url=URL.createObjectURL(blob),img=$('camera');
      const old=cameraUrl;cameraUrl=url;img.src=url;
      if(old)URL.revokeObjectURL(old);
      cameraMeta=meta;shownSelection=target;nav.render(drawing());$('map').dataset.frame=String(frame.carla_frame);
    }
    if(!sending&&!cameraJobs.length){
      cameraMode=meta.mode||cameraMode;cameraZoom=meta.zoom||cameraZoom;cameraTop=Boolean(meta.top_view);
      if(wantedZoom!==null&&Math.abs(wantedZoom-cameraZoom)<.00001)wantedZoom=null;
    }
    $('camera').hidden=false;$('camera').dataset.frame=meta.frame;$('camera').dataset.simTime=meta.timestamp;
    $('camera-state').hidden=true;
  }catch(e){
    if(!state.connected || aligned?.scene_epoch!==state.scene_epoch || performance.now()-shownAt>800){
      aligned=null;cameraMeta=null;$('map').removeAttribute('data-frame');$('camera').hidden=true;$('camera-state').hidden=false;$('camera-state').textContent=e.message||'相机连接中断';
    }
  }
  setTimeout(cameraLoop,page==='work'?65:400);
}
function camera(fields){
  const last=cameraJobs.at(-1);
  if(last&&fields.zoom!==undefined&&last.fields.zoom!==undefined)last.fields.zoom=fields.zoom;
  else if(last&&fields.pan&&last.fields.pan){
    last.fields.pan.dx+=fields.pan.dx;last.fields.pan.dy+=fields.pan.dy;
  }else cameraJobs.push({fields,revision:sceneRevision});
  if(!sending)drainCamera();
}
async function drainCamera(){
  sending=true;
  try{
    while(cameraJobs.length){
      const job=cameraJobs.shift();
      try{
        const r=await send('camera',job.fields);
        if(job.revision===sceneRevision){cameraMode=r.mode;cameraZoom=r.zoom;cameraTop=r.top_view??cameraTop;renderTools();}
      }catch(error){if(job.revision===sceneRevision){wantedZoom=null;feedback(error.message);}}
    }
  }finally{sending=false;}
}
function select(id,show){
  selected=id;selectedActor=object()?.actor_id;selectedWorld=cameraMeta?.world_id;popover=show;nav.selected=id;nav.selectedActor=selectedActor;
  clearOldHighlight();nav.render(drawing());renderSelection();
}
function showPage(id) {
  clearPan();page=id;$('sheet-notice').textContent='';
  if(id==='work'){$('sheet').close();return;}
  const names={terminal:'工程终端',library:'地图库',workshop:'创意工坊',save:'保存地图'};
  $('sheet-title').textContent=names[id];$('sheet').classList.toggle('sheetpage',id!=='save');
  if(!$('sheet').open)$('sheet').showModal();
  if(id==='terminal')terminal.render(state);
  else if(id==='library')library.list();
  else if(id==='workshop')library.editor();
  else $('sheet-body').innerHTML='<label>新地图名称<input id="map-name" maxlength="80" autofocus></label><div class="buttons">'+button('save-layout','保存副本')+'</div>';
}
function ahead(p){return [{x:p.x,y:p.y,z:0},{x:p.x+100*Math.cos(p.yaw),y:p.y+100*Math.sin(p.yaw),z:0}];}
function drawPreview(p,kind) {
  preview=p;
  const g=nav.anchor(p,{opacity:.82});
  if(kind==='flag'){
    g.setAttribute('transform','translate('+p.x+' '+p.y+') rotate('+(-nav.angle*180/Math.PI)+') scale('+(1/nav.scale)+' '+(-1/nav.scale)+')');
    g.append(svg('path',{d:'M0 0v-24h18l-5 5 5 5H0',stroke:'#ffda8a',fill:'none','stroke-width':2}));
    $('preview-layer').replaceChildren(g);return;
  }
  const spec=state.ego_geometry;
  const body=['car','move','turn'].includes(kind);
  const [l,w]=body&&spec?[spec.length_m,spec.width_m]:kind==='vehicle'?[4.792,2.163]:kind==='pedestrian'?[.375,.375]:kind==='barrier'?[1.215,.372]:[1,1];
  g.append(svg('rect',{x:body&&spec?-spec.rear_m:-l/2,y:-(body?(spec?.right_m??w/2):w/2),width:l,height:w,fill:'none',stroke:'#ffda8a','stroke-dasharray':'.28 .15','stroke-width':Math.max(.09,1.7/nav.scale)}),svg('path',{d:'M0 0H2m-.5 -.32L2 0l-.5 .32',fill:'none',stroke:'#ffda8a','stroke-width':.15}));
  $('preview-layer').replaceChildren(g);
}
function proposed(e) {
  const cursor=nav.world(e.clientX,e.clientY),far=Math.hypot(e.clientX-drag.px,e.clientY-drag.py)>4;
  const angle=Math.atan2(cursor.y-drag.start.y,cursor.x-drag.start.x);
  if(drag.kind==='turn'||drag.kind==='motion-turn')return {...drag.start,yaw:angle};
  if(drag.kind==='move')return {...drag.start,x:cursor.x+drag.offset.x,y:cursor.y+drag.offset.y};
  return {...drag.start,yaw:drag.keepYaw??(far?angle:nav.nearestYaw(drag.start))};
}
function clearPan(){
  if(viewDrag?.element.hasPointerCapture(viewDrag.id))viewDrag.element.releasePointerCapture(viewDrag.id);
  if(viewDrag)viewDrag.element.classList.remove('panning');
  viewDrag=null;
}
function startPan(e,view){
  e.preventDefault();
  viewDrag={view,element:e.currentTarget,id:e.pointerId,x:e.clientX,y:e.clientY,moved:false};
  if(view==='nav')viewDrag.start=nav.world(e.clientX,e.clientY);
  e.currentTarget.setPointerCapture(e.pointerId);
}
function panMove(e){
  const d=viewDrag;
  if(!d||d.id!==e.pointerId)return false;
  const dx=e.clientX-d.x,dy=e.clientY-d.y;
  if(!d.moved&&Math.hypot(dx,dy)<4)return true;
  d.moved=true;d.element.classList.add('panning');
  if(d.view==='nav'){
    const p=nav.world(e.clientX,e.clientY);
    nav.follow=false;nav.center.x+=d.start.x-p.x;nav.center.y+=d.start.y-p.y;
    nav.render(drawing());renderTools();renderSelection();
  }else{
    const img=$('camera'),r=img.getBoundingClientRect(),scale=Math.max(r.width/img.naturalWidth,r.height/img.naturalHeight);
    if(Number.isFinite(scale)&&scale>0&&(dx||dy))camera({mode:'manual',pan:{dx:dx/scale,dy:dy/scale}});
  }
  d.x=e.clientX;d.y=e.clientY;return true;
}
function endPan(e){
  if(viewDrag?.id!==e.pointerId)return false;
  panMove(e);
  if(!viewDrag.moved)select('',false);
  clearPan();return true;
}
$('camera-view').addEventListener('pointerdown',e=>{
  if(e.button===0&&main==='camera'&&page==='work'&&!$('camera').hidden&&!viewDrag)startPan(e,'camera');
});
$('camera-view').addEventListener('pointermove',panMove);
$('camera-view').addEventListener('pointerup',endPan);
$('camera-view').addEventListener('pointercancel',clearPan);
$('map').addEventListener('pointerdown',e=>{
  if(e.button!==0||main!=='nav'||page!=='work'||!sameMap()||drag||viewDrag)return;
  const p=nav.world(e.clientX,e.clientY),target=e.target,actor=target.closest('[data-object]')?.dataset.object;
  if(!mode&&!actor&&!target.closest('[data-marker="ego"],[data-motion-turn]')){startPan(e,'nav');return;}
  if(locked||pending)return;
  e.preventDefault();
  let kind=mode,start=p,keepYaw,offset={x:0,y:0};
  if(!mode){
    if(target.closest('[data-motion-turn]')&&editing()){kind='motion-turn';start=pose(object().config.initial_pose)||object().pose;}
    else if(actor){select(actor,true);return;}
    else if(target.closest('[data-marker="ego"]')&&hasEgo()){
      select('@ego',false);
      if(!editing()){return;}
      kind=target.closest('[data-turn]')?'turn':'move';start=drawing().ego||state.ego;offset={x:start.x-p.x,y:start.y-p.y};
    } else {select('',false);return;}
  }
  if(!editing()||!kind)return;
  if(kind==='car'&&hasEgo()&&state.ego)keepYaw=state.ego.yaw;
  drag={kind,start,keepYaw,offset,id:e.pointerId,px:e.clientX,py:e.clientY,revision:sceneRevision};
  nav.gesture=true;$('map').setPointerCapture(e.pointerId);drawPreview(proposed(e),kind);
});
$('map').addEventListener('pointermove',e=>{
  if(panMove(e))return;
  if(drag){drawPreview(proposed(e),drag.kind);return;}
  if(mode&&main==='nav'&&editing()){const p=nav.world(e.clientX,e.clientY);drawPreview({...p,yaw:mode==='car'&&hasEgo()?state.ego.yaw:nav.nearestYaw(p)},mode);}
});
$('map').addEventListener('pointerup',e=>{
  if(endPan(e))return;
  if(!drag||drag.id!==e.pointerId)return;
  const {kind,px,py,revision}=drag,p=proposed(e);
  clearGesture();if(revision!==sceneRevision||!editing())return;
  const done=()=>{setMode('');};
  if(kind==='move'&&Math.hypot(e.clientX-px,e.clientY-py)<4){setMode('');select('@ego',true);return;}
  if(['car','move','turn'].includes(kind)){write('set_initial_pose',{x:p.x,y:p.y,yaw:p.yaw},done);return;}
  if(kind==='flag'){write('set_goal',p,done);return;}
  if(kind==='motion-turn'){
    const o=object();if(o)write('configure_motion',{config:{...o.config,initial_pose:{x:p.x,y:p.y,yaw:p.yaw},route:ahead(p)}},done);
    return;
  }
  const id=kind+'-'+crypto.randomUUID().slice(0,8);
  if(kind==='barrier')write('upsert_obstacle',{...p,obstacle_id:id,blueprint_id:blueprints[kind],uniform_scale:1},done);
  else if(names[kind])write('configure_motion',{config:{object_id:id,kind,blueprint_id:blueprints[kind],initial_pose:p,route:ahead(p),initial_speed_mps:0,acceleration_mps2:kind==='vehicle'?1:.5,maximum_speed_mps:kind==='vehicle'?3:1.2}},done);
});
$('map').addEventListener('pointercancel',()=>setMode(''));
$('map').addEventListener('contextmenu',e=>{
  e.preventDefault();
  const onFlag=document.elementsFromPoint(e.clientX,e.clientY).some(n=>n.closest('[data-marker="goal"]'));
  if(main!=='nav'||!onFlag)return;
  if(editing()&&!lockedReason())write('clear_goal',{task_id:''});
  else feedback(lockedReason()||$('status').textContent+'，当前不能清除终点');
});
$('scene').addEventListener('wheel',e=>{
  if(e.target.closest('aside,button,#object-panel')||page!=='work')return;
  e.preventDefault();
  const factor=Math.exp(-Math.sign(e.deltaY)*.15);
  if(main==='nav'){nav.scale=Math.min(180,Math.max(.025,nav.scale*factor));nav.render(drawing());renderSelection();}
  else if(!$('camera').hidden){wantedZoom=Math.min(4,Math.max(.4,(wantedZoom??cameraZoom)*factor));camera({zoom:wantedZoom});}
},{passive:false});
const keys=new Set();let previous=0,cameraAt=0;
function moveFrame(now){
  if(!keys.size){previous=0;return;}
  const dt=Math.min(.08,previous?(now-previous)/1000:.016);previous=now;
  if(main==='nav'&&!nav.follow){
    const forward=Number(keys.has('w'))-Number(keys.has('s')),right=Number(keys.has('d'))-Number(keys.has('a')),distance=230/nav.scale*dt;
    nav.center.x+=distance*(right*Math.cos(nav.angle)+forward*Math.sin(nav.angle));
    nav.center.y+=distance*(forward*Math.cos(nav.angle)-right*Math.sin(nav.angle));
    nav.render(drawing());renderSelection();
  }else if(main==='camera'&&cameraMode==='manual'&&now-cameraAt>90){cameraAt=now;camera({key:[...keys].at(-1),meters:.7});}
  requestAnimationFrame(moveFrame);
}
window.addEventListener('keydown',e=>{
  if(e.key==='Escape'){setMode('');select('',false);return;}
  if(page!=='work'||e.target.closest('input,select,textarea,[contenteditable=true]'))return;
  const key=e.key.toLowerCase();
  if(!['a','s','w','d'].includes(key))return;
  e.preventDefault();const empty=!keys.size;keys.add(key);if(empty)requestAnimationFrame(moveFrame);
});
window.addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()));
window.addEventListener('blur',()=>{keys.clear();clearPan();});
$('sheet').addEventListener('close',()=>{page='work';library.cancelRead();renderSelection();});
document.addEventListener('click',async e=>{
  const n=e.target.closest('button');if(!n||n.getAttribute('aria-disabled')==='true')return;
  const a=n.dataset.act,o=object();
  try {
    if(['library','workshop','terminal','save'].includes(a)){if(a==='workshop'&&page==='library')library.blank();showPage(a);return;}
    if(a==='dismiss'){showPage('work');return;}
    if(a==='module'){terminal.selected=terminal.selected===n.dataset.module?'':n.dataset.module;terminal.render(state);return;}
    if(a==='save-layout'){
      const name=$('map-name').value.trim();if(!name)throw Error('请输入新地图名称');
      n.disabled=true;try{await send('library_save',{name,from_scene:true});showPage('library');}finally{n.disabled=false;}return;
    }
    if(page!=='work'){await library.click(a,n);return;}
    if(['car','flag','pedestrian','vehicle','barrier'].includes(a)){select('',false);setMode(a===mode?'':a);return;}
    if(a==='obstacles'){$('picker').hidden=!$('picker').hidden;return;}
    if(a==='drawer'){const closed=$('drawer').classList.toggle('closed');n.textContent=closed?'◂':'▸';renderTools();return;}
    if(a==='swap'){main=main==='nav'?'camera':'nav';keys.clear();setMode('');$('nav-view').classList.toggle('inset',main!=='nav');$('camera-view').classList.toggle('inset',main!=='camera');requestAnimationFrame(()=>{nav.render(drawing());renderSelection();});return;}
    if(a==='fit'){nav.follow=false;nav.fit();nav.render(drawing());renderTools();return;}
    if(a==='top-view'){camera({top_view:!cameraTop});return;}
    if(a==='follow'){if(main==='camera')await camera({mode:cameraMode==='follow'?'manual':'follow'});else{nav.follow=!nav.follow;nav.track=true;nav.render(drawing());renderTools();}return;}
    if(a==='home'){if(main==='camera')await camera({home:true});else if(state.ego){nav.center={x:state.ego.x,y:state.ego.y};nav.track=true;nav.render(drawing());}return;}
    if(a==='start'||a==='cancel'){
      const cmd=a==='cancel'?'cancel_task':n.dataset.command,id=state.task?.task_id;
      const args=cmd==='start_task'?{}:{task_id:id,expected_task_id:id};
      await write(cmd,args);return;
    }
    if(a==='direction'){popover=false;renderSelection();feedback('拖动对象前方的黄色箭头调整方向');return;}
    if(a==='select-object'){select(selected===n.dataset.id?'':n.dataset.id,false);return;}
    if(a==='remove-ego'){await write('remove_ego',{task_id:''});return;}
    if(!o)return;
    if(a==='parameters'){
      const speed=$(n.dataset.prefix+'-speed'),acc=$(n.dataset.prefix+'-acc');
      if(!speed.reportValidity()||!acc.reportValidity()||!Number.isFinite(speed.valueAsNumber)||!Number.isFinite(acc.valueAsNumber)||acc.valueAsNumber<=0)throw Error('请输入有效的目标速度和加速度');
      await write('configure_motion',{config:{...o.config,initial_pose:pose(o.config.initial_pose),initial_speed_mps:Math.min(o.config.initial_speed_mps,speed.valueAsNumber),maximum_speed_mps:speed.valueAsNumber,acceleration_mps2:acc.valueAsNumber}});return;
    }
    if(a==='remove-object'&&!o.motion){await write('delete_obstacle',{obstacle_id:o.id});return;}
    if(['remove-object','motion-start','motion-stop'].includes(a))await write('control_motion',{object_id:o.id,command:{'remove-object':'delete','motion-start':'start','motion-stop':'stop'}[a]});
  }catch(err){feedback(err.message);}
});
for(const n of document.querySelectorAll('[data-icon]'))n.insertAdjacentHTML('afterbegin',icon(n.dataset.icon));
installTips();renderTools();sync();cameraLoop();
