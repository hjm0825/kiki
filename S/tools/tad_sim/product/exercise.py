"""Validate the user entry on a single, explicitly requested engineering simulation.

Every assertion uses the isolated desktop and its own run. No recorded world is
reused as an interactive control source. A failed exercise never auto-retries.
"""
import json

from P2.tests.native_review import button, q

from .contract import ensure, token
from .verify import append, inspect_record, picture, product_painted, select_slot

PANEL = '#product-intervention'
PHASE = q(PANEL+' .p2-nav-phase')
OUTPUT = q(PANEL+' footer output')
FOLLOW = q('#t100-p2-follow')


def stage(w, phase, minimum=0, timeout=16):
    return w.wait('(()=>{const n='+PHASE+';return n?.dataset.phase==='+json.dumps(phase)+
                  '&&Number(n.dataset.time)>='+str(minimum)+'&&{...n.dataset}})()', timeout)


def recorded_reply(service, ident, request):
    # Pre-dispatch validation may reject before a receipt entry exists.
    if request not in service.catalog.pending:
        return None
    return service.catalog.receipt(ident, request)


def click_current(w, control):
    # Align and hover before a fresh paint. The old sequence took six extra
    # renderer round trips after the validity check. Never retry a mouse press.
    position=w.js("""(()=>{
      const b=%s
      if(!b?.isConnected)return null
      b.scrollIntoView({block:'center',inline:'center'})
      const r=b.getBoundingClientRect()
      return {x:r.x+r.width/2,y:r.y+r.height/2}
    })()"""%control)
    ensure(position,'操作按钮未显示')
    w.call('Input.dispatchMouseEvent',type='mouseMoved',**position)
    armed=w.js("""new Promise(resolve=>{
      const view=%s, button=%s, before=Number(view.dataset.time)
      const finish=ok=>{watch.disconnect();clearTimeout(timer);resolve(ok)}
      let pending=false,expired=false
      const check=()=>{
        const seen=Number(view.dataset.time)
        if(pending||seen<=before)return
        pending=true
        requestAnimationFrame(()=>requestAnimationFrame(()=>{
          pending=false
          if(expired||Number(view.dataset.time)!==seen||!button.isConnected||button.disabled)return
          const r=button.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2
          const remaining=Number(button.dataset.windowUntil)-performance.now()
          if(!(remaining>=150&&r.width>0&&r.height>0&&button.contains(document.elementFromPoint(x,y))))return
          const events=[], record=e=>{
            const el=e.target.closest?.('[data-operation]')
            events.push({type:e.type,clock:performance.now(),trusted:e.isTrusted,
              time:Number(view.dataset.time),enabled:!button.disabled,
              remaining:Number(button.dataset.windowUntil)-performance.now(),
              action:el?.dataset.operation,original:button===el})
          }
          const names=['mousedown','mouseup','click']
          names.forEach(name=>document.addEventListener(name,record,true))
          window.t100ReadActualMouse=()=>{
            names.forEach(name=>document.removeEventListener(name,record,true))
            delete window.t100ReadActualMouse
            return events
          }
          finish({seen,before,x,y,remaining,action:button.dataset.operation,clock:performance.now()})
        }))
      }
      const watch=new MutationObserver(check),timer=setTimeout(()=>{expired=true;finish(null)},8000)
      watch.observe(view,{attributes:true,attributeFilter:['data-time']})
    })"""%(q('.native-viewports'),control))
    ensure(armed,'未等到已绘制、无遮挡且仍有三拍余量的操作按钮，未点击')
    try:
        for event in ('mousePressed','mouseReleased'):
            w.call('Input.dispatchMouseEvent',type=event,button='left',clickCount=1,
                   x=armed['x'],y=armed['y'])
    finally:
        events=w.js('window.t100ReadActualMouse()')
        append(w.work,'native-input.jsonl',dict(paint=armed,events=events))
    ensure([e['type'] for e in events]==['mousedown','mouseup','click'] and
           all(e['trusted'] and e['original'] and e['enabled'] and e['remaining']>0 and
               e['time']>=armed['seen'] and e['action']==armed['action'] for e in events),
           '未收到本次有效画面上的完整单击，不重发 · '+str(events))


def issue(w, service, ident, action, brake=None):
    # Exactly one physical click. Neither a posted command nor an accepted
    # request is evidence of the measured response at a later instant.
    control = q(PANEL+' [data-operation="'+action+'"]')
    # A screenshot can stall the renderer. Wait for the next *painted* live
    # frame before clicking, never change its timestamp or retry an operation.
    prior = int(w.js(PHASE+'.dataset.time'))
    ready = stage(w, 'held' if action == 'resume' else 'running', prior+50, 5)
    ensure(ready['run'] == ident, '绘制帧的运行号已变化')
    click_current(w, control)
    mark = ('(()=>{const n='+OUTPUT+';return n?.dataset.action==='+json.dumps(action)+
            '&&n.dataset.status!=="sending"&&n.dataset.run==='+json.dumps(ident)+'&&{...n.dataset,text:n.textContent}})()')
    first = w.wait(mark, 5)
    ensure(token(first['request']), '缺少本次交互请求号')
    append(w.work, 'interaction.jsonl', dict(entry=first, before=prior, painted=ready))
    ensure(int(first['at']) >= int(ready['time']), '点击时刻早于可见实况')
    if brake:
        moving = w.wait('(()=>{const r='+mark+';if(r&&["rejected","unknown"].includes(r.status))return {denied:r};'
                        'const n='+PHASE+';return n?.dataset.phase==='+json.dumps(brake)+'&&{...n.dataset}})()', 16)
        if 'denied' in moving:
            final = moving['denied']
            append(w.work, 'interaction.jsonl', dict(final=final, reply=recorded_reply(service, ident, first['request'])))
            raise ValueError('操作未执行或结果未知 · '+str(final))
        ensure(moving['run'] == ident and moving['stopped'] == 'false', '制动期误显示停稳')
        picture(w, 'drive-'+brake, **moving)
    final = w.wait('(()=>{const r='+mark+';return r&&["applied","rejected","unknown"].includes(r.status)&&r})()', 22)
    reply = recorded_reply(service, ident, first['request'])
    append(w.work, 'interaction.jsonl', dict(final=final, reply=reply))
    ensure(first['request'] == final['request'] and final['status'] == 'applied',
           '未取得本次执行终态 · '+str(final))
    ensure(reply and reply['request_id'] == final['request'] and reply['action'] == action and
           reply['status'] == final['status'] and reply['source_ms'] == int(final['source']) and
           reply['reason'] in final['text'], '界面与执行回执不一致')
    return reply


def check_archived(run, reply):
    ms = reply['source_ms']
    packet = run.at(ms)
    frame = packet.get('frame')
    ensure(packet.get('status')=='ok' and not packet.get('gaps') and frame and
           packet.get('sample_ms')==frame['sim_ms']==ms and not frame['failed'],
           '操作来源时刻不存在、缺帧或发生保护 · '+str(ms))
    p = frame['p2']
    permit, control = p['decision']['permission'], p['control']
    receipt = control['receipt']
    ensure(reply in p['product']['ui_receipts'] and reply['run_id'] == run.run_id and
           permit['context'] == receipt['header']['context'] == p['context'] and
           receipt['header']['stamp_ms'] == ms and receipt['grant'] == permit['grant'] and
           receipt['accepted'] is True, '归档回执、规划授权或 C1 不匹配')
    if reply['action'] in ('pause', 'cancel'):
        ensure(permit['phase'] == ('held' if reply['action'] == 'pause' else 'cancelled') and
               permit['move'] is False and receipt['stopped'] is True and control['throttle'] == 0 and
               control['brake'] > 0, '停稳、制动与运动授权不符')
    else:
        ensure(permit['phase'] == 'running' and permit['move'] is True, '恢复时未重授运动许可')
    return dict(ms=ms, phase=permit['phase'], move=permit['move'], grant=permit['grant'],
                stopped=receipt['stopped'], brake=control['brake'], speed=frame['speed'])


def viewport(w, width, height, live=True):
    """Require unoccluded controls, then exercise them through real pointer events."""
    if w.js('window.innerWidth') != width or w.js('window.innerHeight') != height:
        w.call('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
        w.wait('innerWidth==='+str(width)+'&&innerHeight==='+str(height))
        w.js('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))')
    control = FOLLOW if live else button('#t100-history','退出回放')
    result = w.js("""(()=>{
      const bounds=n=>{const {left,top,width,height}=n.getBoundingClientRect()
        const x=left+width/2,y=top+height/2
        return {left,top,width,height,visible:width>0&&height>0&&n.contains(document.elementFromPoint(x,y))}
      }
      const panel=document.querySelector('#product-intervention')
      const find=s=>bounds(document.querySelector(s))
      return {width:innerWidth,height:innerHeight,follow:bounds(%s),
        header:find('#product-intervention .p2-close'),panel:bounds(panel),
        viewportStart:document.querySelector('.native-viewports').getBoundingClientRect().left,
        returnVisible:!!panel.querySelector('footer button:not([hidden])')}
    })()""" % control)
    result['mode']='live' if live else 'archive'
    append(w.work,'viewports.jsonl',result)
    ensure(result['follow']['visible'] and result['header']['visible'] and
           result['follow']['top']+result['follow']['height'] < result['panel']['top'] and
           result['panel']['left']+result['panel']['width'] <= result['viewportStart'],
           '原生实况工具栏或面板关闭键被遮挡 · '+str(result))
    return result


def layout(w, service, row):
    """Exercise each real archive entrance with the left dock open, at both sizes."""
    from .verify import placement_check
    from P2.tests.native_review import analysis
    ident = row['run_id']
    run = service.catalog.get(ident)
    observations = {}
    for width,height,source in [(1600,960,'report'), (1200,720,'playlist')]:
        w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
        w.wait('innerWidth==='+str(width)+'&&innerHeight==='+str(height))
        if source == 'report':
            w.click(q('#t100-p2-report'))
            target = q('#t100-p2-dialog button[data-p2-run="'+ident+'"]')
            w.wait('!!'+target)
            clock = int(w.js(target+'.dataset.at'))
            ensure(clock == row['at_ms'], '未到判定时刻')
        else:
            target = q('#t100-project-recordings button[data-run-id="'+ident+'"]')
            clock = int(w.js(target+'.dataset.at'))
            ensure(clock==row['at_ms'],'播放列表直接入口未指向报告定位帧')
        w.click(target)
        observed = product_painted(w,run,clock)
        actual = analysis(w,run,clock)
        w.click(button('#t100-decision','运行干预'))
        w.wait('!!'+PHASE)
        state = viewport(w,width,height,live=False)
        ensure(w.js('[...document.querySelectorAll("'+PANEL+' [data-operation]")].every(n=>n.disabled)'),
               '回放帧有可执行命令')
        picture(w, 'layout-'+str(width), run_id=ident, ms=clock, layout=state, entry=source)
        if source == 'playlist':
            placement_check(w)
        w.click(button('#t100-history','退出回放'))
        w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision')+' && !'+q(PANEL))
        observations[source] = dict(at_ms=clock,view=observed,analysis=actual)
    ensure(observations['report']['analysis']['raw']==observations['playlist']['analysis']['raw'],
           '跨尺寸入口的原始帧不一致')
    if clock!=run.listing()['first_ms']:
        w.click(q('#t100-project-recordings button[data-from-start="'+ident+'"]'))
        start=product_painted(w,run,int(run.listing()['first_ms']))
        append(w.work,'from-start.jsonl',dict(run_id=ident,view=start))
        w.click(button('#t100-history','退出回放'))
        w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))
    ensure(not service.actions.supported and not service.sessions,'回放产生了操作权限或运行')
    append(w.work,'playback.jsonl',dict(run_id=ident,case_id=row['case_id'],repeat=row['repeat'],
           historical=False,entries=observations))
    print('ARCHIVE_BOTH',ident,flush=True)


def drive(w, service, slot):
    catalog = service.catalog
    ensure(not catalog.preflight and not catalog.bindings and not catalog.process and
           {'start', 'check', 'pause', 'resume', 'cancel'}.issubset(service.actions.supported),
           '交互核验需要新建单实例工程运行及实际可用的导航接口')
    w.call('Emulation.setDeviceMetricsOverride', width=1600, height=960, deviceScaleFactor=1, mobile=False)
    w.click(q('#product-config'))
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    msg = select_slot(w, slot)
    binding = catalog.checked
    ensure(binding and binding[2]['slot'] == slot and '尚未发车' in msg and
           not catalog.process, '指定位置未取得发车检查回执 · '+msg)
    picture(w, 'drive-checked', slot=slot, binding=binding[2])
    w.click(button('#product-mission', '确认导航'))
    w.wait('!!'+FOLLOW+' && !'+q('#product-mission')+' && !!'+q('#t100-decision.p2'), 130)
    ident = catalog.current_id
    ensure(token(ident) and list(catalog.bindings) == [ident] and catalog.bindings[ident].freeze['interactive']
           and not catalog.bindings[ident].freeze['acceptance'], '实况没有绑定唯一工程实例')
    append(w.work, 'interaction.jsonl', dict(slot=slot, state=str(catalog.state), run_id=ident,
           binding=binding[2]))
    print('LIVE', ident, catalog.state, flush=True)
    w.wait(q('#t100-decision')+'?.dataset.run==='+json.dumps(ident)+' && Number('+
           q('.native-viewports')+'?.dataset.time)>=3500', 25)
    # Transport pause must never issue an operator action or stop the world.
    w.click(FOLLOW)
    w.wait(FOLLOW+'.textContent==="返回实况"')
    w.click(button('#t100-decision','运行干预'))
    view = stage(w, 'running')
    stamp = int(view['time'])
    ensure(view['run'] == ident and w.js('[...document.querySelectorAll("'+PANEL+
           ' [data-operation]")].every(x=>x.disabled||x.dataset.operation==="freeze")'),
           '历史查看帧仍可直接操控车辆或执行步进')
    visible = product_painted(w, catalog.get(ident), stamp)
    ensure(visible['lp_pixels'] and visible['lp'], '实况轨迹没有实际渲染')
    large = viewport(w, 1600, 960)
    picture(w, 'drive-observe', run_id=ident, ms=stamp, observation=visible, layout=large)
    w.wait('Number('+q('#t100-replay-time')+'.max)>'+str(stamp), 5)
    ensure(not catalog.pending and int(w.js(PHASE+'.dataset.time')) == stamp,
           '暂停查看不应冻结仿真或发送车辆操作')
    w.click(FOLLOW)
    stage(w, 'running', stamp+50)
    small = viewport(w, 1200, 720)
    w.click(FOLLOW)
    w.wait(FOLLOW+'.textContent==="返回实况"')
    observed = stage(w, 'running')
    w.wait(q(PANEL+' [data-operation=pause]')+'.disabled')
    picture(w, 'drive-compact', run_id=ident, ms=int(observed['time']), layout=small)
    w.click(FOLLOW)
    stage(w, 'running', int(observed['time'])+50)
    ensure(not catalog.pending, '实况控件误作车辆命令')
    viewport(w, 1600, 960)
    picture(w, 'drive-live', run_id=ident)
    pause = issue(w, service, ident, 'pause', 'stopping')
    held = stage(w, 'held', pause['source_ms'])
    ensure(held['stopped'] == 'true' and w.js(q(PANEL+' header p')+'.textContent.includes("C1 已停稳")'),
           '没有实际停稳界面回执')
    picture(w, 'drive-held', **held)
    resume = issue(w, service, ident, 'resume')
    resumed = stage(w, 'running', resume['source_ms']+3000)
    ensure(resumed['stopped'] == 'false', '恢复后未看到移动回执')
    picture(w, 'drive-resumed', **resumed)
    cancel = issue(w, service, ident, 'cancel', 'cancelling')
    picture(w, 'drive-cancelled', run_id=ident, reply=cancel)
    catalog.monitor.join(100)
    ensure(not catalog.monitor.is_alive() and catalog.process.returncode == 0 and
           len(catalog.bindings) == 1 and len(catalog.pending) == 3,
           '工程归档未完成、意外退出或存在重复请求 · '+catalog.reason)
    run = catalog.get(ident)
    rows = service.get('/api/p2/report', {})['runs']
    ensure(len(rows) == 1 and rows[0]['complete'] and rows[0]['engineering'] and
           rows[0]['run_id'] == ident and run.status == 'complete', '原生归档不完整或误计入正式验收')
    checks = [check_archived(run, reply) for reply in (pause, resume, cancel)]
    ensure(abs(run.at(int(resumed['time']))['frame']['speed']) > .1 and
           checks[0]['grant'] != checks[1]['grant'] and checks[1]['grant'] != checks[2]['grant'],
           '恢复及取消后的授权或实测运动缺证')
    append(w.work, 'interaction.jsonl', dict(run_id=ident, archive=checks,
           frames=run.listing()['frame_count'], outcome=run.outcome))
    if w.js('!!'+q(PANEL)):
        w.click(q(PANEL+' .p2-close'))
    w.click(button('#t100-history','退出实况'))
    w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))
    inspect_record(w, service, rows[0], False)
