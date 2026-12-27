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


def test_stop_does_not_use_left_exception(waiting,plan):
    row=plan[81]
    waiting[0]=row
    data=waiting[-1]
    with pytest.raises(ValueError,match='禁借核验'):
        verdict(*waiting)
    proof=dict(free_bypass_disabled=True,waiting_observed=True,crossing=None,unresolved=[])
    data['strict_stop']=proof
    result=verdict(*waiting)
    assert result['algorithm']=='证据不足' and '独立禁借' in result['reason']
    assert result['metrics']['unauthorized']['value']==0
    proof.update(crossing=dict(ms=15200))
    failure=verdict(*waiting)
    assert failure['algorithm']=='失败' and failure['ms']==15200
    assert failure['metrics']['unauthorized']['value']==1
    waiting[0]=plan[0]
    with pytest.raises(ValueError,match='禁借核验'):
        verdict(*waiting)


def test_stop_requires_both_planning_inputs():
    edge=('static',1.5,3,1,0,0,3)
    other=('static',1.5,3,1,0,1,3)
    counts=dict(gp={edge:7},lp={edge:11},widths={(3,0,3):20},rules={(3,True,True):20})
    _road(counts,strict=True)
    with pytest.raises(ValueError):
        _road(counts)
    for changed in (dict(gp={other:1}),dict(lp={other:1}),dict(rules={}),dict(widths={})):
        with pytest.raises(ValueError):
            _road(dict(counts,**changed),strict=True)


def test_stop_sweeps_body_not_rear_axle():
    import formal_stop
    from adapter.editable_world import ego_box
    from first_trace import T100,yaml
    audit=formal_stop.StopAudit()
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    f=dict(sim_ms=50,plan_status='valid',trajectory=[[148,330],[149,331]],
           outputs={},control=dict(accepted=True),tracker_reason='tracking')
    pose=SimpleNamespace(x=155,y=330.9,yaw=0.)
    marks={}
    audit.sample(f,None,pose,shape,6.,ego_box(pose,shape),0.,marks)
    assert pose.y<331.5 and marks['forbidden_crossing']==50 and audit.crossing['observed_ms']==50
    assert audit.peak==dict(ms=50,m=1.)


def test_missing_or_rotated_stop_decisions(tmp_path):
    from formal_stop import lp_decisions
    assert lp_decisions(tmp_path)['missing']
    directory=tmp_path/'glog/drive/local_path_planner'
    directory.mkdir(parents=True)
    for i in (1,2):
        (directory/f'local_path_planner_2026122{i}').write_text(
            '[pathDeciderAndPlanning] is_bypass=0, is_narrow=0, obstype=0, last_speed=0.0')
    evidence=lp_decisions(tmp_path)
    assert not evidence['missing'] and len(evidence['files'])==2
    assert evidence['counts']=={'bypass=0,narrow=0,obstype=0':2}


def test_known_failure_survives_stop_observation_timeout(waiting,plan):
    waiting[0]=plan[81]
    waiting[-1]['strict_stop']=dict(crossing=None,unresolved=[],waiting_observed=True,
                                     free_bypass_disabled=True)
    waiting[2]['jerk'].update(value=60,ms=24700)
    result=verdict(*waiting)
    assert result['algorithm']=='失败' and result['ms']==24700
    assert result['verdicts']['jerk']=='失败' and result['reason']=='jerk 未达标'


def test_stop_rejects_stale_ld_and_mismatched_c1():
    from formal_stop import StopAudit
    audit=StopAudit()
    pose=SimpleNamespace(x=149.,y=330.,yaw=0.)
    marks={'forwarded':350}
    ld=dict(sdk_ms=300,seq=3,valid=True,stop=True,object='7',reason='stop')
    tracker=dict(sequence=3,reason='planner_stop')
    frame=dict(sim_ms=400,plan_status='missing',objects=[dict(id=7)],
               outputs=dict(ld=ld,tracker=tracker),control=dict(accepted=True,sequence=4))
    def sample():
        audit.sample(frame,None,pose,{},5.,[(145.,330.)],0.,marks)
    sample()
    assert audit.target is None and audit.accepted==0 and not audit.decisions
    ld.update(sdk_ms=350)
    tracker.update(sequence=4)
    sample()
    frame.update(sim_ms=450)
    sample()
    assert audit.target['sdk_ms']==350 and audit.accepted==2 and audit.decisions=={'stop':1}


def test_edge_preserves_independent_threshold_failure(waiting,plan):
    waiting[0]=plan[5]
    waiting[2]['completion'].update(value=0,ms=182300)
    assert verdict(*waiting)['algorithm']=='待判定'
    waiting[2]['planning.p95'].update(value=85,ms=24500)
    measured=verdict(*waiting)
    assert measured['algorithm']=='失败' and measured['ms']==24500 and '协调器实测' in measured['reason']
    assert 'completion' in measured['not_applicable']
    waiting[2]['clearance'].update(value=.08,ms=25350)
    danger=verdict(*waiting)
    assert danger['algorithm']=='失败' and danger['reason']=='clearance 未达标' and danger['ms']==25350


def test_stop_missing_log_retains_proven_crossing(waiting,plan):
    waiting[0]=plan[81]
    waiting[-1].update(logs=dict(missing='日志读取失败'),strict_stop=dict(crossing=dict(ms=15500),
                         unresolved=[],free_bypass_disabled=False,waiting_observed=False))
    result=verdict(*waiting)
    assert result['platform']=='证据不足' and result['halt']
    assert result['algorithm']=='失败' and result['ms']==15500
