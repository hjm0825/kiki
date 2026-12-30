"""Private S traction channel for confirmed physical actuator loss in Q22.14.

The script can ask to open an actual traction contact. The separate sampler
observes the physical result. A visible sensor return and the planner's own
input receipt are both necessary. Never forward a script cause or future time.
"""
from copy import deepcopy
import math

from .scenarios import STEP, digest

PROTOCOL='S.actor.drive/1'
LEAD=(3<<30)+22
BASE={
    2266:'e39de2ef50986a9144fbd1063f65754190eaf680498148e7f410f863b689f22d',
    2269:'39079cb0b86895d9861a54b7dbe7241950f54103eafc2de7ea0cbe3f9e1a9f40',
    2272:'179c8b5846ab596bf1d81ef62bae7b8882984f997e224234baf138f9d9d67180',
    2275:'7c254f905c1db21686d6528f920e6fed6a5f90851d278e56be1229d11c582d03',
}
SLOTS={n+i:n for n in BASE for i in range(3)}


def selected(case):
    return (isinstance(case,dict) and type(case.get('slot')) is int and case['slot'] in SLOTS)


def bound(case):
    if not selected(case):
        return False
    n=SLOTS[case['slot']]
    body={k:v for k,v in case.items() if k!='case_sha256'}
    plain={k:v for k,v in body.items() if k not in ('slot','display_id','rep')}
    # Only the new evidence requirements may differ from the four original
    # programs. This binding never reaches planner input.
    ops=[] if n==2269 else ['borrowing_permission']
    if not (case.get('clause')=='Q22.14' and plain.get('requirements')==plain.get('external_ops')==ops+['actor_drive']
            and type(case.get('rep')) is int and case['rep']==case['slot']-n+1
            and case.get('display_id')==f"P{case['slot']:04d}"
            and digest(body)==case.get('case_sha256')
            and digest(dict(plain,requirements=ops,external_ops=ops))==BASE[n]):
        raise ValueError('故障执行与原始 Q22.14 车型、脚本、地图、权限或版本不符')
    return True


def actuator(owner_type):
    from .actor_drive import DriveOwnerMixin
    class ScriptDrive(DriveOwnerMixin,owner_type):
        pass
    return ScriptDrive


class Channel:
    """One lifecycle and one independent low-level reader per selected world."""
    def __init__(self,owner,receiver):
        from .actor_drive import DriveSource
        self.owner=owner
        self.receiver=receiver
        owner.bind_drive(LEAD,created_ms=0)
        self.source=DriveSource(owner,receiver)
        self.previous=None
        self.attempted=False
        self.tick=-STEP
        self.trace=None

    def sample(self,ms,actors):
        if ms!=self.tick+STEP:
            raise ValueError('驱动状态源时钟不连续')
        self.tick=ms
        matches=[o for o in actors if o['id']==LEAD]
        current=matches[0] if len(matches)==1 else None
        speed=current['speed'] if current is not None else None
        action=None
        if not self.attempted and speed==0 and self.previous is not None and self.previous>0:
            self.attempted=True
            action=self.owner.open_drive(ms,self.receiver,token=self.owner.token,epoch=self.owner.epoch,
                                         actor_id=LEAD,created_ms=0)
        self.previous=speed
        self.trace=dict(actuation=action,reading=self.source.sample(ms))

    def deliver(self,ms,frame,obs,scene):
        if self.trace is None or ms!=self.tick or 'actor_drive' in frame or 'actor_drive' in scene:
            raise ValueError('牵引状态未采样、重复发送或错拍')
        projected=self.source.project(ms,frame['observation'])
        matching=[v for v in obs['objects'] if v['id']==str(LEAD)]
        tracks=[v for v in scene['tracks'] if v['id']==str(LEAD)]
        offer=None
        if (projected is not None and obs['complete'] is True and len(matching)==len(tracks)==1
                and tracks[0]['kind']=='vehicle' and tracks[0]['occluded'] is False
                and not tracks[0].get('visible_fragment') and matching[0]['dynamic'] is True
                and matching[0]['kind']=='vehicle' and obs['header']['stamp_ms']==ms
                and obs['header']['instance']==self.owner.token and obs['header']['expires_ms']>ms):
            o=matching[0]
            actual=self.trace['reading']
            if (all(abs(actual[k]-o['pose'][k])<=1.e-8 for k in ('x','y','yaw'))
                    and all(abs(actual[k]-o[k])<=1.e-8 for k in ('length','width'))
                    and abs(math.hypot(o['vx'],o['vy'])-projected['speed_mps'])<=1.e-8):
                offer=dict(source=PROTOCOL,**projected)
        frame['actor_drive']=dict(self.trace,projection=projected)
        scene['actor_drive']=deepcopy(offer)
        self.trace=None


def record(bridge,ms,scene,decision):
    """Record receipt transitions separately from the physical injection."""
    ack=(decision.get('product') or {}).get('actor_drive')
    packet=scene.get('actor_drive')
    def invalidate(state, status, reason):
        # Withdraw the local claim immediately. No inferred native confirmation.
        if bridge._changes.get(('actor_drive','contact'))=='open':
            bridge._change(ms,'actor_drive','contact',state,status,'open_contact_invalidated',receiver=ack)
        bridge._changes.pop(('actor_drive','decision'),None)
        bridge._change(ms,'actor_drive','invalid',state,status,reason,receiver=ack)
    if not isinstance(ack,dict) or type(ack.get('at_ms')) is not int or ack.get('at_ms')!=ms:
        invalidate('unconfirmed','unconfirmed','drive_receipt_unconfirmed')
        return
    state=ack.get('state')
    if state=='rejected':
        invalidate('rejected','rejected','drive_input_rejected')
        return
    if state not in ('open','absent','pending','connected') or ack.get('mapped') is not (state=='open'):
        invalidate('conflict','rejected','drive_input_conflict')
        return
    if state=='open':
        target=ack.get('target')
        valid=(isinstance(packet,dict) and packet.get('source')==PROTOCOL and packet.get('connected') is False
               and packet.get('source_ms')==ms and packet.get('expires_ms')==ms+STEP
               and ack.get('mapped') is True and ack.get('previous_ms')==ms-STEP
               and target==str(LEAD) and digest(ack.get('source'))==digest(packet))
        if not valid:
            invalidate('conflict','rejected','drive_input_conflict')
            return
        bridge._changes.pop(('actor_drive','invalid'),None)
        bridge._change(ms,'actor_drive','contact',state,'applied','open_contact_received',receiver=ack)
        lp=(decision.get('product') or {}).get('lp') or {}
        reason='lead_stop:'+target+':disabled'
        if lp.get('target')==target and reason in lp.get('diagnostics',[]):
            bridge._change(ms,'actor_drive','decision',state,'applied','leader_disabled_received',
                           receiver=ack,observation=reason)
    else:
        bridge._changes.pop(('actor_drive','invalid'),None)
        if bridge._changes.get(('actor_drive','contact'))=='open':
            bridge._change(ms,'actor_drive','contact',state,'applied','open_contact_expired',receiver=ack)
            bridge._changes.pop(('actor_drive','decision'),None)
