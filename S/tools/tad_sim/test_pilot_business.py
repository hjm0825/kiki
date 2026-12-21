"""试跑业务输入、地图服务回读及侧方触发。无服务、无发车。"""
import gzip
import json
from pathlib import Path
from types import SimpleNamespace as Obj

import pytest
import yaml

from adapter.editable_world import Owner, Receiver
from adapter.traffic_map import compare, project, dock_input, side_observation
from business_elements import inspect
from pilot_business import build

ROOT = Path(__file__).resolve().parents[3]
SHAPE = yaml.safe_load((ROOT/'S/vehicle/t100.yaml').read_text())['envelope_m']
PLAN = ROOT/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz'


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(PLAN.read_bytes()))['conditions']


def scenario(row):
    layout = build(row,150.,370.)
    assert not layout['barriers']
    draft = layout['draft']
    assert not inspect({}, draft, {'pilot_straight'}, set())['issues']
    return draft


def test_wrong_direction_and_identity(rows):
    for item in [rows[1203], rows[1133], dict(rows[1134],id=rows[1135]['id']),
                 dict(rows[1202],params=rows[1200]['params'])]:
        with pytest.raises(ValueError):
            scenario(item)


@pytest.mark.parametrize('i,d', [(1134,.349),(1135,.350),(1136,.351)])
def test_exact_distance_distinct_from_contour(rows,i,d):
    item = scenario(rows[i])['added']['q24_dock']
    state = Obj(x=190., y=370.01, yaw=0.)
    result = dock_input(item, state, SHAPE)
    assert result['input_m']==d and result['parallel']
    assert result['measured_m']==pytest.approx(d-.01)
    assert set(result['nearest'])=={'左前','左后'}
    state.x = 215.
    result = dock_input(item,state,SHAPE)
    assert not result['parallel'] and result['input_m']==result['measured_m']>4


@pytest.mark.parametrize('i,d,hit', [(1200,2.95,True),(1201,3.,True),(1202,3.05,False)])
def test_pedestrian_readback_and_real_boundary(rows,i,d,hit):
    draft = scenario(rows[i])
    area = draft['added']['q25_area']
    program = dict(elements=draft['added'],events=draft['events'])
    owner = Owner('test',2,SHAPE,[],[],program=program)
    receiver = Receiver('test',2,program,SHAPE)
    def tick(t,x,y):
        state = Obj(x=x,y=y,yaw=0.,speed=1.)
        packet = owner.step(t,state,[],[])
        entities = receiver.accept(t,packet,[],[],state)
        return side_observation(area,state,SHAPE,entities)
    assert tick(0,189.98,370.)['target'] is None
    placed = tick(50,190.03,370.)
    assert placed['target'] and placed['active'] and placed['alongside']
    assert placed['measured_m']==pytest.approx(d)
    assert placed['occupied'] is hit and placed['algorithm_ack'] is None
    assert not tick(100,190.08,369.90)['occupied']
    assert not tick(150,191.5,370.)['alongside']
    assert not tick(200,206.,370.)['active']


@pytest.mark.parametrize('i', [1135,1201,1298])
def test_private_projection_and_wrong_readback(rows,i,tmp_path):
    if i==1298:
        elements = dict(q27_gps=dict(kind='location', mode='gps', points=[[1.,0.],[2.,1.],[1.,1.]]))
    else:
        elements = scenario(rows[i])['added']
    source = tmp_path/'original.json'
    data = json.dumps(dict(features=[dict(properties=dict(id='pilot_straight'),
                                          geometry=dict(type='LineString'))]))
    source.write_text(data)
    assert project(source,tmp_path,elements)==(source,None)
    path,expected = project(source,tmp_path,elements,pilot=True)
    assert path!=source and source.read_text()==data
    road,area = json.loads(path.read_bytes())['features']
    p = area['properties']
    assert p['type']==(11 if i==1298 else 1)
    assert p['category']=={1135:'platform',1201:'obs_check',1298:'location'}[i]
    def tags(props):
        return [Obj(key=k,value=v) for k,v in props.get('selfDefine',{}).items()]
    a = Obj(id=p['id'],name=p['name'],type=p['type'],category=p['category'],other=tags(p),
            points=[Obj(x=x,y=y) for x,y in area['geometry']['coordinates'][0]])
    e = Obj(id='pilot_straight',limit=Obj(other=tags(road['properties'])))
    msg = Obj(nodes=[],areas=[a],edges=[e])
    diff = {}
    compare(msg,expected,{},diff)
    assert not diff
    if i==1135:
        assert e.limit.other[0].value=='platform'
        e.limit.other.clear()
    elif i==1201:
        a.other.clear()
    else:
        a.type = 1
    compare(msg,expected,{},diff)
    assert diff['traffic']
