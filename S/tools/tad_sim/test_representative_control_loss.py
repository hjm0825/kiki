"""Q27.10 以真实 ControlGate 复算 500 ms 界线和双事件顺序。"""
from pathlib import Path
from types import SimpleNamespace as Item

import pytest

from adapter.adapter_core import ControlGate,ControlRequest
import representative_control_loss as fault
import representative_emergency
import representative_permit_proof


def runtime():
    return Item(run_dir=Path('/tmp/test'),epoch=3,task='test/1',state=Item(speed=0.),moved=False)


def exercise(monkeypatch,bad=None):
    host=runtime()
    gate=ControlGate()
    link=fault.Link(fault.CID,gate.timeout_seconds)
    audit=fault.Audit()
    monkeypatch.setattr(representative_permit_proof,'take',lambda f,k,*_:f['wire'].get(k,[]))
    monkeypatch.setattr(representative_emergency,'receipt',lambda path:{'callback':dict(line=17)})
    for i,t in enumerate(range(50,2201,50),1):
        clock=(t-50)/1000
        stopped=i<=5
        msg=ControlRequest(3,host.task,i,clock,0. if stopped else .2,1. if stopped else 0.,0.)
        args=dict(scene_epoch=3,task_id=host.task,now_sim=clock,now_monotonic=clock)
        if not link.withhold(msg,host):
            ok=gate.receive(msg,**args)
            link.received(msg,host,t-50,ok)
        applied=gate.output(**args,control_allowed=i>5)
        button=link.button(t,applied)
        f=dict(sim_ms=t,world=dict(token='test',epoch=3),speed=0.,control_link=link.drain(),
               control=dict(accepted=applied.accepted,reason=applied.reason,sequence=applied.source_sequence,
                            brake=applied.brake,throttle=applied.throttle),
               wire={'/sim/control_cmd':[(dict(sdk_ms=t-50,observed_sdk_ms=t-50),msg)],
                     '/trouble/diagnose':[({},Item(data=button))]},
               outputs=dict(applied_task='test/1'),navigation=dict(requested=None))
        if t==550:
            if bad=='sequence':
                f['control_link']['callbacks']=[]
            elif bad=='deliver':
                f['control_link']['callbacks'][0][1]=True
            elif bad=='pressed':
                f['wire']['/trouble/diagnose'][0][1].data=1
            elif bad=='drive':
                f['control']['sequence']=i
            elif bad=='brake':
                f['control']['brake']=.1
            elif bad=='continue':
                f['navigation']['requested']='continue'
        if t==750:
            assert not button and applied.brake==1.
        if t==800:
            assert applied.reason=='timeout' and not button
        if t==850:
            assert button
        audit.step(f,dict(ms=t))
    return audit.finish(None)


def test_c1_link_cut_before_drive_request_and_independent_button(monkeypatch):
    triggered,e,m,notes=exercise(monkeypatch)
    assert triggered and m['link.cut']==300 and m['link.propulsion_request']==300
    assert m['link.timeout']==800 and m['link.emergency']==850 and m['link.still']==1850
    assert 'link.moved' not in m and len(notes)==1 and e['cut_samples']==39
    assert e['last_delivered']==dict(sequence=5,stamp=200,seen=250)


@pytest.mark.parametrize('bad',['sequence','deliver','drive','brake','pressed','continue'])
def test_no_fabricated_timeout_or_dropped_command_execution(monkeypatch,bad):
    with pytest.raises(ValueError):
        exercise(monkeypatch,bad)


def test_no_activation_after_motion_or_for_another_condition():
    for cid,limit in (('other',.5),(fault.CID,.6)):
        with pytest.raises(ValueError):
            fault.Link(cid,limit)
    host=runtime()
    link=fault.Link(fault.CID,.5)
    for i in range(30):
        msg=ControlRequest(3,host.task,i,i/20,0.,1.,0.)
        host.moved=i==2
        assert not link.withhold(msg,host)
        link.received(msg,host,50*i,True)
    assert not link.active


def test_armed_window_rejects_another_task():
    link=fault.Link(fault.CID,.5)
    host=runtime()
    for i in range(5):
        msg=ControlRequest(3,host.task,i,i/20,0.,1.,0.)
        link.received(msg,host,50*i,True)
    assert link.active
    host.task='other/1'
    with pytest.raises(ValueError):
        link.withhold(msg,host)


def test_rejected_startup_command_and_task_local_sequence(monkeypatch):
    monkeypatch.setattr(representative_permit_proof,'take',lambda f,k,*_:f['wire'][k])
    audit=fault.Audit()
    gate=ControlGate()

    def feed(i,task,seq,used):
        cmd=ControlRequest(3,task,seq,i*.05,0.,1.,0.)
        t=i*50
        if used is not None:
            assert gate.receive(cmd,scene_epoch=3,task_id='test/1',now_sim=i*.05,now_monotonic=i*.05)==used
        rec=dict(observed_sdk_ms=t,sdk_ms=t)
        return audit.commands(dict(sim_ms=t,world=dict(token='test',epoch=3),speed=0.,
                                   control_link=dict(callbacks=[[seq,used]]),
                                   wire={'/sim/control_cmd':[(rec,cmd)]}))

    feed(0,'test',8,False)
    for i in range(1,6):
        feed(i,'test/1',i,True)
        assert audit.before==i
    assert audit.anchor==dict(sequence=5,stamp=250,seen=250)
    feed(6,'test/1',6,None)
    assert audit.dropped=={6}
    for seq in (5,6):
        with pytest.raises(ValueError,match='序号'):
            feed(7,'test/1',seq,None)
    with pytest.raises(ValueError,match='身份'):
        feed(7,'test',9,None)


@pytest.mark.parametrize('sequence,phase,valid',[(4,200,True),(5,200,False),(6,200,False),
                                                (5,150,True),(4,150,False)])
def test_interruption_on_both_sides_of_actuator_tick(monkeypatch,sequence,phase,valid):
    monkeypatch.setattr(representative_permit_proof,'take',lambda f,k,*_:f['wire'].get(k,[]))
    rows=[(dict(observed_sdk_ms=150 if n<=4 else phase,sdk_ms=150),
           ControlRequest(3,'test/1',n,.15,0.,1.,0.)) for n in range(1,7)]
    f=dict(sim_ms=200,sdk_ms=200,world=dict(token='test',epoch=3),speed=0.,
           control_link=dict(callbacks=[[n,True if n<=5 else None] for n in range(1,7)],gate_timeout_ms=None),
           control=dict(accepted=True,sequence=sequence,reason='accepted',brake=1.,throttle=0.),
           wire={'/sim/control_cmd':rows,'/trouble/diagnose':[({},Item(data=0))]},
           navigation=dict(requested=None))
    audit=fault.Audit()
    if not valid:
        with pytest.raises(ValueError,match='截断'):
            audit.step(f,{})
        return
    audit.step(f,{})
    assert audit.anchor['sequence']==5 and audit.dropped=={6}
    f['wire']['/sim/control_cmd']=[]
    f['control_link']['callbacks']=[]
    f['control']['sequence']=5
    f['sdk_ms']=f['sim_ms']=250
    audit.step(f,{})
