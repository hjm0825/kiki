"""将内移路线和前进约束按原条件逐项核对。"""
import json
import math
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_bend import arcs,matches
from formal_bend_limit import forward_limit
from formal_bend_offset import course,clearance
from formal_native_inputs import frozen_car
from probes.isolated import ROOT


def check_course(path):
    # 独立按弧长积分切向。定曲率和线性曲率过渡的分段边界均单列。
    A,L,D = path.arc,path.L,path.straight
    start = path.pose(0.)
    z = complex(start.x,start.y)
    require(abs(z-complex(0.,path.sign*(path.R-path.r)))<1.e-10 and start.yaw==0.,'弯道入口')
    lengths = [A] if not L else [A,L,2*D,L,A]
    slopes = [1/path.r] if not L else [1/path.r,0.,0.,-1/path.r,-1/path.r]
    k,h,s = 1/path.r,0.,0.
    error = 0.
    for length,next_k in zip(lengths,slopes,strict=True):
        n = 64
        def direction(x):
            angle = h+length*(k*x+(next_k-k)*x*x/2)
            return complex(math.cos(angle),path.sign*math.sin(angle))
        for j in range(n):
            z += length/(6*n)*(direction(j/n)+4*direction((j+.5)/n)+direction((j+1)/n))
            q = path.pose(min(path.length,s+length*(j+1)/n))
            v = direction((j+1)/n)
            error = max(error,abs(z-complex(q.x,q.y)),abs(v-complex(math.cos(q.yaw),math.sin(q.yaw))))
        s += length
        h += length*(k+next_k)/2
        k = next_k
    require(error<1.e-7 and abs(s-path.length)<1.e-9,'弧长积分、姿态或衔接不符')
    return error


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    prior = json.loads(previous.read_bytes())
    rows = [(i,r) for i,r in enumerate(approved(closed/'S/runs/tad-sim')[0]) if matches(r)]
    require(prior['plan']==PLAN and prior['source']==closed.name and prior['formal_executed']==0
            and len(rows)==len(prior['records'])==120,'弯道来源')
    car = frozen_car()
    q = car['envelope_m']
    records = []
    for (i,r),item in zip(rows,prior['records'],strict=True):
        turns = arcs(r)
        a = turns[0]
        require(item['cid']==digest(r) and item['positions']==[3*i+j for j in (1,2,3)]
                and (a.radius,a.width,a.sign*90)==(item['R'],item['W'],item['sign']),'弯道配置')
        limit = forward_limit(a.radius,a.width,q)
        data = dict(cid=item['cid'],positions=item['positions'])
        if 'cells' in item:
            require(limit is None and (item['ramp_m']>0)==(len(turns)==2),'相互矛盾的路线或转向跳变')
            path = course(a.radius,item['offset_m'],a.sign,item['ramp_m'])
            bounds = clearance(path,q,turns)
            require(bounds and bounds['lower_m']==item['lower_m'] and bounds['cells']==item['cells']
                    and path.length==item['length_m'] and path.r==item['radius_m']
                    and math.degrees(math.atan(car['dimensions']['wheelbase_m']/path.r))==
                    item['peak_steer_deg']<=car['equivalent_front_steer_limit_deg'],'连续曲墙或转角')
            data.update(integration_error=check_course(path))
        else:
            require(limit and a.width==1.6 and a.radius in (4,6,8),'没有连续路线也未排除')
            data.update(first_sector_limit=limit)
        records.append(data)
    require(sum('first_sector_limit' in v for v in records)==12,'单向前进限制范围')
    return dict(plan=PLAN,source=closed.name,previous=digest(prior),records=records,formal_executed=0,
                scope='前进且无侧滑，后轴始终在两面墙之间跨越完整第一扇区。倒车及其他进入方式不在此结论中。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve(),Path(sys.argv[2])),ensure_ascii=False,indent=2))
