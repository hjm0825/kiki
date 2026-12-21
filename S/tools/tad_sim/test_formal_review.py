"""离线校验正式静障复核，测试数据不进入准入目录。"""
import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from adapter.editable_world import object_id
from campaign_metrics import metrics
from formal_review import _actions, _frame, _road, review, verdict
from formal_scene import inputs


DOCS = Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline/evidence'


@pytest.fixture(scope='module')
def plan():
    return json.loads(gzip.decompress((DOCS/'conditions/plan.json.gz').read_bytes()))['conditions']


@pytest.fixture()
def waiting(plan):
    t = 182300
    result = dict(outcome=dict(status='timeout'),last_ms=t,executed=True,reason='正式观察时限')
    marks = dict(last=t,dispatch=2300,started=2600,visible=19100,forwarded=19100,planner_stop=24050,
                 stopped=25350)
    data = dict(arrived=False,frames=marks,boundary=[],final_low_since=24350,count=3647,
                extrema=dict(road_margin_lower_m=dict(value=.79)),independent_authorization='未通过')
    rules = json.loads((DOCS/'formal/rules.json').read_bytes())
    values = metrics([])
    values['accel']['value'] = 3.0000000000000004
    return [plan[0],result,values,rules,data]


def test_observed_failure_not_platform_approval_of_authority(waiting):
    result = verdict(*waiting)
    assert result['platform']=='通过' and result['algorithm']=='失败'
    assert 'halt' not in result and '未完成规定通行' in result['reason']
    assert result['review']['independent_authorization']=='未通过'
    assert result['metrics']['accel']['value']>3 and result['verdicts']['accel']=='通过'
    assert result['metrics']['boundary']['value']==0 and result['triggered']
    assert 'response' in result['review']['pending_metrics']
    assert 'arrival_error' in result['not_applicable']


@pytest.mark.parametrize('key',['forwarded','planner_stop','final_low_since','edge'])
def test_observation_timeout_alone_does_not_fail(waiting,plan,key):
    if key=='edge':
        waiting[0] = plan[5]
    elif key=='final_low_since':
        waiting[-1][key] = 182000
    else:
        del waiting[-1]['frames'][key]
    result = verdict(*waiting)
    assert result['algorithm']=='待判定' and not result['task_failed']


def test_arrival_does_not_replace_evidence(waiting,plan):
    waiting[0] = plan[3]
    waiting[1]['outcome']['status'] = 'arrived'
    data = waiting[-1]
    data.update(arrived=True,goal_error_m=.012)
    result = verdict(*waiting)
    assert result['verdicts']['arrival_error']=='通过'
    assert result['algorithm']=='证据不足'
    waiting[2]['accel']['value'] = 3.0000001
    assert verdict(*waiting)['verdicts']['accel']=='失败'
    data['frames']['cross_left'] = 22300
    assert verdict(*waiting)['task_failed']


def test_sweep_uncertainty_and_real_crossing(waiting):
    data = waiting[-1]
    data['extrema']['road_margin_lower_m']['value'] = -.001
    assert verdict(*waiting)['verdicts']['boundary']=='证据不足'
    data['boundary'] = [30000]
    actual = verdict(*waiting)
    assert actual['algorithm']=='失败' and actual['reason']=='boundary' and actual['ms']==30000


def test_not_a_formal_run_halts(waiting):
    run = SimpleNamespace(manifest=dict(mode='pilot',campaign={}))
    result = review(run,*waiting[:4])
    assert result['platform']=='证据不足' and result['halt'] and result['algorithm']=='证据不足'


def test_road_flags_are_separate():
    route = ('static',1.5,3.,1,0,1,3)
    counts = dict(gp={route},lp={route},widths={(3.,0.,3.)},rules={(3.,True,True)})
    _road(counts)
    for key in counts:
        with pytest.raises(ValueError):
            _road(dict(counts,**{key:set()}))
    with pytest.raises(ValueError):
        _road(dict(counts,rules={(3.,True,False)}))


def test_barrier_receipts(plan):
    entries = inputs(plan[90])['barriers']
    actions = [dict(event=e['event'],command=e['command'],scene_epoch=4,origin='scene',
                    error='',trigger_ms=0,dispatch_ms=0,effective_ms=0) for e in entries]
    _actions(actions,entries,4)
    for patch in [dict(effective_ms=50),dict(error='未执行'),dict(origin='manual'),dict(scene_epoch=5)]:
        with pytest.raises(ValueError):
            _actions([dict(actions[0],**patch),actions[1]],entries,4)


def test_road_actor_drift_and_control_refusal(plan):
    b = inputs(plan[0])['barriers'][0]['command']
    ident = object_id(b)
    setup = dict(initial=dict(rain_mmh=0),effects={})
    f = dict(world=dict(ms=50,token='abc',epoch=4),sim_ms=50,sdk_ms=50,manual_requests=[],fixed_inputs=[],
             tuning=dict(events=[]),weather=dict(setting=setup['initial'],effects={},override=None,
             native=dict(quality='valid',values=setup['initial'])),speed=1,control=dict(accepted=True),
             outputs=dict(applied_task='abc/1'),objects=[dict(b,id=ident,source='S',kind='static',speed=0)])
    _frame(f,50,'abc',4,setup,{ident:b})
    for patch in [dict(objects=[]),dict(control=dict(accepted=False)),dict(manual_requests=['调参']),
                  dict(objects=[dict(f['objects'][0],width=2.3)]),dict(sdk_ms=100)]:
        with pytest.raises(ValueError):
            _frame(dict(f,**patch),50,'abc',4,setup,{ident:b})
