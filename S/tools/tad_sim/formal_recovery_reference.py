"""Q27 比较输入和执行前提。未连接 ROS，也不发确认或复位。"""
import ast
import math

from adapter.tracker_core import LeaseGate, fresh
from formal import digest, require


def contract(path):
    nodes = [ast.dump(n) for n in ast.parse(path.read_bytes()).body if getattr(n,'name',None) in ('fresh','LeaseGate')]
    require(len(nodes)==2,'租约定义')
    return digest(nodes)


def lease_reference():
    gate = LeaseGate(1,'a')
    rows = []

    def sample(epoch,task,seq,stamp,sim,wall,expected):
        received = gate.receive(epoch,task,seq,True,stamp,sim,wall)
        valid = gate.valid(sim,wall)
        actual = (received,valid,gate.closed,gate.confirming_renewal)
        require(actual==expected,'租约接收与执行权限不符')
        rows.append(dict(epoch=epoch,task=task,sequence=seq,stamp=stamp,sim=sim,wall=wall,
                         received=received,valid=valid,closed=gate.closed,reason=gate.last_receipt_reason,
                         confirming=gate.confirming_renewal))

    enabled = (True,True,False,False)
    denied = (False,False,False,False)
    sample(1,'a',1,0,0,0,enabled)
    require(fresh(0,0,.5,.5) and not gate.valid(.1,.501),'墙钟边界')
    sample(1,'a',2,.1,.1,.55,(True,False,False,True))
    sample(1,'a',3,.2,.2,.65,enabled)
    require(not gate.valid(.75,1.05) and gate.closed,'仿真时间过期')
    sample(1,'a',4,.8,.8,1.1,(True,False,True,False))
    gate.reset(2,'b')
    sample(1,'b',5,.9,.9,1.35,denied)
    sample(2,'a',6,.9,.9,1.35,denied)
    sample(2,'b',7,.3,.9,1.35,denied)
    sample(2,'b',8,.9,.9,1.35,enabled)
    sample(2,'b',8,1.,1.,1.45,(False,True,False,False))
    return rows


def freshness():
    result = []
    for sim,wall in [(500,500),(501,500),(500,501),(-50,0)]:
        ok = fresh(0,0,sim/1000,wall/1000)
        require(ok==(sim==wall==500),'轨迹和状态时效边界')
        result.append(dict(sim_age_ms=sim,wall_age_ms=wall,fresh=ok))
    return result


def stops(frames):
    starts = [None,None]
    values = [[],[]]
    last = -50
    for frame in frames:
        t = frame['sim_ms']
        require(t==last+50 and math.isfinite(frame['speed']),'运动样本缺失或跳步')
        last = t
        for i,limit in enumerate((.05,.005)):
            if abs(frame['speed'])>limit:
                starts[i] = None
            elif starts[i] is None:
                starts[i] = t
            elif t-starts[i]==1000:
                values[i].append(t)
    require(last>=0,'缺少运动记录')
    return dict(frames=last//50+1,plan_ms=values[0],strict_speed_only_ms=values[1])


def switch(x):
    inside = 180<=x<210
    return dict(x=x,inside=inside,desired='室内' if inside else '室外',
                reference_code=0 if inside else 2)
