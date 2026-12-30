"""A position offset measured across automatic braking cannot prove manual travel."""
from math import hypot, isfinite


def assess(v,begin,stop,back):
    if stop is None or not begin<=stop<back:
        v.issue('缺证','未观察到接管后独立停稳区间',begin)
        return
    frames=[v.at[t] for t in range(begin,back+1,50)]
    if not all(isfinite(f[k]) for f in frames for k in ('x','y','yaw','speed')):
        v.issue('缺证','接管实测位姿或速度无效',begin)
        return
    zero=next((n for n,f in enumerate(frames) if f['speed']==0. and f['sim_ms']<=stop),None)
    if zero is None:
        v.issue('缺证','交接前未实测静止基准位姿',stop)
        return
    path=[hypot(y['x']-x['x'],y['y']-x['y']) for x,y in zip(frames,frames[1:])]
    stationary=frames[zero]
    travel=sum(path[zero:])
    turn=any(f['yaw']!=stationary['yaw'] for f in frames[zero+1:])
    returned=frames[-1]['p2']['decision']['product']['operation_reply'].get('takeover') or {}
    v.events['制动后静止基准']=stationary['sim_ms']
    v.summary['takeover_motion']=dict(braking_m=sum(path[:zero]),after_stop_m=travel,
        turn_after_stop=turn,reported_displacement=returned.get('displaced'),manual_motion_proven=False)
    if v.params['displaced'] is True:
        if travel==0 and not turn:
            v.issue('未触发','制动后未发生独立人工移位，不能将制动滑行计作人工驾驶',back)
        else:
            # No second command channel is allowed. A future operator drive
            # must be proved through the same authenticated controller path.
            v.issue('缺证','停稳后有位姿变化，缺少独立人工操作及同一仲裁控制实收',back)
    elif v.params['displaced'] is not False or travel or turn:
        v.issue('未触发','原地交还条件与实测位姿变化不符',back)
    elif returned.get('displaced') is not False:
        v.issue('缺证','原地交还与接管区间总位移回读冲突',back)
