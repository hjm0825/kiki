"""Q21.1–5 窄通道实录测量。入口按有限开口计算，安全结论另看连续整车扫掠。"""
import math
from statistics import fmean

from adapter.adapter_core import Pose2D, map_to_base
from adapter.editable_world import box, ego_box, object_id, schedule
from formal import require
import formal_door
import formal_narrow


def supported(row):
    return row['clause'] in ('Q21.1','Q21.2','Q21.3','Q21.4','Q21.5') and (
        formal_narrow.matches(row) or formal_door.matches(row))


def inputs(row):
    require(supported(row),'需要冻结的短门洞或等宽长直通道')
    return (formal_door if formal_door.matches(row) else formal_narrow).inputs(row)


def opening(poly, station, half_width):
    """门洞局部坐标。车体与端面直线的交段还须和实际开口相交。"""
    section=[]
    for i,(x,y) in enumerate(poly):
        u,v=poly[i-1]
        if x==station:
            section.append(y)
        elif min(x,u)<station<max(x,u):
            section.append(y+(station-x)*(v-y)/(u-x))
    return bool(section and min(section)<=half_width and max(section)>=-half_width)


def statistics(samples):
    if not samples:
        return None
    speeds=[abs(r['speed_mps']) for r in samples]
    steering=[r['steer_deg'] for r in samples]
    peak=max(samples,key=lambda r:abs(r['lateral_error_m']))
    return dict(count=len(samples),first_ms=samples[0]['ms'],last_ms=samples[-1]['ms'],
                mean_abs_lateral_m=fmean(abs(r['lateral_error_m']) for r in samples),
                peak_lateral=peak,speed_mps=dict(low=min(speeds),high=max(speeds),mean=fmean(speeds)),
                steer_variation_deg=sum(abs(b-a) for a,b in zip(steering,steering[1:])),
                max_steer_step_deg=max((abs(b-a) for a,b in zip(steering,steering[1:])),default=0.))


class Passage:
    """记录采样帧，不插值。入门、后轴到达和整车通过分列，未达的节点不补值。"""
    def __init__(self,row,entries,shape):
        commands=[e['command'] for e in schedule(entries)]
        require(all(e['at_ms']==0 for e in entries) and
                commands==[e['command'] for e in inputs(row)['barriers']],'两侧实体与冻结条件不符')
        self.ids=[object_id(c) for c in commands]
        self.shape=shape
        self.origin=ox,oy=formal_narrow.ORIGIN
        p=row['params']
        self.long=row['clause']=='Q21.5'
        if self.long:
            self.axis=Pose2D(ox+p['entry_m'],oy,0.)
            self.depth=p['exit_m']-p['entry_m']
        else:
            yaw=math.radians(p['yaw_deg'])
            self.depth=p['depth_m']
            self.axis=Pose2D(ox+p['s_m']-self.depth*math.cos(yaw)/2,
                             oy+p['offset_m']-self.depth*math.sin(yaw)/2,yaw)
        self.half=p['width_m']/2
        # 用实际四角校验两侧内沿，含旋转后的两个端面。
        self.ends=[]
        for sign,cmd in zip((1,-1),commands):
            corners=box(cmd)
            local=[map_to_base(pt,self.axis) for pt in corners]
            edge=sorted(x for x,y in local if abs(sign*y-self.half)<1e-8)
            require(len(edge)==2 and math.dist(edge,(0,self.depth))<1e-8
                    and all(sign*y>=self.half-1e-8 for _,y in local),'门洞端面或通道内沿')
            self.ends.extend(corners)
        self.marks={}
        self.transit=[]
        self.samples=[]
        self.stops=[]
        self.low=None
        self.blind=[]

    def observe(self,f):
        t=f['sim_ms']
        pose=Pose2D(f['x'],f['y'],f['yaw'])
        v=f['speed']
        steering=f['outputs']['steer_deg']
        require(t==len(self.samples)*50 and all(math.isfinite(k) for k in
                (pose.x,pose.y,pose.yaw,v,steering)),'通道时序、位姿或执行数据')
        poly=[map_to_base(pt,self.axis) for pt in ego_box(pose,self.shape)]
        front=max(x for x,y in poly)
        back=min(x for x,y in poly)
        u,lateral=map_to_base((pose.x,pose.y),self.axis)
        sample=dict(ms=t,s_m=pose.x-self.origin[0],road_offset_m=pose.y-self.origin[1],
                    speed_mps=v,steer_deg=steering,yaw_rad=pose.yaw,front_to_entry_m=-front,
                    rear_to_exit_m=self.depth-back,axle_from_entry_m=u,lateral_error_m=lateral,
                    heading_error_rad=math.remainder(pose.yaw-self.axis.yaw,math.tau))
        self.samples.append(sample)
        marks=self.marks
        if opening(poly,0.,self.half):
            marks.setdefault('entry',sample)
        if 'entry' in marks:
            if u>=0:
                marks.setdefault('axle_entry',sample)
            if opening(poly,self.depth,self.half):
                marks.setdefault('exit',sample)
            if 'exit' in marks and back>self.depth:
                marks.setdefault('cleared',sample)
            if front>=0 and back<=self.depth:
                self.transit.append(sample)
        if abs(v)>.05:
            marks.setdefault('moving',sample)
            if self.low is not None and 'confirmed' in self.low:
                self.low['resumed']=sample
            self.low=None
        elif 'moving' in marks:
            if self.low is None:
                self.low=dict(first=sample)
            self.low['last']=sample
            if t-self.low['first']['ms']==1000:
                self.low['confirmed']=sample
                self.stops.append(self.low)
        if self.long:
            # 两个端面都完全位于当前后轴视域之外。偏航时不能只看后轴里程。
            xs=[map_to_base(point,pose)[0] for point in self.ends]
            if sum(x < -5. for x in xs)==4 and sum(x > 25. for x in xs)==4:
                self.blind.append(t)

    def result(self,sweep,markers):
        require(self.samples and sweep['frames']==len(self.samples),'通道实录与扫掠帧数')
        left,right=[sweep['minimum']['object_'+str(i)] for i in self.ids]
        marks=self.marks
        for name in ('visible','ld_entry','lp_entry','ld_entry_ready','lp_entry_ready','lp_centerline'):
            if name in markers:
                t=markers[name]['ms']
                require(type(t) is int and 0<=t<len(self.samples)*50 and t%50==0,'通道识别时刻')
                marks[name]=self.samples[t//50]
        # 仅给出首次达到测量分辨率的时刻，不由它推断转向原因或达标情况。
        for key,field in [('offset_1mm','road_offset_m'),('turn_1mrad','yaw_rad')]:
            for sample in self.samples:
                if abs(sample[field])>=.001:
                    marks[key]=sample
                    break
        post=None
        if 'cleared' in marks:
            after=self.samples[marks['cleared']['ms']//50+1:]
            if after:
                post=dict(closest_to_route=min(after,key=lambda s:abs(s['road_offset_m'])),
                          peak_speed=max(after,key=lambda s:abs(s['speed_mps'])))
        return dict(count=len(self.samples),depth_m=self.depth,width_m=2*self.half,
                    marks=marks,stops=self.stops,final=self.samples[-1],post=post,
                    left_lower=left,right_lower=right,road_lower=sweep['minimum']['boundary'],
                    transit=statistics(self.transit),whole=statistics(self.samples),
                    no_end_in_view_ms=self.blind,violations=sweep['violations'],unresolved=sweep['unresolved'])
