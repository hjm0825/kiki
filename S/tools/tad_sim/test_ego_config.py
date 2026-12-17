from concurrent.futures import ThreadPoolExecutor
import sqlite3
from types import SimpleNamespace
import uuid

import pytest

from ego_config import EgoConfig, legacy_versions
from module_registry import ModuleRegistry


class Entry:
    def __init__(self, version):
        self.identity = dict(role='planning' if version.startswith('P') else 'control',
                             version=version, interface='tad', protocol_sha256='same')
        self.values = dict(gain=1)

    def validate(self, values):
        if values.keys() != self.values.keys() or values['gain'] <= 0:
            raise ValueError('gain')
        return values


@pytest.fixture
def env(tmp_path):
    scenes = {i: dict(name=chr(64+i), model='T100') for i in range(1, 6)}
    modules = {v: Entry(v) for v in ('P1.0.0', 'P3.0.0', 'C1.0.0', 'C3.0.0')}
    registry = ModuleRegistry(tmp_path, tmp_path)
    registry.database.parent.mkdir(parents=True)
    with sqlite3.connect(registry.database) as db:
        db.execute('create table module_scheme(name,modules)')
        db.executemany('insert into module_scheme values (?,?)',
                       [('旧', 'P1_Planning:50\nC1_Control:50'), ('旧', 'bad')])

    def service():
        return EgoConfig(tmp_path/'cfg.db', modules.__getitem__, scenes.__getitem__,
                         lambda name: legacy_versions(registry, name))

    def call(scene, action='read', rev=0, default=0, ego='Ego_001', **kw):
        return service().request(dict(scene_id=scene, ego=ego, action=action, revision=rev,
                                      defaults_revision=default, request_id=uuid.uuid4().hex, **kw),
                                 global_edit=scene is None)
    return SimpleNamespace(call=call, scenes=scenes, modules=modules, service=service)


def test_t100_instances(env):
    call = env.call
    a = call(1, 'create')
    b = call(2, 'create')
    other = call(1, 'create', ego='Ego_002')
    changed = call(1, 'save', 1, changes=dict(planning=dict(version='P3.0.0', values=dict(gain=7))))
    env.scenes[1]['name'] = '重命名'
    assert call(2) == b and call(1) == changed and call(1, ego='Ego_002') == other
    assert changed['config']['versions']['C1.0.0'] == a['config']['versions']['C1.0.0']
    assert call(3, 'copy', source_id=1, source_revision=2)['config'] == changed['config']
    call(3, 'save', 1, changes=dict(planning=dict(values=dict(gain=8))))
    assert call(1) == changed
    call(1, 'save', 2, changes=dict(planning=dict(version='P1.0.0')))
    assert call(1, 'save', 3, changes=dict(planning=dict(version='P3.0.0')))['config'] == changed['config']
    batch = call(1, 'batch', 4, changes=dict(control=dict(version='C3.0.0', values=dict(gain=5))))
    assert batch['config']['selected']['control'] == 'C3.0.0'
    assert call(1)['config'] == changed['config']
    call(None, 'save', changes=dict(control=dict(version='C3.0.0', values=dict(gain=3))))
    fresh = call(4, 'create', default=1)['config']
    assert fresh['selected']['control'] == 'C3.0.0'
    assert fresh['versions']['C3.0.0']['values']['gain'] == 3
    assert call(1)['config'] == changed['config'] and call(2)['config'] == b['config']
    assert call(1, 'restore', 4, 1)['config']['selected'] == fresh['selected']
    assert call(1, ego='Ego_002')['config'] == other['config']


def test_vehicle_sensor_copy_and_override(env):
    from adapter.sensor_config import factory
    from adapter.observation import Sensor
    from adapter.adapter_core import Pose2D
    call = env.call
    base = factory()
    target = dict(id=1, x=50., y=0., yaw=0., length=2., width=2., height=1., speed=0.)
    scenes = {}
    for i, distance in enumerate((10,20,30), 1):
        assert call(i, 'create')['config']['observation'] == base
        scenes[i] = call(i, 'save', 1, changes=dict(observation=dict(base, front_m=distance)))
    updated = dict(base, front_m=42, yaw_deg=15)
    call(None, 'save', changes=dict(observation=updated))
    assert call(4,'create',default=1)['config']['observation'] == updated
    assert call(1,'create',default=1,ego='Ego_002')['config']['observation'] == updated
    assert call(5,'copy',default=1,source_id=1,source_revision=2)['config'] == scenes[1]['config']
    for i, distance in enumerate((10,20,30), 1):
        current = call(i)
        assert current['config'] == scenes[i]['config']
        sensor = Sensor(current['config']['observation'])
        x = 49-distance
        for n, offset in enumerate((-.05, 0., .05)):
            sample,_ = sensor.step(n*50, Pose2D(x+offset,0,0), [target])
            assert bool(sample.objects) == bool(sample.cloud) == (n == 2)
            assert bool(sample.grid.count(100)) == (n == 2 and distance <= 25)
    assert call(1,'restore',2,1)['config']['observation'] == updated
    for patch in (dict(mode='real'),dict(hz=21),dict(grid={}),dict(occlusion=1),dict(miss_rate=1.01)):
        with pytest.raises(ValueError):
            call(1,'save',3,1,changes=dict(observation=dict(base,**patch)))
    assert call(1)['revision'] == 3


def test_missing_and_ambiguous(env):
    bad = env.call(1, 'migrate', legacy='旧')
    assert '重名' in bad['config']['legacy_error'] and len(bad['blockers']) == 2
    assert env.call(1)['config']['legacy'] == '旧'
    original = env.call(2, 'create')
    removed = env.modules.pop('C1.0.0')
    assert env.call(2)['config'] == original['config']
    assert 'control' in env.call(2)['blockers']
    assert 'control' in env.call(2, 'save', 1, changes=dict(planning=dict(values=dict(gain=2))))['blockers']
    with pytest.raises(ValueError, match='control'):
        env.call(2, 'batch', 2, changes={})
    env.modules['C1.0.0'] = removed
    assert not env.call(2)['blockers']
    removed.identity['protocol_sha256'] = 'other'
    assert '身份' in env.call(2)['blockers']['control']


def test_revisions_and_retries(env):
    request = dict(action='create', scene_id=1, ego='Ego_001', request_id='retry', revision=0, defaults_revision=0)
    result = env.service().request(request)
    assert env.service().request(request) == result
    with pytest.raises(ValueError, match='请求编号'):
        env.service().request(dict(request, scene_id=2))
    with pytest.raises(ValueError, match='gain'):
        env.call(1, 'save', 1, changes=dict(planning=dict(values=dict(gain=2)), control=dict(values=dict(gain=-1))))
    assert env.call(1) == result

    def save(n):
        try:
            env.call(1, 'save', 1, changes=dict(control=dict(values=dict(gain=n))))
            return True
        except ValueError as exc:
            assert '修订' in str(exc)
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(save, [3, 4])) == 1
    assert env.call(1)['revision'] == 2
    env.call(None, 'save', changes=dict(control=dict(version='C3.0.0', select=False)))
    assert env.call(None)['config']['selected']['control'] == 'C1.0.0'
    with pytest.raises(ValueError, match='默认配置'):
        env.call(1, 'restore', 2)
