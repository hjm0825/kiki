"""Q22.24–25 只读参考计时。监测实驶、停稳与未解除约束，不发控制或确认。"""
import math

from formal import require


class Exposure:
    """同一车辆、同一遮挡事件一个实例。目标换号和重规划不会生成新的额度。"""
    def __init__(self,vehicle,event,cap,wait_ms):
        require(vehicle and event and cap>0 and wait_ms>0,'遮挡事件标识或参考限制')
        self.identity = vehicle,event
        self.cap,self.wait_ms = cap,wait_ms
        self.travel = 0.
        self.previous = None
        self.stopped = self.locked = None

    def observe(self,identity,t,pose,*,stopped,insufficient,blocked):
        require(identity==self.identity and all(math.isfinite(v) for v in pose),'遮挡身份或里程不明')
        if self.previous:
            when,prior = self.previous
            require(t-when==50 or (t==when and pose==prior),'遮挡计时跳帧或冻结时位姿变化')
            chord = math.dist(pose[:2],prior[:2])
            half = abs(math.remainder(pose[2]-prior[2],math.tau))/2
            self.travel += chord*(half/math.sin(half) if half else 1.)
            require(self.stopped is None or chord<1e-9,'到限确认停稳后仍移动')
        self.previous = t,pose
        remaining = self.cap-self.travel
        require(remaining>=-1e-8,'超过探行参考额度')
        if self.stopped is None and blocked and stopped and (remaining<=1e-8 or insufficient):
            self.stopped = t
        if self.locked is None and blocked and self.stopped is not None and t-self.stopped>=self.wait_ms:
            self.locked = t
        return dict(travel_m=self.travel,remaining_m=remaining,stopped_ms=self.stopped,
                    timeout_ms=self.locked,occluded=blocked)


class StopWatch:
    """仅量测单次访问的到达停稳计时，不把计时结束当作路权许可。"""
    def __init__(self):
        self.starts = {}
        self.holds = {}
        self.last = -1

    def observe(self,t,visit,hold_ms,*,at_line,confirmed,restrictions,crossed=False):
        require(t>=self.last and visit and hold_ms>=0 and self.holds.setdefault(visit,hold_ms)==hold_ms,
                '访问时钟或强停配置漂移')
        self.last = t
        if at_line and confirmed:
            self.starts.setdefault(visit,t)
        start = self.starts.get(visit)
        pending = list(restrictions)
        if hold_ms and (start is None or t-start<hold_ms):
            pending.append('强停计时')
        return dict(start_ms=start,pending=pending,early_crossing=bool(crossed and pending))
