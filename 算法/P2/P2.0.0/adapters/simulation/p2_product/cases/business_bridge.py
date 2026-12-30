"""Additional stimulus ports. The observed SDK frame, not the script, supplies the reply."""
from copy import deepcopy

from formal import require
from formal_permit_conflict import Conflict,GLOBAL
from ..scenarios import STEP,header


def profile(row):
    if row['clause']=='Q23.8':
        return dict(version=1,source='S.Conflict',interval_ms=100,
                    global_signal='unscoped',topic=GLOBAL)
    if row['clause']=='Q24.6':
        return dict(version=1,source='S.dock',fault=row['params']['distance_fault'],
                    interruption_x_m=190.,invalid_m=-.01)
    return None


class BusinessBridge:
    """For one run only. Call prepare before planner, observe after C1, once per frame."""
    def __init__(self,case,context):
        self.case=case
        self.context=deepcopy(context)
        self.q=case.get('clause')
        self.profile=case.get('business_challenge')
        self.next_ms=0
        self.pending=None
        self.cache=None
        self.first=None
        self.confirmed=False
        self.conflict=None
        if self.q in ('Q23.8','Q24.6'):
            require(self.profile==profile(case['condition']),'条件与业务挑战来源不符')
        if self.q=='Q23.8':self.conflict=Conflict(case['condition'])

    def _legacy(self,ms,frame,scene):
        if self.conflict.count==len(self.conflict.schedule):return
        item=self.conflict.step(ms,frame['world']['permits'])
        if item is None:return
        event=dict(source='S.Conflict',index=item['index'],topic=item['topic'],source_ms=ms,
                   raw=deepcopy(item['raw']))
        frame['legacy_input']=event
        if item['topic']!=GLOBAL:return # S owner already sent the regional message.
        value=event['raw']['point']['x']
        require(value in (0.,1.),'未知全局消息')
        # A transport context is not an authorization. The wire carries no zone,
        # request, or visit. Do not fill these in from the active visit.
        h=header(self.context,'traffic',ms,(1<<30)+item['index'])
        h['instance']='S.legacy_global/'+self.context['task']
        message=dict(header=h,zone='',request='',visit=0,granted=bool(value),
                     continuous=False,quality_ok=False)
        scene['signals'].append(message)
        scene['input_events'].append('legacy_global_unscoped')
        event['signal']=deepcopy(message)
        self.pending=deepcopy(event)

    def _dock(self,ms,frame,scene):
        name=self.profile['fault']
        zones=[z['id'] for z in scene.get('zones',[]) if z.get('kind')=='dock']
        require(len(zones)==1,'月台挑战须绑定唯一实际边缘')
        zone=zones[0]
        fired=(name=='初始缺测' or frame['x']>=self.profile['interruption_x_m'] or self.first is not None)
        if not fired:
            if self.cache is None and scene.get('dock_edges'):
                # A real earlier measurement with original source time and deadline.
                self.cache=deepcopy(scene['dock_edges'])
            return
        if self.first is None:self.first=ms
        scene['dock_edges']=[]
        scene['dock']=[]
        flags=scene['input_events']
        if 'dock_measurement_interrupted' in flags:flags.remove('dock_measurement_interrupted')
        fault=dict(source='S.dock',fault=name,zone=zone,source_ms=ms,first_ms=self.first)
        if name=='数据过期':
            require(self.cache and all(e['zone']==zone and e['header']['expires_ms']<=ms for e in self.cache),
                    '无具备原始时戳的过期月台测量')
            scene['dock_edges']=deepcopy(self.cache)
            fault['stamps']=[e['header']['stamp_ms'] for e in self.cache]
            flags.append('dock_measurement_stale')
        elif name=='异常负值':
            reading=dict(header=header(self.context,'S.dock_fault',ms,ms//STEP+1),
                         section=self.context['ego'],zone=zone,side='left',clearance_m=self.profile['invalid_m'])
            scene['dock'].append(reading)
            fault['reading']=deepcopy(reading)
            flags.append('dock_measurement_negative')
        elif name in ('初始缺测','运行中断流'):
            flags.append('dock_measurement_missing' if name=='初始缺测' else 'dock_measurement_interrupted')
        else:raise ValueError('未定义的月台测距故障')
        frame['dock_fault']=fault
        if not self.confirmed:self.pending=deepcopy(fault)

    def prepare(self,ms,frame,scene):
        if self.q not in ('Q23.8','Q24.6'):return
        require(ms==self.next_ms==frame['sim_ms'] and self.pending is None,'业务挑战时钟不连续或漏核回执')
        self.next_ms+=STEP
        if self.conflict:self._legacy(ms,frame,scene)
        else:self._dock(ms,frame,scene)

    def observe(self,ms,frame,scene,decision,control):
        wait=(self.q=='Q23.1' and self.case['condition']['params'].get('event')=='始终不放行')
        if wait and not self.confirmed:
            ld=decision.get('product',{}).get('ld') or {}
            packets=frame.get('world',{}).get('permits') or {}
            owner=packets.get('visits',{}).get('A') or {}
            current=[x for x in ld.get('visits',[]) if x.get('zone')=='A' and x.get('inside')
                     and x.get('request') and x.get('stop_id')==owner.get('stop') and
                     x.get('granted') is False and x.get('arrived_ns')==owner.get('entered_ms',-1)*1000000]
            if (len(current)==1 and owner.get('inside') and ld.get('valid') is True and
                    not packets.get('sends') and not packets.get('replies') and
                    (control.get('receipt') or {}).get('stopped') is True and abs(frame['speed'])<=.05):
                self.pending=dict(source='S.Traffic.visit',source_ms=ms,owner=deepcopy(owner),
                                  visit=deepcopy(current[0]),speed_mps=frame['speed'])
        if self.q=='Q23.4' and self.case['condition']['params'].get('stop_match') and not self.confirmed:
            ld=decision.get('product',{}).get('ld') or {}
            zones=[s for s in scene.get('zones',[]) if s.get('kind')=='traffic' and s.get('id')=='A']
            if (ld.get('valid') is False and ld.get('source_ns')==ms*1000000 and
                    len(zones)==1 and ld.get('reason') in ('no_stop_point:A','ambiguous_stop_point:A')):
                self.pending=dict(source='S.Traffic.stops',source_ms=ms,zone=deepcopy(zones[0]))
        if not self.pending:return []
        item=self.pending
        self.pending=None
        require(ms==item['source_ms']==frame['sim_ms'],'业务挑战回执时刻不符')
        p=decision.get('permission',{})
        ld=decision.get('product',{}).get('ld') or {}
        c=control.get('receipt') or {}
        h=c.get('header') or {}
        tick=(p.get('context')==self.context and ld.get('source_ns')==ms*1000000)
        c1=bool(c.get('accepted') is True and c.get('grant')==p.get('grant') and
                h.get('source')=='c1' and h.get('instance')==self.context['task'] and
                h.get('stamp_ms')==ms and h.get('expires_ms',-1)>ms and h.get('context')==self.context)
        proof=dict(input=item,source_ns=ld.get('source_ns'),grant=p.get('grant'),
                   c1_accepted=c1,events=deepcopy(ld.get('events',[])),reason=ld.get('reason'))
        if wait:
            matched=tick and c1 and control.get('brake',0)>0 and control.get('throttle')==0
            op='traffic_wait'
            reason='ungranted_stop_observed' if matched else 'ungranted_stop_unconfirmed'
            self.confirmed=True
        elif self.q=='Q23.4':
            matched=tick and c1 and not p.get('move') and control.get('brake',0)>0
            op='traffic_stop_match'
            reason=ld['reason']
            self.confirmed=True
        elif self.conflict:
            matched=(tick and ld.get('valid') and item['signal'] in scene.get('signals',[]) and
                     'rejected_traffic:' in proof['events'])
            op='legacy_global'
            reason='ld_rejected_unscoped' if matched else 'global_rejection_unconfirmed'
        else:
            matched=(tick and ld.get('valid') is False and ld.get('reason','').startswith(
                     ('dock_source_missing:','dock_source_invalid:','dock_edge_invalid')))
            if not matched:return []
            self.confirmed=True
            op='dock_fault'
            reason=ld['reason']
        response=dict(id=f"{self.case['display_id']}/{op}/{ms}",source_ms=ms,op=op,
                      status=('applied' if wait else 'rejected') if matched else 'unconfirmed',
                      reason=reason,evidence=proof)
        frame['business_response']=deepcopy(response)
        return [response]
