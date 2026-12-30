"""Read-only Q28-R1 paired physical observations, separate from either verdict.

The inventory and physical checks extend the G3 common-window protocol to
original slots. Evidence from diagnostics, later supplements and other builds
is deliberately not substituted for a missing observation.
"""
import argparse
import base64
from collections import Counter,defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace

from .assessment import after_collection,encode,preserve
from .catalog import Catalog,ERRORS,digest as _digest,require as _require,secure,read as _read,hash_file
from .ledger import collect
from .receipt_audit import _kinematics,C1_DIGEST
from .metrics import RULES_SHA,STEP,_accepted,_rules
from .scenarios import PROJECT,S,SPEC,vehicle

VERIFY_SHA = '9c2f11cae5b7cd0b8eb1eb3e105b65717ff5ebc0b3836c2828cdba7f8229508a'
PLAN_SHA = 'e23d6c2729bae8bfe228de1d393101b091bfa673f31dbfd0e456b3caaefa7a01'

LIMITS=[
    '原始条件和重复一一对应。补充、诊断、不同脚本和工程实录不得代替缺少的重复。',
    '仅对外部输入可比、实收事件成立的共同窗口求差。差值不改变两侧原判，也不归因为单一算法。',
    '停车较早可能增大净距。离散帧净距和碰撞次数不能代替连续扫掠安全核验。',
    '启动时刻、路线选择、授权协议或任务终态不同，禁止直接相减全程到达、任务及恢复时长。',
    '历史并行负载 10.12 仍缺证，保留 93/94。进程、服务、内存、CPU 和超时口径不同，不求差。',
]


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _bytes(path, sha):
    raw = path.read_bytes()
    _require(_sha(raw) == sha, '摘要不符 ' + path.name)
    return raw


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
    by_cid={_digest(c):c for c in plan['conditions']}
    base,extra={},[]
    for token,rec in records.items():
        slot=rec['slot']
        item=attempts[token]
        origin=proof['records'][token]
        result=item['result']
        cid=rec['condition']
        _require(slot==item['slot']==origin['position'] and result['run_id']==token
                 and _digest(result)==rec['result_digest'] and cid==result['condition'],
                 'P1 运行号与封存结果不符 '+str(slot))
        summary=dict(slot=slot,run_id=token,cid=cid,repeat=rec['rep'],source=origin['source'],
                     kind=rec['kind'],category=entries[cid].get('category'),clause=entries[cid]['clause'],
                     platform=result.get('platform'),triggered=result.get('triggered'),
                     algorithm=result.get('algorithm'),reason=result.get('reason'),
                     failed_metrics=rec['failed_metrics'],result_digest=rec['result_digest'])
        if rec['kind']!='original':
            extra.append(summary)
            continue
        _require(type(slot) is int and 1<=slot<=len(plan['slots']) and slot not in base,
                 '原始位置无效或重复 '+str(slot))
        position=plan['slots'][slot-1]
        _require((slot,cid,rec['rep'])==(position['slot'],position['cid'],position['rep']) and
                 entries[cid]['id']==position['id'],'P1 原始条件错配')
        _require(_digest(entries[cid])==cid and rec['seed']==position['seed'] and
                 rec['sensor_seed']==by_cid[cid]['sensor_seed'] and
                 set(result['metrics'])==set(data['rules']['metrics']),
                 'P1 条件、种子或指标集合不符')
        summary.update(category=by_cid[cid]['category'],plan=data['source'],
                       mode=rec['mode'],raw_metrics=result['metrics'],verdicts=result.get('verdicts',{}))
        base[slot]=(summary,rec,result,origin)
    return base,sorted(extra,key=lambda r:r['slot'])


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
    a, b = old.manifest['binding']['control'], new.manifest['binding']['control']['identity']
    _require(_digest(b)==C1_DIGEST,'C1.0.0 核心身份不匹配')
    CORE_SHA,YAML_SHA,T100_SHA=(b[k] for k in ('tracker_core_sha256','control_yaml_sha256','vehicle_yaml_sha256'))
    raw = readback['parameters']
    params = {'c1_control/'+k: v for k, v in b['effective_parameters'].items()}
    params['c1_control/use_sim_time'] = True
    _require(b['version'] == 'C1.0.0' and b['frozen'] is True and b['registration'] == 'C1_Control'
             and all(b[k] == v for k, v in a['identity'].items()) and not a['overrides']
             and params == a['values']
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
        _require(inputs[name] == digest, '原生组件指纹不一致 '+key)
        checked[name] = digest
    for name, digest in checked.items():
        _bytes(p1root/name,digest)
        _bytes(root/name,digest)
    return dict(p1_scene_sha256=a['snapshot']['scene_digest'], p2_loaded_inputs=b['loaded_inputs'],
                common_sha256=checked, envpb_frozen=service+'envpb/libenvpb.so' in inputs)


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


def _scene(old,new,s1,s2):
    a,b=old.manifest,new.manifest
    x,y=a['snapshot'],b['snapshot']
    u,v=s1['native_reset'],s2['native_reset']
    c=b['condition']
    _require(c['source']=='S-Q28-R1' and not c.get('supplement'),'脚本或基线计划不完全相同')
    _require(all(x[k]==y[k] for k in ('bundle_id','source_id','supplement_sha256','map_generator_sha256',
                'connection_audit_sha256','projection','ego_geometry','simulation_release','step_ms',
                'traffic_random_seed','scene_objects','traffic_events','waypoints','start_speed'))
             and x['traffic_random_seed']==c['seed'] and x['step_ms']==STEP and
             all(u[k]==v[k] for k in ('vehicle_measurements','measured_geometry','start_wgs84','start_yaw','goal_wgs84'))
             and all(u['measured_geometry'][k]==x['ego_geometry'][k] for k in ('boundingBoxCenter','dimensions'))
             and u['measured_geometry']['axle']['wheelbase']==SPEC['dimensions']['wheelbase_m']
             and a['binding']['ego']==b['binding']['ego']=='Ego_001' and x['start_speed']==0,
             '场地、初态、任务或 T100 实测几何不同')
    _require(a['formal']['roads']==c['layout']['roads'] and
             a['formal']['lateral_m']==c['layout']['lateral'] and
             a['formal']['observation_ms']==c['timeout_ms'],'参考道路或时限不同')
    _require(all(math.dist(x[n],y[n])<=.001 for n in ('start_pose','goal_pose')) and
             all(math.dist(s1[n],v[n])<=.001 for n in ('start','goal')),'实收起终点不同')
    for run in (old,new):
        folder=run.path.parents[1]/'sites'/x['bundle_id']
        for name,field in [('roads.xodr','xodr_sha256'),('effective.json','map_sha256'),
                          ('audit.json','connection_audit_sha256'),('simulation.json','supplement_sha256')]:
            _bytes(folder/name,x[field])
        _require(run.manifest['loaded_inputs']['hadmap/'+x['map_name']]==x['xodr_sha256'],'实收道路摘要不符')
    traffic=[[value for k,value in m['loaded_inputs'].items() if k.endswith('_traffic.xml')] for m in (a,b)]
    sensor=a['binding']['observation']
    _require(len(traffic[0])==1 and traffic[0]==traffic[1] and sensor==c['sensor']==b['binding']['observation']
             and sensor['mode']=='ideal' and sensor['hz']==20 and sensor['delay_ms']==0,'交通脚本或感知配置不同')
    _require(a['binding']['weather']==b['binding']['weather'] and
             a['weather_source']==b['weather_source']=='generated' and
             a['loaded_inputs']['scene/s-weather.xml']==b['loaded_inputs']['scene/s-weather.xml'],
             '原始天气脚本或实收有差异')
    barriers=x['barriers']
    _require(barriers==a['binding']['barriers'] and barriers==c['objects'],'实体投放脚本不同')
    return dict(bundle=x['bundle_id'],xodr=x['xodr_sha256'],traffic=traffic[0][0],
                weather=a['loaded_inputs']['scene/s-weather.xml'],observation=_digest(sensor),
                start=v['start'],goal=v['goal'],barriers=_digest(barriers))


def _seen(f,p2,sensor):
    obs=f['observation']
    t=f['sim_ms']
    _require(obs['mode']==sensor['mode'] and obs['seed']==sensor['seed'] and obs['override'] is None
             and obs['sample_ms']==obs['delivered_ms']==t and obs['source']=='S'
             and obs['state']==('observed' if obs['objects'] else 'empty'),f'{t} ms 感知交付不完整')
    if not obs['objects']:return ()
    if p2:
        inputs=f['p2']['input']['observations']
        h=inputs['header']
        _require(inputs['complete'] is True and h['source']=='perception'
                 and h['stamp_ms']==t<h['expires_ms'] and h['context']==f['p2']['context']
                 and h['instance']==f['p2']['context']['task'],'P2 感知时刻或场景不符')
    else:
        inputs=f['perception_rx']
        _require(inputs['sdk_ms']==t and inputs['frame']=='map','P1 同帧感知接收缺证')
    by_id={str(x['id']):x for x in inputs['objects']}
    _require(len(by_id)==len(inputs['objects'])==len(obs['objects']) and
             set(by_id)=={str(x['id']) for x in obs['objects']},'同帧实收目标集合与发出不符')
    for x in obs['objects']:
        obj=by_id[str(x['id'])]
        point=obj['pose'] if p2 else obj
        _require(all(math.isclose(point[k],x[k],abs_tol=1e-5) for k in ('x','y')),
                 f'{t} ms 感知实收坐标不符')
    return tuple(sorted(by_id))


def _trace(run,sdk,commands,*,p2):
    from adapter import editable_world
    from adapter.adapter_core import convex_polygons_distance
    fields={'world','observation','weather','native','control','decision','self_rx'}
    rows=[]
    previous=None
    visible=objects=low=stopped=None
    started=False
    dispatch=sdk['task_start_ms']
    sensor=run.manifest['binding']['observation']
    for i,f in enumerate(run.frames(fields)):
        t=i*STEP
        _require(f['sim_ms']==t==f['sdk_ms'] and (t<dispatch or f['task_start_ms']==dispatch),
                 '帧不连续或派发时刻不符')
        if i==0:
            _require(f['speed']==0. and
                     math.dist((f['x'],f['y'],f['yaw']),run.manifest['snapshot']['start_pose'])<=.001,
                     '车型或初态不符')
        _require(_weather_ok(f),f'{t} ms 天气载荷有缺口')
        if p2:
            p=f['p2']
            _require(p['context']==run.manifest['p2_context'] and
                     p['control']['diagnostics']['controller']==run.manifest['binding']['control']['identity'],
                     f'{t} ms P2 身份不符')
        obs=f['objects']
        _require(len(obs)==len(commands) and {x['native_id'] for x in obs}==set(commands),
                 f'{t} ms 实体总数或标识不同')
        for o in obs:
            cmd=commands[o['native_id']]
            _require(o['kind']=='static' and o['source']=='S' and o['speed']==0 and
                     o['created_ms']==0 and o['id']==editable_world.object_id(cmd) and
                     all(o[k]==cmd[k] for k in ('x','y','yaw','length','width','height')),
                     f'{t} ms 实际实体或状态不同')
        ctl=f['control']
        angle=f['steer_deg'] if p2 else f['outputs']['steer_deg']
        _require(all(type(v) in (int,float) and math.isfinite(v) for v in
                 (f['speed'],f['acceleration'],f['yaw_rate'],f['clearance'],angle,
                  ctl['steer'],ctl['throttle'],ctl['brake'])) and type(f['collision']) is bool and
                 math.isclose(angle,ctl['steer']*SPEC['equivalent_front_steer_limit_deg'],abs_tol=1e-7),
                 f'{t} ms 原始运动或控制证据缺失')
        if previous is not None:
            expected=_kinematics(previous,ctl)
            _require(all(abs(f[k]-expected[k])<=1e-8 for k in
                         ('x','y','yaw','speed','acceleration','yaw_rate')),f'{t} ms 运动学复算不符')
        previous=f
        body=editable_world.ego_box(SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw']),SPEC['envelope_m'])
        gap=min(convex_polygons_distance(body,editable_world.box(o)) for o in obs)
        _require(math.isclose(gap,f['clearance'],abs_tol=1e-6),f'{t} ms 车身净距复算不符')
        if abs(f['speed'])>.05:
            started=True
            low=None
        elif started:
            if low is None:low=t
            if t-low>=1000 and stopped is None:stopped=t
        if visible is None:
            seen=_seen(f,p2,sensor)
            if seen:
                _require(started and t>=dispatch,'首次感知时尚未行驶')
                visible=t
                objects=seen
        if visible is not None:
            _require(ctl['accepted'] is True and (not p2 or _accepted(p,t)),f'{t} ms 控制失效')
            rows.append(dict(ms=t,speed=f['speed'],acceleration=f['acceleration'],yaw_rate=f['yaw_rate'],
                            steer=angle,clearance=gap,collision=f['collision']))
    _require(rows and rows[-1]['ms']==run.manifest['last_ms'],'缺首次实收或实录不完整')
    return dict(rows=rows,objects=objects,dispatch_ms=dispatch,visible_ms=visible,stopped_05_ms=stopped)


def _common(a,b):
    _require(a['objects']==b['objects'] and a['objects'],'首次感知的实体集合不同')
    n=min(len(a['rows']),len(b['rows']))
    _require(n>=2 and all(r['ms']==x['visible_ms']+STEP*i
             for x in (a,b) for i,r in enumerate(x['rows'][:n])),'共同窗口不足或不连续')
    x,y=(_measure(z['rows'][:n]) for z in (a,b))
    rules=_rules()['metrics']
    return dict(samples=n,duration_ms=(n-1)*STEP,anchor='first_received_objects',objects=a['objects'],
                p1_start_ms=a['visible_ms'],p2_start_ms=b['visible_ms']),{
                k:_difference(x[k],y[k],rules[k],True,k) for k in x}


def inspect(cat,row,base):
    n=row['slot']
    prior=base.get(n) if not row['supplement'] else None
    item=dict(slot=n,repeat=row['repeat'],cid=row['cid'],supplement=row['supplement'],
              p1=prior[0] if prior else None,p2=row,status='缺证',reason='',metrics={})
    if not prior:
        item['reason']='独立补充专项' if row['supplement'] else 'P1 没有本位置的封存原始实录'
        return item
    oldrow,rec,result,origin=prior
    if oldrow['cid']!=row['cid'] or oldrow['repeat']!=row['repeat']:
        item['reason']='P1/P2 条件或重复身份不一致'
        return item
    if oldrow['platform']!='通过':
        item['reason']='P1 平台证据不足'
        return item
    if oldrow['triggered'] is not True:
        item.update(status='仅列原判',reason='P1 未触发规定事件')
        return item
    if rec['mode']!='固定世界':
        item.update(status='仅列原判',reason='按条件触发，须逐次核对两侧事件与授权序列')
        return item
    if not row['complete'] or row['verdict'] in ('未触发','缺证','未执行','不支持') or not row['safety']['known']:
        item['reason']='P2 无完整可配对实录或触发、安全证据不足'
        return item
    if any(x['kind'] in ('未触发','缺证','不支持') for x in row.get('findings',())):
        item['reason']='P2 存在未触发、缺证或不支持的义务'
        return item
    evidence={}
    item['evidence']=evidence
    try:
        token=oldrow['run_id']
        p1=S/'runs'/origin['source']/'S/runs/tad-sim/runs'/token
        _require(re.fullmatch('[0-9a-f]{32}',token) and re.fullmatch(r'[A-Za-z0-9_./-]+',origin['source'])
                 and p1.resolve(strict=True).is_relative_to((S/'runs').resolve()),'原始路径无效')
        _bytes(p1/'manifest.json',origin['recording'])
        readback=json.loads(_bytes(p1/'module-readback.json',origin['readback']))
        old,s1=_archive(p1)
        current=cat.get(row['run_id'])
        new,s2=_archive(current.path)
        a,b=old.manifest,new.manifest
        case=b['condition']
        meta=b['snapshot']['p2_product']
        _require(a['campaign']['slot']==n and a['campaign']['rep']==row['repeat'] and
                 a['campaign']['kind']=='original' and a['formal']['condition_sha256']==row['cid']
                 and a['binding']['planning']['identity']['version']=='P1.0.0'
                 and a['outcome']==result['outcome'] and a['frame_count']==rec['frame_count']
                 and rec['audit']=='verified' and result['executed'] is True and
                 result['rule_version']==a['formal']['rules']==_rules()['version'],
                 'P1 原始位置、版本、完整性或原判有差异')
        _require(cat.cases[n]==case and case['plan_sha256']==oldrow['plan'] and meta['slot']==n and meta['repeat']==row['repeat']
                 and case['cid']==meta['condition_hash']==row['cid'] and
                 b['frame_count']==row['frames'] and meta['acceptance'] is True and
                 all(cat.freeze['versions'][r]==b['binding'][r]['identity'] for r in ('planning','control'))
                 and b['p2_context']['task']==row['run_id'],'P2 冻结、评估与运行不一致')
        evidence.update(p1_manifest=origin['recording'],p2_manifest=hash_file(current.path/'manifest.json'),
                        control=_c1(PROJECT,old,new,readback))
        evidence['inputs']=_files(PROJECT,old,new,cat.freeze)
        evidence['scene']=_scene(old,new,s1,s2)
        events=case['objects']
        if (case['category'] not in ('S01','S02','S03') or not events
                or case['program'].get('events') or case['program'].get('formal_obstacle') or
                any(x['at_ms']!=0 or x['command']['op']!='add' for x in events)):
            item.update(status='仅列原判',reason='非共同静态窗口，须独立复核事件序列或授权语义')
            return item
        commands={e['command']['id']:e['command'] for e in events}
        _require(len(commands)==len(events),'原始实体编号重复')
        first=_trace(old,s1,commands,p2=False)
        second=_trace(new,s2,commands,p2=True)
        original=rec['key_frames']
        _require(first['dispatch_ms']==original['dispatch'] and first['visible_ms']==original['visible'],
                 '首次感知或派发时刻与历史证据不一致')
        window,metrics=_common(first,second)
        item.update(status='同窗观测',reason='仅限实测物理子项，不改原判',window=window,metrics=metrics)
    except ERRORS+(ArithmeticError,ImportError) as e:
        item['reason']='同条件核验不足 '+str(e)
    return item


def compare(paths):
    ledger=collect(paths)
    prior,extra=_inventory(PROJECT)
    by_campaign=defaultdict(list)
    for row in ledger['rows']:
        if row['scheduled']:by_campaign[row['campaign']].append(row)
    pairs=[]
    for path in paths:
        cat=Catalog(path)
        campaign=next(c for c in ledger['batches'] if c['campaign']==cat.state.name)
        with after_collection(cat.state):
            _require(cat.header_hash==campaign['freeze_sha256'] and
                     hash_file(secure(cat.state/'assessment.json',cat.state))==campaign['assessment_sha256'],
                     '复核期间批次或报告变化')
            for row in by_campaign[cat.state.name]:
                if not campaign['host_ok']:
                    pairs.append(dict(slot=row['slot'],repeat=row['repeat'],p2=row,
                                     status='缺证',reason='P2 无独占主机证据',metrics={}))
                else:pairs.append(inspect(cat,row,prior))
    totals=Counter(p['status'] for p in pairs)
    measured=Counter()
    for p in pairs:
        for v in p['metrics'].values():
            if v['delta'] is not None:measured[v['dimension']]+=1
    dims=sorted({r['dimension'] for r in _rules()['metrics'].values()})
    return dict(schema=1,cohort=ledger['cohort'],batches=ledger['batches'],layers=ledger['layers'],
                status='有限的同窗观测' if measured else '无可发布差值',
                observations={k:measured[k] for k in dims},
                positions=len(pairs),counts=dict(totals),pairs=pairs,limits=LIMITS,
                historical=dict(original=len(prior),other=len(extra),verification_sha256=VERIFY_SHA,
                                plan_gzip_sha256=PLAN_SHA,unpaired_extra=extra))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('batches',type=Path,nargs='+')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    _require(not args.output.resolve().is_relative_to((S/'runs').resolve()),'目标不可写入原始录制')
    data=compare(args.batches)
    preserve(args.output,encode(data))
    print(data['counts'],data['observations'])


if __name__=='__main__':
    main()
