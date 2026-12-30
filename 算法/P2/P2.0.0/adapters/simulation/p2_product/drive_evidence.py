"""Independent replay of a private traction contact, sensor match and native readback.

No access to the live owner, receiver, source object, or any script event
when validating the delivery. Compare physical, observed and native layers.
"""
import math
from collections import Counter

from adapter.adapter_core import Pose2D, map_to_base, oriented_box_corners
from adapter.visibility import clip, shadow, unblocked, value
from .scenarios import STEP, digest, header
from .traffic_window import _require, _near

_LEAD=(3<<30)+22
_KIND='S.actor.drive/1'
_BOUNDS=((1.,0.,5.),(-1.,0.,25.),(0.,1.,10.),(0.,-1.,10.))


def _full(f):
    ego=Pose2D(f['x'],f['y'],f['yaw'])
    boxes={}
    masks={}
    for item in f['objects']:
        pt=map_to_base((item['x'],item['y']),ego)
        poly=oriented_box_corners(*pt,item['yaw']-ego.yaw,item['length']/2,item['width']/2)
        boxes[item['id']]=poly
        if clip(poly,_BOUNDS):
            masks[item['id']]=shadow((0.,0.),poly)
    masks={k:v for k,v in masks.items() if unblocked([boxes[k]],k,masks)}
    lead=boxes[_LEAD]
    return (all(value(plane,pt)>=0 for plane in _BOUNDS for pt in lead) and
            not any(clip(lead,hull) for k,hull in masks.items() if k!=_LEAD))


def _acquisition(f,prior,ctx,t):
    """Reconstruct a reading from the current physical instance and its preceding pose."""
    obj,=[x for x in f['objects'] if x['id']==_LEAD]
    base=dict(token=ctx['task'],epoch=ctx['epoch'],actor_id=_LEAD,created_ms=0)
    edge=bool(prior and prior['speed']>0 and obj['speed']==0)
    raw=f['actor_drive']
    action=raw['actuation']
    _require(set(raw)=={'reading','projection','actuation'} and
             digest(action)==digest(dict(base,requested_ms=t,effective_ms=t,error='') if edge else None),
             f'{t} ms 牵引触点执行时刻、回执或原实例不符')
    got=raw['reading']
    _require(type(got['connected']) is bool and got['continuous'] is True
             and (got['connected'] is False)==(obj['speed']==0),
             f'{t} ms 驱动触点与实体实速冲突、断流或未断开')
    stamp=dict(base,source_ms=t,expires_ms=t+STEP,sequence=t//STEP+1)
    expected=dict(stamp,connected=got['connected'],continuous=True,
                  **{k:obj[k] for k in ('x','y','yaw','speed','length','width','height')})
    _require(digest(got)==digest(expected),f'{t} ms 驱动状态源、时效或实测速率不符')
    selected=None
    if prior is not None and not edge and _full(f):
        delta=math.hypot(obj['x']-prior['x'],obj['y']-prior['y'])
        _require(got['connected'] or delta==0,f'{t} ms 断开后前车仍在移动')
        selected=dict(stamp,connected=got['connected'],speed_mps=obj['speed'],displacement_m=delta)
    _require(digest(raw['projection'])==digest(selected),f'{t} ms 驱动投影与当前完整可见目标不符')
    return obj,selected,edge


def _delivery(f,selected,ctx,t):
    packet=f['p2']['input']
    scene=packet['scene']
    obs=packet['observations']
    offer=scene['actor_drive']
    _require(digest(offer)==digest(dict(selected,source=_KIND) if selected else None)
             and digest(obs)==digest(f['sensor_input']) and obs['complete'] is True
             and digest(obs['header'])==digest(header(ctx,'perception',t,t//STEP+1))
             and digest(scene['tracks'])==digest([dict(id=o['id'],kind='vehicle',occluded=False)
                                                   for o in obs['objects']]),
             f'{t} ms 规划牵引输入、跟踪身份或感知流不符')
    if selected:
        o,=[o for o in obs['objects'] if o['id']==str(_LEAD)]
        _require(o['kind']=='vehicle' and o['dynamic'] is True
                 and _near(math.hypot(o['vx'],o['vy']),selected['speed_mps'])
                 and (selected['connected'] or o['vx']==o['vy']==0),
                 f'{t} ms 牵引投影及当前车辆运动不符')
    return offer


class Evidence:
    def __init__(self,ctx):
        self.ctx=ctx
        self.prior=None
        self.states=Counter()
        self.records=[]
        self.last=None
        self.confirmed=None
        self.applied=None
        self.dispatched=None
        self.ack=None
        self.used=None
        self.withdrawals=[]
        self.readings=0
        self.transitions=[]
        self.registered=False

    def _record(self,t,marker,reason,reply,**extra):
        self.records.append(dict(id=f'actor_drive/{marker}/{t}',op='actor_drive',source_ms=t,
            status='applied',reason=reason,evidence=dict(receiver=reply,**extra)))

    def step(self,f,t):
        _require(t==self.readings*STEP and f['sim_ms']==t,'驱动回读缺拍')
        actor,exposed,edge=_acquisition(f,self.prior,self.ctx,t)
        self.prior=actor
        if edge:
            _require(self.applied is None,'同一场景重复切断驱动')
            self.applied=t
        offer=_delivery(f,exposed,self.ctx,t)
        product=f['p2']['decision']['product']
        ack=product['actor_drive']
        state='absent'
        if offer:
            if offer['connected']:
                state='connected'
                self.registered|=offer['speed_mps']>0
            else:
                _require(self.registered,'牵引源没有同一实例的早期运动回读')
                self.dispatched=t if self.dispatched is None else self.dispatched
                state='open' if self.last in ('pending','open') else 'pending'
        valid=state=='open'
        expected=dict(at_ms=t,state=state,source=offer,target=str(_LEAD) if offer else None,
                      mapped=valid,previous_ms=t-STEP if valid else None)
        _require(digest(ack)==digest(expected),f'{t} ms 规划原生端未按当前身份、状态和时效接收')
        self.readings+=1
        self.states[state]+=1
        if state!=self.last:
            self.transitions.append([t,state])
        if valid and self.last!='open':
            self._record(t,'contact','open_contact_received',ack)
            self.ack=t if self.ack is None else self.ack
        if self.last=='open' and not valid:
            self._record(t,'contact','open_contact_expired',ack)
            self.withdrawals.append(t)
            self.confirmed=None
        self.last=state
        lp=product.get('lp') or {}
        diag=lp.get('diagnostics',[])
        use='lead_stop:'+str(_LEAD)+':disabled'
        used=lp.get('target')==str(_LEAD) and use in diag
        _require(not any(k.startswith('lead_stop:') and k.endswith(':disabled') and
                        (not used or not valid or k!=use) for k in diag),
                 f'{t} ms 未实收或目标不符却报告故障停因')
        if used and self.confirmed is None:
            self.confirmed=t
            self.used=t if self.used is None else self.used
            self._record(t,'decision','leader_disabled_received',ack,observation=use)
        return valid,used

    def summary(self,stop):
        _require(self.applied==stop and self.ack is not None and self.used is not None
                 and self.applied<self.dispatched<self.ack<=self.used,
                 '缺真实禁用、跨进程接收或 LP 停因实收')
        return dict(actuation_ms=self.applied,first_open_packet_ms=self.dispatched,
                    native_received_ms=self.ack,planner_used_ms=self.used,withdrawals_ms=self.withdrawals,
                    drive_transitions=self.transitions,drive_states=dict(self.states),
                    source_samples=self.readings)
