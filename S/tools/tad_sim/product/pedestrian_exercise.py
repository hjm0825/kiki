"""One explicit engineering drive, through native controls. No replay as input."""
import json
import math
import time

from P2.tests.native_review import button, q
from .author import native_select, type_value
from .contract import WORLD, ensure, token
from .exercise import FOLLOW, PHASE, check_archived, issue, stage
from .verify import append, picture, product_painted, select_slot
from .world_exercise import CLOCK, custom, frozen_view, held, posted

EDITOR = '#p2-crossing'
DRAFT = q(EDITOR+' [data-preview]')


def _input(w, reference, longitudinal, lateral):
    native_select(w,EDITOR+' select[name=walk_ref]',reference)
    for key, value in (('longitudinal',longitudinal),('lateral',lateral)):
        type_value(w,EDITOR+' input[name=walk_'+key+']',str(value))


def _preview(w, service, ident):
    reply = posted(w,service,ident,'preview_pedestrian')
    draft = reply['request_id']
    w.wait(DRAFT+'.dataset.preview==='+json.dumps(draft),5)
    live = service.live_product(for_action=True)['packet']
    state = live['frame']['p2']['product']['freeze']
    ensure(state['draft']['preview_id']==draft and state['frozen'] is True and
           state['source_ms']==reply['source_ms']==live['sample_ms'] and reply['phase']=='previewed',
           '预览、编辑面板与冻结时刻不匹配')
    return state['draft']


def _capture(w, name, run, ms, **data):
    picture(w,name,ms=ms,rendered=product_painted(w,run,ms),**data)


def _report(w, run, ms):
    raw = run.at(ms)['frame']['p2']['product']['pedestrian']['last']
    want = dict(status=raw['status'],object=str(raw['object_id']))
    for key, field in (('first','first_sensor_ms'),('input','first_input_ms'),('effective','effective_ms')):
        want[key] = '' if raw[field] is None else str(raw[field])
    status = q(EDITOR+' [data-status]')
    measured = w.wait("""(()=>{
      const n=%s
      if(n && Object.entries(%s).every(([k,v])=>n.dataset[k]===v)){
        n.scrollIntoView({block:'center'})
        return {display:n.textContent,...n.dataset}
      }
    })()""" % (status,json.dumps(want)), 6)
    append(w.work,'pedestrian.jsonl',dict(ms=ms,readback=measured,receipt=raw))
    if raw['status']=='rejected':
        ensure(raw['error'] and raw['error'] in measured['display'],'界面没有显示重叠拒绝原因')


def _snapshot(catalog, ident, ms):
    run = catalog.get(ident)
    packet = run.at(ms)
    f = packet['frame']
    ensure(packet['status']=='ok' and not packet['gaps'] and
           f['world']['token']==ident==f['p2']['context']['task'] and
           ms==packet['sample_ms']==f['sim_ms']==f['sdk_ms']==f['world']['ms'], '读取实录帧失败')
    return f


def _person(f, draft):
    items = [x for x in f['objects'] if x['id']==draft['object_id']]
    ensure(len(items)==1 and items[0]['kind']=='pedestrian' and 'route' not in items[0] and
           items[0] in f['world']['entities'], '行人实体未落盘、重复或泄露预设路线')
    return items[0]


def _pedestrian(w, service, ident):
    catalog = service.catalog
    pause = issue(w,service,ident,'pause','stopping')
    stop = stage(w,'held',pause['source_ms'])
    ensure(stop['run']==ident and stop['stopped']=='true','停稳回执与本次画面不一致')
    grant = check_archived(catalog.get(ident),pause)['grant']
    w.wait(CLOCK+'.dataset.frozen==="false"')
    freeze = posted(w,service,ident,'freeze',live_freeze=True)
    start = freeze['source_ms']
    frozen_view(w,ident,start)
    original = _snapshot(catalog,ident,start)
    held(catalog.get(ident),start,grant)
    w.click(q(EDITOR+' > summary'))
    withdrawn = _preview(w,service,ident)
    _capture(w,'pedestrian-preview',catalog.get(ident),start,draft=withdrawn)
    undo = posted(w,service,ident,'undo_pedestrian')
    w.wait(DRAFT+'.dataset.preview===""')
    ensure(undo['phase']=='withdrawn' and undo['preview_id']==withdrawn['preview_id'] and
           _snapshot(catalog,ident,start)==original, '预览或撤销改写冻结帧')
    _capture(w,'pedestrian-withdrawn',catalog.get(ident),start,reply=undo)
    no_op = posted(w,service,ident,'step','single')
    ms = start+50
    frozen_view(w,ident,ms)
    ensure(no_op['source_ms']==ms and 'edit_result' not in no_op and
           'pedestrian_edit' not in _snapshot(catalog,ident,ms)['world'], '撤销后的预览被下发')

    _input(w,'axle',0,0)
    overlap = _preview(w,service,ident)
    ensure(overlap['overlap'] is True, '轮廓重叠在预览中未被识别')
    blocked = posted(w,service,ident,'step','single')
    ms += 50
    frozen_view(w,ident,ms)
    rejected = blocked['edit_result']
    ensure(rejected['preview_id']==overlap['preview_id'] and rejected['status']=='rejected' and
           rejected['effective_ms'] is None and '冲突' in rejected['error'] and
           rejected['dispatch_ms']==ms, '无效重叠未拒绝或被误报为生效')
    _report(w,catalog.get(ident),ms)
    _capture(w,'pedestrian-overlap',catalog.get(ident),ms,reply=blocked)

    _input(w,'boundary',6,-2)
    retained = _preview(w,service,ident)
    ensure(retained['overlap'] is False,'合法横穿预览位置意外重叠')
    first = posted(w,service,ident,'step','single')
    ms += 50
    frozen_view(w,ident,ms)
    event = first['edit_result']
    ensure(event['status']=='applied' and event['effective_ms']==event['dispatch_ms']==ms and
           event['preview_id']==retained['preview_id'] and event['release_id']==first['request_id'],
           '首拍缺少投放实收回执')
    actor = _person(held(catalog.get(ident),ms,grant),retained)
    ensure(actor['created_ms']==ms and math.hypot(actor['x']-retained['x'],actor['y']-retained['y'])<.001,
           '停稳期间落点与预览不一致')
    _report(w,catalog.get(ident),ms)
    _capture(w,'pedestrian-first',catalog.get(ident),ms,actor=actor,reply=first)
    custom(w,True,.5)
    advanced = posted(w,service,ident,'step','custom')
    end = ms+500
    frozen_view(w,ident,end)
    ensure(advanced['samples_ms']==list(range(ms+50,end+1,50)) and
           'edit_result' not in advanced, '连续步进丢拍或再次投放')
    _report(w,catalog.get(ident),end)
    _capture(w,'pedestrian-advanced',catalog.get(ident),end,reply=advanced)
    resumed = posted(w,service,ident,'unfreeze')
    ensure(resumed['source_ms']==end+50,'恢复时间不衔接')
    later = int(stage(w,'held',end+1000)['time'])
    held(catalog.get(ident),later,grant)
    cancel = posted(w,service,ident,'cancel')
    done = _complete(catalog,ident)
    check_archived(done,cancel)
    seen = []
    applied = []
    for t in range(start,later+1,50):
        f = held(done,t,grant)
        actions = [r for r in f['world']['results'] if r['origin']=='manual']
        applied.extend((t,r['event'],r['effective_ms']) for r in actions)
        ids = [v['id'] for v in f['objects']]
        ensure(not ({withdrawn['object_id'],overlap['object_id']} & set(ids)), '出现撤销或被拒实体')
        if t<ms:
            ensure(retained['object_id'] not in ids, '未下发的行人提前出现')
            continue
        obj = _person(f,retained)
        travel = math.hypot(obj['x']-actor['x'],obj['y']-actor['y'])
        ensure(abs(travel-min(4.,(t-ms)/1000))<.001,'横穿运动与真实步数不符')
        source, planner = f['sensor_input'], f['p2']['input']['observations']
        def stamp(packet):
            hits = [o for o in packet['objects'] if str(o['id'])==str(obj['id'])]
            if not hits:
                return None
            h = packet['header']
            ensure(len(hits)==1 and 'route' not in hits[0] and hits[0]['kind']=='pedestrian' and
                   h['context']['task']==ident and ms<=h['stamp_ms']<=t<h['expires_ms'] and packet['complete'],
                   '感知或规划输入过期、重复或越权')
            return h['stamp_ms']
        seen.append(dict(t=t,actor_xy=[obj['x'],obj['y']],sensor_ms=stamp(source),input_ms=stamp(planner)))
    ensure(applied==[(start+100,overlap['preview_id'],None),(ms,retained['preview_id'],ms)],
           '投放动作与真实生效时刻不一致')
    proof = done.at(later)['frame']['p2']['product']['pedestrian']['last']
    first_sensor = next((x for x in seen if x['sensor_ms'] is not None),None)
    first_input = next((x for x in seen if x['input_ms'] is not None),None)
    append(w.work,'pedestrian.jsonl',dict(start_ms=start,actions=applied,observed=seen,
           proof=proof,first_sensor=first_sensor,first_input=first_input,outcome=done.outcome))
    ensure(first_sensor and first_input and proof['first_sensor_ms']==first_sensor['sensor_ms'] and
           proof['first_sensor_received_ms']==first_sensor['t'] and proof['first_input_ms']==first_input['t'],
           '尚无可信首次感知或规划输入证据')
    print('PEDESTRIAN_ARCHIVE',ident,len(seen),first_sensor,first_input,flush=True)


def _moving(w, service, ident):
    catalog = service.catalog
    w.wait(CLOCK+'.dataset.frozen==="false" && '+PHASE+'.dataset.stopped==="false"')
    pause = posted(w,service,ident,'freeze',live_freeze=True)
    start = pause['source_ms']
    w.wait(CLOCK+'.dataset.frozen==="true" && Number('+PHASE+'.dataset.time)==='+str(start))
    first = _snapshot(catalog,ident,start)
    ensure(first['speed']>.1 and first['p2']['decision']['permission']['move'] is True and
           w.js(PHASE+'.dataset.stopped')=='false','未在实际运动状态冻结或误标停稳')
    before = time.monotonic_ns()
    _capture(w,'moving-frozen',catalog.get(ident),start,reply=pause)
    w.wait('performance.now()>='+str(w.js('performance.now()')+2000),6)
    ensure(service.live_product(for_action=True)['packet']['sample_ms']==start and
           _snapshot(catalog,ident,start)==first, '移动中冻结时世界仍在变化')
    elapsed = time.monotonic_ns()-before
    resumed = posted(w,service,ident,'unfreeze',follow_fault=True)
    ensure(resumed['source_ms']==start+50,'移动中恢复缺少第一拍')
    # A coordinator response may precede this transaction. Wait only for
    # commit, then inspect that exact original tick, even if the UI moved on.
    until = time.monotonic()+16
    while True:
        latest=catalog.get(ident).at(None)
        if latest.get('sample_ms') is not None and latest['sample_ms']>=start+50:
            break
        ensure(time.monotonic()<until,'移动中恢复后的第一拍尚未归档')
        time.sleep(.05)
    after = _snapshot(catalog,ident,start+50)
    ctrl = after['p2']['control']
    z = ctrl['diagnostics']
    response = ctrl['receipt']
    append(w.work,'moving-world.jsonl',dict(before_ms=start,speed=first['speed'],wall_ns=elapsed,
           resume=resumed,c1=ctrl,protection=after['p2']['protection'],failed=after['failed']))
    ensure(elapsed>=2_000_000_000 and z['lease_gap_s']>=2 and response['header']['instance']==ident and
           response['header']['stamp_ms']==start+50 and resumed['observation']['c1_accepted']==response['accepted'],
           '移动中长停后 C1 回执或实际经过时间不一致')
    if response['accepted']:
        issue(w,service,ident,'cancel')
    done = _complete(catalog,ident)
    next_frame = _snapshot(catalog,ident,start+100)
    append(w.work,'moving-world.jsonl',dict(outcome=done.outcome,next_control=next_frame['control'],
           frames=done.listing()['frame_count']))
    if not response['accepted']:
        ensure(ctrl['brake']==1 and not ctrl['throttle'] and after['failed'] and
               next_frame['control']['source_ms']==start+50 and next_frame['control']['brake']==1 and
               done.outcome['status']=='failed', 'C1 拒绝后没有保留制动或原始失败')
    print('MOVING_WORLD_ARCHIVE',ident,done.outcome,flush=True)


def _complete(catalog, ident):
    catalog.monitor.join(100)
    ensure(not catalog.monitor.is_alive() and catalog.process.returncode==0 and
           len(catalog.bindings)==1, '工程运行未完整归档或存在多次派发')
    run = catalog.get(ident)
    ensure(run.status=='complete' and run.audit()['status']=='verified', '实录存在缺证')
    return run


def drive(w, service, slot, mode):
    catalog = service.catalog
    ensure(mode in ('pedestrian','moving-world') and not catalog.preflight and not catalog.bindings
           and not catalog.process and WORLD <= set(service.actions.supported),'工程桌面身份或权限不符')
    w.call('Emulation.setDeviceMetricsOverride', width=1600, height=960, deviceScaleFactor=1, mobile=False)
    w.click(q('#product-config'))
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    msg = select_slot(w,slot)
    ensure(catalog.checked and catalog.checked[2]['slot']==slot and '尚未发车' in msg and
           not catalog.process,'发车检查未通过 · '+msg)
    w.click(button('#product-mission','确认导航'))
    w.wait('!!'+FOLLOW+' && !'+q('#product-mission')+' && !!'+q('#t100-decision.p2'),130)
    ident = catalog.current_id
    ensure(token(ident) and list(catalog.bindings)==[ident] and ident in catalog.worlds and
           catalog.bindings[ident].freeze['interactive'] and not catalog.bindings[ident].freeze['acceptance'],
           '未绑定本次独立工程实例')
    append(w.work,mode+'.jsonl',dict(run_id=ident,slot=slot,state=str(catalog.state)))
    print('WORLD_LIVE',mode,ident,catalog.state,flush=True)
    w.wait(q('#t100-decision')+'?.dataset.run==='+json.dumps(ident)+' && Number('+
           q('.native-viewports')+'?.dataset.time)>=3500',25)
    w.click(button('#t100-decision','运行干预'))
    if mode=='pedestrian':
        _pedestrian(w,service,ident)
    else:
        _moving(w,service,ident)
