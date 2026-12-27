"""动态交通的实车道限制和相邻帧接触核对。主车权限不从目标车运动推断。"""
import math
from types import SimpleNamespace

from adapter.adapter_core import _point_segment_distance,convex_polygons_distance
from adapter.editable_world import box,ego_box
from adapter.visibility import cut
from formal import require
from formal_curve_follow import Route
from formal_merge import offset
from formal_native_inputs import frozen_car
from representative_s03_sweep import static,motion
from representative_s04 import roads


def curve_margin(poly):
    """东北角顺时针直角弯。用两接缝裁开车体，弧内侧要查边上最近点。"""
    result=[]
    before=cut(poly,(-1.,0.,0.))
    after=cut(poly,(0.,-1.,-15.))
    if before:
        result.append(min(min(x+165.,1.5-abs(y)) for x,y in before))
    if after:
        result.append(min(min(y+175.,1.5-abs(x-15)) for x,y in after))
    arc=cut(cut(poly,(1.,0.,0.)),(0.,1.,15.))
    if arc:
        near=min(_point_segment_distance((0.,-15.),arc[i-1],v) for i,v in enumerate(arc))
        far=max(math.hypot(x,y+15.) for x,y in arc)
        result.extend((near-13.5,16.5-far))
    return min(result)


class Sweep:
    def __init__(self,row):
        self.car=frozen_car()
        self.shape=self.car['envelope_m']
        self.axis=roads.axis(row)
        self.course=roads.variant(row)
        self.row=row
        self.minimum={}
        self.contacts={}
        self.unknown=[]
        self.frames=0
        self.previous=None
        self.prior={}
        self.prior_trigger=None
        require(self.course in ('follow','curve','cross','double') and not row['params'].get('borrow'),
                '动态交通路界与独立授权待复核')

    def margin(self,poly):
        if self.course=='curve':
            return curve_margin(poly)
        lo,hi=(-10.,91.) if self.course=='cross' else (0.,200.)
        right,left=self.axis.limits
        return min(min(x-lo,hi-x,y-right,left-y) for x,y in poly)

    def check(self,t,key,record):
        distance,hit,uncertain=record
        if key not in self.minimum or distance<self.minimum[key]['lower_m']:
            self.minimum[key]=dict(lower_m=distance,ms=t)
        if hit is not None:
            self.contacts.setdefault(key,dict(ms=t,interval_start=max(0,t-50),fraction=hit))
        if uncertain:
            self.unknown.append(dict(ms=t,key=key))

    def actor_motion(self,t,before,after):
        p=self.row['params']
        radius=math.hypot(before['length'],before['width'])/2
        if self.course=='curve':
            route=Route(p['radius_m'],-1)
            def at(f):
                station=(t-50+50*f)*p['front_mps']/1000-p['front_rear_axle_to_entry_m']
                return route.actor(station,p['front_mps'],self.shape)
            speed=p['front_mps']*(1+math.hypot(self.shape['front'],self.shape['left'])/route.radius)
        elif self.row['clause']=='Q22.22' and after['script_id']==1:
            length=min(p['out_back_m']) if 'out_back_m' in p else p['shift_length_m']
            k=p['shift_m']*math.pi/(2*length)
            speed=p['speed_mps']*(math.hypot(1.,k)+radius*k*math.pi/length)
            def at(f):
                trigger=self.prior_trigger
                d=0. if trigger is None else (t-50+50*f-trigger)*p['speed_mps']/1000
                y,slope=offset(p,d)
                return dict(before,x=before['x']+.05*f*p['speed_mps'],y=y,yaw=math.atan(slope))
        else:
            distance=math.dist([before['x'],before['y']],[after['x'],after['y']])
            # 步内按上一帧的真实速度，行人在中线和终点的最后一步提前到点。
            v=abs(before['speed'])
            require(distance<=v*.05+1e-7 and
                    abs(math.remainder(after['yaw']-before['yaw'],math.tau))<1.e-7,
                    '目标位移或转角超出已核实的匀速段')
            speed=v
            def at(f):
                ratio=min(1.,v*.05*f/distance) if distance else 0.
                return dict(before,**{k:before[k]+ratio*(after[k]-before[k]) for k in ('x','y')})
        for f,actual in ((0.,before),(1.,after)):
            estimate=at(f)
            require(math.dist([estimate['x'],estimate['y']],[actual['x'],actual['y']])<1.e-7 and
                    abs(math.remainder(estimate['yaw']-actual['yaw'],math.tau))<1.e-7,
                    '目标两端姿态与独立扫掠函数不一致')
        return at,.05*speed

    def relative(self,t,pose,travel,before,after):
        actor,other=self.actor_motion(t,before,after)
        def distance(f):
            return convex_polygons_distance(ego_box(pose(f),self.shape),box(actor(f)))
        def inspect(lo,hi,a,b,depth):
            lower=max(a,b)-(travel+other)*(hi-lo)
            if min(a,b)==0.:
                return lower,lo if not a else hi,False
            if lower>0.:
                return lower,None,False
            if depth>=14:
                return lower,None,True
            middle=(lo+hi)*.5
            gap=distance(middle)
            if not gap:
                return lower,middle,False
            left=inspect(lo,middle,a,gap,depth+1)
            if left[1] is not None:
                return left
            right=inspect(middle,hi,gap,b,depth+1)
            return min(left[0],right[0]),right[1],(left[2] or right[2]) and right[1] is None
        return inspect(0.,1.,distance(0.),distance(1.),0)

    def step(self,f):
        t=f['sim_ms']
        require(t==self.frames*50,'运动帧中断')
        w=f['world']
        current=self.axis.local(SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')}))
        start=self.previous or current
        self.check(t,'boundary',static(start,current,self.shape,self.margin,boundary=True))
        if self.course=='double':
            # 主车的左借和跨线许可均为否，外路界与本车道限制分别保留。
            self.check(t,'no_borrow',static(start,current,self.shape,
                       lambda poly:1.5-max(y for x,y in poly),boundary=True))
        if self.previous:
            pose,travel=motion(self.car,start,current,f['control'])
        actors={}
        for obj in f['objects']:
            local=self.axis.local(SimpleNamespace(**obj))
            actor=dict(obj,x=local.x,y=local.y,yaw=local.yaw)
            actors[obj['id']]=actor
            key='object_'+str(obj['id'])
            if obj['id'] in self.prior:
                self.check(t,key,self.relative(t,pose,travel,self.prior[obj['id']],actor))
            else:
                require(obj['created_ms']==t,'交通实体首现时间错误')
                gap=convex_polygons_distance(ego_box(current,self.shape),box(actor))
                self.check(t,key,(gap,1. if gap==0 else None,False))
        require(len(actors)==len(f['objects']) and self.prior.keys()<=actors.keys(),'实测目标丢失或重号')
        if f['collision']:
            self.contacts.setdefault('sdk_collision',dict(ms=t))
        if w['script_contacts']:
            self.contacts.setdefault('actor_contact',dict(ms=t))
        self.prior_trigger=w.get('s04',{}).get('trigger_ms')
        self.prior,self.previous=actors,current
        self.frames+=1

    def result(self):
        require(self.frames>0,'未取得动态交通帧')
        return dict(frames=self.frames,intervals=self.frames-1,minimum=self.minimum,
                    contacts=self.contacts,unresolved=self.unknown)
