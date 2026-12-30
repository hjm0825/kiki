"""Q25.8 actual crossing proof. A hazard reason alone does not prove yielding."""
from .verdict_traffic import STEP,span,box


def check_crossing(a):
    ids={i for r in a.frames for i,o in r.entities.items() if o.get('kind')=='pedestrian'}
    if len(ids)!=1:
        a.absent('缺少唯一连续的实物横穿行人')
        return
    identity=next(iter(ids))
    reason='crossing:'+identity
    observed={}
    origin=a.case['positions']['start']['pose']
    road_start=road_intersection=road_exit=None
    received=None
    joint=None
    refused=None
    start=None
    previous=None
    crossing=None
    cleared=None
    stop=None
    for r in a.frames:
        ped=r.entities.get(identity)
        if not ped:continue
        t=r.t
        if previous is not None and t!=previous+STEP:a.miss('横穿实体帧间存在断点',t)
        previous=t
        footprint=box(ped)
        _,hi,right,left=span(footprint,(r.x,r.y),r.f['yaw'])
        # A moving ego axis could sweep across a stationary target. Require
        # the same physical outline to cross the surveyed road axis too.
        _,_,low,high=span(footprint,origin[:2],origin[2])
        if low>0 and road_start is None:road_start=t
        if road_start is not None and low<=0<=high and road_intersection is None:road_intersection=t
        if road_intersection is not None and high<0 and road_exit is None:road_exit=t
        if right>0 and start is None:
            start=t
            a.start(t,'S 侧方行人实物出现')
        if start is not None and right<=0<=left and hi>0 and crossing is None:crossing=t
        if crossing is not None and left<0 and cleared is None:cleared=t
        linked=r.linked(identity) and r.lp.get('source_ns')==t*1000000
        protected=(linked and r.lp.get('accepted') is False and r.lp.get('intent')=='STOP' and
                   r.lp.get('reason')=='independent_stop_required:'+reason)
        if not (protected or linked and r.planned and r.lp.get('reason')==reason):continue
        if protected:
            if refused is None:refused=t
            a.fail('横穿风险导致 LP 无可执行让行轨迹并请求独立保护',t)
            a.hold(r,'横穿独立停车请求')
            if not r.stopping:a.miss('横穿保护请求未实收制动',t)
        if r.stopping:
            if received is None:
                received=t
                a.response(r,'当前横穿实体对应的 LP 风险与 C1 制动实收')
            if r.v<=.05 and (r.control.get('receipt') or {}).get('stopped') is True and stop is None:stop=t
        if joint is None and r.ack and any(
                z.get('kind')=='obs_check' and 'obs_check:'+z['id']+':'+identity in r.ld.get('events',[])
                for z in r.rules):
            joint=t
    observed.update(entity=identity,positive_side_ms=start,axis_intersection_ms=crossing,
            road_start_ms=road_start,road_intersection_ms=road_intersection,road_exit_ms=road_exit,
            independent_stop_ms=refused,
            other_side_ms=cleared,c1_brake_ms=received,c1_stopped_ms=stop,concurrent_rule_ms=joint)
    a.events['actual_crossing']=observed
    if road_exit is None:a.absent('行人实体未独立跨过测绘道路纵轴')
    if start is None or crossing is None or cleared is None:
        a.absent('实物行人未完成从一侧越过主车纵轴至另一侧')
    elif received is None or received>crossing:
        a.miss('横穿前缺本对象 LP 让行与同拍 C1 制动实收',crossing)
    if joint is None:a.absent('横穿风险与同一对象侧区约束未同时实收')
    if joint is not None and not (start is not None and cleared is not None and start<=joint<cleared):
        a.miss('叠加约束时刻与实际横穿区间不符',joint)
