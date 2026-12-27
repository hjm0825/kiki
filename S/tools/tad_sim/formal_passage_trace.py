"""固定门洞及等宽通道的证据链。供离线核验，不接管任务或写台账。"""
from collections import Counter
from math import dist

import yaml

from adapter.editable_world import object_id
from first_trace import T100
from formal import digest,require
from formal_entry_width import progress
from formal_passage import Passage,supported
from formal_review import _frame
from formal_scene_readback import identity,inspect
from start_area import verify_reset


def confirm(objects,published,at,t):
    ids = [o.obstacle_id for o in objects]
    require(0<=at<=t and published.get(at)==ids and len(set(ids))==len(ids),'转发对象、代次或源时刻')
    require(all(sum(len(a.points) for a in o.predicted_trajectories)==101 for o in objects),'转发预测点')
    return ids


def finish(outcome,frame,marks,window):
    require(outcome['arrived']==frame['arrived'] and bool(outcome['collision'])==('collision' in marks),
            '结束状态冲突')
    status = outcome['status']
    if status=='timeout':
        require(frame['sim_ms']-marks['dispatch']==window and not frame['arrived'] and not frame['failed'],
                '观察期未满或结束冲突')
    elif status=='failed':
        require(frame['failed'] and (frame.get('algorithm_failure') or frame['collision']
                or frame['failed'].startswith('停稳位置或朝向超差')),'失败证据不全')
    else:
        require(status=='arrived' and frame['arrived'],'非预期终止')


def recorded(catalog,token,row):
    """只读关闭台账，不接收外部指定的正式 manifest 或跳过凭证的参数。"""
    from formal_archive import Catalog
    from formal_archive_inputs import restore
    from formal_writer import completion
    require(isinstance(catalog,Catalog) and supported(row),'仅限正式归档和 Q21.1 至 Q21.5')
    run = catalog.recorded_run(token)
    m = run.manifest
    entry,result = catalog.entries[token],catalog.results[token]
    require(entry['campaign']==m['campaign'] and entry['campaign']['cid']==digest(row)
            and entry['result']==digest(result) and m['mode']=='formal' and m['record'] is True
            and m['binding']['revision']==entry['campaign']['revision'] and
            not {'q18','pilot'} & m.keys() and not m.get('baseline_id'),'归档执行身份')
    require(result['platform']=='通过' and not result.get('gaps') and
            completion(run)==result.get('completion'),'平台状态或双流凭证')
    site,scene = restore(run.path.parent.parent,m['snapshot'],m['binding'])
    info = identity(m,row,site=site,scene=scene)
    require(set(info)=={'condition_id','condition_sha256','source','origin_m','lateral_m','roads',
                         'independent_authorization','observation_ms','scope','plan','admission','rules',
                         'scene_binding'},'归档包含未核验条件')
    return _measure(run,row,info)


def trace(run,row):
    require(run.manifest['mode']=='pilot' and supported(row),'正式运行须按台账回读')
    return _measure(run,row,identity(run.manifest,row))


def _measure(run,row,info):
    from pilot_readback import CHANNELS,OBJECTS,GP,LP,WIDTH,RULE,wire,decode
    from first_wire import limit
    from probes.formal_safety import scan
    from probes.formal_s03_road_check import curve_points,reason
    from probes.formal_narrow_check import TOPICS,markers,observed
    config = inspect(run,info)
    m = run.manifest
    snap = m['snapshot']
    walls = {object_id(e['command']):e['command'] for e in snap['barriers']}
    require(len(walls)==len(snap['barriers'])==2,'必须为左右连续双墙')
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    passage = Passage(row,snap['barriers'],shape)
    counts = {k:Counter() for k in ('gate','gp','lp','widths','rules','distance_m')}
    published,commands,marks,signals,seen = {},{},{},{},{str(k):{} for k in walls}
    channels = (CHANNELS-{'plan'})|{'wire:'+k for k in TOPICS}
    samples = []
    last = {}

    def record(f):
        t = f['sim_ms']
        obs = f['observation']
        ids = obs['capture']['ids']
        require(obs['sample_ms']==obs['delivered_ms']==obs['capture']['ms']==t and not obs['override'] and
                obs['mode']=='ideal' and len(ids)==len(set(ids)) and set(ids)<=walls.keys(),'观测时钟或目标')
        published[t] = [str(k) for k in ids]
        if t%1000==0 or t==m['last_ms'] or published[t]!=published.get(t-50) or (
                passage.blind and passage.blind[-1]==t):
            samples.append(observed(f))
        for key in published[t]:
            seen[key].setdefault('visible',t)
            marks.setdefault('visible',t)
        for r in f['wire'].pop(OBJECTS,[]):
            msg = decode(r)
            at = round(msg.header.timestamp*1000)-r['clock_origin_ms']
            for key in confirm(msg.obstacles,published,at,t):
                seen[key].setdefault('forwarded',t)
        for topic in (GP,LP,WIDTH,RULE):
            for r in f['wire'].pop(topic,[]):
                require(r['source']=='S.monitor' and 0<=r['observed_sdk_ms']<=t,'道路上下文来源')
                msg = decode(r)
                if topic==GP:
                    for curve in msg.curves:
                        curve_points(curve)
                        counts['gp'][limit(curve.limit)] += 1
                elif topic==LP:
                    if msg.has_curve:
                        curve_points(msg.curve)
                    counts['lp'][limit(msg.nav_limit)] += 1
                elif topic==WIDTH:
                    counts['widths'][reason(msg,'width')] += 1
                else:
                    counts['rules'][reason(msg,'map')] += 1
        for topic in TOPICS:
            for r in f['wire'].pop(topic,[]):
                item = markers(topic,r,t)
                if item:
                    k,v = item
                    signals.setdefault(k,v)
                    if v.get('ready'):
                        signals.setdefault(k+'_ready',v)
        wire(f,counts,commands,marks)

    def stream():
        for i,f in enumerate(run.frames(channels)):
            t = i*50
            require('formal_obstacle' not in f['world'],'固定墙体出现触发器')
            _frame(f,t,run.run_id,config['epoch'],m['binding']['weather'],walls)
            if not i:
                verify_reset([f['x'],f['y'],f['yaw']],snap['goal_pose'],snap)
                require(f['speed']==0,'非静止起步')
            passage.observe(f)
            record(f)
            if f['task_start_ms']==t:
                marks['dispatch'] = t
            if abs(f['speed'])>.05:
                marks.setdefault('started',t)
            tracker = f['outputs'].get('tracker') or {}
            if ('started' in marks and f['control']['accepted'] and
                    tracker.get('sequence')==f['control']['sequence'] and tracker.get('reason')=='planner_stop'):
                marks.setdefault('planner_stop',t)
            for tag in ('collision','arrived'):
                if f[tag]:
                    marks.setdefault(tag,t)
            last.update({k:f.get(k) for k in ('sim_ms','arrived','failed','collision','algorithm_failure','x','y')})
            yield f

    sweep = scan(stream(),bounds=(150,250,367,373),shape=shape,barriers=snap['barriers'],
                 token=run.run_id,epoch=config['epoch'])
    expected = {('pilot_straight',1.5,6.,0,0,0,3)}
    require(set(counts['gp'])==set(counts['lp'])==expected and counts['widths'] and counts['rules'],
            '单车道 GP/LP 或上下文消息缺失')
    require(sweep['frames']==m['frame_count']==sum(counts['gate'].values()) and
            marks.get('dispatch')==config['dispatch_ms'] and last['sim_ms']==m['last_ms'],'控制回执或派发时序')
    finish(run.outcome,last,marks,info['observation_ms'])
    points = dict(signals)
    if 'visible' in marks:
        points['visible'] = dict(ms=marks['visible'])
    measured = passage.result(sweep,points)
    return dict(readback=config,marks=marks,objects=seen,signals=signals,gate=counts['gate'],
                width_context=counts['widths'],map_context=counts['rules'],sweep=sweep,passage=measured,
                motion=progress(measured),samples=samples,arrived=last['arrived'],
                goal_error_m=dist((last['x'],last['y']),snap['goal_pose'][:2]))
