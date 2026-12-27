"""Q21.15 真值、单侧漏检和消息边界。"""
from copy import deepcopy
import gzip
import json

import pytest

from formal_scene import _source
from formal_wall_gap import ORIGIN, check_side, inputs, matches, quantities
from probes.formal_wall_gap_check import aligned


@pytest.fixture(scope='module')
def rows():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if matches(r)]


def test_true_opening_is_not_a_sensor_event(rows):
    assert len(rows)==20
    for row in rows:
        script = inputs(row)
        p = row['params']
        if 'hole_length_m' in p:
            assert not script['draft'] and len(script['barriers'])==3
            continue
        assert len(script['barriers'])==2
        event, = script['draft']['events'].values()
        assert event['condition']['type']=='line'
        assert [x-ORIGIN[0] for x,y in event['condition']['points']]==[50.,50.]
        command = event['actions']['drop']['command']
        assert command['action']=='perturb' and command['values']=={'miss_rate':1.}
        assert command['frames']==p['drop_frames'] and command['frames']/20==p['drop_s']
        assert command['target_id']==2**30+(1 if p['side']=='左' else 2)


@pytest.mark.parametrize('key,value',[('side','左'),('drop_frames',21),('continuous_walls',False),('hz',19)])
def test_archival_identity_is_exact(rows,key,value):
    changed = deepcopy(rows[-1])
    changed['params'][key]=value
    with pytest.raises(ValueError):
        inputs(changed)


def synthetic():
    o = dict(kind='static',x=200.,y=368.,length=30.,width=2.,yaw=0.,id=1)
    obs = dict(capture=dict(ids=[1],ms=50),objects=[o],occupied=4,unknown=3,cloud_points=2)
    parsed = dict(sample=50,delivered=50,pose=dict(y=370.,yaw=0.),expired=False,
                  objects=[dict(o,prediction=[[200.,368.] for _ in range(101)])],
                  grid=dict(width=600,height=400,resolution=.05,origin=[-5.,-10.,0.],
                            spans=[[105600,105604,100],[132000,132003,-1]]),
                  cloud=[(1.,-2.),(2.,-1.)])
    return parsed,obs


def test_dropped_side_is_unknown_and_other_side_keeps_observing():
    data,obs = synthetic()
    g = quantities(data,obs,50,370.)
    assert g['右']==dict(ids=[1],prediction=101,cloud=2,occupied=4,unknown=0)
    assert g['左']==dict(ids=[],prediction=0,cloud=0,occupied=0,unknown=3)
    check_side(g,'左',True)
    with pytest.raises(ValueError):
        check_side(g,'右',True)
    with pytest.raises(ValueError):
        check_side(g,'左',False)


@pytest.mark.parametrize('mode',['stale','ids','prediction','cloud','span','overlap','shift','grid','free'])
def test_bad_inputs_cannot_be_reported_as_successful_misses(mode):
    data,obs = synthetic()
    if mode=='stale': data['delivered']=100
    if mode=='ids': obs['capture']['ids']=[2]
    if mode=='prediction': data['objects'][0]['prediction'][-1][1]=368.01
    if mode=='cloud': data['cloud'][1]=(1.,1.)
    if mode=='span': data['grid']['spans'][1][0]=131999
    if mode=='overlap': data['grid']['spans'][1]=[105602,105605,-1]
    if mode=='shift': data['objects'][0]['width']=1.5
    if mode=='grid': data['grid']['spans'][0]=[130000,130004,100]
    if mode=='free':
        data['grid']['spans'].pop()
        obs['unknown']=0
    with pytest.raises(ValueError):
        check_side(quantities(data,obs,50,370.),'左',True)


def test_compare_only_ignores_skipped_alignment_bytes():
    a = b'\x00\x01\x00\x00abcdef'
    b = b'\x00\x01\x00\x00abCdef'
    assert aligned(a,b,{6})[1]==1
    assert aligned(a,a,{6})[0]==aligned(b,b,{6})[0]
    for other,skip in ((b,set()),(b,{5}), (b,{1,6}), (b+b'0',{6})):
        with pytest.raises(ValueError):
            aligned(a,other,skip)


def test_opposite_half_same_counts_but_different_content():
    from formal_wall_gap import channel_signature
    current = synthetic()[0]
    for channel in ('cloud','objects','grid'):
        altered = deepcopy(current)
        if channel=='cloud': altered['cloud'][0]=(1.002,-2.)
        if channel=='objects': altered['objects'][0]['prediction'][2][0]-=.0001
        if channel=='grid': altered['grid']['spans'][0]=[105601,105605,100]
        assert channel_signature(altered,'右')!=channel_signature(current,'右')
        assert channel_signature(altered,'左')==channel_signature(current,'左')
