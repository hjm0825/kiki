"""Q21 直道墙体与实车测量。只处理能以固定矩形准确表达的条件，不授予派发资格。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.editable_world import box,object_id,schedule
from formal import digest,require
from formal_scene import PLAN,_source
from pilot_yard import ORIGINS,ROADS

ORIGIN=ORIGINS['narrow']
ROAD,=ROADS['narrow']


def family(row):
    case=row['cases'][0]
    p=row['params']
    if row['category']!='S03':
        return None
    if case=='S03-01' and p['yaw_deg']==0:
        return '短门洞'
    if case=='S03-02':
        return '长直通道'
    if case in ('S03-05','S03-06') and p['transition_m']==0:
        return '宽度突变'
    if case=='S03-07' and p['pedestrian'] is None:
        return '无人开口'
    if case in ('S03-09','S03-10'):
        return '单侧与货物'
    if case=='S03-11':
        return '单侧缺口'


@lru_cache(maxsize=1)
def _identities(path,stamp):
    raw=gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'窄通道冻结计划')
    rows=json.loads(raw)['conditions']
    identities=frozenset(digest(r) for r in rows if family(r))
    require(len(identities)==99,'窄通道直墙范围')
    return identities


def matches(row):
    path=_source()
    st=path.stat()
    return digest(row) in _identities(path,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def sections(row):
    """按横截面返回起止里程及左、右实体从路界向内所占宽度。"""
    require(matches(row),'不属于已核对的固定直墙')
    p=row['params']
    require(p['preset_narrow'] is False and (p['road_length_m'],p['road_width_m'],p['start_m'],
            p['goal_m'],p['ego_offset_m'],p['ego_yaw_deg'])==(100,6,10,90,0,0),'直墙初态或地图')
    kind=family(row)
    if kind=='短门洞':
        left,right=p['left_wall_m'],p['right_wall_m']
        require(math.isclose(6-left-right,p['width_m']) and math.isclose((right-left)/2,p['offset_m'],
                abs_tol=1.e-9) and p['extend_walls_to_edges'] and p['s_m']==50 and p['depth_m']==1,'门洞中心与净宽')
        return [(49.5,50.5,left,right)]
    if kind=='单侧与货物':
        sides=[p['wall_m'],p['opposite_cargo_m']]
        if p['wall_side']=='右':
            sides.reverse()
        require(math.isclose(6-sum(sides),p['width_m']),'单侧或对侧货物净宽')
        return [(*p['span_m'],*sides)]
    start,end=p['entry_m'],p['exit_m']
    require((start,end)==(40,80),'窄通道起止')
    if kind=='宽度突变':
        a,b=[(6-w)/2 for w in p['widths_m']]
        mid,other=p['transition_bounds_m']
        require(mid==other==60,'突变断面')
        return [(start,mid,a,a),(mid,end,b,b)]
    thick=(6-p['width_m'])/2
    if kind=='长直通道':
        return [(start,end,thick,thick)]
    if kind=='无人开口':
        require(p['occlusion'] and p['opening_width_m']==1.2,'人行开口与遮挡')
        center,size=p['opening_s_m'],p['opening_width_m']
        mid=(0.,0.)
    else:
        require(kind=='单侧缺口','未知通道构造')
        center,size=p['hole_center_m'],p['hole_length_m']
        mid=(0.,thick) if p['side']=='左' else (thick,0.)
    a,b=center-size/2,center+size/2
    return [(start,a,thick,thick),(a,b,*mid),(b,end,thick,thick)]


def walls(profile):
    """相邻同宽段合并成单一实体，避免把真实缺口对侧的连续墙切断。"""
    x,y=ORIGIN
    require(profile and all(0<a<b<100 and min(l,r)>=0 and 0<6-l-r<=6 for a,b,l,r in profile)
            and all(a[1]==b[0] for a,b in zip(profile,profile[1:])),'断面顺序或侧墙宽度')
    entries=[]
    for side,sign in ((2,1),(3,-1)):
        segments=[]
        for section in profile:
            a,b=section[:2]
            width=section[side]
            if not width:
                continue
            if segments and segments[-1][1:]==[a,width]:
                segments[-1][1]=b
            else:
                segments.append([a,b,width])
        for a,b,width in segments:
            idx=len(entries)+1
            cmd=dict(op='add',id=idx,x=x+(a+b)/2,y=y+sign*(3-width/2),length=b-a,
                     width=width,height=1.,yaw=0.)
            entries.append(dict(at_ms=0,event=f'formal_{idx}',command=cmd))
    return schedule(entries)


def verify_profile(profile,entries):
    """直接测量实际障碍的四角与截面，含真值缺口两侧和过渡前后。"""
    x,y=ORIGIN
    require(entries and len(entries)==len({e['command']['id'] for e in entries}),'侧墙编号')
    limits=[]
    for e in schedule(entries):
        o=e['command']
        require(e['at_ms']==0 and o['op']=='add' and o['yaw']==0 and o['height']==1.,'固定墙实际动作')
        xs,ys=zip(*box(o))
        a,b=min(xs)-x,max(xs)-x
        lo,hi=min(ys)-y,max(ys)-y
        require((abs(lo+3)<1.e-8 and hi<3) or (abs(hi-3)<1.e-8 and lo>-3),'外端须接路界')
        limits.append((a,b,lo,hi))
    cuts=sorted({round(v,8) for limits_ in (*profile,*limits) for v in limits_[:2]})
    for a,b in zip(cuts,cuts[1:]):
        mid=(a+b)/2
        expected=[]
        for start,end,left,right in profile:
            if start<mid<end:
                if left:
                    expected.append((3-left,3))
                if right:
                    expected.append((-3,-3+right))
        actual=[(lo,hi) for low,high,lo,hi in limits if low<mid<high]
        require(len(actual)==len(expected) and all(math.dist(u,v)<1.e-8
                for u,v in zip(sorted(actual),sorted(expected))),'横向占用与冻结断面不一致')
    return limits


def inputs(row):
    profile=sections(row)
    entries=walls(profile)
    verify_profile(profile,entries)
    return dict(draft={},barriers=entries)


def actors(entries):
    return [dict(id=object_id(c),kind='static',speed=0.,**{
        key:c[key] for key in ('x','y','yaw','length','width','height')}) for c in
        (entry['command'] for entry in entries)]


def survey(row,view,at):
    """以指定里程检查后轴基准的实际可见矩形、点云、栅格与纵向视野。不是实车执行。"""
    return survey_barriers(inputs(row)['barriers'],view,at)


def survey_barriers(entries,view,at):
    from adapter.adapter_core import Pose2D
    pose=Pose2D(ORIGIN[0]+at,ORIGIN[1],0.)
    truth=actors(entries)
    objects,polygons,cloud,grid=view.observe(pose,truth)
    def inside(p):
        return -5-1.e-8<=p[0]<=25+1.e-8 and -10-1.e-8<=p[1]<=10+1.e-8
    require(all(inside(p) for poly in polygons for p in poly)
            and all(inside(p) for p in cloud),'感知多边形或点云超出视域')
    observed=[]
    for o in objects:
        vertices=box(o)
        xs=[p[0]-pose.x for p in vertices]
        require(all(inside((x-pose.x,y-pose.y)) for x,y in vertices),'感知对象泄露范围外的墙端')
        observed.append(dict(id=o['id'],rear_m=min(xs),front_m=max(xs)))
    return dict(s_m=at,visible=observed,cloud_points=len(cloud),occupied=grid.count(100),
                grid_sha256=hashlib.sha256(grid).hexdigest())
