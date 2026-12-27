"""Q21.8 实体几何。通道内侧边作直线过渡，保留折点和真实突变端面。仅用于离线检查。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.adapter_core import Pose2D, map_to_base
from adapter.editable_world import box, schedule
from formal import PLAN, digest, require
from formal_narrow import ORIGIN
from formal_scene import _source


@lru_cache(maxsize=1)
def _cases(path, stamp):
    raw = gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'变宽通道冻结清单')
    cases = frozenset(digest(r) for r in json.loads(raw)['conditions']
                      if r['category']=='S03' and r['clause']=='Q21.8')
    require(len(cases)==50,'变宽通道计划数量')
    return cases


def matches(row):
    path = _source()
    st = path.stat()
    return digest(row) in _cases(path,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def profile(row):
    """(起点、终点、起始半宽、末端半宽)。L=0 处的两块闭集共同保留竖直端面。"""
    require(matches(row),'非冻结的 Q21.8 条件')
    p = row['params']
    left, right = p['transition_bounds_m']
    d = p['transition_m']
    w, v = p['widths_m']
    require(p['preset_narrow'] is False and
            [p[k] for k in ('road_length_m','road_width_m','start_m','goal_m','ego_offset_m',
                            'ego_yaw_deg','entry_m','exit_m')]==[100,6,10,90,0,0,40,80] and
            (left,right)==(60-d/2,60+d/2) and d in (0,2,5,10,20) and max(w,v)==3. and
            min(w,v) in (1.6,1.8,2.,2.2,2.4) and row['cases']==(['S03-05'] if w<v else ['S03-06']),
            '变宽通道长度、净宽、方向或初态')
    sections = [(40.,left,w/2,w/2)]
    if d:
        sections.append((left,right,w/2,v/2))
    return sections+[(right,80.,v/2,v/2)]


def width(sections, station):
    """沿直道横断面的自由净宽。多个闭集共享端面时取较小值。"""
    require(math.isfinite(station) and 0<=station<=100,'不在 100 m 道路上')
    return min((2*(u+(station-a)*(v-u)/(b-a)) for a,b,u,v in sections if a<=station<=b),default=6.)


def pieces(row):
    """车道局部坐标。左右墙各由不重叠的凸块拼成，按各块独立复算净距。"""
    sections = profile(row)
    return {side:[[(a,sign*u),(b,sign*v),(b,sign*3.),(a,sign*3.)] for a,b,u,v in sections]
            for sign,side in ((1,'left'),(-1,'right'))}


def _cover(poly):
    """沿实际内墙方向投影四角，取恰能覆盖该凸块的定向矩形。允许外角伸出路界。"""
    angle = math.atan2(poly[1][1]-poly[0][1],poly[1][0]-poly[0][0])
    c,s = math.cos(angle),math.sin(angle)
    xs,ys = zip(*[(c*x+s*y,-s*x+c*y) for x,y in poly])
    a,b = (min(xs)+max(xs))/2,(min(ys)+max(ys))/2
    return dict(x=ORIGIN[0]+c*a-s*b,y=ORIGIN[1]+s*a+c*b,yaw=angle,
                length=max(xs)-min(xs),width=max(ys)-min(ys),height=1.)


def candidate(row):
    """尝试用现有独立路障表达。须另核场景端和接收端，几何匹配不赋予发车资格。"""
    entries = []
    for parts in pieces(row).values():
        for poly in parts:
            n = len(entries)+1
            entries.append(dict(event=f'formal_{n}',at_ms=0,command=dict(op='add',id=n,**_cover(poly))))
    return schedule(entries)


def verify(row, entries):
    """核对整段占用。先证目标凸块被覆盖，再按所有折点分片证矩形不侵入通道。"""
    sections = profile(row)
    walls = pieces(row)
    expect = [(sign,p) for sign,side in ((1,'left'),(-1,'right')) for p in walls[side]]
    actions = schedule(entries)
    require(len(actions)==len(expect),'变宽通道实体数')
    tol = 1.e-8
    beyond = []
    inner_error = []
    for n,(e,(sign,patch)) in enumerate(zip(actions,expect),1):
        cmd = e['command']
        require(e['at_ms']==0 and cmd['op']=='add' and cmd['id']==n and cmd['height']==1.,
                '墙体生效时刻、编号和高度')
        pose = Pose2D(cmd['x']-ORIGIN[0],cmd['y']-ORIGIN[1],cmd['yaw'])
        for loc in patch:
            u,v = map_to_base(loc,pose)
            require(abs(u)<=cmd['length']/2+tol and abs(v)<=cmd['width']/2+tol,'侧墙存在空隙')
        poly = [(x-ORIGIN[0],sign*(y-ORIGIN[1])) for x,y in box(cmd)]
        lo,hi = min(x for x,y in poly),max(x for x,y in poly)
        require(lo>=40-tol and hi<=80+tol,'墙体超出通道起止')
        beyond.append(max(0.,max(y for x,y in poly)-3))
        for a,b,u,v in sections:
            if min(hi,b)-max(lo,a)<=tol:
                continue
            points = [(x,y) for x,y in poly if a-tol<=x<=b+tol]
            for i,(x,y) in enumerate(poly):
                j,k = poly[i-1]
                for cut in (a,b):
                    if min(j,x)<cut<max(j,x):
                        points.append((cut,k+(y-k)*(cut-j)/(x-j)))
            # 到内墙直线的有符号横向距离是仿射函数，在裁剪后的顶点取极值。
            require(points,'缺少通道裁切顶点')
            error = max(u+(x-a)*(v-u)/(b-a)-y for x,y in points)
            require(error<=tol,'矩形侵入通道')
            inner_error.append(error)
    return dict(profile=sections,max_intrusion_m=max(0.,max(inner_error)),overhang_m=beyond,
                area_by_side_m2=sum((b-a)*(3-(u+v)/2) for a,b,u,v in sections))


def stations(row, poly):
    """实际前、后各角相对于窄段的纵向位置。不对帧间运动或规划状态作推断。"""
    pieces_ = profile(row)
    first = pieces_[0][2]<pieces_[-1][2]
    a,b = (pieces_[0] if first else pieces_[-1])[:2]
    require(len(poly)==4 and all(math.isfinite(x) and math.isfinite(y) for x,y in poly),
            '车身轮廓')
    front = (poly[1][0],poly[2][0])
    rear = (poly[0][0],poly[3][0])
    return dict(narrow_m=[a,b],first_front_m=max(front),last_front_m=min(front),
                first_tail_m=max(rear),last_tail_m=min(rear),front_reached=max(front)>=a,
                whole_front_out=min(front)>b,whole_tail_out=min(rear)>b,
                whole_out=min(*front,*rear)>b)
