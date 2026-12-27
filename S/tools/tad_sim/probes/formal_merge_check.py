"""按参考位姿核验横移真值与首次实际占道，不评价主车的避让或目标切换。"""
from collections import defaultdict
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

from adapter.editable_world import box, ego_box
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_merge import Merge
from probes.isolated import ROOT
from release_store import digest_file


def verify(row,vehicle):
    p = row['params']
    program = Merge(p,vehicle)
    direction = 1 if p['side']=='左' else -1
    speed = p['speed_mps']
    # 切出用同速标尺。切入用 1.5 m/s 接近至触发，随后等速，单独量测对象运动。
    events = {}
    peak = 0.
    margin = 10.
    prior = None
    x = 10.
    for ms in range(0,90001,50):
        if ms:
            x += .05*(speed if 'at_m' in p or program.start is not None else 1.5)
        ego = SimpleNamespace(x=x,y=0.,yaw=0.)
        actors = program.step(ms,ego)
        a = actors[0]
        xs,ys = zip(*box(a))
        front = max(u for u,v in ego_box(ego,program.shape))
        gap = min(xs)-front
        along = a['speed']*math.cos(a['yaw'])
        require(abs(along-speed)<1e-9 and (not prior or abs(a['x']-prior['x']-speed*.05)<1e-9),
                '未保持指定纵向速度')
        if not ms:
            require(abs(gap-p['gap_m'])<1e-8,'初始净距')
        if len(actors)==2:
            require(abs(min(u for u,v in box(actors[1]))-max(xs)-10)<1e-8 or a['yaw']!=0,'额外前车初距')
        if ms==program.start:
            if 'at_m' in p:
                require(ms==25000,'切出里程')
            else:
                require(gap<=p['trigger_gap_m']<min(u for u,v in box(prior))-front+1.5*.05,'首次触发距离')
        edge = [direction*y for y in ys]
        margin = min(margin,min(edge)+1.5,4.5-max(edge))
        peak = max(peak,a['speed'])
        def mark(key):
            events.setdefault(key,dict(ms=ms,gap_m=gap,center_y_m=direction*a['y']))
        if a['yaw']!=0:
            mark('moving')
        if min(edge)<=1.5<=max(edge):
            mark('touch')
        if 'at_m' in p:
            if min(edge)>1.5:
                mark('out')
        elif min(edge)<1.5:
            mark('intrude')
            if max(edge)<1.5:
                mark('inside')
        prior = a
    require(program.start is not None and margin>0 and abs(a['yaw'])<1e-12 and
            abs(direction*a['y']-(3 if 'at_m' in p or p['shift_m']<3 else 0))<1e-9,'未触发、越界或未回正')
    if p['shift_m']==3:
        require(program.start<events['moving']['ms']<=events['touch']['ms']<
                events['out' if 'at_m' in p else 'inside']['ms'],'压线与驶离顺序')
    else:
        require('touch' not in events and 'intrude' not in events and
                ('moving' in events)==bool(p['shift_m']),'未切入反例')
    return dict(trigger_ms=program.start,trigger_gap_m=program.gap,peak_speed_mps=peak,
                sampled_margin_m=margin,events=events)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '只读关闭来源')
    vehicle = yaml.safe_load(T100.read_bytes())
    records,mirrors = [],defaultdict(dict)
    for i,row in enumerate(approved(closed/'S/runs/tad-sim')[0]):
        if row['category']=='S04' and row['clause']=='Q22.22':
            item = verify(row,vehicle)
            params = dict(row['params'])
            side = params.pop('side')
            mirrors[digest(params)][side] = item
            records.append(dict(cid=digest(row),condition=row['id'],case=row['cases'][0],
                                positions=[i*3+j for j in (1,2,3)],**item))
    require(len(records)==40 and len(mirrors)==20 and all(v['左']==v['右'] for v in mirrors.values()),
            '镜像对应关系或距离漂移')
    return dict(plan=PLAN,vehicle=digest_file(T100),source=closed.name,formal_executed=0,records=records,
                scope='参考轮廓与离散压线时刻，不代表实际跟随或连续安全')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),allow_nan=False,ensure_ascii=False,indent=2))
