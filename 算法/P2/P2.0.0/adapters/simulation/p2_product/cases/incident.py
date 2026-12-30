"""Input schedule and independent readback for the Q27 fault scenarios.

Commands are requests to the isolated SDK host. Only a matching, measured
return can close an event. They never stand in for an actuator or an ACK.
"""
from copy import deepcopy
import math
from formal import require,digest
from .localization import configuration
from ..scenarios import STEP


def _actions(case):
    if case['clause']=='Q27.8' and case.get('operator_actions')==['reset']:
        # There is no scripted recovery decision in the operator drill.
        return ('emergency',)
    return {
        'Q27.1':('switch',), 'Q27.2':('switch',), 'Q27.3':('protection',),
        'Q27.4':('perception_gap',) if case['external_ops']==['perception'] else ('solver_failure',),
        'Q27.5':('lose_stream',), 'Q27.6':('exit_module',),
        'Q27.7':('takeover','return_auto','choose'), 'Q27.8':('emergency','recover'),
        'Q27.9':('invalid_recovery',), 'Q27.10':('compound_first','compound_second'),
    }[case['clause']]


class Incident:
    def __init__(self,case,token,epoch):
        self.case=case
        self.token,self.epoch=token,epoch
        self.op,=case['external_ops']
        self.actions=_actions(case)
        self.last=self.source=-STEP
        self.pending={}
        self.sent={}
        self.completed={}
        self.trace=[]
        self.original={}
        self.still=self.stopped_ms=self.first=None
        self.changed=None
        self.gap_start=None
        self.gap_count=0
        self.gap_return=None
        self.challenge=None
        self.delivery=[]
        self.absent=[]
        self.final=None
        if case['clause']=='Q27.3' and not case.get('supplement'):
            from .protection import Intrusion
            self.challenge=Intrusion(case)

    def view(self,ms,context,observed,frame):
        require(self.challenge and context.get('task')==self.token and context.get('epoch')==self.epoch,
                '感知挑战任务或来源不符')
        return self.challenge.view(ms,context,observed,frame)

    def _delivery(self,ms,context,observed,frame):
        proof=frame['world'].get('s09',{})
        if proof.get('index') is None:
            if proof.get('reason') or self.delivery:self.absent.append(ms)
            return False
        header=observed.get('header') or {}
        matches=[o for o in observed.get('objects',[]) if o['id']==proof.get('object_id')]
        if not (observed.get('complete') is True and header.get('context')==context and
                header.get('instance')==self.token and header.get('source')=='perception' and
                header.get('stamp_ms')==ms and header.get('expires_ms',-1)>=ms and
                len(matches)==1 and proof.get('source_ms')==ms):
            self.absent.append(ms)
            return False
        if not self.delivery or self.delivery[-1]['index']!=proof['index']:
            self.delivery.append(dict(source_ms=ms,index=proof['index'],object=deepcopy(matches[0])))
        if self.final is None and proof.get('final_input_ms')==ms:self.final=ms
        return True

    def _start(self,ms,frame):
        first=self.actions[0]
        if first=='switch': return ms==0
        if first=='compound_first' and 'execution_link' in frame:
            return frame['execution_link'].get('anchor') is not None
        if first=='protection': return bool(self.delivery)
        if first=='perception_gap':
            for result in frame['world']['results']:
                cmd=result['command']
                if (result['origin']=='event' and result['event']=='q27_gap/1/interrupt' and
                        result['scene_epoch']==self.epoch and not result['error'] and result['effective_ms']==ms and
                        cmd.get('op')=='perception' and cmd.get('action')=='interrupt' and
                        cmd['frames']==round(self.case['condition']['params']['duration_s']*1000/STEP)):
                    self.gap_start=ms
                    return True
            return False
        return frame['x']>=190.

    def _due(self,ms,frame):
        if not self.sent:
            if self._start(ms,frame):return self.actions[0]
            return None
        if len(self.sent)==len(self.actions):return None
        action=self.actions[len(self.sent)]
        if action=='compound_second':
            if 'execution_link' in frame:
                return action if frame['execution_link'].get('emergency_ms')==ms else None
            return action
        prior=self.actions[len(self.sent)-1]
        if prior not in self.completed:return None
        if action in ('return_auto','recover') and (self.stopped_ms is None or
                self.stopped_ms<self.sent[prior]['source_ms']):return None
        return action

    def next(self,ms,context,observed,frame):
        require(ms==self.source+STEP==self.last+STEP and frame['sim_ms']==ms and
                context.get('task')==self.token and context.get('epoch')==self.epoch and
                all(type(frame[k]) in (int,float) and math.isfinite(frame[k]) for k in ('x','y','speed')),
                '故障注入时钟或任务不匹配')
        self.source=ms
        if self.case['clause']=='Q27.3':self._delivery(ms,context,observed,frame)
        action=self._due(ms,frame)
        if self.gap_start is not None and self.gap_return is None:
            if observed.get('complete') is False:
                self.gap_count+=1
            elif (observed.get('complete') is True and
                    (observed.get('header') or {}).get('stamp_ms',-1)>=self.gap_start):
                self.gap_return=ms
        if not action:return {}
        if self.first is None:self.first=ms
        params=deepcopy(self.case['condition']['params'])
        if action=='switch':
            params.update(configuration(self.case))
        key=f"{self.case['display_id']}/{action}"
        command=dict(id=key,source_ms=ms,op=self.op,action=action,params=params)
        self.sent[action]=command
        self.pending[key]=command
        self.original[key]=deepcopy(context)
        self.trace.append(dict(ms=ms,kind='sent',command=deepcopy(command),
                               measured={k:frame[k] for k in ('x','y','speed')}))
        return deepcopy(command)

    def observe(self,ms,context,observed,frame,decision,control):
        require(self.source==ms==self.last+STEP and context.get('task')==self.token and
                context.get('epoch')==self.epoch,'故障回执断帧或其他任务')
        self.last=ms
        if abs(frame['speed'])<=.05:
            if self.still is None:self.still=ms
        else:
            self.still=self.stopped_ms=None
        receipt=control.get('receipt') or {}
        hdr=receipt.get('header') or {}
        permission=decision.get('permission') or {}
        verified=bool(receipt.get('accepted') is True and hdr.get('context')==context and
                      hdr.get('instance')==self.token and hdr.get('source')=='c1' and
                      hdr.get('stamp_ms')==ms and hdr.get('expires_ms',-1)>ms and
                      receipt.get('grant')==permission.get('grant'))
        if (self.still is not None and ms-self.still>=1000 and
                verified and receipt.get('stopped') is True):
            self.stopped_ms=ms
        else:self.stopped_ms=None
        state=(decision.get('product') or {}).get('incident') or {}
        transition=dict(state=state.get('state'),phase=permission.get('phase'),grant=permission.get('grant'),
                        move=permission.get('move'),received=verified,stop=self.stopped_ms is not None)
        if digest(transition)!=self.changed:
            self.trace.append(dict(ms=ms,kind='state',speed=frame['speed'],**deepcopy(transition)))
            self.changed=digest(transition)
        ack=state.get('ack')
        if not ack:return []
        cmd=self.pending.get(ack.get('id'))
        require(cmd and ack.get('op')==self.op and type(ack.get('source_ms')) is int and
                cmd['source_ms']<=ack['source_ms']==ms and self.original[cmd['id']]==context and
                ack.get('status') in ('applied','rejected','unconfirmed') and
                type(ack.get('reason')) is str and ack['reason'].strip() and
                type(ack.get('evidence')) is dict and (ack['status']=='unconfirmed' or ack['evidence']),
                '未匹配真实故障命令、时刻、身份或证据')
        self.trace.append(dict(ms=ms,kind='ack',response=deepcopy(ack)))
        if ack['status']!='unconfirmed':
            del self.pending[cmd['id']]
            self.completed[cmd['action']]=ms
        return [dict(id=cmd['id']+'/receipt/'+str(ms),source_ms=ms,op=self.op,
                   status=ack['status'],reason=ack['reason'],
                   evidence=dict(command=deepcopy(cmd),response=deepcopy(ack),
                       control_verified=verified,measured_speed=frame['speed'],
                       stop_confirmed_ms=self.stopped_ms,permission=deepcopy(permission)))]

    def summary(self):
        pending=[e for e in self.actions if e not in self.sent]
        challenge={}
        if self.case['clause']=='Q27.3':
            p=self.case['challenge_profile']
            if self.final is None or [x['index'] for x in self.delivery]!=list(range(len(p['path']))):
                pending.append('protection_transition')
            if self.absent:pending.append('protection_samples')
            challenge=dict(source=p['source'],physical=p['physical'],samples=deepcopy(self.delivery),
                           missing_ms=list(self.absent),final_input_ms=self.final)
        return dict(missing=pending,unconfirmed=sorted(self.pending),trigger_ms=self.first,challenge=challenge,
                    perception_loss_ms=self.gap_start,perception_frames=self.gap_count,
                    first_recovery_ms=self.gap_return,events=deepcopy(self.trace))
