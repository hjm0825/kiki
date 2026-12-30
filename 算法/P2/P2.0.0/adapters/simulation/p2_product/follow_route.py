"""Reconstruct LP inputs on the *recorded* GP polyline, off the SDK tick."""
from itertools import groupby
import math

from .scenarios import SPEC, digest, header
from .traffic_window import _finite, _near, _require


def _wrap(x):
    return math.remainder(x,math.tau)


def segments(route):
    rows=route['samples']
    _require(len(rows)>=2 and rows[0]['s']==0
             and [key for key,_ in groupby(x['edge'] for x in rows)]==route['edges']
             and all(route['edges']) and all(_near(rows[-1]['pose'][k],route['goal'][k]) for k in ('x','y','yaw')),
             '跟车 GP 首末点或边序列不符')
    result=[]
    for i,pt in enumerate(rows):
        p=pt['pose']
        _require(_finite(pt['s'],pt['left'],pt['right'],pt['speed_limit'],p['x'],p['y'],p['yaw'])
                 and pt['left']>0 and pt['right']>0 and pt['speed_limit']==1.5,
                 '跟车 GP 采样范围或道路限速不符')
        if i:
            a=rows[i-1]['pose']
            dx,dy=p['x']-a['x'],p['y']-a['y']
            ds=pt['s']-rows[i-1]['s']
            chord=math.hypot(dx,dy)
            heading=math.atan2(dy,dx)
            _require(ds>1.e-7 and chord>1.e-7 and math.isfinite(chord)
                     and abs(chord-ds)<=min(.02,.02*chord)
                     and abs(_wrap(a['yaw']-heading))<=.3 and abs(_wrap(p['yaw']-heading))<=.3,
                     '跟车 GP 路线不连续或采样退化')
            result.append((i-1,a['x'],a['y'],dx,dy,dx*dx+dy*dy,
                           rows[i-1]['s'],ds,a['yaw'],_wrap(p['yaw']-a['yaw'])))
    return result


def project(path,point):
    """Closest segment, earlier on ties, then interpolate station and heading."""
    best=math.inf
    found=None
    px,py=point['x'],point['y']
    for index,x,y,dx,dy,length2,s,ds,yaw,turn in path:
        ex,ey=px-x,py-y
        t=(ex*dx+ey*dy)/length2
        t=0. if t<0 else 1. if t>1 else t
        ex,ey=ex-t*dx,ey-t*dy
        d2=ex*ex+ey*ey
        if d2<best:
            best=d2
            station=s+t*ds
            found=(index,station,_wrap(yaw+(station-s)/ds*turn))
    _require(found is not None,'跟车 GP 后轴或前车投影无效')
    return found


def values(path,frame):
    actor,=frame['objects']
    index,station,_=project(path,frame)
    _,s,heading=project(path,actor)
    delta=actor['yaw']-heading
    along=.5*(actor['length']*abs(math.cos(delta))+actor['width']*abs(math.sin(delta)))
    speed=max(0.,actor['speed']*math.cos(delta))
    available=s-along-SPEC['envelope_m']['front']-1.-station
    return index,station,speed,available


def verify_route(reply,frames,ctx):
    """Check the route identifiers separately from its geometric evidence.

    A native delivery digest includes fields absent from the route export. Do
    not fabricate a replacement by hashing the exported samples.
    """
    route,summary=reply['route'],reply['summary']
    ttl=route['header']['expires_ms']
    _require(reply['check']['ok'] is True and reply['now_ms']==0 and summary['digest']
             and type(ttl) is int and ttl>frames[-1]['sim_ms']
             and digest(route['header'])==digest(header(ctx,'gp',0,1,ttl))
             and _near(route['samples'][-1]['s'],summary['distance_m']),
             '跟车 GP 任务、摘要、时效或总长不符')
    path=segments(route)
    for f in frames:
        p=f['p2']
        state=p['product']['gp']
        ms=f['sim_ms']
        _require(p['gp']['ok'] is True and p['gp']['edges']==route['edges']
                 and p['gp']['route_rev']==ctx['route'] and state['source_ms']==0
                 and state['instance']==ctx['task'] and state['state']=='planned'
                 and state['output']==summary, f'{ms} ms GP 输出或任务身份与原件不符')
        if not ms:
            continue
        node=p['decision']['product']
        feed,ld,lp=node['feedback'],node['ld'],node['lp']
        refs=[t for t in feed['tracks'] if t['source']=='gp']
        _require(feed['route_digest']==summary['digest'] and len(refs)==2
                 and {x['track'] for x in refs}=={'business','health'}
                 and all(x['reference']==summary['digest'] and x['cause']==summary['request_id']
                         and x['deadline_ns']==ttl*1000000 for x in refs), f'{ms} ms GP 业务及健康轨摘要不符')
        index,station,speed,available=values(path,f)
        cap,=lp['headway']
        _require(type(ld['route_index']) is int and ld['route_index']==index
                 and _near(station,ld['station']) and _near(station,lp['station'])
                 and _near(cap['lead_mps'],speed) and _near(cap['available_m'],available),
                 f'{ms} ms 原始路线独立投影与 LD 站距或 LP 纵向速度和余距不符')
