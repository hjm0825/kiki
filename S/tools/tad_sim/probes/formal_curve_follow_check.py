"""对照 Q22.7 两种净距和前车运动。采样复核不授予场景或正式判定资格。"""
from itertools import product
import json
import math
from pathlib import Path
import sys

import yaml

from adapter.editable_world import box, ego_box
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_curve_follow import Route
from probes.formal_bend_check import export_probe
from probes.isolated import ROOT
from release_store import digest_file


def trace(params,shape):
    v,r = params['front_mps'],params['radius_m']
    road = Route(r,params['angle_deg']//90)
    require(params['angle_deg']==90*road.sign and params['observe_s']==150 and params['front_vehicle']=='T100'
            and params['front_rear_axle_to_entry_m']==20 and params['gap_m']==5 and params['lane_m']==3
            and params['limit_mps']==1.5 and params['ego_mps']==0 and not params['overtake'],'弯道跟车初态')
    separation = 5+shape['rear']+shape['front']
    marks,extrema = {},{}
    prev = None
    arc_distance = 0.
    for ms in range(0,150001,50):
        s = v*ms/1000-20
        front = road.pose(s)
        actor = road.actor(s,v,shape)
        require(abs(road.station((front.x,front.y))-s)<1e-9 and
                all(math.dist(a,b)<1e-9 for a,b in zip(ego_box(front,shape),box(actor))),
                '后轴里程或包络中心漂移')
        if prev:
            # 里程在接缝处拆分。在纯圆弧内从两个后轴坐标反算弧长。
            chord = math.hypot(front.x-prev.x,front.y-prev.y)
            turn = abs(front.yaw-prev.yaw)
            if s<=0 or s-v*.05>=road.length:
                require(abs(chord-v*.05)<1e-9,'直段实速')
            elif 0<=s-v*.05 and s<=road.length:
                require(abs(2*r*math.asin(chord/(2*r))-v*.05)<1e-9,'圆弧实速')
            require(turn<=v*.05/r+1e-10,'航向跳变')
            arc_distance += turn*r
        prev = front
        # 等后轴里程差是量测器的移动标尺，仅在首帧与静止主车初态重合。
        ego = road.pose(s-separation)
        gaps = road.measure(ego,front,shape)
        require(min(gaps.values())>0,'量测对照发生接触')
        if not ms:
            require(all(abs(n-5)<1e-9 for n in gaps.values()),'初始净间距')
        phase = 'approach' if s<0 else 'curve' if s<road.length else 'exit'
        marks.setdefault(phase,dict(ms=ms,station_m=s,**gaps))
        for key,n in gaps.items():
            if key not in extrema or n<extrema[key]['value']:
                extrema[key] = dict(ms=ms,value=n)
    require(abs(arc_distance-road.length)<1e-8 and
            marks['curve']['ms']==math.ceil(20000/v/50)*50 and
            marks['exit']['ms']==math.ceil((20+road.length)/v*20)*50,'弧长或首次到达帧')
    return dict(reference_frames=3001,marks=marks,minima=extrema,arc_m=arc_distance,
                exit_s=(20+road.length)/v,last_station_m=s)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核验已关闭的来源')
    rows,scope,*_ = approved(closed/'S/runs/tad-sim')
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    records = []
    keys = set()
    for i,row in enumerate(rows):
        if row['category']!='S04' or row['clause']!='Q22.7':
            continue
        p = row['params']
        keys.add((p['angle_deg'],p['radius_m'],p['front_mps']))
        require(digest(row) not in scope,'弯道跟车不得沿用借道例外')
        records.append(dict(condition=row['id'],cid=digest(row),positions=[i*3+j for j in (1,2,3)],
                            angle_deg=p['angle_deg'],radius_m=p['radius_m'],speed_mps=p['front_mps'],
                            **trace(p,shape)))
    require(len(records)==24 and keys==set(product((-90,90),(5,10,15,20),(.5,.8,1.))),'跟车方向、半径、速度矩阵')
    return dict(plan=PLAN,vehicle=digest_file(T100),source=closed.name,formal_executed=0,
                scope='主车仅作为等里程差量测标尺，未模拟 P1 驾驶，不作连续安全判定',
                export_comparison=[export_probe(r) for r in (5,10,15,20)],records=records)


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),allow_nan=False,ensure_ascii=False,indent=2))
