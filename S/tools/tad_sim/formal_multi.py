"""Q20 多静障独立复算。视野、实际感知、转发、整车横断面及最近部位分别保留。"""
import math

from adapter.adapter_core import Pose2D, convex_polygons_distance, map_to_base
from adapter.editable_world import box, ego_box, object_id
from adapter.visibility import View
from first_cases import observation
from first_trace import sweep
from formal import require
from formal_scene import inputs, supported, event_supported
from formal_static_profile import ORIGIN, side_at_center


def arrangement(row,entries):
    """只用已加载的物体边界测量。运行中新增的 B 在动作生效后另计。"""
    require(row.get('category')=='S02' and (supported(row) or event_supported(row)), '非冻结多静障条件')
    p=row['params']
    commands=[e['command'] for e in entries]
    require(commands==[e['command'] for e in inputs(row)['barriers']] and
            all(e['at_ms']==0 for e in entries) and len({object_id(c) for c in commands})==len(commands),
            '多静障初态或对象编号')
    ox,oy=ORIGIN
    edges=[]
    for c in commands:
        xs,ys=zip(*box(c))
        edges.append(dict(id=object_id(c),s=[min(xs)-ox,max(xs)-ox],y=[min(ys)-oy,max(ys)-oy]))
    data=dict(initial=edges)
    if row['clause']=='Q20.7':
        require(len(edges)==1 and p['add']['front_gap_m'] in (5,10,15,20),'条件投放初态')
        return dict(data,pending_add=p['add'])
    if row['clause']=='Q20.5':
        a,b=edges
        gap=b['y'][0]-a['y'][1]
        outside=[a['y'][0]+1.5,4.5-b['y'][1]]
        require(a['s']==b['s']==[49.,51.] and abs(gap-p['middle_m'])<1.e-8
                and all(abs(v-p['outside_m'])<1.e-8 for v in outside),'中间和两外侧净宽')
        return dict(data,middle_m=gap,outside_m=outside)
    distances=[b['s'][0]-a['s'][1] for a,b in zip(edges,edges[1:])]
    contour=[convex_polygons_distance(box(a),box(b)) for a,b in zip(commands,commands[1:])]
    require(distances==p['gaps_m'] and min(contour)>0 and edges[0]['s']==[39.,41.],
            '纵向净距或障碍物重叠')
    if row['clause']=='Q20.2':
        require(abs(contour[0]-p['contour_gap_m'])<1.e-8,'交错障碍物最近轮廓间距')
    if row['clause']=='Q20.6':
        require(edges[1]['y']==[-1.5,4.5],'下游未横跨道路')
    return dict(data,longitudinal_m=distances,contour_m=contour)


def project(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    u=max(0.,min(1.,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return a[0]+u*dx,a[1]+u*dy


def nearest(poly,target):
    """角点投影到对方线段。并列最近的面均保留，已接触不推断单一部位。"""
    distance=convex_polygons_distance(poly,target)
    if distance==0:
        return dict(distance_m=0.,points=[],faces=[])
    candidates=[]
    names=('右侧','车头','左侧','车尾')
    for i,a in enumerate(poly):
        b=poly[(i+1)%4]
        for j,c in enumerate(target):
            d=target[j-1]
            candidates.extend([(a,project(a,c,d),names[i]),(b,project(b,c,d),names[i]),
                               (project(c,a,b),c,names[i])])
    near=[(a,b,k) for a,b,k in candidates if abs(math.dist(a,b)-distance)<1.e-8]
    require(near,'最近车身点无法复算')
    return dict(distance_m=distance,faces=sorted({k for a,b,k in near}),
                points=[dict(body=list(a),obstacle=list(b)) for a,b in sorted({(a,b) for a,b,k in near})])


def in_view(view,pose,obj):
    """理想感知的非零面积视野交集，暂不扣除遮挡。"""
    return bool(view.inside([map_to_base(point,pose) for point in box(obj)]))


def _span(seq,ms,details):
    if not seq or seq[-1]['last_ms']+50!=ms:
        seq.append(dict(first_ms=ms,entry=details))
    seq[-1].update(last_ms=ms,exit=details)


def _history(created_ms,obj):
    return dict(created_ms=created_ms,geometry={k:obj[k] for k in ('x','y','yaw','length','width')},
                in_view=[],visible=[],sections=[],forwarded=None,messages=0,closest=None,passed_ms=None)


class Passage:
    """仅接受 S02、默认感知、50 ms。真实运动以采样记录为准，区间安全性由 scan 独立复算。"""
    def __init__(self,shape,config):
        require(config==observation(),'多障碍感知配置变化')
        self.view=View(config)
        self.shape=shape
        self.objects={}
        self.published={}
        self.visits=[]
        self.frame_count=0
        self.total_m=0.
        self.previous=None
        self.last=None
        self.first_return=None

    def sample(self,frame):
        ms=frame['sim_ms']
        pose=Pose2D(frame['x'],frame['y'],frame['yaw'])
        obs=frame['observation']
        capture=obs['capture']
        require(ms==self.frame_count*50==obs['sample_ms']==obs['delivered_ms']==capture['ms']
                and obs['mode']=='ideal' and not obs['override'] and not capture['missed']
                and not capture['false_ids'] and not capture['offsets_m'],'多障碍感知时刻或干预')
        self.frame_count+=1
        ids=[v['id'] for v in frame['objects']]
        seen=capture['ids']
        require(len(set(ids))==len(ids) and len(set(seen))==len(seen) and set(seen)<=set(ids)
                and self.objects.keys()<=set(ids),'障碍物缺失、重复或虚假观测')
        self.published[ms]=[str(k) for k in seen]
        poly=ego_box(pose,self.shape)
        if self.previous:
            self.total_m+=sweep(self.previous,pose,0.)[0]
        self.previous=pose
        x,y=ORIGIN
        mark=dict(s_m=pose.x-x,lateral_m=pose.y-y,yaw=pose.yaw,speed_mps=frame['speed'],distance_m=self.total_m)
        self.last=dict(ms=ms,**mark)
        if max(b for a,b in poly)>y+1.5:
            _span(self.visits,ms,mark)
        elif self.visits and self.first_return is None and min(b for a,b in poly)>=y-1.5:
            self.first_return=dict(ms=ms,**mark)
        for obj in frame['objects']:
            key=obj['id']
            if key not in self.objects:
                require(obj['created_ms']==ms,'缺少实体生效帧')
                self.objects[key]=_history(ms,obj)
            item=self.objects[key]
            require(obj['created_ms']==item['created_ms'] and obj['kind']=='static' and obj['source']=='S'
                    and obj['speed']==0 and all(obj[k]==v for k,v in item['geometry'].items()),
                    '静障几何、代次或来源变化')
            inside=in_view(self.view,pose,obj)
            if inside:
                _span(item['in_view'],ms,mark)
            if key in seen:
                require(inside,'观测到视野外的障碍物')
                _span(item['visible'],ms,mark)
            target=box(obj)
            if item['closest'] is None or convex_polygons_distance(poly,target)<item['closest']['distance_m']:
                item['closest']=dict(ms=ms,pose=mark,**nearest(poly,target))
            if item['passed_ms'] is None and min(u for u,v in poly)>max(u for u,v in target):
                item['passed_ms']=ms
            if obj['yaw']==0:
                side=side_at_center(poly,obj['x'],obj['y']-obj['width']/2,obj['y']+obj['width']/2)
                if side is not None:
                    sections=item['sections']
                    if not sections or sections[-1]['side']!=side or sections[-1]['last_ms']+50!=ms:
                        sections.append(dict(side=side,first_ms=ms,entry=mark))
                    sections[-1].update(last_ms=ms,exit=mark)
        return mark

    def forwarded(self,ms,source_ms,identities,proof):
        require(ms==self.last['ms'] and source_ms<=ms and self.published.get(source_ms)==identities,
                '规划转发时刻或对象与感知不符')
        for key in identities:
            item=self.objects[int(key)]
            item['messages']+=1
            if item['forwarded'] is None:
                item['forwarded']=dict(ms=ms,source_ms=source_ms,proof=proof)

    def finish(self):
        require(self.frame_count and self.objects,'无多障碍运动或对象')
        for item in self.objects.values():
            item['in_view_frames']=sum(1+(s['last_ms']-s['first_ms'])//50 for s in item['in_view'])
            item['visible_frames']=sum(1+(s['last_ms']-s['first_ms'])//50 for s in item['visible'])
            item['not_seen_in_view_frames']=item['in_view_frames']-item['visible_frames']
            item['status']=('未进入视野' if not item['in_view'] else '在视野内未观测'
                            if not item['visible'] else '已观测未见转发' if not item['forwarded'] else '已转发')
        return dict(frames=self.frame_count,objects={str(k):v for k,v in self.objects.items()},
                    left_lane_visits=self.visits,first_full_return=self.first_return,final=self.last)
