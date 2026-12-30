"""One locked, pre-departure loss case. The S actuator still owns the timeout.

The published C1 return stays intact. Only delivery to the simulation actuator
is interrupted. No dropped sequence is ever reported as the applied command.
"""
from dataclasses import asdict
import time
from adapter.adapter_core import ControlGate, ControlRequest
from representative_control_loss import CID
from .scenarios import STEP,header


class Feedback:
    """Compare the S receiver identity to the preceding published command.

    This observer has no access to drop parameters, anchor or trial times.
    The last accepted S command can still be within the actuator watchdog
    even though it is too old to justify another planner authorization.
    """
    def __init__(self,context):
        self.context=context
        self.raised=False

    def inspect(self,ms,last,frame,scene):
        if last is None:return
        out=last['output']
        age=ms-(out['source_sequence']-1)*STEP if out['accepted'] else None
        valid=(out['accepted'] and out['source_sequence']==last['sequence'] and age==STEP
               and last['source_ms']==ms-STEP)
        frame['actuator_feedback']=dict(measured_ms=ms,source_sequence=out['source_sequence'],
                 published_sequence=last['sequence'],age_ms=age,matched=valid)
        if not self.raised and not valid:
            key=f"{self.context['task']}/unacknowledged/{ms}"
            scene['operation_request']=dict(header=header(self.context,'execution_monitor',ms,ms//STEP+1),
                     id=key,session=key,action='link_loss',choice='actuator_receipt_missing')
            self.raised=True


class Delivery:
    def __init__(self,case,context):
        if case['cid']!=CID or case['condition']['params']['first']!='控制失联':
            raise ValueError('控制断流场景身份不符')
        self.context=context
        self.gate=ControlGate(.5)
        self.monitor=Feedback(context)
        self.anchor=None
        self.last=None
        self.held=0
        self.lost=0
        self.started=False
        self.timeout=None
        self.emergency=None
        self.identity=dict(scene_epoch=context['epoch'],task_id=context['task'])
        self.command=None
        self.terminal=None

    def input(self,ms,frame,scene):
        self.monitor.inspect(ms,self.last,frame,scene)
        now=self.last or {}
        if self.anchor is None:
            scene['dispatch_inhibited']=True
        if self.lost and self.timeout is None and now['output']['reason']=='timeout':
            if ms-STEP-self.anchor['stamp_ms']>500:
                self.timeout=ms
        if self.timeout==ms or self.timeout is not None and ms==self.timeout+STEP:
            urgent=ms!=self.timeout
            kind='emergency' if urgent else 'link_loss'
            if urgent:self.emergency=ms
            key=f"{self.context['task']}/{kind}/{ms}"
            scene['operation_request']=dict(header=header(self.context,'execution_monitor',ms,ms//STEP+1),
                  id=key,session=key,action=kind,choice='simulated_button' if urgent else 'actuator_timeout')
        frame['execution_link']=dict(anchor=self.anchor,dropped=self.lost,
                            timeout_ms=self.timeout,emergency_ms=self.emergency,
                            previous=now.get('output'),stamp_ms=ms)

    def deliver(self,ms,frame,control):
        z=control.get('receipt') or {}
        h=z.get('header') or {}
        if (z.get('accepted') is not True or h.get('context')!=self.context or
                h.get('stamp_ms')!=ms or h.get('sequence')!=ms//STEP+1):
            raise ValueError('断流试验未取得同任务控制端原始回执')
        source=h['sequence']
        command=ControlRequest(sequence=source,stamp_seconds=ms/1000.,
            throttle=control['throttle'],brake=control['brake'],steer=control['steer'],**self.identity)
        params=dict(now_sim=ms/1000.,now_monotonic=time.monotonic(),**self.identity)
        forwarded=self.anchor is None
        accepted=None
        if forwarded:
            accepted=self.gate.receive(command,**params)
            self.started|=abs(frame['speed'])>.05 or command.throttle>0
            if not accepted or self.started or command.brake!=1 or command.steer!=0:
                raise ValueError('控制断流之前未连续实收全制动，禁止注入')
            self.held+=1
            if self.held==5:
                self.anchor=dict(sequence=source,stamp_ms=ms)
        else:
            self.lost+=1
        output=self.gate.output(control_allowed=True,**params)
        if (output.throttle!=0 or output.brake!=1 or output.steer!=0 or
                (not forwarded and output.accepted and output.source_sequence!=self.anchor['sequence'])):
            raise ValueError('截断的控制量被采用或独立制动失效')
        proof=dict(sequence=source,command=asdict(command),forwarded=forwarded,accepted=accepted,
                   output=asdict(output),source_ms=ms,monotonic=params['now_monotonic'])
        self.last=proof
        frame['actuator_delivery']=proof
        applied=dict(throttle=output.throttle,brake=output.brake,steer=output.steer,
                     reason=output.reason,receipt=dict(accepted=output.accepted))
        return applied, (output.source_sequence-1)*STEP if output.accepted else None

    def observe(self,ms,raw,io):
        locks=raw.get('interlocks') or []
        active={r['reason']:r['level'] for r in locks if not r['cleared']}
        response=raw.get('operation_reply') or {}
        if self.timeout==ms and active.get('actuator_timeout')==3 and response.get('accepted') is True:
            io.reply('compound_first',ms,True,'actuator_loss_latched',
                     dict(anchor=self.anchor,dropped=self.lost,timeout_ms=ms,locks=locks))
        if self.emergency==ms and active.get('simulated_button')==4 and active.get('actuator_timeout')==3 and response.get('accepted') is True:
            io.reply('compound_second',ms,True,'independent_emergency_latched',
                     dict(anchor=self.anchor,dropped=self.lost,timeout_ms=self.timeout,emergency_ms=ms,locks=locks))
