"""Q25.6 single physical pedestrian, two visits and one continuous identity.

No synthetic occupancy or permission is delivered. S performs the observation
and LD independently tests its configured contour against that observation.
"""
from copy import deepcopy
from math import pi

from adapter import script_actor
from formal import digest,require
from formal_native_inputs import frozen_car
from ..scenarios import STEP


def program(row,source,*,version=2):
    p=row['params']
    require(row['clause']=='Q25.6' and p['reset_on_reentry'] and p['occupancy_s'] in (.5,2,5)
            and p['safe_hold_s'] in (0,2),'区域重入条件有误')
    original=source['events']['q25_side']
    cmd=original['actions']['place']['command']
    require(cmd['kind']=='pedestrian' and cmd['width']==cmd['length']==.5 and
            source['elements']['q25_area']['distance']==3.,'侧方目标或检测范围有误')
    # The original row fixes the duration, not a trajectory. Bind both poses and
    # all motion parameters in the P2 input digest. Never replace the signed row.
    profile=dict(kind='presence',cid=digest(row),actor=deepcopy(cmd),step_ms=STEP,
                 hold_ms=round(1000*p['occupancy_s']),reentry_after_ms=750,
                 lateral_speed_mps=2.,parallel_offset_m=.5,
                 parallel_speed_mps=p['speed_limit_mps'],source='S.Q25.6.side_walk.v1')
    require(version in (1,2),'未知侧向脚本版本')
    if version==2:
        # The first engineering profile crossed towards the road at 2 m/s and
        # triggered crossing protection. Preserve it separately. The second
        # profile measures a slow step across the side detection boundary.
        profile.update(source='S.Q25.6.side_walk.v2',lateral_speed_mps=.4,reentry_after_ms=950)
    return dict(events={},elements=deepcopy(source['elements']),source_program_sha256=digest(source),
                p2_world=profile)


class Presence:
    def __init__(self,case):
        self.p=case['program']['p2_world']
        require(self.p['cid']==digest(case['condition']) and self.p['step_ms']==STEP,'重入脚本条件不匹配')
        self.first=None
        self.last=-STEP
        self.actor=None
        self.base=self.p['actor']
        self.shape=frozen_car()['envelope_m']

    def observe(self,ms,state,item):
        # An LD/LP acknowledgement cannot select the pedestrian phase.
        pass

    def _keyframe(self,elapsed,state,x):
        p=self.p
        if p['source']=='S.Q25.6.side_walk.v2':
            return self._walk(elapsed,state,x)
        dt=STEP/1000
        dy=p['lateral_speed_mps']*dt
        leave=p['hold_ms']
        again=leave+p['reentry_after_ms']
        d=elapsed-(again+leave if elapsed>=again+leave-2*STEP else leave)
        if -2*STEP<=d<=3*STEP:
            if d==-2*STEP:return ('turn_out',0.,pi/4,0.)
            return ('leaving',dy*(d//STEP+1),pi/2,p['lateral_speed_mps'] if d<3*STEP else 0.)
        if elapsed>=again+leave+4*STEP:return ('away',4*dy,pi/2,0.)
        if 4*STEP<=d<=11*STEP:
            return ('turn_back',4*dy,pi/2-(d//STEP-3)*pi/8,p['lateral_speed_mps'] if d==11*STEP else 0.)
        if 12*STEP<=d<=15*STEP:
            return ('returning',(15-d//STEP)*dy,-pi/2,p['lateral_speed_mps'] if d<15*STEP else 0.)
        if d==16*STEP:return ('turn_parallel',0.,-pi/4,0.)
        # A bounded pace alongside the measured vehicle. No future state or
        # decision is read. Lateral movement is performed only at fixed x.
        speed=max(0.,min(p['parallel_speed_mps'],state.speed+state.x+p['parallel_offset_m']-x))
        return ('parallel',0.,0.,speed)

    def _walk(self,elapsed,state,x):
        p=self.p
        speed=p['lateral_speed_mps']
        dy=speed*STEP/1000
        first=p['hold_ms']
        second=2*first+p['reentry_after_ms']
        d=elapsed-(second if elapsed>=second-4*STEP else first)
        if d==-4*STEP:return ('turn_out',0.,pi/4,0.)
        if -3*STEP<=d<=6*STEP:
            return ('leaving',dy*(d//STEP+3),pi/2,speed if d<6*STEP else 0.)
        if elapsed>=second+7*STEP:return ('away',9*dy,pi/2,0.)
        if 7*STEP<=d<=12*STEP:
            return ('turn_back',9*dy,pi/2-(d//STEP-6)*pi/6,speed if d==12*STEP else 0.)
        if 13*STEP<=d<=21*STEP:
            return ('returning',(21-d//STEP)*dy,-pi/2,speed if d<21*STEP else 0.)
        if d==22*STEP:return ('turn_parallel',0.,-pi/4,0.)
        pace=max(0.,min(p['parallel_speed_mps'],state.speed+state.x+p['parallel_offset_m']-x))
        return ('parallel',0.,0.,pace)

    def step(self,ms,state,inputs):
        require(ms==self.last+STEP,'侧方占用时钟不连续')
        self.last=ms
        p=self.p
        if self.first is None and state.x>=self.base['x']:self.first=ms
        proof=dict(source=p['source'],trigger_ms=self.first,source_ms=ms)
        if self.first is None:return [],proof,None
        elapsed=ms-self.first
        if self.actor is None:
            x=state.x+p['parallel_offset_m']
        else:
            x=self.actor['x']+(self.actor['speed']*STEP/1000 if self.actor['yaw']==0. else 0.)
        phase,dy,yaw,speed=self._keyframe(elapsed,state,x)
        y=self.base['y']+dy
        common=dict(kind=self.base['kind'],id=self.base['id'])
        if self.actor is None:
            cmd=dict(self.base,x=x,y=y,yaw=yaw,speed=speed,route=[[x,y]])
            self.actor=script_actor.apply(script_actor.validate(cmd),None,ms)
        else:
            for cmd in (dict(common,op='move',x=x,y=y,yaw=yaw),
                        dict(common,op='script',speed=speed,route=[[x,y]])):
                self.actor=script_actor.apply(script_actor.validate(cmd),self.actor,ms)
            self.actor['source_ms']=ms
        proof.update(phase=phase,object_id=str(self.actor['id']),elapsed_ms=elapsed)
        return [script_actor.public(self.actor)],proof,None
