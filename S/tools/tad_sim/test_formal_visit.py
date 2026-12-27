"""标准区域、非唯一停车点、旧报文和不补发。"""
import gzip
import json

import pytest
import yaml

from first_trace import T100
from formal_scene import _source
from formal_visit import program
from pilot_events import _permit
from probes.formal_visit_check import exercise

SHAPE = yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.fixture(scope='module')
def data():
    rows = [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if r['category']=='S05']
    first = next(r for r in rows if r['params'].get('event')=='入区' and r['params']['entry']=='1'
                 and not r['params']['delay_s'])
    return rows,_permit(first,150.,420.)['draft']['added']


@pytest.mark.parametrize('entry',['1','2'])
def test_reentry_separates_replay(data,entry):
    rows,elements = data
    result = [exercise(r,elements,SHAPE) for r in rows if r['params']['entry']==entry
              and r['params'].get('visits')==['A','B','A']]
    assert [len(r['sends']) for r in result]==[2,3,3]
    for i,r in enumerate(result):
        assert [v['visit'] for v in r['visits']]==[1,1,2]
        if i:
            assert (r['sends'][0]['raw']==r['sends'][-1]['raw'])==(i==1)
    assert len(elements['A']['entries'])==2 and 'B' not in elements


@pytest.mark.parametrize('entry',['1','2'])
def test_threshold_and_multiple_candidates(data,entry):
    rows,elements = data
    values = [exercise(r,elements,SHAPE) for r in rows if r['params']['entry']==entry and r['clause']=='Q23.4']
    assert [len(v['visits'][0]['entry_candidates']) for v in values]==[0,2,1,1]
    assert [v['within_p1_threshold'] for v in values[2:]]==[True,False]
    assert all(not v['sends'][0]['visit']['inside'] for v in values[2:])


def test_manual_and_periodic(data):
    rows,elements = data
    for r in rows:
        p = r['params']
        if p.get('event')=='人工放行':
            assert not exercise(r,elements,SHAPE)['sends']
        if p.get('mode')=='periodic':
            assert [s['sent_ms'] for s in exercise(r,elements,SHAPE)['sends']]==list(range(10000,10500,100))


def test_no_fake_global_or_ack(data):
    rows,elements = data
    for r in rows:
        if r['clause']=='Q23.8':
            result = exercise(r,elements,SHAPE)
            assert len(result['planned_global_only'])==1
            assert len(result['sends'])==len(r['params']['messages'])-1
        if r['clause']=='Q23.7':
            with pytest.raises(ValueError):
                program(r,elements)
