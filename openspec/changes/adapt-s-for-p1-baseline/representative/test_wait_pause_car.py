"""合成已关段凭证及帧。没有 ROS、文件落盘、数据库或实车依赖。"""
from pathlib import Path
from unittest.mock import patch

import pytest

import wait_pause_car as c
import wait_retry_4265 as retry


def fixture(rejected=3):
    rows=[]
    obs=[]
    for i in range(7):
        t=i*50
        ok=i==0 or i>rejected
        age=dict(wall_only_expired=i==1,confirming_renewal=i in range(2,rejected+1),
                 wall_ms=2049. if i==1 else 13.,sim_ms=50.)
        ctl=dict(accepted=ok,source_ms=t-50 if ok else None,sequence=810+i if ok else 0,
                 reason='accepted' if ok else 'control_not_allowed',
                 throttle=0.,brake=1.,steer=0.,lease_age=age)
        stamp=1000000*(t+50)+(2_011_235_000 if i else 0)
        resources=dict(cpu_pct=104.25 if i in (2,3) else 97.) if i else {}
        rows.append(dict(sdk_ms=t,sim_ms=t,monotonic_ns=stamp,x=1.,y=2.,speed=0.,acceleration=0.,
                         resources=resources,control=ctl))
        obs.append(dict(ms=t,stamp=stamp,speed=0.,accepted=ok,age=dict(age),sequence=ctl['sequence'],
                        reason=ctl['reason'],brake=ctl['brake']))
    result=dict(frame_count=len(rows),review=dict(control_gate=dict(accepted=7-rejected,control_not_allowed=rejected)),
                metrics=dict(cpu_pct=dict(value=104.25,ms=100,samples=6)))
    return rows,result,dict(receipt=dict(frozen=dict(ms=0)),controls=obs)


@pytest.mark.parametrize('rejected',[3,4])
def test_braking_does_not_prescribe_count(rejected):
    answer=c.movement(*fixture(rejected))
    assert not answer['concerns']
    assert answer['pause']['first_accepted']['ms']==50*(rejected+1)
    assert len(answer['pause']['rejected'])==rejected
    assert answer['cpu']==dict(value=104.25,ms=100,samples=6,relative_to_hold_ms=100,relative_to_end_ms=-200)


@pytest.mark.parametrize('k,v',[('throttle',.1),('brake',0.),('brake',True),('sequence',1),
                                ('source_ms',0),('steer',-.1),('accepted',0),('reason','timeout')])
def test_reject_must_brake(k,v):
    rows,result,claim=fixture()
    rows[2]['control'][k]=v
    with pytest.raises(ValueError):
        c.movement(rows,result,claim)


@pytest.mark.parametrize('k,v',[('confirming_renewal',True),('wall_only_expired',True),
                                ('wall_ms',501),('sim_ms',-.002),('confirming_renewal',0)])
def test_accepted_requires_lease(k,v):
    rows,result,claim=fixture()
    rows[5]['control']['lease_age'][k]=v
    with pytest.raises(ValueError):
        c.movement(rows,result,claim)


@pytest.mark.parametrize('k,v',[('ms',150),('samples',7),('value',99.)])
def test_cpu_peak_first_occurrence(k,v):
    rows,result,claim=fixture()
    result['metrics']['cpu_pct'][k]=v
    with pytest.raises(ValueError,match='CPU'):
        c.movement(rows,result,claim)


def test_cpu_gap():
    rows,result,claim=fixture()
    rows[1]['resources']={}
    with pytest.raises(ValueError,match='CPU'):
        c.movement(rows,result,claim)


def test_clock_and_gate_counts_must_match():
    rows,result,claim=fixture()
    claim['controls'][2]['stamp']+=1
    with pytest.raises(ValueError,match='暂停控制'):
        c.movement(rows,result,claim)
    rows,result,claim=fixture()
    result['review']['control_gate']['accepted']+=1
    with pytest.raises(ValueError,match='全段控制'):
        c.movement(rows,result,claim)


def test_untriggered_not_recovery():
    rows,result,_=fixture()
    answer=c.movement(rows,result,dict(receipt=dict(status='unreached')))
    assert answer['pause'] is None and answer['concerns']


def test_moving_and_one_step_brake_not_ignored():
    rows,result,claim=fixture()
    rows[1]['speed']=claim['controls'][1]['speed']=.051
    answer=c.movement(rows,result,claim)
    assert answer['concerns'] and answer['moving_denied_ms']==[50]
    assert answer['braked'][0]['ms']==100 and answer['pause']['first_motion_ms']==50


def tail_data():
    tail=dict(after_calls=1,wall_bounds_ns=[901,920])
    facts=dict(window=dict(wall_bounds_ns=[890,950],after_end_waits=1,unread_before_end=0),
               after_frame=dict(proof=c.digest(tail),calls=1))
    return dict(after_frame=tail),facts


def test_s_full_monitors_not_dispatch_clock():
    waiting,facts=tail_data()
    with patch('representative_wait_window.verify_after',return_value=[890,950]) as verify:
        result=c.after_frame('root',4266,'token',waiting,facts)
        verify.assert_called_once_with('root',4266,'token',waiting)
        assert result['applicable'] and result['wall_bounds_ns']!=result['dispatch_wall_bounds_ns']
    with patch('representative_wait_window.verify_after',return_value=[901,920]):
        with pytest.raises(ValueError,match='双路末帧'):
            c.after_frame('root',4266,'token',waiting,facts)


def test_no_s_tail_must_have_zero_independent_waits():
    waiting,facts=tail_data()
    facts['after_frame']=None
    with patch('representative_wait_window.verify_after') as verify:
        with pytest.raises(ValueError):
            c.after_frame(None,4266,'token',{},facts)
        facts['window']['after_end_waits']=0
        assert c.after_frame(None,4266,'token',{},facts)['status']=='不适用'
        with pytest.raises(ValueError):
            c.after_frame(None,4266,'token',waiting,facts)
        facts['window']['unread_before_end']=1
        with pytest.raises(ValueError):
            c.after_frame(None,4266,'token',{},facts)
        verify.assert_not_called()


def test_prior_dispatch_hash_mismatch():
    waiting,facts=tail_data()
    waiting['after_frame']['wall_bounds_ns'][0]+=1
    with pytest.raises(ValueError,match='摘要'):
        c.after_frame(None,4266,'token',waiting,facts)


def selection(offset):
    root=Path(f's-q11-new{offset}')
    slot,queue=retry.pending_after(offset)
    ticket=dict(stage_index=2,out=root.name,next=slot,full_plan_next=slot,queue=queue,pause_after=1,
                pending_originals=retry.PENDING,available_originals=retry.PENDING,preview_only=False,
                selected_executed=206,waiting_for_integration=81,new_rechecks=[],reopen=list(range(8)),
                source=retry.SOURCE if offset==0 else f's-q11-new{offset-1}',
                transition=None if offset else retry.MIGRATION,used_ns=retry.CLOSED_NS+offset)
    if not offset:
        ticket['wait_retry']=4266
    jobs=[(dict(slot=n,kind=k,rep=i,result=dict(platform='通过')),
           dict(source=f's-q11-new{j}',token=str(n),slot=n)) for j,(n,k,i) in enumerate(retry.VALIDATION[:offset+1])]
    part=dict(source=root.name,cars=[dict(slot=slot,token=str(slot),platform='通过')],
              validation=dict(limit=1,origin='指定归档次数',offset=offset,archived=[slot]),
              independent_reviews=dict(verified=1))
    return root,jobs,part,ticket


@pytest.mark.parametrize('offset',[0,1,2])
def test_one_stamp_per_source(offset):
    root,jobs,part,ticket=selection(offset)
    car,e,r=c.current_job(root,jobs,part,ticket)
    assert e['slot']==ticket['next']==car['slot']==r['slot']
    if offset:
        assert ticket['next']!=ticket['queue'][0]
        jobs[0][1]['source']=root.name
    else:
        part['cars'].append(car)
    with pytest.raises(ValueError):
        c.current_job(root,jobs,part,ticket)


def test_prior_halt_and_pending_not_counted():
    root,jobs,part,ticket=selection(1)
    with pytest.raises(ValueError):
        c.current_job(root,jobs[:-1],part,ticket)
    jobs[0][0]['result']['platform']='证据不足'
    with pytest.raises(ValueError):
        c.current_job(root,jobs,part,ticket)


def test_wall_clock_mismatch_and_repeated_old_command():
    rows,result,claim=fixture()
    rows[1]['control']['lease_age']['wall_ms']=claim['controls'][1]['age']['wall_ms']=499.
    with pytest.raises(ValueError,match='时龄'):
        c.movement(rows,result,claim)
    rows,result,claim=fixture()
    rows[4]['control']['sequence']=claim['controls'][4]['sequence']=810
    assert c.movement(rows,result,claim)['concerns']


def metrics_fixture():
    from campaign_gate import METRICS
    from representative_verdict import applicability
    rules=dict(version='frozen',metrics={})
    measured={}
    for k,(dim,unit,direction) in METRICS.items():
        rules['metrics'][k]=dict(dimension=dim,unit=unit,direction=direction,limit=100 if k=='cpu_pct' else 0)
        measured[k]=dict(dimension=dim,unit=unit,value=0,ms=100,samples=3)
    measured['unauthorized']['value']=None
    measured['cpu_pct'].update(value=105.,ms=50,samples=2)
    review=dict(count=3,has_obstacles=True,arrived=False,pending_metrics=['unauthorized'],
                sweep=dict(frames=3,intervals=2,contacts={},minimum={},unresolved=[]),
                unresolved_sweep=[],issues=[])
    skip=applicability(dict(category='S08',clause='Q26.8'),review)
    verdicts={k:'通过' for k in measured if k not in skip}
    verdicts.update(cpu_pct='失败',unauthorized='证据不足')
    return (dict(condition=retry.CID,rule_version='frozen',frame_count=3,last_ms=100,actual_failures={},
                 review=review,metrics=measured,verdicts=verdicts,not_applicable=skip,
                 algorithm='失败',obligations=False,reason='cpu_pct 未达标',ms=50,triggered=True),rules)


def test_geometry_clear_does_not_replace_missing_authorization():
    result,rules=metrics_fixture()
    report=c.metrics(4266,result,rules)
    assert report['safety_open']==['unauthorized'] and report['performance']['cpu_pct']['verdict']=='失败'
    assert report['safety']['metrics']['wrong_restart']=='不适用'
    assert report['failed']['cpu_pct']==(105.,4266,50)


@pytest.mark.parametrize('change',['algorithm','cpu','authorization','sweep','hidden_collision','version'])
def test_metrics_cannot_discard_evidence(change):
    result,rules=metrics_fixture()
    if change=='algorithm':
        result['algorithm']='通过'
    if change=='cpu':
        result['verdicts']['cpu_pct']='通过'
    if change=='authorization':
        result['not_applicable']['unauthorized']='跳过'
    if change=='sweep':
        result['review']['sweep']['intervals']=1
    if change=='hidden_collision':
        result['metrics']['collision']['value']=1
    if change=='version':
        result['rule_version']='other'
    with pytest.raises(ValueError):
        c.metrics(4266,result,rules)
