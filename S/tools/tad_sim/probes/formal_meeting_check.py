"""复算平行对向车的运动、净距和触发时刻。无服务、无主车控制、无正式结论。"""
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

from adapter import script_actor
from adapter.editable_world import ego_box, box
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_meeting import ORIGIN, Reference, matches
from formal_scene import BUNDLE
from pilot import positions, geometry
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def reverse_check(other):
    try:
        Reference.change(other,-1.,other['source_ms'])
    except ValueError as exc:
        reason = str(exc)
        require('不能为负' in reason,'负速度拒绝原因')
    else:
        raise ValueError('倒车脚本能力已变化，须重新核验')
    cmd = dict(op='script',kind='vehicle',id=21,speed=1.,route=[[ORIGIN[0]+85,other['y']]])
    old = script_actor.apply(script_actor.validate(cmd),other,other['source_ms'])
    new = script_actor.advance(old,old['source_ms']+50)
    require(new['x']>old['x'] and abs(new['yaw']-old['yaw'])==math.pi,'反向路线未产生预期掉头')
    return dict(rejection=reason,route_yaw_rad=[old['yaw'],new['yaw']])


def trial(row,vehicle,offset=0.):
    ref = Reference(row,vehicle)
    p = row['params']
    x,y = ORIGIN
    shape = vehicle['envelope_m']
    width = vehicle['dimensions']['width_m']
    half = p['width_m']/2
    speed = p.get('other_mps',1.)
    wait = ref.kind==1
    previous = ref.other
    result = {}
    # 只核对平移区段，从入口前 0.10 m 起，错车对照在该区段前已完成横移。
    for ms in range(0,60001,50):
        front = 36. if wait else 39.9+ms*.0015
        pose = SimpleNamespace(x=x+front-shape['front'],y=y+offset,yaw=0.,speed=0. if wait else 1.5)
        vehicle_state = ref.step(ms,pose)
        require(vehicle_state['source_ms']==ms and vehicle_state['yaw']==math.pi
                and 'route' not in vehicle_state and vehicle_state['source']=='S'
                and math.isclose(vehicle_state['x'],previous['x']-(.05 if ms else 0)*previous['speed'],
                                 abs_tol=1e-9,rel_tol=0), '对向车位移、航向或时间')
        previous = vehicle_state
        ex,ey = zip(*ego_box(pose,shape))
        ox,oy = zip(*box(vehicle_state))
        if ref.kind==5:
            require(abs(y+half-max(oy)-.2)<1e-8 and abs(max(oy)-min(oy)-width)<1e-8,
                    '对向车右墙或车宽')
        if ref.kind in (3,4,5) and ms<=100:
            require(vehicle_state['speed']==(speed if ms==100 else 0.), '入口启动时刻')
        if ref.stopped is not None:
            gap = min(ox)-max(ex)
            require(0<gap<=(1.5+speed)*.05+1e-8 and vehicle_state['speed']==0.
                    and min(ey)<=max(oy) and min(oy)<=max(ey),'脚本停车时的纵横净距')
            result.update(stop_gap_m=gap,stop_ms=ms)
            if ref.kind==4:
                result['reverse'] = reverse_check(ref.other)
            break
        if max(ex)>=min(ox) and max(ox)>=min(ex):
            gap = max(min(oy)-max(ey),min(ey)-max(oy))
            require(gap>0, '参考车身接触')
            if 'meet_ms' not in result:
                result.update(meet_ms=ms,station_m=min(ox)-x,between_m=gap,
                              closing_mps=pose.speed+vehicle_state['speed'])
                if ref.kind==5:
                    margin = min(ey)-y+half
                    require(40<min(ox)-x<80 and abs(gap-margin)<1e-8 and
                            abs(gap+margin-(2*half-2*width-.2))<1e-8,'平行会车余量')
                    result['ego_wall_m'] = margin
        if min(ex)>max(ox):
            require('meet_ms' in result and (ref.kind!=2 or vehicle_state['speed']==0.),'未观测到并行区段')
            result['past_ms'] = ms
            break
    else:
        raise ValueError('会车参考时限')
    require(ref.trigger==(None if ref.kind<3 else 100),'车头触发')
    return dict(result,trigger_ms=ref.trigger,offset_m=offset,frames=ms//50+1)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '须使用已关闭来源')
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    site = SiteMap.load(state,BUNDLE)
    car = yaml.safe_load(T100.read_bytes())
    width = car['dimensions']['width_m']
    records,grid = [],{}
    for i,row in enumerate(approved(state)[0]):
        if not matches(row):
            continue
        geometry(site,row)
        pos = positions(row)
        require(all(pos[k]['pose']==[ORIGIN[0]+s,ORIGIN[1],0.] for k,s in [('start',10),('goal',90)]),
                '主车起终点')
        p = row['params']
        case = row['cases'][0]
        data = dict(condition=row['id'],case=case,positions=list(range(i*3+1,i*3+4)),cid=digest(row))
        data['reference'] = trial(row,car,-2. if case=='S03-08-01' else 0.)
        require(('stop_ms' in data['reference'])==(case not in ('S03-08-01','S03-08-02')), '停车对照')
        if case=='S03-08-05':
            w,v = p['width_m'],p['other_mps']
            remaining = w-2*width-.2
            data.update(width_m=w,other_mps=v,remaining_m=remaining)
            grid[w,v] = data['condition']
            if remaining>0:
                offset = -w/2+car['envelope_m']['right']+remaining/2
                data['parallel'] = trial(row,car,offset)
                require('past_ms' in data['parallel'], '未完成平行错车')
        records.append(data)
    require(len(records)==43 and set(grid)=={(i/10,v) for i in range(28,41) for v in (.5,1.,1.5)}
            and ledger==digest_file(state/'batches.sqlite'), '会车矩阵或台账漂移')
    return dict(plan=PLAN,vehicle=digest_file(T100),formal_executed=0,source=closed.name,ledger=ledger,scope='仅平行直行参考，未运行 P1，未判稳定会车',
                speeds_mps=[.5,1.,1.5],matrix=[dict(width_m=w/10,ids=[grid[w/10,v] for v in (.5,1.,1.5)])
                                              for w in range(28,41)],records=records)


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
