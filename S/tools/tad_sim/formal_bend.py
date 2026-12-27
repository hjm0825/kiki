"""Q21.6、Q21.7 的解析圆弧与 T100 车身量测。局部坐标以首弯入口为原点。"""
from dataclasses import dataclass
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.adapter_core import Pose2D, _point_segment_distance, map_to_base
from adapter.editable_world import ego_box
from formal import PLAN, digest, require
from formal_scene import _source


@lru_cache(maxsize=1)
def _ids(path,stamp):
    raw=gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'弯道计划摘要')
    cases=frozenset(digest(r) for r in json.loads(raw)['conditions']
                    if r['category']=='S03' and r['clause'] in ('Q21.6','Q21.7'))
    require(len(cases)==120,'单弯与连续弯的范围')
    return cases


def matches(row):
    path=_source()
    st=path.stat()
    return digest(row) in _ids(path,(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns))


def _positive(poly,axis):
    """交半平面，保留端面处的点和跨过扇区的边。"""
    clipped=[]
    for i,b in enumerate(poly):
        a=poly[i-1]
        if a[axis]*b[axis]<0:
            ratio=a[axis]/(a[axis]-b[axis])
            other=a[1-axis]+ratio*(b[1-axis]-a[1-axis])
            clipped.append((0.,other) if axis==0 else (other,0.))
        if b[axis]>=0:
            clipped.append(b)
    return clipped


@dataclass(frozen=True)
class Arc:
    start: Pose2D
    sign: int
    radius: float
    width: float

    def pose(self,angle,offset=0.):
        """弧内角为正，横向偏移按行驶方向左正右负。"""
        require(0<=angle<=math.pi/2 and self.sign in (-1,1)
                and self.radius>self.width/2>0,'弯道角度、方向或半径')
        a=self.start.yaw
        b=a+self.sign*angle
        r=self.sign*self.radius
        return Pose2D(self.start.x-r*math.sin(a)+(r-offset)*math.sin(b),
                      self.start.y+r*math.cos(a)-(r-offset)*math.cos(b),b)

    def measure(self,poly):
        """整车与两条有限圆弧的径向余量。只取落在本弯扇区内的车身部分。

        负值表示进入墙面外侧。未进入扇区时返回 None，不把延长出来的圆当作墙。
        这里没有对帧间运动、相邻路段或墙体端面给出安全结论。
        """
        require(len(poly)>=3 and all(math.isfinite(x) and math.isfinite(y) for x,y in poly),
                '实际车身顶点')
        # 一轴沿入口切向，另一轴由圆心指回入口，两种转向均映射到第一象限。
        points=[(u,self.radius-self.sign*v) for u,v in (map_to_base(q,self.start) for q in poly)]
        sector=_positive(_positive(points,0),1)
        if not sector:
            return None
        near=min(_point_segment_distance((0.,0.),sector[i-1],pt) for i,pt in enumerate(sector))
        far=max(math.hypot(*pt) for pt in sector)
        return dict(inner_m=near-(self.radius-self.width/2),outer_m=self.radius+self.width/2-far)


def arcs(row,origin=Pose2D(0.,0.,0.)):
    require(matches(row),'非冻结弯道')
    p=row['params']
    turns=p['turns_deg']
    r,w=p['radius_m'],p['width_m']
    require(not p['preset_narrow'] and p['tangent_link_m']==0 and abs(turns[0])==90
            and turns[1:]==([] if row['clause']=='Q21.6' else [-turns[0]])
            and math.dist((p['inner_m'],p['outer_m']),(r-w/2,r+w/2))<1e-10,'半径、宽度或切向衔接')
    parts=[]
    for turn in turns:
        arc=Arc(origin,turn//90,r,w)
        parts.append(arc)
        origin=arc.pose(math.pi/2)
    return parts


def centered(arc,shape):
    """在 45° 处交叉核对居中参考姿态，不作为可行轨迹或实测。"""
    inner,outer=('left','right') if arc.sign>0 else ('right','left')
    expected=dict(inner_m=arc.width/2-shape[inner],
                  outer_m=arc.radius+arc.width/2-math.hypot(arc.radius+shape[outer],shape['front']))
    actual=arc.measure(ego_box(arc.pose(math.pi/4),shape))
    require(actual and all(abs(actual[k]-v)<1e-9 for k,v in expected.items()),
            '车身矩形与内外侧解析余量不符')
    return actual
