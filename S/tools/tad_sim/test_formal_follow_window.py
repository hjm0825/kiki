import gzip
import json

import pytest

from formal_follow import matches
from formal_follow_window import FollowWindow
from formal_scene import _source


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


def frame(t,start=None):
    return dict(sim_ms=t,task_start_ms=start,arrived=False,failed='',collision=False)


def test_all_windows(rows):
    count = 0
    for row in rows:
        if not matches(row):
            continue
        count += 1
        clock = FollowWindow(row)
        end = 180000 if row['clause']=='Q22.11' else 90000
        for t in range(0,end,50):
            assert clock.step(frame(t,2450.0 if t>=2450 else None)) is None
        assert clock.step(frame(end,2450))['status']=='observed'
        with pytest.raises(ValueError):
            clock.step(frame(end+50,2450))
    assert count==112
    with pytest.raises(ValueError):
        FollowWindow(rows[665])


@pytest.mark.parametrize('end',[dict(failed='超时'),dict(arrived=True)])
def test_terminal_wins(rows,end):
    clock = FollowWindow(rows[601])
    for t in range(0,90000,50):
        assert clock.step(frame(t,0)) is None
    assert clock.step(dict(frame(90000,0),**end)) is None
    with pytest.raises(ValueError):
        clock.step(frame(90050,0))


@pytest.mark.parametrize('first,next_frame',[(None,frame(50,50.1)),(0,frame(50)),(0,frame(50,50)),
                                             (None,frame(100)),(None,frame(0)),(None,frame(50,0))])
def test_discontinuity(rows,first,next_frame):
    clock = FollowWindow(rows[601])
    clock.step(frame(0,first))
    with pytest.raises(ValueError):
        clock.step(next_frame)


@pytest.mark.parametrize('start',[None,90000])
def test_no_observation_after_dispatch(rows,start):
    clock = FollowWindow(rows[601])
    for t in range(0,90000,50):
        clock.step(frame(t))
    with pytest.raises(ValueError):
        clock.step(frame(90000,start))
