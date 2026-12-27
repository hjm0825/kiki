"""S07 左侧占用、实际横穿、交付换号及决策时序的独立反例。"""
import math
import pytest

import side_review as s

SHAPE=dict(front=2.,rear=1.,left=.75,right=.65)


def frame(x=190.,y=374.,yaw=0.,speed=0.,angle=0.):
    obj=dict(x=190.,y=y,yaw=angle,speed=speed,source='S',kind='pedestrian',id=s.PERSON,
             script_id=25,length=.5,width=.5,height=1.7,created_ms=100,source_ms=100)
    return dict(x=x,y=370.,yaw=yaw,speed=.4,objects=[obj])


@pytest.mark.parametrize('x,active,along',[(174.999,False,False),(175.,True,False),(187.749,True,False),
    (187.75,True,True),(190.,True,True),(191.25,True,True),(191.2501,True,False),(205.,False,False)])
def test_left_area_vs_target(x,active,along):
    q=s.measure(frame(x),SHAPE)
    assert q['active']==active and q['alongside']==along and q['occupied']==(active and along)


@pytest.mark.parametrize('y,d,occ',[(374.,3.,True),(374.000001,3.000001,False),(373.95,2.95,True),
    (371.,0.,True),(370.9,0.,False),(370.,0.,False),(369.,.1,False),(365.,4.1,False)])
def test_crossing_can_be_contact_without_occupation(y,d,occ):
    q=s.measure(frame(y=y),SHAPE)
    assert q['measured_m']==pytest.approx(d) and q['occupied']==occ


def test_rotation_and_left_side():
    q=s.measure(frame(angle=math.pi/4),SHAPE)
    assert q['measured_m']==pytest.approx(3.25-math.sqrt(2)*.25) and q['occupied']
    other=s.measure(frame(yaw=math.pi),SHAPE)
    assert other['measured_m']==pytest.approx(3.1) and not other['occupied']


def test_no_ack_or_missing_is_still_distinct():
    q=s.measure(frame(),SHAPE)
    page=dict(q,kind='obs_check',source='S真值复算',rule_limit_mps=.5,release_delay_ms=0,
              algorithm_ack=None,contact=False,occupied_since_ms=100,occupied_ms=50)
    assert s.observe(150,page,q,100,[])==100
    for k,v in [('algorithm_ack',True),('measured_m',2.99),('occupied',False),('occupied_ms',0),('contact',True)]:
        with pytest.raises(ValueError):
            s.observe(150,dict(page,**{k:v}),q,100,[])
    empty=s.measure(dict(frame(),objects=[]),SHAPE)
    assert s.observe(200,dict(page,**empty,occupied_since_ms=None,occupied_ms=0),empty,100,[]) is None


def test_trajectory_continuity():
    o=frame(y=373.95,speed=1.)['objects'][0]
    s.actor(3676,SHAPE,o,100,100)
    moved=dict(o,y=373.9,source_ms=150)
    s.actor(3676,SHAPE,moved,100,150)
    s.actor(3676,SHAPE,dict(o,y=365.,speed=0,source_ms=9100),100,9100)
    for k,v in [('source_ms',100),('created_ms',150),('y',373.95),('speed',0.)]:
        with pytest.raises(ValueError):
            s.actor(3676,SHAPE,dict(moved,**{k:v}),100,150)
    s.actor(3661,SHAPE,dict(o,speed=0),100,100)
    with pytest.raises(ValueError):
        s.actor(3661,SHAPE,moved,100,150)


def sample(alias):
    obj=dict(id=s.PERSON,x=190.,speed=0.)
    return dict(sample_ms=50,delivered_ms=50,capture=dict(ms=50,ids=[s.PERSON]),original_objects=[obj],
                objects=[dict(obj,id=s.ALIAS if alias else s.PERSON)])


@pytest.mark.parametrize('group,seen,alias',[(3661,False,False),(3661,True,True),(3676,False,False),(3676,True,False)])
def test_true_id_and_delivered_id(group,seen,alias):
    key=s.ALIAS if alias else s.PERSON
    assert s.identity(group,50,sample(alias),seen,[key])==[str(key)]
    with pytest.raises(ValueError):
        s.identity(group,50,sample(not alias),seen,[key])
    with pytest.raises(ValueError):
        s.identity(group,50,sample(alias),seen,[])


def test_no_id_when_invisible_and_no_changes_other_than_id():
    obs=sample(True)
    obs['objects'][0]['speed']=.1
    with pytest.raises(ValueError):
        s.identity(3661,50,obs,True,[s.ALIAS])
    empty=dict(obs,capture=dict(ms=50,ids=[]),original_objects=[],objects=[])
    assert s.identity(3661,50,empty,True,[])==[]
    with pytest.raises(ValueError):
        s.identity(3661,50,dict(empty,sample_ms=0),True,[])


def test_id_change_does_not_relabel_old_samples_or_assume_forwarding():
    a,b=str(s.PERSON),str(s.ALIAS)
    sources={100:[a],150:[b],200:[b],250:[]}
    forward={b:dict(at=150,observed_ms=200)}
    match=dict(status='已核对',ids=[b],sample_ms=150.,frame_ms=250)
    ld=dict(first_forward=forward,first_matched_ld={b:match})
    marks=s.audit_decision(sources,forward,ld)
    assert str(marks['ld.source.'+b])=='150' and [0,1,2,3][marks['ld.source.'+b]//50]==3
    assert marks=={'forward.'+b:200,'forward.source.'+b:150,'ld.'+b:250,'ld.source.'+b:150}
    with pytest.raises(ValueError):
        s.audit_decision(sources,{},ld)
    for k,v in [('ids',[a]),('sample_ms',100),('frame_ms',100),('status','无源时刻')]:
        with pytest.raises(ValueError):
            s.audit_decision(sources,forward,dict(ld,first_matched_ld={b:dict(match,**{k:v})}))


def test_separate_occupation_spans():
    assert s.intervals([dict(ms=t,occupied=(t!=100)) for t in range(0,200,50)],'occupied')==[
        dict(first=0,last=50,samples=2),dict(first=150,last=150,samples=1)]


def test_sweep_without_end_contact_and_differing_latch():
    rows=[dict(ms=t,measured_m=.01,collision=t>=100,side_contact=t==100) for t in (0,50,100)]
    hit=dict(ms=50,interval_start=0,fraction=.34)
    sweep=dict(frames=3,intervals=2,contacts={'object_'+str(s.PERSON):hit},unresolved=[])
    assert s.contact_timeline(rows,sweep)==dict(world=100,latched=100,endpoint=None,sweep=hit,unresolved=[])
    rows[2]['measured_m']=0.
    with pytest.raises(ValueError):
        s.contact_timeline(rows,dict(sweep,contacts={}))
    with pytest.raises(ValueError):
        s.contact_timeline(rows,dict(sweep,intervals=3))
