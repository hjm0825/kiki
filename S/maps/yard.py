"""Parametric proving ground in metres, based on the reviewed industrial yard layout."""
import math
from decimal import Decimal

from business_map import BusinessMap,canonical,number
from city_map import NORMAL_EDGE


DEFAULTS=dict(straight=100.,lane_width=3.,lanes=2,bend_radius=18.,bend_degrees=90.,
              entrance=3.5,channel=2.2,taper=15.,cross_degrees=90.,turn_radius=10.,
              dock_offset=2.5,dock_width=4.,door_width=3.,door_depth=6.)
JUNCTIONS=('ordinary','stop','priority','controlled')


def series(start,end,step):
    lo,hi,step=map(lambda v:Decimal(str(v)),(start,end,step))
    if not all(v.is_finite() for v in (lo,hi,step)) or step<=0 or hi<lo or (hi-lo)%step:
        raise ValueError('范围需按步长准确覆盖两端')
    return [float(lo+i*step) for i in range(int((hi-lo)/step)+1)]


def generate(**params):
    if params.keys()-DEFAULTS.keys():
        raise ValueError('未知场地参数')
    cfg=dict(DEFAULTS,**params)
    if any(not number(v) or v<=0 for v in cfg.values()) or type(cfg['lanes']) is not int:
        raise ValueError('场地尺寸须为正数，车道数为整数')
    if (cfg['taper']>=60 or cfg['door_depth']>=40 or cfg['turn_radius']>=22 or
            not 45<=cfg['cross_degrees']<=135 or not 20<=cfg['bend_degrees']<=90 or
            cfg['bend_radius']>=50 or cfg['dock_offset']>=35):
        raise ValueError('当前尺寸超出园区预留空间')
    features,refs,buildings=[],{},[]
    nodes={}
    routes={'outer':[],'narrow':[],'loading':[],'opposite':[]}
    group='outer'

    def node(p):
        k=tuple(round(float(v),8) for v in p)
        if k not in nodes:
            ident=f'p_{len(nodes):03}'
            nodes[k]=ident
            features.append(dict(type='Feature',properties=dict(id=ident,name=ident,yaw=0.),
                                 geometry=dict(type='Point',coordinates=list(k))))
        return nodes[k],list(k)

    def link(key,a,b,*controls,width=3.,lanes=1,junction=None,taper=None,route=True,surface=None):
        if key in refs:
            raise ValueError(key)
        u,a=node(a)
        v,b=node(b)
        props=dict(NORMAL_EDGE,id=key,name=key,startid=u,endid=v,lanewidth=width,
                   roadwidth=width*lanes,leftlanenum=lanes-1,maxspeed=1. if junction else 1.5)
        config=dict(material='asphalt',surface=surface or key,level=0)
        if key=='static':
            props['obstype']=1
            if lanes>1:
                config.update(markings=['broken'],permissions=dict(forward=dict(borrow_left=True,cross_left=True)))
        if junction:
            config['junction']=junction
        if taper:
            config['boundary']=[[0.,width/2,width/2],[1.,taper/2,taper/2]]
        refs[key]=config
        features.append(dict(type='Feature',properties=props,geometry=dict(
            type='MultiPoint' if controls else 'LineString',coordinates=[a,*controls,b])))
        if route:
            routes[group].append(key)

    def building(key,x,y,w,h):
        buildings.append(dict(id=key,solid=False,outline=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]))

    # North static strip, clockwise outer loop and two alternative east-west links.
    length=cfg['straight']
    east=max(410.,180.+length+70.)
    r=cfg['bend_radius']
    y=330.
    link('static',(130,y),(130+length,y),width=cfg['lane_width'],lanes=cfg['lanes'])
    link('north',(130+length,y),(east-r,y))
    # Split the corner into two exact-tangent cubic approximations when the requested angle is acute.
    center=(east-r,y-r)
    first=cfg['bend_degrees']
    for n,(a,b) in enumerate([(90.,90.-first),(90.-first,0.)]):
        if a==b:
            continue
        p,q=math.radians(a),math.radians(b)
        tangent=r*4/3*math.tan((p-q)/4)
        def circle(t,offset):
            return [center[0]+r*math.cos(t)+offset*math.sin(t),center[1]+r*math.sin(t)-offset*math.cos(t)]
        link('bend_'+str(n),circle(p,0),circle(q,0),circle(p,tangent),circle(q,-tangent))
    link('east_in',(east,y-r),(east,265))
    link('east_through',(east,265),(east,235),junction='fork')
    link('east_bypass',(east,235),(east,155))
    link('east_merge',(east,155),(east,125),junction='dock_exit')
    link('east_out',(east,125),(east,100))
    link('southeast',(east,100),(east-20,80),(east,89),(east-9,80))
    previous=(east-20,80)
    radius=cfg['turn_radius']
    angle=math.radians(cfg['cross_degrees'])
    dx,dy=math.cos(angle),math.sin(angle)
    # The tangent points lie r*tan(deflection/2) from the crossing, not r.
    setback=radius*math.tan((math.pi-angle)/2) if cfg['cross_degrees']!=90 else radius
    if setback>=33:
        raise ValueError('路口转弯切点越过相邻路口预留范围')
    junction_meta={}
    for j,name in enumerate(JUNCTIONS):
        x=345.-j*66
        a,b=(x+setback,80),(x-setback,80)
        link(name+'_approach',previous,a,surface='main_'+str(j))
        link(name+'_through',a,b,junction=name)
        previous=b
        # One crossing per junction. A T terminates on the main road.
        def side(d):
            return (x+d*dx,80+d*dy)
        link(name+'_in',side(-60),side(-setback),route=False)
        tangent=4/3*radius*math.tan((math.pi-angle)/4)
        link(name+'_turn',side(-setback),b,side(-setback+tangent),(b[0]+tangent,80),junction=name,route=False)
        if name!='stop':
            link(name+'_cross',side(-setback),side(setback),junction=name,route=False)
            link(name+'_out',side(setback),side(34),route=False)
        junction_meta[name]=dict(center=[x,80],kind=name,stop_line_before_m=2.,slow_before_m=10.,
                                 speed_mps=1.,borrow=False,passing=False,shape='T' if name=='stop' else 'cross')
    link('gate',previous,(90,80))
    link('gate_corner',(90,80),(70,100),(79,80),(70,89))
    link('west_in',(70,100),(70,125))
    link('west_through',(70,125),(70,155),junction='dock_fork')
    link('recovery',(70,155),(70,235))
    link('west_merge',(70,235),(70,265),junction='merge')
    link('west_out',(70,265),(70,300))
    link('northwest',(70,300),(100,330),(70,316.57),(83.43,330))
    link('entry',(100,330),(130,330))

    group='narrow'
    link('to_narrow',(east,265),(east-15,250),(east,256.72),(east-6.72,250),junction='fork')
    w=cfg['entrance']
    inside=cfg['channel']
    taper=cfg['taper']
    link('alignment',(east-15,250),(310+taper,250),width=w)
    link('taper_in',(310+taper,250),(310,250),width=w,taper=inside)
    link('channel',(310,250),(220,250),width=inside)
    link('taper_out',(220,250),(220-taper,250),width=inside,taper=w)
    link('warehouse_in',(220-taper,250),(145,250),width=w)
    end=145-cfg['door_depth']
    link('warehouse_door',(145,250),(end,250),width=cfg['door_width'])
    link('warehouse_out',(end,250),(85,250),width=w)
    link('from_narrow',(85,250),(70,265),(76.72,250),(70,256.72),junction='merge')

    group='loading'
    link('to_dock',(70,125),(85,140),(70,133.28),(76.72,140),junction='dock_fork')
    link('dock_approach',(85,140),(180,140))
    link('dock',(180,140),(330,140),width=cfg['dock_width'])
    link('dock_depart',(330,140),(east-15,140))
    link('from_dock',(east-15,140),(east,125),(east-6.72,140),(east,133.28),junction='dock_exit')
    group='opposite'
    # The eastbound lane is independent of the westbound movement at every intersection.
    # Each join is explicit, including both terminal turns.
    link('return_turn',(90,80),(100,77),(85,80),(85,77),junction='return_west')
    last=(100,77)
    for j,name in reversed(list(enumerate(JUNCTIONS))):
        x=345.-j*66
        a,b=(x-setback,77),(x+setback,77)
        link('return_'+name,last,a,surface='main_'+str(j+1))
        link('return_'+name+'_through',a,b,junction=name)
        last=b
    link('return_end',last,(east-20,77),surface='main_0')
    link('return_exit',(east-20,77),(east-20,80),(east-10,77),(east-10,80),junction='return_east')
    # Mark mainline joins in the same two junctions as the opposing movements.
    refs['gate_corner']['junction']='return_west'
    refs['southeast']['junction']='return_east'
    refs['gate']['surface']='main_4'
    building('综合厂房',133,140+cfg['dock_offset'],220,45)
    building('仓库',140,199,200,31)
    building('门左',end,250+cfg['door_width']/2,cfg['door_depth'],12)
    building('门右',end,238-cfg['door_width']/2,cfg['door_depth'],12)
    building('北区厂房',145,265,205,34)
    building('西侧厂房',12,165,40,95)
    building('南区配套',195,0,52,15)
    zones=[
        ('主干道',[75,65,east,100],'gate'),('静态障碍区',[105,309,east-50,345],'static'),
        ('窄通道区',[175,238,365,263],'channel'),('交叉路口区',[110,15,370,118],'ordinary_through'),
        ('厂房及仓库区',[85,190,185,275],'warehouse_door'),('月台作业区',[148,123,358,181],'dock'),
        ('交通管制区',[55,65,150,141],'gate_corner'),('多路线区域',[east-90,105,east+20,285],'east_bypass'),
        ('特殊测试区',[30,148,105,257],'recovery')]
    metadata=dict(generator='yard-v1',parameters=cfg,routes=routes,junctions=junction_meta,
                  zones=[dict(id='yard_'+str(i),name=n,bounds=b,road=k) for i,(n,b,k) in enumerate(zones,1)])
    doc=dict(type='FeatureCollection',features=features,s_yard=metadata)
    return BusinessMap(canonical(doc),dict(references=refs,buildings=buildings))
