"""从冻结清单重建试跑动作，在管理方与 SDK 两侧独立步进。"""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from adapter.editable_world import Owner, Receiver, object_id
from adapter.observation import Sensor
from adapter.scene_events import location_input
from adapter.traffic_permits import wire
from business_elements import inspect
from first_cases import observation
from pilot_events import build


ROOT = Path(__file__).resolve().parents[3]
YAML = yaml.safe_load((ROOT/'S/vehicle/t100.yaml').read_text())
SHAPE = YAML['envelope_m']


@pytest.fixture(scope='module')
def rows():
    archive = ROOT/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz'
    with gzip.open(archive) as stream:
        return json.load(stream)['conditions']


def scenario(row):
    cfg = build(row, 150., 420.)
    items = inspect({}, cfg['draft'], actors=set())
    assert not items['issues']
    program = dict(events=cfg['draft']['events'], elements=items['elements'])
    owner = Owner('trial', 7, SHAPE, cfg['barriers'], [], program=program)
    sdk = Receiver('trial', 7, program, SHAPE)
    sent = []

    def step(t, s, speed=0., sensor=None, tamper=False):
        state = SimpleNamespace(x=150.+s, y=420., yaw=0., speed=speed)
        channels = {'perception': sensor.apply} if sensor else {}
        packet = owner.step(t, state, [], [], channels=channels, publish=sent.append, dispatch_ms=0)
        expected = [('scene', b['event'], t, b['command']) for b in cfg['barriers'] if b['at_ms'] == t]
        if tamper:
            packet['clearances']['q26_clear']['confirmed_ms'] = t
        sdk.accept(t, packet, [], expected, state, dispatch_ms=0)
        return packet
    return step, sent


@pytest.mark.parametrize('index', [601, 613, 625])
def test_speed_and_gap_for_entire_window(rows, index):
    step, _ = scenario(rows[index])
    p = rows[index]['params']
    body = YAML['dimensions']
    for t in range(0, 90001, 50):
        obj, = step(t, 10)['entities']
        assert 'route' not in obj and obj['speed'] == p['front_mps']
        assert obj['id'] == object_id(dict(id=22, kind='vehicle'))
        assert (obj['length'], obj['width'], obj['height']) == (
            body['length_m'], body['width_m'], body['height_m'])
        gap = obj['x'] - obj['length']/2 - 160. - SHAPE['front']
        assert gap == pytest.approx(p['gap_m'] + t*p['front_mps']/1000, abs=1e-8)
        assert obj['x'] + obj['length']/2 < 350.


@pytest.mark.parametrize('index,expected', [(1058, 50), (1059, 2050), (1062, None)])
def test_entry_permission(rows, index, expected):
    step, sent = scenario(rows[index])
    assert not step(0, 29.99)['permits']['sends']
    for t in range(50, 2501, 50):
        frame = step(t, 30.)
        visit = frame['permits']['visits']['A']
        assert (visit['entry'], visit['stop'], visit['entered_ms']) == ('entry1', 'A1', 50)
        assert bool(frame['permits']['sends']) == (expected == t)
        if t == 50:
            assert frame['events'][0]['trigger_ms'] == t
    assert sent == ([] if expected is None else [wire(23, expected)])
    assert not step(2550, 60.)['permits']['visits']['A']['inside']


@pytest.mark.parametrize('index,delay', [(1232, 5000), (1234, 10000), (1235, 10050)])
def test_full_width_and_continuous_stop(rows, index, delay):
    step, _ = scenario(rows[index])
    block, = step(0, 0.)['entities']
    assert block['x'] == 205. and block['y'] == 420. and block['width'] == 6
    step(50, 2., 1.)
    for t in range(100, 1201, 50):
        assert step(t, 28.99)['clearances']['q26_clear']['low_ms'] is None
    for t in range(1250, 2251, 50):
        assert step(t, 34.)['entities']
    assert step(2300, 34., -.051)['clearances']['q26_clear']['confirmed_ms'] is None
    due = 2350 + 1000 + delay
    for t in range(2350, due, 50):
        assert step(t, 34., .05)['entities']
    frame = step(due, 34.)
    assert not frame['entities']
    clock = frame['clearances']['q26_clear']
    assert (clock['confirmed_ms'], clock['trigger_ms']) == (3350, due)
    assert frame['events'][0]['actions']['remove']['effective_ms'] == due


def test_reject_changed_obstacle_clock(rows):
    step, _ = scenario(rows[1232])
    with pytest.raises(RuntimeError, match='计时'):
        step(0, 0., tamper=True)


def test_narrower_obstacle_cannot_start_blockage_timer(rows):
    cfg = build(rows[1232], 150., 510.)
    events = deepcopy(cfg['barriers'])
    events[0]['command']['width'] = 5.9
    owner = Owner('trial', 7, SHAPE, events, [], program=cfg['draft'])
    for t in range(0, 6501, 50):
        state = SimpleNamespace(x=184., y=510., yaw=0., speed=1. if t == 50 else 0.)
        frame = owner.step(t, state, [], [], dispatch_ms=0)
        clock = frame['clearances']['q26_clear']
        assert not clock['target_valid'] and clock['confirmed_ms'] is None
        assert frame['entities'] and not frame['events']


@pytest.mark.parametrize('index,n', [(1298, 2), (1299, 10), (1301, 40)])
def test_real_interrupt_and_fresh_recovery(rows, index, n):
    step, _ = scenario(rows[index])
    sensor = Sensor(observation())
    state = SimpleNamespace(x=189.99, y=420., yaw=0.)
    step(0, 39.99, sensor=sensor)
    assert sensor.step(0, state, [])[0].ms == 0
    state.x = 190.
    for i in range(1, n+1):
        step(i*50, 40., sensor=sensor)
        sample, evidence = sensor.step(i*50, state, [])
        assert sample is None and evidence['state'] == 'interrupted'
        assert evidence['capture'] is None and evidence['delivered_ms'] is None
    due = 50*(n+1)
    step(due, 40., sensor=sensor)
    sample, evidence = sensor.step(due, state, [])
    assert sample.ms == evidence['recovered_delivery_ms'] == evidence['recovery_ms'] == due


def test_gps_mode_is_scoped_to_region(rows):
    items = build(rows[1298], 150., 420.)['draft']['added']
    state = SimpleNamespace(x=0., y=420.)
    assert location_input({}, state) is None
    for x, code in [(179.99, 0), (180., 2), (209.99, 2), (210., 0)]:
        state.x = x
        assert location_input(items, state)['code'] == code
    items['q27_gps']['mode'] = 'other'
    with pytest.raises(ValueError, match='GPS'):
        location_input(items, state)


@pytest.mark.parametrize('index', [602, 1060, 1092, 1233, 1302])
def test_other_conditions_are_rejected(rows, index):
    with pytest.raises(ValueError, match='不在试跑范围'):
        build(rows[index], 0., 0.)


def test_altered_delay_cannot_reuse_condition_id(rows):
    forged = deepcopy(rows[1058])
    forged['params']['delay_s'] = 2
    with pytest.raises(ValueError, match='摘要'):
        build(forged, 0., 0.)
