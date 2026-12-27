"""Q22.1 直道实测量，按相同帧对齐，不以目标速度推断实速或跟车状态。"""
from collections import Counter
import math
from statistics import fmean,pstdev

from formal import digest,require
from formal_follow_trace import measured_gap
from formal_recovery_reference import stops


def sample(frame,shape,thresholds):
    actor, = frame['objects']
    t = frame['sim_ms']
    v,u = frame['speed'],actor['speed']
    ratio,low,high = thresholds
    gap = measured_gap(frame,actor,shape)
    bound = min(high,max(low,v*ratio))
    require(t==frame['sdk_ms']==actor['source_ms'] and
            all(math.isfinite(x) for x in (gap,u,v,frame['acceleration'])),'跟车实测时刻或数值')
    valid = frame['plan_valid']
    if valid:
        require(frame['plan_ms'] is not None and 0<=frame['plan_ms']<=t and
                all(x is not None and math.isfinite(x) for x in (frame['plan_speed'],frame['target_speed'])),
                '规划有效帧缺少速度或时间不符')
    return dict(ms=t,ego=v,front=u,closing=v-u,gap=gap,accel=frame['acceleration'],
                gap_minus_threshold=gap-bound,accepted=frame['control']['accepted'],
                plan_ms=frame['plan_ms'],plan_status=frame['plan_status'],
                plan=frame['plan_speed'] if valid else None,target=frame['target_speed'] if valid else None)


def describe(samples,key):
    present = [(s[key],s['ms']) for s in samples if s[key] is not None]
    if not present:
        return dict(n=0)
    values,times = zip(*present)
    return dict(n=len(values),mean=fmean(values),sd=pstdev(values),
                minimum=min(values),min_ms=times[values.index(min(values))],
                maximum=max(values),max_ms=times[values.index(max(values))])


def motion(series,dispatch,started):
    require([s['ms'] for s in series]==list(range(0,90001,50)) and
            dispatch%50==0 and 0<=dispatch<started<=90000 and
            next((s['ms'] for s in series if abs(s['ego'])>.05),None)==started,'跟车实测范围')
    require(len({s['front'] for s in series})==1 and series[0]['front']>0,'仅限匀速前车')
    peak = max((abs(b['accel']-a['accel'])*20,b['ms']) for a,b in zip(series,series[1:]))
    points = {0,dispatch,started,90000,peak[1],peak[1]-50}
    stationary = stops(dict(sim_ms=s['ms'],speed=s['ego']) for s in series)
    intervals = []
    for t in stationary['plan_ms']:
        if t<=started:
            continue
        resumed = next((s['ms'] for s in series[t//50:] if abs(s['ego'])>.05),None)
        intervals.append(dict(begin_ms=t-1000,confirmed_ms=t,resumed_ms=resumed))
        points.update([t-1000,t])
        if resumed is not None:
            points.add(resumed)
    windows = {}
    for name,begin in [('whole',0),('dispatched',dispatch),('moving_onward',started)]:
        selected = series[int(begin/50):]
        stats = {k:describe(selected,k) for k in ('ego','front','closing','gap','accel',
                                                 'gap_minus_threshold','plan','target')}
        for v in stats.values():
            if v['n']:
                points.update([v['min_ms'],v['max_ms']])
        windows[name] = dict(stats=stats,plan_status=Counter(s['plan_status'] for s in selected),
                             accepted=sum(s['accepted'] for s in selected),
                             within_reference=sum(s['gap_minus_threshold']<=0 for s in selected))
    return dict(stops_after_start=intervals,windows=windows,jerk_abs=dict(value=peak[0],ms=peak[1]),
                samples=[series[int(t/50)] for t in sorted(points)],series_digest=digest(series))
