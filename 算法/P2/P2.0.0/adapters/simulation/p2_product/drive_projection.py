"""Recompute the *first proposed* detour from measured S observations only.

The straight Q22.14 cases use the inspector's observed-velocity model. Its
uncertainty grows at 0.02 m/s up to 0.5 m. Recheck a second scenario with the
side vehicle frozen at the same observed pose. This is a sensitivity check,
never a second observation or an instruction sent to the planner.
"""
import math
from adapter.adapter_core import Pose2D,convex_polygons_distance,oriented_box_corners
from adapter.editable_world import ego_box
from first_trace import hull
from .scenarios import SPEC,digest
from .drive_channel import LEAD
from .traffic_window import _finite,_require

_BODY=SPEC['envelope_m']
_R=math.hypot(max(_BODY['front'],_BODY['rear']),max(_BODY['left'],_BODY['right']))
_SIDE=LEAD+2


def _object(o,pad):
    p=o['pose']
    return oriented_box_corners(p['x'],p['y'],p['yaw'],o['length']/2+pad,o['width']/2+pad)


def _relative(body,o,dt):
    return [(x-o['vx']*dt,y-o['vy']*dt) for x,y in body]


def inspect(f):
    """Bound every interval of the proposed linear-position, shortest-yaw plan."""
    t=f['sim_ms']
    raw=f['p2']
    d=raw['decision']
    lp=d['product']['lp']
    plan=d['trajectory']
    obs=raw['input']['observations']
    _require(lp['intent']=='AVOID' and lp['reason']==plan['behavior']=='avoid_left'
             and lp['accepted'] is True and d['product']['ld']['left'] is True
             and d['product']['actor_drive']['mapped'] is True and lp['target']==str(LEAD)
             and f'lead_stop:{LEAD}:disabled' in lp['diagnostics']
             and obs['complete'] is True and obs['header']['stamp_ms']==t,
             '首次绕行计划与故障、感知或路权不符')
    actors={int(o['id']):o for o in obs['objects']}
    _require(actors.keys() in ({LEAD},{LEAD,_SIDE}) and len(actors)==len(obs['objects'])
             and all(o['dynamic'] is True and o['kind']=='vehicle'
                     and f"observed_velocity_model:{k}" in lp['diagnostics'] for k,o in actors.items())
             and actors[LEAD]['vx']==actors[LEAD]['vy']==0 and
             len(plan['points'])==len(lp['timed'])>=2,'绕行观测或轨迹缺失')
    lead=actors[LEAD]
    nose=max(x for x,y in _object(lead,0.))
    departures=0
    left=tail=returned=None
    prev=None
    minima={}
    def minimum(name,i,dt,value):
        if name not in minima or value<minima[name]['m']:
            minima[name]=dict(point=i,offset_s=dt,m=value)
    stationary_hit=None
    for i,(pt,(dt,v,a,k,g)) in enumerate(zip(plan['points'],lp['timed'])):
        p=pt['pose']
        pos=Pose2D(p['x'],p['y'],p['yaw'])
        _require(_finite(pos.x,pos.y,pos.yaw,dt,v,a,k) and g==1 and v==pt['speed']
                 and (dt>prev[0] if prev else dt==0.),'绕行采样时刻、姿态或投影不符')
        body=ego_box(pos,_BODY)
        old,angle,prior=prev if prev else (dt,pos.yaw,body)
        # For a point of radius R rotated through angle D the linear
        # interpolation error is bounded by max|p''|/8 <= R*D^2/8.
        sag=_R*math.remainder(pos.yaw-angle,math.tau)**2/8.
        shell=hull(prior+body)
        margin=min(min(x-150.,350.-x,y-398.5,404.5-y) for x,y in shell)-sag
        minimum('road',i,dt,margin)
        pad=min(.5,dt*.02)
        for key,o in actors.items():
            shape=_object(o,pad)
            relative=hull(_relative(prior,o,old)+_relative(body,o,dt))
            minimum(str(key),i,dt,convex_polygons_distance(relative,shape)-sag)
            if key==_SIDE:
                minimum('side_fixed',i,dt,convex_polygons_distance(shell,shape)-sag)
                if stationary_hit is None and convex_polygons_distance(body,_object(o,0.))<=0:
                    stationary_hit=dt
        if max(y for x,y in body)>401.5:
            if max(y for x,y in prior)<=401.5:
                departures+=1
            if left is None:left=dt
        if left is not None and min(x for x,y in body)>nose and tail is None:
            tail=dt
        if left is not None and max(y for x,y in body)<=401.5 and returned is None:
            returned=dt
        prev=(dt,pos.yaw,body)
    clear=all(v['m']>=.1 for k,v in minima.items() if k!='side_fixed')
    complete=(departures==1 and left is not None and tail is not None and returned is not None
              and left<tail<=returned and max(y for x,y in body)<=401.5 and min(x for x,y in body)>nose)
    return dict(plan_ms=t,points=len(lp['timed']),observation_sha256=digest(obs),plan_sha256=digest(plan),
                from_perception=True,exited_s=left,rear_past_s=tail,returned_s=returned,
                complete_return=complete,predicted_clearance_confirmed=clear,minima=minima,
                side_fixed_contact_s=stationary_hit,side_observed=_SIDE in actors)
