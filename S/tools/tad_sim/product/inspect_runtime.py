"""Read-only native inspection of deployment identity, solve ownership and the five feedback pairs."""
import json

from P2.tests.native_review import button, q, seek
from .contract import ensure
from .inspect_trace import exit_player, gate
from .verify import append, picture, product_painted


PANEL = '#t100-analysis [data-composition]'
ROLES = ('map', 'gp', 'ld', 'lp', 'c1')


def _where(w, css):
    """Scroll the actual analysis pane and check hit testing as well as text bounds."""
    el = q(css)
    # The chart and markers are asynchronous. Retain the same target across
    # a layout change and still require a real, unclipped hit in this pane.
    check = """(()=>{
      const n=%s, scroller=document.querySelector('#t100-analysis>div')
      if(!n||!scroller||!n.closest('[data-composition]')?.open)return null
      n.scrollIntoView({block:'center',inline:'nearest'})
      const r=n.getBoundingClientRect(), b=scroller.getBoundingClientRect()
      const x=(r.left+r.right)/2,y=(r.top+r.bottom)/2
      if(!r.height||r.top<b.top-1||r.bottom>b.bottom+1||r.left<b.left-1||r.right>b.right+1||
         r.bottom>innerHeight+1||r.right>innerWidth+1||n.scrollWidth>n.clientWidth+1||
         !n.contains(document.elementFromPoint(x,y)))return null
      return {top:r.top,bottom:r.bottom,scroll:scroller.scrollTop,width:r.width}
    })()""" % el
    if css.endswith(' > summary'):
        check = check.replace("||!n.closest('[data-composition]')?.open", '')
    try:
        return w.wait(check, timeout=6)
    except TimeoutError:
        detail = w.js("""(()=>{
          const n=%s,b=document.querySelector('#t100-analysis>div')
          return {clock:document.querySelector('.native-viewports')?.dataset.time,
              open:n?.closest('[data-composition]')?.open,scroll:b?.scrollTop,
              box:n?.getBoundingClientRect().toJSON(),pane:b?.getBoundingClientRect().toJSON(),
              required:n?.scrollWidth,available:n?.clientWidth}
        })()""" % el)
        print('RUNTIME_BOUNDS',css,detail,flush=True)
        raise


def _inspect(w, record, t, entry, width):
    if w.js(q('.native-viewports')+'.dataset.time') != str(t):
        seek(w,t)
    view = product_painted(w,record,t)
    frame = record.at(t)['frame']
    raw = frame['p2']
    d = raw['decision']
    prod = d.get('product') or {}
    comp, feedback = prod.get('composition'), prod.get('feedback')
    guard = d.get('origin')=='independent_guard'
    title = q(PANEL+' > summary')
    panel = q(PANEL)
    w.wait(panel+'?.dataset.sourceMs==='+json.dumps(str(t)))
    ensure(w.js(panel+'.dataset.run')==record.run_id,'运行组合使用了其他实录')
    if not w.js(panel+'.open'):
        w.click(title)
    w.wait(panel+'.open')
    lines = w.js("Array.from("+panel+".querySelectorAll(':scope > section > p'),p=>[p.dataset.feedback||'',p.innerText])")
    message = ' '.join(row[1] for row in lines if not row[0])
    pairs = {k:v for k,v in lines if k}
    status = w.js(panel+'.dataset.composition')
    bounds = [_where(w,PANEL+' > summary')]
    if guard:
        ensure(status=='unverified' and '独立保护接管' in message and not pairs and '已发布' not in message,
               '独立保护被显示为已采用求解结果')
    else:
        ensure(comp and status==('published' if comp['published'] else 'idle') and
               bool(d['trajectory']) is comp['published'] and
               '当前授权号 '+str(d['permission']['grant']) in message and
               ('已发布' if comp['published'] else '未发布') in message, '本拍授权、发布或组合显示错误 · '+message)
        trial, active, attempt = (comp[k] for k in ('trial','active','attempt'))
        ensure(('试算 · ' in message)==bool(trial) and (not trial or
               trial['trial'] is True and '不用于发布' in message),'试算归属错误')
        control = raw.get('control') or {}
        receipt = control.get('receipt') or {}
        h = receipt.get('header') or {}
        z = control.get('diagnostics') or {}
        grant = d['permission']
        accepted = (receipt.get('accepted') is True and receipt.get('grant')==grant['grant']
                    and h.get('context')==raw['context'] and h.get('source')=='c1' and h.get('instance')==record.run_id
                    and h.get('stamp_ms')==t and h.get('sequence')==t//50+1==z.get('request_seq')
                    and h.get('expires_ms',0)>t and z.get('lease_received') is True
                    and z.get('lease_enabled') is grant['move'] and z.get('lease_reason')=='accepted'
                    and z.get('authority_phase')==grant['phase'] and z.get('authority_reason')==grant['reason'])
        confirmed = accepted and frame.get('failed')==''
        disposition = 'confirmed' if confirmed else 'rejected' if receipt.get('accepted') is False else 'unverified'
        ensure(w.js(q(PANEL+' [data-control]')+'.dataset.control')==disposition
               and ('同拍 C1 · 已受理' in message)==accepted, '同拍 C1 实收、授权或拒绝状态显示错误')
        if comp.get('handover') and not confirmed:
            ensure(w.js(q(PANEL+' [data-handover]')+'.dataset.handover')=='unconfirmed' and
                   '控制执行未核实' in message and '切换已完成' not in message
                   and '实际采用 ' not in message, '未确认控制却显示完成切换')
        elif comp.get('handover'):
            change=comp['handover']
            worker=prod['lp_instance']
            ensure(w.js(q(PANEL+' [data-handover]')+'.dataset.handover')==change['outcome'] and
                   ('切换已完成' if change['outcome']=='switched' else '候选被拒绝，原插件已重新求解') in message
                   and '实际采用 '+worker['speed'] in message and worker['speed']==active['speed_used']
                   and '独立试算峰速 '+format(worker['last_trial_peak_mps'],'.3f')+' m/s' in message
                   and change['candidate']==trial and active==attempt and active['trial'] is False,
                   '切换或失败回退显示与独立进程回执不符')
        if attempt:
            expected = '求解尝试 · 授权号 '+str(attempt['grant'])+' · '+('已采用' if active else '未采用')
            ensure(expected in message and not attempt['trial'],'尝试与实际采用混淆')
        if active:
            ensure(active==attempt and d['permission']['move'] and d['permission']['grant']==active['grant'] and
                   '组合实例 '+str(active['instance']) in message and active['behavior'] in message and
                   all((active[k+'_used'] or '未调用') in message for k in ('path','speed')), '活动组合不符')
        else:
            ensure('本拍无已采用的求解结果' in message and '组合实例 ' not in message,'旧组合被误用')
        if (feedback or {}).get('evaluated'):
            ensure(tuple(pairs)==ROLES and sum(bool(k) for k,_ in lines)==5 and
                   '前拍 C1 授权号 '+str(raw['input']['receipt']['grant']) in message,'五路回执不完整')
            for role in ROLES:
                hits = [e for e in feedback['tracks'] if e['source']==role]
                ensure(len(hits)==2 and {e['track'] for e in hits}=={'health','business'},'反馈记录不唯一')
                for e in hits:
                    text = ('健康 ' if e['track']=='health' else '业务 ')+('有效' if e['usable'] else '不可用')
                    text += ' · '+e['code']+' · '+format(e['source_ns']/1e9,'.3f')+' s'
                    ensure(text in pairs[role] and e['instance']==record.run_id and
                           e['source_ns']<=t*1000000<e['deadline_ns'],'来源、时效或显示有误 · '+role)
                bounds.append(_where(w,PANEL+' [data-feedback="'+role+'"]'))
        else:
            ensure(not pairs and '未取得完整的发布前评估' in message,'未评估帧显示了有效反馈')
    label = 'runtime-'+entry+'-'+str(t)
    _where(w,PANEL+' > section > p:first-child')
    picture(w,label,run_id=record.run_id,ms=t,view=view)
    objects = [raw['product']['installation'],comp,feedback,prod.get('lp_instance')]
    values = [v for v in objects if v is not None]
    children = panel+".querySelectorAll(':scope > section > details')"
    ensure(w.js(children+'.length')==len(values),'固定原件数不符')
    for i,value in enumerate(values):
        item = children+'['+str(i)+']'
        w.click(item+".querySelector('summary')")
        shown = json.loads(w.wait(item+".querySelector('pre')?.textContent"))
        ensure(shown==value,'展开原件与归档不同 · '+str(i))
        if i==1 and t==50:
            picture(w,label+'-expanded',ms=t)
        w.click(item+".querySelector('summary')")
        w.wait('!'+item+'.open')
    w.click(title)
    w.wait('!'+panel+'.open')
    w.click(title)
    w.wait(panel+'.open')
    result = dict(ms=t,status=status,entry=entry,width=width,run_id=record.run_id,
                  message=message,rows=pairs,bounds=bounds,raw_count=len(values),guard=guard,
                  trial=bool((comp or {}).get('trial')),active=bool((comp or {}).get('active')),
                  attempted=bool((comp or {}).get('attempt')),published=bool((comp or {}).get('published')))
    append(w.work,'runtime.jsonl',result)
    return result


def run(w,service,positions=None):
    ensure(not positions and not service.historical and not service.sessions and not service.actions.supported and
           getattr(service.catalog,'diagnostics',False),'运行组合核验须从工程诊断入口进入')
    row, = service.get('/api/p2/report',{})['runs']
    ensure(row['complete'] and row.get('recomputed') and row['engineering'] and row['passed'] is False,
           '需有一条完整的工程诊断实录')
    record = service.catalog.get(row['run_id'])
    last = record.manifest['last_ms']
    events = (row.get('obligations') or {}).get('events') or {}
    middle = (events.get('s03_readback') or {}).get('trigger_ms') or last//100*50
    extra = set()
    if events.get('profile','').startswith('P2-speed-'):
        for name in ('pause_ms','held_ms','resume_ms'):
            ms=events.get(name)
            ensure(type(ms) is int and 0<ms<last,'插件演练缺少暂停或恢复依据')
            extra.add(ms)
        extra.update([events['resume_ms']-50,events['resume_ms']+50])
    stamps = sorted({0,min(50,last),middle,last}|extra)
    observations = []
    for entry,width,height in [('report',1600,960),('playlist',1366,800)]:
        w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
        if entry=='report':
            gate(w,row)
        else:
            w.click(q('#t100-project-recordings button[data-run-id="'+record.run_id+'"]'))
        product_painted(w,record,row['at_ms'])
        w.click(button('#t100-decision','时间线与证据'))
        w.wait('!!'+q(PANEL))
        if entry=='report':
            w.click(button('#t100-analysis','展开'))
            w.wait('!!'+q('#t100-analysis.wide'))
        for t in stamps:
            observations.append(_inspect(w,record,t,entry,width))
            print('RUNTIME_FRAME_OK',entry,width,t,observations[-1]['status'],flush=True)
        w.click(button('#t100-analysis','收起分析'))
        exit_player(w)
    ensure(not service.sessions and not service.actions.supported,'只读点验被错误派发')
    return dict(slot=row['slot'],run_id=record.run_id,openings=2,observations=len(observations),ticks=stamps)
