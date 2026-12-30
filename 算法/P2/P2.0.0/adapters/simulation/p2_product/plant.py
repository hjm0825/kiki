"""S T100 SDK dynamics and sensor front end for the new P2 transport.

The longitudinal ramp and steering sign follow S/adapter/tad_ros_runtime.py
(_integrate_speed and _advance). No ROS node or vehicle connection is needed.
"""
from dataclasses import dataclass
import math
from adapter import editable_world
from .cases import Trigger
from representative_s03_sweep import static, road_margin, geo
from representative_dynamic_safety import roads, curve_margin
from adapter.adapter_core import convex_polygons_distance
from adapter.observation import Sensor
from .scenarios import STEP, SPEC, header, pose


@dataclass(frozen=True)
class State:
    x: float
    y: float
    yaw: float
    speed: float


def advance(state, cmd, dt):
    cfg=SPEC['kinematics']
    if cmd['brake']>0:
        a=-cmd['brake']*cfg['brake_deceleration_mps2']
    elif cmd['throttle']>0:
        a=cmd['throttle']*cfg['drive_acceleration_mps2']
    else:
        a=-cfg['coasting_deceleration_mps2']
    v=min(cfg['maximum_speed_mps'],max(0.,state.speed+a*dt))
    ramp=min(dt,(v-state.speed)/a) if a else 0.
    ds=(state.speed+v)*.5*ramp + v*(dt-ramp)
    angle=-cmd['steer']*math.radians(SPEC['equivalent_front_steer_limit_deg'])
    curvature=math.tan(angle)/SPEC['dimensions']['wheelbase_m']
    delta=ds*curvature
    chord=ds if abs(delta)<1.e-8 else ds*math.sin(delta/2)/(delta/2)
    result=State(state.x+chord*math.cos(state.yaw+delta/2),
                 state.y+chord*math.sin(state.yaw+delta/2),
                 math.remainder(state.yaw+delta,math.tau),v)
    return result, v*curvature, (v-state.speed)/dt if dt else 0., -math.degrees(angle)



class Boundary:
    """Actual road edges from the frozen test site. No extrapolation of a cropped route."""
    def __init__(self,case):
        from .cases import boundary
        self.category=category=case['category']
        custom=boundary(case)
        if custom is not None:
            self.transform,self.margin,self.branch=custom
            return
        self.transform=lambda x:x
        layout=case['layout']
        x,y=layout['origin']
        right,left=layout['lateral']
        self.branch=None
        if category in ('S01','S02'):
            self.margin=lambda poly:min(min(a-x,x+100.-a,b-y-right,y+left-b) for a,b in poly)
            if layout['roads']!=['static']:
                raise ValueError('缺少静态路段边界证据')
        elif category=='S03':
            row=case['condition']
            parts=geo.turns(row) if row['clause'] in geo.CURVES else []
            if not parts and layout['roads']!=['pilot_straight']:
                raise ValueError('缺少窄道边缘几何')
            self.margin=lambda poly:road_margin(parts,poly)
        elif category=='S04':
            row=case['condition']
            axis=roads.axis(row)
            self.transform=axis.local
            course=roads.variant(row)
            if course=='curve':
                self.margin=curve_margin
            elif course in ('cross','follow','double'):
                lo,hi=(-10.,91.) if course=='cross' else (0.,200.)
                r,l=axis.limits
                self.margin=lambda poly:min(min(a-lo,hi-a,b-r,l-b) for a,b in poly)
            else:
                raise ValueError('动态交通路界未接入 '+course)
        elif category in ('S05','S06','S07','S08','S09'):
            self.margin=lambda poly:min(min(a-130.,360.-a,b-y-right,y+left-b) for a,b in poly)
            if category=='S08':
                from representative_business_safety import Sweep
                self.branch=Sweep(case['condition'],case['program']['elements'])
        else:
            raise ValueError('尚无当前条件的路界模型')

    def check(self,a,b,shape,movement):
        start,end=self.transform(a),self.transform(b)
        instantaneous=self.margin(editable_world.ego_box(end,shape))
        if self.branch:
            lower,hit,unknown=self.branch.road(start,end,movement)
            if instantaneous<0:
                instantaneous=self.branch.road(end,end,0.)[0]
        else:
            lower,hit,unknown=static(start,end,shape,self.margin,boundary=True)
        return instantaneous,lower,hit,unknown


class World:
    def __init__(self,case,start,token,epoch):
        self.case=case
        self.sensor=Sensor(case['sensor'])
        self.state=State(*start,0.)
        self.boundary=Boundary(case)
        self.trigger=Trigger(case,token,epoch,SPEC['envelope_m'])
        self.prior={}
        self.previous_ms=-STEP

    def step(self,ms,command,native,**channels):
        if ms!=self.previous_ms+STEP:
            raise ValueError('世界时钟缺步')
        self.previous_ms=ms
        prev=self.state
        dt=STEP/1000 if ms else 0.
        self.state,rate,accel,steer=advance(prev,command,dt)
        s=self.state
        packet=self.trigger.step(ms,s,native,**channels)
        actors=packet['entities']
        shape=SPEC['envelope_m']
        body=editable_world.ego_box(s,shape)
        movement=math.hypot(s.x-prev.x,s.y-prev.y)+math.hypot(shape['front'],shape['left'])*abs(
            math.remainder(s.yaw-prev.yaw,math.tau))
        margin,lower,hit,unknown=self.boundary.check(prev,s,shape,movement)
        clearance=[]
        swept=[]
        collision=False
        for obj in actors:
            if 'analytic_wall' in obj:
                wall=obj['analytic_wall']
                original=self.prior.get(obj['id'])
                if (original is not None and original!=obj) or obj['speed'] or obj['kind']!='static':
                    raise ValueError('解析墙在观测区间内发生变化')
                gap=geo.clearance(wall,body)
                bound,contact,miss=static(prev,s,shape,lambda poly:geo.clearance(wall,poly))
                clearance.append(gap)
                swept.append(bound)
                collision|=contact is not None or gap<=0.
                unknown|=miss
                continue
            contour=editable_world.box(obj)
            gap=convex_polygons_distance(body,contour)
            clearance.append(gap)
            collision|=gap<=0.
            old=self.prior.get(obj['id'])
            if old is None:
                swept.append(gap) # Introduced and validated at this instant.
            elif ((obj['x'],obj['y'],obj['yaw'])==(old['x'],old['y'],old['yaw']) and
                  not obj['speed'] and not old['speed']):
                bound,contact,miss=static(prev,s,shape,lambda poly:convex_polygons_distance(poly,contour))
                swept.append(bound)
                collision|=contact is not None
                unknown|=miss
            else:
                radius=math.hypot(obj['length'],obj['width'])/2.
                angular=radius*abs(math.remainder(obj['yaw']-old['yaw'],math.tau))
                travel=max(math.dist((obj['x'],obj['y']),(old['x'],old['y'])),
                           dt*max(abs(obj['speed']),abs(old['speed'])))+angular
                swept.append(gap-movement-travel)
        self.prior={o['id']:o.copy() for o in actors}
        if (self.case.get('clause')=='Q21.15' and self.case.get('layer')=='扩展' and
                self.case['condition']['params'].get('drop_frames')):
            from .cases.narrow_samples import capture
            sample,log=capture(self.case,self.sensor,ms,s,actors,packet)
        else:
            sample,log=self.sensor.step(ms,s,actors)
        return dict(x=s.x,y=s.y,yaw=s.yaw,speed=s.speed,acceleration=accel,yaw_rate=rate,
                    steer_deg=steer,objects=actors,road_margin=margin,clearance=min(clearance,default=None),
                    swept_road_lower_m=lower,swept_clearance_lower_m=min(swept,default=None),
                    road_contact=hit,sweep_unknown=bool(unknown),
                    collision=bool(collision or packet['ego_contacts']),observation=log,world=packet),sample

    def observe(self,context,sample,ms):
        if sample is None:
            return dict(header=header(context,'perception',ms,ms//STEP+1),objects=[],complete=False)
        objects=[]
        for o in sample.objects:
            objects.append(dict(id=str(o['id']),kind=o['kind'],pose=pose(o['x'],o['y'],o['yaw']),
                                length=o['length'],width=o['width'],
                                vx=o['speed']*math.cos(o['yaw']),vy=o['speed']*math.sin(o['yaw']),
                                dynamic=o['kind']!='static'))
        return dict(header=header(context,'perception',sample.ms,sample.ms//STEP+1,
                                  min(100,sample.expires-sample.ms)),objects=objects,complete=True)
