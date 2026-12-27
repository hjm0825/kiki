"""末段代表条件的离线验收和伪证反例。"""
from copy import deepcopy
import gzip
import json
import math
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from adapter.traffic_permits import wire
from formal import digest
from formal_scene import _source
from representative_business_check import CHANGE, COUNT, inspect_files, private
from representative_business_probe import exercise
from site_map import SiteMap
import representative_business as business


@pytest.fixture(scope='module')
def rows():
    frozen = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    return {n: frozen[(n-1)//3] for n in business.FIRST}


@pytest.fixture(scope='module')
def site(rows, tmp_path_factory):
    return SiteMap.publish(tmp_path_factory.mktemp('r1'), business.model(rows[3181]))


@pytest.fixture(scope='module')
def config():
    return json.loads((_source().parents[1]/'formal/preflight.json').read_bytes())


def test_scope_and_no_admission_by_category(rows):
    doc = json.loads((CHANGE/'representative/selection.json').read_bytes())
    actual = [(item['first'], item['cid'], item['slots']) for item in doc['groups']
              if item['condition']['category'] in COUNT]
    assert actual == [(n, digest(r), [n, n+1, n+2]) for n, r in rows.items()]
    assert len(rows) == 31 and sum(len(x[2]) for x in actual) == 93
    frozen = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    assert [i*3+1 for i, r in enumerate(frozen) if business.matches(r)] == list(rows)
    for r in rows.values():
        for wrong in (dict(r, seed=56), dict(r, sensor_seed=0), dict(r, trigger='跳过'), dict(r, params={})):
            with pytest.raises(ValueError):
                business.inputs(wrong)


def test_prepared_files(tmp_path, rows, site, config):
    for n, row in rows.items():
        data = inspect_files(tmp_path/str(n), site, row, config, n)
        assert data['inputs'] == digest(business.inputs(row))
        if n == 3382:
            assert [r['id'] for r in data['readback_expected']] == ['S_platform_A']
        if n == 3517:
            assert {r['id'] for r in data['readback_expected']} == {
                'S_platform_q24_dock', 'pilot_straight', 's_23', 'S_stop_A1'}


def test_no_forged_change_or_missing_dependencies(tmp_path, rows, site, config):
    row = rows[3181]
    obj, snap, binding = private(tmp_path/'scene', site, row, config, 1)
    assert business.validate(snap, binding, row)['roads'] == ['pilot_traffic']
    bad = deepcopy(snap)
    bad['business']['draft']['events']['q23_entry']['delay_ms'] = 0
    bad['business_sha256'] = digest(bad['business'])
    for sample in (bad, dict(snap, goal_wgs84=[0., 0.]), dict(snap, pilot={}),
                   dict(snap, step_ms=100), dict(snap, barriers=[{}]), dict(snap, scene_name='试跑')):
        with pytest.raises(ValueError):
            business.validate(sample, binding, row)
    bad = deepcopy(binding)
    bad['planning']['values']['move_base/obs_time'] = 10.
    with pytest.raises(ValueError):
        business.validate(snap, bad, row)
    native = ET.parse(obj.scenario_path)
    native.find('.//route').set('end', '0,0,0')
    native.write(obj.scenario_path)
    with pytest.raises(ValueError, match='原生任务'):
        business.native_site(site, obj, row)
    blocked = {n for n, r in rows.items() if business.blockers(r)}
    assert blocked == {3820, 3892, 3964}
    for n in blocked:
        with pytest.raises(ValueError, match='缺少专项执行入口'):
            business.validate(snap, binding, rows[n])
        with pytest.raises(ValueError, match='缺少实际故障执行入口'):
            business.Runtime(rows[n])


def test_projection_preserves_source_and_does_not_overwrite(tmp_path, rows, site):
    row = rows[3406]
    elements = business.inputs(row)['draft']['added']
    source = site.bundle.effective_path
    before = source.read_bytes()
    path, labels = business.project(row, source, tmp_path, elements)
    assert labels[-1] == dict(id='pilot_straight', scene='platform')
    projected = path.read_bytes()
    with pytest.raises(FileExistsError):
        business.project(row, source, tmp_path, elements)
    with pytest.raises(ValueError):
        business.project(row, source, tmp_path, {})
    with pytest.raises(ValueError):
        business.project(row, path, tmp_path, elements)
    assert path.read_bytes() == projected and source.read_bytes() == before


def test_offline_windows(rows):
    results = {n: exercise(r) for n, r in rows.items()}
    assert results[3208]['synthetic_replies'] == [None, 2]
    assert results[3214]['sends'] == [] and results[3214]['visits'][0][-1] is None
    assert results[3271]['sends'] == [[1000, '区域', 24], [1100, '全局', 1]]
    assert results[3661]['tracking'][-1][1] != results[3661]['tracking'][-1][2]
    assert results[3676]['contact_ms'][0] < results[3676]['contact_ms'][1]
    assert results[3901]['lost'] == 20 and results[3919]['suppression_steps'] == 100


def test_dock_and_location_clocks(rows):
    pose = SimpleNamespace(x=195., y=370., yaw=0., speed=1.)
    view = business.Runtime(rows[3430])
    with pytest.raises(ValueError):
        view.step(50, pose)
    with pytest.raises(ValueError):
        view.step(0, SimpleNamespace(x=195., y=math.nan, yaw=0.))
    data = view.step(0, pose)['dock']
    assert data['measured_m'] == pytest.approx(.04) and data['expected_mps'] == 0.
    pose.y = 370.1
    assert view.step(50, pose)['dock']['contact']
    with pytest.raises(ValueError):
        view.step(50, pose)
    assert business.Runtime(rows[3499]).step(0, pose)['dock']['input_m'] is None


def test_conflict_requires_the_actual_area_send(rows):
    obj = business.Runtime(rows[3271])
    pose = SimpleNamespace(x=180., y=420., yaw=0.)
    visit = dict(visit=1, zone=23, entry='entry1', entry_candidates=['entry1'], stop='A1',
                 entered_ms=0, inside=True)
    wrong = dict(seq=1, sent_ms=0, target='A', replay_seq=None, visit=visit, raw=wire(23, 0))
    world = dict(ms=0, manual_triggers=[], event_overrides={}, results=[],
                 permits=dict(visits={'A': visit}, sends=[wrong]))
    with pytest.raises(ValueError, match='错误区域报文'):
        obj.step(0, pose, world=world)
