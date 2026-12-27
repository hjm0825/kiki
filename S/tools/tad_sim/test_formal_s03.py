"""S03 逐条件证据、原生引用和点级路宽反例。"""
from copy import deepcopy
import gzip
import json
from types import SimpleNamespace as NS
from xml.etree import ElementTree as ET

import pytest
import yaml

from first_trace import T100
from formal import digest
from formal_scene import _source, name
from probes.formal_s03_check import check_links, expected, read_native
from probes.formal_s03_road_check import curve_points, reason


@pytest.fixture(scope='module')
def rows():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if r['category']=='S03']


def test_disjoint_and_reused(rows):
    assert len(rows)==390
    assert sum('placement-308' in set(expected(r)) for r in rows)==99
    assert sum('rotated-door-check' in set(expected(r)) for r in rows)==54
    assert sum('meeting-check-4092' in set(expected(r)) for r in rows)==43
    assert all(set(expected(r)) for r in rows)


@pytest.mark.parametrize('bad',['positions','cid','condition','missing','extra','rejected'])
def test_not_interchangeable(rows,bad):
    row = rows[0]
    slots = [634,635,636]
    item = dict(condition=row['id'],positions=slots,cid=digest(row),accepted=True)
    group = {k:deepcopy(item) for k in expected(row)}
    check_links(row,slots,group)
    if bad=='missing':
        group.pop('placement-308')
    elif bad=='extra':
        group['bend-check-21'] = item
    elif bad=='rejected':
        group['placement-308']['accepted'] = False
    else:
        group['placement-308'][bad] = [634,636,635] if bad=='positions' else 'wrong'
    with pytest.raises(ValueError):
        check_links(row,slots,group)


@pytest.mark.parametrize('field,value',[('info','副本'),('mapfile','另一地图'),('traffic','外部交通')])
def test_native_links(rows,monkeypatch,field,value):
    from probes import formal_s03_check as probe
    monkeypatch.setattr(probe,'scene_task',lambda *args:dict(start_pose=[160,370,0],goal_pose=[240,370,0],
                                                              start_speed=0,waypoints=[]))
    monkeypatch.setattr(probe,'traffic_inputs',lambda scene:dict(scene_objects=[],traffic_events=[],traffic_random_seed=55))
    root = ET.Element('simulation')
    for tag,text in [('info',name(rows[0])),('mapfile','../hadmap/a.xodr'),('traffic','traffic.xml')]:
        ET.SubElement(root,tag).text = text
    def parse():
        return read_native(NS(name='a.xodr'),rows[0],yaml.safe_load(T100.read_bytes()),ET.tostring(root),b'')
    parse()
    root.find(field).text = value
    with pytest.raises(ValueError,match='引用'):
        parse()


@pytest.mark.parametrize('field,values',[('llanenum',[]),('rlanenum',[0,1]),('lanewidth',[6]),
                                        ('points',[NS(x=160,y=370),NS(x=float('nan'),y=370)])])
def test_pointwise_not_fallback(field,values):
    limit = NS(name='pilot_straight',lanewidth=6,left_lanenum=0,right_lanenum=0,obstype=0,maxspeed=1.5,direct=3)
    curve = NS(limit=limit,id=limit.name,points=[NS(x=160,y=370),NS(x=161,y=370)],
               lanewidth=[6,6],llanenum=[0,0],rlanenum=[0,0])
    assert curve_points(curve)==2
    setattr(curve,field,values)
    with pytest.raises(ValueError):
        curve_points(curve)


def test_invalid_not_missing():
    assert reason(NS(road_width_valid=False,failure_reason=''),'width')=='无效 · 未给出原因'
    assert reason(NS(map_element_valid=False,map_element_failure_reason='bad'),'map')=='无效 · bad'
