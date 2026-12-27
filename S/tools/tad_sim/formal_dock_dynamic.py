"""Q24 静态月台边线与动态整车最小净距。只量测，不下发限速或释放停因。"""
import math

from adapter.adapter_core import Pose2D, convex_polygons_distance
from adapter.editable_world import ego_box
from formal import require
from formal_dock import clearance, expected, line, ORIGIN


def reading(value,*,available=True,fresh=True):
    if value is None:
        return dict(status='初始缺测')
    if not available:
        return dict(status='运行中断流')
    if not fresh:
        return dict(status='数据过期')
    if not math.isfinite(value) or value<0:
        return dict(status='异常负值' if value<0 else '非有限值')
    limit = expected(value)
    return dict(status='有效',distance_m=value,limit_mps=limit,stop=limit==0.)


def measure(pose,shape,side,segment,direction):
    require(direction in ('全方向','仅左侧','仅右侧'),'方向未知')
    result = clearance(pose,shape,side,segment)
    sign = 1 if side=='左' else -1
    slab = [*segment,*[(x,y+sign) for x,y in reversed(segment)]]
    other = convex_polygons_distance(ego_box(pose,shape),slab)
    require(abs(other-result['distance_m'])<1e-8,'外廓到有限边缘的独立复算')
    selected = direction in ('全方向','仅'+side+'侧')
    return dict(side=side,direction=direction,geometry=result,
                sample=reading(other) if selected else dict(status='方向排除'))


def path(profile,side):
    """25 m 参考段内后轴沿余弦曲线移动，首尾航向为零。"""
    require(profile in ('逐渐靠近','逐渐远离','先靠近再远离') and side in ('左','右'),'月台轮廓')
    factor = 2 if profile=='先靠近再远离' else 1
    sign = 1 if side=='左' else -1
    for i in range(501):
        u = i/500
        angle = factor*math.pi*u
        if profile=='逐渐远离':
            angle += math.pi
        offset = .58*(1-math.cos(angle))
        slope = .58*math.sin(angle)*factor*math.pi/25
        yield i*50,Pose2D(182+25*u,ORIGIN[1]+sign*offset,math.atan(sign*slope))


def dynamic(p,shape):
    side = p['side']
    # 往返段弯曲更急。增加 25 mm，按最外角而非后轴平移校验最大接近量。
    segment = line(side,1.225 if p["profile"]=="先靠近再远离" else 1.2,shape)
    events = []
    nearest = None
    for ms,pose in path(p['profile'],side):
        data = measure(pose,shape,side,segment,'全方向')
        sample = data['sample']
        if nearest is None or sample['distance_m']<nearest['distance_m']:
            nearest = dict(ms=ms,**sample)
        if not events or sample['limit_mps']!=events[-1]['limit_mps']:
            events.append(dict(ms=ms,faces=data['geometry']['faces'],**sample))
    stages = [None,.5,.3,.1,0.]
    if p['profile']=='逐渐远离':
        stages.reverse()
    elif p['profile']=='先靠近再远离':
        stages += stages[-2::-1]
    require([e['limit_mps'] for e in events]==stages,'动态净距跨档或释放顺序')
    return dict(samples=501,events=events,minimum=nearest,edge=segment)
