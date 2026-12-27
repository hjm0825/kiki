import json
from copy import deepcopy

import pytest

from formal_pose_event import PoseEvent,source
from formal_native_inputs import frozen_car
from probes.formal_pose_event_check import pair,stream,exercise
from test_formal_s03_scene import rows


@pytest.fixture(scope='module')
def shape():
    return frozen_car()['envelope_m']


def chosen(rows,clause):
    return next(r for r in rows if r['clause']==clause and r['params'].get('pedestrian',True))


@pytest.mark.parametrize('clause',['Q21.9','Q21.16'])
def test_frame_and_binding(clause,rows,shape):
    row = chosen(rows,clause)
    cfg = source(row,shape)
    event = PoseEvent(row,shape,cfg)
    t,p = next(stream(row,shape,.04))
    with pytest.raises(ValueError):
        event.feed(50,p)
    event.feed(t,p)
    with pytest.raises(ValueError):
        event.feed(t,p)
    with pytest.raises(ValueError):
        event.step(0,dict(ego=dict(x=p.x+.05,y=p.y,speed=1.)),None)
    bad = deepcopy(cfg)
    bad['draft']['events'].clear()
    with pytest.raises(ValueError):
        PoseEvent(row,shape,bad)


@pytest.mark.parametrize('clause',['Q21.9','Q21.16'])
def test_different_heading_rejected(clause,rows,shape):
    row = chosen(rows,clause)
    world,sdk,wanted = pair(row,shape)
    for t,p in stream(row,shape,.04):
        world.runner.feed(t,p)
        packet = json.loads(json.dumps(world.step(t,p,[],[])))
        failure = t==(50 if clause=='Q21.9' else 100)
        q = deepcopy(p)
        if failure:
            q.yaw = 0.
        sdk.runner.feed(t,q)
        if failure:
            with pytest.raises(RuntimeError,match='事件'):
                sdk.accept(t,packet,[],expected_actions=[],state=q)
            return
        sdk.accept(t,packet,[],expected_actions=wanted if not t else [],state=q)
    pytest.fail('未经过目标帧')


def test_zero_and_nonzero_heading(rows,shape):
    row = chosen(rows,'Q21.9')
    assert [exercise(row,shape,h)['transition']['ms'] for h in (0.,-.04,.04)]==[100,50,50]
