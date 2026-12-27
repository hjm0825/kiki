"""Q20 左借后的实际回归。保留首次向右移动的相邻两帧，不以整车回归代替动作起点。"""
import math

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box
from first_trace import sweep
from formal import require
from formal_static_profile import ORIGIN


def positions(frames, shape):
    """50 ms 样本。尾部两角与整车的纵向投影分别保存，里程按定曲率弧长累计。"""
    previous = None
    distance = 0.
    ox, oy = ORIGIN
    for i, f in enumerate(frames):
        t = f['sim_ms']
        pose = Pose2D(f['x'], f['y'], f['yaw'])
        require(t == i*50 and all(math.isfinite(f[k]) for k in ('x','y','yaw','speed')),
                '回归测量时刻或位姿')
        if previous is not None:
            distance += sweep(previous, pose, 0.)[0]
        previous = pose
        poly = ego_box(pose, shape)
        yield dict(ms=t, s_m=pose.x-ox, y_m=pose.y-oy, speed_mps=f['speed'], yaw_rad=pose.yaw,
                   min_y_m=min(y for x,y in poly)-oy, max_y_m=max(y for x,y in poly)-oy,
                   tail_s_m=min(poly[0][0],poly[3][0])-ox, min_s_m=min(x for x,y in poly)-ox,
                   max_s_m=max(x for x,y in poly)-ox, distance_m=distance)


def _relation(time, start, end):
    """动作的具体起点落在两个样本之间。同帧首次记录不足以推断先后。"""
    if time is None:
        return '无对应记录'
    if time <= start:
        return '起点帧或更早'
    if time <= end:
        return '同一采样步'
    return '在后'


def _leg(first, end):
    return dict(start=first, end=end, duration_ms=end['ms']-first['ms'],
                distance_m=end['distance_m']-first['distance_m'],
                right_m=first['y_m']-end['y_m'])


def _progress(samples, begin, finish):
    """同侧两障之间的最大回移取已采样值。峰值在回移前，不能使用随后达到的新峰值。"""
    peak, best = None, None
    for item in samples:
        if not begin <= item['ms'] < finish:
            continue
        if peak is None or item['y_m'] >= peak['y_m']:
            peak = item
        gain = peak['y_m']-abs(item['y_m'])
        if round(gain,8)>0 and (best is None or gain>best['toward_center_m']):
            best = dict(toward_center_m=gain, **_leg(peak,item))
    return best


def measure(samples, far_a, near_b, times):
    """在实际借道后分段。车体仍跨越 A、位于净空、触及 B 这三个时段允许重叠或为空。"""
    require(samples and all(s['ms']==50*i for i,s in enumerate(samples)) and
            all(a['distance_m'] <= b['distance_m'] for a,b in zip(samples,samples[1:])),
            '回归测量缺帧或累计弧长回退')
    end = samples[-1]['ms']
    require(far_a==41. and (near_b is None or math.isfinite(near_b)) and
            all(t is None or math.isfinite(t) and 0<=t<=end for t in times.values()),
            '回归测量范围或事件时刻')
    created = times['created_ms']
    require((created is None)==(near_b is None) and
            all(t is None or created is not None and t>=created for t in times.values()),
            '目标 B 的出现时刻和输入证据不一致')
    def first(predicate):
        return next((s for s in samples if predicate(s)), None)
    departed = first(lambda s:s['max_y_m']>1.5)
    cleared = first(lambda s:s['min_s_m']>far_a)
    tail = first(lambda s:s['tail_s_m']>far_a)
    begin = departed['ms'] if departed else end+50
    reached = first(lambda s:created is not None and s['ms']>=created and s['max_s_m']>=near_b)
    full, between, legs = [], [], []
    previous = None
    active = None
    for s in samples:
        if s['ms'] < begin:
            continue
        at_gap = (created is not None and s['ms']>=created and s['min_s_m']>far_a and s['max_s_m']<near_b)
        inside = s['min_y_m']>=-1.5 and s['max_y_m']<=1.5
        for flag, windows in ((inside,full),(at_gap,between)):
            if flag:
                if windows and windows[-1]['end']['ms']==s['ms']-50:
                    windows[-1] = _leg(windows[-1]['start'],s)
                else:
                    windows.append(_leg(s,s))
        a, previous = previous, s
        if a is None:
            continue
        # 保留原始横移量。只在判断相邻采样方向时去除浮点尾差，不设新的通过门限。
        if round(a['y_m']-s['y_m'],8) <= 0 or a['y_m'] <= 0:
            active = None
            continue
        zone = ('尾部未过 A' if max(a['tail_s_m'],s['tail_s_m'])<=far_a else
                '尾部已过 A' if min(a['tail_s_m'],s['tail_s_m'])>far_a else '尾部跨 A 远端')
        side = ('B 未出现' if created is None or a['ms']<created else
                '未到 B 近端' if max(a['max_s_m'],s['max_s_m'])<near_b else
                '已到 B 近端' if min(a['max_s_m'],s['max_s_m'])>=near_b else '跨 B 近端')
        gap = (at_gap and a['ms']>=created and a['min_s_m']>far_a and a['max_s_m']<near_b)
        if active is None or (active['tail'],active['front'],active['in_gap'])!=(zone,side,gap):
            active = dict(tail=zone,front=side,in_gap=gap,first_sample=s,continuation=active is not None,
                          input_order={k:_relation(t,a['ms'],s['ms']) for k,t in times.items()},
                          **_leg(a,s))
            legs.append(active)
        else:
            active.update(_leg(active['start'],s))
    first_right = next((v for v in legs if not v['continuation']),None)
    before_tail = [i for i,v in enumerate(legs) if v['tail']=='尾部未过 A']
    after_b = [i for i in before_tail if legs[i]['front']!='B 未出现']
    between_ids = [i for i,v in enumerate(legs) if v['in_gap']]
    limit = reached['ms'] if reached is not None else end+50
    middle = [i for i,v in enumerate(legs) if v['first_sample']['ms']<limit]
    progress = _progress(samples,begin,limit) if created==0 else None
    before_b = [w for w in full if w['start']['ms']<limit] if created==0 else []
    return dict(first_left=departed, tail_past_a=tail, entire_past_a=cleared, first_reach_b=reached,
                first_right_step_ms=first_right['first_sample']['ms'] if first_right else None,
                steps=legs, before_first_reach_b=middle if created==0 else [], before_tail=before_tail,
                max_centering_before_b=progress, first_full_before_b=before_b[0]['start'] if before_b else None, after_creation_before_tail=after_b,
                in_gap_steps=between_ids, in_gap=between, full_returns=full, b_times=times,
                distance_m=samples[-1]['distance_m'], frames=len(samples))
