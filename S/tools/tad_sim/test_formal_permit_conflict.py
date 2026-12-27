import gzip
import json

import pytest

from adapter.traffic_permits import TOPIC
from formal_permit_conflict import Conflict,GLOBAL,callbacks
from formal_scene import _source
from pilot_events import _permit
from probes.formal_permit_conflict_check import exercise


@pytest.fixture(scope='module')
def data():
    rows = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    source = next(r for r in rows if r['clause']=='Q23.1' and r['params']['entry']=='1'
                  and r['params']['event']=='入区' and not r['params']['delay_s'])
    return [r for r in rows if r['clause']=='Q23.8'],_permit(source,150.,420.)['draft']['added']


def test_interleaved(data):
    rows,base = data
    assert len(rows)==8
    for key in ('1','2'):
        seq = [exercise(r,base) for r in rows if r['params']['entry']==key]
        assert [[(m['topic'],m['raw']['point']['x']) for m in values] for values in seq]==[
            [(GLOBAL,1)],[(GLOBAL,1),(TOPIC,24)],[(TOPIC,24),(GLOBAL,1)],[(TOPIC,23),(GLOBAL,0)]]
        assert all([m['ms'] for m in values]==[10000,10100][:len(values)] for values in seq)


def test_missing_or_extra(data):
    rows,_ = data
    cfg = Conflict(rows[2])
    p = dict(visits=dict(A=dict(visit=1,zone=23,entry='entry1',entry_candidates=['entry1'],stop='A1',
                                inside=True,entered_ms=0)),sends=[])
    with pytest.raises(ValueError,match='区域事件'):
        cfg.step(0,p)
    with pytest.raises(ValueError):
        cfg.finish()
    with pytest.raises(ValueError,match='区域事件'):
        Conflict(rows[0]).step(0,dict(p,sends=[{}]))
    with pytest.raises(ValueError,match='时钟'):
        Conflict(rows[0]).step(50,p)
    p['visits']['A']['entry_candidates'].append('entry2')
    with pytest.raises(ValueError,match='不唯一'):
        Conflict(rows[0]).step(0,p)


def test_log_order():
    entries = ['got traffic run signal','got wait signal',
               'robot_area_id: s_23, msg_id: s_24, traffic_wait: 0, traffic_run_: 0',
               'localcurve end. currentcurve_ 1, curvenum 2','instop point no traffic allow']
    items = list(callbacks('[move_base]: '+s for s in entries))
    assert [r['line'] for r in items]==[1,3,4,5]
    assert items[0]['topic']==GLOBAL and items[0]['run']
    assert items[1]['topic']==TOPIC and not items[1]['run'] and items[1]['zone']==24
    assert items[-1]['check']=='wait'
    with pytest.raises(ValueError):
        list(callbacks(['[move_base]: robot_area_id: incomplete']))
