import base64
from pathlib import Path
import shutil
import sqlite3
from xml.etree import ElementTree as ET

import pytest
import yaml

from business_editor import topology
from business_map import sha
from editor_scenes import EditorScenes
from map_store import MapStore
from native_scene import scene_task
from pilot_yard import generate, ORIGINS, ROADS, ROUTES
from site_map import SiteMap, files
from test_business_editor import call
import yard


@pytest.fixture
def published(tmp_path):
    model = generate()
    store = MapStore(tmp_path)
    parts = [model.raw[n:n + 40000] for n in range(0, len(model.raw), 40000)]
    for i, part in enumerate(parts):
        call(store, 'part', upload='pilot', part=i, sha256=sha(part),
             data=base64.b64encode(part).decode())
    call(store, 'import', name='试跑园区', upload='pilot', count=len(parts),
         sha256=sha(model.raw), simulation=model.supplement)
    saved = call(store, 'publish', 1)
    assert saved['bundle_id'] == '29ddafbb287de23f7422e23318850c2c272265fae6acd26e4f3a7e5e760865cf'
    return SiteMap.load(tmp_path, saved['bundle_id'])


def test_legacy_geometry_and_new_connections(published):
    original = yard.generate()
    assert files(original)[0]['bundle_id'] == '2413a126386e7676a925a09756981cdc5128724c46a57b578837acb6872f3cb8'
    model = published.source
    assert not topology(model)['disconnected']
    assert set(published.audit['issues']) == {'static', 'taper_in', 'taper_out'}
    assert model.references['static'] == original.references['static']
    assert all(model.edges[key] == edge for key, edge in original.edges.items())
    with pytest.raises(ValueError, match='借道'):
        published.road_pose(155., 330.)
    graph = published.audit['mapping']
    def walk(direction):
        visited, pending = set(), ['static']
        while pending:
            name = pending.pop()
            if name not in visited:
                visited.add(name)
                pending.extend(graph[name][direction])
        return visited
    assert model.edges.keys() - original.edges.keys() <= walk('successor') & walk('predecessor')
    for name, roads in ROADS.items():
        x, y = ORIGINS[name]
        assert model.references[roads[0]]['points'][0] == [x, y, 0.]
        end = x + (200 if name == 'follow' else 100)
        assert model.references[roads[-1]]['points'][-1] == [end, y, 0.]
        half = 1.5 if name in ('follow', 'traffic', 'traffic2') else 3.
        for key in roads:
            ref = model.references[key]
            assert ref['width']['stations'] == [[0, half, half], [1, half, half]]
            assert ref['geometry'] == 'LineString'
            assert ref['maxspeed'] == 1.5 and ref['direction'] == 108
            assert ref['permissions']['forward'] == dict(
                code=3, borrow_left=False, borrow_right=False, cross_left=False, cross_right=False)


def test_three_routes_native_geometry(published):
    roads = ET.parse(published.bundle.xodr_path)
    lengths = {r.get('name'): float(r.get('length')) for r in roads.findall('road')}
    mapping = published.audit['mapping']
    assert set(mapping['pilot_in']['successor']) == {route[1] for route in ROUTES.values()}
    assert set(mapping['pilot_out']['predecessor']) == {route[-2] for route in ROUTES.values()}
    assert lengths['pilot_in'] == 42 and lengths['pilot_out'] == 15
    for name, length in [('A', 100), ('B', 140), ('C', 180)]:
        route = ROUTES[name]
        assert sum(lengths[key] for key in route) == pytest.approx(length, abs=1e-8)
        for a, b in zip(route, route[1:]):
            assert b in mapping[a]['successor'] and a in mapping[b]['predecessor']
            assert published.source.references[a]['end'] == published.source.references[b]['start']
        for key in route:
            assert published.source.references[key]['width']['projected'] == [3., 3.]


def test_strip_scene_reopen(tmp_path, published):
    userdata = tmp_path / 'desktop/userdata'
    data = userdata / 'data/scenario'
    (data / 'scene').mkdir(parents=True)
    (data / 'hadmap').mkdir()
    index = userdata / 'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with sqlite3.connect(index) as db:
        db.executescript('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,info,label,sets,content,type,traffictype);'
                         'CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content);INSERT INTO scenesets VALUES(1,",");')
    editor = EditorScenes(userdata, tmp_path / 'snapshots')
    shutil.copyfile(published.bundle.xodr_path, data / 'hadmap' / published.name)
    store = MapStore(tmp_path)
    vehicle = yaml.safe_load((Path(__file__).parents[1] / 'vehicle/t100.yaml').read_text())
    for name in ('narrow', 'follow', 'traffic', 'traffic2', 'block'):
        x, y = ORIGINS[name]
        start, goal = (0, 100) if name == 'block' else (10, 190 if name == 'follow' else 90)
        objects = dict(start=dict(kind='start', pose=[x + start, y, 0], road=ROADS[name][0]),
                       goal=dict(kind='goal', pose=[x + goal, y, 0], road=ROADS[name][-1]))
        created = call(store, 'new_scene', 2, name='试跑' + name, objects=objects)
        scene = editor.capture(created['scene_id'])
        site = SiteMap.for_scene(tmp_path, scene.map_path)
        assert site.bundle.identity == published.bundle.identity
        task = scene_task(scene, site, vehicle)
        assert task['start_speed'] == 0 and not task['waypoints']
        for k, obj in objects.items():
            assert task[k + '_pose'] == pytest.approx(obj['pose'], abs=1e-5)
