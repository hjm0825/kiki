"""只为未解的 45 度组合选择转向时机。采样分数仅用于搜索，结果另做连续验证。"""
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import differential_evolution

from adapter.editable_world import box
from formal import PLAN,approved,digest,require
from formal_gate_path import segments,certify
from formal_passage import inputs,supported
from formal_native_inputs import frozen_car
from probes.isolated import ROOT


def search(row,car):
    shape = car['envelope_m']
    rmin = car['dimensions']['wheelbase_m']/math.tan(math.radians(car['equivalent_front_steer_limit_deg']))
    r = rmin+.0001
    walls = [e['command'] for e in inputs(row)['barriers']]
    p = row['params']
    yaw = math.radians(p['yaw_deg'])
    sign = math.copysign(1.,yaw)
    offset = p['offset_m']
    dx,dy = [(shape[a]-shape[b])/2 for a,b in [('front','rear'),('left','right')]]
    hl,hw = [(shape[a]+shape[b])/2 for a,b in [('front','rear'),('left','right')]]
    ca,sa = math.cos(yaw),math.sin(yaw)
    grid = np.linspace(0.,1.,51)
    half = grid[:-1]
    scale = np.r_[grid,half,grid[::-1]]
    wx,wy,L,W = (np.array([[item[key]] for item in walls]) for key in ('x','y','length','width'))
    def score(args):
        degrees,lateral,before,span = args
        h = sign*math.radians(degrees)
        c,s = math.cos(h),math.sin(h)
        angle = scale*h
        angle[len(grid):len(grid)+len(half)] = h
        C,S = np.cos(angle),np.sin(angle)
        sx,sy = 200.-lateral*s-before*c,370.+offset+lateral*c-before*s
        ax = sign*r*(np.sin(grid*h)-s)
        ay = sign*r*(c-np.cos(grid*h))
        x = sx+np.r_[ax,span*half*c,span*c-ax[::-1]]+dx*C-dy*S
        y = sy+np.r_[ay,span*half*s,span*s-ay[::-1]]+dx*S+dy*C
        # 兼顾转弯前后的水平段，避免把穿墙的直线误列为候选。
        x = np.r_[np.linspace(190.+dx,x[0],101),x,np.linspace(x[-1],210.+dx,101)]
        y = np.pad(y,101,mode='edge')
        C = np.pad(C,101,mode='edge')
        S = np.pad(S,101,mode='edge')
        road = 3.-np.abs(y-370.)-hl*np.abs(S)-hw*np.abs(C)
        X,Y = x-wx,y-wy
        a,b = np.abs(C*ca+S*sa),np.abs(S*ca-C*sa)
        sep = np.maximum.reduce([np.abs(X*ca+Y*sa)-L/2-hl*a-hw*b,
                                 np.abs(Y*ca-X*sa)-W/2-hl*b-hw*a,
                                 np.abs(X*C+Y*S)-hl-L*a/2-W*b/2,
                                 np.abs(Y*C-X*S)-hw-L*b/2-W*a/2])
        return -float(min(road.min(),sep.min()))
    fit = differential_evolution(score,[(20,65),(-.55,.55),(-2.,3.),(0.,4.)],seed=55,
                                 maxiter=75,popsize=10,tol=.0002,polish=False,workers=1)
    degrees,lateral,before,span = map(float,fit.x)
    path = segments(offset,sign*math.radians(degrees),before,span-before,r,lateral)
    result = certify(path,rmin,shape,[box(w) for w in walls])
    return dict(sample_score_m=-fit.fun,search=list(map(float,fit.x)),verified=result)


def check(closed,base):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    car = frozen_car()
    records = []
    previous = json.loads(base.read_bytes())
    require(previous['plan']==PLAN and previous['source']==closed.name,'参考来源')
    selected = [(i,r) for i,r in enumerate(rows) if supported(r)]
    require(previous['formal_executed']==0 and len(previous['records'])==len(selected)==120 and
            len({v['cid'] for v in previous['records']})==120,'初筛原始范围')
    for (index,expected),item in zip(selected,previous['records'],strict=True):
        require(item['cid']==digest(expected) and item['positions']==[3*index+j for j in (1,2,3)]
                and item['clause']==expected['clause'],'原始位置、顺序或条件')
        if item['status']!='未找到参考路线':
            continue
        i = (item['positions'][0]-1)//3
        row = rows[i]
        require(row['clause']=='Q21.4' and abs(row['params']['yaw_deg'])==45 and
                item['cid']==digest(row) and item['positions']==[i*3+j for j in (1,2,3)],'未解范围')
        records.append(dict(cid=item['cid'],positions=item['positions'],**search(row,car)))
    require(len(records)==6,'组合覆盖')
    return dict(plan=PLAN,source=closed.name,previous=digest(previous),records=records,formal_executed=0)


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve(),Path(sys.argv[2])),ensure_ascii=False,indent=2))
