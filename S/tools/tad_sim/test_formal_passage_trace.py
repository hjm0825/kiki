from types import SimpleNamespace as Obj

import pytest

from formal_passage_trace import confirm,finish


def item(key,n=101):
    return Obj(obstacle_id=key,predicted_trajectories=[Obj(points=range(n))])


def test_require_actual_forwarded_id_and_stamp():
    published = {50:[],100:['left','right']}
    objs = [item('left'),item('right')]
    assert confirm(objs,published,100,150)==published[100]
    for wrong,t,at in [(objs,50,100),(objs,150,50),(objs[:1],150,100),
                       (objs[::-1],100,100),([item('left'),item('right',100)],100,100)]:
        with pytest.raises(ValueError):
            confirm(wrong,published,at,t)


def test_timeout_requires_full_window():
    frame = dict(sim_ms=183000,arrived=False,collision=False,failed=False)
    outcome = dict(status='timeout',arrived=False,collision=False)
    finish(outcome,frame,dict(dispatch=3000),180000)
    for f in (dict(frame,sim_ms=182950),dict(frame,arrived=True),dict(frame,failed='通信中断')):
        with pytest.raises(ValueError):
            finish(outcome,f,dict(dispatch=3000),180000)
