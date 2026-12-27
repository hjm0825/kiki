"""冻结弧形和 S 弯，检查径向余量只来自有限的扇区。"""
import gzip
import json
import math

import pytest
import yaml

from adapter.adapter_core import Pose2D, map_to_base
from adapter.editable_world import ego_box
from first_trace import T100
from formal_bend import Arc, arcs, centered, matches
from formal_scene import _source
from probes.formal_bend_check import export_probe


SHAPE=yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


def test_exact_quarter_turns_and_continuous_both_walls(rows):
    base=Pose2D(141.,310.,.81)
    seen=set()
    for row in rows:
        if not matches(row):
            continue
        parts=arcs(row,base)
        r,w=parts[0].radius,parts[0].width
        turns=tuple(a.sign for a in parts)
        seen.add((r,w,turns))
        end=parts[-1].pose(math.pi/2)
        assert map_to_base((end.x,end.y),base)==pytest.approx((r*len(parts),r*len(parts)*turns[0]))
        assert end.yaw==pytest.approx(base.yaw+sum(turns)*math.pi/2)
        if len(parts)==2:
            a,b=parts
            for offset in (-w/2,0.,w/2):
                p=a.pose(math.pi/2,offset)
                q=b.pose(0.,offset)
                assert (p.x,p.y,p.yaw)==pytest.approx((q.x,q.y,q.yaw))
                # 从连接点前后各取一点，用两条割线独立验切向。
                prev=a.pose(math.pi/2-1.e-5,offset)
                nxt=b.pose(1.e-5,offset)
                for m,n in ((prev,p),(p,nxt)):
                    assert math.atan2(n.y-m.y,n.x-m.x)==pytest.approx(p.yaw,abs=6.e-6)
        for a in parts:
            centered(a,SHAPE)
    assert seen=={(r,w,t) for r in (4,6,8,10,15,20) for w in (1.6,1.8,2.,2.2,2.4)
                  for t in ((-1,),(1,),(-1,1),(1,-1))}


def test_drift_cannot_be_selected(rows):
    ref=next(r for r in rows if r['clause']=='Q21.7')
    for p in (dict(radius_m=4.1),dict(tangent_link_m=.1),dict(turns_deg=[-90,-90]),
              dict(preset_narrow=True),dict(inner_m=3.1)):
        with pytest.raises(ValueError):
            arcs(dict(ref,params=dict(ref['params'],**p)))
    with pytest.raises(ValueError):
        arcs(next(r for r in rows if r['clause']=='Q21.8'))


@pytest.mark.parametrize('r,mm',[(4,-139),(6,-47),(8,4),(10,37),(15,82),(20,106)])
def test_asymmetry_and_finite_arc(r,mm):
    start=Pose2D(0.,0.,0.)
    left=Arc(start,1,r,1.8)
    right=Arc(start,-1,r,1.8)
    a,b=[centered(arc,SHAPE) for arc in (left,right)]
    assert a['outer_m']>b['outer_m'] and a['inner_m']<b['inner_m']
    assert round(b['outer_m']*1000)==mm
    assert left.measure(ego_box(Pose2D(-2.,0.,0.),SHAPE)) is None
    assert left.measure(ego_box(Pose2D(r,r+1.,math.pi/2),SHAPE)) is None
    assert left.measure(ego_box(start,SHAPE))['inner_m']==pytest.approx(.9-SHAPE['left'])
    inside=left.measure(ego_box(left.pose(math.pi/4,.1),SHAPE))
    assert inside['inner_m']==pytest.approx(a['inner_m']-.1)
    assert inside['outer_m']>a['outer_m']


def test_nearest_wall_may_touch_between_corners():
    turn=Arc(Pose2D(0.,0.,0.),1,4.,2.)
    poly=[(1.,1.),(3.,3.),(3.1,2.9),(1.1,.9)]
    margin=turn.measure(poly)
    assert min(math.hypot(x,4-y) for x,y in poly)>3.
    assert margin['inner_m']==pytest.approx(math.sqrt(8)-3.)
    assert margin['outer_m']>0


def test_export_does_not_establish_circular_geometry():
    p=export_probe(8.)
    assert p['xodr_samples']==1001
    assert p['radial_max_m']==pytest.approx(.00218024,abs=1.e-7)
    assert p['exported_m']!=pytest.approx(p['analytic_m'],abs=1.e-5)
