"""末段连续安全检查。分岔按三条实际道路并集保守核对，不赋予改路权限。"""
from functools import lru_cache
import math

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box,ego_box
from formal import require
from formal_native_inputs import frozen_car
from representative_s03_sweep import static,dynamic,motion


@lru_cache(maxsize=1)
def routes():
    from pilot_yard import generate,ROUTES
    from road_export import sampled
    model=generate()
    lines=[]
    for name in ('B','C'):
        for key in ROUTES[name][1:-1]:
            ref=model.references[key]
            require(ref['width']['stations']==[[0.,3.,3.],[1.,3.,3.]],'分岔道宽')
            pts=sampled(ref)
            for a,b in zip(pts,pts[1:]):
                dx,dy=b[0]-a[0],b[1]-a[1]
                lines.append((a[0],a[1],dx,dy,dx*dx+dy*dy))
    return tuple(lines)


def route_distance(x,y):
    """三路中心线中最近者。沿导出采样折线取投影，不以整片场地矩形作路界。"""
    d2=(y-510.)**2+max(130.-x,x-360.,0.)**2
    for a,b,u,v,n in routes():
        i,j=x-a,y-b
        h=max(0.,min(1.,(i*u+j*v)/n))
        d2=min(d2,(i-u*h)**2+(j-v*h)**2)
    return math.sqrt(d2)


class Sweep:
    def __init__(self,row,elements):
        from representative_business import layout
        from representative_business_runtime import _slab
        self.car=frozen_car()
        self.shape=self.car['envelope_m']
        self.radius=math.hypot(max(self.shape['front'],self.shape['rear']),
                               max(self.shape['left'],self.shape['right']))
        (_,y),_,_,(right,left)=layout(row)
        self.limits=y+right,y+left
        self.branch=row['category']=='S08'
        self.docks=[]
        if row['category']=='S06':
            edge=elements['q24_dock']['points']
            self.docks=[list(map(tuple,_slab([p,q]))) for p,q in zip(edge,edge[1:])]
            require(self.docks,'月台缺实体边缘')
        self.minimum,self.contacts,self.unknown={},{},[]
        self.frames=0
        self.previous=None

    def margin(self,polygon):
        lo,hi=self.limits
        # 进出引道与试验直道共线等宽，S08 的 0 m 和 100 m 位于接缝而非物理路端。
        return min(min(x-130.,360.-x,y-lo,hi-y) for x,y in polygon)

    def road(self,a,b,travel):
        value=static(a,b,self.shape,self.margin,boundary=True)
        if not self.branch or value[0]>=0:
            return value
        # 外接圆加上整步运动上界。0.01 m 保护实际采样曲线与中心线间可能的差异。
        lower=3.-route_distance(a.x,a.y)-self.radius-travel-.01
        if lower>=0.:
            return lower,None,False
        for i,pose in enumerate((a,b)):
            for x,y in ego_box(pose,self.shape):
                if route_distance(x,y)>3.01:
                    return lower,float(i),False
        return lower,None,True

    def check(self,t,key,reading):
        lower,hit,unknown=reading
        require(math.isfinite(lower),'净距或路界非有限')
        if key not in self.minimum or lower<self.minimum[key]['lower_m']:
            self.minimum[key]=dict(ms=t,lower_m=lower)
        if hit is not None:
            self.contacts.setdefault(key,dict(ms=t,interval_start=max(0,t-50),fraction=hit))
        if unknown:
            self.unknown.append(dict(ms=t,key=key))

    def step(self,t,state,command,before,current,legs,packet):
        require(t==50*self.frames and before.keys()==legs.keys(),'末段实测步或脚本轨迹不完整')
        a=self.previous or state
        travel=motion(self.car,a,state,command)[1] if self.previous else 0.
        self.check(t,'boundary',self.road(a,state,travel))
        for i,dock in enumerate(self.docks):
            self.check(t,'wall_dock_'+str(i),static(a,state,self.shape,
                       lambda poly:convex_polygons_distance(poly,dock)))
        for k,obj in before.items():
            if obj['kind']=='static':
                barrier=box(obj)
                item=static(a,state,self.shape,lambda poly:convex_polygons_distance(poly,barrier))
            else:
                item=dynamic(self.car,a,state,command,obj,legs[k])
            self.check(t,'object_'+str(k),item)
        # 同步新增或换脚本的端点也要检查，撤除之前的整段由 before 核验。
        for k,obj in current.items():
            dist=convex_polygons_distance(ego_box(state,self.shape),box(obj))
            self.check(t,'object_'+str(k),(dist,1. if not dist else None,False))
        if packet['script_contacts']:
            self.contacts.setdefault('actor_contact',dict(ms=t))
        self.previous=state
        self.frames+=1

    def result(self):
        require(self.frames,'无业务实测帧')
        return dict(frames=self.frames,intervals=self.frames-1,minimum=self.minimum,
                    contacts=self.contacts,unresolved=self.unknown)
