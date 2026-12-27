"""Q22.22 参考横移曲线。中心纵向匀速，车身航向取曲线切向，速度分量分开。"""
import math
from adapter.editable_world import box, ego_box
from formal import require


def offset(p,distance):
    direction = 1 if p['side']=='左' else -1
    outward = 'at_m' in p
    base = 0 if outward else 3
    depth = p['shift_m']*(1 if outward else -1)
    if not depth:
        return direction*base,0.
    widths = p['out_back_m'] if 'out_back_m' in p else [p['shift_length_m']]
    for length in widths:
        if distance<length:
            if distance<=0:
                return direction*base,0.
            angle = math.pi*distance/length
            return (direction*(base+depth*(1-math.cos(angle))/2),
                    direction*depth*math.pi*math.sin(angle)/(2*length))
        distance -= length
        base += depth
        depth = -depth
    return direction*base,0.


class Merge:
    def __init__(self,p,vehicle):
        require(p['profile']=='半余弦' and p['side'] in ('左','右') and p['lane_m']==3 and
                p['ego_start_m']==10 and p['length_m']==200 and not p['overtake'],'切入切出几何')
        self.p = p
        self.shape = vehicle['envelope_m']
        self.dims = vehicle['dimensions']
        self.x0 = 10+self.shape['front']+p['gap_m']+self.dims['length_m']/2
        self.start = self.gap = self.previous = None
        self.last = -50

    def step(self,ms,pose):
        require(ms==self.last+50,'横移时钟')
        self.last = ms
        p = self.p
        v = p['speed_mps']
        d = ms*v/1000
        x = self.x0+d
        gap = x-self.dims['length_m']/2-max(a for a,b in ego_box(pose,self.shape))
        delta = p['at_m']-d if 'at_m' in p else gap-p['trigger_gap_m']
        if self.start is None and self.previous is not None and self.previous>0>=delta:
            self.start,self.gap = ms,gap
        self.previous = delta
        y,slope = offset(p,0 if self.start is None else v*(ms-self.start)/1000)
        actor = dict(id=1,source='S',kind='vehicle',length=self.dims['length_m'],width=self.dims['width_m'],
                     height=self.dims['height_m'],x=x,y=y,yaw=math.atan(slope),speed=math.hypot(v,slope*v))
        actors = [actor]
        if 'ahead_gap_m' in p:
            actors.append(dict(actor,id=2,x=x+actor['length']+p['ahead_gap_m'],y=0.,yaw=0.,speed=p['ahead_mps']))
        return actors
