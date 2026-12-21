"""Check independent sources with deterministic observations, never publish them."""
from types import SimpleNamespace

import pytest

from adapter.decision_view import Outputs
from decision_status import Constraints, plan_sample


def monitor():
    values={'local_decision_node/constraint_builder.default_max_speed':4.,
            'local_decision_node/constraint_builder.slippery_speed_ratio':.5}
    elements=dict(dock=dict(kind='speed',name='月台',speed=1.,
                           points=[[-1,-1],[1,-1],[1,1],[-1,1]]))
    return Constraints(dict(step_ms=50,snapshot=dict(business=dict(elements=elements)),
                            binding=dict(planning=dict(identity=dict(frozen=True),values=values))))


def sample(t, *checks, area='A', visit=1, task='run/1', x=0., **patch):
    ld = dict(valid=True,sdk_ms=t+100,stop=True,object='42',reason='行人横穿',
              yields=[dict(object='43',safe_distance=1.)],maximum=0.,weather_ratio=.75,
              weather='slippery',weather_valid=True,weather_risk=True,road_valid=True,
              roads=[dict(name='main',value=3.)])
    ld.update(patch)
    return dict(sim_ms=t,sdk_ms=t+100,x=x,y=0.,plan_valid=True,plan_status='valid',plan_ms=t,
                navigation=dict(task=task,checks=[dict(kind=c,offset=3,duration_ms=3000) for c in checks]),
                world=dict(permits=dict(visits={area:dict(inside=True,stop='gate',visit=visit)})),
                outputs=dict(ld=ld,attempt_sdk_ms=100,tracker=dict(reason='tracking'),applied_task=task),
                objects=[dict(id=42,x=3.,y=4.)],control=dict(accepted=True))


def keyed(result, name='active'):
    return {r['key']:r for r in result[name]}


def test_independent_release():
    m = monitor()
    first = m.update(sample(0,'wait','timed_wait'))
    active = keyed(first)
    assert active['traffic']['point']=='gate' and active['timer']['until']==3000
    assert active['stop:42']['location']==[3.,4.] and 'yield:43' in active
    assert {k:v['value'] for k,v in active.items() if 'value' in v}=={
        'road:main':3.,'weather':2.,'zone:dock':1.}
    f = sample(50)
    f['world']['permits']['replies']=[dict(matched=True)]
    assert not m.update(f)['released']
    result=m.update(sample(100,'allow'))
    assert set(keyed(result,'released'))=={'traffic'}
    assert {'timer','stop:42','yield:43'}<=keyed(result).keys()
    assert keyed(result)['timer']['until']==3000
    for t in range(150,3050,50):
        result=m.update(sample(t,x=0 if t==150 else 2,weather_risk=False,weather_ratio=None))
        assert 'timer' in keyed(result)
        assert min(r['value'] for r in result['active'] if 'value' in r)==(1 if t==150 else 3)
    assert '解除未核实' in ''.join(result['gaps'])
    final=m.update(sample(3050,'control_plan',x=2,stop=False,yields=[],weather_risk=False,weather_ratio=None))
    assert set(keyed(final))=={'road:main'}
    assert {k:r['end'] for k,r in keyed(final,'released').items()}=={
        'traffic':100,'timer':3050,'stop:42':3050,'yield:43':3050,'weather':150,'zone:dock':200}
    assert 'end' not in active['traffic']


@pytest.mark.parametrize('change',[dict(visit=2),dict(area='B'),dict(task='run/2')])
def test_different_visit_cannot_release(change):
    m=monitor()
    m.update(sample(0,'wait'))
    result=m.update(sample(50,'allow',**change))
    assert 'traffic' not in keyed(result,'released')


def test_gaps_and_invalid_outputs_are_not_releases():
    m=monitor()
    m.update(sample(0,'wait'))
    expired=m.update(sample(50,sdk_ms=-400))
    assert not expired['released'] and 'stop:42' not in keyed(expired)
    invalid=m.update(sample(100,valid=False))
    assert '无效帧请求停车' in ''.join(invalid['gaps'])
    assert not m.update(sample(200,'allow',stop=False))['released']
    f=sample(250)
    f['outputs']['applied_task']='previous'
    f['navigation']['checks']=[dict(kind='wait',offset=1)]
    assert 'traffic' not in keyed(m.update(f))


def test_tracker_identity_and_plan_time():
    o=Outputs(1000)
    r=SimpleNamespace(epoch=4,task='abc',attempt_ms=300,sim_ms=400,stage_received=True,tracker={})
    cmd=SimpleNamespace(source_sequence=7,accepted=True)
    for epoch,task,seq in ((3,'abc',7),(4,'prior',7),(4,'abc',8)):
        r.tracker=dict(scene_epoch=epoch,task_id=task,sequence=seq,sim_time=1.35)
        o.tracker(r.tracker)
        out=o.sample(r,cmd,0)
        assert out['tracker'] is None and bool(out['recent_tracker'])==(seq==8)
    r.tracker.update(sequence=7)
    o.tracker(r.tracker)
    assert o.sample(r,cmd,0)['tracker']==r.tracker
    f=sample(300)
    f.update(trajectory=[[0,0],[10,0]],target_speed=.2,y=.534,yaw=0.)
    assert plan_sample(f)['lateral']==pytest.approx(.534)
    f['outputs']['attempt_sdk_ms']=401
    assert plan_sample(f)==dict(plan_ms=None,status='missing')
