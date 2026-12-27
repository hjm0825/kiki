"""Q28-R1 动态交通的场地和坐标。只构造测试场副本，保留导出的全部权限审计。"""
from copy import deepcopy
from dataclasses import dataclass
import math

from business_map import BusinessMap, canonical
from formal import require
from formal_adjacent import model as adjacent
from formal_stop import DENY
from pilot_yard import generate, _turn

FOLLOW = 'pilot_follow'
BEND = tuple(f's04_turn_{i}' for i in range(4))
JUNCTIONS = {'普通': ('ordinary', 345., 'stop_approach'),
             '停车让行': ('stop', 279., 'priority_approach'),
             '受控': ('controlled', 147., 'gate')}
LOOP = ('s04_in', 's04_merge', 's04_slow', 's04_through', 's04_exit',
        's04_right1', 's04_right2', 's04_back', 's04_right3', 's04_right4',
        's04_slow', 's04_through', 's04_exit', 's04_keep', 's04_out')


@dataclass(frozen=True)
class Axis:
    """直线段以 x 为顺行，y 为左。弯道里程 0 为入弯端，弯后采用全局坐标。"""
    origin: tuple
    roads: tuple
    span: tuple
    limits: tuple = (-1.5, 1.5)
    heading: float = 0.
    crossing: float | None = None
    stop_line: float | None = None

    def xy(self, x, y):
        c, s = math.cos(self.heading), math.sin(self.heading)
        return [self.origin[0] + x*c - y*s, self.origin[1] + x*s + y*c]

    def local(self, pose):
        from types import SimpleNamespace
        c, s = math.cos(self.heading), math.sin(self.heading)
        a, b = pose.x-self.origin[0], pose.y-self.origin[1]
        return SimpleNamespace(x=a*c+b*s, y=b*c-a*s, yaw=math.remainder(pose.yaw-self.heading, math.tau),
                               speed=pose.speed)


def variant(row):
    clause, p = row['clause'], row['params']
    if clause == 'Q22.7':
        return 'curve'
    if clause == 'Q22.23':
        return 'cross'
    if clause == 'Q22.24':
        return 'warehouse'
    if clause == 'Q22.25':
        return 'loop' if 'route' in p else 'junction'
    if p.get('occupy_opposite'):
        return 'opposite'
    if p.get('borrow') or clause in ('Q22.13', 'Q22.14', 'Q22.22'):
        return 'borrow' if p.get('borrow') else 'double'
    return 'follow'


def axis(row):
    kind, p = variant(row), row['params']
    if kind == 'curve':
        require(p['radius_m']==15 and p['angle_deg']==-90, '代表弯道方向或半径')
        from formal_native_inputs import frozen_car
        size = frozen_car()['dimensions']['length_m']
        start = -p['front_rear_axle_to_entry_m'] - size - p['gap_m']
        return Axis((395.,330.), ('north', *BEND, 'east_in', 'east_through', 'east_bypass'),
                    (start, 15*math.pi/2+145.))
    if kind == 'warehouse':
        return Axis((139.,250.), ('warehouse_out',), (5.,44.), heading=math.pi, crossing=24.)
    if kind == 'loop':
        return Axis((150.,400.), LOOP, (10.,65.), crossing=42., stop_line=38.5)
    if kind in ('cross', 'junction'):
        if p.get('junction') == '主次道路':
            # 次路向北依次跨过 y=77、80 两条主路，冲突区从 y=75.5 开始。
            return Axis((213.,45.), ('priority_in','priority_cross','priority_out'), (5.,60.),
                        heading=math.pi/2, crossing=35., stop_line=28.5)
        name, x, end = JUNCTIONS[p.get('junction','普通')]
        return Axis((x+35.,80.), (name+'_approach', name+'_through', end), (5.,60.),
                    heading=math.pi, crossing=35., stop_line=31.5 if kind=='junction' else None)
    start = 15. if row['clause']=='Q22.19' else 10.
    return Axis((150.,400.), (FOLLOW,), (start,190.),
                (-1.5, 1.5 if kind=='follow' else 4.5))


def positions(row):
    a = axis(row)
    result = {key:dict(kind=key, road=road, pose=[*a.xy(s,0),a.heading])
              for key,road,s in [('start',a.roads[0],a.span[0]), ('goal',a.roads[-1],a.span[1])]}
    if variant(row)=='curve':
        result['goal']['pose'] = [410.,170.,-math.pi/2]
    if variant(row)=='loop':
        # 回程直线上的必经点，不能以第一次经过同一路口替代第二次访问。
        result['via'] = dict(kind='waypoint', order=1, road='s04_back', pose=[192.,388.,math.pi])
    return result


def _remove(base, key):
    source = base.edges[key]
    base.document['features'].remove(source)
    del base.supplement['references'][key]
    return source


def _builder(base, source, speed):
    features, refs = base.document['features'], base.supplement['references']
    nodes = {tuple(pt[:2]):key for key,pt in base.nodes.items()}

    def node(p):
        if p not in nodes:
            key = f's04_n_{len(nodes)}'
            nodes[p] = key
            features.append(dict(type='Feature', properties=dict(id=key,name=key,yaw=0.),
                                 geometry=dict(type='Point',coordinates=p)))
        return nodes[p]

    def add(key, *pts, junction=None):
        props = dict(source['properties'], id=key, name=key, startid=node(pts[0]), endid=node(pts[-1]),
                     lanewidth=3., roadwidth=3., maxspeed=speed, obstype=0)
        features.append(dict(type='Feature',properties=props,geometry=dict(
            type='MultiPoint' if len(pts)==4 else 'LineString',coordinates=pts)))
        refs[key] = dict(surface=key, level=0, material='asphalt')
        if junction:
            refs[key]['junction'] = junction
    return add


def _curve(base):
    # 保留北侧引道，按半径 15 m 移动原转弯端点。四个相切三次曲线减小单弧近似误差。
    original = _remove(base, 'bend_0')
    for key, point in [('north',(395.,330.)), ('east_in',(410.,315.))]:
        index = -1 if key=='north' else 0
        edge = base.edges[key]
        node_id = edge['properties']['endid' if index==-1 else 'startid']
        node, = [f for f in base.document['features'] if f['properties']['id']==node_id]
        node['geometry']['coordinates'] = point
        for other in base.edges.values():
            for end, idx in [('startid',0),('endid',-1)]:
                if other['properties'][end]==node_id:
                    other['geometry']['coordinates'][idx] = point
        base.nodes[node_id] = point
    base.edges['east_through']['properties']['maxspeed'] = 1.5
    base.document['s_yard']['parameters']['bend_radius'] = 15.
    route = base.document['s_yard']['routes']['outer']
    i = route.index('bend_0')
    route[i:i+1] = list(BEND)
    add = _builder(base,original,1.5)
    delta = math.pi/8
    tangent = 20*math.tan(delta/4)

    def point(i, offset):
        t = i*delta
        return (395+15*math.sin(t)+offset*math.cos(t), 315+15*math.cos(t)-offset*math.sin(t))

    for i,key in enumerate(BEND):
        add(key,point(i,0),point(i,tangent),point(i+1,-tangent),point(i+1,0))


def _loop(base):
    add = _builder(base,_remove(base,FOLLOW),1.)
    add('s04_in',(150.,400.),(164.,400.))
    add('s04_merge',(164.,400.),(176.,400.),junction='s04_merge')
    add('s04_slow',(176.,400.),(190.,400.))
    add('s04_through',(190.,400.),(194.,400.),junction='s04_loop')
    add('s04_exit',(194.,400.),(200.,400.))
    add('s04_keep',(200.,400.),(212.,400.),junction='s04_fork')
    add('s04_out',(212.,400.),(350.,400.))
    add('s04_right1',*_turn((200.,400.),(206.,400.),(206.,394.)),junction='s04_fork')
    add('s04_right2',*_turn((206.,394.),(206.,388.),(200.,388.)))
    add('s04_back',(200.,388.),(176.,388.))
    add('s04_right3',*_turn((176.,388.),(170.,388.),(170.,394.)))
    add('s04_right4',*_turn((170.,394.),(170.,400.),(176.,400.)),junction='s04_merge')
    add('s04_side_in',(192.,392.),(192.,398.))
    add('s04_side_cross',(192.,398.),(192.,402.),junction='s04_loop')
    add('s04_side_out',(192.,402.),(192.,408.))
    info = base.document['s_yard']
    info['pilot']['roads']['follow'] = list(LOOP)
    info['junctions']['s04_loop'] = dict(center=[192.,400.],kind='stop',stop_line_before_m=2.,
                                           slow_before_m=10.,speed_mps=1.,borrow=False,passing=False,shape='cross')
    for zone in info['zones']:
        if zone['road']==FOLLOW:
            zone.update(road='s04_through',name='环路重入同一路口',bounds=[140.,385.,360.,410.])


def _opposite(base):
    # 仿真和业务路网使用同一对相反参考线。独立的方向和借道通道仍待原生核查。
    edge = base.edges[FOLLOW]
    edge['properties']['obstype'] = 1
    refs = base.supplement['references']
    refs[FOLLOW]['permissions'] = dict(forward=dict(DENY,borrow_left=True,cross_left=True))
    add = _builder(base,deepcopy(edge),1.5)
    add('s04_opposite',(350.,403.),(150.,403.))
    refs['s04_opposite']['surface'] = FOLLOW


def build(kind):
    if kind in ('borrow','double'):
        return adjacent(kind=='borrow')
    base = generate()
    if kind in ('follow','junction'):
        return base
    if kind=='curve':
        _curve(base)
    elif kind=='opposite':
        _opposite(base)
    elif kind=='loop':
        _loop(base)
    elif kind=='warehouse':
        base.edges['warehouse_out']['properties'].update(lanewidth=3.,roadwidth=3.)
    elif kind=='cross':
        base.edges['ordinary_through']['properties']['maxspeed']=1.5
        base.document['s_yard']['junctions']['ordinary']['speed_mps']=1.5
    else:
        raise ValueError('未知的 Q22 场地')
    return BusinessMap(canonical(base.document),base.supplement)


def markings(row):
    """只在 S 侧明确标注停止线、减速区及本次强停要求，标注不充当 P1 收取回执。"""
    a = axis(row)
    if a.stop_line is None:
        return {}
    p = row['params']
    line = a.stop_line
    entry = line+p['stop_line_before_m']
    begin = entry-p['slow_before_m']
    end = a.crossing+1.5
    return dict(s04_stop_line=dict(kind='stop_line',points=[a.xy(line,-1.5),a.xy(line,1.5)],
                                   name='冲突区前停车线'),
                s04_slow=dict(kind='speed',speed=p['limit_mps'],
                              points=[a.xy(s,d) for s,d in [(begin,-1.5),(end,-1.5),(end,1.5),(begin,1.5)]]))
