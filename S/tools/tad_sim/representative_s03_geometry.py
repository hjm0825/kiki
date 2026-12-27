"""Q28-R1 的单弯、连续弯和渐变段。道路参考线和实体墙面单独保存。"""
from math import atan2, cos, dist, hypot, pi, sin

from adapter.adapter_core import Pose2D, _point_segment_distance, convex_polygons_distance, map_to_base
from business_map import BusinessMap, canonical
from formal import require
from formal_bend import Arc, _positive, arcs
from formal_bend_export import controls, segment
from formal_narrow import ORIGIN
from formal_taper import pieces
from pilot_yard import generate, _turn

ENTRY = Pose2D(ORIGIN[0]+40., ORIGIN[1], 0.)
CURVES = ('Q21.6', 'Q21.7')
SHAPED = (*CURVES, 'Q21.8')


def turns(row):
    items = arcs(row, ENTRY)
    require(row['params']['turns_deg'] in ([-90], [-90, 90])
            and all(a.radius == 8 and a.width == 2 for a in items), '非代表单弯或连弯')
    return items


def _station(point, index, bends):
    """投影到一段有限的参考线，返回段内里程、横差和段长。"""
    if index == 0:
        return point[0]-ORIGIN[0], point[1]-ORIGIN[1], 40.
    if index == 2*len(bends)+1:
        return (*map_to_base(point, bends[-1].pose(pi/2)), 15.)
    turn, half = divmod(index-1, 2)
    arc = bends[turn]
    x, y = map_to_base(point, arc.start)
    z = arc.radius-arc.sign*y
    return arc.radius*(atan2(x,z)-half*pi/4), hypot(x,z)-arc.radius, arc.radius*pi/4


def reference_points(curve,bends):
    """P1 拼接相切的同向路段，保留第一段名称。沿冻结路线逐段核对 GP/LP。"""
    from probes.formal_s03_road_check import curve_points
    roads=('s03_in',*(f's03_arc_{i}' for i in range(len(bends)*2)),'s03_out') if bends else ('pilot_straight',)
    curve_points(curve,roads)
    if not bends:
        return
    index = roads.index(curve.limit.name)
    previous = None
    for p in curve.points:
        point = p.x, p.y
        at, offset, length = _station(point,index,bends)
        # 首点必须属于所报路段。跨过接头时只可进入紧邻的下一段，
        # 拼接两侧采样点的里程差仍须满足 1 m 采样弦长的适用范围。
        if previous is not None and at > length+1e-6 and index+1 < len(roads):
            remaining = length-previous
            index += 1
            at, offset, length = _station(point,index,bends)
            require(-1e-6 <= remaining+at <= 1.+1e-6, '窄通道拼接点断跳或反向 '+roads[index])
            previous = None
        require(-.02 <= at <= length+.02 and abs(offset) <= .02
                and (previous is None or at >= previous-1e-6),
                '窄通道实际规划路径离开参考段或反向 '+roads[index])
        previous = at


def route(row):
    """总里程按圆弧计算，不能将它直接加到世界横坐标上。"""
    if row['clause'] not in CURVES:
        return ('pilot_straight',), 90., [240., 370., 0.]
    bends = turns(row)
    end = bends[-1].pose(pi/2)
    goal = [end.x+10*cos(end.yaw), end.y+10*sin(end.yaw), end.yaw]
    return ('s03_in', *(f's03_arc_{j}' for j in range(len(bends)*2)), 's03_out'), (
        50.+len(bends)*pi*4), goal


def model(row):
    """仅替换试跑直道。用原入口、出口接回园区，复位段在终点后 5 m 才开始。"""
    base = generate()
    if row['clause'] not in CURVES:
        return base
    bends = turns(row)
    roads, _, _ = route(row)
    doc, config = base.document, base.supplement
    features = doc['features']
    original, = [f for f in features if f['properties']['id'] == 'pilot_straight']
    features.remove(original)
    template = original['properties']
    require(original['geometry']['coordinates'] == [[150.,370.],[250.,370.]], '试验段原接点')
    del config['references']['pilot_straight']
    start = template['startid']
    point = tuple(ORIGIN)

    def add(key, path, final=False):
        nonlocal start, point
        require(dist(path[0], point) < 1e-10, '弯道接点断开')
        point = tuple(path[-1])
        end = template['endid'] if final else key+'_end'
        if not final:
            features.append(dict(type='Feature', properties=dict(id=end, name=end, yaw=0.),
                                 geometry=dict(type='Point', coordinates=point)))
        features.append(dict(type='Feature', properties=dict(template, id=key, name=key,
                             startid=start, endid=end), geometry=dict(
                             type='MultiPoint' if len(path) == 4 else 'LineString', coordinates=path)))
        config['references'][key] = dict(material='asphalt', surface=key, level=0)
        start = end

    add('s03_in', [point, (ENTRY.x, ENTRY.y)])
    for n, arc in enumerate(bends):
        for i in (0, 1):
            add(f's03_arc_{n*2+i}', controls(arc, i, 2))
    if len(bends) == 1:
        add('s03_out', [point, (198., 347.)])
        add('s03_turn_back', _turn(point, (198., 339.), (206., 339.)))
        controls_back = [(229., 339.), (227., 370.)]
    else:
        add('s03_out', [point, (221., 354.)])
        controls_back = [(235., 354.), (236., 370.)]
    add('s03_return', [point, *controls_back, (250., 370.)], True)
    info = doc['s_yard']
    for key, ids in list(info['pilot']['roads'].items()):
        if list(ids) == ['pilot_straight']:
            # 本变体只用于这条路线，不能用不存在的试跑直道表示月台等专用场景。
            del info['pilot']['roads'][key]
            if key != 'narrow':
                del info['pilot']['origins'][key]
    info['pilot']['roads']['narrow'] = roads
    zone, = [z for z in info['zones'] if z['id'] == 'pilot_narrow']
    zone.update(road=roads[0], bounds=[140, 335, 255, 380], name='窄通道试验弯道')
    return BusinessMap(canonical(doc), config)


def inspect_roads(row, site, doc):
    """核查实际 OpenDRIVE 和业务参考线，含出入口与所有中间接缝。"""
    roads, _, _ = route(row)
    bends = turns(row) if row['clause'] in CURVES else []
    result = []
    for i, key in enumerate(roads):
        ref = site.source.references[key]
        require(key not in site.audit['issues'] and not ref['curbs'] and not ref['markings']
                and (ref['direction'], ref['maxspeed'], ref['obstype']) == (108, 1.5, 0)
                and ref['width']['projected'] == [3.,3.]
                and ref['width']['stations'] == [[0.,3.,3.],[1.,3.,3.]]
                and ref['permissions'] == {direction:dict(code=code, borrow_left=False, borrow_right=False,
                    cross_left=False, cross_right=False) for direction,code in [('forward',3),('reverse',0)]},
                '窄通道方向、宽度、禁借与限速')
        road, = doc.findall(f"road[@name='{key}']")
        lane, = road.findall(".//lane[@type='driving']")
        width, = lane.findall('width')
        require(lane.get('id') == '-1' and [float(width.get(k)) for k in 'abcd'] == [6.,0.,0.,0.],
                '窄通道实际车道')
        if i:
            prev, = doc.findall(f"road[@name='{roads[i-1]}']")
            for obj, side, other, contact in ((prev,'successor',road,'start'),(road,'predecessor',prev,'end')):
                link = obj.find('link/'+side)
                require(link is not None and link.get('elementType') == 'road'
                        and link.get('elementId') == other.get('id') and link.get('contactPoint') == contact
                        and obj.find(f".//lane[@type='driving']/link/{side}").get('id') == '-1', '窄通道路段断开')
        if key.startswith('s03_arc_'):
            summary = segment(bends[(i-1)//2], ref, road, (i-1)%2, 2)
            require(max(summary[k] for k in ('curve_m','chord_in_m','chord_out_m')) < .0001,
                    '参考线径向偏差达到 0.1 mm')
            result.append(summary)
        else:
            wanted = {'pilot_straight':100., 's03_in':40., 's03_out':15.}[key]
            require(abs(float(road.get('length'))-wanted) < 1e-8, '直线段长度')
    return result


def walls(row):
    """有限圆环扇区或闭合凸块。弯心侧和弯外侧按各段转向决定左右归属。"""
    if row['clause'] in CURVES:
        return [dict(kind='sector', id=2*i+j, side=side, start=[a.start.x,a.start.y,a.start.yaw],
                     sign=a.sign, radius_m=a.radius, width_m=a.width, height_m=1.,
                     radii_m=[5.,7.] if a.sign == sign else [9.,11.])
                for i,a in enumerate(turns(row))
                for j,side,sign in ((1,'left',1),(2,'right',-1))]
    if row['clause'] == 'Q21.8':
        return [dict(kind='polygon', id=3*j+i, side=side, height_m=1.,
                     points=[[ORIGIN[0]+x,ORIGIN[1]+y] for x,y in (poly if j==0 else poly[::-1])])
                for j,(side,polys) in enumerate(pieces(row).items()) for i,poly in enumerate(polys,1)]
    return []


def arc_for(wall):
    return Arc(Pose2D(*wall['start']), wall['sign'], wall['radius_m'], wall['width_m'])


def sector_clearance(wall, poly):
    """任意凸包到四分之一圆环的精确距离，扇区外同时检查两条径向端面。"""
    arc = arc_for(wall)
    lo,hi = wall['radii_m']
    uv = [(u,arc.radius-arc.sign*v) for u,v in (map_to_base(p,arc.start) for p in poly)]
    inside = _positive(_positive(uv,0),1)
    best = float('inf')
    if inside:
        rmin = min(_point_segment_distance((0.,0.),inside[i-1],p) for i,p in enumerate(inside))
        rmax = max(hypot(*p) for p in inside)
        best = max(0., lo-rmax, rmin-hi)
        if not best:
            return 0.
    # 端面相交已包含在上面的闭扇区内。其余距离极值至少有一端为顶点。
    for a,b in (((lo,0.),(hi,0.)), ((0.,lo),(0.,hi))):
        for i,p in enumerate(uv):
            best = min(best, _point_segment_distance(p,a,b), _point_segment_distance(a,p,uv[i-1]),
                       _point_segment_distance(b,p,uv[i-1]))
    return best


def clearance(wall, poly):
    if wall['kind'] == 'sector':
        return sector_clearance(wall, poly)
    require(wall['kind'] == 'polygon', '未知非矩形墙体')
    return convex_polygons_distance(wall['points'], poly)


def mesh(wall):
    """绘制及裁剪用凸块。所有片段归属原墙，不转成独立路障或替代接触真值。"""
    if wall['kind']=='polygon':
        return [wall['points']]
    require(wall['kind']=='sector','未知墙面绘制类型')
    arc = arc_for(wall)
    count = 192
    lo,hi = wall['radii_m']
    require(hi*(1-cos(pi/(4*count)))<.0001,'圆弧绘制精度')
    def face(r):
        result = []
        for i in range(count+1):
            p = arc.pose(pi/2*(i/count),arc.sign*(arc.radius-r))
            result.append([p.x,p.y])
        return result
    inner,outer = face(lo),face(hi)
    parts = []
    for i in range(count):
        poly = [inner[i],outer[i],outer[i+1],inner[i+1]]
        parts.append(poly if arc.sign>0 else poly[::-1])
    return parts


def occludes(wall,start,target):
    """有限线段是否在接触目标前已穿过实体，排除末端 10⁻⁷ m 的数值重合。"""
    distance = dist(start,target)
    require(distance>1.e-7,'视线长度不足')
    lo,hi = 0.,1.-1.e-7/distance
    if wall['kind']=='polygon':
        from adapter.visibility import line,value
        poly = wall['points']
        edges = (line(poly[i-1],p) for i,p in enumerate(poly))
        bounds = [(value(edge,start),value(edge,target)) for edge in edges]
    else:
        require(wall['kind']=='sector','未知遮挡墙面')
        arc = arc_for(wall)
        uv = [(x,arc.radius-arc.sign*y) for x,y in (map_to_base(q,arc.start) for q in (start,target))]
        bounds = zip(*uv)
    for a,b in bounds:
        if a<0 and b<0:
            return False
        if a<0:
            lo = max(lo,a/(a-b))
        elif b<0:
            hi = min(hi,a/(a-b))
        if lo>hi:
            return False
    if wall['kind']=='polygon':
        return True
    p,q = [tuple(a+(b-a)*t for a,b in zip(*uv)) for t in (lo,hi)]
    near = _point_segment_distance((0.,0.),p,q)
    far = max(hypot(*p),hypot(*q))
    return near<=wall['radii_m'][1] and far>=wall['radii_m'][0]
