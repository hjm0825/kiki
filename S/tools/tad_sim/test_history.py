import subprocess
import sys
from pathlib import Path

import pytest

from history import RunArchive, calibration, compare_runs, list_runs, read_run


def frame(t, *, x=None, speed=1., target=1., state='valid', stamp=None):
    return dict(sim_ms=t, x=t/1000 if x is None else x, y=2., yaw=0., speed=speed,
                target_speed=target, plan_speed=speed, plan_ms=t if stamp is None else stamp,
                trajectory=[[0, 0], [1, 0]], plan_status=state, plan_valid=state == 'valid',
                arrived=False, collision=False)


def manifest(version='old', baseline=None, **kwargs):
    return dict(step_ms=100, baseline_id=baseline, version=dict(id=version, name=version),
                snapshot=dict(start_pose=[0,0,0], goal_pose=[4,0,0]), **kwargs)


def record(root, event_ms, stop_x, *, version='old', baseline=None, step=100):
    m = manifest(version, baseline)
    m['step_ms'] = step
    archive = RunArchive(root, m)
    archive.event(5000, 1, 'start', {'speed': 1.})
    for t in range(0, 11501, step):
        stopped = t > event_ms + 100
        archive.append(frame(t, speed=0. if stopped else 1., target=0. if t>=event_ms else 1.,
                             x=stop_x if stopped else t/1000))
    archive.finish(dict(arrived=True, collision=False))
    return read_run(root, archive.run_id)


def test_durable_interrupted_live_and_event_order(tmp_path):
    a = RunArchive(tmp_path, manifest())
    a.event(0, 1, 'start', {'speed': 1})
    a.event(0, 1, 'speed', {'speed': 2})
    a.append(frame(0))
    with pytest.raises(ValueError):
        a.append(frame(0))
    r = read_run(tmp_path, a.run_id)
    assert r.status == 'recording'
    assert [e['action'] for e in r.events] == ['start','speed']
    a.interrupt('renderer closed')
    r = read_run(tmp_path, a.run_id)
    assert r.status == 'interrupted' and not r.manifest['events_complete']
    assert r.at(0)['sample_ms'] == 0
    assert r.summary()['deceleration']['status'] == 'insufficient'
    code = """
from history import RunArchive
import os,sys
a=RunArchive(sys.argv[1], {'version':'v','step_ms':50,'snapshot':{}})
a.append({'sim_ms':0,'x':0,'y':0,'speed':0,'yaw':0})
os._exit(1)
"""
    process = subprocess.run([sys.executable, '-c', code, str(tmp_path)],
                             cwd=Path(__file__).resolve().parent)
    assert process.returncode == 1
    listings = list_runs(tmp_path)
    assert all(r['status'] == 'interrupted' and r['frame_count']==1 for r in listings)


def test_time_axis_missing_and_end(tmp_path):
    a = RunArchive(tmp_path, manifest(plan_valid_ms=100))
    for t in [0, 100, 400, 500]:
        a.append(frame(t, stamp=0))
    a.finish({})
    r = read_run(tmp_path, a.run_id)
    assert r.at(-1)['status'] == 'before_start'
    assert r.at(50)['sample_ms'] == 0
    assert r.at(99)['frame']['trajectory'] == [[0,0],[1,0]]
    assert r.at(101)['frame']['trajectory'] == []
    assert r.at(200)['status'] == 'missing'
    assert r.at(401)['frame']['plan_status'] == 'missing'
    assert len(r.at(401)['actual_path']) == 3
    assert r.at(501)['status'] == 'ended'


def test_shared_cursor_retains_each_runs_own_sample_time(tmp_path):
    baseline = RunArchive(tmp_path, manifest())
    candidate = RunArchive(tmp_path, {**manifest('candidate', baseline.run_id), 'step_ms': 50})
    for archive, times in [(baseline, [0, 100, 200, 300]), (candidate, [0, 50, 150, 200])]:
        for t in times:
            archive.append(frame(t))
        archive.finish({})

    left, right = [read_run(tmp_path, a.run_id) for a in (baseline, candidate)]
    assert (left.at(75)['sample_ms'], right.at(75)['sample_ms']) == (0, 50)
    assert left.at(125)['sample_ms'] == 100
    assert right.at(125)['status'] == 'missing' and right.at(125)['frame'] is None
    assert (left.at(175)['sample_ms'], right.at(175)['sample_ms']) == (100, 150)
    assert left.at(250)['sample_ms'] == 200
    assert right.at(250)['status'] == 'ended' and right.at(250)['frame'] is None


def test_classification_with_repeats_and_zero_difference(tmp_path):
    old = record(tmp_path, 9000, 3.)
    repeat = record(tmp_path, 8500, 3.1, baseline=old.run_id)
    new = record(tmp_path, 7000, 3.05, version='new', baseline=old.run_id)
    info = compare_runs(old,new,[old,repeat,repeat])
    assert info['deceleration_seconds'] == dict(delta=2., range_max=.5,
            classification='outside', repeat_ids=[old.run_id,repeat.run_id])
    assert info['stop_distance_m']['classification'] == 'within'
    assert info['stop_distance_m']['delta'] == pytest.approx(.05)
    assert compare_runs(old,new)['stop_distance_m']['classification'] == 'unmeasured'
    assert info['candidate']['deceleration']['sim_ms'] == 7000
    assert info['baseline']['outcome'] == {'arrived':True,'collision':False}
    snapshot = (old.path/'manifest.json').read_bytes()
    mismatch = record(tmp_path,7000,3.05)
    with pytest.raises(ValueError, match='关联'):
        compare_runs(old,mismatch)
    assert (old.path/'manifest.json').read_bytes() == snapshot


def test_reference_difference_can_be_inside_while_stop_is_outside(tmp_path):
    old = record(tmp_path, 9000, 3.)
    repeat = record(tmp_path, 8500, 3.1, baseline=old.run_id)
    new = record(tmp_path, 8600, 4., version='new', baseline=old.run_id)
    info = compare_runs(old,new,[repeat])
    assert info['deceleration_seconds']['classification'] == 'within'
    assert info['stop_distance_m']['classification'] == 'outside'


def test_missing_protective_and_plan_publication_time(tmp_path):
    for status, expected in [('protective','event'),('missing','insufficient')]:
        a=RunArchive(tmp_path, manifest())
        a.append(frame(0,state=status,target=0.))
        a.append(frame(100, target=.98))
        a.append(frame(200, target=0., stamp=150))
        a.finish({})
        result=read_run(tmp_path,a.run_id).summary()['deceleration']
        assert result['status']==expected
        if expected=='event':
            assert result['sim_ms']==150
        else:
            assert result['sim_ms'] is None
    a=RunArchive(tmp_path,manifest())
    a.append(frame(0,target=0.,state='protective'))
    a.append(frame(100,target=.98))
    a.finish({})
    assert read_run(tmp_path,a.run_id).summary()['deceleration']['status']=='none'


def test_calibrated_noise_separation():
    assert calibration()['tolerance_mps'] == pytest.approx(.08)


def test_publication_marker_opens_native_plan_even_when_delivery_is_delayed(tmp_path):
    a = RunArchive(tmp_path, manifest())
    a.append(frame(0))
    a.append(frame(100, stamp=0))
    a.append(frame(200, stamp=100, target=.2))
    a.finish({})
    r = read_run(tmp_path, a.run_id)
    at = r.at(r.summary()['deceleration']['sim_ms'])
    assert at['sample_ms'] == at['plan_ms'] == 100
    assert at['frame']['target_speed'] == .2
    assert at['frame']['x'] == .1



def test_earlier_finish_keeps_common_timeline_and_rejects_changed_event(tmp_path):
    base = RunArchive(tmp_path, manifest())
    base.event(100, 1, 'start', {'speed': 1})
    base.event(300, 1, 'remove', {})
    for t in (0, 100, 200, 300):
        base.append(frame(t))
    base.finish({})
    old = read_run(tmp_path, base.run_id)
    for speed in (1, 2):
        candidate = RunArchive(tmp_path, manifest('new', base.run_id))
        candidate.event(100, 1, 'start', {'speed': speed})
        for t in (0, 100, 200):
            candidate.append(frame(t))
        candidate.finish({})
        new = read_run(tmp_path, candidate.run_id)
        if speed == 1:
            assert compare_runs(old, new)['candidate']['last_ms'] == 200
            assert new.at(300)['status'] == 'ended'
            assert old.at(300)['status'] == 'ok'
        else:
            with pytest.raises(ValueError, match='事件'):
                compare_runs(old, new)


def test_repeat_noise_uses_both_selected_releases(tmp_path):
    baseline = record(tmp_path, 6000, 3.)
    candidate = record(tmp_path, 6200, 3.1, version='P2', baseline=baseline.run_id)
    changed_control = record(tmp_path, 6500, 3.2, baseline=baseline.run_id)
    unchanged = record(tmp_path, 6100, 3.05, baseline=baseline.run_id)
    for run in (baseline, candidate, unchanged):
        run.manifest['control'] = {'id': 'C1_Control'}
    changed_control.manifest['control'] = {'id': 'C2_Control'}
    result = compare_runs(baseline, candidate, [unchanged, changed_control])
    assert set(result['deceleration_seconds']['repeat_ids']) == {baseline.run_id, unchanged.run_id}
    assert result['deceleration_seconds']['range_max'] == pytest.approx(.1)
