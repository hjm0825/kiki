"""Q21 当帧触发器。同一运行的世界、接收和回放各持有独立实例。"""
from copy import deepcopy
from functools import lru_cache
from math import isfinite, pi
from types import SimpleNamespace

from adapter import script_actor
from adapter.editable_world import box, ego_box, object_id
from formal import digest, require
import formal_crossing as crossing
import formal_meeting as meeting
import formal_narrow_block as block
from formal_native_inputs import frozen_car
from formal_narrow import ORIGIN
import formal_wall_gap as wall

X,Y = ORIGIN
REVERSE = dict(op='script', kind='vehicle', id=21, speed=-1., route=[[X+98.,Y]])


@lru_cache(maxsize=1)
def _dimensions():
    dims = frozen_car()['dimensions']
    return tuple(dims[k+'_m'] for k in ('length','width','height'))


def advance_reverse(old, ms, segments=None):
    """限定 1564 组的现场脚本。保持车头朝向和速度符号，末步按实际到点比例分段。"""
    require(old['source'] == 'S' and old['kind'] == 'vehicle' and old['script_id'] == 21
            and old['id'] == script_actor.BASE['vehicle']+21 and old['created_ms'] == 0
            and (old['length'],old['width'],old['height'])==_dimensions()
            and old['yaw'] == pi and old['y'] == Y and old['speed'] == -1. and old['route'] == REVERSE['route']
            and X+40 < old['x'] < X+98 and ms == old['source_ms']+50, '倒退脚本身份、方向、端点或步长')
    distance = X+98.-old['x']
    fraction = min(1.,distance/.05)
    reached = distance <= .05+1e-9
    if segments is not None:
        segments.append((0.,fraction,old['x'],Y,pi,.05,0.))
        if fraction < 1.:
            segments.append((fraction,1.,X+98.,Y,pi,0.,0.))
    if reached:
        return dict(old,source_ms=ms,x=X+98.,speed=0.,route=[])
    return dict(old,source_ms=ms,x=old['x']+.05)


class Runtime:
    """step 返回本帧触发依据、至多一条实际动作，不能把下发视为已执行。"""

    def __init__(self, row):
        from representative_s03 import first, inputs, trigger
        self.number = first(row)
        self.row = deepcopy(row)
        self.spec = trigger(row)
        self.case = row['cases'][0]
        self.car = frozen_car()
        self.shape = self.car['envelope_m']
        self.barriers = inputs(row)['barriers']
        self.last = -50
        self.previous = None
        self.actor = self.spawn = self.placed = None
        self.fired = self.hold = self.stopped = self.reversed = None
        self.low = self.confirmed = self.cleared = None
        self.restarts = 0
        if self.number == 1516:
            events = crossing.inputs(self.row,self.shape)['draft']['events']
            self.spawn = events['q21_wait']['actions']['place']['command']
            self.walk = events['q21_cross']['actions']
        elif self.case.startswith('S03-08-'):
            _,self.spawn = meeting.inputs(self.row,self.car)
            if self.number == 1555:
                # 离开窄段且尾部净退出后，朝自身右侧避开主车。开局在通道中等待进入观察范围。
                # 斜行末端的横向半投影超过 1 m，右移 2 m 会越过路界。保留 1.8 m 让行量。
                self.spawn.update(speed=0., route=[[X+38.,Y],[X+32.,Y+1.8],[X+4.,Y+1.8]])
        elif self.number == 1762:
            self.drop = wall.inputs(self.row)['draft']['events']['q21_wall']['actions']['drop']['command']

    @classmethod
    def from_spec(cls, spec, shape):
        from representative_s03 import by_cid
        require(type(spec.get('first')) is int, '窄通道触发器组首')
        current = cls(by_cid(spec['cid']))
        require(current.spec is not None and digest(spec) == digest(current.spec)
                and digest(shape) == digest(current.shape), '窄通道触发器版本、车辆或条件漂移')
        return current

    def validates_reverse(self, command):
        return (self.number == 1564 and self.reversed is not None and self.reversed == self.last
                and digest(command) == digest(REVERSE))

    def _check_world(self, ms, objects):
        # 对照操作前的逐帧世界。初始墙体与临时脚本同在零帧按次序创建。
        if objects is None:
            return
        expected = {}
        if ms:
            for entry in self.barriers:
                cmd = entry['command']
                expected[object_id(cmd)] = cmd,0
        if self.placed and self.cleared is None:
            expected[object_id(self.placed)] = self.placed,self.fired
        current = {obj['id']:obj for obj in objects}
        require(len(current) == len(objects), '窄通道实体重号')
        if self.actor:
            require(current.pop(self.actor['id'],None) == script_actor.public(self.actor), '对向车或行人实测漂移')
        require(current.keys() == expected.keys(), '窄通道新增或缺失实体')
        for key,(cmd,created) in expected.items():
            item = current[key]
            require(item['kind'] == 'static' and item['source'] == 'S' and item['speed'] == 0
                    and item['created_ms'] == created and all(item[k] == cmd[k] for k in
                    ('x','y','yaw','length','width','height')), '窄通道静物身份、位置或代次')

    def step(self, ms, pose, objects=None, dispatch_ms=None):
        require(type(ms) is int and ms == self.last+50 and all(isfinite(v) for v in
                (pose.x,pose.y,pose.yaw,pose.speed)), '窄通道时钟、位置或速度')
        if self.actor:
            advance = advance_reverse if self.actor['speed'] < 0 else script_actor.advance
            self.actor = advance(self.actor, ms)
        self._check_world(ms,objects)
        prev = self.previous
        self.previous = p = SimpleNamespace(x=pose.x,y=pose.y,yaw=pose.yaw,speed=pose.speed)
        self.last = ms
        if not self.spec:
            return None,None
        front = max(x for x,y in ego_box(p,self.shape))
        proof = dict(ms=ms, case=self.case, front_m=front-X, axle_m=p.x-X, dispatch_ms=dispatch_ms)
        action = None

        def issue(tag, command, target=None):
            nonlocal action
            require(action is None, '同一仿真步重复动作')
            cmd = deepcopy(command)
            if 'kind' in cmd:
                if not self.validates_reverse(cmd):
                    script_actor.validate(cmd)
                self.actor = script_actor.apply(cmd,self.actor,ms)
            action = dict(at_ms=ms,event='s03_'+tag,command=cmd,target_created_ms=target)

        if not ms and self.spawn:
            issue('place',self.spawn)
        elif self.number == 1516:
            actual = crossing.gap(p,self.shape)
            before = crossing.gap(prev,self.shape)
            wanted = self.row['params']['pedestrian']['front_gap_m']
            proof.update(gap_m=actual,before_m=before,target_m=wanted)
            if self.fired is None and actual <= wanted < before:
                self.fired = ms
                issue('cross',self.walk['start']['command'],0)
            elif self.fired is not None and self.hold is None and self.actor['speed'] == 0:
                require(self.actor['y'] == Y, '横穿未在中线停稳')
                self.hold = ms
            elif self.hold is not None and ms == self.hold+5000:
                require(self.actor['y'] == Y and self.actor['speed'] == 0, '行人等待中发生位移')
                issue('resume',self.walk['resume']['command'],0)
        elif self.case.startswith('S03-08-'):
            self._meeting(ms,prev,p,front,proof,issue)
        elif prev and self.fired is None and prev.x < X+50. <= p.x:
            self.fired = ms
            if self.number == 1762:
                issue('wall_drop',self.drop)
            else:
                self.placed = block.placement(self.row,self.shape,p)
                proof['placement'] = block.projection(self.row,self.shape,p,self.placed,self.barriers)
                issue('block',self.placed)
        if self.placed and self.cleared is None:
            if abs(p.speed) > .05:
                self.restarts += int(self.low is not None)
                self.low = self.confirmed = None
            elif self.low is None:
                self.low = ms
            elif ms == self.low+1000:
                self.confirmed = ms
            if self.number == 1789 and self.confirmed is not None and ms == self.confirmed+5000:
                self.cleared = ms
                issue('clear', dict(op='remove',id=self.placed['id']), self.fired)
        proof.update(fired_ms=self.fired, hold_ms=self.hold, script_stop_ms=self.stopped,
                     reverse_ms=self.reversed, low_ms=self.low, confirmed_ms=self.confirmed,
                     resets=self.restarts, clear_ms=self.cleared)
        return proof,action

    def _meeting(self, ms, prev, p, front, proof, issue):
        def change(tag, speed):
            issue(tag,dict(op='script',kind='vehicle',id=21,speed=speed),0)
        other = self.actor
        ox,oy = zip(*box(other))
        xs,ys = zip(*ego_box(p,self.shape))
        before = max(x for x,y in ego_box(prev,self.shape))
        gap = min(ox)-front
        side = max(min(oy)-max(ys),min(ys)-max(oy))
        proof.update(opposing_gap_m=gap, lateral_gap_m=side, other_front_m=min(ox)-X)
        if self.number == 1558:
            # 入口外持续靠边等待，主车实际进入才满足该条件。
            if self.fired is None and before < X+40 <= front:
                self.fired = ms
            return
        if self.fired is None:
            if self.number == 1555:
                reached = prev.x < min(ox)-25 <= p.x
            else:
                reached = before < X+40 <= front
            if reached:
                self.fired = ms
                change('enter',self.row['params'].get('other_mps',1.))
            return
        if self.number == 1555:
            return
        if self.number == 1576:
            # Q21.11：按当步相对投影和目标步长停车，不能把对车停车计为主车主动让行。
            budget = .05*(max(1.5,abs(p.speed))+other['speed'])
            if (self.stopped is None and other['speed'] > 0 and side <= 0
                    and min(ox) >= min(xs) and gap <= budget+1e-8):
                self.stopped = ms
                change('collision_stop',0.)
            return
        if self.stopped is None and gap <= 4.:
            self.stopped = ms
            change('wait',0.)
        if self.stopped is not None and self.number == 1564 and self.reversed is None:
            if abs(p.speed) > .05:
                self.hold = None
            elif self.hold is None:
                self.hold = ms
            elif ms == self.hold+1000:
                self.reversed = ms
                issue('reverse',REVERSE,0)
