"""Per-run S world input and independent readback. No controller calls or verdicts."""
from collections import Counter
from copy import deepcopy
import math

from adapter import editable_world as world
from formal import digest, require
from formal_native_inputs import frozen_car

from .compiler import verify
from .operations import Receipts


def _missing_publish(raw):
    raise RuntimeError('未接入本次 Traffic 发送通道，禁止记为已发送')


def _engines(case,token,epoch,shape):
    program=deepcopy(case['program'])
    program.pop('p2_world',None)
    program.pop('source_program_sha256',None)
    program.pop('p2_clearance',None)
    if program.get('formal_obstacle',{}).get('version')=='P2-Q21-motion-v1':
        from .narrow_motion import engines
        return engines(case,token,epoch,shape)
    owner,receiver=world.Owner,world.Receiver
    if program.get('formal_walls',{}).get('source') in ('P2-Q21.8','P2-Q21-bend-v1'):
        from . import taper
        return taper.Owner(case,token,epoch,shape),taper.Receiver(case,token,epoch,shape)
    if 'formal_walls' in program:
        import representative_walls as impl
        owner,receiver=impl.Owner,impl.Receiver
    elif 'formal_s04' in program:
        import representative_s04_world as impl
        owner,receiver=impl.Owner,impl.Receiver
    from ..drive_channel import actuator, bound
    if bound(case):
        owner=actuator(owner)
    return (owner(token,epoch,shape,deepcopy(case['objects']),[],program=program),
            receiver(token,epoch,deepcopy(program),shape))


class Trigger:
    """Construct separately for every repetition. State is the measured x/y/yaw/speed."""
    def __init__(self,case,token,epoch,shape):
        verify(case)
        require(case['supported'],'当前 S 世界尚不可执行 '+'，'.join(case['reasons']))
        require(type(token) is str and token and type(epoch) is int and epoch>0,'缺少本次运行令牌或代次')
        frozen_car(shape)
        self.case=deepcopy(case)
        self.receipts=Receipts(self.case)
        self.owner,self.receiver=_engines(case,token,epoch,deepcopy(shape))
        from ..drive_channel import Channel, selected
        self.drive=Channel(self.owner,self.receiver) if selected(case) else None
        self.extra=None
        if case['program'].get('p2_world'):
            from .duplex import Duplex
            self.extra=Duplex(self.case,shape,epoch)
        self.epoch=epoch
        self.incidents=None
        if case['category']=='S09':
            from .incident import Incident
            self.incidents=Incident(self.case,token,epoch)
        self.recovery=None
        if case['category']=='S08':
            from .reroute import Reroute
            self.recovery=Reroute(self.case,epoch)
        self.expected={}
        for entry in case['objects']:
            self.expected.setdefault(entry['at_ms'],[]).append(
                ('scene',entry['event'],entry['at_ms'],deepcopy(entry['command'])))
        self.previous=-50
        self.dispatch_ms=None
        self.failed=None
        self.seen={}
        self.pending={}
        self.errors=[]
        self.frames=0
        self.actions=Counter()
        self.event_ids=set(case['program'].get('events',{}))
        self.fired_ms=None
        self.projection={}
        self.visits={}
        self.actor_first={}
        self.permit_sends=0
        self.permit_replies=0

    def step(self,ms,state,traffic=(),*,replies=(),publish=None,channels=None,dispatch_ms=None,manual=()):
        require(self.failed is None,'上一步触发或回读已中断，需要保留失败并重新初始化')
        try:
            require(type(ms) is int and ms==self.previous+50 and
                    all(type(v) in (int,float) and math.isfinite(v)
                        for v in (state.x,state.y,state.yaw,state.speed)), '时钟不连续或车辆实测非法')
            if ms==0:
                x,y,yaw=self.case['positions']['start']['pose']
                require(math.hypot(state.x-x,state.y-y)<=.03 and
                        abs(math.remainder(state.yaw-yaw,math.tau))<=.002 and state.speed==0.,
                        '实测起点、朝向或初速与场景不符')
            if dispatch_ms is not None:
                require(type(dispatch_ms) is int and 0<=dispatch_ms<=ms and dispatch_ms%50==0
                        and self.dispatch_ms in (None,dispatch_ms),'派发时刻不合法或发生漂移')
                self.dispatch_ms=dispatch_ms
            require(not traffic,'冻结试验不允许夹带未登记的原生对象')
            require(isinstance(manual,(tuple,list)) and all(type(e) is str and
                    self.case['program']['events'].get(e,{}).get('condition')==dict(type='manual')
                    for e in manual) and len(manual)==len(set(manual)),'不是本条件声明的人工事件')
            commands=[dict(trigger=e,scene_epoch=self.epoch) for e in manual]
            expected=list(self.expected.get(ms,[]))
            if self.recovery:
                due=self.recovery.physical(ms)
                commands.extend(due)
                expected.extend(('manual',e['event'],e['at_ms'],deepcopy(e['command'])) for e in due)
            packet=self.owner.step(ms,state,[],commands,replies=replies,
                                   publish=publish if publish is not None else _missing_publish,
                                   channels=channels,dispatch_ms=self.dispatch_ms)
            actors=self.receiver.accept(ms,packet,[],expected,state=state,manual=commands,
                                        dispatch_ms=self.dispatch_ms)
            require(actors==packet['entities'],'实体与独立接收端不符')
            if self.drive is not None:
                self.drive.sample(ms,actors)
            if self.extra:
                self.extra.inject(ms,state,packet,channels)
            if self.recovery:
                self.recovery.world(ms,packet)
            self._record(ms,packet)
            self.previous=ms
            self.frames+=1
            return packet
        except Exception as exc:
            self.failed=dict(ms=ms,error=str(exc))
            raise

    def _record(self,ms,packet):
        for actor in packet['entities']:
            self.actor_first.setdefault(str(actor['id']),ms)
        for reply in packet['results']:
            if reply['error']:
                self.errors.append(dict(ms=ms,action=reply['event'],reason=reply['error']))
            elif reply['effective_ms']==ms:
                self.actions[reply['origin']]+=1
        self.permit_sends+=len(packet['permits']['sends'])
        self.permit_replies+=len(packet['permits']['replies'])
        for record in packet['events']:
            key=record['event']
            self.seen.setdefault(key,record['trigger_ms'])
            for name,action in record['actions'].items():
                uid=f"{key}/{record['occurrence']}/{name}"
                if action['status']=='failed':
                    self.errors.append(dict(ms=ms,action=uid,reason=action['error']))
                    self.pending.pop(uid,None)
                elif action['completed_ms'] is not None:
                    self.pending.pop(uid,None)
                else:
                    self.pending[uid]=action['status']
        proof=packet.get('formal_obstacle',{})
        if self.fired_ms is None and (proof.get('fired_ms') is not None or proof.get('decision') is not None):
            self.fired_ms=proof.get('fired_ms',ms)
        for field in ('s03','s04','s07'):
            phase=packet.get(field,{})
            if self.fired_ms is None and phase.get('trigger_ms') is not None:
                self.fired_ms=phase['trigger_ms']
            if field=='s04' and phase:
                self._traffic(ms,phase,packet['entities'])
            rejected=phase.get('rejected')
            if rejected and rejected['ms']==ms:
                self.errors.append(dict(ms=ms,action=field,reason=rejected['reason']))

    def _traffic(self,ms,phase,actors):
        """Retain the measured preconditions even if the external operation was applied."""
        if 'visit' in phase:
            self.visits[str(phase['visit'])]={k:phase.get(k) for k in
                ('trigger_ms','confirmed_ms','release_request_ms','cleared_ms','crossed_ms','early_crossing')}
        projection=phase.get('projected')
        if not projection:return
        p=self.case['condition']['params']
        target=('完全驶离并行' if 'behind_lead_gap_m' in p else
                '两车头平齐' if 'target_gap_m' in p else p.get('phase'))
        if not target:return
        summary=self.projection
        if not summary:
            summary.update(target=target,max_line_projection_m=None,max_target_projection=None,
                           first_line_crossing_ms=None,first_target_crossing_ms=None,
                           lead_restarted_ms=None,initial_speed_mps=p.get('front_mps'))
        over=projection['车身首次跨越分界线']
        value=projection[target]
        for key,v in (('max_line_projection_m',over),('max_target_projection',value)):
            if summary[key] is None or v>summary[key]:summary[key]=v
        if over>0. and summary['first_line_crossing_ms'] is None:
            summary['first_line_crossing_ms']=ms
        previous=summary.get('last_target_projection')
        summary.update(last_ms=ms,last_line_projection_m=over,last_target_projection=value)
        if previous is not None and summary['first_target_crossing_ms'] is None:
            crossing=(not previous and value if type(value) is bool else previous<0<=value)
            if target=='车身首次跨越分界线':crossing=previous<=0<value
            if crossing:summary['first_target_crossing_ms']=ms
        lead=next((a for a in actors if a.get('script_id')==1),None)
        if lead:
            summary['last_lead_mps']=lead['speed']
            if (p.get('front_mps')==0 and lead['speed']>0. and phase.get('trigger_ms') is not None
                    and summary['lead_restarted_ms'] is None):
                summary['lead_restarted_ms']=ms

    def feed(self,ms,receipt):
        require(self.failed is None and self.frames and self.previous==ms,'回执不对应最近完成帧')
        accepted=self.receipts.feed(ms,receipt)
        if accepted and self.extra:
            try:
                self.extra.observe(ms,receipt)
            except Exception as exc:
                self.failed=dict(ms=ms,error=str(exc))
                raise
        return accepted

    def reroute(self,ms,context,observed,frame):
        require(self.previous==ms and self.failed is None,'改路输入时钟不一致')
        return self.recovery.next(ms,context,observed,frame) if self.recovery else {}

    def observe_reroute(self,ms,context,observed,frame,decision):
        if not self.recovery: return []
        require(self.previous==ms and self.failed is None,'改路回执时钟不一致')
        try:
            replies=self.recovery.observe(ms,context,observed,frame,decision)
            for item in replies: self.feed(ms,item)
            return replies
        except Exception as exc:
            self.failed=dict(ms=ms,error=str(exc))
            raise

    def incident_view(self,ms,context,observed,frame):
        if self.case['clause']!='Q27.3' or self.case.get('supplement'): return observed
        require(self.previous==ms and self.failed is None,'模拟感知与实测时刻不符')
        return self.incidents.view(ms,context,observed,frame)

    def incident(self,ms,context,observed,frame):
        if not self.incidents: return {}
        require(self.previous==ms and self.failed is None,'故障操作与实测时刻不符')
        try:
            return self.incidents.next(ms,context,observed,frame)
        except Exception as exc:
            self.failed=dict(ms=ms,error=str(exc))
            raise

    def observe_incident(self,ms,context,observed,frame,decision,control):
        if not self.incidents: return []
        require(self.previous==ms and self.failed is None,'故障回读与实测时刻不符')
        try:
            replies=self.incidents.observe(ms,context,observed,frame,decision,control)
            for item in replies: self.feed(ms,item)
            return replies
        except Exception as exc:
            self.failed=dict(ms=ms,error=str(exc))
            raise

    def report(self):
        """Only world evidence. No inference of navigation, algorithm or safety success."""
        missing=sorted(self.event_ids-set(self.seen))
        if 'formal_obstacle' in self.case['program'] and self.fired_ms is None:
            missing.append('formal_obstacle')
        if self.case['clause']=='Q25.6' and 'p2_world' in self.case['program'] and self.fired_ms is None:
            missing.append('s07')
        if self.case['category']=='S04' and self.fired_ms is None:
            p=self.case['condition']['params']
            if (self.case['clause'] in ('Q22.22','Q22.23','Q22.25') or
                    any(key in p for key in ('phase','probe_m','behind_lead_gap_m','target_gap_m')) or
                    ('at_m' in p and not self.event_ids)):
                missing.append('s04')
        if self.case['clause']=='Q22.25' and self.fired_ms is not None:
            holds=self.case['condition']['params'].get('holds_s',[])
            for visit in range(1,len(holds)+1):
                if self.visits.get(str(visit),{}).get('trigger_ms') is None:
                    missing.append('s04.visit.'+str(visit))
        recover=self.recovery.summary() if self.recovery else {}
        if recover: missing.extend(recover['missing'])
        incident=self.incidents.summary() if self.incidents else {}
        if incident: missing.extend(incident['missing'])
        return deepcopy(dict(incident=incident,reroute=recover,slot=self.case['slot'],cid=self.case['cid'],case_sha256=self.case['case_sha256'],
                 traffic=dict(projection=self.projection,visits=self.visits),
                 program_sha256=digest(self.case['program']),verified_frames=self.frames,
                 last_ms=self.previous if self.frames else None,dispatch_ms=self.dispatch_ms,
                 actions=dict(self.actions),actors_first_ms=self.actor_first,
                 events_first_ms=self.seen,trigger_ms=self.fired_ms,untriggered=missing,
                 incomplete_actions=self.pending,errors=self.errors,interruption=self.failed,
                 permit_sends=self.permit_sends,permit_replies=self.permit_replies,
                 required_external_evidence=self.case['requirements'],**self.receipts.summary()))
