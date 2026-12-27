"""准备阶段的连续几何对照。只用静态初始墙和给定参考线，不预测算法轨迹。"""
import json
from math import ceil,pi

from adapter.adapter_core import Pose2D, convex_polygons_distance, map_to_base
from adapter.editable_world import box, ego_box
from adapter.visibility import View,value
from first_cases import observation
from first_trace import hull
from formal import digest,require
from formal_native_inputs import frozen_car
import representative_s03 as s03
from representative_s03 import geo
from representative_s03_sweep import road_margin, static


def second_sight(turns,walls):
    """只在第一弯采样。目标是第二弯两侧内表面，不含两段的共用端面。"""
    view = View(observation())
    require(view.origin==(0.,0.) and view.opaque and not view.exclusions and len(view.bounds)==4,
            '参考感知范围或遮挡配置漂移')
    first,second = turns
    result = {}
    for side,offset in (('left',1.),('right',-1.)):
        count = ceil(pi/2*(second.radius-offset*second.sign)/.05)
        targets = [second.pose(pi/2*(i/count),offset) for i in range(1,count+1)]
        seen = False
        for i in range(ceil(first.radius*pi/2/.05)):
            s = i*.05
            pose = first.pose(s/first.radius)
            origin = (pose.x,pose.y)
            for p in targets:
                xy = (p.x,p.y)
                if not all(value(h,map_to_base(xy,pose))>=0 for h in view.bounds):
                    continue
                if any(geo.occludes(w,origin,xy) for w in walls):
                    continue
                result[side] = dict(sample=i,s_m=s,to_joint_m=first.radius*pi/2-s,origin=origin,target=xy)
                seen = True
                break
            if seen:
                break
    require(set(result)=={'left','right'},'参考姿态未见第二弯内表面')
    return result


def centered(row,shape):
    src = s03.inputs(row)
    walls = src.get('s03_walls',[])
    turns = geo.turns(row) if row['clause'] in geo.CURVES else []
    objects = {w['id']:w for w in walls}
    objects.update({e['command']['id']:e['command'] for e in src['barriers']})
    require(objects and len(objects)==len(walls)+len(src['barriers']),'墙体为空或重号')
    labels = {}
    measures = {'boundary':lambda poly:road_margin(turns,poly)}
    for key,entry in objects.items():
        if walls:
            labels[key] = entry['side']
            measures[key] = lambda poly,obj=entry:geo.clearance(obj,poly)
        else:
            labels[key] = 'left' if entry['y']>370. else 'right'
            measures[key] = lambda poly,fixed=box(entry):convex_polygons_distance(poly,fixed)
    best = {}
    intervals = 0
    def portion(a,b,arc=False):
        nonlocal intervals
        intervals += 1
        poly = hull(ego_box(a,shape)+ego_box(b,shape)) if not arc else None
        for key,fn in measures.items():
            if arc:
                low,hit,unknown = static(a,b,shape,fn,boundary=key=='boundary')
                require(hit is None and not unknown,'弯道参考轨迹接触或未决')
            else:
                # 固定朝向直线平移的两端凸包是精确的整段占用。
                low = fn(poly)
            require(low>0,'初始静墙或道路边界与居中参考轨迹接触')
            if key not in best or low<best[key]['lower_m']:
                best[key] = dict(part=intervals,lower_m=low)
    positions = s03.positions(row)
    current = Pose2D(*positions['start']['pose'])
    if turns:
        portion(current,turns[0].start)
        current = turns[0].start
        for arc in turns:
            require(current==arc.start,'双弯连接间隙')
            count = ceil(arc.radius*pi/2/.05)
            for i in range(1,count+1):
                end = arc.pose(pi/2*(i/count))
                portion(current,end,True)
                current = end
    portion(current,Pose2D(*positions['goal']['pose']))
    result = dict(cid=digest(row),positions=list(range(s03.first(row),s03.first(row)+3)),
                  initial_geometry=digest(src),parts=intervals,side=labels,minimum=best)
    if len(turns)==2:
        result['second_wall_sample'] = second_sight(turns,walls)
    if walls:
        mesh = {w['id']:geo.mesh(w) for w in walls}
        result['view'] = dict(pieces=sum(map(len,mesh.values())),sha256=digest(mesh))
    return result


def run():
    shape = frozen_car()['envelope_m']
    items = {k:centered(row,shape) for k,row in s03.conditions().items()}
    require(len(items)==18,'几何组数')
    return dict(phase='Q28-R1',formal_executed=0,
                scope='按给定参考线的连续几何核对，仅初始静态墙体。直线取整段凸包，曲线分片取弓高界。第二弯能见性仅作面上采样对照。未运行 P1/C1，未验证转向速率、实测通行或动态交互。',
                records=items)


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2,allow_nan=False))
