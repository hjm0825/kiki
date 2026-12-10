"""Regression tests against the actual downtown map supplied with TAD Sim 1.0.0."""
from collections import defaultdict
import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from city_map import CityMap, WIDTH_POLICY


SOURCE = (Path(__file__).resolve().parents[1] / 'vendor/tadsim-1.0.0/opt/tadsim/resources/app'
          / 'scenario/hadmap/sim_map_downtown_001.xodr')


@pytest.fixture(scope='module')
def city(tmp_path_factory):
    return CityMap.open(SOURCE, tmp_path_factory.mktemp('downtown-bundle'))


def test_world_frame_and_road_direction(city):
    # Centre of lane -1, 39 m from the start of road 6053, evaluated from its straight primitive.
    x, y = 27826.762770372858, 26818.676932370152
    geo = (-30.5602454564372, 51.17364994692736)
    assert city.xy(*geo) == pytest.approx((x,y), abs=0.001)
    assert city.wgs84(x,y) == pytest.approx(geo, abs=1.e-9)
    assert city.road_pose(x,y)[2] == pytest.approx(-2.9454351321984644, abs=0.002)
    with pytest.raises(ValueError):
        city.road_pose(x, y, 0)
    with pytest.raises(ValueError):
        city.road_pose(0, 0)


def test_junction_30_edges_have_only_source_topology(city):
    graph = json.loads(city.bundle.effective_path.read_bytes())
    audit = json.loads((city.directory/'connections.json').read_bytes())
    xml = ElementTree.parse(SOURCE)
    expected = set()
    for connection in xml.findall("junction[@id='30']/connection"):
        road_id = connection.get('connectingRoad')
        connector = xml.find(f"road[@id='{road_id}'][@junction='30']")
        for link in connection.findall('laneLink'):
            next_lane = connector.find(f".//lane[@id='{link.get('to')}']/link/successor").get('id')
            expected.add((connection.get('incomingRoad'), link.get('from'), road_id,
                          connector.find('link/successor').get('elementId'), next_lane))
    observed = [a for a in audit['accepted'] if a['junction'] == '30']
    assert len(observed) == len(expected) == 12
    assert {(a['incoming'],a['from'],a['connector'],a['outgoing'],a['outgoing_lane']) for a in observed} == expected
    assert all(a['source_width_m'] == 0.1 and a['width_source'] == WIDTH_POLICY for a in observed)
    assert all(a['simulation_width_m'] == pytest.approx(3.2) for a in observed)
    assert all(a['junction'] != '30' for a in audit['rejected'])

    legs = defaultdict(list)
    for feature in graph['features']:
        p = feature['properties']
        if p.get('xodr_lane','').startswith('30/'):
            legs[p['xodr_lane']].append(p)
    # Neither a shared grid cell nor a geometric intersection creates a graph vertex
    # between the interior of two turning paths.
    interior = set()
    for incoming, from_lane, connector, outgoing, to_lane in expected:
        segments = legs[f'30/{connector}/-1']
        assert segments[0]['startid'] == f'-1/{incoming}/{from_lane}@out'
        assert segments[-1]['endid'] == f'-1/{outgoing}/{to_lane}@in'
        for first, second in zip(segments, segments[1:]):
            assert first['endid'] == second['startid']
            assert first['endid'] not in interior
            interior.add(first['endid'])
        assert all(p['direct'] == 108 for p in segments)


def test_generated_map_is_reused_and_verified(city, tmp_path):
    assert city.snapshot_fields['junction_width_policy'] == WIDTH_POLICY
    original = city.bundle.effective_path.stat()
    same = CityMap.open(SOURCE, city.directory.parent)
    assert same.bundle.identity == city.bundle.identity
    assert same.bundle.effective_path.stat().st_mtime_ns == original.st_mtime_ns
    # Verify corrupt caches are detected even when the original asset is still valid.
    victim = tmp_path / city.bundle.identity
    victim.mkdir()
    for path in city.directory.iterdir():
        if path.name == 'effective.json':
            (victim/path.name).write_text('{}')
        else:
            (victim/path.name).symlink_to(path)
    with pytest.raises(ValueError, match='内容已变更'):
        CityMap.open(SOURCE, tmp_path)
