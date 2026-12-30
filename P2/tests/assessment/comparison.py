"""只读比对 P1 封存基础重复与 P2 实录的共同物理窗口。不得据此重判任一侧。"""
import base64
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
from types import SimpleNamespace

from .metrics import RULES_SHA, STEP, _accepted, _rules

# 复核锚点是签认时既有报告，不从任意「最新」目录选择样本。
VERIFY_SHA = '9c2f11cae5b7cd0b8eb1eb3e105b65717ff5ebc0b3836c2828cdba7f8229508a'
PLAN_SHA = 'e23d6c2729bae8bfe228de1d393101b091bfa673f31dbfd0e456b3caaefa7a01'
TARGETS = {'M04': ('Q19.1', (1, 2, 3)), 'M05': ('Q19.5', (250, 251, 252))}
OBJECT = 1073741825  # S 将原生 1 映射至可编辑对象号段。
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, sqlite3.Error)
LIMITS = [
    '仅比较共同外部触发后的实测物理量。P1 原结论、P2 功能与安全验收分别保留。',
    'P1 独立借道授权未通过，规划输入、C1 接口和启动节拍有别。不能把差异归因于规划算法。',
    '任务终态、绕行段和响应口径不同，未闭合绕行的距离、换侧与到达误差不比较。',
    '早停时的更大净距不能证明绕行更安全。瞬时帧指标不能替代扫掠或安全检查。',
    '历史 10.12 并行负载缺证，保留 93/94。CPU、内存、时延、超时和服务分段均不相减。',
]


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _digest(value):
    return _sha(json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True,
                           allow_nan=False).encode())


def _bytes(path, sha):
    raw = path.read_bytes()
    _require(_sha(raw) == sha, '摘要不符 ' + path.name)
    return raw


def _read(path):
    return json.loads(path.read_bytes())


def _inventory(root):
    evidence = root / 'openspec/changes/adapt-s-for-p1-baseline/evidence'
    folder = evidence / 'formal/snapshot-R1-4283'
    proof = json.loads(_bytes(folder / 'verification.json', VERIFY_SHA))
    name = '基线版本.json'
    report = json.loads(_bytes(folder / 'reports' / name, proof['files'][name]))
    data = report['data']
    plan = json.loads(gzip.decompress(_bytes(evidence/'conditions/plan.json.gz', PLAN_SHA)))
    records = data['recordings']
    _require(len(records) == 584 and records.keys() == proof['records'].keys()
             and proof['batch'] == report['batch'] and _digest(plan) == data['source']
             and plan['step_ms'] == STEP and plan['versions'] == dict(planning='P1.0.0', control='C1.0.0'),
             '原始实录、批次或计划不符')
    attempts = {a['id']: a for a in data['attempts']}
    entries = data['conditions']
    wanted = {entries[plan['slots'][slots[0]-1]['cid']]['input_digest']: key
              for key, (_, slots) in TARGETS.items()}
    base, other = {}, []
    for token, rec in records.items():
        condition = entries[rec['condition']]
        key = wanted.get(condition['input_digest'])
        if key is None:
            continue
        slot, rep = rec['slot'], rec['rep']
        origin = proof['records'][token]
        attempt = attempts[token]
        result = attempt['result']
        _require(slot == origin['position'] == attempt['slot'] and token == result['run_id']
                 and _digest(result) == rec['result_digest'] and rec['condition'] == result['condition'],
                 f'位置 {slot} 原判或运行身份不一致')
        summary = dict(slot=slot, run_id=token, repeat=rep, case_id=key, clause=condition['clause'],
                       kind=rec['kind'], platform=result.get('platform'), triggered=result.get('triggered'),
                       algorithm=result.get('algorithm'), reason=result.get('reason'),
                       failed_metrics=rec['failed_metrics'], source=origin['source'])
        clause, slots = TARGETS[key]
        if slot not in slots:
            other.append(summary)
            continue
        row = plan['slots'][slot-1]
        _require(rec['kind'] == 'original' and rep == row['rep'] == slots.index(slot)+1
                 and row['slot'] == slot and row['cid'] == rec['condition'] and row['id'] == condition['id']
                 and clause == condition['clause'] and rec['mode'] == '固定世界'
                 and (key, rep) not in base, f'基础位置 {slot} 重复或被替代')
        base[key, rep] = (summary, rec, result, origin)
    _require(len(base) == 6, '六个基础位置不全')
    return base, sorted(other, key=lambda e: e['slot'])


def _archive(path):
    from history import read_run
    _require(re.fullmatch('[0-9a-f]{32}', path.name), '运行号格式无效')
    wal = path/'history.db-wal'
    _require(not wal.exists() or wal.stat().st_size == 0, '录制尚有未合并写入')
    run = read_run(path.parent, path.name)
    m = run.manifest
    sdk = _read(path/'sdk-execution.json')
    _require(run.status == 'complete' and not run.sdk_error and m['events_complete'] is True
             and m['request_id'] == run.run_id and m['step_ms'] == STEP and m['recording'] == 'locked'
             and m['frame_count'] == sdk['steps'] and m['last_ms'] == sdk['last_sdk_ms']
             == (m['frame_count']-1)*STEP and sdk['first_sdk_ms'] == 0, '原始录制不完整')
    members = _read(path/'sdk-members.json')
    for role in ('planning', 'control'):
        _require(members[role]['token'] == run.run_id and members[role]['role'] == role
                 and members[role]['identity'] == m['binding'][role]['identity'], role+' 注册回执不符')
    return run, sdk


def _c1(root, old, new, readback):
    from P2.adapters.control.frozen import CORE_SHA, YAML_SHA, T100_SHA
    a, b = old.manifest['binding']['control'], new.manifest['binding']['control']['identity']
    raw = readback['parameters']
    params = {'c1_control/'+k: v for k, v in b['effective_parameters'].items()}
    params['c1_control/use_sim_time'] = True
    _require(b['version'] == 'C1.0.0' and b['frozen'] is True and b['registration'] == 'C1_Control'
             and all(b[k] == v for k, v in a['identity'].items()) and not a['overrides']
             and b['tracker_core_sha256'] == CORE_SHA and b['control_yaml_sha256'] == YAML_SHA
             and b['vehicle_yaml_sha256'] == T100_SHA and params == a['values']
             and readback['token'] == old.run_id and not readback['differences']
             and all(raw[k] == v for k, v in params.items()) and raw['c1_control/task_id'] == old.run_id,
             'C1 冻结身份、参数或实收读回不一致')
    for sim in (old.path.parents[3], root/'S'):
        prefix = sim/'runs/tad-sim/modules/C1_Control/install'
        _bytes(prefix/'local/lib/python3.10/dist-packages/c1_control/tracker_core.py', CORE_SHA)
        _bytes(prefix/'share/c1_control/config/control.yaml', YAML_SHA)
        _bytes(sim/'vehicle/t100.yaml', T100_SHA)
    return dict(version=b['version'], core_sha256=CORE_SHA, yaml_sha256=YAML_SHA,
                vehicle_sha256=T100_SHA, effective_parameters=b['effective_parameters'])


def _files(root, old, new, freeze):
    """P1 原始场景快照与 P2 SDK 运行副本各按自己的清单验证。"""
    from P2.adapters.simulation.scenarios import vehicle
    a,b = old.manifest,new.manifest
    folder = old.path.parents[1]/'scene-snapshots'/a['snapshot']['scene_digest']
    revision = json.loads(_bytes(folder/'revision.json', a['loaded_inputs']['revision.json']))
    _require(revision['configuration']['binding'] == a['binding']
             and revision['files'][revision['refs']['traffic']] == a['loaded_inputs'][revision['refs']['traffic']]
             and freeze['vehicle'] == vehicle() and freeze['step_ms'] == STEP, '场景快照或车辆参数不一致')
    session = new.path.parents[1]/'sessions'/new.run_id/'data/scenario'
    for base, files in ((folder, revision['files']), (session, b['loaded_inputs'])):
        for name, sha in files.items():
            path = base/name
            _require(path.resolve(strict=True).is_relative_to(base.resolve()), '场景文件越界')
            _bytes(path,sha)
    p1root = old.path.parents[3].parent
    inputs = freeze['inputs']
    common = ['S/adapter/'+f+'.py' for f in ('weather','observation','adapter_core')]
    checked = {k: inputs[k] for k in common}
    engines = a['snapshot']['native_engines']
    service = 'S/vendor/tadsim-1.0.0/opt/tadsim/resources/app/service/'
    for key,digest in engines.items():
        name = service+key
        # 最早工程探针未冻结 envpb 动态库。保留此缺口，不能向正式批次沿用。
        if key != 'envpb/libenvpb.so' or not new.path.parents[1].name.startswith('p2-probe-') or name in inputs:
            _require(inputs[name] == digest, '原生组件指纹不一致 '+key)
        checked[name] = digest
    for name, digest in checked.items():
        _bytes(p1root/name,digest)
        _bytes(root/name,digest)
    return dict(p1_scene_sha256=a['snapshot']['scene_digest'], p2_loaded_inputs=b['loaded_inputs'],
                common_sha256=checked, envpb_frozen=service+'envpb/libenvpb.so' in inputs)


def _scene(old, new, s1, s2, key):
    from P2.adapters.simulation.scenarios import SPEC
    a, b = old.manifest, new.manifest
    x, y = a['snapshot'], b['snapshot']
    u, v = s1['native_reset'], s2['native_reset']
    case = b['condition']
    _require(all(x[k] == y[k] for k in ('bundle_id', 'source_id', 'supplement_sha256',
             'map_generator_sha256', 'connection_audit_sha256', 'projection', 'ego_geometry',
             'simulation_release', 'step_ms', 'traffic_random_seed'))
             and x['traffic_random_seed'] == case['seed'] == 55 and x['step_ms'] == STEP
             and all(not x[k] and not y[k] for k in ('traffic_events', 'scene_objects', 'waypoints'))
             and all(u[k] == v[k] for k in ('vehicle_measurements', 'measured_geometry',
                                            'start_wgs84', 'start_yaw', 'goal_wgs84'))
             and all(u['measured_geometry'][k] == x['ego_geometry'][k] for k in ('boundingBoxCenter','dimensions'))
             and u['measured_geometry']['axle']['wheelbase'] == SPEC['dimensions']['wheelbase_m']
             and a['binding']['ego'] == b['binding']['ego'] == 'Ego_001'
             and x['start_speed'] == y['start_speed'] == 0
             and not case['commands'] and case['fault'] is None, '场地、初态、任务或 T100 实测几何不同')
    side = case['graph']['edges']
    _require(len(side) == 1 and side[0]['id'] == 'static' and not side[0]['closed']
             and [side[0]['left'], side[0]['right'], side[0]['speed_limit']] == [4.5,1.5,1.5]
             and side[0]['borrow_left'] is True and side[0]['borrow_right'] is False
             and a['formal']['roads'] == ['static'] and a['formal']['lateral_m'] == [-1.5,4.5]
             and a['formal']['observation_ms'] == case['timeout_ms'] == 180000, '参考道路或时限不是冻结条件')
    for i, (field, pos) in enumerate((('start_pose',140.), ('goal_pose',220.))):
        target = (pos, 330., 0.)
        pt = side[0]['center'][i]
        _require(all(math.dist(p, target) <= .001 for p in (x[field], y[field], (pt['x'],pt['y'],pt['yaw']))),
                 '参考任务或朝向不同')
    _require(math.dist(s1['start'], v['start']) <= .001 and math.dist(s1['goal'], v['goal']) <= .001,
             '两次 SDK 实收起终点不同')
    for run in (old, new):
        folder = run.path.parents[1]/'sites'/x['bundle_id']
        for filename, field in [('roads.xodr','xodr_sha256'), ('effective.json','map_sha256'),
                                ('audit.json','connection_audit_sha256'), ('simulation.json','supplement_sha256')]:
            _bytes(folder/filename, x[field])
        inputs = run.manifest['loaded_inputs']
        _require(inputs['hadmap/'+x['map_name']] == x['xodr_sha256'], '实收道路摘要不符')
    traffic = [[v for k,v in m['loaded_inputs'].items() if k.endswith('_traffic.xml')] for m in (a,b)]
    sensor = a['binding']['observation']
    _require(len(traffic[0]) == 1 and traffic[0] == traffic[1] and sensor == case['sensor']
             == b['binding']['observation'] and sensor['mode'] == 'ideal' and sensor['hz'] == 20
             and sensor['seed'] == 1 and sensor['delay_ms'] == 0, '交通脚本或感知配置有差异')
    cmd = dict(op='add', id=1, x=180., y=330. if key == 'M04' else 331.5, yaw=0.,
               length=2., width=2. if key == 'M04' else 6., height=1.)
    event = dict(at_ms=0, command=cmd)
    barrier = x['barriers']
    _require(barrier == a['binding']['barriers'] and len(barrier) == 1
             and barrier[0]['command'] == cmd and barrier[0]['at_ms'] == 0
             and case['objects'] == [event], '投放或清障条件不一致')
    e1, e2 = old.events, new.events
    _require(len(e1) == len(e2) == 1 and e1[0]['sim_ms'] == e2[0]['sim_ms'] == 0
             and e1[0]['object_id'] == OBJECT and e2[0]['object_id'] == 1
             and e1[0]['action'] == 'barrier' and e2[0]['action'] == 'scene'
             and e1[0]['params']['command'] == cmd and not e1[0]['params']['error']
             and e1[0]['params']['effective_ms'] == 0 and e2[0]['params'] == event, '物理事件未匹配')
    return dict(bundle_id=x['bundle_id'], xodr=x['xodr_sha256'], traffic=traffic[0][0],
                start=v['start'], goal=v['goal'], observation_sha256=_digest(sensor), obstacle=cmd,
                p1_authorization=a['formal']['independent_authorization'])


def _weather_ok(frame):
    from adapter.weather import read_native
    t, w = frame['sdk_ms'], frame.get('weather')
    if not w or 'ENVIRONMENTAL' not in frame.get('native_messages', {}):
        return False
    native = read_native(t, base64.b64decode(frame['native_messages']['ENVIRONMENTAL'], validate=True))
    good = (native == w['native'] and w['setting'] == dict(rain_mmh=0., visibility_m=30000., sun_lux=80000.)
            and w['effects'] == dict(algorithm=False, perception=False, physics=False, visual=False)
            and all(w[k] is None for k in ('override','transition','applied_motion','next_motion','perception')))
    if t == 0 and not native['payload']:
        return good and native['quality'] == 'missing' and w['current'] is None
    return (good and native['quality'] == 'valid' and native['values'] == w['setting']
            and w['current']['source'] == 'ENVIRONMENTAL' and w['current']['values'] == w['setting'])


def _seen(f, p2):
    obs = f['observation']
    t = f['sim_ms']
    _require(obs['mode'] == 'ideal' and obs['seed'] == 1 and obs['override'] is None
             and obs['sample_ms'] == obs['delivered_ms'] == t and obs['source'] == 'S'
             and obs['state'] == ('observed' if obs['objects'] else 'empty'), f'{t} ms 感知交付不完整')
    if not obs['objects']:
        return False
    target = obs['objects'][0]
    _require(len(obs['objects']) == 1 and target['id'] == OBJECT, '首次可见对象编号不同')
    if p2:
        inputs = f['p2']['input']['observations']
        h = inputs['header']
        _require(inputs['complete'] is True and h['source'] == 'perception'
                 and h['stamp_ms'] == t < h['expires_ms'] and h['context'] == f['p2']['context']
                 and h['instance'] == f['p2']['context']['task'], 'P2 感知时刻或场景不符')
        item = inputs['objects'][0]
        point = item['pose']
    else:
        inputs = f['perception_rx']
        _require(inputs['sdk_ms'] == t and inputs['frame'] == 'map', 'P1 同帧感知接收缺证')
        item = point = inputs['objects'][0]
    _require(len(inputs['objects']) == 1 and str(item['id']) == str(OBJECT)
             and all(math.isclose(point[k], target[k], abs_tol=1e-5) for k in ('x','y')),
             '感知实收与同帧发出对象不符')
    return True


def _trace(run, sdk, cmd, *, p2, until):
    from adapter import editable_world
    from adapter.adapter_core import convex_polygons_distance
    from P2.adapters.simulation.scenarios import SPEC
    fields = {'world','observation','weather','native','control','decision','self_rx'}
    from .receipt_audit import _kinematics
    rows = []
    previous = None
    visible = low = stopped = weather_gap = None
    started = False
    dispatch = sdk['task_start_ms']
    for i, f in enumerate(run.frames(fields)):
        t = i*STEP
        _require(f['sim_ms'] == t == f['sdk_ms'] and (t < dispatch or f['task_start_ms'] == dispatch),
                 '帧不连续或派发时刻不一致')
        if not i:
            _require(f['speed'] == 0 and math.dist((f['x'], f['y'], f['yaw']), (140.,330.,0.)) <= .001,
                     '车辆初态与任务不符')
        if weather_gap is None and not _weather_ok(f):
            weather_gap = t
        if p2:
            p = f['p2']
            _require(p['context'] == run.manifest['p2_context']
                     and p['case_id'] == run.manifest['condition']['case_id']
                     and p['control']['diagnostics']['controller'] == run.manifest['binding']['control']['identity'],
                     f'{t} ms P2 任务或控制核心不一致')
        obj = f['objects'][0]
        _require(len(f['objects']) == 1 and obj['id'] == OBJECT and obj['native_id'] == cmd['id']
                 and obj['kind'] == 'static' and obj['source'] == 'S' and obj['speed'] == 0
                 and obj['created_ms'] == 0 and all(obj[k] == cmd[k] for k in ('x','y','yaw','length','width','height')),
                 f'{t} ms 障碍物或持续条件不同')
        control = f['control']
        angle = f['steer_deg'] if p2 else f['outputs']['steer_deg']
        _require(all(type(v) in (int,float) and math.isfinite(v) for v in
                     (f['speed'],f['acceleration'],f['yaw_rate'],f['clearance'],angle,
                      control['steer'],control['throttle'],control['brake']))
                 and math.isclose(angle, control['steer'] * SPEC['equivalent_front_steer_limit_deg'], abs_tol=1e-7)
                 and type(f['collision']) is bool, f'{t} ms 原始运动或控制证据缺失')
        if previous is not None:
            expected = _kinematics(previous,control)
            _require(all(abs(f[k]-expected[k]) <= 1e-8 for k in
                         ('x','y','yaw','speed','acceleration','yaw_rate')), f'{t} ms 控制与运动学复算不符')
        previous = f
        body = editable_world.ego_box(SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw']), SPEC['envelope_m'])
        clearance = convex_polygons_distance(body, editable_world.box(obj))
        _require(math.isclose(clearance, f['clearance'], abs_tol=1e-6), f'{t} ms 车身净距复算不符')
        if abs(f['speed']) > .05:
            started = True
            low = None
        elif started:
            if low is None:
                low = t
            if t-low >= 1000 and stopped is None:
                stopped = t
        if visible is None and _seen(f,p2):
            _require(started and t >= dispatch, '首次感知时尚未行驶')
            visible = t
        if visible is not None:
            _require(control['accepted'] is True and (not p2 or _accepted(p,t)),
                     f'{t} ms 无有效控制命令或回执')
            rows.append(dict(ms=t, speed=f['speed'], acceleration=f['acceleration'], yaw_rate=f['yaw_rate'],
                             steer=angle, clearance=clearance, collision=f['collision']))
        if t == until:
            break
    _require(rows and rows[-1]['ms'] == until, '缺首次实收或共同窗口不完整')
    return dict(rows=rows, dispatch_ms=dispatch, visible_ms=visible, stopped_05_ms=stopped,
                weather_gap_ms=weather_gap)


def _measure(rows):
    def peak(key, fn, choose=max):
        samples = [(fn(r),r['ms']) for r in rows]
        value, ms = choose(samples, key=lambda x: x[0])
        results[key] = dict(value=value, ms=ms, samples=len(samples))

    results = {}
    peak('clearance', lambda r: r['clearance'], min)
    peak('accel', lambda r: abs(r['acceleration']))
    peak('lat_acc', lambda r: abs(r['speed']*r['yaw_rate']))
    hits = [r['ms'] for i,r in enumerate(rows) if r['collision'] and (not i or not rows[i-1]['collision'])]
    results['collision'] = dict(value=len(hits), ms=hits[0] if hits else rows[-1]['ms'], samples=len(rows))
    for key, get in [('jerk', lambda r: r['acceleration']), ('steer_jitter', lambda r: r['steer']),
                     ('curvature_change', lambda r: r['yaw_rate']/r['speed'] if abs(r['speed'])>.01 else None)]:
        samples = []
        for a,b in zip(rows,rows[1:]):
            u,v = get(a),get(b)
            if u is not None and v is not None:
                samples.append((abs(v-u)*(1000/STEP if key == 'jerk' else 1), b['ms']))
        value, ms = max(samples, default=(None,None))
        results[key] = dict(value=value, ms=ms, samples=len(samples))
    return results


def _difference(first, second, rule, allowed, key=None):
    before, after = first['value'], second['value']
    delta = after-before if allowed and before is not None and after is not None else None
    description = '缺证'
    if delta is not None:
        description = '仅列差值'
        if rule.get('direction'):
            description = ('容差内' if abs(delta) <= rule['tolerance'] else
                           '数值增大' if delta > 0 else '数值减小')
    def annotated(item):
        v = item['value']
        if v is None or rule.get('limit') is None:
            return dict(item, within_window_limit=None)
        # 与原 Q28 数值表示例外一致，保留原始峰值，不用对比容差放宽门限。
        if key == 'accel' and rule['limit'] == 3 and 3 < v <= 3+1e-12:
            v = 3.
        ok = v <= rule['limit'] if rule['direction'] == 'lower' else v >= rule['limit']
        return dict(item, within_window_limit=ok)
    return dict(rule, p1=annotated(first), p2=annotated(second), delta=delta, comparison=description)


def _common(p1, p2, key, allowed):
    n = min(len(p1['rows']), len(p2['rows']))
    _require(n >= 1, '无共同帧')
    horizon = (n-1)*STEP
    x, y = (_measure(p['rows'][:n]) for p in (p1,p2))
    rules = _rules()['metrics']
    metrics = {k: _difference(x[k],y[k],rules[k],allowed,k) for k in x}
    if key == 'M05':
        def stop(trace):
            t = trace['stopped_05_ms']
            dt = t-trace['visible_ms'] if t is not None and t > trace['visible_ms'] else None
            return dict(value=dt, ms=t, samples=1 if dt is not None else 0)
        metrics['visible_to_stopped_05'] = _difference(stop(p1), stop(p2),
            dict(unit='ms',dimension='停车事件',limit=None,direction=None,tolerance=None),allowed)
    return dict(samples=n, duration_ms=horizon, step_ms=STEP, anchor='first_received_object',
                p1_start_ms=p1['visible_ms'], p2_start_ms=p2['visible_ms']), metrics


def _scene_view(new, row, freeze, key, details):
    """Classify the extra M04 terminal status without changing the recorded run."""
    policy = freeze['gates'].get('m04_events')
    if key != 'M04' or policy is None:
        return new
    _require(policy == 'm04-single-scene-with-verified-goal-stop-v1', '未识别的 M04 事件口径')
    if not new.outcome.get('arrived') and len(new.events) == 1:
        # A non-arrival can still have a single physical event under the original rule.
        return new
    from .terminal_event import refine_m04
    a, d = row['audit'], row['deadline_evidence']
    t, n = new.manifest['last_ms'], new.manifest['frame_count']
    _require(row['expected'] is True and row['functional']['ok'] is True
             and row['safety']['known'] is True and row['safety']['observed'] is False
             and row['complete'] is True and row['run_id'] == new.run_id
             and row['last_ms'] == t and row['frames'] == n
             and a['ok'] is True and a['checked_frames'] == a['native_frames'] == n
             and a['applied_pairs'] == n-1 and a['unconfirmed_frames'] == 0
             and _digest(new.outcome) == _digest(row['outcome']),
             'M04 终态、完整性或实收核对不符')
    _require(d['verified'] is True and d['summary']['run_id'] == new.run_id
             and d['summary']['steps'] == n and d['summary']['source'] == 'linux_timerfd_sdk_and_dispatch_v1',
             'M04 时限回执缺证')
    raw = row['raw_sha256']
    _require(raw == row['evidence']['archive'], 'M04 复算清单与报告不符')
    session = new.path.parents[1]/'sessions'/new.run_id
    for name in ('manifest.json','sdk-members.json','sdk-execution.json','route.json',
                 'diagnostics.blocks','history.db','sdk.blocks','audit.json'):
        _bytes(new.path/name, raw[name])
    for name in ('planning-deadlines.json','control-deadlines.json','dispatch-deadlines.json',
                 'interval.json','service-ready.json','resume.json','control-stop.json'):
        _require(raw['sessions/'+name] == d['summary']['sha256'][name], 'M04 调度与复算清单不符')
        _bytes(session/name, raw['sessions/'+name])
    before, last = new.at(t-STEP), new.at(t)
    _require(not before['gaps'] and not last['gaps'] and before['sample_ms'] == t-STEP
             and last['sample_ms'] == last['frame']['sim_ms'] == t
             and last['frame']['p2']['context'] == new.manifest['p2_context'],
             'M04 末两帧缺失或身份错误')
    events = new.events
    physical, diagnostic = refine_m04(events,before['frame'],last['frame'],new.outcome)
    details['event_evidence'] = dict(policy=policy, events_sha256=_digest(events), physical=physical,
                                     diagnostic=diagnostic, terminal_ms=t)
    return SimpleNamespace(manifest=new.manifest, path=new.path, events=[physical])


def _pair(root, source, item, row, freeze, dispatched, details):
    summary, rec, result, origin = item
    key, rep = summary['case_id'], summary['repeat']
    token = row['run_id']
    _require(source and dispatched[key,rep] == [token]
             and re.fullmatch('[0-9a-f]{32}',token), 'P2 派发记录与运行号不符')
    p1path = root/'S/runs'/origin['source']/'S/runs/tad-sim/runs'/summary['run_id']
    _bytes(p1path/'manifest.json', origin['recording'])
    readback = json.loads(_bytes(p1path/'module-readback.json', origin['readback']))
    old, s1 = _archive(p1path)
    new, s2 = _archive(source/'runs'/token)
    a,b = old.manifest,new.manifest
    row_metrics = row['metrics']
    meta = b['snapshot']['p2_mvp']
    _require(a['campaign']['slot'] == rec['slot'] and a['campaign']['rep'] == rep
             and a['campaign']['kind'] == 'original' and a['formal']['condition_sha256'] == rec['condition']
             and a['binding']['planning']['identity']['version'] == 'P1.0.0'
             and a['outcome'] == result['outcome'] and a['frame_count'] == rec['frame_count']
             and rec['audit'] == 'verified' and result['executed'] is True
             and result['rule_version'] == a['formal']['rules'] == row_metrics['rules_version'],
             'P1 原始位置、版本、完整性或原判有差异')
    _require(freeze['gates']['rules'] == row_metrics['rules_sha256'] == RULES_SHA
             and row_metrics['continuous'] is True and row_metrics['frame_count'] == b['frame_count']
             and row_metrics['case_id'] == meta['case_id'] == b['condition']['case_id'] == key
             and meta['repeat'] == rep and b['p2_context']['task'] == token
             and [c for c in freeze['cases'] if c['case_id'] == key] == [b['condition']]
             and freeze['site'] == b['snapshot']['bundle_id']
             and all(freeze['versions'][r] == b['binding'][r]['identity'] for r in ('planning','control'))
             and freeze['versions']['planning']['version'] == 'P2.0.0-MVP',
             'P2 实录、评估行或冻结条件不匹配')
    c1 = _c1(root, old,new,readback)
    details['files'] = _files(root,old,new,freeze)
    scene = _scene(old,_scene_view(new,row,freeze,key,details),s1,s2,key)
    details.update(control=c1, scene=scene, p1_manifest_sha256=origin['recording'],
                   p2_manifest_sha256=_sha((new.path/'manifest.json').read_bytes()))
    second = _trace(new,s2,scene['obstacle'],p2=True,until=b['last_ms'])
    frames = rec['key_frames']
    end = min(a['last_ms'],frames['visible'] + b['last_ms']-second['visible_ms'])
    if key == 'M05':
        end = max(end, frames['stopped'])
    first = _trace(old,s1,scene['obstacle'],p2=False,until=end)
    events = row_metrics['events']
    _require(first['visible_ms'] == frames['visible'] and second['visible_ms'] == events['visible']
             and first['dispatch_ms'] == frames['dispatch'] and second['dispatch_ms'] == events['dispatch'],
             '首次可见或派发时刻与原报告不一致')
    if key == 'M05':
        _require(first['stopped_05_ms'] == frames['stopped'] and second['stopped_05_ms'] == events.get('stopped_05'),
                 '低速确认与原记录不符')
    details['events'] = {name:{k:v for k,v in trace.items() if k != 'rows'}
                         for name,trace in [('p1',first),('p2',second)]}
    weather = (a['binding']['weather'] == b['binding'].get('weather')
               and a['weather_source'] == b.get('weather_source') == 'generated'
               and a['loaded_inputs']['scene/s-weather.xml'] == b['loaded_inputs'].get('scene/s-weather.xml')
               and first['weather_gap_ms'] is None and second['weather_gap_ms'] is None)
    details['weather_verified'] = weather
    details['weather_sha256'] = a['loaded_inputs']['scene/s-weather.xml'] if weather else None
    details['window'], details['metrics'] = _common(first,second,key,weather)
    if not weather:
        return '缺证','原生天气文件或逐帧收包不匹配。保留两端观测，不算差值'
    return '同窗观测','仅限外部输入和触发一致的实测子项'


def compare(project_root: Path, rows: list[dict], *, source: Path | None = None) -> dict:
    """接收已审计的逐次行及该次采集目录。只读封存证据，按用例和原始重复号一对一比对。"""
    root = Path(project_root).resolve()
    output = dict(method='first_received_object_v1', pairs=[], limits=LIMITS.copy(),
                  summary=dict(eligible=0, planned=6, coverage='不作六维全量相减'))
    try:
        base, output['separate'] = _inventory(root)
    except ERRORS as exc:
        output.update(status='缺证', reason='P1 封存索引不一致 '+str(exc))
        return output
    output['summary'].update(p1_recordings=584, p1_matched=6+len(output['separate']))
    available = defaultdict(list)
    used = defaultdict(int)
    for row in rows:
        key = row.get('case_id')
        available[key,row.get('repeat')].append(row)
        if row.get('run_id'):
            used[row['run_id']] += 1
    output['unmatched_cases'] = sorted({k for k,_ in available if k and k not in TARGETS})
    dispatched = defaultdict(list)
    reason = ''
    try:
        _require(source is not None, '未指定该次 P2 采集目录')
        source = Path(source).resolve(strict=True)
        _require(source.parent == root/'S/runs' and re.fullmatch('p2-(probe|mvp)-[a-z0-9_]+', source.name),
                 '非本项目独立 P2 采集目录')
        freeze = _read(source/'freeze.json')
        output.update(campaign=source.name, probe=source.name.startswith('p2-probe-'), freeze_digest=_digest(freeze))
        seen = set()
        for line in (source/'dispatch.jsonl').read_text(encoding='utf-8').splitlines():
            d = json.loads(line)
            _require(d['run_id'] not in seen, '派发运行号重复')
            seen.add(d['run_id'])
            dispatched[d['case_id'],d['repeat']].append(d['run_id'])
    except ERRORS as exc:
        reason = str(exc)
    for (key,rep),item in sorted(base.items()):
        p1 = item[0]
        pair = dict(case_id=key, repeat=rep, p1=p1, p2=None, metrics={}, status='缺证')
        output['pairs'].append(pair)
        candidates = available[key,rep]
        if len(candidates) != 1:
            pair.update(status='缺证' if candidates else '未执行', reason='P2 重复行' if candidates else '无对应 P2 记录')
            continue
        row = candidates[0]
        f = row.get('functional') or {}
        pair['p2'] = dict(run_id=row.get('run_id'), verdict=f.get('verdict'), triggered=f.get('triggered'),
                          reason=f.get('reason'), complete=row.get('complete'))
        if p1['platform'] != '通过' or p1['triggered'] is not True:
            pair['reason'] = 'P1 平台或触发缺证，禁止用诊断、专项或补测替代'
        elif reason:
            pair['reason'] = reason
        elif row.get('complete') is not True or used[row.get('run_id')] != 1:
            pair['reason'] = 'P2 录制不完整或运行号重复'
        elif any(i.get('kind') == '缺证' for i in f.get('issues',[])):
            pair['reason'] = 'P2 有待复核的实录证据缺口'
        elif f.get('triggered') is not True or f.get('verdict') not in ('通过','失败'):
            pair.update(status='未触发' if f.get('verdict') == '未触发' else '缺证', reason='P2 触发或功能证据不足')
        else:
            try:
                pair['status'],pair['reason'] = _pair(root,source,item,row,freeze,dispatched,pair)
            except ERRORS as exc:
                pair['reason'] = '证据缺失或不一致 '+str(exc)
    counts = output['summary']
    counts['eligible'] = sum(p['status']=='同窗观测' for p in output['pairs'])
    counts['withheld'] = len(output['pairs'])-counts['eligible']
    output['status'] = '有限的同窗观测' if counts['eligible'] else '无可发布差值'
    return output
