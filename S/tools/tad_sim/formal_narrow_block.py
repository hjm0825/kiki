"""Q21.16 障碍物沿通道居中，用生效帧的实际主车纵轴核对间距和清障条件。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box, ego_box
from formal import PLAN, digest, require
from formal_narrow import ORIGIN, walls, verify_profile
from formal_scene import _source


@lru_cache(maxsize=1)
def _ids(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'窄道阻塞清单摘要')
    identities = frozenset(digest(r) for r in json.loads(raw)['conditions']
                           if r['category']=='S03' and r['clause']=='Q21.16')
    require(len(identities)==8,'窄道阻塞范围')
    return identities


def matches(row):
    p = _source()
    st = p.stat()
    return digest(row) in _ids(p,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def placement(row, shape, pose):
    """令主车纵轴上障碍物近角投影减车头投影等于规定值。障碍物自身沿通道方向。"""
    require(matches(row),'非冻结的窄通道阻塞')
    p = row['params']
    block = p['block']
    ox,oy = ORIGIN
    require(p['preset_narrow'] is False and
            [p[k] for k in ('road_length_m','road_width_m','entry_m','exit_m','width_m',
                            'start_m','goal_m','ego_offset_m','ego_yaw_deg')]==[100,6,40,80,2,10,90,0,0]
            and block['length_m']==2 and block['width_m']==1.8 and block['offset_m']==0
            and block['front_gap_m'] in (5,10,15,20),'通道初态或阻塞轮廓')
    c,s = math.cos(pose.yaw),math.sin(pose.yaw)
    require(c>0 and ox+50<=pose.x<ox+80 and all(math.isfinite(v) for v in (pose.x,pose.y)),
            '投放姿态须向前且已越过通道内触发线')
    along = shape['front']+block['front_gap_m']+.5*(block['length_m']*c+block['width_m']*abs(s))
    x = pose.x+(along-(oy-pose.y)*s)/c
    require(ox+40<=x-1 and x+1<=ox+80,'无法在通道内按指定投影间距放置')
    return dict(op='add',id=3,x=x,y=oy,yaw=0.,length=block['length_m'],width=block['width_m'],height=1.)


def projection(row,shape,pose,cmd,barriers):
    """独立以四角投影及墙体几何检验实际命令。"""
    require(matches(row) and (cmd['length'],cmd['width'],cmd['yaw'],cmd['y'])==(2.,1.8,0.,ORIGIN[1]),
            '车道内静障形状或横向位置')
    hull,obstacle = ego_box(pose,shape),box(cmd)
    def coordinate(pt):
        return (pt[0]-pose.x)*math.cos(pose.yaw)+(pt[1]-pose.y)*math.sin(pose.yaw)
    actual = min(map(coordinate,obstacle))-max(map(coordinate,hull))
    target = row['params']['block']['front_gap_m']
    margins = [convex_polygons_distance(obstacle,box(e['command'])) for e in barriers]
    require(len(margins)==2 and all(abs(m-.1)<1.e-8 for m in margins)
            and ORIGIN[0]+40<=min(x for x,y in obstacle) and max(x for x,y in obstacle)<=ORIGIN[0]+80
            and abs(actual-target)<1.e-8,'实际净距漂移或两侧余宽错误')
    return dict(target_m=target,gap_m=actual,wall_gaps_m=margins,clearance_m=convex_polygons_distance(hull,obstacle),
                pose=[pose.x,pose.y,pose.yaw],center_s_m=cmd['x']-ORIGIN[0])


def reference(row,shape,pose):
    """仅将参考轨迹的生效帧用于脚本试验。正式世界必须在该帧求 placement。"""
    command = placement(row,shape,pose)
    sections = [(40.,80.,2.,2.)]
    barriers = walls(sections)
    verify_profile(sections,barriers)
    x,y = ORIGIN
    line = dict(type='line',points=[[x+50,y-3],[x+50,y+3]])
    events = dict(q21_block=dict(condition=line,actions=dict(add=dict(command=command))))
    if 'clear' in row['params']:
        cfg = row['params']['clear']
        require(cfg==dict(speed_abs_mps=.05,confirm_s=1,wait_s=5,reset_on_excess=True) and
                row['cases']==['S03-14'],'解除条件')
        # 清障时钟仅在本次投放已生效后启动，确认和持续等待期间任何一次超速都重计。
        stop = dict(type='speed',compare='le',value=cfg['speed_abs_mps'])
        check = dict(type='all',items=[dict(type='complete',event='q21_block'),stop],
                     hold_ms=1000*(cfg['confirm_s']+cfg['wait_s']))
        events['q21_clear'] = dict(condition=check,actions=dict(clear=dict(command=dict(op='remove',id=3))))
    else:
        require(row['cases']==['S03-13'],'持续阻塞类型')
    return dict(barriers=barriers,draft=dict(events=events))


class CheckClock:
    """按实际仿真毫秒分别标出低速起始、确认、超限重置和解除帧。"""
    def __init__(self):
        self.last = self.created = self.removed = self.low = self.confirmed = None
        self.resets = []

    def observe(self,t,v,created,remove,clearable):
        require(t==(0 if self.last is None else self.last+50) and math.isfinite(v),'阻塞记录缺帧或速度异常')
        self.last = t
        if created:
            require(self.created is None,'重复设置阻塞')
            self.created = t
        if self.created is None or self.removed is not None:
            require(not remove,'无生效阻塞却执行移除')
            return
        if abs(v)>.05:
            if self.low is not None:
                self.resets.append(dict(low_ms=self.low,confirmed_ms=self.confirmed,excess_ms=t,speed_mps=v))
            self.low = self.confirmed = None
        else:
            if self.low is None:
                self.low = t
            if t-self.low==1000:
                self.confirmed = t
        due = bool(clearable and self.confirmed is not None and t-self.confirmed==5000)
        require(bool(remove)==due,'提前、延迟或遗漏清障')
        if remove:
            self.removed = t
