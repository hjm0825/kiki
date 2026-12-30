"""Extra timing receipts around native synchronous S step messages.

The serial SDK may dispatch step n+1 before the WebSocket has delivered n.
Arm ahead of time in a small ring. Reuse is only evidence if the verifier
can prove the new slot was live before the preceding callback began.
"""
import os
import sqlite3
import time
from contextlib import closing

from history import _save
from release_store import digest_file
from runtime_diagnostics import RuntimeDiagnostics

from .deadline import OUTER_BUDGET_NS, StepDeadline, clock_identity
from .scenarios import CONTROLLER, PLANNER, STEP, digest


_WINDOW=8
_ROLES=('control','planning')


def active_parameters(profile,coordinator):
    """Read back the *loaded* configuration, not the defaults we requested."""
    if coordinator.poll() is not None:
        raise ValueError('调度器已退出')
    namespace=os.readlink(f'/proc/{coordinator.pid}/ns/time')
    clock=clock_identity()
    if namespace!=clock['namespace'] or clock['offset_ns'] or clock['resolution_ns']!=1:
        raise ValueError('独立计时时钟不可比')
    uri=(profile/'data/service.sqlite').as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        settings=db.execute('SELECT play_rate,coord_mode FROM sys_config').fetchall()
        pair=db.execute('SELECT modules FROM module_scheme WHERE id=1').fetchall()
        loaded=db.execute("SELECT scheme_id FROM multiego_scheme WHERE name='Ego_001'").fetchall()
        spec=db.execute('SELECT name,exec_period,response_time,step_timeout FROM module_config '
                        'WHERE name IN (?,?) ORDER BY name',(CONTROLLER,PLANNER)).fetchall()
    timeout=OUTER_BUDGET_NS//1_000_000
    if (settings!=[(100,1)] or loaded!=[(1,)] or pair!=[(CONTROLLER+':50\n'+PLANNER+':50',)] or
            spec!=[(name,STEP,STEP,timeout) for name in (CONTROLLER,PLANNER)]):
        raise ValueError('实装调度、周期或通信时限与候选不符')
    return dict(pid=os.getpid(),clock=clock,coordinator_pid=coordinator.pid,
                coordinator_time_ns=namespace,mode=settings[0][1],period_ms=spec[0][1],
                timeout_ms=spec[0][3],scheme=pair[0][0],
                config_sha256=digest_file(profile/'sys/local_service.config'))


class MeasuredDiagnostics(RuntimeDiagnostics):
    """Retain S's complete, unchanged status packets alongside kernel receipts."""
    def __init__(self,state,url,manifest,coordinator):
        super().__init__(state,url,manifest)
        self.profile=state/'native-profile'
        self.process=coordinator
        self.token=manifest['request_id']
        self.session=state/'sessions'/self.token
        self.proof=dict(token=self.token,window=_WINDOW,resumes=0,steps=[])
        self.slots=[]

    def before_resume(self):
        # _receive already holds this lock when it calls _apply.
        with self.lock:
            if self.slots or self.proof['resumes'] or self.proof['steps']:
                raise ValueError('重复开始或暂停期间出现实际步')
            self.proof.update(active_parameters(self.profile,self.process))
            for _ in range(_WINDOW):
                slot={role:StepDeadline(OUTER_BUDGET_NS) for role in _ROLES}
                self.slots.append(slot)
                for timer in slot.values():
                    timer.arm()
            self.proof['resumes']+=1
            _save(self.session/'resume.json',dict(before_resume_ns=time.monotonic_ns(),
                                                  token=self.token),durable=True)

    def _apply(self,packet):
        stamp=packet.get('stepMessage') or {}
        if stamp.get('msgInfo') or stamp.get('timestamp'):
            received=time.monotonic_ns()
            steps=self.proof['steps']
            if len(steps)>=3601 or self.proof['resumes']!=1:
                super()._apply(packet)
                raise ValueError('派发计时窗口外收到实际步')
            slot=self.slots[len(steps)%_WINDOW]
            readings={role:timer.finish() for role,timer in slot.items()}
            for timer in slot.values():
                timer.arm()
            steps.append(dict(seq=len(steps)+1,sdk_ms=stamp.get('timestamp'),
                              received_ns=received,packet_sha256=digest(packet),**readings))
        super()._apply(packet)

    def close(self):
        try:
            super().close()
        finally:
            # Unused future slots never contribute to the denominator.
            for slot in self.slots:
                for timer in slot.values():
                    timer.close()
            _save(self.session/'dispatch-deadlines.json',self.proof,durable=True)
