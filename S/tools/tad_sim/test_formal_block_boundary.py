import gzip
import json

import pytest

from adapter.sensor_config import factory
from formal_block_boundary import clock_check,replay
from formal_scene import _source


def test_unknown_and_delayed_local():
    assert clock_check(20000,10000,True,None) is None
    assert not clock_check(20000,10000,True,10050)
    assert clock_check(20050,10000,True,10050)
    assert not clock_check(20050,10000,False,10050)


def test_same_step_empty_observation():
    rows = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    row, = [r for r in rows if r['clause']=='Q26.2' and r['params']['clear_after_ms']==10000]
    series = [dict(sim_ms=t,sdk_ms=t,x=184.+min(t,1000)/1000,y=510.,yaw=0.,speed=float(0<t<1000),
                   task_start_ms=0,collision=False) for t in range(0,12100+50,50)]
    marks = dict(dispatch=0,stopped=2000,visible=0)
    result = replay(row,series,factory(),marks,'test')
    p, = [s for s in result['points'] if s['elapsed_ms']==10000]
    assert p['previous_if_local_at_stop'] and not p['current_if_local_at_stop']
    assert result['registration'] is None
    with pytest.raises(ValueError):
        replay(row,series[1:],factory(),marks,'test')
