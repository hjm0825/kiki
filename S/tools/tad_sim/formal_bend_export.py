"""Q21.6–7 独立参考线的地图往返。保持真实通道宽度与道路投影分开。"""
from math import atan2,cos,dist,hypot,pi,sin,sqrt,tan
from xml.etree import ElementTree as ET

from adapter.adapter_core import Pose2D
from business_map import BusinessMap,canonical
from city_map import NORMAL_EDGE
from formal import require
from formal_bend import arcs
from road_export import sampled
from site_map import files


def controls(arc,i,parts):
    step = pi/2/parts
    a = arc.pose(i*step)
    b = arc.pose((i+1)*step)
    h = 4*arc.radius*tan(step/4)/3
    return [(a.x,a.y),(a.x+h*cos(a.yaw),a.y+h*sin(a.yaw)),
            (b.x-h*cos(b.yaw),b.y-h*sin(b.yaw)),(b.x,b.y)]


def model(turns,parts):
    require(parts in (1,2,4),'分段数')
    features,refs = [],{}
    for index,arc in enumerate(turns):
        for j in range(parts):
            i = index*parts+j
            key = f'arc_{i}'
            pts = controls(arc,j,parts)
            def node(n,pos):
                label = f'p_{n}'
                features.append(dict(type='Feature',properties=dict(id=label,name=label,yaw=0.),
                                     geometry=dict(type='Point',coordinates=pos)))
            if not i:
                node(0,pts[0])
            node(i+1,pts[-1])
            props = dict(NORMAL_EDGE,id=key,name=key,startid=f'p_{i}',endid=f'p_{i+1}',lanewidth=6.,roadwidth=6.)
            features.append(dict(type='Feature',properties=props,geometry=dict(type='MultiPoint',coordinates=pts)))
            refs[key] = dict(material='asphalt',surface=key,level=0)
    return BusinessMap(canonical(dict(type='FeatureCollection',features=features)),dict(references=refs))


def pose(geom,t):
    poly = geom.find('paramPoly3')
    require(poly is not None and poly.get('pRange')=='normalized','非参数三次曲线')
    def coord(axis):
        a,b,c,d = (float(poly.get(k+axis)) for k in 'abcd')
        return a+t*(b+t*(c+t*d)),b+t*(2*c+3*t*d)
    u,du = coord('U')
    v,dv = coord('V')
    x,y,yaw = (float(geom.get(k)) for k in ('x','y','hdg'))
    require(hypot(du,dv)>0,'退化切向')
    return Pose2D(x+cos(yaw)*u-sin(yaw)*v,y+sin(yaw)*u+cos(yaw)*v,yaw+atan2(dv,du))


def segment(arc,ref,road,i,parts):
    geom, = road.findall('planView/geometry')
    step = pi/2/parts
    for t in (0,1):
        a,b = pose(geom,t),arc.pose(step*(i+t))
        require(dist((a.x,a.y,a.yaw),(b.x,b.y,b.yaw))<1e-8,'圆弧端点或切向变化')
    points = sampled(ref)
    length = sum(dist(a,b) for a,b in zip(points,points[1:]))
    require(abs(length-float(geom.get('length')))<1e-8 and
            abs(length-float(road.get('length')))<1e-8,'采样弦长')
    center = (arc.start.x-arc.sign*arc.radius*sin(arc.start.yaw),
              arc.start.y+arc.sign*arc.radius*cos(arc.start.yaw))
    # 首先按解析圆弧对照参数曲线，再单独量取各条实际采样弦的最近点。
    deviation = 0.
    for t in [k/1000 for k in range(1001)]+[(3-sqrt(3))/6,(3+sqrt(3))/6]:
        point = pose(geom,t)
        deviation = max(deviation,abs(dist((point.x,point.y),center)-arc.radius))
    from adapter.adapter_core import _point_segment_distance
    inner = min(_point_segment_distance(center,a[:2],b[:2]) for a,b in zip(points,points[1:]))
    outer = max(dist(center,p[:2]) for p in points)
    return dict(length=length,points=len(points),curve_m=deviation,
                chord_in_m=max(0,arc.radius-inner),chord_out_m=max(0,outer-arc.radius))


def check(row,parts,poses=None):
    turns = arcs(row,Pose2D(150.,150.,0.))
    route = model(turns,parts)
    manifest,content = files(route)
    doc = ET.fromstring(content['roads.xodr'])
    roads = [doc.find(f"road[@name='arc_{i}']") for i in range(len(turns)*parts)]
    require(len(roads)==len(doc.findall('road')) and not route.issues,'导出路段或审计')
    summary = []
    for i,road in enumerate(roads):
        lane, = road.findall(".//lane[@type='driving']")
        width, = lane.findall('width')
        require(lane.get('id')=='-1' and [float(width.get(k)) for k in 'abcd']==[6,0,0,0],'车道宽度')
        for n,tag,side in ((i-1,'predecessor','end'),(i+1,'successor','start')):
            link = road.find('link/'+tag)
            ll = lane.find('link/'+tag)
            if 0<=n<len(roads):
                require(link.get('elementType')=='road' and link.get('elementId')==roads[n].get('id') and
                        link.get('contactPoint')==side and ll.get('id')=='-1','道路或车道接缝')
            else:
                require(link is None and ll is None,'端点额外连接')
        if poses is not None:
            geom = road.find('planView/geometry')
            poses.extend(pose(geom,k/1000.) for k in range(1 if i else 0,1001))
        summary.append(segment(turns[i//parts],route.references[road.get('name')],road,i%parts,parts))
    return dict(parts=parts,bundle=manifest['bundle_id'],xodr=manifest['xodr_sha256'],roads=len(roads),
                length_error_m=sum(s['length'] for s in summary)-len(turns)*pi*turns[0].radius/2,
                **{k:max(s[k] for s in summary) for k in ('curve_m','chord_in_m','chord_out_m')})
