"""Q21.3、Q21.4 的旋转方向、净宽、端面和整车参考位姿。"""
from copy import deepcopy
import gzip
import json
import math

import pytest
import yaml

from adapter.editable_world import box
from adapter.visibility import View
from first_cases import observation
from first_trace import T100
import formal_door as door
import formal_narrow as straight
from probes.formal_placement import exercise

SHAPE=yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.fixture(scope='module')
def cases():
    return json.loads(gzip.decompress(door._source().read_bytes()))['conditions']


def select(cases,deg,offset=0):
    return next(r for r in cases if door.matches(r) and r['params']['yaw_deg']==deg
                and r['params']['offset_m']==offset)


def test_exact_coverage_mirroring_and_placement(cases):
    x,y=door.ORIGIN
    selected=[r for r in cases if door.matches(r)]
    expected={(d,0) for d in range(-45,46,5) if d}
    expected|={(d,o/2) for d in range(-45,46,15) if d for o in range(-3,4) if o}
    assert len(selected)==54 and {(r['params']['yaw_deg'],r['params']['offset_m']) for r in selected}==expected
    seen={}
    for row in selected:
        assert not straight.matches(row)
        cfg=door.inputs(row)
        entries=cfg['barriers']
        assert cfg['draft']=={} and exercise(entries,[x+10,y,0],SHAPE)['accepted']
        res=door.measure(row,entries,SHAPE)
        assert res['widths_m']==pytest.approx([1.8,1.8])
        assert res['straight_gap_m']==pytest.approx(row['params']['straight_gap_m'],abs=.000000501)
        deg,off=row['params']['yaw_deg'],row['params']['offset_m']
        seen[(deg,off)]=[sorted((round(px-x,7),round(py-y,7)) for px,py in box(a['command'])) for a in entries]
        for side,pts in zip((1,-1),seen[(deg,off)]):
            assert sum(side*py>=3-1.e-6 for px,py in pts)==2
    for (deg,off),angles in seen.items():
        assert angles==[sorted((px,-py) for px,py in pts) for pts in reversed(seen[(-deg,-off)])]


@pytest.mark.parametrize('angle,common,straight_space',[(15,1.480,True),(-15,1.480,True),(20,1.349,False),
                                                     (-20,1.349,False),(45,.566,False)])
def test_common_width_does_not_predict_trajectory(cases,angle,common,straight_space):
    row=select(cases,angle)
    result=door.measure(row,door.inputs(row)['barriers'],SHAPE)
    assert result['straight_gap_m']==pytest.approx(common,abs=.00051)
    assert (result['straight_space_m']>=0)==straight_space
    assert min(result['centered_reference']['road_margin_m'])>0


def test_reference_pose_front_corner_uses_asymmetric_body(cases):
    for angle,offset,index,edge in [(45,1.5,0,'left'),(-45,-1.5,1,'right')]:
        row=select(cases,angle,offset)
        result=door.measure(row,door.inputs(row)['barriers'],SHAPE)
        ref=result['centered_reference']
        assert ref['wall_clearance_m']==pytest.approx([.9-SHAPE['left'],.9-SHAPE['right']])
        assert ref['road_margin_m'][index]==pytest.approx(1.5-(SHAPE['front']+SHAPE[edge])/math.sqrt(2))
        assert ref['road_margin_m'][index]<0


@pytest.mark.parametrize('delta',[.01,-.01])
def test_reject_extra_and_missing_tail_even_with_correct_inner_faces(cases,delta):
    row=select(cases,-30,1)
    entries=door.inputs(row)['barriers']
    cmd=entries[0]['command']
    cmd['width']+=delta
    cmd['x']-=delta/2*math.sin(cmd['yaw'])
    cmd['y']+=delta/2*math.cos(cmd['yaw'])
    with pytest.raises(ValueError,match='外端'):
        door.measure(row,entries,SHAPE)


@pytest.mark.parametrize('key,delta',[('id',1),('yaw',.001),('x',.02),('y',-.1),('length',-.1),('height',.5)])
def test_reject_modified_wall(cases,key,delta):
    row=select(cases,30,-1.5)
    entries=door.inputs(row)['barriers']
    entries[0]['command'][key]+=delta
    with pytest.raises(ValueError):
        door.measure(row,entries,SHAPE)


def test_identity_does_not_expand(cases):
    orig=select(cases,30,-1.5)
    bad=deepcopy(orig)
    bad['params']['offset_m']=1.5
    for out in (bad,dict(orig,seed=56),next(v for v in cases if v['clause']=='Q21.2')):
        assert not door.matches(out)
        with pytest.raises(ValueError):
            door.inputs(out)


def test_uses_real_visibility_not_truth(cases):
    row=select(cases,45,1.5)
    entries=door.inputs(row)['barriers']
    cfg=observation()
    view=View(cfg)
    assert not straight.survey_barriers(entries,view,10)['visible']
    assert straight.survey_barriers(entries,view,38)['occupied']>0
    assert not straight.survey_barriers(entries,view,90)['visible']
    with pytest.raises(ValueError,match='视域'):
        straight.survey_barriers(entries,View(dict(cfg,mode='truth')),90)
