"""Q26 的离线几何下界和计时复算。未赋予改路权限。"""
from math import hypot

from formal import require
from formal_blockage import ROUTES
from road_export import sampled


def radius(shape):
    return hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))


def separation(a,b,wall):
    x,y,length,width = wall
    return hypot(max(x-length/2-max(a[0],b[0]),min(a[0],b[0])-x-length/2,0),
                 max(y-width/2-max(a[1],b[1]),min(a[1],b[1])-y-width/2,0))


def lanes(site,shape):
    refs = site.source.references
    walls = {'A':(205.,510.,2.,6.)}
    for k in 'BC':
        a,b = refs['pilot_'+k.lower()+'3']['points']
        require(a[1]==b[1] and b[0]-a[0]==7,'备选横断面')
        walls[k] = ((a[0]+b[0])/2,a[1],2.,6.)
    margin = {}
    for k,path in ROUTES.items():
        segments = []
        for road in path:
            pts = sampled(refs[road])
            segments.extend(zip(pts,pts[1:]))
        margin[k] = {}
        for name,wall in walls.items():
            bound = min(separation(a,b,wall) for a,b in segments)
            require(bound==0 if name==k else bound>radius(shape),'封堵了其他路线或漏掉本路')
            margin[k][name] = bound-radius(shape)
    return dict(walls=walls,lower_m=margin,road_margin_m=3-radius(shape))


def options(p,stopped):
    require(stopped['front_to_fork_m']>0 and stopped['rear_to_fork_m']>0,'已接近或越过分岔，须重新核实')
    states = {k:p['route_'+k.lower()] for k in 'BC'}
    require(set(states.values())<={'可用','禁止','阻塞'},'备选路状态')
    return dict(blocked=['A']+[k for k,v in states.items() if v=='阻塞'],
                prohibited=[k for k,v in states.items() if v=='禁止'],
                remaining_m={k:stopped['remaining_reference_m'][k] for k,v in states.items() if v=='可用'},
                authorization=None,submitted=None)


def bypass(shape,local):
    # 以整车后轴外接圆给出保守余量。货箱、故障车与围挡不由该矩形替代。
    if not local:
        return dict(rectangle=[205.,510.,2.,6.],free_width_m=0.)
    line = [(192.,510.),(201.,509.),(210.,509.),(219.,510.)]
    rect = (205.,512.,2.,2.)
    clearance = min(separation(a,b,rect) for a,b in zip(line,line[1:]))-radius(shape)
    edge = 2-radius(shape)
    require(min(clearance,edge)>0,'几何余量不足')
    return dict(rectangle=rect,reference=line,body_lower_m=clearance,road_lower_m=edge)


def timer(samples):
    """样本的第二、三项分别指停稳已确认、局部不可通行已确认。"""
    last = start = None
    for t,stopped,blocked in samples:
        require(type(t) is int and t>=0 and (last is None or t-last in (0,50)),'非连续仿真时间')
        if not (stopped and blocked):
            start = None
        elif start is None:
            start = t
        last = t
    require(last is not None,'无时间样本')
    return dict(start_ms=start,elapsed_ms=0 if start is None else last-start,
                due=start is not None and last-start>=10000)
