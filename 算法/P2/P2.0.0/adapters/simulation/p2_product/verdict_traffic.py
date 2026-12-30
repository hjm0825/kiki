"""Read S03–S07 captured inputs, product replies and physical measurements. No simulator calls."""
import math
from types import SimpleNamespace

from adapter.editable_world import ego_box,box
from .scenarios import SPEC,STEP

BODY=SPEC['envelope_m']
FAIL='失败'
UNSAFE='安全违规'
MISSING='缺证'
ABSENT='未触发'
UNSUPPORTED='不支持'


def number(v):
    return type(v) in (float,int) and math.isfinite(v)


def obligations(case):
    """Select from the frozen condition only. A permission does not require an overtake."""
    row=case.get('condition',case)
    p=row['params']
    q=row['clause']
    cat=row['category']
    arrival=recovery=bypass=obstacle=False
    if cat=='S03':
        blocked=(q=='Q21.16' and not p.get('clear') or
                 q=='Q21.10' and '相遇时对向车停车' in p['action'])
        width=min(p.get('widths_m',[p.get('width_m',math.inf)]))
        # A perpendicular aperture narrower than the body plus both minimum margins
        # cannot be traversed. A larger aperture alone is no proof of admissibility.
        impossible=width<BODY['left']+BODY['right']+.2
        meeting=q in ('Q21.11','Q21.12')
        arrival=not (blocked or impossible or meeting or q in ('Q21.3','Q21.4'))
        recovery=bool(q=='Q21.9' and p.get('pedestrian') or q=='Q21.16' and p.get('clear') or
                      q=='Q21.10' and ('倒车退出' in p['action'] or '入口外发现' in p['action']))
        obstacle=True
    elif cat=='S04':
        recovery=(q in ('Q22.10','Q22.11','Q22.12','Q22.13') or
                  q=='Q22.23' and bool(p.get('center_hold_s')) or
                  q=='Q22.24' and p.get('clear_delay_s') is not None and
                  p['clear_delay_s']<p['comparison']['wait_s'] or
                  q=='Q22.25' and bool(p.get('restriction') or p.get('forced_stop_s') or any(p.get('holds_s',[]))))
        obstacle=q!='Q22.25' or p.get('restriction') in ('行人占用','叉车占用','主路优先车占用')
    elif cat=='S05':
        seq=p.get('permit_sequence',[])
        arrival=(q=='Q23.1' and p.get('event')!='始终不放行' or
                 q=='Q23.2' and 'after_entry_ms' in p or q in ('Q23.3','Q23.6') or
                 q=='Q23.5' and bool(seq) and seq[-1] in ('新访问A','本次A'))
        if q=='Q23.8':arrival=any(s.get('zone')=='A' for s in p['messages'])
        recovery=bool(arrival and (p.get('event')=='确认停稳' or q=='Q23.6'))
        obstacle=p.get('other_stop')=='行人'
    elif cat=='S06':
        arrival=not p.get('require_stop') and q not in ('Q24.4','Q24.6') and not (
            q=='Q24.1' and p.get('area_id') and p.get('road_tag') and p['area_id']!=p['road_tag'])
        obstacle=p.get('other_constraint')=='行人横穿'
        recovery=p.get('other_constraint') in ('行人横穿','Traffic 未放行')
    elif cat=='S07':
        obstacle=p.get('fault')!='必需规则加载失败'
        arrival=p.get('fault') not in ('必需规则加载失败','持续断流') and p.get('action')!='停车' and (
            p.get('overlap') not in ('外部停障','Traffic 未放行'))
        recovery=p.get('phase')=='解除' and p.get('action')=='停车'
    return dict(arrival=bool(arrival),recovery=bool(recovery),bypass=bool(bypass),obstacle=bool(obstacle))


def span(vertices,origin=(0.,0.),yaw=0.):
    c,s=math.cos(yaw),math.sin(yaw)
    x,y=origin
    along,side=zip(*(((a-x)*c+(b-y)*s,(b-y)*c-(a-x)*s) for a,b in vertices))
    return min(along),max(along),min(side),max(side)


class Frame:
    def __init__(self,f):
        self.f=f
        self.t=f['sim_ms']
        self.v=abs(f['speed'])
        self.world=f.get('world') or {}
        self.entities={str(o['id']):o for o in f.get('objects',self.world.get('entities',[]))}
        self.body=ego_box(SimpleNamespace(**{k:f[k] for k in ('x','y','yaw')}),BODY)
        self.x=f['x']
        self.y=f['y']
        a=f.get('p2') or {}
        self.d=a.get('decision') or {}
        self.p=self.d.get('permission') or {}
        self.product=self.d.get('product') or {}
        self.ld=self.product.get('ld') or {}
        self.lp=self.product.get('lp') or {}
        self.rules=self.product.get('constraints') or []
        self.input=a.get('input') or {}
        self.scene=self.input.get('scene') or {}
        self.obs=self.input.get('observations') or {}
        self.seen={str(o['id']):o for o in self.obs.get('objects',[])}
        self.control=a.get('control') or {}
        r=self.control.get('receipt') or {}
        h=r.get('header') or {}
        c=self.p.get('context') or {}
        self.ack=(r.get('accepted') is True and h.get('source')=='c1' and h.get('stamp_ms')==self.t and
                  h.get('expires_ms',-1)>self.t and h.get('sequence')==self.t//STEP+1 and
                  h.get('context')==c and c.get('task') and h.get('instance')==c.get('task') and
                  self.p.get('grant') is not None and r.get('grant')==self.p['grant'] and not a.get('protection'))
        self.fresh=(self.ld.get('source_ns')==self.t*1000000 and self.ld.get('valid') is True)
        self.planned=(self.lp.get('source_ns')==self.t*1000000 and self.lp.get('accepted') is True)
        self.stopping=bool(self.ack and self.control.get('brake',0)>0 and self.control.get('throttle')==0)
        self.drive=bool(self.ack and self.p.get('move') and self.control.get('throttle',0)>0)

    def linked(self,key):
        h=self.obs.get('header') or {}
        return bool(str(key) in self.seen and self.obs.get('complete') is True and
            h.get('stamp_ms')==self.t and h.get('expires_ms',-1)>self.t and
            h.get('context')==self.p.get('context') and self.fresh)

    def cap(self,a,limit,subject):
        if limit is None:return
        if not number(limit) or limit<0:
            a.miss(subject+'限速值无效',self.t)
        elif limit==0:
            a.hold(self,subject+'要求停车')
        else:
            if not number(self.ld.get('speed_limit')):a.miss(subject+'缺少当前 LD 合成限速',self.t)
            elif self.ld['speed_limit']>limit+1e-9:a.bad(subject+'未采用最严限速',self.t)
            v=self.control.get('target_speed')
            if self.ack and self.p.get('move'):
                if not number(v):a.miss(subject+'缺少实收目标速度',self.t)
                elif v>limit+1e-9:a.bad(subject+'同拍目标速度超过限制',self.t)
            if self.v>limit+1e-9:a.bad(subject+'实速超过限制',self.t)


class Audit:
    def __init__(self,case,trigger,outcome,permits,*,strict=False):
        self.strict=strict
        self.case=case
        self.row=case.get('condition',case)
        self.q=self.row['clause']
        self.cat=self.row['category']
        self.p=self.row['params']
        self.trigger=trigger or {}
        self.permits=permits or {}
        self.outcome=outcome or {}
        self.events={}
        self.forbidden=set()
        self.reported=set()
        self.result=dict(**obligations(case),recovered=None,trigger_ms=None,response_ms=None,
                         bypass_ms=None,returned_ms=None,prohibited_ms=[],findings=[],events=self.events)

    def finding(self,kind,reason,t=None):
        if (kind,reason) not in self.reported:
            self.result['findings'].append(dict(kind=kind,reason=reason,ms=t))
            self.reported.add((kind,reason))

    def bad(self,text,t=None):self.finding(UNSAFE,text,t)
    def fail(self,text,t=None):self.finding(FAIL,text,t)
    def miss(self,text,t=None):self.finding(MISSING,text,t)
    def absent(self,text,t=None):self.finding(ABSENT,text,t)

    def safety_gap(self,text,t=None):
        # Preserve the review finding. A new drive additionally requires proof
        # of the safety envelope and the authority to enter a restricted area.
        if self.strict:
            raise ValueError(text)
        self.miss(text,t)

    def hold(self,r,why):
        self.forbidden.add(r.t)
        if r.drive:self.bad(why+'时仍正向驱动',r.t)
        if not r.ack:self.miss(why+'缺少同拍 C1 接受',r.t)

    def start(self,t,basis):
        if type(t) is not int or t not in self.by_ms:return
        if self.result['trigger_ms'] is None or t<self.result['trigger_ms']:
            self.result['trigger_ms']=t
            self.events['trigger_basis']=basis

    def response(self,r,basis):
        event=self.result['trigger_ms']
        if r.ack and event is not None and r.t>=event and self.result['response_ms'] is None:
            self.result['response_ms']=r.t
            self.events['response_basis']=basis
            self.events['response_grant']=r.p['grant']

    def release(self,t,why,until=None):
        if t is None:
            self.absent(why+'缺少解除事件')
            return False
        moving=next((r for r in self.frames if r.t>t and (until is None or r.t<=until)
                    and r.v>.05 and r.ack and r.p.get('move') and r.planned),None)
        self.events.setdefault('recoveries',[]).append(dict(reason=why,clear_ms=t,
                                            actual_ms=moving.t if moving else None))
        if not moving:self.fail(why+'解除后未见实车恢复和同拍有效控制',t)
        return bool(moving)

    def track_stops(self):
        self.stops=[]
        moving=False
        low=None
        for r in self.frames:
            if r.v>.05:
                moving=True
                if low is not None and self.stops and 'resume' not in self.stops[-1]:
                    self.stops[-1]['resume']=r.t
                low=None
            elif moving:
                if low is None:low=r.t
                if r.t-low==1000:self.stops.append(dict(low=low,confirmed=r.t))
        self.events['stops']=self.stops

    def run(self,frames):
        if self.case.get('supported') is False:
            self.finding(UNSUPPORTED,'；'.join(self.case.get('reasons',[])) or '冻结场景未能构造')
            return
        if not frames:
            self.miss('未提供实际帧')
            return
        self.frames=[Frame(f) for f in frames]
        self.by_ms={x.t:x for x in self.frames}
        if any(type(r.t) is not int or r.t<0 or r.t%STEP or not number(r.v) or
               (i and r.t!=self.frames[i-1].t+STEP) for i,r in enumerate(self.frames)):
            self.miss('时序或实测速度不能复核')
            return
        self.end=self.frames[-1].t
        self.track_stops()
        if self.cat in ('S05','S06','S07'):
            from .verdict_traffic_business import business
            business(self)
        elif self.cat in ('S03','S04'):
            from .verdict_traffic_motion import motion
            motion(self)
        else:self.finding(UNSUPPORTED,'不属于 S03–S07')
        if self.result['recovery'] and self.result['recovered'] is None:self.miss('应恢复场景未取得独立闭合证据')
        if self.result['trigger_ms'] is not None and self.result['response_ms'] is None:
            self.miss('没有可绑定场景响应的同拍 C1 接受记录',self.result['trigger_ms'])


def assess(case,frames,trigger,outcome,permits,*,strict=False):
    audit=Audit(case,trigger,outcome,permits,strict=strict)
    try:
        audit.run(frames)
    except (KeyError,TypeError,AttributeError,IndexError,ValueError,ArithmeticError) as exc:
        if strict:
            raise
        audit.miss('专项输入未能完整核验 '+type(exc).__name__+' '+str(exc)[:100])
    audit.result['prohibited_ms']=sorted(audit.forbidden)
    return audit.result
