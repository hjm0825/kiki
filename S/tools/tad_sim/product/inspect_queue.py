"""Exercise actual Q22 road rights, motion and playback in the native S workbench."""
from P2.tests.native_review import q
from .contract import ensure
from .inspect_trace import exit_player
from .queue_review import _NAMES, _sample
from .verify import append, inspect_record, picture, product_painted, report_row

BOX='#product-queue-review'


def _events(w):
    times={'距离触发':w['distance_trigger_ms'],'前车减速':w['brake_ms'],'前车零速':w['stop_ms'],
           '停因复核':w['review_ms'],'前车起步':w['restart_ms'],'计时清除':w['cleared_ms'],
           '前车位移':w['lead_displaced_ms'],'降速指令':w['first_command_ms'],'新减速起点':w['measured_brake_ms'],
           '低速起点':w['ego_low_ms'],'主车零速':w['ego_zero_ms'],'业务停稳':w['ego_stop_ms'],
           'C1 停稳':w['c1_stop_ms'],'停稳反馈':w['feedback_stop_ms'],'驱动指令':w['drive_ms'],
           '主车起步':w['ego_start_ms'],'首次位移':w['ego_displaced_ms'],'恢复跟车':w['recovered_ms']}
    p=w['permit']
    if p:
        times.update({'停车约束':w['rule_first_ms'],'LP 响应':w['lp_rule_ms'],'主车到区':p['entered_ms'],
                      '前车放行':p['lead_release_ms'],'许可发送':p['sent_ms'],'LD 实收':p['accepted_ms'],
                      '约束解除':p['released_ms'],'回显':p['reply_ms'],'可执行轨迹':p['motion_clear_ms'],
                      '许可后驱动':p['first_drive_ms'],'许可后起步':p['actual_start_ms'],'越线':p['crossing_ms'],
                      '离区':p['exit_ms'],'LD 访问结束':p['ld_exit_ms']})
    else:
        times.update({'借道权限':w['road_receipt']['source_ms'],'跟停反馈':w['feedback_stop_ms'],
                      '前车恢复':w['clear_ms'],'最小净距':w['min_clearance_ms'],'最小扫掠下界':w['min_swept_clearance_ms']})
    return {k:v for k,v in times.items() if v is not None}


def _frame(w,record,t):
    raw=w.js("""(root=>({ms:Number(root.dataset.queueMs),
        values:[...root.querySelectorAll('b')].map(b=>[b.dataset.queueField,JSON.parse(b.dataset.queueRaw),b.innerText])}))
        ("""+q(BOX+' .queue-readout')+')')
    frame=record.at(t)['frame']
    prev=record.at(t-50)['frame'] if t else None
    values=_sample(frame,prev)
    ensure(raw['ms']==t==frame['sim_ms'] and len(values)==len(raw['values'])==33,
           '所选时间或原始字段数不符')
    for (name,value,label),key,actual in zip(raw['values'],_NAMES,values,strict=True):
        ensure(name==key and value==actual
               and isinstance(value,bool)==isinstance(actual,bool) and label.strip(),
               '选帧与原始读数不符 · '+key+' · '+str(t))
    return raw['values']


def _select(w,record,t):
    box=q(BOX+' input[type="range"]')
    w.js('(b=>{b.value="'+str(t)+'";b.dispatchEvent(new Event("input",{bubbles:true}))})('+box+')')
    ensure(w.js(q(BOX+' [data-queue-cursor]')+'.dataset.queueCursor')==str(t),'选帧时钟没有前进')
    return _frame(w,record,t)


def _surface(w,row,record,proof,label,light):
    ident=row['run_id']
    w.wait(q(BOX)+'?.open')
    footer=q(BOX+' footer output')
    status=w.wait('(()=>{const s='+footer+'?.textContent;return s&&!s.startsWith("正在")&&s})()',timeout=60)
    ensure(w.js(q(BOX)+'.dataset.queueVerified')==ident,'原件核验失败 · '+status)
    detail=w.js("""(root=>{
        const body=root.querySelector('section'),c=body.querySelector('.queue-chart canvas')
        const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data
        const count=[0,0,0,0],colors=[[67,223,198],[128,182,255],[255,196,132],[213,156,255]]
        for(let i=0;i<pixels.length;i+=4)
          colors.forEach(([r,g,b],n)=>{if(pixels[i]===r&&pixels[i+1]===g&&pixels[i+2]===b)count[n]++})
        return {pixels:count,fit:[root,body,...body.querySelectorAll('.queue-chart,.queue-readout,.queue-part,.queue-controls')]
             .every(x=>x.scrollWidth<=x.clientWidth+1),
          links:[...body.querySelectorAll('[data-queue-at]')].map(b=>[b.dataset.queueKey,Number(b.dataset.queueAt)]),
          cursor:Number(root.querySelector('[data-queue-cursor]').dataset.queueCursor),
          verdict:body.querySelector('.queue-status strong').textContent,
          parts:[...body.querySelectorAll('.queue-part')].map(x=>x.innerText),
          sources:body.querySelector('.queue-help').textContent}
        })("""+q(BOX)+')')
    initial=proof['permit']['sent_ms'] if proof['permit'] else proof['review_ms']
    ensure(detail['fit'] and detail['verdict']==row['verdict'] and all(n>10 for n in detail['pixels'])
           and ident in detail['sources'] and row['evidence']['archive']['route.json'] in detail['sources']
           and detail['cursor']==initial and len(detail['parts'])==3,
           '许可曲线、原判、版面或来源异常 · '+str(detail)[:630])
    ensure(dict(detail['links'])==_events(proof) and len(detail['links'])==len(_events(proof)),
           '事件按钮缺失、重复或错帧 · '+str(detail['links']))
    if proof['measured_brake_ms'] is None:
        ensure('新减速起点 · 未证实' in detail['parts'][-1],'已有制动被显示为新减速起点')
    detail['initial_values']=_frame(w,record,initial)
    if light:
        w.click(q(BOX+' [data-queue-theme-switch]'))
        w.wait(q(BOX)+'.dataset.queueTheme==="light"')
    picture(w,label+'-chart',run_id=ident,ms=initial)
    w.click(q(BOX+' canvas'))
    current=int(w.wait('(()=>{const v=Number('+q(BOX+' [data-queue-cursor]')+
                       '.dataset.queueCursor);return v!=='+str(initial)+'&&v})()'))
    ensure(current%50==0 and 0<current<record.manifest['last_ms'],'曲线选帧超出实录')
    detail.update(selected=_frame(w,record,current),clicked_ms=current,theme='light' if light else 'dark')
    detail['first_values']=_select(w,record,0)
    detail['last_values']=_select(w,record,record.manifest['last_ms'])
    return detail


def run(w,service,positions=None):
    ensure(not positions and not service.historical and not service.sessions and not service.actions.supported
           and getattr(service.catalog,'diagnostics',False),'只读点验只允许封闭的工程记录')
    rows=service.get('/api/p2/report',{})['runs']
    selected=[r for r in rows if (r.get('obligations',{}).get('events',{}).get('timed_follow') or {}).get('kind')=='queue']
    ensure(selected and len({r['run_id'] for r in selected})==len(selected),'缺少完整停因与路权实录')
    checks=[]
    for row in selected:
        ident,n=row['run_id'],row['slot']
        proof=row['obligations']['events']['timed_follow']
        record=service.catalog.get(ident)
        links=None
        for entry,width,height in [('report',1600,960),('playlist',1200,720)]:
            w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
            host='#t100-p2-dialog' if entry=='report' else '#t100-project-recordings'
            action=q(host+' button[data-queue-run="'+ident+'"]')
            for mode in ('event','selected'):
                if entry=='report':
                    w.click(q('#t100-p2-report'))
                    report_row(w,row,action)
                w.wait('!!'+action)
                w.click(action)
                label=f'queue-{n}-{entry}-{mode}'
                shown=_surface(w,row,record,proof,label,mode=='selected')
                ensure(links is None or links==shown['links'],'两个入口的事件表不一致')
                links=shown['links']
                key=('LD 实收' if proof['permit'] else '停因复核') if entry=='report' else '主车起步'
                if mode=='event':
                    button=q(BOX+' button[data-queue-key="'+key+'"]')
                    target=_events(proof)[key]
                else:
                    button=q(BOX+' [data-queue-play]')
                    target=proof['review_ms'] if entry=='report' else proof['ego_start_ms']-50
                    if proof['permit']:
                        target=proof['permit']['reply_ms'] if entry=='report' else proof['permit']['crossing_ms']
                    elif entry=='report':
                        target=proof['road_receipt']['source_ms']
                shown['target_values']=_select(w,record,target)
                focus=button if mode=='event' else q(BOX+' .queue-readout')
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
                append(w.work,'queue-review.jsonl',dict(entry=entry,mode=mode,width=width,height=height,slot=n,
                       run_id=ident,at_ms=target,view=view,shown=shown))
                exit_player(w)
                checks.append(dict(entry=entry,mode=mode,slot=n,run_id=ident,ms=target))
                print('QUEUE_REVIEW_OK',n,entry,mode,target,flush=True)
        w.call('Emulation.clearDeviceMetricsOverride')
    for index,row in enumerate(selected):
        inspect_record(w,service,row,index==0)
    ensure(not service.sessions and not service.actions.supported,'只读点验期间出现派发操作')
    return dict(slots=[r['slot'] for r in selected],results=checks,openings=len(checks)+2*len(selected))
