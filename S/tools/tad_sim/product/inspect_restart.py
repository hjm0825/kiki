"""Exercise Q22.15 phase, authority, measured lead movement and playback in the native S workbench."""
from P2.tests.native_review import q
from .contract import ensure
from .inspect_trace import exit_player
from .restart_review import _NAMES, _sample
from .verify import append, inspect_record, picture, product_painted, report_row

BOX='#product-restart-review'


def _events(w):
    g=w['geometry']
    s=w.get('stationary') or {}
    times={'LD 实收':w['permission_ms'],'LP 跟车':w['lead_received_ms'],'停因复核':w['first_review_ms'],
           '主车起步':w['start_moving_ms'],'最小净距':w['min_clearance_ms'],'最小扫掠下界':w['min_swept_clearance_ms'],
           '首次跨线':g['first_line_crossing_ms'],'目标过零':g['first_target_crossing_ms'],'有效触发':g['trigger_ms'],
           '前车起速':g['lead_restarted_ms'],'首段位移':g['lead_displaced_ms'],'达到 1 m/s':g['lead_at_target_ms'],
           '停车轨迹':w['first_hold_ms'],'C1 制动':s.get('accepted_brake_ms'),'下拍施加':s.get('applied_brake_ms'),
           '主车零速':w['zero_ms'],'C1 停稳':w['c1_stop_ms'],'停稳反馈':w['business_stop_ms']}
    return {k:v for k,v in times.items() if v is not None}


def _frame(w,record,t):
    raw=w.js("""(root=>({ms:Number(root.dataset.restartMs),
        values:[...root.querySelectorAll('b')].map(b=>[b.dataset.restartField,JSON.parse(b.dataset.restartRaw),b.innerText])}))
        ("""+q(BOX+' .restart-readout')+')')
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
    ensure(w.js(q(BOX+' [data-restart-cursor]')+'.dataset.restartCursor')==str(t),'选帧时钟没有前进')
    return _frame(w,record,t)


def _surface(w,row,record,proof,label,light):
    ident=row['run_id']
    w.wait(q(BOX)+'?.open')
    footer=q(BOX+' footer output')
    status=w.wait('(()=>{const s='+footer+'?.textContent;return s&&!s.startsWith("正在")&&s})()',timeout=60)
    ensure(w.js(q(BOX)+'.dataset.restartVerified')==ident,'原件核验失败 · '+status)
    detail=w.js("""(root=>{
        const body=root.querySelector('section'),c=body.querySelector('.restart-chart canvas')
        const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data
        const colors=[[67,223,198],[128,182,255],[255,196,132],[213,156,255],[255,146,167]]
        const count=colors.map(()=>0)
        for(let i=0;i<pixels.length;i+=4)
          colors.forEach(([r,g,b],n)=>{if(pixels[i]===r&&pixels[i+1]===g&&pixels[i+2]===b)count[n]++})
        return {pixels:count,fit:[root,body,...body.querySelectorAll('.restart-chart,.restart-readout,.restart-part,.restart-controls')]
             .every(x=>x.scrollWidth<=x.clientWidth+1),
          links:[...body.querySelectorAll('[data-restart-at]')].map(b=>[b.dataset.restartKey,Number(b.dataset.restartAt)]),
          cursor:Number(root.querySelector('[data-restart-cursor]').dataset.restartCursor),
          verdict:body.querySelector('.restart-status strong').textContent,
          parts:[...body.querySelectorAll('.restart-part')].map(x=>x.innerText),
          sources:body.querySelector('.restart-help').textContent}
        })("""+q(BOX)+')')
    initial=proof['geometry']['trigger_ms'] or proof['first_review_ms'] or row['at_ms']
    ensure(detail['fit'] and detail['verdict']==row['verdict'] and all(n>10 for n in detail['pixels'])
           and ident in detail['sources'] and row['evidence']['archive']['route.json'] in detail['sources']
           and detail['cursor']==initial and len(detail['parts'])==3,
           '实录曲线、原判、版面或来源异常 · '+str(detail)[:630])
    ensure(dict(detail['links'])==_events(proof) and len(detail['links'])==len(_events(proof)),
           '事件按钮缺失、重复或错帧 · '+str(detail['links']))
    if not proof['geometry']['triggered']:
        ensure('未触发' in status or '未触发' in ' '.join(detail['parts']) or '未触发' in detail['verdict'],
               '完整观察窗未触发的原判没有显示')
    detail['initial_values']=_frame(w,record,initial)
    if light:
        w.click(q(BOX+' [data-restart-theme-switch]'))
        w.wait(q(BOX)+'.dataset.restartTheme==="light"')
    picture(w,label+'-chart',run_id=ident,ms=initial)
    w.click(q(BOX+' canvas'))
    current=int(w.wait('(()=>{const v=Number('+q(BOX+' [data-restart-cursor]')+
                       '.dataset.restartCursor);return v!=='+str(initial)+'&&v})()'))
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
    selected=[r for r in rows if (r.get('obligations',{}).get('events',{}).get('timed_follow') or {}).get('kind')=='restart']
    ensure(selected and len({r['run_id'] for r in selected})==len(selected),'缺少完整前车起步观察档')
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
            action=q(host+' button[data-restart-run="'+ident+'"]')
            for mode in ('event','selected'):
                if entry=='report':
                    w.click(q('#t100-p2-report'))
                    report_row(w,row,action)
                w.wait('!!'+action)
                w.click(action)
                label=f'restart-{n}-{entry}-{mode}'
                shown=_surface(w,row,record,proof,label,mode=='selected')
                ensure(links is None or links==shown['links'],'两个入口的事件表不一致')
                links=shown['links']
                key='停因复核' if entry=='report' else '主车零速'
                if mode=='event':
                    button=q(BOX+' button[data-restart-key="'+key+'"]')
                    target=_events(proof)[key]
                else:
                    button=q(BOX+' [data-restart-play]')
                    target=proof['permission_ms'] if entry=='report' else proof['stationary']['applied_brake_ms']
                shown['target_values']=_select(w,record,target)
                focus=button if mode=='event' else q(BOX+' .restart-readout')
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
                append(w.work,'restart-review.jsonl',dict(entry=entry,mode=mode,width=width,height=height,slot=n,
                       run_id=ident,at_ms=target,view=view,shown=shown))
                exit_player(w)
                checks.append(dict(entry=entry,mode=mode,slot=n,run_id=ident,ms=target))
                print('RESTART_REVIEW_OK',n,entry,mode,target,flush=True)
        w.call('Emulation.clearDeviceMetricsOverride')
    for index,row in enumerate(selected):
        inspect_record(w,service,row,index==0)
    ensure(not service.sessions and not service.actions.supported,'只读点验期间出现派发操作')
    return dict(slots=[r['slot'] for r in selected],results=checks,openings=len(checks)+2*len(selected))
