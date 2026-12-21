"""用运行原始时刻复算六维指标。缺值保留原因，不填零。"""
import math
from statistics import mean
from collections import defaultdict

from campaign_gate import DIMENSIONS
from comparison import episodes


def metrics(frames, step=50, shape=None):
    rows = list(frames)
    result = {}
    good = [f for f in rows if f]
    gap = len(rows)!=len(good) or any(b['sim_ms']-a['sim_ms']!=step for a,b in zip(good,good[1:]))
    times = [f['sim_ms'] for f in good]
    last = times[-1] if times else None
    def put(key, dim, unit, method, value=None, ms=None, n=None, **extra):
        item = dict(dimension=DIMENSIONS[dim],unit=unit,method=method,value=value,ms=ms,
                    samples=len(good) if n is None else n,**extra)
        if gap or value is None:
            item.update(value=None,reason='帧不连续，无法核实全段' if gap else '缺有效样本或适用依据')
        result[key]=item

    def series(key,dim,unit,method,values,reduce=max):
        samples = [(v,t) for v,t in zip(values,times) if type(v) in (int,float) and math.isfinite(v)]
        if not samples or (len(samples)!=len(good) and not (
                key=='cpu_pct' and len(samples)==len(good)-1 and samples[0][1]!=times[0])):
            put(key,dim,unit,method,n=len(samples))
            return
        v,t=reduce(samples,key=lambda p:p[0])
        put(key,dim,unit,method,v,t,len(samples))

    data=episodes(rows,shape)
    near=data['nearest'] or {}
    complete=all(f.get('clearance') is not None or f.get('objects')==[] for f in good)
    put('clearance',0,'m','整车至真值对象最小净距',near.get('m') if complete else None,
        near.get('ms'),object=near.get('object'))
    for key,dim in [('collision',0),('boundary',0),('unauthorized',0),('wrong_restart',0),
                    ('invalid_stop',2),('wrong_decision',2)]:
        values=[f.get(key) for f in good]
        edges=[t for i,t in enumerate(times) if values[i] and (not i or not values[i-1])]
        put(key,dim,'次','实测状态上升沿，锁存信号只计首次',
            len(edges) if values and all(type(v) is bool for v in values) else None,
            edges[0] if edges else last,frames=edges)
    final=good[-1] if good else {}
    for key,dim,unit,field in [('completion',1,'%','arrived'),('arrival_error',1,'m','arrival_error_m'),
                              ('recovery',1,'%','recovery_pct'),('response',2,'ms','response_ms')]:
        value=final.get(field)
        if field=='arrived':
            value=int(value)*100 if type(value) is bool else None
        put(key,dim,unit,'末帧任务记录·'+field,value,last)
    segments=data['segments']
    switches=[x['ms'] for s in segments for x in s['switches']]
    confirmed=bool(segments) and all(s['region']!='LD' for s in segments) and any(
        (f.get('avoidance') or {}).get('effective_side') for f in good)
    put('switches',2,'次','同一连续绕障区生效左右换侧，不计试算和回正',
        len(switches) if confirmed else None,switches[0] if switches else last,frames=switches)
    put('detour',3,'m','已闭合绕障区实驶弧长减同区间参考弧长',
        sum(s['extra_m'] for s in segments) if segments and all(s['extra_m'] is not None
            for s in segments) else None,segments[-1]['end'] if segments else None)
    start=next((f['task_start_ms']-f.get('sdk_ms',f['sim_ms'])+f['sim_ms']
                for f in good if f.get('task_start_ms') is not None),None)
    duration=(last-start)/1000 if start in times else None
    put('duration',3,'s','派发至末帧的仿真时长',duration,last,start_ms=start)
    active=good[times.index(start):] if start in times else []
    distance=sum(math.hypot(a['x']-b['x'],a['y']-b['y']) for a,b in zip(active,active[1:]))
    put('mean_speed',3,'m/s','后轴实驶弧长除以派发后时长',distance/duration if duration else None,last)
    put('wait',3,'s','相邻帧区间按起点业务等待标志累计',sum(f['waiting'] for f in active[:-1])*step/1000
        if active and all(type(f.get('waiting')) is bool for f in active) else None,last)
    def lat(f):
        if f.get('speed') is not None and f.get('yaw_rate') is not None:
            return abs(f['speed']*f['yaw_rate'])
    series('lat_acc',4,'m/s²','车速乘横摆角速度取绝对峰值',map(lat,good))
    series('accel',4,'m/s²','实测纵向加速度绝对峰值',
           [abs(f['acceleration']) if f.get('acceleration') is not None else None for f in good])
    for key,unit,field,scale in [('jerk','m/s³','acceleration',1000/step),
                                 ('steer_jitter','°','steer_deg',1),('curvature_change','1/m','curvature',1)]:
        values=[f.get(field,(f.get('outputs') or {}).get(field)) for f in good]
        if field=='curvature':
            values=[f['yaw_rate']/f['speed'] if lat(f) is not None and abs(f['speed'])>.01 else None
                    for f in good]
        diffs=[(abs(b-a)*scale,t) for a,b,t in zip(values,values[1:],times[1:]) if a is not None and b is not None]
        peak,t=max(diffs,default=(None,None))
        put(key,4,unit,'相邻有效帧绝对差峰值'+('除以时间间隔' if scale!=1 else ''),
            peak if field=='curvature' or len(diffs)==len(good)-1 else None,t,len(diffs))
    for key,unit in [('cpu_pct','%'),('rss_mib','MiB')]:
        series(key,5,unit,'规划 SDK 进程峰值，CPU 按单核墙钟区间，内存按常驻集',
               [f.get('resources',{}).get(key) for f in good])
    names={'planning','control'} | {k for f in good for k in f.get('cycles',{})}
    for name in sorted(names):
        cycles=[(f['cycles'][name],f['sim_ms']) for f in good if name in f.get('cycles',{})]
        elapsed=sorted((c['ms'],t) for c,t in cycles if c.get('ms') is not None)
        expected=len(good)-int(name=='control' and final.get('control_not_scheduled') is True)
        valid=cycles and len(cycles)==len(elapsed)==expected
        for label,p in [('p95',.95),('p99',.99),('max',1)]:
            value,t=elapsed[math.ceil(p*len(elapsed))-1] if valid else (None,None)
            put(name+'.'+label,5,'ms','协调器模块单步耗时，升序取 ceil(p×N) 位',
                value,t,len(elapsed))
        put(name+'.mean',5,'ms','协调器模块单步耗时算术平均',
            mean(x for x,_ in elapsed) if valid else None,last,len(elapsed))
        failures=[t for c,t in cycles if c.get('timeout') is True]
        known=cycles and len(cycles)==expected and all(type(c.get('timeout')) is bool for c,t in cycles)
        put(name+'.timeout',5,'%','明确超时周期数除以全部周期数，含无输出周期',
            100*len(failures)/len(cycles) if known else None,failures[0] if failures else last,len(cycles))
    return result


def attach_cycles(frames,samples,manifest):
    """末步可能只调度规划。结束反馈与执行耗时分列，不能用反馈的 0 覆盖最后一个周期。"""
    by_time=defaultdict(dict)
    last=frames[-1]
    names={role:(manifest[key]['id'],'Ego_001-'+manifest[key]['id'])
           for role,key in [('planning','version'),('control','control')]}
    for sample in samples:
        packet=(sample['value'] or {}).get('packet',{})
        rows=packet.get('moduleStatus') or []
        t=sample['sim_ms']
        stop=(t==last['sdk_ms'] and packet.get('ec')==900
              and packet.get('stepMessage',{}).get('timestamp')==t
              and any(r.get('name') in names['planning'] and r.get('ec')==1 for r in rows))
        if stop and not any(r.get('name') in names['control'] for r in rows):
            last['control_not_scheduled']=True
        for item in rows:
            if item.get('feedback'):
                continue
            for role,aliases in names.items():
                if item.get('name') not in aliases:
                    continue
                ms=item.get('elapsedTime')
                valid=item.get('ec')==0 or (role=='planning' and stop and item.get('ec')==1)
                if role in by_time[t] or not valid or type(ms) not in (float,int) or not math.isfinite(ms) or ms<0:
                    by_time[t][role]={}
                else:
                    by_time[t][role]=dict(ms=ms)
    for f in frames:
        f['cycles']=by_time[f['sdk_ms']]


def from_run(run):
    frames=list(run.frames({'motion','world','decision','navigation'}))
    if frames:
        attach_cycles(frames,run.channel('diagnostics',0,frames[-1]['sdk_ms'])['samples'],run.manifest)
    geo=run.manifest['snapshot'].get('ego_geometry')
    shape=None
    if geo:
        b,c=geo['dimensions'],geo['boundingBoxCenter']
        shape=dict(front=b['length']/2+c['x'],rear=b['length']/2-c['x'],
                   left=b['width']/2+c['y'],right=b['width']/2-c['y'])
    return metrics(frames,run.manifest['step_ms'],shape)
