"""Read-only, two-door desktop test of the engineering pause evidence."""
import json

from P2.tests.native_review import button, q
from .contract import ensure
from .inspect_trace import exit_player
from .verify import append, picture, product_painted, report_row

BOX = '#product-speed-timeline'
TIMES = ('pause_ms', 'first_zero_ms', 'first_c1_stopped_ms', 'nav_held_ms',
         'first_resume_ms', 'first_resume_applied_ms', 'first_motion_over_005_ms')


def _observations(record, proof):
    # Cross-check against independently retrieved native frames, not the rendered labels.
    times = [proof[k] for k in TIMES]
    frames = [record.at(ms)['frame'] for ms in times]
    pause, zero, stop, held, resume, applied, motion = frames
    earlier = record.at(times[1]-50)['frame']
    next_frame = record.at(times[-1]+50)['frame']
    raw = resume['p2']
    command = raw['control']
    old = command['diagnostics']['revoked_trajectory']
    ensure(all(f['sim_ms']==ms and f['p2']['context']['task']==record.run_id and f['collision'] is False
               for ms,f in zip(times,frames)) and pause['p2']['input']['events'][0]['command']=='pause'
           and pause['p2']['decision']['permission']['grant']==3 and earlier['speed']>0 and zero['speed']==0
           and stop['p2']['control']['receipt']['stopped'] is True
           and stop['p2']['control']['diagnostics']['stationary_ms']==1000
           and held['p2']['decision']['permission']['phase']=='held'
           and raw['input']['events'][0]['command']=='resume' and raw['decision']['permission']['grant']==4
           and command['receipt']['accepted'] is True and old['accepted'] is False and old['expired'] is True
           and raw['decision']['product']['composition']['active']['instance']==proof['resume_instance']
           and applied['control']['accepted'] is True and applied['control']['source_ms']==times[4]
           and applied['control']['throttle']==command['throttle']>0
           and record.at(times[-1]-50)['frame']['speed']<=.05<motion['speed'] and next_frame['speed']>.05,
           '七个时刻与原始记录不符')
    return times


def run(w, service, positions=None):
    ensure(not positions and not service.historical and not service.sessions and not service.actions.supported
           and getattr(service.catalog, 'diagnostics', False), '暂停时序只核对已关闭的工程录制')
    row, = service.get('/api/p2/report', {})['runs']
    ident = row['run_id']
    proof = row['evidence']['speed_pause']
    ensure(row['complete'] and row['recomputed'] and row['engineering'] and row['passed'] is False
           and row['metrics']['wait']['verdict']=='缺证' and proof['verified'] and proof['credit_ms']==0,
           '需要有原判缺证且已逐拍核实的速度工程实录')
    record = service.catalog.get(ident)
    times = _observations(record, proof)
    results = []
    for entry, width, height, target in [('report', 1366, 800, times[4]), ('playlist', 1200, 720, times[-1])]:
        w.call('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
        host = '#t100-p2-dialog' if entry=='report' else '#t100-project-recordings'
        action = q(host+' button[data-speed-run="'+ident+'"]')
        if entry=='report':
            w.click(q('#t100-p2-report'))
            report_row(w, row, action)
        w.wait('!!'+action)
        w.click(action)
        w.wait(q(BOX)+'?.open')
        line = q(BOX+' footer output')
        status = w.wait('(()=>{const s='+line+'?.textContent;return s&&!s.startsWith("正在")&&s})()',timeout=40)
        ensure(w.js(q(BOX)+'.dataset.speedVerified')==ident, '时序来源未核实 · '+status)
        visible = w.js("""(()=>{
          const box=document.querySelector('#product-speed-timeline')
          const time=Array.from(box.querySelectorAll('[data-speed-ms]'),button=>{
            const r=button.getBoundingClientRect(),root=box.querySelector('section').getBoundingClientRect()
            return [Number(button.dataset.speedMs),button.innerText,
                   r.left>=0&&r.right<=innerWidth&&r.top>=root.top-1&&r.bottom<=root.bottom+1&&
                   button.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))]
          })
          return {time,body:box.innerText,overflow:box.scrollWidth-box.clientWidth}
        })()""")
        ensure([x[0] for x in visible['time']]==times and
               all(text==f'{ms/1000:.3f} s' and hit for ms,text,hit in visible['time'])
               and visible['overflow']<=1 and '缺证' in visible['body'] and '抵扣量 0 ms' in visible['body']
               and str(proof['response_ms'])+' ms' in visible['body']
               and f"{proof['raw_wait_ms']/1000:.3f} s" in visible['body'], '时刻不可见或原判缺失 · '+str(visible))
        picture(w, 'speed-'+entry+'-timeline')
        w.click(q(BOX+' details > summary'))
        raw = json.loads(w.wait(q(BOX+' details pre')+'?.textContent'))
        ensure(raw==dict(timeline=proof, wait=row['metrics']['wait'], review=row['evidence']['review'],
                         archive=row['evidence']['archive']), '时序展开内容与复算来源或等待原判不符')
        w.click(q(BOX+' details > summary'))
        w.click(q(BOX+' button[data-speed-ms="'+str(target)+'"]'))
        w.wait('!'+q(BOX), timeout=40)
        observed = product_painted(w, record, target)
        picture(w, 'speed-'+entry+'-native')
        ensure(observed['t']==target, '原生回放未在所选实录帧暂停')
        results.append(dict(entry=entry, width=width, height=height, verified=visible, at_ms=target,
                            run_id=ident, view=observed, raw=raw))
        append(w.work,'speed-timeline.jsonl',results[-1])
        exit_player(w)
    ensure(not service.sessions and not service.actions.supported, '只读工程入口不得发车')
    return dict(slot=row['slot'],run_id=ident,openings=len(results),ticks=times,
                raw_wait_ms=proof['raw_wait_ms'],credit_ms=0,verdict=row['verdict'])
