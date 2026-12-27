"""Q21.9 候选横穿事件。固定标线仅适用于静态对照和直行检查，不授予正式派发资格。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.editable_world import ego_box
from formal import PLAN, digest, require
from formal_narrow import ORIGIN, verify_profile, walls
from formal_scene import _source


@lru_cache(maxsize=1)
def _ids(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'行人横穿清单摘要')
    rows = json.loads(raw)['conditions']
    keys = frozenset(digest(r) for r in rows if r['category']=='S03' and r['clause']=='Q21.9')
    require(len(keys)==17,'行人横穿范围')
    return keys


def matches(row):
    p = _source()
    st = p.stat()
    return digest(row) in _ids(p,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def gap(pose, shape):
    """横穿线到当帧最前角的实际距离。不用后轴加固定车头长度代替。"""
    return ORIGIN[0]+60-max(x for x,y in ego_box(pose,shape))


def inputs(row, shape):
    require(matches(row),'非冻结的 Q21.9 条件')
    p = row['params']
    require(p['preset_narrow'] is False and p['occlusion'] is True and
            [p[k] for k in ('road_length_m','road_width_m','start_m','goal_m','ego_offset_m',
                            'ego_yaw_deg','entry_m','exit_m','width_m','opening_s_m',
                            'opening_width_m')]==[100,6,10,90,0,0,40,80,2,60,1.2],'行人开口或初态变化')
    profile = [(40,59.4,2.,2.),(59.4,60.6,0.,0.),(60.6,80,2.,2.)]
    barriers = walls(profile)
    verify_profile(profile,barriers)
    person = p['pedestrian']
    if person is None:
        return dict(barriers=barriers,draft={})
    start,end = person['offset_m']
    speed,distance,hold = (person[k] for k in ('speed_mps','front_gap_m','center_hold_s'))
    require(abs(start)==2 and start==-end and speed==1.5 and distance in (2,3,5,8) and
            hold in (0,5),'横穿方向、速度、触发距离或停留时长')
    x,y = ORIGIN[0]+60,ORIGIN[1]
    # 几何试验沿用试跑 Q25.4 的人形包络。实际是否遮挡取决于二维实体和感知位置。
    spawn = dict(op='add',kind='pedestrian',id=21,x=x,y=y+start,yaw=math.copysign(math.pi/2,end),
                 length=.5,width=.5,height=1.7,speed=0.,route=[[x,y if hold else y+end]])
    move = dict(op='script',kind='pedestrian',id=21,speed=speed)
    actions = dict(start=dict(command=move))
    if hold:
        # 从起点到中心 2 m，首次到达中心的离散步为第 27 步。到点后原脚本速度归零。
        duration = math.ceil(abs(start)/speed*1000/50)*50
        actions['resume'] = dict(command=dict(move,route=[[x,y+end]]),wait=['start'],
                                 delay_ms=duration+hold*1000)
    station = x-distance-shape['front']
    events = dict(q21_wait=dict(condition=dict(type='time',ms=0),actions=dict(place=dict(command=spawn))),
                  q21_cross=dict(condition=dict(type='line',points=[[station,y-3],[station,y+3]]),
                                 actions=actions))
    return dict(barriers=barriers,draft=dict(events=events))
