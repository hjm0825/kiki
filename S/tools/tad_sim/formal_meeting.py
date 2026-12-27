"""Q21.10–12 参考会车脚本。只使用当帧世界，不接入派发或 P1。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter import script_actor
from adapter.editable_world import box, ego_box
from formal import PLAN, digest, require
from formal_narrow import ORIGIN, walls, verify_profile
from formal_scene import _source


@lru_cache(maxsize=1)
def _ids(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN, '会车冻结清单')
    keys = {digest(r) for r in json.loads(raw)['conditions']
            if r['category']=='S03' and r['cases'][0].startswith('S03-08-')}
    require(len(keys)==43, '会车范围')
    return keys


def matches(row):
    path = _source()
    st = path.stat()
    return digest(row) in _ids(path,(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns))


def inputs(row, vehicle):
    require(matches(row), '会车条件漂移')
    p = row['params']
    require([p[k] for k in ('entry_m','exit_m','start_m','goal_m','road_width_m','road_length_m',
                            'ego_offset_m','ego_yaw_deg','preset_narrow','script_vehicle')]
            ==[40,80,10,90,6,100,0,0,False,'T100'], '会车场地')
    kind = int(row['cases'][0][-2:])
    w = p['width_m']
    side = (6-w)/2
    profile = [(40,80,side,side)]
    barriers = walls(profile)
    verify_profile(profile,barriers)
    dims = vehicle['dimensions']
    length,width = dims['length_m'],dims['width_m']
    x,y = ORIGIN
    # 01 已在通道内，02 在出口外靠边等待。03、04 用相同初态对照停车与后退。
    front = {1:55,2:83,3:76,4:76,5:80}[kind]
    offset = 2. if kind==2 else 0.
    if kind==5:
        require(p['script_collision_stop'] and p['limit_mps']==1.5 and p['right_wall_gap_m']==.2,
                '会车防碰撞或靠右位置')
        offset = w/2-p['right_wall_gap_m']-width/2
    cmd = dict(op='add',kind='vehicle',id=21,x=x+front+length/2,y=y+offset,yaw=math.pi,
               length=length,width=width,height=dims['height_m'],speed=1. if kind==1 else 0.,
               route=[[x+4,y+offset]])
    return barriers,script_actor.validate(cmd)


class Reference:
    """按 50 ms 推进。纵向净距不足下一步最大相向行程时停车，限平行直行对照。"""
    def __init__(self,row,vehicle):
        self.walls,cmd = inputs(row,vehicle)
        self.other = script_actor.apply(cmd,None,0)
        self.shape = vehicle['envelope_m']
        self.kind = int(row['cases'][0][-2:])
        self.speed = row['params'].get('other_mps',1.)
        self.previous = None
        self.last = -50
        self.trigger = self.stopped = None

    def step(self,ms,pose):
        require(ms==self.last+50 and 0<=pose.speed<=1.5, '会车时钟或主车速度')
        self.last = ms
        obj = script_actor.advance(self.other,ms)
        xs,ys = zip(*ego_box(pose,self.shape))
        ox,oy = zip(*box(obj))
        front = max(xs)
        entry = ORIGIN[0]+40
        if (self.kind in (3,4,5) and self.trigger is None and self.previous is not None
                and self.previous<entry<=front):
            self.trigger = ms
            obj = self.change(obj,self.speed,ms)
        self.previous = front
        gap = min(ox)-front
        lateral = max(min(oy)-max(ys),min(ys)-max(oy))
        if obj['speed'] and lateral<=0 and -1e-8<=gap<=(1.5+obj['speed'])*.05+1e-8:
            self.stopped = ms
            obj = self.change(obj,0.,ms)
        self.other = obj
        return script_actor.public(obj)

    @staticmethod
    def change(obj,speed,ms):
        cmd = dict(op='script',kind='vehicle',id=obj['script_id'],speed=speed)
        return script_actor.apply(script_actor.validate(cmd),obj,ms)
