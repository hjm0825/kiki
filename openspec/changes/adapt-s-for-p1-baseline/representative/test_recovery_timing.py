"""S09 离线边界反例，只构造内存帧。"""
import pytest

import recovery_review as a
from test_recovery_review import cache_fixture,row,stream_fixture


def test_source_time_windows_and_unknown_order():
    lease=dict(sim_ms=0,wall_ms=500,wall_only_expired=False,confirming_renewal=False)
    r=row(2050,source=1500,lease_age=lease)
    tracker=dict(stamp=1500,consumed=1000,reason='tracking')
    v=a.motion_source(r,tracker,900)
    assert v['control_age_ms']==v['trajectory_age_ms']==500
    assert v['execution_lease_window'] and '均晚于' in v['status']
    assert '同戳' in a.motion_source(r,tracker,1000)['status']
    assert '早于' in a.motion_source(r,tracker,1050)['status']
    assert '缺同任务' in a.motion_source(r,None,900)['status']
    for stamp in (999,1550):
        assert '超出' in a.motion_source(r,dict(tracker,consumed=stamp),900)['status']
    for stamp in (1499,2050):
        assert '超出' in a.motion_source(dict(r,source=stamp),dict(tracker,stamp=stamp),900)['status']
    for detail in (dict(sim_ms=501),dict(wall_ms=501),dict(wall_only_expired=True),dict(confirming_renewal=True)):
        assert not a.motion_source(dict(r,lease_age=dict(lease,**detail)),tracker,900)['execution_lease_window']


def test_release_boundary_does_not_erase_formal_wrong_restart():
    rows,p=stream_fixture()
    rows[-3].update(speed=.2,throttle=.5,brake=0.)
    st=dict(stamp=2000,consumed=1950,reason='tracking')
    p['first_restart']=dict(frame=dict(ms=2050),tracker=st)
    _,q=a.stream(3901,rows,[dict(low_ms=50,confirmed_ms=1050,resume_ms=2050)],p,{(1,'run/1',41):st})
    assert q['early_or_old']==[2050] and '早于' in q['motion_source']['status']
    st.update(consumed=2000)
    _,q=a.stream(3901,rows,[dict(low_ms=50,confirmed_ms=1050,resume_ms=2050)],p,{(1,'run/1',41):st})
    assert not q['early_or_old'] and '同戳' in q['motion_source']['status']


def test_later_timestamp_can_occur_on_rejected_candidate():
    rows,plans,states,p=cache_fixture()
    plans[1050][0].update(moving=False,estop=0,command=0)
    states[1,'run/1',24].update(consumed=1150,reason='no_task_lease')
    rows[-2].update(speed=0.,throttle=0.,brake=1.)
    p['held']=[]
    m,proof=a.cache(rows,plans,states,p)
    assert m['plan.fresh']==1200 and 'plan.held' not in m and 'motion_source' not in proof
    assert proof['later_candidate']['reason']=='no_task_lease'
    data=dict(source='example',pending=[],runs=[dict(marks=m,evidence=proof,platform='通过',algorithm='待核',
                                                     first=4003,slot=4003,triggered=True)])
    text=a.render(data)
    assert '状态含较新轨迹戳 1200' in text and 'no_task_lease' in text and '采用较新时戳' not in text


def test_wrong_decision_and_restart_are_checked_in_both_directions():
    good=dict(ms=1200,value=1)
    m={'plan.old_motion':1200,'plan.old_drive':1200}
    assert a.metric_check(4003,m,{},dict(wrong_restart=good,wrong_decision=good))==[1200]
    with pytest.raises(ValueError):
        a.metric_check(4003,{'plan.unconfirmed_drive':1200},{},dict(wrong_decision=good))
    with pytest.raises(ValueError):
        a.metric_check(4003,m,{},dict(wrong_restart=dict(good,value=True),wrong_decision=good))
    rows,plans,states,p=cache_fixture()
    with pytest.raises(ValueError):
        a.cache(rows,plans,states,dict(p,ordered_callbacks=1))


def test_untriggered_and_invalid_receipt():
    rows=[row(0,x=189.,button=0,callbacks=[[1,False,0,0.,1.,0]],gate=None)]
    info=dict(channel='/sim/control_cmd',gate_ms=500,cut_samples=0,timeout_samples=0,lp={})
    marks,p=a.interrupted(rows,info)
    assert marks=={} and p['last_command_ms'] is None
    assert p['timeout_samples']==p['dropped']==0
    with pytest.raises(ValueError,match='失联通道'):
        a.interrupted(rows,dict(cut_samples=0,lp={}))
    rows[0]['callbacks'][0][1]=0
    with pytest.raises(ValueError,match='控制接收结果不是逻辑值'):
        a.interrupted(rows,info)
    assert a.emergency(rows,dict(lp={}))[0]=={}
    with pytest.raises(ValueError):
        a.emergency(rows,dict(lp={},attempt={'sent_ms':None}))
