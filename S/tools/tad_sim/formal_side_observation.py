"""Q25.4–7 检测轮廓与真值分开核对。仅用于单个侧方行人的观察记录。"""
from dataclasses import replace

from adapter.adapter_core import map_to_base
from adapter.editable_world import box
from formal import require


def rename(sample,old,new):
    """只替换交付样本里的跟踪编号，原始采样、点云、占用网格和脚本对象不变。"""
    require(sample is not None and type(new) is int and 0<new<2**32 and
            sum(o['id']==old for o in sample.objects)==1 and
            all(o['id']!=new for o in sample.objects),'源对象缺失或编号冲突')
    return replace(sample,objects=[dict(o,id=new if o['id']==old else o['id']) for o in sample.objects])


def overlap(pose,shape,target,side,extent=3.):
    require(side in ('左','右') and target['kind']=='pedestrian','仅适用侧方行人')
    sign = 1 if side=='左' else -1
    near = shape['left' if sign>0 else 'right']
    points = [(x,y*sign) for x,y in (map_to_base(p,pose) for p in box(target))]
    xs,ys = zip(*points)
    require(min(ys)>=near-1e-9,'行人侵入车身横向范围，需另查横穿')
    require(abs(target['yaw']-pose.yaw)<1e-6,'仅适用平行参考，斜向须另查')
    along = min(xs)<=shape['front'] and max(xs)>=-shape['rear']
    return dict(alongside=along,lateral_m=min(ys)-near,occupied=along and min(ys)-near<=extent+1e-9)


class Watch:
    """计时参考。跟踪对象仍可见且明确不在检测范围内才累计安全时间。"""

    def __init__(self,delay_ms):
        require(delay_ms in (0,2000),'未冻结的解除时长')
        self.delay = delay_ms
        self.previous = self.since = None
        self.held = False

    def step(self,t,active,occupied):
        require(type(t) is int and t>=0 and t%50==0 and (self.previous is None or t==self.previous+50)
                and type(active) is bool and (occupied is None or type(occupied) is bool),'观察时刻或输入状态')
        self.previous = t
        if not active:
            self.held = False
            self.since = None
        elif occupied is not False:
            self.held = self.held or occupied is True
            self.since = None
        elif self.held:
            if self.since is None:
                self.since = t
            if t-self.since>=self.delay:
                self.held = False
                self.since = None
        return dict(held=self.held,unknown=active and occupied is None,safe_since=self.since)
