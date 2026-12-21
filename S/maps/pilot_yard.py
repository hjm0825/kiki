"""Q28.1 综合测试场北侧试跑道路，坐标与原园区共用。"""
import math

from business_map import BusinessMap, canonical
from city_map import NORMAL_EDGE
from road_export import sampled
import yard


# 每条试验直道沿 x 正向，横向左为正。进出园区的引道不计入试验长度。
ORIGINS = dict.fromkeys(('narrow', 'dock', 'obs', 'recovery'), (150., 370.))
ORIGINS.update(follow=(150., 400.), traffic=(150., 420.), traffic2=(150., 430.),
               block=(150., 510.))
FORK_M, MERGE_M = 42., 85.
ROUTES = {'A': ('pilot_in', 'pilot_a_in', 'pilot_a', 'pilot_a_out', 'pilot_out')}
for choice in ('B', 'C'):
    ROUTES[choice] = ('pilot_in', *(f'pilot_{choice.lower()}{i}' for i in range(7)), 'pilot_out')
ROADS = dict.fromkeys(('narrow', 'dock', 'obs', 'recovery'), ('pilot_straight',))
ROADS.update(follow=('pilot_follow',), traffic=('pilot_traffic',),
             traffic2=('pilot_traffic2',), block=ROUTES['A'])


def _turn(a, corner, b):
    """与进出直线相切的四分之一圆近似，corner 是两切线的交点。"""
    factor = 4 * (math.sqrt(2) - 1) / 3
    def control(pt):
        return tuple(v + factor * (w - v) for v, w in zip(pt, corner))
    return a, control(a), control(b), b


def _branches(link):
    x, y = ORIGINS['block']
    u, v = x + FORK_M, x + MERGE_M
    fork, merge = 'pilot_fork', 'pilot_merge'
    link('pilot_in', (x, y), (u, y))
    link('pilot_a_in', (u, y), (u + 9, y), junction=fork)
    link('pilot_a', (u + 9, y), (v - 9, y))
    link('pilot_a_out', (v - 9, y), (v, y), junction=merge)
    link('pilot_out', (v, y), (x + 100, y))

    # B、C 各有四个半径 9 m 的转弯。按实际导出的曲线采样长度补直线，
    # 将相对 A 的增量分别锁到 40 和 80 m，不用圆弧理论长度代替。
    r = 9.
    points = _turn((0., 0.), (r, 0.), (r, r))
    trace = sampled(dict(points=[[*p, 0.] for p in points], geometry='MultiPoint'))
    arc = sum(math.dist(a, b) for a, b in zip(trace, trace[1:]))
    for choice, sign, extra in [('B', 1, 40.), ('C', -1, 80.)]:
        names = ROUTES[choice][1:-1]
        side = sign * r
        far = y + sign * (extra / 2 + 4 * r - 2 * arc)
        a, b = (u + r, y + side), (u + r, far - side)
        c, d = (u + 2 * r, far), (v - 2 * r, far)
        e, f = (v - r, far - side), (v - r, y + side)
        link(names[0], *_turn((u, y), (u + r, y), a), junction=fork)
        link(names[1], a, b)
        link(names[2], *_turn(b, (u + r, far), c))
        link(names[3], c, d)
        link(names[4], *_turn(d, (v - r, far), e))
        link(names[5], e, f)
        link(names[6], *_turn(f, (v - r, y), (v, y)), junction=merge)


def generate():
    base = yard.generate()
    doc, supplement = base.document, base.supplement
    refs = supplement['references']
    nodes = {tuple(pt[:2]): key for key, pt in base.nodes.items()}

    def node(p):
        if p not in nodes:
            name = f'pilot_p{len(nodes)}'
            nodes[p] = name
            doc['features'].append(dict(type='Feature', properties=dict(id=name, name=name, yaw=0.),
                                        geometry=dict(type='Point', coordinates=p)))
        return nodes[p]

    def link(key, *points, width=6., junction=None):
        attrs = dict(NORMAL_EDGE, id=key, name=key, startid=node(points[0]), endid=node(points[-1]),
                     lanewidth=width, roadwidth=width)
        geom = dict(type='MultiPoint' if len(points) > 2 else 'LineString', coordinates=points)
        doc['features'].append(dict(type='Feature', properties=attrs, geometry=geom))
        refs[key] = dict(material='asphalt', surface=key, level=0)
        if junction:
            refs[key]['junction'] = junction

    # 用原环路的两个既有节点接入。原业务路网、速度、权限和几何保持不变。
    refs['entry']['junction'] = 'pilot_leave'
    refs['north']['junction'] = 'pilot_return'
    link('pilot_leave', *_turn((100., 330.), (115., 330.), (115., 345.)),
         width=3., junction='pilot_leave')
    link('pilot_return', *_turn((375., 347.), (375., 330.), (392., 330.)),
         width=3., junction='pilot_return')
    west, east = 345., 347.
    strips = [('narrow', 100., 6.), ('follow', 200., 3.), ('traffic', 100., 3.),
              ('traffic2', 100., 3.), ('block', 100., 6.)]
    for name, length, width in strips:
        x, y = ORIGINS[name]
        row, p = y - 15., 'pilot_' + name
        last = name == 'block'
        fork = None if last else p + '_fork'
        merge = None if last else p + '_merge'
        link(p + '_west', (115., west), (115., row), width=3.)
        link(p + '_east', (375., row), (375., east), width=3.)
        link(p + '_turn_in', *_turn((115., row), (115., y), (130., y)), width=width, junction=fork)
        link(p + '_turn_out', *_turn((360., y), (375., y), (375., row)), width=width, junction=merge)
        link(p + '_approach', (130., y), (x, y), width=width)
        link(p + '_depart', (x + length, y), (360., y), width=width)
        if last:
            _branches(link)
        else:
            link(ROADS[name][0], (x, y), (x + length, y), width=width)
            west = east = row + 5.
            link(p + '_next', (115., row), (115., west), width=3., junction=fork)
            link(p + '_prev', (375., east), (375., row), width=3., junction=merge)
    info = doc['s_yard']
    info['pilot'] = dict(origins=ORIGINS, roads=ROADS, routes=ROUTES, fork_m=FORK_M, merge_m=MERGE_M)
    for key, label, lo, hi in [('narrow', '门洞、月台、检测与恢复', 360, 380),
                               ('follow', '跟车', 390, 410), ('traffic', '双入口许可', 415, 435),
                               ('block', '阻塞与改路', 450, 550)]:
        info['zones'].append(dict(id='pilot_' + key, name='试跑·' + label,
                                  bounds=[140, lo, 360, hi], road=ROADS[key][0]))
    return BusinessMap(canonical(doc), supplement)
