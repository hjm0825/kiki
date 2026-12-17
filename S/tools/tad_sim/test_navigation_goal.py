from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from native_scene import lonlat, materialize, scene_task


class TestMap:
    @staticmethod
    def xy(lon, lat):
        return lon, lat

    @staticmethod
    def road_pose(x, y, yaw=0.0):
        return x, y, yaw


def test_goal_equal_to_waypoint_keeps_source_and_marks_index(tmp_path):
    src=Path(__file__).parent/'desktop/scenes/横车穿行.sim'
    path=tmp_path/'start.sim'
    doc=ET.parse(src)
    for ego in (doc.find('planner'),doc.find('planner/egolist/egoinfo')):
        route=ego.find('route')
        ego.find('InputPath').set('points',';'.join([route.get('start'),route.get('end'),route.get('end')]))
    doc.write(path,encoding='utf-8')
    before=path.read_bytes()
    result=scene_task(SimpleNamespace(scenario_path=path,name='重合'),TestMap(),
                      {'kinematics':{'maximum_speed_mps':3.}})
    assert result['coincident_goal_waypoints']==[0]
    assert result['waypoints']==[result['goal_pose']]
    assert path.read_bytes()==before


@pytest.mark.parametrize('has_end', [False, True])
def test_confirmed_goal_survives_materialization_and_rerun(tmp_path, has_end):
    root = tmp_path / 'captured'
    folder = root / 'scene'
    folder.mkdir(parents=True)
    path = folder / '城区.sim'
    src = Path(__file__).parent / 'desktop/scenes/横车穿行.sim'
    doc = ET.parse(src)
    middle = '-30.5602,51.1736,0'
    for ego in (doc.find('planner'), doc.find('planner/egolist/egoinfo')):
        route = ego.find('route')
        points = [route.get('start'), middle]
        if has_end:
            points.append(route.get('end'))
        else:
            del route.attrib['end']
        ego.find('InputPath').set('points', ';'.join(points))
    doc.write(path, encoding='utf-8')
    original = path.read_bytes()
    scene = SimpleNamespace(root=root, scenario_path=path, name='城区')
    goal = [-30.561, 51.1735]
    vehicle = {'kinematics': {'maximum_speed_mps': 3.0}}
    snapshot = scene_task(scene, TestMap(), vehicle, goal)
    assert snapshot['goal_wgs84'] == goal
    assert snapshot['goal_pose'][:2] == tuple(goal)
    assert list(snapshot['waypoints'][0][:2]) == lonlat(middle)
    for token in ['navigation', 'rerun']:
        copy = materialize(scene, tmp_path / token, {'snapshot': snapshot})
        xml = ET.parse(copy)
        for ego in (xml.find('planner'), xml.find('planner/egolist/egoinfo')):
            assert lonlat(ego.find('route').get('end')) == goal
            points = ego.find('InputPath').get('points').split(';')
            assert points[-2] == middle and lonlat(points[-1]) == goal
        assert path.read_bytes() == original


def test_native_weather_copy(tmp_path):
    import hashlib
    from adapter.weather import factory
    root = tmp_path/'source'
    folder = root/'scene'
    folder.mkdir(parents=True)
    path = folder/'example.sim'
    doc = ET.parse(Path(__file__).parent/'desktop/scenes/横车穿行.sim')
    ET.SubElement(doc.getroot(),'environment').text='s-weather.xml'
    doc.write(path,encoding='utf-8')
    source = folder/'s-weather.xml'
    source.write_bytes(b'<original/>')
    scene = SimpleNamespace(root=root,scenario_path=path)
    weather = factory()
    manifest = dict(snapshot={},binding=dict(weather=weather))
    original = materialize(scene,tmp_path/'keep',manifest)
    assert manifest['weather_source']=='original'
    assert ET.parse(original).findtext('environment')==source.name
    weather['effects']['algorithm']=True
    with pytest.raises(ValueError,match='仅覆盖运行副本'):
        materialize(scene,tmp_path/'conflict',manifest)
    weather['override_file']=True
    copy = materialize(scene,tmp_path/'override',manifest)
    assert manifest['original_weather']['sha256']==hashlib.sha256(b'<original/>').hexdigest()
    assert source.read_bytes()==(copy.parent/source.name).read_bytes()==b'<original/>'
    assert ET.parse(path).findtext('environment')==source.name
    assert ET.parse(copy.parent/ET.parse(copy).findtext('environment')).find('.//Fog').get('visualRange')=='30000.0'
