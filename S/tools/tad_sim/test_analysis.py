"""Decision analysis uses committed evidence, never simulated command delivery."""
import pytest

from history import RunArchive, RecordedRun
from runtime_diagnostics import analysis_page, analysis_sample


def sample(t):
    return dict(sim_ms=t,sdk_ms=t+250,x=0.,y=.534,yaw=0.,speed=0.,acceleration=t/1000,
                plan_status='valid',plan_valid=True,plan_ms=t-100,target_speed=.2,
                trajectory=[[-1,0],[1,0]],tracker_reason='cross-track error exceeds 0.5 m',
                control=dict(source_ms=t-50,accepted=True,brake=1.))


def test_separate_trigger_motion_and_reports(tmp_path):
    writer = RunArchive(tmp_path,dict(step_ms=50,snapshot={},version={'id':'P1'}))
    writer.event(8000,1,'native_time_condition',{})
    writer.append(sample(4000))
    writer.append(sample(8000))
    writer.append(dict(sample(8100),traffic_changes=[dict(state='moving',id=1)]))
    writer.append(sample(8150))
    writer.finish({})
    run = RecordedRun(writer.path)
    rows = analysis_page(run,4000,8150)['rows']
    assert rows[0]['states'][:5] == [None]*5
    assert rows[0]['values']['lateral']==pytest.approx(.534)
    assert rows[0]['values']['target']==.2 and rows[0]['values']['speed']==0
    assert rows[0]['states'][6].startswith('cross-track') and not rows[0]['marks']
    assert rows[-4]['marks'][0]['at_ms']==8000
    assert rows[-3]['states']==[None]*7 and rows[-3]['gaps'] and not rows[-3]['values']
    assert rows[-2]['marks'][0]['elapsed_ms']==100
    assert rows[-2]['states'][1] is None and 'jerk' not in rows[-2]['values']
    assert rows[-1]['values']['jerk']==pytest.approx(1.)
    assert analysis_page(run,8150,8150)['rows']==rows[-1:]
    for start,end in [(-50,100),(100,50),(1,100),(0,20000)]:
        with pytest.raises(ValueError):
            analysis_page(run,start,end)


def test_stale_unmatched_and_task_boundaries():
    f = dict(sample(4000),navigation=dict(task='new'),outputs=dict(attempt_sdk_ms=4000,
             recent_tracker=dict(reason='tracking'),ld=dict(valid=True,sdk_ms=3700,maximum=3.,behavior=1)))
    row = analysis_sample(f,sample(3950),50)
    assert row['states'][4] is None and row['states'][6]=='应用'
    assert 'maximum' not in row['values'] and 'jerk' not in row['values']
    assert 'curvature' not in row['values']


def test_playback_events_follow_observations_not_world_truth(tmp_path):
    from runtime_diagnostics import replay_markers

    writer = RunArchive(tmp_path,dict(step_ms=50,snapshot={},version={'id':'P1'}))
    writer.event(8000,1,'native_time_condition',{})
    writer.append(dict(sample(4000),objects=[dict(id=1)],collision=False))
    writer.append(dict(sample(4050),objects=[dict(id=1)]))
    writer.append(dict(sample(86000),collision=True))
    writer.append(dict(sample(86050),collision=True))
    writer.append(dict(sample(120000),arrived=True))
    writer.finish({})
    marks = replay_markers(RecordedRun(writer.path))
    assert [(m['sim_ms'],m['name']) for m in marks[:3]]==[
        (3900,'该帧观测轨迹'),(3950,'该帧指令来源'),(4000,'横偏超限报告')]
    assert [m['sim_ms'] for m in marks if m['name']=='碰撞']==[86000]
    assert {'sim_ms':8000,'name':'脚本触发 #1'} in marks
    assert all('感知' not in m['name'] for m in marks)
