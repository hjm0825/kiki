import {button,esc} from './ui.js';
const rows=[['运行时／时钟','runtime'],['真值','truth'],['地图／换图','map_server'],['全局规划','gp'],['任务网关','move_base'],['行为决策','decider'],['局部规划','local_planner'],['局部决策','local_decision'],['轨迹跟踪／控制门','tracker'],['场景／障碍','scene','motions'],['记录器','recorder']];
export class Terminal {
  constructor(body){this.body=body;this.selected='';}
  render(state) {
    const modules=new Map((state.diagnostics||[]).map(m=>[m.module_id,m]));
    const issueText=i=>[i.code_namespace,i.code].filter(Boolean).join('/')+'　'+(i.reason||'')+'　'+(i.event_id||'');
    const data=rows.map(([name,...ids])=>{
      const values=ids.map(id=>modules.get(id));
      let text='未接入',lamp='';
      if(!state.connected)text='连接中断';
      else if(values.some(m=>m)) {
        const unknown=values.find(m=>!m?.verified);
        if(values.some(m=>!m?.verified))text=unknown?.reason||'未核验';
        else if(values.every(m=>m.lamp==='success')){text='正常';lamp='healthy';}
        else if(values.some(m=>m.lamp==='fault')){text='故障';lamp='fault';}
        else text='未评估';
      }
      const last=values.filter(Boolean).map(m=>m.work_phase).filter(Boolean).join(' / ');
      let html='<button class="diag-row" data-act="module" data-module="'+ids[0]+'" aria-label="查看'+name+'诊断详情" aria-expanded="'+(this.selected===ids[0])+'"><strong>'+name+'</strong><span><i class="lamp '+lamp+'"></i>'+esc(text)+'</span><small>'+esc(last)+'</small></button>';
      if(this.selected!==ids[0])return html;
      for(const [index,m] of values.entries()){
        html+='<section class="diag-details"><strong>'+esc(ids[index])+'</strong>';
        if(m){
          html+='<p>'+esc(m.reason)+' · 快照 '+esc(m.snapshot_sequence)+' · 距今 '+Number(m.age_s).toFixed(2)+' s · '+esc(m.work_phase)+'</p>';
          if(ids[index]==='gp'){
            const r=state.planning_result;
            html+='<p>最近规划结果　'+esc(r?.verified?(r.state_sequence===0?'尚无规划结果':r.has_fault?'规划失败 '+r.fault_code+' · '+r.reason_cn:'无当前规划故障'):'等待已核验的规划结果')+'</p>';
          }
          const current=m.verified&&state.connected?(m.issues||[]).filter(i=>i.active):[];
          html+='<p>当前故障　'+(current.length?current.map(i=>esc(issueText(i))).join('<br>'):'无已核验故障')+'</p>';
        }
        const history=(state.diagnostic_history||[]).filter(i=>i.module_id===ids[index]);
        html+='<div class="diag-history">历史事件　'+(history.length?history.map(i=>esc(issueText(i.issue||i))).join('<br>'):'暂无')+'</div></section>';
      }
      return html;
    });
    const connection=state.diagnostic_connection;
    const connectionText=!state.connected?'仿真连接中断':connection?.connected?'已连接':connection?.reason||'等待诊断来源';
    const header='<div class="row"><strong>网页诊断连接</strong><span>'+esc(connectionText)+'</span></div>';
    if(!this.body.querySelector('.diag-group')){
      this.body.innerHTML=header+rows.map(()=>'<div class="diag-group"></div>').join('');
    }else this.body.firstElementChild.querySelector('span').textContent=connectionText;
    for(const [i,group] of [...this.body.querySelectorAll('.diag-group')].entries()){
      const holder=document.createElement('template');
      holder.innerHTML=data[i];
      const fresh=holder.content.firstElementChild;
      const existing=group.querySelector('button');
      if(!existing){group.append(holder.content);continue;}
      if(existing.innerHTML!==fresh.innerHTML)existing.innerHTML=fresh.innerHTML;
      existing.setAttribute('aria-expanded',fresh.getAttribute('aria-expanded'));
      fresh.remove();
      const detail=holder.innerHTML;
      if(group.dataset.detail!==detail){
        for(const n of [...group.children].slice(1))n.remove();
        group.append(holder.content);
        group.dataset.detail=detail;
      }
    }
  }
}
