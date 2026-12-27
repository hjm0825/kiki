"""同一侧墙仅在冻结分割面连接，外部碰撞和接触仍有效。"""
import gzip
import json

import pytest

from adapter.adapter_core import Pose2D, oriented_box_corners
from adapter.visibility import View
from first_cases import observation
from formal_scene import _source
from formal_taper import matches, pieces
from formal_wall_profile import blocks, margins, partition, scan, sweep


@pytest.fixture(scope='module')
def cases():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if matches(r)]


@pytest.mark.parametrize('change', ['order','mirror','trim','overlap','missing','replace','cross'])
def test_no_general_overlap_exception(cases,change):
    row = cases[4]
    walls = pieces(row)
    p = walls['left']
    if change=='order': p.reverse()
    if change=='mirror': walls['right']=p
    if change=='trim': p[0][1]=(p[0][1][0]-.00001,p[0][1][1])
    if change=='overlap': p[1][0]=(p[1][0][0]-.01,p[1][0][1])
    if change=='missing': p.pop()
    if change=='replace': p[1][1]=p[1][2]
    if change=='cross': p[0][1],p[0][2]=p[0][2],p[0][1]
    with pytest.raises(ValueError):
        partition(row,walls)


def test_shared_face_catches_other_objects_but_clearance_is_not_a_collision(cases):
    row = cases[0]
    parts = blocks(row)
    assert row['params']['transition_m']==0
    for side,sign in (('left',1),('right',-1)):
        touching = oriented_box_corners(60.,sign*.79,0.,.01,.01)
        clear = oriented_box_corners(60.,sign*.78999,0.,.01,.01)
        assert margins(parts,touching)[side]==0.
        assert margins(parts,clear)[side]==pytest.approx(.00001)
    hit = sweep(parts,Pose2D(59.9,0.,0.),Pose2D(60.,0.,0.),
                dict(front=1.,rear=.3,left=.81,right=.7))
    assert hit['left']['contacts'] and not hit['right']['contacts']
    assert hit['right']['lower_m']==pytest.approx(.1)


def test_full_straight_wall_and_real_occlusion(cases):
    row = cases[3]
    view = View(observation())
    p = blocks(row)
    assert not scan(p,view,Pose2D(10.,0.,0.))['visible']
    sample = scan(p,view,Pose2D(49.,0.,0.))
    assert {v['side'] for v in sample['visible']}=={'left','right'}
    assert sample['cloud_points'] and sample['occupied'] and sample['unknown']
    assert any(0<v['fraction']<.999 for v in sample['visible'])
    with pytest.raises(ValueError):
        scan(p,View(dict(observation(),occlusion=False)),Pose2D(49.,0.,0.))
