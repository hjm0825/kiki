"""Q28-R1 S04-01-01 through S04-01-05. An observed interval is neither arrival nor a stop.

Only the three original core repeats for each straight, moving lead are
handled here. Q22.7 and Q22.9–11 have independent checks in sequence_follow.
See Q22.2–6 and S/tools/tad_sim/formal_follow.py. The SDK
recognises only an endpoint. The recording must independently establish
the full interval in addition to the normal receipt and safety audits.
"""
import math
import re
import statistics

from .scenarios import SPEC, STEP, digest, header, context, vehicle, CONTROLLER, PLANNER
from .deployment import PLUGINS, DEFAULT_SPEED
from .follow_plan import verify_plan

_CID = '25d6540d9fda988f0482940987662fd069c60c59675f9bd3b1cc87af031ed0b8'
_PROGRAM = 'fcd5d6ba1bcca22019516a008c6489c58680681a442efb56dad065c72eb3450b'
_LEADER = 3221225494
_END = 90000
_TAIL = 10000
# core/lp/include/p2/motion.hpp, checks.hpp:11, inspector.cpp:311 and
# core/ld/space.hpp. Road speed is checked separately at 1.5 m/s.
_CRUISE = 1.2
_EPS = 1e-7  # Same numerical precision as the original straight-line trace.
_BODY = SPEC['envelope_m']
# SHA-256 of the complete native MotionConfig JSON emitted by deployment.cpp.
# receipt_audit verifies the original Reset bytes, identity and frame projection.
_NATIVE = 'b4514965eb06a437ecd525d55a23921f69aab8e2df6ab93c450906c99b002bc0'
_PLUGINS = {name:dict(id=key,api=api,version='1',parameters_sha256=_NATIVE)
            for name,(api,key) in PLUGINS.items()}
_BAD = (KeyError, IndexError, TypeError, ValueError, OverflowError, AttributeError)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _finite(*values):
    return all(type(v) in (int, float) and math.isfinite(v) for v in values)


def _near(a, b):
    return _finite(a, b) and abs(a-b) <= _EPS


# Q28-R1 core only. Hash each complete case excluding the four repeat-specific
# fields, then independently check those fields. This binds map, script, tests,
# sensor, seed, initial conditions and actor to the original case, even if the
# supplied case re-hashes itself. No simulation or source reads on the SDK path.
_RAMPS = {
    'Q22.3': (1891, '78ea014cbebb82fdbfbb1ed99fe693c950bac83862ba2ed762d0f19c18ecf6cf'),
    'Q22.4': (1930, '8e18b105e606ab73156027ec40f1f5921724525fbfe2b3439bcd8dfbef7b187d'),
    'Q22.5': (1954, '71c9c97ec1d64f1cf0eedcfc1743cc904479e811e560a2775fcad5b5f70ae98d'),
    'Q22.6': (1981, '4ed2ae73465ddee6acd211a218744742fc49130b8b1c84a92e998180214e91cc'),
}


def _variable_profile(case):
    first, expected = _RAMPS[case['clause']]
    slot, rep = case['slot'], case['rep']
    bound = {k: v for k, v in case.items() if k != 'case_sha256'}
    _require(type(slot) is type(rep) is int and 1 <= rep <= 3 and slot == first+rep-1
             and case['display_id'] == f'P{slot:04d}' and digest(bound) == case['case_sha256']
             and digest({k: v for k, v in bound.items() if k not in ('slot', 'rep', 'display_id')}) == expected,
             '未绑定 Q22.3–6 原始核心场景、脚本及重复位')
    return case['program']['events']['q22_follow']['actions']['spawn']['command']


def _schedule(case, start):
    """Resolve each frozen command from the observed first distance crossing.

    An event triggered at t sends its first script command at t+50. A subsequent
    segment depends on completion of the preceding one. Store both clocks.
    """
    events = case['program']['events']
    start_times = {'q22_follow': 0}
    sends = {}
    changes = []
    due = start
    previous = case['condition']['params']['front_mps']
    for key in sorted(k for k in events if k != 'q22_follow'):
        event = events[key]
        cond = event['condition']
        if cond['type'] == 'complete':
            start = due + cond['hold_ms']
        start_times[key] = start
        for name, action in sorted(event['actions'].items(), key=lambda x: x[1]['delay_ms']):
            due = start + action['delay_ms']
            cmd = action['command']
            sends[due] = (key+'/1/'+name, cmd)
            sign = 1 if cmd['speed'] > previous else -1
            if not changes or changes[-1]['sign'] != sign:
                changes.append(dict(sign=sign, trigger_ms=start, ms=due, from_mps=previous))
            changes[-1].update(end_ms=due, to_mps=cmd['speed'])
            previous = cmd['speed']
    return start_times, sends, changes


def _endpoint(case, command, event_starts):
    # The SDK reports the actual clock of the distance event, not a nominal
    # script delay. The full audit separately remeasures its first crossing.
    start = event_starts['q22_segment_001']
    _require(type(start) is int and start in (40000,40050), '跟车里程触发时钟错误')
    starts, sends, _ = _schedule(case, start)
    _require(digest(starts)==digest(event_starts), '跟车触发序列不完整')
    x, speed, last = command['x'], command['speed'], 0
    for at, (_, cmd) in sends.items():
        x += speed*(at-last)/1000.
        last, speed = at, cmd['speed']
    return x+speed*(_END-last)/1000., speed, None


def _event_clock(world, ms, events, active):
    """Cross-check action requests and completions as well as world.results."""
    _require(not world['manual_triggers'] and not world['event_overrides']
             and len(world['events']) == len(active), '事件被覆盖、缺失或重复')
    remaining = dict(active)
    for trace in world['events']:
        key = trace['event']
        opened = remaining.pop(key)
        _require(type(trace['occurrence']) is type(trace['trigger_ms']) is int
                 and trace['occurrence'] == 1 and trace['trigger_ms'] == opened
                 and trace['time_drift_ms'] is trace['position_drift_m'] is None
                 and trace['actions'].keys() == events[key]['actions'].keys(), '前车事件时间或动作集不符')
        for name, act in trace['actions'].items():
            plan = events[key]['actions'][name]
            at = opened + plan.get('delay_ms', 0)
            sent = at if at <= ms else None
            _require(type(act['requested_ms']) is int and act['requested_ms'] == at
                     and all(type(act[k]) is type(sent) and act[k] == sent
                             for k in ('sent_ms', 'effective_ms', 'completed_ms'))
                     and act['status'] == ('done' if sent is not None else 'waiting')
                     and act['error'] is act['waiting_for'] is act['observed_ms'] is None
                     and digest(act['command']) == digest(plan['command']),
                     '前车分段动作实发、生效、完成回执或原始指令不符')


def _execution_frame(f, previous, ctx, ms, *, leader=_LEADER, holding=False, boundary=None, queue=None, drive_case=None, restart_overtake=None):
    _require((queue=='Q22.15' and type(restart_overtake) is bool) or
             (queue!='Q22.15' and restart_overtake is None), '起步观测必须分别核实允许或禁止超车')
    # Identity of the installation and native processes, including the ROS
    # service, is checked separately by receipt_audit. Bind each command to
    # the current sensor, LD, actual (not trial) LP output and C1 readback.
    from .receipt_audit import _kinematics, _wire_confirmed
    data = f['p2']
    d, packet, ctl = data['decision'], data['input'], data['control']
    z = ctl['diagnostics']
    seq = ms//STEP+1
    ids=([int(o['id']) for o in packet['observations']['objects']]
         if drive_case is not None or queue=='Q22.15' else [leader])
    _require(type(f['task_start_ms']) is int and type(d['now_ms']) is int
             and type(packet['now_ms']) is int and not packet['events']
             and type(z['request_seq']) is type(z['measurement_sequence']) is int
             and z['request_seq'] == z['measurement_sequence'] == seq
             and type(z['measurement_stamp_ms']) is int and z['measurement_stamp_ms'] == ms
             and _near(z['speed_mps'], f['speed']) and z['lease_received'] is True
             and z['lease_enabled'] is bool(ms) and z['lease_reason'] == 'accepted'
             and _finite(z['lease_receive_s']) and z['lease_receive_s'] > 0
             and _wire_confirmed(3, z, d['trajectory']) and ctl['throttle'] <= .15
             and z['tracker_executed'] is (bool(ms) and not holding) and d['permission']['grant'] == (2 if ms else 1)
             and digest(ctl['receipt']['header']) == digest(header(ctx, 'c1', ms, seq)),
             f'{ms} ms 控制的授权、测量、实收轨迹或回执不符')
    _require(type(z['controller_pid']) is type(data['planner_pid']) is int
             and z['controller_pid'] > 1 and data['planner_pid'] > 1 and data['planner_pid'] != z['controller_pid']
             and z['authority_phase'] == d['permission']['phase'] and z['lease_closed'] is False
             and z['authority_reason'] == d['permission']['reason']
             and type(f['sdk_ms']) is int and _finite(f['acceleration']) and type(f['world']['ms']) is int
             and type(f['world']['epoch']) is int and digest(f['world']['entities'])==digest(f['objects'])
             and type(f['objects'][0]['created_ms']) is type(f['objects'][0]['source_ms']) is int
             and digest(data['context'])==digest(ctx)==digest(d['permission']['context'])
             and digest(packet['observations']['header']) == digest(header(ctx, 'perception', ms, seq))
             and type(f['observation']['sample_ms']) is type(f['observation']['delivered_ms']) is int
             and f['observation']['capture']['ids'] == ids
             and f['observation']['capture']['ms'] == ms and f['observation']['expires_ms'] == ms+500,
             f'{ms} ms 实际控制权、进程、传感器采集或时钟不符')
    sample = f['observation']
    _require(digest(sample['capture'])==digest(dict(ms=ms,due_ms=ms,expires_ms=ms+500,
             ids=ids,missed=[],false_ids=[],offsets_m={})) and sample['override'] is None
             and sample['sample_event'] is None and sample['discarded']==sample['transitions']==[]
             and all(_near(sample['pose'][k],f[k]) for k in ('x','y','yaw'))
             and digest(f['sensor_input'])==digest(packet['observations'])
             and digest(f['execution_receipt'])==digest(packet['receipt'])==digest(
                 previous['p2']['control']['receipt'] if previous else None)
             and d['event_results']==d['pauses']==[]
             and (queue=='Q22.12' or not f['world']['permits']['sends'] and not f['world']['permits']['replies']),f'{ms} ms 感知采集、上一回执或操作来源不符')
    installation = data['product']['installation']
    comp = d['product']['composition']
    _require(installation['plugins']==_PLUGINS and comp['planner_instance']==installation['planner_instance']
             and re.fullmatch(re.escape(ctx['task'])+'/'+str(data['planner_pid'])+'/[1-9][0-9]*',comp['planner_instance']),
             f'{ms} ms 实装插件配置或规划进程不符')
    if not ms:
        _require(z['lease_gap_s'] is None and f['acceleration'] == 0 and f['jerk'] is None
                 and comp['active'] is comp['trial'] is comp['attempt'] is comp['controller_instance'] is None
                 and comp['published'] is False and 'handover' not in comp and 'controller_instance' not in packet
                 and ctl['target_speed']==0 and ctl['cte'] is None, '初始控制租约、实测加速度或组合状态不符')
        return
    last = previous['p2']['control']['diagnostics']
    gap = z['lease_gap_s']
    _require(f['sdk_ms'] == previous['sdk_ms']+STEP and _finite(gap) and 0 < gap < .5 and gap == z['lease_receive_s']-last['lease_receive_s']
             and type(z['controller_pid']) is int and z['controller_pid'] == last['controller_pid'] > 0
             and type(z['trajectory_sequence']) is type(z['trajectory_stamp_ms']) is int
             and z['trajectory_sequence'] == seq and z['trajectory_stamp_ms'] == ms
             and z['behavior'] == (d['trajectory']['behavior'] if drive_case is not None or queue=='Q22.15' else
                                   'stop' if holding else 'follow')
             and z['trajectory_reason'] == d['trajectory']['reason']
             and _near(f['target_speed'], ctl['target_speed'])
             and type(f['control']['source_ms']) is int
             and f['control']['reason'] == previous['p2']['control']['reason']
             and _finite(*(f['control'][k] for k in ('throttle', 'brake', 'steer')))
             and all(_near(f[k], v) for k, v in _kinematics(previous, f['control']).items()),
             f'{ms} ms 控制实例、租约、前拍命令或 T100 实测运动不符')
    product = d['product']
    ld, lp, limits = product['ld'], product['lp'], d['constraints']
    if drive_case is not None:
        from .drive_channel import selected as drive_selected
        # drive_window._rights verifies every observed actor against LD, and
        # queue_actors independently reconstructs each full or clipped return.
        _require(queue=='Q22.14' and drive_selected(drive_case),
                 '非故障停车用例不得启用多目标观测')
    elif queue=='Q22.15' and not ids:
        # An actual departure can move the lead out of view. The independent
        # restart sensor audit proves the empty view and the LD projection.
        _require(boundary is not None and not limits['objects'] and not packet['scene']['tracks']
                 and 'lp_instance' not in product and ld['overtake'] is restart_overtake
                 and lp['observation_sequence']==seq and limits['stop'] is False,
                 f'{ms} ms 缺可见前车且非经核实的机动')
    else:
        raw, = packet['observations']['objects']
        obj, = limits['objects']
        scene = packet['scene']
        guard = product['guard']
        _require(guard['valid'] is True and guard['stop'] is guard['emergency'] is False
                 and lp['request_stop'] is False and 'lp_instance' not in product
                 and scene['tracks'] == [dict(id=str(leader), kind='vehicle', occluded=False)]
                 and scene['allow_opposing'] is False
                 and scene['overtake'] is (restart_overtake if queue=='Q22.15' else False)
                 and bool(scene.get('road_policy')) is (queue in ('Q22.13','Q22.15')) and not scene.get('left_opposing')
                 and limits['stop'] is False and limits['speed_limit'] == ld['speed_limit']
                 and digest(limits['header']) == digest(header(ctx, 'ld', ms, seq))
                 and ld['deadline_ns'] == lp['expires_ns'] == (ms+100)*1000000
                 and type(lp['observation_sequence']) is int and lp['observation_sequence'] == seq
                 and obj['id'] == raw['id'] and obj['dynamic'] is True
                 and all(_near(obj[k], raw[k]) for k in ('length', 'width', 'vx', 'vy'))
                 and all(_near(obj['pose'][k], raw['pose'][k]) for k in ('x', 'y', 'yaw')),
                 f'{ms} ms LD 物体、权限、时效或 LP 观测序号不符')
    run = comp['active']
    for key, pid in (('planner_instance', data['planner_pid']), ('controller_instance', z['controller_pid'])):
        _require(re.fullmatch(re.escape(ctx['task'])+'/'+str(pid)+'/[1-9][0-9]*', comp[key])
                 and (ms == STEP or comp[key] == previous['p2']['decision']['product']['composition'][key]),
                 f'{ms} ms 规划或控制进程切换')
    _require(packet['controller_instance'] == comp['controller_instance']
             and digest(installation) == digest(previous['p2']['product']['installation'])
             and data['product']['installation']['planner_instance'] == comp['planner_instance']
             and data['product']['installation']['plugins'].keys() == PLUGINS.keys()
             and all(run[k] == data['product']['installation']['plugins'][k]['id'] == v[1]
                     for k,v in PLUGINS.items())
             and ('' if holding else run['speed']) == run['speed_used'] == lp['speed_algorithm']
             and ('' if holding else run['path']) == run['path_used'] == lp['path_algorithm'],
             f'{ms} ms 已装载和实际运行的规划或控制实例不符')
    _require(comp['published'] is True and digest(comp['attempt']) == digest(run) and run['trial'] is False
             and digest(run['previous_instance'])==digest(None if ms==STEP else 1)
             and run['action']=='B' and digest(run['context'])==digest(ctx)
             and run['status']['ok'] is True and run['state'] == ('activated' if ms == STEP else 'continued')
             and run['context'] == ctx and run['grant'] == 2 and run['stamp_ns'] == ms*1000000
             and run['cycle'] == run['observation'] == seq and type(run['instance']) is int
             and run['instance'] == 1 and 'handover' not in comp and run['vehicle'] == 'T100'
             and type(run['grant']) is type(run['stamp_ns']) is type(run['cycle']) is type(run['observation']) is int
             and ((ms == STEP and comp['trial']['trial'] is True and comp['trial']['state'] == 'prepared'
                   and comp['trial']['status']['ok'] is True and comp['trial']['previous_instance'] is None
                    and all(digest(comp['trial'][k]) == digest(run[k]) for k in (
                       'context', 'stamp_ns', 'cycle', 'observation', 'instance', 'grant', 'vehicle',
                       'path', 'speed', 'behavior', 'path_used', 'speed_used', 'action')))
                  or (ms > STEP and comp['trial'] is None and
                  run['instance'] == previous['p2']['decision']['product']['composition']['active']['instance'])),
             f'{ms} ms 跟车轨迹缺当前 LP 正式提交或实例发生变化')
    if holding:
        from .sequence_follow import verify_hold
        verify_hold(f, d, ctl)
    elif boundary is None:
        verify_plan(f,d,ctl)
    else:
        verify_plan(f,d,ctl,boundary=boundary)


def _settings(case,ctx,installation):
    planner, controller = installation['planner'],installation['controller']
    selection = dict(planner=planner,controller=controller,speed=DEFAULT_SPEED)
    settings = dict(step_ms=STEP,vehicle=vehicle(),plugins=PLUGINS,interface='p2-simulation-v3',schema=1)
    _require(installation['control_adapter']==CONTROLLER and planner['registration']==PLANNER
             and planner['version']=='P2.0.0' and planner['parameters_sha256']==digest(settings)
             and controller['registration']=='C1_Control' and controller['version']=='C1.0.0'
             and all(re.fullmatch('[0-9a-f]{64}',entry[k]) for entry in (planner,controller)
                     for k in ('parameters_sha256','build_sha256'))
             and digest(ctx)==digest(context(ctx['task'],case,digest(selection))),
             '跟车实装版本、配置或任务上下文错误')


def _responses(changes, frames, gaps):
    """Record each direction change, excluding acceleration already in progress.

    A command at k first affects motion at k+1. Retain the C1 acceptance
    timestamp for the existing response metric and measure actuation separately.
    A later cycle cannot explain a missing earlier response.
    """
    for pos, change in enumerate(changes):
        start = change['ms']//STEP
        stop = changes[pos+1]['ms']//STEP if pos+1 < len(changes) else len(frames)
        sign = change['sign']
        target = frames[start-1]['p2']['control']['target_speed']
        window = frames[start:stop]
        change.update(until_exclusive_ms=stop*STEP, min_gap_m=min(gaps[start:stop]),
                      before_mps=frames[start-1]['speed'], before_gap_m=gaps[start-1],
                      end_gap_m=gaps[stop-1], speed_std_mps=statistics.pstdev(f['speed'] for f in window),
                      gap_std_m=statistics.pstdev(gaps[start:stop]),
                      max_mps=max(f['speed'] for f in window), min_mps=min(f['speed'] for f in window),
                      max_accel_mps2=max(f['acceleration'] for f in window),
                      min_accel_mps2=min(f['acceleration'] for f in window),
                      first_brake_ms=next((f['sim_ms'] for f in window if f['p2']['control']['brake'] > 0), None),
                      already=sign*frames[start-1]['acceleration'] > 0,
                      simultaneous=sign*frames[start]['acceleration'] > 0,
                      response_ms=None, applied_ms=None, lag_ms=None, decision_lag_ms=None,
                       peak_abs_jerk_mps3=max((abs(f['jerk']) for f in window if f.get('jerk') is not None),default=None),
                       stopped_samples=sum(f['speed']<=.005 for f in window))
        for i in range(start, stop-1):
            now, after = frames[i], frames[i+1]
            c = now['p2']['control']
            if (sign*(c['target_speed']-target) > _EPS and sign*now['acceleration'] <= 0
                    and sign*after['acceleration'] > 0 and sign*(after['speed']-now['speed']) > _EPS):
                change.update(response_ms=i*STEP, applied_ms=(i+1)*STEP, lag_ms=(i-start+1)*STEP, decision_lag_ms=(i-start)*STEP,
                              target_mps=c['target_speed'], speed_before_mps=now['speed'],
                              speed_after_mps=after['speed'], grant=c['receipt']['grant'],
                              receipt_sequence=c['receipt']['header']['sequence'])
                break


def _profile(case):
    if case.get('clause') in _RAMPS:
        return _variable_profile(case)
    slot = case['slot']
    _require(type(slot) is int and 1837 <= slot <= 1839 and case['rep'] == slot-1836
             and case['category'] == 'S04' and case['clause'] == 'Q22.2'
             and case['source'] == 'S-Q28-R1' and case['layer'] == '核心'
             and case['supported'] is True and case['step_ms'] == STEP == 50
             and case['timeout_ms'] == _END and case['case_id'] == case['condition']['id']
             and case['cid'] == _CID == digest(case['condition'])
             and digest(case['program']) == _PROGRAM
             and digest({k: v for k, v in case.items() if k != 'case_sha256'}) == case['case_sha256'],
             '未绑定原始匀速跟车条件、脚本、重复位和观察时长')
    return case['program']['events']['q22_follow']['actions']['spawn']['command']


def _leader(f, ms, command, ctx, instant=None):
    x, speed, action = instant or (command['x']+ms/1000., 1., None)
    w = f['world']
    obj, = f['objects']
    _require(w['ms'] == ms and w['token'] == ctx['task'] and w['epoch'] == ctx['epoch']
             and w['entities'] == [obj] and w['ego_contacts'] == w['script_contacts'] == []
             and obj['source'] == 'S' and obj['created_ms'] == 0 and obj['source_ms'] == ms
             and obj['id'] == _LEADER and obj['script_id'] == command['id']
             and all(obj[k] == command[k] for k in ('kind', 'yaw', 'y', 'width', 'length', 'height'))
             and _finite(obj['speed']) and obj['speed'] == speed and _near(obj['x'], x), '同一前车未按原条件持续同道行驶')
    if not ms:
        action = ('q22_follow/1/spawn', command)
    if action:
        event, = w['results']
        _require(event['origin'] == 'event' and event['event'] == action[0]
                 and event['scene_epoch'] == ctx['epoch'] and digest(event['command']) == digest(action[1])
                 and all(type(event[k]) is int and event[k] == ms
                         for k in ('trigger_ms', 'dispatch_ms', 'effective_ms'))
                 and event['error'] == '', '同一前车的世界操作或生效回执不符')
    else:
        _require(w['results'] == [], '跟车期间出现额外世界指令')
    sample = f['observation']
    seen, = sample['objects']
    obs = f['sensor_input']
    raw, = obs['objects']
    _require(sample['source'] == 'S' and sample['state'] == 'observed' and sample['mode'] == 'ideal'
             and sample['sample_ms'] == sample['delivered_ms'] == ms < sample['expires_ms']
             and seen['kind'] == raw['kind'] == 'vehicle' and seen['id'] == _LEADER
             and all(_near(seen[k], obj[k]) for k in ('x', 'y', 'yaw', 'width', 'length', 'speed'))
             and obs['complete'] is True and obs['header'] == header(ctx, 'perception', ms, ms//STEP+1)
             and raw['id'] == str(_LEADER) and raw['dynamic'] is True
             and _near(raw['vx'], speed) and _near(raw['vy'], 0.)
             and all(_near(raw['pose'][k], obj[k]) for k in ('x', 'y', 'yaw'))
             and all(_near(raw[k], obj[k]) for k in ('width', 'length')),
             '前车实体、当拍感知与输入不一致')
    return obj


def _gap(f, obj):
    # Longitudinal clearance from the front of the rotated ego to the
    # leader's rear. The straight, same-lane profile excludes passing.
    x, y, yaw, v = (f[k] for k in ('x', 'y', 'yaw', 'speed'))
    _require(_finite(x, y, yaw, v, f['road_margin'], f['swept_road_lower_m'], f['swept_clearance_lower_m'])
             and 0 <= v <= 1.5 and abs(yaw) < math.pi/2, '主车实测无效、逆向或越速')
    c, s = math.cos(yaw), math.sin(yaw)
    corners = [(x+dx*c-dy*s, y+dx*s+dy*c)
               for dx in (_BODY['front'], -_BODY['rear'])
               for dy in (_BODY['left'], -_BODY['right'])]
    gap = obj['x'] - obj['length']/2 - max(q[0] for q in corners)
    _require(all(150. <= px <= 350. and 398.5 <= py <= 401.5 for px, py in corners)
             and f['collision'] is False and f['road_contact'] is None
             and f['sweep_unknown'] is False and f['road_margin'] >= 0
             and f['swept_road_lower_m'] >= 0 and f['swept_clearance_lower_m'] >= .1
             and f['clearance'] >= .1 and gap >= .1 and _near(f['clearance'], gap),
             '跟车路界、纵向净距或区间扫掠无法闭合')
    return gap


def _sample(f, ms, decision, control, command, ctx, instant=None):
    _require(type(f['sim_ms']) is int and f['sim_ms'] == ms and f['task_start_ms'] == 0
             and not f.get('failed') and not f.get('arrived'), '观察时序中断或出现提前终态')
    gap = _gap(f, _leader(f, ms, command, ctx, instant))
    p = decision['permission']
    r = control['receipt']
    seq = ms//STEP + 1
    _require(decision['now_ms'] == ms and p['context'] == ctx and decision['settled'] is False
             and type(p['grant']) is int and p['grant'] > 0 and type(r['grant']) is int
             and _finite(control['throttle'], control['brake'], control['steer'])
             and 0 <= control['throttle'] <= 1 and 0 <= control['brake'] <= 1
             and not (control['throttle'] and control['brake']) and abs(control['steer']) <= 1
             and r['accepted'] is True and r['stopped'] is False and r['at_goal'] is False
             and r['grant'] == p['grant'] and r['header'] == header(ctx, 'c1', ms, seq),
             '缺少同一任务、授权和时刻的 C1 跟车回执')
    if ms == 0:
        _require(p['phase'] == 'preparing' and p['move'] is False and decision['trajectory'] is None
                 and f['speed'] == 0 and _near(gap, 5.) and control['throttle'] == 0
                 and control['brake'] > 0, '主车未按原初态静止准备')
        return gap
    ld, lp = (decision['product'][k] for k in ('ld', 'lp'))
    traj = decision['trajectory']
    _require(p['phase'] == 'running' and p['move'] is True
             and ld['valid'] is True and ld['stop'] is False and ld['overtake'] is False
             and ld['left'] is ld['right'] is False and ld['speed_limit'] == 1.5
             and ld['source_ns'] == lp['source_ns'] == ms*1000000 < min(ld['deadline_ns'], lp['expires_ns'])
             and lp['accepted'] is True and lp['intent'] == 'FOLLOW'
             and (lp['pass'] == 'NONE' or (instant is not None and lp['pass'] == 'ABANDONED'))
             and lp['target'] == str(_LEADER) and lp['safety'] == 'NORMAL'
             and traj['reason'] == lp['reason'] == 'follow:' + str(_LEADER)
             and traj['behavior'] == 'follow' and traj['grant'] == p['grant']
             and traj['header'] == header(ctx, 'lp', ms, seq) and len(traj['points']) >= 2
             and decision['validation']['ok'] is True and control['state'] == 'tracking'
             and _finite(control['target_speed']) and 0 < control['target_speed'] <= 1.5, '未持续取得同一前车的 LD、LP、校验及控制回执')
    return gap


def complete_follow(case, ms, frame, decision, control, *, event_starts=None):
    """SDK endpoint only. Caller must already have excluded inhibits and failures."""
    if ms == case.get('timeout_ms') and case.get('clause')=='Q22.15':
        from .restart_window import endpoint
        return endpoint(case,ms,frame,decision,control,event_starts,stationary=False)
    if ms == case.get('timeout_ms') and case.get('clause')=='Q22.14':
        from .drive_window import endpoint
        return endpoint(case,ms,frame,decision,control,event_starts,stationary=False)
    if ms == case.get('timeout_ms') and case.get('clause') in ('Q22.12','Q22.13'):
        from .queue_window import endpoint
        return endpoint(case,ms,frame,decision,control,event_starts)
    if ms == case.get('timeout_ms') and case.get('clause') in ('Q22.7','Q22.10','Q22.11'):
        from .sequence_follow import endpoint
        return endpoint(case, ms, frame, decision, control, event_starts, stationary=False)
    if ms != _END:
        return False
    try:
        command = _profile(case)
        variable = case['clause'] in _RAMPS
        instant = _endpoint(case, command, event_starts) if variable else None
        _sample(frame, ms, decision, control, command, decision['permission']['context'], instant)
        if variable:
            # The SDK has not yet attached p2 or the current target_speed to
            # the frame at this point. These are mandatory in the audit.
            verify_plan(frame,decision,control)
            # End observation without pronouncing on stability or past responses.
            return frame['speed'] > 0 and frame.get('failed', '') == '' and frame.get('arrived', False) is False
        return _near(frame['speed'], 1.) and _near(control['target_speed'], 1.)
    except _BAD:
        return False


def _audit(case, frames, outcome, trigger):
    command = _profile(case)
    _require(outcome['status'] == 'observed_follow' and outcome['reason'] == 'follow_window_complete'
             and outcome['measured_stop'] is outcome['arrived'] is outcome['collision'] is False
             and len(frames) == _END//STEP+1, '非完整跟车观察终点，禁止改判原失败或虚报停稳、到达')
    variable = case['clause'] in _RAMPS
    x, speed = command['x'], command['speed']
    sends, changes = {}, []
    starts = {'q22_follow': 0}
    active = {}
    slow_since = None
    abandoned = 0
    if variable:
        threshold = case['condition']['params']['at_m']
        first = next((f['sim_ms'] for f in frames if f['objects'][0]['x']-x >= threshold), None)
        _require(first in (40000, 40050), '前车实际首次达到里程的时间不符')
        starts, sends, changes = _schedule(case, first)
        for key, begin in starts.items():
            actions = case['program']['events'][key]['actions']
            last = begin + max(a.get('delay_ms', 0) for a in actions.values())
            for t in range(begin, last+STEP, STEP):
                active.setdefault(t, {})[key] = begin
    if trigger is not None:
        if variable:
            _require(all(type(trigger[k]) is int and trigger[k]==0 for k in ('permit_sends','permit_replies'))
                     and trigger['required_external_evidence']==case['requirements']==[] and trigger['receipts']==[]
                     and trigger['incident']==trigger['reroute']=={},'变速跟车出现额外许可或干预')
        _require((not variable or trigger['trigger_ms'] is None)
                 and type(trigger['slot']) is int and trigger['slot'] == case['slot'] and trigger['cid'] == case['cid']
                 and trigger['case_sha256'] == case['case_sha256'] and trigger['program_sha256'] == digest(case['program'])
                 and type(trigger['verified_frames']) is type(trigger['last_ms']) is int
                 and trigger['verified_frames'] == len(frames) and trigger['last_ms'] == _END
                 and type(trigger['dispatch_ms']) is int and trigger['dispatch_ms'] == 0
                 and digest(trigger['events_first_ms']) == digest(starts)
                 and digest(trigger['actors_first_ms']) == digest({str(_LEADER): 0})
                 and digest(trigger['actions']) == digest({'event': len(sends)+1})
                 and not any(trigger[k] for k in ('errors', 'untriggered', 'unconfirmed', 'incomplete_actions',
                                                 'missing_external_ops', 'rejected', 'interruption')),
                 '跟车触发、脚本或完整录制回读不符')
    ctx = frames[0]['p2']['context']
    _require(ctx['scene'] == int(case['case_sha256'][:13], 16) and ctx['ego'] == 'Ego_001',
             '错误的跟车场景或主车')
    if variable:
        _settings(case,ctx,frames[0]['p2']['product']['installation'])
    gaps, speeds = [], []
    previous = None
    for index, f in enumerate(frames):
        ms = index*STEP
        p = f['p2']
        packet = p['input']
        _require(f['failed'] == '' and f['arrived'] is False and not p['protection'] and p['fault'] is None
                 and p['context'] == ctx and p['case_id'] == case['case_id']
                 and packet['now_ms'] == ms and packet['observations'] == f['sensor_input']
                 and packet['receipt'] == f['execution_receipt'] == (previous['receipt'] if previous else None),
                 f'{ms} ms 原生录制、规划输入或前拍回执异常')
        if previous:
            applied = f['control']
            old = frames[index-1]
            # Trapezoidal longitudinal integration on this straight, forward
            # profile independently ties the speed trace to the recorded poses.
            travel = math.hypot(f['x']-old['x'], f['y']-old['y'])
            _require(_near(travel, (old['speed']+f['speed'])*STEP/2000.)
                     and applied['accepted'] is True and applied['source_ms'] == ms-STEP
                     and all(applied[k] == previous[k] for k in ('throttle', 'brake', 'steer'))
                     and 0 <= f['x']-frames[index-1]['x'] <= 1.5*STEP/1000.+_EPS,
                     f'{ms} ms 前拍执行与跟车运动不符')
        previous = p['control']
        instant = None
        if variable:
            _event_clock(f['world'], ms, case['program']['events'], active.get(ms, {}))
            _execution_frame(f, frames[index-1] if index else None, ctx, ms)
            if index:
                x += speed*STEP/1000.
            if ms in sends:
                speed = sends[ms][1]['speed']
            instant = (x, speed, sends.get(ms))
            if ms:
                # Motion::plan evaluates a slow leader, then abandons the
                # overtake before leaving when permission is absent.
                if .1 <= speed <= .8 and _CRUISE-speed >= .4:
                    if slow_since is None:
                        slow_since = ms
                else:
                    slow_since = None
                if p['decision']['product']['lp']['pass'] == 'ABANDONED':
                    _require(slow_since is not None and ms-slow_since >= 3000,
                             '没有持续低速依据的超车放弃记录')
                    abandoned += 1
        gaps.append(_sample(f, ms, p['decision'], previous, command, ctx, instant))
        speeds.append(f['speed'])
        if not variable and ms >= _END-_TAIL:
            _require(_near(previous['target_speed'], 1.), '末十秒控制目标速度不稳定')
    # This is a sufficient positive witness, not a new tolerance for an
    # uncertain result. Require actual closing followed by a continuous
    # numerically constant final 10 s (the original review's reporting span).
    closing = next((i for i in range(1, len(gaps)) if gaps[i] < gaps[i-1]-_EPS), None)
    stable = len(gaps)
    while (stable and _near(speeds[stable-1], speed) and _near(gaps[stable-1], gaps[-1])
           and (not variable or (stable-1)*STEP >= changes[-1]['end_ms']
                and _near(frames[stable-1]['p2']['control']['target_speed'], speed))):
        stable -= 1
    if variable:
        _responses(changes, frames, gaps)
        # The 10 s span is the original reporting interval, not an acceptance
        # tolerance. Retain the raw variation when stability is not proven.
        prior = changes[0]['ms']//STEP
        before = speeds[prior-_TAIL//STEP-1:prior]
        lead = command['speed']
        pre = dict(lead_mps=lead, speed_std_mps=statistics.pstdev(before),
                   gap_std_m=statistics.pstdev(gaps[prior-len(before):prior]),
                   steady=all(_near(v, lead) and _near(gaps[i], gaps[prior-1])
                              for i,v in enumerate(before,prior-len(before))))
    else:
        _require(closing is not None and closing < stable and gaps[-1] < gaps[0]-_EPS
                 and stable*STEP <= _END-_TAIL, '未实际接近同一前车或末十秒未证实同速稳距')
    settled = stable*STEP <= _END-_TAIL
    tail = _TAIL//STEP+1
    steady = gaps[-tail:]
    return dict(leader=str(_LEADER), observed_ms=_END, frames=len(frames), follow_samples=len(frames)-1,
                first_follow_ms=STEP, approach_ms=closing*STEP if closing is not None else None,
                stable_since_ms=stable*STEP if settled else None,
                approach_to_stable_ms=(stable-closing)*STEP if settled and closing is not None and closing < stable else None,
                min_gap_m=min(gaps), max_gap_m=max(gaps),
                speed_std_mps=statistics.pstdev(speeds), gap_std_m=statistics.pstdev(gaps),
                tail_ms=_TAIL, tail_mean_gap_m=statistics.mean(steady), tail_gap_std_m=statistics.pstdev(steady),
                tail_mean_speed_mps=statistics.mean(speeds[-tail:]), tail_speed_std_mps=statistics.pstdev(speeds[-tail:]),
                tail_speed_error_max_mps=max(abs(v-speed) for v in speeds[-tail:]),
                **(dict(changes=changes, distance_trigger_ms=first, final_lead_mps=speed,
                        before=pre, abandoned_samples=abandoned, event_actions=1+len(sends),
                        road_limit_mps=1.5, cruise_limit_mps=_CRUISE,
                        max_speed_mps=max(speeds), max_accel_mps2=max(f['acceleration'] for f in frames),
                        min_accel_mps2=min(f['acceleration'] for f in frames),
                        peak_abs_jerk_mps3=max(abs(f['jerk']) for f in frames[1:])) if variable else {}))


def verify_follow(case, frames, outcome, trigger=None):
    """Reconstruct the interval or raise ValueError. Never rewrite a recorded outcome."""
    try:
        from .drive_channel import selected as drive_selected
        from .restart_bound import selected as restart_selected
        if restart_selected(case):
            from .restart_window import audit as restart_audit
            return restart_audit(case,frames,outcome,trigger)
        if drive_selected(case):
            from .drive_window import audit as drive_audit
            return drive_audit(case,frames,outcome,trigger)
        from . import queue_window
        if queue_window.selected(case):
            return queue_window.audit(case,frames,outcome,trigger)
        from .sequence_follow import selected, audit
        if selected(case):
            return audit(case, frames, outcome, trigger)
        return _audit(case, frames, outcome, trigger)
    except (KeyError, IndexError, TypeError, OverflowError, AttributeError) as exc:
        raise ValueError('跟车观察证据缺失或损坏 ' + str(exc)) from exc
