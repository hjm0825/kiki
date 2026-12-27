"""横向位置复核独立于在线判定，不把空档、补测或单次通行当成三次同一表现。"""
from types import SimpleNamespace

import pytest

from adapter.editable_world import object_id
from probes import formal_transverse_check as probe


SHAPE = dict(front=1., rear=1., left=.9, right=.6)
CMD = dict(op='add', id=1, x=180., y=330., yaw=0., length=2., width=2., height=1.)


def cross(y=0):
    return dict(width_m=2., center_m=y, lane_m=3., left_m=3.5-y, right_m=y+.5)


def sample(poses, visible=0, **events):
    obj = dict(CMD, id=object_id(CMD), source='S', created_ms=0, kind='static', speed=0.)
    frames = [dict(x=x, y=y+330., yaw=0., speed=v, acceleration=acc, sim_ms=i*50, sdk_ms=i*50,
                   objects=[obj], world=dict(token='run', epoch=5, ms=i*50))
              for i, (x, y, v, acc) in enumerate(poses)]
    times = dict(visible=visible, last=frames[-1]['sim_ms'], **events)
    return frames, times


def measure(frames, times):
    return probe.motion(frames, SHAPE, CMD, cross(), times, 'run', 5)


def test_centered_and_two_sided_geometry_are_separate():
    assert probe.section(cross(1.), SHAPE)['both_fit'] is False  # 右侧刚好接触
    both = probe.section(cross(1.5), SHAPE)
    assert both['both_fit'] and both['centered_clearance_m'] < 0
    assert probe.section(cross(2.), SHAPE)['centered_clearance_m'] == pytest.approx(.1)
    assert not probe.section(cross(2.), SHAPE)['both_fit']
    assert probe.section(cross(-.5), SHAPE)['centered_clearance_m'] == pytest.approx(-1.1)
    with pytest.raises(ValueError, match='横断面'):
        probe.section(dict(cross(), left_m=3.45), SHAPE)


def test_switches_ignore_returns_to_same_side_and_count_complete_projection():
    frames, times = sample([(171, 1.8, 1., 0.), (172, 0, 1., 0.), (173, 1.9, 1., 0.),
                            (174, 0, 1., 0.), (175, -1.7, 1., 0.), (176, -2., 1., 0.)],
                           cross_left=0)
    _, _, stats = measure(frames, times)
    assert [v['side'] for v in stats['intervals']] == ['左侧', '左侧', '右侧']
    assert stats['switches'] == [dict(previous_ms=100, ms=250, s_m=46., to='右侧')]
    assert stats['lateral_variation_m'] == pytest.approx(7.6)
    assert stats['largest_drop_mps'] == 0


def test_speed_loss_uses_preceding_peak_and_excludes_start_and_final_stop():
    frames, times = sample([(150, 0, 2., 0.), (160, 0, .2, 0.), (170, 1., 1., 0.),
                            (180, 1.9, .4, -.6), (182, 1.9, 1.4, 1.), (183, 0., 0., -1.)],
                           visible=50, cross_left=100, deceleration=150, passed=250, returned=250)
    _, path, stats = measure(frames, times)
    assert stats['largest_drop_mps'] == pytest.approx(.6)
    assert (stats['from_ms'], stats['to_ms']) == (100, 150)
    assert stats['visible_speed_mps'] == .2 and stats['observed_steps'] == 4
    assert stats['prior_speed_mps'] == 2.
    assert path['cross_sections'][0]['side'] == '左侧'
    assert stats['intervals'][0]['last_ms'] == 200


def test_after_pass_deceleration_is_not_an_approach_drop():
    frames, times = sample([(179, 0, 1.1, 0.), (183, 0, .4, -3.)], passed=50, deceleration=50)
    stats = measure(frames, times)[2]
    assert stats['observed_steps'] == 1 and stats['largest_drop_mps'] == 0
    assert 'deceleration_ms' not in stats


def test_no_visible_measurement_is_not_a_zero_drop():
    stats = measure(*sample([(150, 0, 1., 0.)], visible=None))[2]
    assert 'largest_drop_mps' not in stats and not stats['intervals']


def test_stopping_before_visibility_is_not_assigned_to_later_observation():
    stamps = dict(visible=2200, passed=6000, last=7500)
    stops = [dict(first_ms=50, confirmed_ms=1050, last_ms=1050, motion_resumed_ms=1100),
             dict(first_ms=1550, confirmed_ms=2550, last_ms=2850, motion_resumed_ms=2900),
             dict(first_ms=3000, confirmed_ms=4000, last_ms=4100, motion_resumed_ms=4150),
             dict(first_ms=6300, confirmed_ms=7300, last_ms=7500)]
    a, b, c, d = probe.stop_phases(stops, stamps)
    assert a['beginning'] == a['confirmed'] == a['resumed'] == '观测前'
    assert not a['contains_visibility']
    assert b['beginning'] == '观测前' and b['confirmed'] == b['resumed'] == '观测后'
    assert b['contains_visibility']
    assert c['beginning'] == c['confirmed'] == '观测后' and not c['contains_visibility']
    assert d['beginning'] == '整车通过后' and d['resumed'] is None
    assert probe.stop_phases(stops[:1], dict(last=5050))[0]['beginning'] == '无观测'
    with pytest.raises(ValueError, match='低速段'):
        probe.stop_phases([dict(stops[0], motion_resumed_ms=1150)], stamps)
    with pytest.raises(ValueError, match='低速段'):
        probe.stop_phases(stops[::-1], stamps)


@pytest.mark.parametrize('change', ['ok', 'stale', 'mismatch', 'early', 'other_run', 'missing', 'clock'])
def test_first_visible_sample_and_previous_are_verified(change):
    ident = object_id(CMD)

    def at(ms, observed):
        assert observed
        ids = [ident] if ms == 50 or change == 'early' else []
        if change == 'mismatch' and ms == 50:
            ids = [ident+1]
        obs = dict(sample_ms=ms, delivered_ms=ms, capture=dict(ms=ms, ids=ids))
        frame = dict(world=dict(token='bad' if change == 'other_run' else 'run'),
                     sim_ms=ms, sdk_ms=100 if change == 'clock' else ms, observation=obs)
        return dict(status='ok', sample_ms=0 if change == 'stale' else ms,
                    frame=frame, gaps=['gap'] if change == 'missing' else [])
    source = SimpleNamespace(at=at, run_id='run')
    if change == 'ok':
        assert probe.observed_samples(source, CMD, dict(visible=50)) == [
            dict(ms=0, ids=[]), dict(ms=50, ids=[ident])]
        assert probe.observed_samples(source, CMD, {}) == []
    else:
        with pytest.raises(ValueError):
            probe.observed_samples(source, CMD, dict(visible=50))


@pytest.mark.parametrize('problem', ['token', 'epoch', 'clock', 'acceleration', 'deceleration',
                                     'crossing', 'visible', 'missing', 'object', 'passing'])
def test_measure_refuses_changed_record(problem):
    frames, times = sample([(171, 0, 1., 0.), (172, 0, .9, -.1)], deceleration=50)
    if problem == 'token':
        frames[1]['world']['token'] = 'old'
    if problem == 'epoch':
        frames[1]['world']['epoch'] = 9
    if problem == 'clock':
        frames[1]['sdk_ms'] = 100
    if problem == 'acceleration':
        frames[0]['acceleration'] = float('nan')
    if problem == 'deceleration':
        times['deceleration'] = 0
    if problem == 'crossing':
        times['cross_left'] = 50
    if problem == 'visible':
        times['visible'] = 15
    if problem == 'missing':
        frames.pop()
    if problem == 'object':
        frames[1]['objects'][0]['width'] = 2.01
    if problem == 'passing':
        times['passed'] = 50
    with pytest.raises(ValueError):
        measure(frames, times)


def run(rep, behavior='左侧借道回归', kind='original'):
    return dict(slot=rep, rep=rep, behavior=behavior, kind=kind,
                movement=dict(switches=[], lateral_variation_m=1., largest_drop_mps=.4))


def test_only_three_agreeing_measured_originals_define_stable_pass():
    originals = [run(1), run(2), run(3)]
    assert probe.summary(originals)['stable_pass'] == '左侧借道回归'
    for third in (run(3, kind='retest'), run(3, kind='diagnostic'), run(3, '右侧车道内通过'),
                  dict(kind='original', rep=3, behavior='无有效实测')):
        assert probe.summary(originals[:2]+[third])['stable_pass'] is None
    assert probe.summary([run(i, '未至横断面') for i in (1, 2, 3)])['stable_pass'] is None
    with pytest.raises(ValueError, match='重复号'):
        probe.summary(originals+[run(1)])


def test_adjacent_brackets_never_cross_missing_or_disagreeing_conditions():
    groups = [dict(clause='Q19.3', positions=list(range(88+i*3, 91+i*3)), center_m=(i-5)/10,
                   summary=probe.summary([]), actual_section=None) for i in range(41)]
    left = probe.summary([run(i) for i in (1, 2, 3)])
    right = probe.summary([run(i, '右侧车道内通过') for i in (1, 2, 3)])
    groups[1]['summary'], groups[3]['summary'] = left, right
    assert not probe.transitions(groups)['adjacent_changes']
    groups[2]['summary'] = right
    result = probe.transitions(list(reversed(groups)))
    assert len(result['adjacent_changes']) == 1 and len(result['missing_triplets']) == 38
    v, = result['adjacent_changes']
    assert (v['from_m'], v['to_m'], v['earlier'], v['later']) == (-.4, -.3, [91, 92, 93], [94, 95, 96])
    with pytest.raises(ValueError, match='梯度'):
        probe.transitions(groups[1:]+groups[-1:])
