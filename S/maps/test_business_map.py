from copy import deepcopy
from pathlib import Path

import pytest

from business_map import BusinessMap, canonical, sha
from city_map import NORMAL_EDGE


def road(**changes):
    values = dict(NORMAL_EDGE, id='road', name='', startid='a', endid='b', lanewidth=3., leftlanenum=1)
    values.update(changes)
    features = [dict(type='Feature', properties=dict(id=name, name=name, yaw=0.),
                     geometry=dict(type='Point', coordinates=[x, 0.])) for name, x in [('a', 0.), ('b', 100.)]]
    features.append(dict(type='Feature', properties=values, geometry=dict(
        type='LineString', coordinates=[[0., 0.], [100., 0.]])))
    return dict(type='FeatureCollection', features=features)


def test_width_permissions_and_alignment():
    doc = road(obstype=1)
    ref = BusinessMap(canonical(doc)).references['road']
    assert ref['width']['projected'] == [4.5, 1.5]
    assert ref['points'][0] == [0., 0., 0.]
    assert ref['permissions']['forward']['code'] == 3
    assert not ref['permissions']['forward']['borrow_left']
    assert not ref['permissions']['reverse']['code']
    assert ref['markings'] == []
    assert BusinessMap(canonical(road(leftlanenum=0))).references['road']['width']['projected'] == [1.5, 1.5]
    options = dict(permissions=dict(forward=dict(borrow_left=True), reverse=dict(borrow_right=True)))
    m = BusinessMap(canonical(doc), dict(references=dict(road=options)))
    assert m.references['road']['permissions']['forward']['borrow_left']
    assert not m.references['road']['permissions']['reverse']['borrow_right']
    with pytest.raises(ValueError, match='无行驶方向'):
        m.require_route(['road'])


@pytest.mark.parametrize('field,value', [('lanewidth', None), ('lanewidth', False), ('leftlanenum', -1),
                                         ('rightlanenum', .5), ('lanewidth', 0)])
def test_no_default_width(field, value):
    doc = road(**{field: value})
    if value is None:
        del doc['features'][-1]['properties'][field]
    m = BusinessMap(canonical(doc))
    assert m.references['road']['width']['stations'] == []
    with pytest.raises(ValueError, match='车道'):
        m.require_route(['road'])


def test_explicit_conflict():
    boundary = [[0., 4.5, 1.5], [.5, 3.2, 1.5], [1., 3.2, 1.5]]
    m = BusinessMap(canonical(road()), dict(references=dict(road=dict(boundary=boundary))))
    assert m.references['road']['width'] == dict(projected=[4.5, 1.5], source='explicit', stations=boundary)
    with pytest.raises(ValueError, match='显式边界'):
        m.require_route(['road'])
    with pytest.raises(ValueError, match='递增'):
        BusinessMap(canonical(road(boundary=boundary[::-1])))
    BusinessMap(canonical(road(boundary=[[0, 4.5, 1.5], [1, 4.5, 1.5]]))).require_route(['road'])


def test_confirmed_surface_does_not_connect_parallel_networks():
    doc = road()
    other = deepcopy(doc['features'])
    for point in other[:2]:
        point['properties']['id'] += '2'
        point['geometry']['coordinates'][1] = 7.
    other[-1]['properties'].update(id='opposite', startid='b2', endid='a2', maxspeed=1.)
    other[-1]['geometry']['coordinates'] = [[100., 7.], [0., 7.]]
    doc['features'].extend(other)
    raw = canonical(doc)
    assert len(BusinessMap(raw).surfaces) == 2
    refs = {k: dict(surface='shared', level='G') for k in ('road','opposite')}
    model = BusinessMap(raw, dict(references=refs))
    assert len(model.surfaces) == 1 and model.document == doc
    assert model.references['opposite']['start'] == 'b2'
    assert model.references['opposite']['maxspeed'] == 1.
    refs['opposite']['level'] = 'B1'
    with pytest.raises(ValueError, match='跨层'):
        BusinessMap(raw, dict(references=refs))


def test_actual_height_and_missing_width():
    source = Path(__file__).resolve().parents[2]/'算法/P1/src/route_map_server/test/map4.json'
    if not source.exists():
        pytest.skip('独立 S 发行版不含 P1 测试地图')
    model = BusinessMap.read(source)
    a, b = (model.references[k] for k in ['l_27','l_23'])
    assert len(model.references) == 24
    assert [p[:2] for p in a['points']] == [p[:2] for p in b['points']]
    assert a['height'] == [7,7] and b['height'] == [3.5,3.5]
    assert a['start'] != b['start']
    for key in ['l_11','l_17']:
        assert any('车道宽度' in msg for msg in model.issues[key])
    with pytest.raises(ValueError, match='跨层'):
        BusinessMap.read(source, dict(references={k: dict(surface='same') for k in ['l_27','l_23']}))


def test_source_round_trip_and_conflicts(tmp_path):
    raw = canonical(road())+b'\n'
    source = tmp_path/'map.json'
    source.write_bytes(raw)
    cache = tmp_path/'versions'
    first = BusinessMap.read(source).archive(cache)
    config = dict(references=dict(road=dict(material='asphalt', markings=['broken'], curbs=[])),
                  buildings=[dict(id='warehouse', solid=False, outline=[[0, 1], [2, 1], [2, 2]])])
    second = BusinessMap.read(source, config).archive(cache)
    assert first.source_sha256 == second.source_sha256 == sha(raw)
    assert first.identity != second.identity and second.supplement == config
    assert first.raw == second.raw == source.read_bytes()
    second.require_route(['road'])
    config['buildings'][0]['solid'] = True
    with pytest.raises(ValueError, match='实体建筑'):
        BusinessMap.read(source, config).require_route(['road'])
    with pytest.raises(ValueError, match='不存在'):
        BusinessMap.read(source, dict(references=dict(gone={})))
    (cache/first.identity/'map.json').write_bytes(raw+b' ')
    with pytest.raises(ValueError, match='摘要'):
        BusinessMap.restore(cache/first.identity)
    with pytest.raises(ValueError, match='重复'):
        BusinessMap(b'{"type":1,"type":2}')
