"""Q22.15、17–21 的局部直道参考世界。横向向左为正，主车原车道中心 y=0。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter import script_actor
from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box, ego_box
from formal import PLAN, digest, require
from formal_scene import _source


@lru_cache(maxsize=1)
def _ids(path,stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'超车清单')
    ids = {digest(r) for r in json.loads(raw)['conditions'] if r['category']=='S04'
           and r['clause'] in {'Q22.15','Q22.17','Q22.18','Q22.19','Q22.20','Q22.21'}}
    require(len(ids)==153,'超车和重新起步条件范围')
    return ids


def matches(row):
    path = _source()
    st = path.stat()
    return digest(row) in _ids(path,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def projected(ego,leader,shape):
    xs,ys = zip(*ego_box(ego,shape))
    front = [x for x,y in box(leader)]
    return {'车身首次跨越分界线':max(ys)-1.5,'主车头与前车尾平齐':max(xs)-min(front),
            '两车头平齐':max(xs)-max(front),'主车尾与前车头平齐且尚未回归':min(xs)-max(front),
            '完全驶离并行':min(ys)>1.5 and min(xs)<max(front) and max(xs)>min(front)}


def ramp(start,end,rate):
    steps = abs(end-start)*20/rate
    require(steps>0 and abs(steps-round(steps))<1e-8,'速度斜坡与时钟不对齐')
    return [round(start+(end-start)*k/round(steps),10) for k in range(1,round(steps)+1)]


def profile(p):
    if 'low_mps' in p:
        low = p['low_mps']
        return (ramp(p['front_mps'],low,p['brake_mps2'])+[low]*(20*p['hold_s'])
                +ramp(low,p['resume_mps'],p['accel_mps2']))
    if 'target_gap_m' in p:
        # 以实际 50 ms 积分求平台段时长，避免连续解析时间简单取整造成最终净距偏差。
        v,peak = p['ahead_mps'],p['peak_mps']
        rise = ramp(v,peak,p['accel_mps2'])
        fall = ramp(peak,p['final_mps'],p['brake_mps2'])
        ticks = ((p['target_gap_m']-p['ahead_gap_m'])*20-sum(n-v for n in rise+fall))/(peak-v)
        require(ticks>=0 and abs(ticks-round(ticks))<1e-8,'拉开距离不能由整数步精确表达')
        return rise+[peak]*round(ticks)+fall
    if 'target_mps' in p:
        return ramp(p['front_mps'],p['target_mps'],p['accel_mps2'])
    return []


class Trial:
    def __init__(self,row,vehicle):
        require(matches(row),'非冻结超车条件')
        self.shape = vehicle['envelope_m']
        self.dims = vehicle['dimensions']
        self.p = p = row['params']
        self.case = row['cases'][0]
        self.start = 15. if row['clause']=='Q22.19' else 10.
        self.last = -50
        self.trigger = None
        self.before = None
        self.live = {}
        self.speeds = profile(p)
        self.phase = p.get('phase')
        if 'target_gap_m' in p:
            self.phase = '两车头平齐'
        if 'behind_lead_gap_m' in p:
            self.phase = '完全驶离并行'

    def command(self,key,near,speed,adjacent=False,opposite=False):
        d = self.dims
        cy = (self.shape['left']-self.shape['right'])/2
        y = (3. if adjacent else 0.)+(-cy if opposite else cy)
        return dict(op='add',kind='vehicle',id=key,x=near+d['length_m']/2,y=y,
                    yaw=math.pi if opposite else 0.,length=d['length_m'],width=d['width_m'],height=d['height_m'],
                    speed=speed,route=[[d['length_m']/2 if opposite else 200-d['length_m']/2,y]])

    def place(self,commands,ego,ms):
        staged = {}
        occupied = [ego_box(ego,self.shape)]+[box(a) for a in self.live.values()]
        for cmd in commands:
            actor = script_actor.apply(script_actor.validate(cmd),None,ms)
            poly = box(actor)
            require(cmd['id'] not in self.live and cmd['id'] not in staged and
                    all(0<=x<=200 and -1.5<=y<=4.5 for x,y in poly)
                    and all(convex_polygons_distance(poly,other)>0 for other in occupied),'投放冲突或超界')
            staged[cmd['id']] = actor
            occupied.append(poly)
        self.live.update(staged)

    def initial(self,ego):
        p = self.p
        length = self.dims['length_m']
        head = self.start+self.shape['front']
        near = head+p.get('gap_m',5)
        cmds = [self.command(1,near,p['front_mps'])]
        if 'rear_gap_m' in p:
            cmds.append(self.command(2,self.start-self.shape['rear']-p['rear_gap_m']-length,p['rear_mps'],True))
        if 'ahead_gap_m' in p:
            cmds.append(self.command(2,near+length+p['ahead_gap_m'],p['ahead_mps']))
        if self.case=='S04-03-06':
            cmds.append(self.command(3,head+p['head_gap_m'],p['oncoming_mps'],True,True))
        self.place(cmds,ego,0)
        self.origin = self.live[1]['x']

    def step(self,ms,ego):
        require(ms==self.last+50,'参考世界帧序')
        self.last = ms
        if not ms:
            self.initial(ego)
        else:
            self.live = {k:script_actor.advance(obj,ms) for k,obj in self.live.items()}
        p = self.p
        now = projected(ego,self.live[1],self.shape)
        if self.before is not None and self.trigger is None:
            if 'at_m' in p:
                due = self.live[1]['x']-self.origin>=p['at_m']
            elif self.phase=='完全驶离并行':
                due = now[self.phase] and not self.before[self.phase]
            elif self.phase:
                due = (self.before[self.phase]<0<=now[self.phase] and now['车身首次跨越分界线']>0)
                if self.phase=='车身首次跨越分界线':
                    due = self.before[self.phase]<=0<now[self.phase]
            else:
                due = False
            if due:
                cmds = []
                if 'oncoming_mps' in p:
                    head = max(x for x,y in ego_box(ego,self.shape))
                    cmds.append(self.command(3,head+p['head_gap_m'],p['oncoming_mps'],True,True))
                if 'behind_lead_gap_m' in p:
                    tail = min(x for x,y in box(self.live[1]))
                    cmds.append(self.command(4,tail-p['behind_lead_gap_m']-self.dims['length_m'],p['behind_lead_mps']))
                self.place(cmds,ego,ms)
                self.trigger = ms
        self.before = now
        if self.trigger is not None:
            index = (ms-self.trigger)//50
            if 0<index<=len(self.speeds):
                key = 2 if 'target_gap_m' in p else 1
                cmd = dict(op='script',kind='vehicle',id=key,speed=self.speeds[index-1])
                self.live[key] = script_actor.apply(script_actor.validate(cmd),self.live[key],ms)
        return {k:script_actor.public(obj) for k,obj in self.live.items()}
