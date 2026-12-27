"""侧方真值、感知和试跑观察器三条记录各自独立。"""
import gzip
import json

import yaml

from first_trace import T100
from formal_scene import _source
from probes.formal_side_fault_check import exercise


def run(key):
    rows = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    template, = [r for r in rows if r['clause']=='Q25.4' and r['params']['side']=='左'
                 and r['params']['clearance_m']==2.95]
    return exercise(key,template,yaml.safe_load(T100.read_bytes())['envelope_m'])


def test_missing_is_distinct_from_interruption():
    missed = run('短暂漏检')['samples']
    lost = run('持续断流')['samples']
    assert missed[1]['capture']['missed']==[missed[0]['truth_id']]
    assert missed[1]['state']=='empty' and missed[2]['state']=='observed'
    assert all(x['capture'] is None and x['pilot_occupied'] for x in lost[1:])


def test_same_geometry_changed_identity():
    first,second,*_ = run('目标编号变化')['samples']
    assert first['truth_id']!=second['truth_id'] and first['distance_m']==second['distance_m']
    assert first['pilot_occupied'] and not second['pilot_occupied']
    assert second['capture']['ids']==[second['truth_id']]


def test_crossing_outside_side_only_observer():
    ref = run('目标实际横穿')
    assert ref['contact_ms']==[2950,4850]
    assert ref['samples'][-2]['distance_m']==0 and not ref['samples'][-2]['pilot_occupied']
    assert ref['algorithm_ack'] is None
