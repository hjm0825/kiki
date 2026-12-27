"""Q22.24–25 有缺证的参考状态机。没有可签发入口，计时与真实通行权分开。"""
import math

from adapter import script_actor
from adapter.editable_world import box
from formal import require
from formal_visibility_wait import Exposure
from representative_s04_map import axis


def _body(car):
    dims = car['dimensions']
    return dict(kind='vehicle',length=dims['length_m'],width=dims['width_m'],height=dims['height_m'])


class Restricted:
    """遮挡只使用真实 T100 外廓。叉车、信号、探行起点缺证时不生成替代动作。"""
    def __init__(self,row,car):
        self.p = p = row['params']
        self.axis = axis(row)
        self.car = car
        self.previous = self.trigger = self.meter = self.sample = None
        self.visit = 1
        self.approached = self.exited = self.via = False
        self.low = self.confirmed = self.release = self.clear = self.crossed = None
        self.early = False
        self.occupied = self.screen = None
        x = self.axis.crossing
        if row['clause']=='Q22.24':
            self.screen = dict(_body(car),id=24,x=x-4.,y=2.5,yaw=0.,speed=0.)
            require(min(y for a,y in box(self.screen))>1.5,'仓库出口遮挡车侵入车道')
        elif p.get('restriction') in ('行人占用','主路优先车占用'):
            body = (dict(kind='pedestrian',length=.5,width=.5,height=1.7)
                    if p['restriction']=='行人占用' else _body(car))
            cmd = dict(body,op='add',id=25,x=x,y=0.,yaw=math.pi/2,speed=0.,route=[[x,4.5]])
            self.occupied = script_actor.apply(script_actor.validate(cmd),None,0)

    def probe(self,ms,pose,*,event,stopped,insufficient,blocked):
        """仅用于验证对照。上游必须提供起始事件及已核验的停车余量结论。"""
        require(self.screen and 'visibility' not in self.p and event and self.sample is None and
                all(type(v) is bool for v in (stopped,insufficient,blocked)),'探行依据缺失或重复')
        identity = ('Ego_001',event)
        if not self.meter:
            c = self.p['comparison']
            self.meter = Exposure(*identity,c['max_m'],c['wait_s']*1000)
        point = (pose.x,pose.y,pose.yaw)
        data = self.meter.observe(identity,ms,point,stopped=stopped,insufficient=insufficient,blocked=blocked)
        self.sample = ms,point,data

    def _warehouse(self,ms,pose,head):
        p = self.p
        gap = self.axis.crossing-head
        sample = None
        if self.meter:
            require(self.sample and self.sample[:2]==(ms,(pose.x,pose.y,pose.yaw)),'探行实驶证据断帧')
            sample,self.sample = self.sample[2],None
        if self.trigger is None:
            if 'trigger_gap_m' in p:
                if self.previous is not None and self.previous>p['trigger_gap_m']>=gap:
                    self.trigger = ms
            elif sample and 'probe_m' in p and sample['travel_m']>=p['probe_m']-1e-9:
                self.trigger = ms
        self.previous = gap
        requested = p.get('event','叉车进入') if self.trigger is not None else None
        return [self.screen],dict(gap_m=gap,trigger_ms=self.trigger,reference_request=requested,
                                  probe=sample,confirmed_input=False),None

    def _junction(self,ms,pose,head):
        p,a = self.p,self.axis
        holds = p['holds_s'] if 'holds_s' in p else [p['forced_stop_s']]
        gap = a.stop_line-head
        forward = abs(pose.y)<1.5 and math.cos(pose.yaw)>.9
        if self.visit<len(holds):
            if self.crossed is not None and forward and pose.x>a.crossing+3:
                self.exited = True
            if self.exited and math.hypot(pose.x-42,pose.y+12)<1 and math.cos(pose.yaw)<-.9:
                self.via = True
            if self.via and forward and gap>2:
                self.visit += 1
                self.approached = False
                self.low = self.confirmed = self.release = self.crossed = None
                self.early = False
        if forward and gap>0 and pose.speed>.05:
            self.approached = True
        hold = 1000*holds[self.visit-1]
        if self.release is None and self.crossed is None:
            if forward and self.approached and 0<=gap<=2 and abs(pose.speed)<=.05:
                if self.low is None:
                    self.low = ms
                if self.confirmed is None and ms-self.low>=1000:
                    self.confirmed = ms
            else:
                self.low = self.confirmed = None
            if self.confirmed is not None and ms-self.confirmed>=hold+p.get('release_delay_s',0)*1000:
                self.release = ms
        if self.occupied:
            self.occupied = script_actor.advance(self.occupied,ms)
            if ms==self.release:
                cmd = dict(op='script',kind=self.occupied['kind'],id=25,speed=1.)
                self.occupied = script_actor.apply(script_actor.validate(cmd),self.occupied,ms)
            if self.clear is None and min(y for x,y in box(self.occupied))>1.5:
                self.clear = ms
        pending = []
        if hold and (self.confirmed is None or ms<self.confirmed+hold):
            pending.append('强停计时')
        if 'restriction' in p and self.clear is None:
            pending.append(p['restriction'])
        if forward and gap<0 and self.crossed is None:
            self.crossed,self.early = ms,bool(pending)
        proof = dict(visit=self.visit,gap_m=gap,low_ms=self.low,confirmed_ms=self.confirmed,hold_ms=hold,
                     release_request_ms=self.release,cleared_ms=self.clear,pending=pending,
                     crossed_ms=self.crossed,early_crossing=self.early,confirmed_input=False)
        return [script_actor.public(self.occupied)] if self.occupied else [],proof,None

    def step(self,ms,pose,head):
        if self.screen:
            return self._warehouse(ms,pose,head)
        return self._junction(ms,pose,head)
