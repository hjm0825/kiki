"""Q21 横穿与突发阻塞的位姿驱动候选。仅供隔离世界和接收端对照，不注册通用事件。"""
import math
from types import SimpleNamespace

from adapter.adapter_core import Pose2D
from adapter.editable_world import validate,ego_box
from adapter.scene_events import Engine
from formal import digest,require
import formal_crossing as crossing
import formal_narrow_block as block
from formal_native_inputs import frozen_car


def source(row,shape):
    frozen_car(shape)
    if block.matches(row):
        return block.reference(row,shape,Pose2D(200.,370.,0.))
    require(crossing.matches(row) and row['params']['pedestrian'] is not None,'无动态姿态事件')
    return crossing.inputs(row,shape)


class PoseEvent(Engine):
    def __init__(self,row,shape,cfg):
        expected = source(row,shape)
        require(digest(cfg)==digest(expected),'冻结脚本、标线或实体不符')
        self.row,self.shape,self.walls = row,shape,expected['barriers']
        self.block = block.matches(row)
        self.record = None
        self.current = self.prior = None
        super().__init__(expected['draft']['events'],validate_command=validate)

    def feed(self,t,pose):
        require(type(t) is int and t==(0 if self.last is None else self.last+50)
                and (self.current is None or self.current.t==self.last),'位姿错帧或重复')
        require(all(math.isfinite(v) for v in (pose.x,pose.y,pose.yaw,pose.speed))
                and all(367<=y<=373 for _,y in ego_box(pose,self.shape)),'位姿或路界不符')
        self.prior,self.current = self.current,SimpleNamespace(t=t,x=pose.x,y=pose.y,yaw=pose.yaw,speed=pose.speed)

    def step(self,ms,actors,*args,**kwargs):
        p = self.current
        require(p is not None and ms==p.t and actors['ego']==dict(x=p.x,y=p.y,speed=p.speed),
                '事件未取得同帧位姿')
        return super().step(ms,actors,*args,**kwargs)

    def evaluate(self,c,key,occurrence):
        if key==('q21_cross',):
            threshold = self.row['params']['pedestrian']['front_gap_m']
            return self.prior is not None and (crossing.gap(self.current,self.shape)<=threshold
                                               <crossing.gap(self.prior,self.shape))
        if key==('q21_block',):
            return self.prior is not None and self.prior.x<200.<=self.current.x
        return super().evaluate(c,key,occurrence)

    def trigger(self,key,event,original):
        if key in ('q21_block','q21_cross'):
            require(self.record is None and original is None and self.prior,'不允许重复或基准替代')
            p = self.current
            data = dict(ms=p.t,event=key,pose=[p.x,p.y,p.yaw])
            if key=='q21_block':
                cmd = block.placement(self.row,self.shape,p)
                data.update(block.projection(self.row,self.shape,p,cmd,self.walls))
                action = dict(event['actions']['add'],command=validate(cmd))
                event = dict(event,actions=dict(add=action))
            else:
                data.update(gap_m=crossing.gap(p,self.shape),before_m=crossing.gap(self.prior,self.shape),
                            target_m=self.row['params']['pedestrian']['front_gap_m'])
            self.record = data
        return super().trigger(key,event,original)
