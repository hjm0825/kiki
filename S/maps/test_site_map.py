from xml.etree import ElementTree as ET

import pytest

from business_map import BusinessMap, canonical
from replay_map import site_view
from site_map import SiteMap, bounds, graph_diff
from test_business_map import road


def test_same_name_and_native_digest(tmp_path):
    versions = []
    for i in (1, 2):
        src = tmp_path/str(i)/'map.json'
        src.parent.mkdir()
        src.write_bytes(canonical(road(maxspeed=i)))
        model = BusinessMap.read(src)
        site = SiteMap.publish(tmp_path, model)
        native = tmp_path/site.name
        native.write_bytes(site.bundle.xodr_path.read_bytes())
        assert SiteMap.for_scene(tmp_path, native).bundle.identity == site.bundle.identity
        assert site.bundle.effective_path.read_bytes() == src.read_bytes()
        assert site_view(site).wgs84(10.,0.) == site.wgs84(10.,0.)
        assert site.xy(*site.wgs84(10.,0.)) == pytest.approx((10.,0.), abs=.000001)
        assert site.road_pose(2., 4.49, 3.14) == (2.,4.49,0.)
        with pytest.raises(ValueError, match='范围外'):
            site.road_pose(2., -1.51)
        versions.append(site)
    a, b = versions
    assert a.name != b.name and a.bundle.identity != b.bundle.identity
    assert SiteMap.load(tmp_path, a.bundle.identity).source.references['road']['maxspeed'] == 1
    with pytest.raises(ValueError, match='不一致'):
        SiteMap.load(tmp_path, a.bundle.identity, b.bundle.xodr_path)
    a.bundle.effective_path.write_bytes(b.bundle.effective_path.read_bytes())
    with pytest.raises(ValueError, match='摘要'):
        SiteMap.load(tmp_path, a.bundle.identity)
    with pytest.raises(ValueError, match='编号'):
        SiteMap.load(tmp_path, '../sites')


def test_taper_and_topology(tmp_path):
    from probes.roads_probe import fixture
    site = SiteMap.publish(tmp_path, fixture())
    root = ET.parse(site.bundle.xodr_path)
    assert len(root.findall('road')) == 6
    connects = root.findall('junction/connection')
    assert len(connects) == 2
    assert {row.attrib['incomingRoad'] for row in connects} == {'1'}
    assert {row.attrib['connectingRoad'] for row in connects} == {'3','6'}
    assert all(row.find('laneLink').attrib == {'from':'-2','to':'-1'} for row in connects)
    assert root.find("road[@name='left']/planView/geometry/paramPoly3") is not None
    lane = root.find("road[@name='taper']/lanes/laneSection/right/lane/width")
    assert float(lane.get('a')) == 3 and float(lane.get('b')) == pytest.approx(.04)
    assert bounds(site.source.references['taper']['width']['stations'],.5) == (2.,2.)
    assert 'taper' in site.audit['issues']
    with pytest.raises(ValueError, match='GP'):
        site.road_pose(25,40)
    assert site.road_pose(5,0) == (5,0,0.)


def test_bend_projection():
    from site_map import curve_error
    points=[[0,0,0],[1,1,0],[2,0,0]]
    assert curve_error(points, [[0,0,0],[.2,.2,0],[1,1,0],[2,0,0]])<1e-9
    assert curve_error(points, [points[0],points[-1]])==1.
    assert curve_error(points[::-1],points)==2.
    with pytest.raises(ValueError):
        curve_error(points, [points[0],points[0]])


def test_diff_missing_identity_and_wrong_width():
    model = BusinessMap(canonical(road()))
    msg = dict(nodes=model.nodes, edges=[dict(id='road',start='a',end='b',width=3.,roadwidth=0,
                                              speed=1.5,obstype=0,direction=108,left=1,right=0)])
    assert graph_diff(model,msg) == {}
    msg['edges'][0]['left'] = 0
    assert graph_diff(model,msg) == {'road':['left']}
    msg['edges'][0]['id'] = 'new'
    assert set(graph_diff(model,msg)) == {'road','new'}
