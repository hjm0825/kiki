"""Q22.7 前车后轴沿直线、四分之一圆弧、直线行驶。局部原点在弯道入口。"""
from dataclasses import dataclass
import math

from adapter.adapter_core import Pose2D, convex_polygons_distance
from adapter.editable_world import ego_box
from formal import require
from formal_bend import Arc


@dataclass(frozen=True)
class Route:
    radius: float
    sign: int

    def __post_init__(self):
        require(self.radius in (5,10,15,20) and self.sign in (-1,1),'弯道半径或方向')

    @property
    def length(self):
        return math.pi*self.radius/2

    def pose(self,s):
        require(math.isfinite(s),'里程无效')
        if s<0:
            return Pose2D(s,0.,0.)
        if s>self.length:
            return Pose2D(self.radius,self.sign*(self.radius+s-self.length),self.sign*math.pi/2)
        return Arc(Pose2D(0.,0.,0.),self.sign,self.radius,3.).pose(min(s/self.radius,math.pi/2))

    def station(self,point):
        """两条切线按接缝分区，弧段按极角投影。拒绝弯心及两侧投影可能跳变的区域。"""
        x,y = point
        v = self.radius-self.sign*y
        require(math.isfinite(x) and math.isfinite(v) and (x>0 or v>0),'超出唯一投影范围')
        if x<0:
            return x
        if v<0:
            return self.length-v
        return self.radius*math.atan2(x,v)

    def span(self,poly):
        # 在任意边上，直段投影为线性，极角单调或恒定。切向接缝处分段导数同号。
        # 整个凸包必须位于 x>0 或 v>0，避免某条边跨入弯心背侧。
        require(min(x for x,y in poly)>0 or max(self.sign*y for x,y in poly)<self.radius,
                '整车投影跨越弯心背侧')
        stations = [self.station(pt) for pt in poly]
        return min(stations),max(stations)

    def measure(self,ego,leader,shape):
        a,b = ego_box(ego,shape),ego_box(leader,shape)
        return dict(longitudinal_m=self.span(b)[0]-self.span(a)[1],
                    clearance_m=convex_polygons_distance(a,b))

    def actor(self,s,speed,shape):
        """世界对象以车身包络中心为原点，路线和速度约束以真实后轴为原点。"""
        pose = self.pose(s)
        dx = (shape['front']-shape['rear'])/2
        dy = (shape['left']-shape['right'])/2
        c,t = math.cos(pose.yaw),math.sin(pose.yaw)
        return dict(kind='vehicle',x=pose.x+c*dx-t*dy,y=pose.y+t*dx+c*dy,yaw=pose.yaw,
                    speed=speed,length=shape['front']+shape['rear'],width=shape['left']+shape['right'])
