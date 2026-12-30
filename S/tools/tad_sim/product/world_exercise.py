"""Single engineering drive for Q11/11.1 and Q14.1. Never retry a native action."""
import json
import time

from P2.tests.native_review import button, q

from .contract import WORLD, ensure, token
from .exercise import (FOLLOW, OUTPUT, PANEL, PHASE, check_archived, click_current, issue, recorded_reply,
                       stage, viewport)
from .verify import append, picture, product_painted, select_slot

CLOCK = q(PANEL+' .p2-world')
SLIDER = q('#t100-replay-time')


def posted(w, service, ident, action, mode='', *, follow_fault=False, live_freeze=False):
    selector = PANEL+' [data-operation="'+action+'"]'+('[data-mode="'+mode+'"]' if mode else '')
    previous = w.js(OUTPUT+'.dataset.request') or ''
    if action in ('pause','resume','cancel') or (action=='freeze' and live_freeze):
        click_current(w, q(selector))
    else:
        w.click(q(selector))
    if follow_fault:
        # A moving C1 watchdog refusal can open the fault view before the
        # original unfreeze response paints. Restore that response once.
        view = w.wait("""(()=>{
          const d=%s?.dataset
          if(!%s && %s?.dataset.fault)return 'fault'
          if(d?.action===%s&&d.request!==%s&&['applied','rejected','unknown'].includes(d.status))
            return 'response'
        })()""" % (OUTPUT, PHASE, q(PANEL), json.dumps(action), json.dumps(previous)), 23)
        if view=='fault':
            append(w.work,'world.jsonl',dict(auto_fault=w.js(q(PANEL)+'.dataset.fault')))
            w.click(q(PANEL+' .p2-close'))
            w.click(button('#t100-decision','运行干预'))
    final = w.wait("""(()=>{
      const n=%s,d=n?.dataset
      if(d?.action===%s&&d.request!==%s&&['applied','rejected','unknown'].includes(d.status))
        return {...d,text:n.textContent}
    })()""" % (OUTPUT, json.dumps(action), json.dumps(previous)), 23)
    append(w.work, 'world.jsonl', dict(display=final))
    ensure(token(final['request']) and final['run']==ident and final['status']=='applied',
           '未取得当前世界操作执行回执 · '+str(final))
    reply = recorded_reply(service, ident, final['request'])
    body = service.catalog.pending[final['request']][1]
    ensure(reply and reply['status']==final['status'] and reply['action']==action and
           reply['request_id']==final['request'] and reply['run_id']==ident and
           reply['reason'] in final['text'] and int(final['source'])==reply['source_ms'] and
           int(final['at'])==body['at_ms'], '屏幕与世界原始回执不一致')
    append(w.work, 'world.jsonl', dict(request=body, reply=reply))
    return reply


def frozen_view(w, ident, ms):
    w.wait(CLOCK+'.dataset.frozen==="true" && Number('+CLOCK+'.dataset.source)==='+str(ms)+
           ' && Number('+SLIDER+'.max)==='+str(ms)+' && Number('+PHASE+'.dataset.time)==='+str(ms), 8)
    row = stage(w,'held',ms)
    ensure(row['run']==ident and row['stopped']=='true' and int(row['time'])==ms and
           w.js(q(PANEL+' [data-operation=resume]')+'.disabled') and
           w.js(q(PANEL+' [data-operation=cancel]')+'.disabled') and
           w.js(q(PANEL+' [data-operation=freeze]')+'.disabled'), '世界冻结不应发送车辆命令')
    w.wait('!'+q(PANEL+' [data-operation=unfreeze]')+'.disabled', 4)
    return row


def key(w, name, code, **modifiers):
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent', type=kind, key=name, code='KeyA' if name=='a' else name,
               windowsVirtualKeyCode=code, **modifiers)


def custom(w, seconds, value):
    amount = q(PANEL+' input[name=steps]')
    unit = q(PANEL+' select[name=step_unit]')
    w.click(amount)
    if seconds and w.js(unit+'.value')=='steps':
        key(w,'Tab',9,modifiers=8)
        w.wait('document.activeElement==='+unit,3)
        key(w,'ArrowDown',40)
        w.wait(unit+'.value==="duration_ms"',3)
        w.click(amount)
    key(w,'a',65,modifiers=2)
    w.call('Input.insertText', text=str(value))
    w.wait(amount+'.valueAsNumber==='+str(value),3)


def held(run, ms, grant):
    packet = run.at(ms)
    f = packet['frame']
    p = f['p2']
    nav, control = p['decision']['permission'], p['control']
    r = control['receipt']
    h = r['header']
    ensure(packet['status']=='ok' and not packet['gaps'] and
           f['world']['token']==run.run_id==p['context']['task']==h['instance'] and
           f['world']['epoch']==p['context']['epoch'] and h['source']=='c1' and
           f['sim_ms']==f['sdk_ms']==f['world']['ms']==h['stamp_ms']==ms and
           nav['context']==p['context']==h['context'] and nav['grant']==grant==r['grant'] and
           nav['phase']=='held' and not nav['move'] and r['accepted'] is True and r['stopped'] is True and
           abs(f['speed'])<=.005 and control['throttle']==0 and control['brake']>0 and not f['failed'],
           '世界冻结或步进期间单车停稳回执不连续 · '+str(ms))
    return f


def archive(catalog, run, replies, grant):
    session = catalog.state/'sessions'/run.run_id
    trace = json.loads((session/'dispatch-deadlines.json').read_bytes())
    rows = [json.loads(line) for line in (session/'world-control.jsonl').read_bytes().splitlines()]
    ensure(rows[-1]['event']=='returned' and trace['token']==run.run_id and
           len(trace['steps'])==run.listing()['frame_count'] and all(r['run_id']==run.run_id for r in rows),
           '协调器交互日志、原生调度与实录不完整')
    requested = [r['message']['request'] for r in rows if r['event']=='requested']
    ensure(requested==[catalog.pending[x['request_id']][1] for x in replies] and
           [r['reply'] for r in rows if r['event']=='state' and r['reply']]==replies and
           len({x['request_id'] for x in replies})==len(replies), '交互请求或回执重复、错配或缺失')
    observed = []
    for row in rows:
        if row['event']!='sample':
            continue
        sample = row['stamp']
        ms = sample['ms']
        actual = trace['steps'][ms//50]
        ensure(sample['count']==actual['seq']==ms//50+1 and actual['sdk_ms']==ms and
               actual['received_ns']==sample['received_ns'] and actual['packet_sha256']==sample['packet_sha256'],
               '协调器调度原始包与交互回读错配')
        f = held(run, ms, grant)
        z = f['p2']['control'].get('diagnostics') or {}
        observed.append(dict(ms=ms, x=f['x'], y=f['y'], speed=f['speed'], grant=grant,
                             lease_gap_s=z.get('lease_gap_s'), lease_closed=z.get('lease_closed'),
                             events=len(f['world']['results'])))
    expected = list(range(replies[0]['source_ms'], replies[-1]['source_ms']+1, 50))
    ensure([r['ms'] for r in observed]==expected, '冻结和恢复之间有丢帧或重复帧')
    return observed


def drive(w, service, slot):
    catalog = service.catalog
    ensure(not catalog.preflight and not catalog.bindings and not catalog.process and
           (WORLD | {'check','start','pause','resume','cancel'}) <= set(service.actions.supported),
           '须在全新工程桌面核对世界控制')
    w.call('Emulation.setDeviceMetricsOverride', width=1600, height=960, deviceScaleFactor=1, mobile=False)
    w.click(q('#product-config'))
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    msg = select_slot(w,slot)
    ensure(catalog.checked and catalog.checked[2]['slot']==slot and '尚未发车' in msg and
           not catalog.process, '发车检查未通过 · '+msg)
    w.click(button('#product-mission','确认导航'))
    w.wait('!!'+FOLLOW+' && !'+q('#product-mission')+' && !!'+q('#t100-decision.p2'),130)
    ident = catalog.current_id
    ensure(token(ident) and list(catalog.bindings)==[ident] and ident in catalog.worlds and
           catalog.bindings[ident].freeze['interactive'] and not catalog.bindings[ident].freeze['acceptance'],
           '未取得本次独立工程实例')
    append(w.work,'world.jsonl',dict(run_id=ident,slot=slot,state=str(catalog.state)))
    print('WORLD_LIVE',ident,catalog.state,flush=True)
    w.wait(q('#t100-decision')+'?.dataset.run==='+json.dumps(ident)+' && Number('+
           q('.native-viewports')+'?.dataset.time)>=3500',25)
    w.click(button('#t100-decision','运行干预'))
    pause = issue(w,service,ident,'pause','stopping')
    stop = stage(w,'held',pause['source_ms'])
    grant = check_archived(catalog.get(ident),pause)['grant']
    ensure(stop['stopped']=='true', '单车尚未停稳')
    w.click(FOLLOW)
    w.wait(FOLLOW+'.textContent==="返回实况"')
    viewed = int(stage(w,'held')['time'])
    w.wait('Number('+SLIDER+'.max)>'+str(viewed+200),5)
    ensure(w.js('[...document.querySelectorAll("'+PANEL+' [data-operation]")]'
                '.every(b=>b.disabled||b.dataset.operation==="freeze")'), '历史位置可直接执行实时干预')
    replies = [posted(w,service,ident,'freeze')]
    start = replies[0]['source_ms']
    ensure(viewed < start and int(w.js(PHASE+'.dataset.time'))==viewed, '历史查看位置或真实冻结时刻错误')
    w.click(FOLLOW)
    state = frozen_view(w,ident,start)
    before = time.monotonic_ns()
    first = held(catalog.get(ident),start,grant)
    picture(w,'world-frozen',viewed_ms=viewed,phase=state,
            rendered=product_painted(w,catalog.get(ident),start))
    layout = viewport(w,1200,720)
    w.wait('performance.now()>='+str(w.js('performance.now()')+2000),6)
    latest = service.live_product(for_action=True)['packet']
    ensure(latest['sample_ms']==start and latest['frame']['world']==first['world'] and
           latest['frame']['p2']['product']['freeze']['frozen'] is True, '暂停时世界、事件或时钟变化')
    picture(w,'world-together',phase=frozen_view(w,ident,start),grant=grant,layout=layout,
            stable_wall_ns=time.monotonic_ns()-before)
    ms = start
    for i, (mode, steps) in enumerate([('single',1)]*10+[('steps',2), ('seconds',10), ('seconds',20)]):
        if mode != 'single':
            custom(w,mode=='seconds',steps/20 if mode=='seconds' else steps)
        response = posted(w,service,ident,'step','single' if mode=='single' else 'custom')
        replies.append(response)
        ensure(response['samples_ms']==list(range(ms+50, ms+steps*50+1, 50)), '步进没有逐拍实录回读')
        ms += steps*50
        frozen_view(w,ident,ms)
        if i in (0,9,11,12):
            picture(w,'world-step-'+str(i+1),reply=response,rendered=product_painted(w,catalog.get(ident),ms))
    replies.append(posted(w,service,ident,'unfreeze'))
    ensure(replies[-1]['source_ms']==ms+50, '恢复第一拍未正确衔接')
    w.wait(CLOCK+'.dataset.frozen==="false"',6)
    advanced = stage(w,'held',ms+500)
    held(catalog.get(ident),int(advanced['time']),grant)
    picture(w,'world-resumed-held',phase=advanced,grant=grant)
    viewport(w,1600,960)
    resume = issue(w,service,ident,'resume')
    moving = stage(w,'running',resume['source_ms']+3000)
    ensure(moving['stopped']=='false','恢复导航后未取得运动车辆回执')
    cancel = issue(w,service,ident,'cancel','cancelling')
    catalog.monitor.join(100)
    ensure(not catalog.monitor.is_alive() and catalog.process.returncode==0 and
           len(catalog.pending)==len(replies)+3 and len(catalog.bindings)==1, '工程任务未完整归档或发生重复请求')
    run = catalog.get(ident)
    ensure(run.status=='complete' and run.audit()['status']=='verified', '工程实录有缺口')
    observations = archive(catalog,run,replies,grant)
    append(w.work,'world.jsonl',dict(run_id=ident,observations=observations,
           nav=[check_archived(run,x) for x in (pause,resume,cancel)],outcome=run.outcome))
    print('WORLD_ARCHIVE',ident,len(observations),flush=True)
