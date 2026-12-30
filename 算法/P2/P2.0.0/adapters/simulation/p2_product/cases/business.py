"""P2-only business inputs for additional Q23–27 positions, in SI units."""
from copy import deepcopy
import math

from formal import require
from formal_native_inputs import frozen_car
from formal_permits import disposition
from formal_permit_scene import elements, draft as permit_draft
from formal_visit import program as visits
from formal_dock import line as dock_edge
from formal_perception_gap import selected as sensor_gap, gap_draft
from formal_blockage import WALL
import pilot
import representative_business_inputs as old
from .extensions import program, yard
from .courses import revisit


def _located(layout):
    (x,y),roads,(a,b),_=layout
    return {k:dict(kind=k,road=road,pose=[x+s,y,0.])
            for k,s,road in [('start',a,roads[0]),('goal',b,roads[-1])]}


def _traffic(row):
    p=row['params']
    entry=p['entry']
    y={'1':420.,'2':430.}[entry]
    road={'1':'pilot_traffic','2':'pilot_traffic2'}[entry]
    layout=((150.,y),(road,),(10.,90.),(-1.5,1.5))
    reasons=[]
    if row['clause']=='Q23.7':
        field=p['invalid_field']
        meta=dict(vehicle='Ego_001',request=row['id'],visit=1)
        meta[field]=dict(request='stale',vehicle='wrong',map_version='stale',
                         business_version='stale',expires_ms=0)[field]
        cmd=dict(op='permit',mode='once',target='A',metadata=meta)
        invalid=dict(condition=dict(type='region',target='A',edge='enter'),
                     actions=dict(send=dict(command=cmd)))
        draft=dict(added=elements(),events=dict(invalid=invalid))
    elif disposition(row)=='单次访问':
        draft=permit_draft(row)
    else:
        cfg=visits(row,elements())
        draft=dict(added=cfg['elements'],events=cfg['events'])
        if row['clause']=='Q23.6' and p['other_stop']=='行人':
            draft=old.build(row)['draft']
            if entry=='2':
                cmd=draft['events']['person']['actions']['place']['command']
                cmd.update(y=y,route=[[189.,y]])
                draft['events']['one']['actions']['leave']['command']['route']=[[189.,y-5]]
    return layout,dict(barriers=[],draft=draft),reasons


def _dock(row):
    p,c=row['params'],row['clause']
    if c in ('Q24.2','Q24.3') or c=='Q24.7' and p['other_constraint']=='Traffic 未放行':
        return old.build(row)
    shape=frozen_car()['envelope_m']
    side=p.get('side','左')
    if c=='Q24.4':
        sign=1. if side=='左' else -1.
        base=370.+sign*shape['left' if sign==1 else 'right']
        outer,inner=base+sign*1.225,base+sign*.04
        if p['profile']=='先靠近再远离':
            span=math.sqrt(15**2-(outer-inner)**2)
            points=[[195.-span,outer],[195.,inner],[195.+span,outer]]
        else:
            a,b=(inner,outer) if p['profile']=='逐渐远离' else (outer,inner)
            half=math.sqrt(30**2-(outer-inner)**2)/2
            points=[[195.-half,a],[195.+half,b]]
    else:
        points=dock_edge(side,.4,shape)
    draft=dict(added={})
    if c!='Q24.1' or p['area_id'] is not None:
        ident=p.get('area_id','q24_dock')
        draft['added'][ident]=dict(kind='dock',road='pilot_straight',mode='geometry',points=points)
    if c=='Q24.7' and p['other_constraint']=='行人横穿':
        cmd=old._person(24,192.,367.,1.,373.)
        draft['events']=dict(cross=dict(condition=_line(182.),actions=dict(place=dict(command=cmd))))
    return dict(barriers=[],draft=draft)


def _line(x,y=370.):
    return dict(type='line',points=[[x,y-3.],[x,y+3.]])


def _obs(row):
    p,c=row['params'],row['clause']
    reasons=[]
    car=frozen_car()
    shape=car['envelope_m']
    if p.get('target')=='叉车':
        reasons.append('S 未提供经核实的叉车包络与类别，不能替换为 T100')
    side=p.get('shape',p.get('side','左'))
    mode={'左':'left','右':'right','前':'front','后':'rear','自定义多边形':'polygon'}[side]
    extent=p.get('extent_m') or 3.
    area=dict(kind='obs_check',road='pilot_straight',mode=mode,distance=extent,speed=.5,
              points=[[175.,367.],[205.,367.],[205.,373.],[175.,373.]])
    clearance=p.get('clearance_m',extent+(-.05 if p.get('inside_detection',True) else .05))
    x0={'区外':166.,'入区':175.,'区内':190.,'离区':205.}.get(p.get('phase'),190.)
    x,y=x0,370.
    width=.5
    if p.get('target')=='普通车辆': width=car['dimensions']['width_m']
    trigger_x=x0 if 'occupancy_s' in p else x0-4
    if mode in ('front','rear'):
        x=x0+(shape['front']+clearance+.25 if mode=='front' else -shape['rear']-clearance-.25)
        trigger_x=x0
    elif mode=='polygon':
        y+=3.5+(.2 if p['inside_detection'] else .3)
    else:
        y+=(shape['left']+clearance+width/2 if side=='左' else -shape['right']-clearance-width/2)
    if p.get('target')=='普通车辆':
        dim=car['dimensions']
        cmd=dict(op='add',id=25,kind='vehicle',x=x,y=y,yaw=0.,speed=0.,route=[[x,y]],
                 length=dim['length_m'],width=width,height=dim['height_m'])
    else:
        crossing=p.get('overlap')=='目标实际横穿'
        cmd=old._person(25,x,y,1. if crossing else 0.,365. if crossing else y)
    actions=dict(place=dict(command=cmd))
    if 'occupancy_s' in p or p.get('phase')=='解除':
        actions['remove']=dict(wait=['place'],delay_ms=round(1000*p.get('occupancy_s',2.)),
                               command=dict(op='remove',kind='pedestrian',id=25))
    event=dict(condition=_line(trigger_x),actions=actions)
    draft=dict(added=dict(q25_area=area),events=dict(q25_side=event))
    return dict(barriers=[],draft=draft),reasons


def _block(row):
    c,p=row['clause'],row['params']
    reasons=[]
    if c=='Q26.2':
        return old.build(row),reasons
    wall=dict(WALL)
    if c=='Q26.1':
        if p['local_bypass']:
            wall.update(y=512.,width=2.)
        if p['obstacle']=='故障车辆':
            dims=frozen_car()['dimensions']
            wall.update(kind='vehicle',speed=0.,length=dims['length_m'],width=dims['width_m'],
                        height=dims['height_m'],route=[[wall['x'],wall['y']]])
            if not p['local_bypass']:
                # A lone real T100 does not span 6 metres. The independent access
                # restriction must be loaded by the planner, never fake its width.
                reasons.append('故障车实际包络不足以完全封道，缺独立禁借道约束')
    if wall.get('kind')=='vehicle':
        add=dict(condition=dict(type='time',ms=0),actions=dict(place=dict(command=wall)))
        return dict(barriers=[],draft=dict(events=dict(q26_vehicle=add))),reasons
    walls=[dict(event='q26_primary',at_ms=0,command=wall)]
    if c=='Q26.3':
        for branch,key,y in [('b',27,537.7217460130578),('c',28,462.2782539869422)]:
            if p['route_'+branch]=='阻塞':
                cmd=dict(WALL,id=key,x=213.5,y=y)
                walls.append(dict(event='q26_block_'+branch,at_ms=0,command=cmd))
    return dict(barriers=walls,draft={}),reasons


def scenario(row):
    cat,c,p=row['category'],row['clause'],row['params']
    model=yard()
    layout=pilot.layout(row)
    reasons=[]
    if cat=='S05':
        layout,data,reasons=_traffic(row)
    elif cat=='S06':
        data=_dock(row)
    elif cat=='S07':
        data,reasons=_obs(row)
    elif cat=='S08':
        data,reasons=_block(row)
    else:
        require(cat=='S09','未知业务场景')
        if sensor_gap(row):
            data=dict(barriers=[],draft=gap_draft(row))
        elif c=='Q27.4':
            data=dict(barriers=[],draft={})
        else:
            data=old.build(row)
        if p.get('edge')=='区内起步':
            layout=(*layout[:2],(45.,90.),layout[3])
    if len(p.get('visits',[]))==3 or p.get('phase')=='重复进入':
        model,positions,layout=revisit(layout[1][0],layout[0][1])
    else:
        positions=_located(layout)
    timeline=program(data)
    if c=='Q25.6':
        from .presence import program as side_walk
        timeline=side_walk(row,timeline)
    return model,positions,layout,data,timeline,reasons
