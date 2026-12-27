import gzip
import json

import pytest

from adapter.editable_world import object_id
from formal_follow import inputs
from formal_follow_review import separation,compare
from formal_scene import _source


@pytest.fixture(scope='module')
def row():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions'][601]


def frames(row,y=400.,speed=.5):
    cmd = inputs(row)['draft']['events']['q22_follow']['actions']['spawn']['command']
    for t in range(0,90001,50):
        actor = dict(cmd,id=object_id(cmd),source='S',created_ms=0,source_ms=t,x=cmd['x']+t*.001*cmd['speed'])
        yield dict(objects=[actor],sim_ms=t,failed='',arrived=False,collision=False,task_start_ms=0,
                   x=160.+speed*t*.001,y=y,yaw=0.)


def test_bound_conservative(row):
    info = separation(frames(row),row)
    assert info['intervals']==1800
    assert info['front_lower_m']==pytest.approx(row['params']['gap_m']-.025)
    assert info['road_lower_m']>0
    assert separation(frames(row,y=401.),row)['road_lower_m']<0
    assert separation(frames(row,speed=1.),row)['front_lower_m']<0


def test_no_extrapolation_on_gap_or_actor_swap(row):
    first = next(frames(row))
    with pytest.raises(ValueError):
        separation([first],row)
    first['objects'][0]['created_ms']=50
    with pytest.raises(ValueError,match='匀速前车'):
        separation([first],row)


@pytest.mark.parametrize('front,road',[(0,1),(2,-.01)])
def test_nonpositive_bound_needs_review(front,road):
    raw = {str(i):{} for i in range(32)}
    raw['collision']=dict(value=0)
    with pytest.raises(ValueError,match='逐段复查'):
        compare(raw,dict(front_lower_m=front,road_lower_m=road),dict(metrics=raw))
