from copy import deepcopy
import json
from pathlib import Path

import pytest

from ego_config import EgoConfig
from module_parameters import parameters, Parameters

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT/'runs/tad-sim/modules'
EVIDENCE = ROOT.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence/parameters.json'
BASE = 'c1_control/lookahead_base'
MAX = 'c1_control/lookahead_max'


@pytest.fixture(scope='module')
def builds():
    if not all((STORE/n).is_dir() for n in ('P1_Planning', 'C1_Control')):
        pytest.skip('本机未安装冻结交付包')
    return {v: parameters(STORE, ROOT/'vehicle/t100.yaml', v) for v in ('P1.0.0', 'C1.0.0')}


def test_effective_launch_values(builds):
    p, c = builds.values()
    assert [s['value'] for s in c.sources[BASE]] == [1., .5]
    assert c.values[MAX] == 2.5
    assert c.rules[BASE]['effect'] == 'next_start'
    assert c.rules[BASE]['label'] == '基础前视距离' and c.rules[BASE]['unit'] == 'm'
    assert 'local_path_planner/vehicle.chassis_length' in p.unused
    assert len(p.sources['move_base/vehicle.chassis_length']) >= 2
    assert p.values['move_base/vehicle.chassis_length'] == 2.58743936364802
    with pytest.raises(ValueError, match='只读'):
        p.validate({**p.values, 'move_base/vehicle.chassis_length': 4.79})
    with pytest.raises(ValueError, match='范围'):
        p.validate({**p.values, 'route_planner_node/route_planner.angle': 3.15})
    with pytest.raises(ValueError, match='最大前视距离'):
        c.validate({**c.values, BASE: 2.6})
    for v in (0., -1., float('nan'), float('inf'), True, '1.5'):
        with pytest.raises(ValueError):
            c.validate({**c.values, BASE: v})
    with pytest.raises(ValueError, match='范围'):
        c.validate({**c.values, 'c1_control/throttle_limit': 1.1})


@pytest.mark.skipif(not EVIDENCE.exists(), reason='未随发行版分发试验记录')
def test_frozen_readback(builds):
    actual = {n+'/'+k: v for n, group in json.loads(EVIDENCE.read_text()).items()
              for k, v in group.items() if not k.startswith('qos_overrides.')}
    for key in ('c1_control/task_id', 'c1_control/scene_epoch', 'route_map_server/map_file',
                'route_planner_node/route_planner.glog_dir', 'route_planner_node/diagnostics.scene_epoch'):
        del actual[key]
    expected = {k: v for entry in builds.values() for k, v in entry.values.items()}
    assert len(expected) == 405 and expected == actual
    assert all(type(v) is type(actual[k]) for k, v in expected.items())


def test_compare_and_inherit(builds):
    c = builds['C1.0.0']
    other = deepcopy(c)
    other.identity['version'] = 'C3.0.0'
    other.values[BASE] = .7
    del other.values[MAX]
    other.values['test/new'] = True
    other.rules['c1_control/lookahead_time']['unit'] = 'ms'
    other.rules['c1_control/speed_kp']['meaning'] = '另一种算法'
    other.rules['c1_control/speed_ki']['limits'] = dict(gt=.1)
    other.values['c1_control/steer_rate'] = 1
    diff = other.compare(c)
    assert diff['added'] == ['test/new'] and diff['removed'] == [MAX]
    assert BASE in diff['changed'] and BASE in diff['compatible']
    assert len(diff['incompatible']) == 5
    for key in diff['incompatible'] + [MAX]:
        with pytest.raises(ValueError, match='不可继承'):
            other.inherit(c, c.values, [key])
    assert other.inherit(c, {**c.values, BASE: .6}, [BASE]) == {BASE: .6}


def test_preview_cancel_restore(tmp_path, builds):
    store = EgoConfig(tmp_path/'cfg', builds.__getitem__, lambda n: None, None)
    req = dict(scene_id=1, ego='Ego_001', defaults_revision=0)
    initial = store.request(dict(req, action='create', revision=0, request_id='new'))
    edit = dict(req, revision=1, changes=dict(control=dict(values={BASE: .6, MAX: 3.})))
    preview = store.request(dict(edit, action='preview'))
    assert preview['config']['versions']['C1.0.0']['values'][BASE] == .6
    assert store.request(req) == initial
    saved = store.request(dict(edit, action='save', request_id='save'))
    one = store.request(dict(req, action='preview', revision=2, changes=dict(control=dict(values={BASE: .5}))))
    assert one['config']['versions']['C1.0.0']['values'][MAX] == 3
    all_params = store.request(dict(req, action='preview', revision=2, changes=dict(control=dict(reset=True))))
    assert all_params['config'] == initial['config']
    assert store.request(req) == saved


def test_explicit_release(tmp_path):
    entry = Parameters(dict(launch_package='c3_control', version='C3.0.0'))
    folder = tmp_path/'c3_control'
    folder.mkdir()
    path = folder/'release.json'
    path.write_text('{}')
    with pytest.raises(ValueError, match='未声明'):
        entry.load_declared(tmp_path)
    key = 'c3_control/gain'
    rule = dict(label='增益', meaning='输出增益', unit='1', effect='conditional', limits=dict(gt=0))
    meta = dict(parameters={key: dict(value=1., rule=rule)})
    path.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match='不完整'):
        entry.load_declared(tmp_path)
    rule['condition'] = '静止时'
    path.write_text(json.dumps(meta))
    entry.load_declared(tmp_path)
    assert entry.validate({key: 2}) == {key: 2.0}
