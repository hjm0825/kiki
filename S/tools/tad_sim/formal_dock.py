"""Q24 月台测量。精确发值、外廓到有限边缘净距、预期档位三者独立。"""
from collections import Counter
import math

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box
from adapter.traffic_map import dock_input
from formal import digest,require,PLAN
from formal_multi import project
from formal_scene import BUNDLE
from pilot_business import build

ORIGIN=(150.,370.)
EDGES=(180.,210.)
TOPIC='/environment/static_obs/distance'


def expected(distance):
    """调用者须先区分缺测、过期、无效和正常输入。等号取严格档。"""
    require(type(distance) in (float,int) and math.isfinite(distance) and distance>=0,'月台距离无效')
    if distance<=.05:
        return 0.
    if distance<=.35:
        return .1
    if distance<=.50:
        return .3
    if distance<=1.:
        return .5
    return None


def line(side,clearance,shape):
    require(side in ('左','右') and math.isfinite(clearance) and clearance>=0,'月台侧别或距离')
    y=ORIGIN[1]+(shape['left']+clearance if side=='左' else -shape['right']-clearance)
    return [[x,y] for x in EDGES]


def clearance(pose,shape,side,points):
    """在指定侧投影四角及两个端点，保留并列的最近点。仅用于已确认无越侧的直月台。"""
    a,b=points
    require(side in ('左','右') and a[0]<b[0] and a[1]==b[1],'非水平月台或侧别未知')
    poly=ego_box(pose,shape)
    require(all(y<=a[1] if side=='左' else y>=a[1] for x,y in poly),'车身越过月台支撑线，不能当作平行净距')
    faces=('右侧','车头','左侧','车尾')
    pairs=[]
    for i,p in enumerate(poly):
        q=poly[(i+1)%4]
        for car,dock in ((p,project(p,a,b)),(q,project(q,a,b)),
                         (project(a,p,q),a),(project(b,p,q),b)):
            pairs.append((math.dist(car,dock),faces[i],tuple(car),tuple(dock)))
    low=min(v[0] for v in pairs)
    closest=[v for v in pairs if abs(v[0]-low)<1.e-9]
    xs=[x for x,y in poly]
    return dict(distance_m=low,parallel=max(xs)>=a[0] and min(xs)<=b[0],
                faces=sorted({v[1] for v in closest}),pairs=[dict(car=list(c),edge=list(d))
                for c,d in sorted({(c,d) for v,k,c,d in closest})])


def geometry(row,shape):
    p=row['params']
    exact=row['clause']=='Q24.2'
    require(row['category']=='S06' and row['clause'] in ('Q24.2','Q24.3') and
            (p['road_width_m'],p['road_length_m'],p['dock_length_m'],p['initial_speed_mps'])==(6,100,30,0),
            '月台布置不适用')
    side='左' if exact else p['side']
    d=p['clearance_m']
    if exact:
        require(p['threshold_mm'] in (50,350,500,1000) and p['offset_mm'] in (-1,0,1)
                and d==(p['threshold_mm']+p['offset_mm'])/1000 and p['measurement']=='精确输入','精确距离输入值')
    require(expected(d)==p['expected_dock_limit_mps'] and (expected(d)==0)==p['require_stop'],'限速或停车要求')
    segment=line(side,d,shape)
    values=[]
    for x in (160.,178.,179.,180.,195.,210.,211.,230.,240.):
        pose=Pose2D(x,ORIGIN[1],0.)
        c=clearance(pose,shape,side,segment)
        gap=max(0.,EDGES[0]-x-shape['front'],x-shape['rear']-EDGES[1])
        require(c['parallel']==(gap==0) and abs(c['distance_m']-math.hypot(gap,d))<1.e-9,
                '有限边缘到整车轮廓的距离与直线解析值不一致')
        values.append(dict(x_m=x,**c))
    result=dict(side=side,edge=segment,source='精确输入' if exact else '静态几何',
                expected_mps=expected(d),stop=expected(d)==0,nominal_m=d,samples=values)
    if exact and p['threshold_mm']==350:
        dock=build(row,*ORIGIN)['draft']['added']['q24_dock']
        require(dock['points']==segment and dock['distance']==d,'试跑左侧精确发值布置不符')
        result['pilot_exact']=True
    if not exact:
        # 仅作现有左侧夹具的反例，不能派发或生成约定之外的输入。
        probe=dock_input(dict(points=segment,distance=d),Pose2D(195.,370.,0.),shape)
        result['pilot_geometry']=dict(side=probe['side'],measured_m=probe['measured_m'],
                                      matches=probe['side']==side and abs(probe['measured_m']-d)<1.e-9)
    return result


def preflight(site,rows,shape):
    ref=site.source.references['pilot_straight']
    require(site.bundle.identity==BUNDLE and 'pilot_straight' not in site.audit['issues']
            and ref['direction']==108 and ref['maxspeed']==1.5
            and ref['width']['stations']==[[0.,3.,3.],[1.,3.,3.]]
            and ref['points'][0][0]==150. and ref['points'][-1][0]==250.
            and all(y==370. for x,y,z in ref['points']),'月台试验道路')
    items=[]
    for i,row in enumerate(rows):
        if row['category']!='S06':
            continue
        rec=dict(condition=row['id'],clause=row['clause'],positions=[3*i+j for j in (1,2,3)],cid=digest(row))
        if row['clause'] in ('Q24.2','Q24.3'):
            rec['geometry']=geometry(row,shape)
        else:
            rec['pending']={'Q24.1':'标识组合','Q24.4':'动态测距','Q24.5':'方向过滤',
                            'Q24.6':'异常输入','Q24.7':'多重限制'}[row['clause']]
        items.append(rec)
    counts=Counter(v['clause'] for v in items)
    require(counts=={f'Q24.{n}':k for n,k in enumerate((5,12,10,6,6,4,4),1)} and
            {n for v in items for n in v['positions']}==set(range(3379,3520)),'月台组数或位置')
    return dict(plan=PLAN,bundle=BUNDLE,conditions=items,counts=counts,formal_executed=0)


def decisions(lines):
    """按同线程的处理器日志配对目标与距离。日志格式化值不等同于原始浮点报文。"""
    pending={}
    for number,raw in enumerate(lines,1):
        if 'platform_scene_handler.cpp:' not in raw:
            continue
        prefix,text=raw.split('] ',1)
        thread=int(prefix.split()[-2])
        if text.startswith('platform_static_obs_distance:'):
            require(thread not in pending,'前一次月台输入无目标输出')
            pending[thread]=dict(input_line=number,formatted_m=float(text.split(':')[-1]))
        elif text.startswith('platform_target_v:'):
            require(thread in pending,'月台目标无同线程输入')
            yield dict(pending.pop(thread),output_line=number,mps=float(text.split(':')[-1]),thread=thread)
    require(not pending,'残留月台输入未配对')
