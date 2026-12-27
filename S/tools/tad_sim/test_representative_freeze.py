"""真实暂停的准入和回读反例。测试时用显式双时钟，不发起运行。"""
import json
from types import SimpleNamespace

import pytest

from adapter.editable_world import object_id
from formal_blockage import WALL
import representative_freeze as pause


def test_only_a_stopped_vehicle_on_the_approach():
    test=pause.Stop()
    p=SimpleNamespace(x=185.,y=510.,speed=0.)
    scene=dict(entities=[dict(WALL,id=object_id(WALL),kind='static',speed=0.)])
    for t in range(0,2000,50):
        assert test.step(t,p,scene) is None
    p.speed=.06
    test.step(2000,p,scene)
    p.speed=.01
    for t in range(2050,3050,50):
        assert test.step(t,p,scene) is None
    assert test.step(3050,p,scene)==3050
    for t in range(3100,5250,50):
        p.speed=.5 if t==3450 else 0.
        assert test.step(t,p,scene)==3050
    scene['entities'][0]['width']=3.
    with pytest.raises(ValueError):
        test.step(5250,p,scene)


def snapshot(t):
    return dict(sdk_ms=t,sim_ms=t,monotonic_ns=50_000_000+t*1_000_000+(2_100_000_000 if t>1200 else 0),
        speed=0.,world=dict(token='trial'),representative_business=dict(ms=t,cid=pause.CID,
        freeze_due_ms=1100 if t>=1100 else None),control=dict(lease_age={},sequence=0,accepted=False,
        brake=1.,reason='control_not_allowed'))


class Service:
    active_token='trial'
    phase='running'
    token='trial'
    manifest=dict(formal=dict(condition_sha256=pause.CID),campaign=dict(cid=pause.CID),
                  mode='formal',recording='locked')

    def __init__(self,drift=False):
        self.t=1050
        self.clock=1_100_000_000
        self.drift=drift
        self.completed=self
        self.resume_ended=SimpleNamespace(is_set=lambda:True)
        self.calls=[]

    def wait(self,duration):
        self.clock+=round(duration*1e9)
        if self.drift or self.phase!='paused':
            self.t+=50
        return False

    def pause(self,body):
        self.calls.append('pause')
        self.phase='paused'
        self.t+=100
        self.clock+=100_000_000
        return dict(body,phase='paused')

    def resume(self,body):
        self.calls.append('resume')
        self.phase='continuing'
        return dict(body,phase='running')

    def latest(self,obj):
        return dict(status='recording',count=self.t//50+1,interventions=[],
                    packet=dict(frame=snapshot(self.t),sample_ms=self.t))


def test_drift_fails_but_originating_job_is_released(monkeypatch):
    service=Service(drift=True)
    monkeypatch.setattr(pause.time,'monotonic_ns',lambda:service.clock)
    with pytest.raises(ValueError,match='实况仍推进'):
        pause.watch(service,service)
    assert service.calls==['pause','resume']
    with pytest.raises((KeyError,ValueError)):
        pause.validate(service.formal_pause,service.token)


def test_actual_two_clock_receipt_replays_at_exact_frame(tmp_path,monkeypatch):
    service=Service()
    monkeypatch.setattr(pause.time,'monotonic_ns',lambda:service.clock)
    pause.watch(service,service)
    assert service.calls==['pause','resume']
    with pytest.raises(ValueError):
        pause.watch(service,service)
    claim=service.formal_pause
    pause.validate(claim,service.token)
    with pytest.raises(ValueError):
        pause.validate(dict(claim,end_ns=claim['end_ns']-1),service.token)
    with pytest.raises(ValueError):
        pause.validate(claim,'foreign')
    run=SimpleNamespace(path=tmp_path,run_id=service.token)
    (tmp_path/'formal-finished.json').write_text(json.dumps(dict(pause=claim)))
    for wrong in (False,True):
        audit=pause.Audit(run)
        for t in range(0,1250,50):
            frame=snapshot(t)
            audit.step(frame,frame['representative_business'])
        frame=snapshot(1250)
        if wrong:
            frame['monotonic_ns']-=2_100_000_000
            with pytest.raises(ValueError,match='推进'):
                audit.step(frame,frame['representative_business'])
            with pytest.raises(ValueError):
                audit.finish([])
        else:
            audit.step(frame,frame['representative_business'])
            proof,marks,occurred=audit.finish([dict(monotonic_ns=1_500_000_000,stamp_ms=1200)])
            assert occurred and marks['freeze_resumed']==1250 and len(proof['received_during_hold'])==1
            assert proof['elapsed_ns']==pause.HOLD_NS and proof['simulation_advance_ms']==0
