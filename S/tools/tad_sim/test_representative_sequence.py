"""停因、恢复和越线事件依据 SDK 本步已发生的事实判定。"""
import json
import sys
from types import SimpleNamespace

import pytest

from adapter.editable_world import object_id
from representative_business_findings import Findings,paired_wait,person_wait
from representative_permit_proof import Visits


@pytest.mark.parametrize('clause',('Q27.4','Q27.5','Q27.6','Q27.8','Q27.9','Q27.10'))
def test_stream_channels_and_tracker_identity(monkeypatch,clause):
    from representative_business_trace import Audit
    from representative_old_plan import STATUS,tracker_states
    from evidence_blocks import split
    monkeypatch.setitem(sys.modules,'first_wire',SimpleNamespace(VIS='/vis',LD='/ld',OBJECTS='/obj'))
    monkeypatch.setitem(sys.modules,'pilot_readback',SimpleNamespace(decode=lambda rec:rec['msg']))
    audit=SimpleNamespace(row=dict(category='S09',clause=clause),runtime=SimpleNamespace(switch=None),
                          ctrl=SimpleNamespace(topics=()),visit=Visits)
    channels=Audit.channels(audit)
    assert ('wire:/trajectory_infos' in channels)==(clause not in ('Q27.4','Q27.5'))
    assert ('wire:/ui/pause' in channels)==(clause in ('Q27.8','Q27.9','Q27.10'))
    if clause not in ('Q27.4','Q27.5','Q27.9'):
        assert 'wire:'+STATUS not in channels
        return

    def record(seq,task='run/1',epoch=3):
        data=dict(task_id=task,scene_epoch=epoch,sequence=seq,sim_time=10.+seq*.05,
                  trajectory_stamp=10.+seq*.05-.05,received_trajectory_stamp=10.+seq*.05,
                  reason='tracking',target_speed=.5)
        return dict(clock_origin_ms=10000,source='S.rx',observed_sdk_ms=500,sdk_ms=seq*50,
                    msg=SimpleNamespace(data=json.dumps(data)))

    # 错任务、错代次与本次共用序号。晚到状态须按源序号匹配，不能用到达顺序替代。
    f=dict(sim_ms=500,sdk_ms=500,navigation=dict(task='run/1'),world=dict(epoch=3))
    records=[record(9,'run'),record(9,epoch=2),record(9),record(8)]
    f['wire']={k[5:]:v for k,*_,v in split(dict(f,wire={STATUS:records}))
               if k.startswith('wire:') and k in channels}
    states={}
    tracker_states(f,states)
    assert set(states)=={8,9} and states[9]['stamp']==450 and states[9]['consumed']==400
    assert states[8]['seen']==500 and states[8]['stamp']==400
    with pytest.raises(ValueError,match='序号重复'):
        tracker_states(f,states)
    with pytest.raises(ValueError,match='来源或接收时钟'):
        tracker_states(dict(f,wire={STATUS:[dict(record(10),observed_sdk_ms=400)]}),{})


@pytest.mark.parametrize('when,expected',[(50,0),(100,None),(150,None),(None,None)])
def test_late_echo_cannot_clear_previous_uncertainty(when,expected):
    elements=dict(A=dict(kind='traffic',zone=23,entries={'entry':'stop'}),
                  stop=dict(kind='stop',area='A',points=[[10.,0.]]))
    visits=Visits(dict(id='unit'),elements)
    visit=dict(inside=True,visit=1,zone=23,entry='entry',entry_candidates=['entry'],stop='stop',entered_ms=0)
    raw=dict(point=dict(x=23))
    send=dict(target='A',seq=1,sent_ms=0,visit=visit,replay_seq=None,raw=raw,
              metadata=dict(request='unit',vehicle='Ego_001',visit=1))
    for t in (0,50,100,150):
        packet=dict(visits=dict(A=visit),sends=[send] if t==0 else [],
                    replies=[dict(observed_ms=t,seq=1,raw=raw)] if t==when else [])
        visits.observe(t,9 if t<100 else 11,packet)
    proof,marks,issues,metric=visits.facts()
    assert marks['cross.A.1']==100
    assert (metric['value'] if metric else None)==expected
    assert bool(issues)==(expected is None)
    assert proof['visits']['A.1']['echo_before']==([1] if when==50 else [])


def test_an_old_or_foreign_stop_does_not_prove_target_at_release():
    key=object_id(dict(id=23,kind='pedestrian'))
    actors=[dict(id=key,x=189.,y=420.,kind='pedestrian')]
    frame=dict(sim_ms=1000,speed=0.,x=185.,objects=actors)
    ids=[str(key)]
    valid=dict(valid=True,object=ids[0],stop=True,sdk_ms=950)
    assert person_wait(frame,ids,valid)['verified']
    for other in (None,dict(valid,object='other'),dict(valid,valid=False),dict(valid,sdk_ms=450),
                  dict(valid,stop=False),dict(valid,sdk_ms=1050)):
        assert not person_wait(frame,ids,other)['verified']
    assert not person_wait(dict(frame,speed=.051),ids,valid)['verified']
    assert not person_wait(frame,[],valid)['verified']
    actors[0]['y']=415.
    assert not person_wait(frame,ids,valid)['verified']


def test_wait_messages_have_to_overlie_a_stop():
    stops=[dict(confirmed=5000,resume=6000),dict(confirmed=8000)]
    def check(*times):
        return paired_wait(stops,[dict(stamp_ms=t,frame_ms=10000) for t in times],9000)
    assert not check(100,4950,6000,9000,9500)
    assert [(v['first'],v['last']) for v in check(4950,5000,5950,6000,8000,9000)]==[(5000,5950),(8000,8000)]


@pytest.mark.parametrize('resume,wrong',[(100,False),(150,True),(5100,True),(5150,False)])
def test_already_moved_when_first_recovery_input_is_released(resume,wrong):
    trial=Findings.__new__(Findings)
    trial.row=dict(params=dict(duration_s=5))
    trial.clause='Q27.5'
    trial.lost=list(range(100,5100,50))
    trial.data,trial.measurements,trial.controls,trial.notes={},{},[],[]
    trial.marks=dict(input_restored=5100)
    trial.stops=[dict(low=0,confirmed=50,resume=resume)]
    trial.restarts={resume:dict(frame=dict(sequence=41,accepted=False))}
    trial.stream_states={}
    assert trial.recovery([],5150)
    assert ('wrong_restart' in trial.measurements)==wrong


@pytest.mark.parametrize('stamp,used,seq,wrong',[(5050,5000,9,True),(5100,5050,9,True),
                                                 (5100,5100,9,False),(5100,5050,8,False)])
def test_first_movement_binds_actual_trajectory_and_prior_grant(stamp,used,seq,wrong):
    trial=Findings(dict(category='S09',clause='Q27.5',params=dict(duration_s=5)),
                   SimpleNamespace(path=None))
    trial.lost=list(range(100,5100,50))
    trial.marks=dict(input_restored=5100)
    trial.stops=[dict(low=400,confirmed=1400,resume=5150)]
    trial.restarts={5150:dict(scene_epoch=7,frame=dict(task='run/1',sequence=9,accepted=True,brake=0.,control_time=stamp),
                              throttle=.2,prior_grant=dict(ms=5050))}
    trial.stream_states={(7,'run/1'):{seq:dict(stamp=stamp,consumed=used,reason='tracking')},
                         (7,'run/1-retry'):{9:dict(stamp=stamp,consumed=5050,reason='tracking')},
                         (6,'run/1'):{9:dict(stamp=stamp,consumed=5050,reason='tracking')}}
    assert trial.recovery([],5200)
    assert ('wrong_restart' in trial.measurements)==wrong
    assert trial.data['fault']['first_restart']['prior_grant']['ms']==5050
    assert (trial.data['fault']['first_restart']['tracker'] is None)==(seq!=9)


@pytest.mark.parametrize('clause',['Q27.4','Q27.5'])
def test_stream_reissued_context_does_not_reuse_previous_control(monkeypatch,clause):
    from representative_old_plan import STATUS
    monkeypatch.setitem(sys.modules,'pilot_readback',SimpleNamespace(decode=lambda rec:rec['msg']))
    trial=Findings(dict(category='S09',clause=clause,params=dict(duration_s=5)),SimpleNamespace(path=None))
    for t,task in [(0,'run/1'),(50,'run/1-retry')]:
        data=dict(task_id=task,scene_epoch=7,sequence=1,sim_time=10.+t*.001,
                  trajectory_stamp=10.+t*.001,received_trajectory_stamp=10.+t*.001,
                  reason='tracking',target_speed=.5)
        rec=dict(source='S.rx',observed_sdk_ms=t,clock_origin_ms=10000,msg=SimpleNamespace(data=json.dumps(data)))
        f=dict(world=dict(epoch=7),sim_ms=t,sdk_ms=t,wire={STATUS:[rec]},
               observation=dict(state='empty'),navigation=dict(task=task))
        trial.stream(f,{},dict(suppressed=[]),None)
    assert trial.stream_states[7,'run/1'][1]['consumed']==0
    assert trial.stream_states[7,'run/1-retry'][1]['consumed']==50


def test_speed_zero_before_gear_is_stale():
    trial=Findings.__new__(Findings)
    trial.clause='Q24.3'
    trial.data,trial.marks,trial.dock={},{},[]
    trial.low=None
    for t,source in [(500,450),(550,500),(600,550)]:
        trial.platform(dict(sim_ms=t,plan_valid=True,plan_ms=source,target_speed=0.,speed=.15),
                       dict(parallel=True,input_m=.1,expected_mps=0.,contact=False),dict(ms=t))
        assert ('target_stopped' in trial.marks)==(t==600)
