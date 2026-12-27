"""Q22.13–14 临时左右边界和占道几何。仿真导出不证明算法收到借道许可。"""
import math
from xml.etree import ElementTree as ET

from adapter.adapter_core import Pose2D,convex_polygons_distance
from adapter.editable_world import box,ego_box
from business_map import BusinessMap,canonical
from formal import require
from formal_gate_path import advance,shift
from formal_queue import ORIGIN,car,inputs,release
from formal_stop import DENY
from pilot_yard import generate

ROAD = 'pilot_follow'
LOW,HIGH = -1.5,4.5


def model(allow):
    base = generate()
    doc,settings = base.document,base.supplement
    road, = [f['properties'] for f in doc['features'] if f['properties']['id']==ROAD]
    road.update(leftlanenum=1,roadwidth=6.,obstype=int(allow))
    flags = dict(DENY,borrow_left=allow,cross_left=allow)
    settings['references'][ROAD].update(markings=['broken'],permissions={'forward':flags})
    return BusinessMap(canonical(doc),settings)


def readback(site,allow):
    ref = site.source.references[ROAD]
    flags = dict(DENY,borrow_left=allow,cross_left=allow,code=3)
    require(ref['permissions']==dict(forward=flags,reverse=dict(DENY,code=0)) and ref['obstype']==int(allow)
            and ref['width']['stations']==[[0.,HIGH,-LOW],[1.,HIGH,-LOW]] and ref['maxspeed']==1.5
            and ref['points']==[[150.,400.,0.],[350.,400.,0.]],'道路权限或几何')
    road, = [r for r in ET.parse(site.directory/'roads.xodr').findall('road') if r.get('name')==ROAD]
    g, = road.findall('planView/geometry')
    require(g.find('line') is not None and [float(g.get(k)) for k in ('x','y','hdg','length')]==[150,400,0,200],
            '导出道路参考线')
    off, = road.findall('lanes/laneOffset')
    def constant(x,value):
        return float(x.get('a'))==value and all(float(x.get(k))==0 for k in ('b','c','d'))
    section, = road.findall('lanes/laneSection')
    lanes = section.findall('right/lane')
    require(constant(off,HIGH) and float(off.get('s'))==float(section.get('s'))==0 and not section.findall('left/lane')
            and [l.get('id') for l in lanes]==['-1','-2'] and all(l.get('type')=='driving' and
            len(l.findall('width'))==1 and constant(l.find('width'),3.) and float(l.find('width').get('sOffset'))==0
            for l in lanes),'导出车道')
    mark, = lanes[0].findall('roadMark')
    require(mark.get('type')=='broken' and mark.get('laneChange')=='none','分界线或换道字段')
    issues = site.audit['issues'].get(ROAD,[])
    require(issues==(['路缘或跨线、借道授权需核对独立执行通道'] if allow else []),'授权审查状态')
    return dict(bundle=site.bundle.identity,xodr=site.bundle.xodr_sha256,road=ET.tostring(road,encoding='unicode'),
                issues=issues,forward=flags,obstype=ref['obstype'])


def draft(row,vehicle):
    data = inputs(row,vehicle)
    p = row['params']
    if row['clause']=='Q22.13':
        state = '持续占用' if p['adjacent_busy'] else '空闲'
    else:
        require(row['clause']=='Q22.14','仅停车专项')
        state = p['adjacent']
    require(state in ('空闲','持续占用','占用后恢复空闲'),'邻道条件')
    if state!='空闲':
        cmd = car(vehicle,24)
        # 前车先匀速，再以 40 个 50 ms 步长减速。使用步前速度积分。
        cmd.update(x=cmd['x']+p.get('at_m',20)+sum(i/40*.05 for i in range(1,41)),
                   y=ORIGIN[1]+2.5,speed=0.)
        cmd['route'] = [[ORIGIN[0]+198,cmd['y']]]
        events = data['events']
        events['adjacent_24'] = dict(condition=dict(type='time',ms=0),actions=dict(place=dict(command=cmd)))
        if state=='占用后恢复空闲':
            release(events,'brake_22_32',5000,24)
    return state,data


def gaps(front,side):
    x,y = ORIGIN
    spans = []
    for obj in [front]+([side] if side else []):
        require(obj['yaw']==0 and abs(obj['x']-front['x'])<obj['length']/2,'截面未落在两车内')
        spans.append((obj['y']-y-obj['width']/2,obj['y']-y+obj['width']/2))
    spans.sort()
    limits = [(LOW,LOW),*spans,(HIGH,HIGH)]
    widths = [b[0]-a[1] for a,b in zip(limits,limits[1:])]
    require(min(widths)>0,'实体越界或重叠')
    return widths


def detour(vehicle,front):
    """空邻道静态几何对照。按圆弧累计行程和航向变化给出采样间隙下界。"""
    shape = vehicle['envelope_m']
    radius = math.hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    x,y = ORIGIN
    p = Pose2D(x+30.,y,0.)
    available = front['x']-p.x-1.5
    dx = min(10.,available)
    path = ([(available-dx,0.)] if available>dx else [])+shift(dx,3.)+[(5.5,0.)]+shift(10.,-3.)
    limits = []
    obstacle = box(front)
    for length,turn in path:
        steer = math.degrees(math.atan(vehicle['dimensions']['wheelbase_m']*abs(turn)/length))
        require(steer<=vehicle['equivalent_front_steer_limit_deg'],'转角')
        count = math.ceil((length+radius*abs(turn))/.05)
        for j in range(count):
            q = advance(p,length*j/count,turn*j/count)
            poly = ego_box(q,shape)
            distance = min(convex_polygons_distance(poly,obstacle),
                           min(min(a-x,x+200-a,b-y-LOW,y+HIGH-b) for a,b in poly))
            limits.append(distance-(length+radius*abs(turn))/count)
        p = advance(p,length,turn)
    require(min(limits)>0 and math.dist((p.x,p.y,p.yaw),(front['x']+14,y,0.))<1e-7,'绕行几何')
    return dict(lower_m=min(limits),intervals=len(limits),start_s_m=30.,end_s_m=p.x-x,
                arc_length_m=sum(d for d,_ in path),minimum_time_at_1_5_s=sum(d for d,_ in path)/1.5)
