"""S04 actor choreography. Times are actual S clock readings, local axes follow the ego road."""
import math

from adapter import script_actor
from adapter import editable_world as world
from formal import digest, require
from formal_curve_follow import Route
from formal_merge import Merge
from formal_native_inputs import frozen_car
from formal_overtake import Trial,projected
from representative_s04_map import Axis
from representative_s04_world import _local_to_map


def _dimensions(vehicle,kind='vehicle'):
    if kind=='pedestrian':
        return dict(kind=kind,length=.5,width=.5,height=1.7)
    d=vehicle['dimensions']
    return dict(kind=kind,length=d['length_m'],width=d['width_m'],height=d['height_m'])


def _actor(body,ident,x,y,yaw,end,ms=0):
    cmd=dict(body,op='add',id=ident,x=x,y=y,yaw=yaw,speed=0.,route=[[x,end]])
    return script_actor.apply(script_actor.validate(cmd),None,ms)


def _move(actor,ms,speed,**updates):
    cmd=dict(op='script',kind=actor['kind'],id=actor['script_id'],speed=speed,**updates)
    return script_actor.apply(script_actor.validate(cmd),actor,ms)


class Cross:
    def __init__(self,p,a,car):
        self.p=p
        start,target=p['offset_m']
        require(abs(start)==4.5 and start==-target and p['actor'] in ('车辆','行人') and
                not p['forced_stop'] and not p['occlusion'],'无效的横穿输入或缺独立车型')
        kind='pedestrian' if p['actor']=='行人' else 'vehicle'
        self.actor=_actor(_dimensions(car,kind),23,a.crossing,start,math.copysign(math.pi/2,target),
                          0. if 'center_hold_s' in p else target)
        self.prior=self.fired=self.low=self.moved=self.done=None

    def step(self,ms,head):
        p=self.p
        self.actor=o=script_actor.advance(self.actor,ms)
        gap=o['x']-head
        if self.fired is None and self.prior is not None and self.prior>p['trigger_gap_m']>=gap:
            self.fired=ms
            self.actor=_move(o,ms,p['speed_mps'])
        self.prior=gap
        fault=None
        if o['y']==0. and not o['speed'] and self.low is None and 'center_hold_s' in p:
            self.low=ms
        if self.low is not None:
            if ms-self.low==p['center_hold_s']*1000:
                self.moved=ms
                self.actor=_move(o,ms,p['speed_mps'],route=[[o['x'],p['offset_m'][1]]])
            if 'drop_s' in p and ms-self.low==p['drop_after_stop_s']*1000:
                fault=dict(op='perception',action='perturb',ego='Ego_001',target_id=o['id'],
                           frames=round(20*p['drop_s']),values=dict(miss_rate=1.))
        if self.done is None and o['y']==p['offset_m'][1] and not o['speed']:
            self.done=ms
        return [script_actor.public(self.actor)],dict(trigger_ms=self.fired,gap_m=gap,
             stopped_ms=self.low,resume_ms=self.moved,finished_ms=self.done),fault


class Junction:
    """Measure each actual visit separately. A timer requests a release, never proves receipt."""
    def __init__(self,p,a,car):
        self.p=p
        self.a=a
        self.holds=p['holds_s'] if 'holds_s' in p else [p['forced_stop_s']]
        self.visit=1
        self.hist=[]
        self.saw_exit=self.passed_via=False
        self.clear=self.occupant=None
        self._start()
        if p.get('restriction') in ('行人占用','主路优先车占用'):
            kind='pedestrian' if p['restriction']=='行人占用' else 'vehicle'
            self.occupant=_actor(_dimensions(car,kind),25,a.crossing,0.,math.pi/2,4.5)

    def _start(self):
        self.approach=self.early=False
        self.low=self.confirmed=self.release=self.crossed=None
        offset=66. if self.p.get('route')=='普通路口接出口' and self.visit==2 else 0.
        self.line=self.a.stop_line+offset
        self.cross=self.a.crossing+offset

    def step(self,ms,pose,head):
        p=self.p
        forward=abs(pose.y)<1.5 and math.cos(pose.yaw)>.9
        if self.visit<len(self.holds) and self.crossed is not None:
            if forward and pose.x>self.cross+3.:
                self.saw_exit=True
            if self.saw_exit and math.hypot(pose.x-42.,pose.y+12.)<1. and math.cos(pose.yaw)<-.9:
                self.passed_via=True
            if forward and ((self.passed_via and self.line-head>2.) or
                            (self.saw_exit and p['route']=='普通路口接出口')):
                self.hist.append(dict(visit=self.visit,crossed_ms=self.crossed,early=self.early,
                                      confirmed_ms=self.confirmed,release_ms=self.release))
                self.visit+=1
                self._start()
        gap=self.line-head
        hold=1000*self.holds[self.visit-1]
        if forward and gap>0. and pose.speed>.05:
            self.approach=True
        if self.release is None and self.crossed is None:
            if forward and self.approach and 0.<=gap<=2. and abs(pose.speed)<=.05:
                if self.low is None: self.low=ms
                if self.confirmed is None and ms-self.low>=1000: self.confirmed=ms
            else:
                self.low=self.confirmed=None
            if self.confirmed is not None and ms-self.confirmed>=hold+p.get('release_delay_s',0)*1000:
                self.release=ms
        if self.occupant:
            self.occupant=script_actor.advance(self.occupant,ms)
            if self.release==ms:
                self.occupant=_move(self.occupant,ms,1.)
            if self.clear is None and min(y for x,y in world.box(self.occupant))>1.5:
                self.clear=ms
        signal={}
        if p.get('junction')=='受控':
            red=p.get('restriction')=='红转绿' and self.release is None
            signal=dict(signal='red' if red else 'green',signal_ms=ms,signal_source='S.Q22.25.controlled')
            if not red and self.clear is None: self.clear=ms
        pending=[]
        if hold and (self.confirmed is None or ms-self.confirmed<hold): pending.append('强停计时')
        if 'restriction' in p and self.clear is None: pending.append(p['restriction'])
        if self.crossed is None and forward and gap<0.:
            self.crossed,self.early=ms,bool(pending)
        proof=dict(visit=self.visit,prior_visits=list(self.hist),gap_m=gap,low_ms=self.low,
                   confirmed_ms=self.confirmed,hold_ms=hold,release_request_ms=self.release,
                   cleared_ms=self.clear,pending=pending,crossed_ms=self.crossed,early_crossing=self.early,
                   trigger_ms=self.confirmed if hold or 'restriction' in p else self.crossed,**signal)
        return [script_actor.public(self.occupant)] if self.occupant else [],proof,None


class Warehouse:
    """Only a measured business observation may start probing. No substitute forklift."""
    def __init__(self,p,a,car):
        self.p=p
        self.a=a
        self.body=_dimensions(car)
        side=1 if p['occlusion']=='左' else -1
        self.x,self.y=a.crossing-4.,side*2.5
        self.screen=_actor(self.body,24,self.x,self.y,0.,self.y)
        require(min(side*y for x,y in world.box(self.screen))>1.5,'遮挡对象进入车道')
        self.previous=self.event=self.fired=self.low=self.cleared=self.proof=self.trip=None
        self.distance=0.
        self.gaps=[]

    def observe(self,ms,pose,item):
        if item['op']!='occlusion' or item['status']!='applied': return
        e=item['evidence']
        if not e.get('probe_active') and self.event is None: return
        require(all(type(e.get(k)) is bool for k in ('stopped','insufficient','blocked','probe_active'))
                and e.get('event') and self.event in (None,e['event']),'探行证据缺失或同事件标记漂移')
        self.event=e['event']
        if self.previous is not None:
            then,last=self.previous
            require(ms>then,'探行同一时刻重复回执')
            if ms-then!=50: self.gaps.append([then,ms])
            else:
                d=math.dist((pose.x,pose.y),(last.x,last.y))
                half=abs(math.remainder(pose.yaw-last.yaw,math.tau))/2
                self.distance+=d*(half/math.sin(half) if half else 1.)
        self.previous=(ms,pose)
        cap=self.p['comparison']['max_m']
        # LP reserves the distance for braking and its terminal tolerance.
        # The physical maximum is never a target for the script. Count a spent
        # budget only on a fresh, internally consistent, measured stop receipt.
        from ..scenarios import vehicle
        rate=min(.1,self.p['comparison']['suggest_mps'])
        # core/lp/{motion.hpp,motion.cpp,checks.hpp}, MotionConfig defaults.
        floor=.08+.20*rate+rate*rate/(2.*vehicle()['brake_mps2'])
        used,left=e.get('travel_m'),e.get('remaining_m')
        identity=(item.get('source_ms')==ms and e.get('source_ns')==ms*1000000)
        valid=(not self.gaps and identity and all(type(v) in (int,float) and math.isfinite(v)
                and 0<=v<=cap for v in (used,left)) and self.distance<=cap and
                abs(used-self.distance)<=1.e-7 and abs(used+left-cap)<=1.e-7)
        spent=(valid and e['insufficient'] and left<=floor+1.e-9 and
               e.get('motion_reason')=='creep_limit')
        if (spent and not e['probe_active'] and e['blocked'] and e['stopped']
                and abs(pose.speed)<=.05 and self.low is None):
            self.low=ms
        if (not self.gaps and self.fired is None and 'probe_m' in self.p
                and self.distance>=self.p['probe_m']-1.e-9):
            self.fired=ms
        self.proof=dict(probe_m=self.distance,cap_m=cap,overshoot_m=max(0.,self.distance-cap),
                        stopped_ms=self.low,source_ms=ms,gaps=list(self.gaps),event=self.event,
                        matched_budget=valid,spent=spent,reported_m=used,remaining_m=left,
                        minimum_step_m=floor,reason=e.get('motion_reason'),
                        waiting_since_ms=self.low,wait_ms=self.p['comparison']['wait_s']*1000)

    def step(self,ms,head,inputs):
        p=self.p
        # Once the measured budget stop is confirmed, a latched NAV interlock
        # may suppress LP. It must not suppress a subsequent physical clearance.
        if self.low is None and self.previous is not None and ms-self.previous[0]>50 and not self.gaps:
            self.gaps.append([self.previous[0],ms])
        fault=None
        if self.screen:
            self.screen=script_actor.advance(self.screen,ms)
            if self.fired is not None and ms==self.fired+50:
                if p.get('event')=='遮挡目标换号':
                    self.screen=_actor(self.body,26,self.x,self.y,0.,self.y,ms)
                if p.get('event')=='丢失一帧观测':
                    fault=dict(op='perception',action='perturb',ego='Ego_001',target_id=self.screen['id'],
                               frames=1,values=dict(miss_rate=1.))
            if (not self.gaps and self.low is not None and p.get('clear_delay_s') is not None
                    and ms==self.low+1000*p['clear_delay_s']):
                self.screen=None
                self.cleared=ms
        probe=inputs.get('probe') if inputs else None
        allowed=None
        if probe is not None:
            require(probe.get('source_ms')==ms and probe.get('source') and
                    type(probe.get('permitted')) is bool,'缺少探行许可来源或时刻')
            allowed=probe['permitted']
        proof=dict(screen_id=self.screen['id'] if self.screen else None,trigger_ms=self.fired,
                   gap_m=self.a.crossing-head,probe_permitted=allowed,
                   probe_source=probe['source'] if probe else None,probe_ms=ms if probe else None,
                   probe=self.proof,missing_intervals=list(self.gaps),cleared_ms=self.cleared,
                   requested_event=p.get('event') if self.fired is not None else None)
        if self.fired is not None and ms==self.fired+50 and not self.gaps:
            action={'同一事件重入':'reenter','重规划':'replan','暂停再恢复':'pause'}.get(p.get('event'))
            if action:
                # Measured displacement at the previous sample starts a single
                # request. A request never confirms execution or replenishes credit.
                proof['probe_action']=dict(id=f'warehouse/{self.event}/{ms}/{action}',
                                           source_ms=ms,action=action)
        return [script_actor.public(self.screen)] if self.screen else [],proof,fault


class Traffic:
    def __init__(self,case):
        row=case['condition']
        script=case['program']['p2_world']
        require(script['cid']==digest(row),'Q22 条件摘要不符')
        from .dynamic import requires_forklift
        require(not requires_forklift(row['params']),'缺叉车类别、包络与独立实收，禁止以普通车辆承载')
        self.axis=Axis(**script['axis'])
        self.car=car=frozen_car()
        self.shape=car['envelope_m']
        self.p=p=row['params']
        self.cid=case['cid']
        self.rejection=None
        self.actor={'Q22.7':lambda:Route(p['radius_m'],int(p['angle_deg']/90)),
                    'Q22.22':lambda:Merge(p,car),'Q22.23':lambda:Cross(p,self.axis,car),
                    'Q22.24':lambda:Warehouse(p,self.axis,car),'Q22.25':lambda:Junction(p,self.axis,car)
                    }.get(row['clause'],lambda:Trial(row,car))()

    def observe(self,ms,state,item):
        if isinstance(self.actor,Warehouse): self.actor.observe(ms,self.axis.local(state),item)

    def step(self,ms,state,inputs):
        pose=self.axis.local(state)
        head=max(x for x,y in world.ego_box(pose,self.shape))
        s,p=self.actor,self.p
        fault=None
        if isinstance(s,Route):
            v=p['front_mps']
            station=-p['front_rear_axle_to_entry_m']+v*ms/1000
            items=[s.actor(station,v,self.shape)]
            proof=dict(station_m=station,**s.measure(pose,s.pose(station),self.shape))
        elif isinstance(s,Merge):
            items=s.step(ms,pose)
            proof=dict(trigger_ms=s.start,trigger_gap_m=s.gap,
                       gap_m=min(x for x,y in world.box(items[0]))-head)
        elif isinstance(s,Trial):
            try:
                values=s.step(ms,pose)
            except ValueError as exc:
                if not ms or '投放冲突或超界' not in str(exc) or self.rejection: raise
                self.rejection=dict(ms=ms,reason=str(exc),phase=s.phase)
                s.phase=None
                s.before=projected(pose,s.live[1],self.shape)
                values={k:script_actor.public(v) for k,v in s.live.items()}
            items=list(values.values())
            proof=dict(trigger_ms=s.trigger,projected=s.before,rejected=self.rejection)
        elif isinstance(s,Cross):
            items,proof,fault=s.step(ms,head)
        elif isinstance(s,Junction):
            items,proof,fault=s.step(ms,pose,head)
        else:
            items,proof,fault=s.step(ms,head,inputs)
        public=[_local_to_map(self.axis,x,ms,self.car) for x in items]
        return public,dict(proof,cid=self.cid),fault
