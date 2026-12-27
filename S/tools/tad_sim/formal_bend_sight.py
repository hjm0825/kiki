"""S 弯第二段的有限弧面视线对照。暴露目标点须在视域内，且射线未先交任一墙面。"""
from math import ceil,cos,pi,sin

import numpy as np

from adapter.adapter_core import Pose2D
from adapter.visibility import View
from first_cases import observation
from formal import require


def faces(turns):
    for arc in turns:
        c,s = cos(arc.start.yaw),sin(arc.start.yaw)
        center = np.array([arc.start.x-arc.sign*arc.radius*s,arc.start.y+arc.sign*arc.radius*c])
        axes = np.array([[c,s],[arc.sign*s,-arc.sign*c]])
        for offset in (arc.width/2,-arc.width/2):
            yield center,axes,arc.radius-arc.sign*offset


def clear(origin,targets,walls):
    delta = targets-origin
    a = (delta*delta).sum(axis=1)
    require(np.all(a>0),'目标与观测点重合')
    ok = np.ones(len(a),dtype=bool)
    for center,axes,radius in walls:
        x = origin-center
        b = (delta*x).sum(axis=1)
        disc = b*b-a*(x@x-radius**2)
        root = np.sqrt(np.maximum(disc,0))
        for t in ((-b-root)/a,(-b+root)/a):
            mask = (disc>=-1e-10)&(t>0)&(t<1-1e-8)&ok
            if mask.any():
                local = (x+delta[mask]*t[mask,None])@axes.T
                ok[mask] = ~np.all(local>=-1e-9,axis=1)
    return ok


def reference(turns):
    first,second = turns
    cfg = observation()
    view = View(cfg)
    require(view.opaque and view.origin==(0.,0.) and not view.exclusions and len(view.bounds)==4 and
            cfg['hz']==20 and cfg['yaw_deg']==0,'视域或遮挡配置')
    walls = tuple(faces(turns))
    # 目标按弧面长度均分，单段至多 5 厘米，排除共用端面。
    targets = []
    labels = []
    for side,offset in (('左',second.width/2),('右',-second.width/2)):
        r = second.radius-offset*second.sign
        count = ceil(pi*r/2/.05)
        for i in range(1,count+1):
            angle = pi/2*(i/count)
            p = second.pose(angle,offset)
            targets.append((p.x,p.y))
            labels.append(dict(side=side,angle=angle,wall_s_m=r*angle))
    points = np.array(targets)
    length = first.radius*pi/2
    visible = {}
    blocked = {}
    for i in range(ceil(length/.05)):
        distance = i*.05
        pose = first.pose(distance/first.radius)
        origin = np.array([pose.x,pose.y])
        c,s = cos(pose.yaw),sin(pose.yaw)
        local = (points-origin)@np.array([[c,-s],[s,c]])
        mask = np.ones(len(local),dtype=bool)
        for a,b,d in view.bounds:
            mask &= (local[:,0]*a+local[:,1]*b+d>=0)
        if not mask.any():
            continue
        ids = np.flatnonzero(mask)
        allowed = clear(origin,points[ids],walls)
        for k in np.flatnonzero(allowed):
            j = ids[k]
            label = labels[j]
            if label['side'] not in visible:
                visible[label['side']] = dict(**label,frame=i,ms=50*i,s_m=distance,to_joint_m=length-distance,
                    origin=origin.tolist(),target=points[j].tolist(),base=local[j].tolist())
        if not blocked and not allowed.any():
            blocked = dict(frame=i,in_view=len(ids),s_m=distance)
        if len(visible)==2:
            break
    return dict(targets=len(points),first_all_occluded=blocked,first_visible=visible)
