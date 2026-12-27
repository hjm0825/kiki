"""Q21.3、Q21.4 固定旋转门洞的构造与逆向量测。独立于正式派发范围。"""
from functools import lru_cache
import gzip
import hashlib
import json
import math

from adapter.editable_world import box,ego_box,schedule
from adapter.adapter_core import convex_polygons_distance,Pose2D
from formal import digest,require
from formal_narrow import ORIGIN
from formal_scene import PLAN,_source


@lru_cache(maxsize=1)
def _ids(path,stamp):
    blob=gzip.decompress(path.read_bytes())
    require(hashlib.sha256(blob).hexdigest()==PLAN,'旋转门洞计划摘要')
    ids=frozenset(digest(r) for r in json.loads(blob)['conditions']
                  if r['category']=='S03' and r['clause'] in ('Q21.3','Q21.4') and r['cases']==['S03-01'])
    require(len(ids)==54,'旋转门洞覆盖')
    return ids


def matches(row):
    path=_source()
    st=path.stat()
    return digest(row) in _ids(path,(st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size))


def _geometry(row):
    require(matches(row),'未冻结的旋转门洞')
    p=row['params']
    require(p['extend_walls_to_edges'] and not p['preset_narrow'] and
            (p['road_length_m'],p['road_width_m'],p['s_m'],p['depth_m'],p['width_m'],
             p['start_m'],p['goal_m'],p['ego_yaw_deg'],p['ego_offset_m'])==(100,6,50,1,1.8,10,90,0,0),
            '门洞尺寸、道路或主车位姿')
    return Pose2D(ORIGIN[0]+p['s_m'],ORIGIN[1]+p['offset_m'],math.radians(p['yaw_deg']))


def inputs(row):
    """两端面都要到达路界。矩形墙最短外延量由近端外角决定，外伸部分保留在真值中。"""
    p=row['params']
    pose=_geometry(row)
    c,s=math.cos(pose.yaw),math.sin(pose.yaw)
    entries=[]
    for idx,sign in enumerate((1,-1),1):
        outer=(p['road_width_m']/2-sign*p['offset_m']+p['depth_m']/2*abs(s))/c
        inner=p['width_m']/2
        axis=sign*(inner+outer)/2
        cmd=dict(op='add',id=idx,x=pose.x-axis*s,y=pose.y+axis*c,yaw=pose.yaw,
                 length=p['depth_m'],width=outer-inner,height=1.)
        entries.append(dict(event=f'door_{idx}',at_ms=0,command=cmd))
    return dict(barriers=schedule(entries),draft={})


def measure(row,entries,shape):
    """由实体四角回算内侧线段、沿路直行的共同净宽和门洞中心参考位姿的道路余量。"""
    pose=_geometry(row)
    p=row['params']
    c,s=math.cos(pose.yaw),math.sin(pose.yaw)
    require(len(entries)==2,'门洞须有两侧墙')
    faces=[]
    extra=[]
    for idx,entry in enumerate(schedule(entries),1):
        o=entry['command']
        require(entry['at_ms']==0 and entry['event']==f'door_{idx}' and o['op']=='add' and o['id']==idx
                and o['height']==1. and o['yaw']==pose.yaw,'门洞动作身份与姿态')
        sign=1 if idx==1 else -1
        points=[]
        for x,y in box(o):
            dx,dy=x-pose.x,y-pose.y
            along=c*dx+s*dy
            side=sign*(c*dy-s*dx)
            points.append((side,along,x,y))
        inner=sorted(points)[:2]
        outer=sorted(points)[2:]
        for face in (inner,outer):
            require(abs(face[0][0]-face[1][0])<1e-8 and
                    all(abs(v-ref)<1e-8 for v,ref in zip(sorted(b[1] for b in face),(-.5,.5))),
                    '旋转后端面位置或深度')
        require(all(abs(b[0]-.9)<1e-8 for b in inner),'门洞相对中心净宽')
        wall_edge=[sign*(b[3]-ORIGIN[1])-3 for b in outer]
        require(abs(min(wall_edge))<1e-8 and abs(max(wall_edge)-abs(s))<1e-8,'侧墙外端没有按最小外延接到路界')
        extra.append(max(wall_edge))
        faces.append([v[2:] for v in sorted(inner,key=lambda b:b[1])])
    observed=[math.dist(a,b) for a,b in zip(*faces)]
    gap=min(v[1] for v in faces[0])-max(v[1] for v in faces[1])
    require(all(abs(w-1.8)<1.e-8 for w in observed) and abs(gap-p['straight_gap_m'])<=5.0001e-7,
            '端面净宽或直行共同宽度')
    poly=ego_box(pose,shape)
    margin=[3-max(sign*(y-ORIGIN[1]) for _,y in poly) for sign in (1,-1)]
    return dict(inner_faces=faces,widths_m=observed,straight_gap_m=gap,
                wall_overhang_m=extra,straight_space_m=gap-shape['left']-shape['right'],
                centered_reference=dict(pose=[pose.x,pose.y,pose.yaw],road_margin_m=margin,
                    wall_clearance_m=[convex_polygons_distance(poly,box(e['command'])) for e in entries]))
