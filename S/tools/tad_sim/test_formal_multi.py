"""Q20 首次入域、实际感知和转发分开，近距部位和间隙不得由后轴坐标推断。"""
from copy import deepcopy
import gzip
import json
import math

import pytest

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box,box
from adapter.visibility import View
from first_cases import observation
from formal_multi import Passage,arrangement,nearest
from formal_scene import _source,inputs

SHAPE=dict(front=2.,rear=1.,left=.75,right=.75)


@pytest.fixture(scope='module')
def cases():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if r['category']=='S02']


def test_geometry_is_from_actual_edges(cases):
    assert len(cases)==121
    records=[(r['clause'],arrangement(r,inputs(r)['barriers'])) for r in cases]
    assert [d['longitudinal_m'][0] for q,d in records if q=='Q20.1']==list(range(1,31))
    assert [d['contour_m'][0] for q,d in records if q=='Q20.2']==pytest.approx(
        [math.hypot(1,i) for i in range(31)])
    for q,d in records:
        if q=='Q20.5':
            assert d['middle_m']+sum(d['outside_m'])==pytest.approx(3)
        if q=='Q20.6':
            assert d['initial'][1]['y']==[-1.5,4.5]
        if q=='Q20.7':
            assert len(d['initial'])==1 and d['pending_add']['lane']=='左'


@pytest.mark.parametrize('bad',['move','time','order','row'])
def test_not_a_similar_case(cases,bad):
    row=deepcopy(cases[0])
    entries=inputs(row)['barriers']
    if bad=='move':
        entries[1]['command']['x']+=.001
    elif bad=='time':
        entries[1]['at_ms']=50
    elif bad=='order':
        entries.reverse()
    else:
        row['params']['gaps_m']=[99]
    with pytest.raises(ValueError):
        arrangement(row,entries)


def obj(n,x,y=330):
    return dict(id=n,created_ms=0,x=x,y=y,width=2,length=2,yaw=0,height=1,kind='static',speed=0,source='S')


def frame(ms,targets,visible,x=145.,y=330.):
    return dict(sim_ms=ms,x=x,y=y,yaw=0.,speed=0.,objects=targets,
                observation=dict(sample_ms=ms,delivered_ms=ms,mode='ideal',override=None,
                                 capture=dict(ms=ms,ids=visible,missed=[],false_ids=[],offsets_m={})))


def test_out_of_range_occluded_and_forwarded_are_different():
    targets=[obj(1,167),obj(2,170),obj(3,171)]
    seen,*_=View(observation()).observe(Pose2D(145,330,0),targets)
    assert [o['id'] for o in seen]==[1]
    p=Passage(SHAPE,observation())
    p.sample(frame(0,targets,[1]))
    p.sample(frame(50,targets,[1]))
    p.forwarded(50,0,['1'],dict(sequence=71))
    r=p.finish()['objects']
    assert [a['status'] for a in r.values()]==['已转发','在视野内未观测','未进入视野']
    assert r['1']['visible'][0]['first_ms']==0 and r['1']['forwarded']['ms']==50
    assert r['2']['not_seen_in_view_frames']==2 and not r['3']['in_view']
    assert r['1']['closest']['distance_m']==pytest.approx(19.)


def test_visibility_does_not_prove_forwarding():
    p=Passage(SHAPE,observation())
    p.sample(frame(0,[obj(1,150),obj(2,170)],[1]))
    assert p.finish()['objects']['1']['status']=='已观测未见转发'
    for ms,ids in [(0,['2']),(50,['1']),(0,[])]:
        with pytest.raises(ValueError):
            p.forwarded(0,ms,ids,{})


@pytest.mark.parametrize('error',['changed','missing','duplicate','wrong_ids','out_of_range','clock','override'])
def test_frames_cannot_drift(error):
    p=Passage(SHAPE,observation())
    p.sample(frame(0,[obj(1,150),obj(2,172)],[1]))
    f=frame(50,[obj(1,150),obj(2,172)],[1])
    if error=='changed':
        f['objects'][0]['width']+=.01
    elif error=='missing':
        f['objects'].pop()
    elif error=='duplicate':
        f['objects'].append(f['objects'][1])
    elif error=='clock':
        f['observation']['capture']['ms']=0
    elif error=='override':
        f['observation']['override']=True
    else:
        f['observation']['capture']['ids'].append(2 if error=='out_of_range' else 3)
    with pytest.raises(ValueError):
        p.sample(f)


def test_side_and_passage_need_full_contour():
    p=Passage(SHAPE,observation())
    for i in range(61):
        p.sample(frame(i*50,[obj(1,147),obj(2,147,334)],[1,2],x=145.+.1*i,y=332.))
    r=p.finish()
    a,b=r['objects'].values()
    assert [v['sections'][0]['side'] for v in (a,b)]==['左侧','右侧']
    assert a['passed_ms']==b['passed_ms']==2050
    assert a['closest']['distance_m']==b['closest']['distance_m']==pytest.approx(.25)
    assert '右侧' in a['closest']['faces'] and '左侧' in b['closest']['faces']
    assert r['first_full_return'] is None and len(r['left_lane_visits'])==1


def test_nearest_uses_rotated_body_and_keeps_contact_distinct():
    poly=ego_box(Pose2D(0,0,math.pi/2),SHAPE)
    target=box(obj(1,0,5))
    close=nearest(poly,target)
    assert close['distance_m']==pytest.approx(2) and '车头' in close['faces']
    assert all(pair['body'][1]==pytest.approx(2.) for pair in close['points'])
    assert nearest(poly,box(obj(1,0,1)))==dict(distance_m=0.,faces=[],points=[])
