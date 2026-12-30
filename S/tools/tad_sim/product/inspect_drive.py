"""Exercise Q22.14 traction loss, authority, measured obstruction and playback in the native S workbench."""
from P2.tests.native_review import q
from .contract import ensure
from .inspect_trace import exit_player
from .drive_review import _NAMES, _sample
from .verify import append, inspect_record, picture, product_painted, report_row

BOX='#product-drive-review'


def _events(w):
    g=w['geometry']
    s=w.get('stationary') or {}
    reasons=w['first_rejections_ms']
    times={'前车减速':w['brake_ms'],'前车零速':w['stop_ms'],'触点断开':w['actuation_ms'],
           '断开首包':w['first_open_packet_ms'],'原生确认':w['native_received_ms'],'LP 采用':w['planner_used_ms'],
           '入口不足':reasons.get('insufficient_entry_distance'),'通道阻塞':reasons.get('sealed_downstream'),
           '绕行计划':(w['first_avoid_plan'] or {}).get('plan_ms'),'实测驶出':g['departure_ms'],
           '车尾通过':g['rear_past_ms'],'稳定回归':g['stable_return_ms'],'最小净距':w['min_clearance_ms'],
           '最小扫掠下界':w['min_swept_clearance_ms'],'C1 制动':s.get('accepted_brake_ms'),
           '下拍施加':s.get('applied_brake_ms'),'新减速起点':s.get('new_deceleration_ms'),
           '主车零速':s.get('zero_ms'),'C1 停稳':s.get('c1_stop_ms'),'停稳反馈':s.get('business_stop_ms')}
    if w['side']:
        times.update({'侧车起步':g['side_start_ms'],'侧车位移':g['side_displaced_ms'],
                      '车尾越过':g['side_rear_past_lead_front_ms'],'截面分离':g['side_section_clear_ms'],
                      '纵向余量':g['side_slot_swept_ms'],'侧车冲突':w['first_side_conflict_ms'],
                      '占用时冲突':w['occupied_side_conflict_ms']})
    return {k:v for k,v in times.items() if v is not None}


def _frame(w,record,t):
    raw=w.js("""(root=>({ms:Number(root.dataset.driveMs),
        values:[...root.querySelectorAll('b')].map(b=>[b.dataset.driveField,JSON.parse(b.dataset.driveRaw),b.innerText])}))
        ("""+q(BOX+' .drive-readout')+')')
    frame=record.at(t)['frame']
    prev=record.at(t-50)['frame'] if t else None
    from p2_product.drive_clearance import _read, _section
    c=_read(frame,t,len(frame['objects'])>1)
    _section(c)
    parts=dict(sim_ms=t,ego_x_m=frame['x'],ego_mps=frame['speed'],ego_front_x_m=c.bounds[1],
               lead_rear_x_m=c.lead.bounds[0],lead_x_m=c.lead.x,lead_mps=c.lead.v,
               side_mps=c.side.v if c.side else None,side_x_m=c.side.x if c.side else None,
               side_rear_minus_lead_front_m=c.space,longitudinal_slot_excess_m=c.slot,
               section_blocked=c.blocked)
    values=_sample(frame,prev,parts)
    ensure(raw['ms']==t==frame['sim_ms'] and len(values)==len(raw['values'])==41,
           '所选时间或原始字段数不符')
    for (name,value,label),key,actual in zip(raw['values'],_NAMES,values,strict=True):
        ensure(name==key and value==actual
               and isinstance(value,bool)==isinstance(actual,bool) and label.strip(),
               '选帧与原始读数不符 · '+key+' · '+str(t))
    return raw['values']


def _select(w,record,t):
    box=q(BOX+' input[type="range"]')
    w.js('(b=>{b.value="'+str(t)+'";b.dispatchEvent(new Event("input",{bubbles:true}))})('+box+')')
    ensure(w.js(q(BOX+' [data-drive-cursor]')+'.dataset.driveCursor')==str(t),'选帧时钟没有前进')
    return _frame(w,record,t)


def _surface(w,row,record,proof,label,light):
    ident=row['run_id']
    w.wait(q(BOX)+'?.open')
    footer=q(BOX+' footer output')
    status=w.wait('(()=>{const s='+footer+'?.textContent;return s&&!s.startsWith("正在")&&s})()',timeout=60)
    ensure(w.js(q(BOX)+'.dataset.driveVerified')==ident,'原件核验失败 · '+status)
    detail=w.js("""(root=>{
        const body=root.querySelector('section'),c=body.querySelector('.drive-chart canvas')
        const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data
        const colors=[[67,223,198],[128,182,255],[255,196,132],[213,156,255],[255,146,167]]
        if(body.querySelector('[data-drive-series=side_mps]'))colors.push([167,220,116])
        const count=colors.map(()=>0)
        for(let i=0;i<pixels.length;i+=4)
          colors.forEach(([r,g,b],n)=>{if(pixels[i]===r&&pixels[i+1]===g&&pixels[i+2]===b)count[n]++})
        return {pixels:count,fit:[root,body,...body.querySelectorAll('.drive-chart,.drive-readout,.drive-part,.drive-controls')]
             .every(x=>x.scrollWidth<=x.clientWidth+1),
          links:[...body.querySelectorAll('[data-drive-at]')].map(b=>[b.dataset.driveKey,Number(b.dataset.driveAt)]),
          cursor:Number(root.querySelector('[data-drive-cursor]').dataset.driveCursor),
          verdict:body.querySelector('.drive-status strong').textContent,
          parts:[...body.querySelectorAll('.drive-part')].map(x=>x.innerText),
          sources:body.querySelector('.drive-help').textContent}
        })("""+q(BOX)+')')
    initial=proof['planner_used_ms']
    ensure(detail['fit'] and detail['verdict']==row['verdict'] and all(n>10 for n in detail['pixels'])
           and ident in detail['sources'] and row['evidence']['archive']['route.json'] in detail['sources']
           and detail['cursor']==initial and len(detail['parts'])==(4 if proof['side'] else 3),
           '实录曲线、原判、版面或来源异常 · '+str(detail)[:630])
    ensure(dict(detail['links'])==_events(proof) and len(detail['links'])==len(_events(proof)),
           '事件按钮缺失、重复或错帧 · '+str(detail['links']))
    if proof.get('stationary') and proof['stationary']['new_deceleration_ms'] is None:
        ensure('新减速起点 · 未证实' in detail['parts'][-1],'已有制动被显示为新减速起点')
    detail['initial_values']=_frame(w,record,initial)
    if light:
        w.click(q(BOX+' [data-drive-theme-switch]'))
        w.wait(q(BOX)+'.dataset.driveTheme==="light"')
    picture(w,label+'-chart',run_id=ident,ms=initial)
    w.click(q(BOX+' canvas'))
    current=int(w.wait('(()=>{const v=Number('+q(BOX+' [data-drive-cursor]')+
                       '.dataset.driveCursor);return v!=='+str(initial)+'&&v})()'))
    ensure(current%50==0 and 0<current<record.manifest['last_ms'],'曲线选帧超出实录')
    detail.update(selected=_frame(w,record,current),clicked_ms=current,theme='light' if light else 'dark')
    detail['first_values']=_select(w,record,0)
    detail['last_values']=_select(w,record,record.manifest['last_ms'])
    detail['landmarks']={str(t):_select(w,record,t) for t in sorted(set(_events(proof).values()))}
    return detail


def run(w,service,positions=None):
    ensure(not positions and not service.historical and not service.sessions and not service.actions.supported
           and getattr(service.catalog,'diagnostics',False),'只读点验只允许封闭的工程记录')
    rows=service.get('/api/p2/report',{})['runs']
    selected=[r for r in rows if (r.get('obligations',{}).get('events',{}).get('timed_follow') or {}).get('kind')=='drive']
    ensure(selected and len({r['run_id'] for r in selected})==len(selected),'缺少完整故障占道实录')
    checks=[]
    for row in selected:
        ident,n=row['run_id'],row['slot']
        events=row['obligations']['events']
        proof=dict(events['timed_follow'],stationary=events.get('stationary'))
        record=service.catalog.get(ident)
        links=None
        for entry,width,height in [('report',1600,960),('playlist',1200,720)]:
            w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
            host='#t100-p2-dialog' if entry=='report' else '#t100-project-recordings'
            action=q(host+' button[data-drive-run="'+ident+'"]')
            for mode in ('event','selected'):
                if entry=='report':
                    w.click(q('#t100-p2-report'))
                    report_row(w,row,action)
                w.wait('!!'+action)
                w.click(action)
                label=f'drive-{n}-{entry}-{mode}'
                shown=_surface(w,row,record,proof,label,mode=='selected')
                ensure(links is None or links==shown['links'],'两个入口的事件表不一致')
                links=shown['links']
                key='LP 采用' if entry=='report' else ('截面分离' if proof['geometry']['side_section_clear_ms']
                                                   else '通道阻塞' if n==2269 else '主车零速')
                if mode=='event':
                    button=q(BOX+' button[data-drive-key="'+key+'"]')
                    target=_events(proof)[key]
                else:
                    button=q(BOX+' [data-drive-play]')
                    target=proof['first_open_packet_ms'] if entry=='report' else (
                        proof['geometry']['side_slot_swept_ms'] or proof['stationary']['applied_brake_ms'])
                shown['target_values']=_select(w,record,target)
                focus=button if mode=='event' else q(BOX+' .drive-readout')
                w.js(focus+'.scrollIntoView({block:"center"})')
                picture(w,label+'-readout',run_id=ident,ms=target)
                w.js(button+'.scrollIntoView({block:"center"})')
                ensure(w.js("""(b=>{const r=b.getBoundingClientRect();return b.contains(
                    document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})("""+button+')'),
                    '播放按钮被遮挡')
                w.click(button)
                w.wait('!'+q(BOX),timeout=60)
                view=product_painted(w,record,target)
                ensure(view['run_id']==ident and view['t']==target,'跳转后实录身份或时刻不符')
                picture(w,label+'-frame',view=view)
                append(w.work,'drive-review.jsonl',dict(entry=entry,mode=mode,width=width,height=height,slot=n,
                       run_id=ident,at_ms=target,view=view,shown=shown))
                exit_player(w)
                checks.append(dict(entry=entry,mode=mode,slot=n,run_id=ident,ms=target))
                print('DRIVE_REVIEW_OK',n,entry,mode,target,flush=True)
        w.call('Emulation.clearDeviceMetricsOverride')
    for index,row in enumerate(selected):
        inspect_record(w,service,row,index==0)
    ensure(not service.sessions and not service.actions.supported,'只读点验期间出现派发操作')
    return dict(slots=[r['slot'] for r in selected],results=checks,openings=len(checks)+2*len(selected))
