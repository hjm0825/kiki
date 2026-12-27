"""低速时刻与阻塞计数来源分列。"""
import pytest
from probes.formal_wait_check import summarize


def sections(n):
    return [dict(ms=50*i, speed_mps=.05 if i%2 else 0., s_m=10.+.001*i, y_m=0.,
                 front_gap_m=20.-.001*i, target_present=True, reason='planner_stop') for i in range(n)]


def test_confirmed_wait_has_separate_counter_and_elapsed_time():
    samples = sections(42)
    samples[0]['speed_mps'] = 1.
    samples[22]['reason'] = '拒控'
    proof = summarize(samples, [dict(first_ms=50, confirmed_ms=1050, last_ms=2050)],
                      [0,50,1000,1050,1100,2050], 2050)
    span, = proof['stops']
    assert proof['final_low_confirmed'] and proof['outside_confirmed_stop']==3
    assert span['duration_after_confirm_ms']==1000 and span['wait_messages']==3
    assert span['rear_drift_m']==pytest.approx(.02)
    assert span['controls']=={'planner_stop':20,'拒控':1}
    assert span['peak_speed']['speed_mps']==.05


def test_wait_end_and_motion_resume():
    samples = sections(23)
    samples[-1]['speed_mps'] = -.051
    proof = summarize(samples,[dict(first_ms=50, confirmed_ms=1050, last_ms=1050, motion_resumed_ms=1100)],
                      [],1100)
    assert not proof['final_low_confirmed']
    assert proof['stops'][0]['wait_messages']==0
    assert proof['stops'][0]['first_wait_ms'] is None


@pytest.mark.parametrize('stamps', [[-50], [1051], [1100], [1050,950]])
def test_counter_cannot_cross_frame_or_reverse(stamps):
    with pytest.raises(ValueError):
        summarize(sections(22),[],stamps,1050)


@pytest.mark.parametrize('key,value', [('speed_mps',-.051),('speed_mps',float('nan')),('ms',101)])
def test_no_bridge_across_motion_or_gaps(key,value):
    samples = sections(22)
    samples[2][key] = value
    with pytest.raises(ValueError):
        summarize(samples,[dict(first_ms=50, confirmed_ms=1050, last_ms=1050)],[],1050)


def test_same_ros_time_needs_distinct_receptions():
    from probes.formal_wait_check import verify_order
    first = dict(sequence=35246, monotonic_ns=12929161823849, stamp_ms=51850)
    second = dict(sequence=35279, monotonic_ns=12929231885767, stamp_ms=51850)
    assert verify_order([first,second]) == {0:1}
    for key in ('sequence','monotonic_ns'):
        with pytest.raises(ValueError):
            verify_order([first,dict(second, **{key:first[key]})])


def test_wait_counter_reset_requires_log_evidence(tmp_path):
    from probes.formal_wait_check import wait_groups
    folder=tmp_path/'glog/a/move_base'
    folder.mkdir(parents=True)
    p=folder/'move_base_2026-a'
    first='error_obstacle_stop\nsleep 0 of 5000 seconds, and replan globalpath\n'
    p.write_text(first+'error_obstacle_stop\ncompute_velocity_command:1 setlimitok:1\n'+first)
    groups=wait_groups(tmp_path)
    assert [g['calls'] for g in groups] == [2,1] and groups[1]['reset']['line']==4
    p.write_text(first+'error_obstacle_stop\n'+first)
    with pytest.raises(ValueError):
        wait_groups(tmp_path)


def test_low_after_removal_is_not_obstacle_wait():
    samples = sections(55)
    for i,v in enumerate(samples):
        if i>=24:
            v.update(target_present=False,front_gap_m=-30.)
    samples[26]['speed_mps']=.2
    proof = summarize(samples,[dict(first_ms=50, confirmed_ms=1050,last_ms=1250, motion_resumed_ms=1300),
                               dict(first_ms=1350, confirmed_ms=2350,last_ms=2700)], [1050,1150,1200],2700)
    before,after = proof['stops']
    assert proof['final_low_confirmed'] and not proof['target_present_at_end']
    assert before['while_present']['duration_ms']==100
    assert before['while_present']['min_front_gap_m']==pytest.approx(19.977)
    assert before['while_present']['wait_messages']==2
    assert before['wait_messages']==3 and after['while_present'] is None
    samples[53]['target_present']=True
    with pytest.raises(ValueError):
        summarize(samples,[],[],2700)


@pytest.mark.parametrize('bad', ['front_gap_m','s_m','y_m','speed_mps'])
def test_malformed_positions_are_rejected_even_without_a_stop(bad):
    samples = sections(8)
    samples[7][bad]=float('nan')
    with pytest.raises(ValueError):
        summarize(samples,[],[],350)
