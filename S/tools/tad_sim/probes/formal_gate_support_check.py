"""由角点绕瞬心运动的解析投影独立核对参考路线，不调用原路线插值及扫掠函数。"""
import json
import math
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_native_inputs import frozen_car
from formal_passage import inputs,supported
from probes.isolated import ROOT


def extent(A,B,start,end):
    lo,hi = sorted((start,end))
    a = A*math.cos(lo)+B*math.sin(lo)
    b = A*math.cos(hi)+B*math.sin(hi)
    low,high = min(a,b),max(a,b)
    base = math.atan2(B,A)
    for k in range(math.ceil((lo-base)/math.pi),math.floor((hi-base)/math.pi)+1):
        val = (-1 if k%2 else 1)*math.hypot(A,B)
        low,high = min(low,val),max(high,val)
    return low,high


def support(start,length,angle,corners,walls):
    x,y,h = start
    if angle:
        R = length/angle
        cx,cy = x-R*math.sin(h),y+R*math.cos(h)
        finish = cx+R*math.sin(h+angle),cy-R*math.cos(h+angle),h+angle
    else:
        finish = x+length*math.cos(h),y+length*math.sin(h),h
    def project(axis):
        u,v = math.cos(axis),math.sin(axis)
        if angle:
            spans = [extent(a,R-b,h-axis,h+angle-axis) for a,b in corners]
            mid = cx*u+cy*v
            return mid+min(s[0] for s in spans),mid+max(s[1] for s in spans)
        dots = [a*math.cos(h-axis)-b*math.sin(h-axis) for a,b in corners]
        base = x*u+y*v
        end = finish[0]*u+finish[1]*v
        return min(base,end)+min(dots),max(base,end)+max(dots)
    x0,x1 = project(0.)
    y0,y1 = project(math.pi/2)
    result = [min(x0-150.,250.-x1,y0-367.,373.-y1)]
    for wall in walls:
        sep = -math.inf
        for axis in (wall['yaw'],wall['yaw']+math.pi/2,h+angle/2,h+angle/2+math.pi/2):
            center = wall['x']*math.cos(axis)+wall['y']*math.sin(axis)
            d = axis-wall['yaw']
            r = (wall['length']*abs(math.cos(d))+wall['width']*abs(math.sin(d)))/2
            lo,hi = project(axis)
            sep = max(sep,center-r-hi,lo-center-r)
        result.append(sep)
    return finish,min(result)


def verify(row,car,path):
    q = car['envelope_m']
    corners = [(a,b) for a in (-q['rear'],q['front']) for b in (-q['right'],q['left'])]
    walls = [e['command'] for e in inputs(row)['barriers']]
    require(len(walls)==2,'墙体数量')
    pos = (160.,370.,0.)
    minimum = math.inf
    peak = 0.
    intervals = 0
    for length,angle in path:
        require(math.isfinite(length) and math.isfinite(angle) and 0<=length<=100 and
                abs(angle)<math.pi and (length>0 or angle==0),'弧段范围')
        steer = math.degrees(math.atan2(car['dimensions']['wheelbase_m']*abs(angle),length))
        require(steer<=car['equivalent_front_steer_limit_deg']+1e-10,'前轮转角')
        peak = max(peak,steer)
        count = max(1,math.ceil(abs(angle)/.015))
        for _ in range(count):
            pos,gap = support(pos,length/count,angle/count,corners,walls)
            require(gap>1.e-7,'角点区间投影未能分离 '+row['id']+' '+str(gap))
            minimum = min(minimum,gap)
            intervals += 1
    require(math.dist(pos,(240.,370.,0.))<1.e-7,'后轴终点和航向')
    return dict(max_steer_deg=peak,support_lower_m=minimum,pieces=intervals)


def check(closed,first,second):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows = approved(closed/'S/runs/tad-sim')[0]
    car = frozen_car()
    a,b = [json.loads(p.read_bytes()) for p in (first,second)]
    require(a['plan']==b['plan']==PLAN and a['source']==b['source']==closed.name
            and a['formal_executed']==b['formal_executed']==0 and b['previous']==digest(a),'两次搜索来源')
    extra = {r['cid']:r for r in b['records']}
    selected = [(i,r) for i,r in enumerate(rows) if supported(r)]
    require(len(extra)==len(b['records'])==6 and len(selected)==120 and
            set(extra)=={v['cid'] for v in a['records'] if v['status']=='未找到参考路线'},'搜索覆盖')
    records = []
    for (i,row),old in zip(selected,a['records'],strict=True):
        key = digest(row)
        ref = extra.get(key,old)
        require(key==ref['cid']==old['cid'] and old['positions']==ref['positions']==[i*3+j for j in (1,2,3)],
                '参考条件或位置')
        data = ref.get('verified',old)
        result = {}
        if data and 'segments' in data:
            result = verify(row,car,data['segments'])
            result['reference'] = '再搜索' if key in extra else '原搜索'
        records.append(dict(cid=key,positions=old['positions'],**result))
    return dict(plan=PLAN,source=closed.name,previous=[digest(a),digest(b)],records=records,formal_executed=0)


if __name__=='__main__':
    print(json.dumps(check(*[Path(k).resolve() for k in sys.argv[1:]]),ensure_ascii=False,indent=2))
