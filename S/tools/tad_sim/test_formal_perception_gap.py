"""Q27，缺帧与空场可见、停止请求与实车停稳、人工与定时恢复均需分开。"""
from copy import deepcopy
import gzip
import json

import pytest
import yaml

from first_trace import T100
from formal_perception_gap import check_observation,preflight,response,selected,gap_draft
from formal_scene import _source
from pilot_yard import generate
from site_map import SiteMap


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


def test_frozen_interruptions_and_explicit_recovery(rows,tmp_path):
    site=SiteMap.publish(tmp_path,generate())
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    data=preflight(site,rows,shape)
    assert data['formal_executed']==0 and len(data['groups'])==68
    items=[g for g in data['groups'] if 'offline' in g]
    assert [g['positions'][0] for g in items]==[3895,3898,3901,3904,3925,3928]
    assert [g['offline']['missed'] for g in items]==[2,10,20,40,100,101]
    assert 'frames' not in items[-1]['offline']['command']
    assert items[-1]['offline']['first_fresh_ms']==items[-2]['offline']['first_fresh_ms']+50


@pytest.mark.parametrize('key,value',[('duration_s',.15),('duration_s',True),
                                      ('fault','局部规划求解失败'),('road_width_m',5),
                                      ('switch_region_length_m',31)])
def test_not_an_arbitrary_timed_fault(rows,key,value):
    row=deepcopy(next(r for r in rows if selected(r)))
    row['params'][key]=value
    with pytest.raises(ValueError):
        gap_draft(row)


def test_manual_stream_cannot_use_a_timeout(rows):
    r=deepcopy(next(r for r in rows if selected(r) and r['params'].get('until_manual')))
    r['params']['duration_s']=5
    with pytest.raises(ValueError):
        gap_draft(r)


@pytest.mark.parametrize('bad',[dict(objects=[]),dict(cdr_zlib={}),dict(delivered_ms=100),
                                dict(capture={'ids':[]}),dict(transitions=[]),dict(sample_ms=50)])
def test_empty_objects_are_not_a_missing_sample(bad):
    x=dict(state='interrupted',capture=None,delivered_ms=None,transitions=[dict(action='interrupt',effective_ms=100)],
           override=dict(effective_ms=100,remaining=2,command=dict(action='interrupt',frames=2)))
    check_observation(x,100,100,200)
    with pytest.raises(ValueError):
        check_observation(dict(x,**bad),100,100,200)


def test_stale_capture_does_not_establish_recovery():
    x=dict(state='empty',source='S',objects=[],capture=dict(ms=200,ids=[]),override=None,
           sample_ms=200,delivered_ms=200,recovery_ms=200,recovered_delivery_ms=200,
           transitions=[dict(action='recover',effective_ms=200)])
    check_observation(x,200,100,200)
    with pytest.raises(ValueError):
        check_observation(dict(x,capture=dict(ms=50,ids=[])),200,100,200)


def samples():
    for i in range(31):
        t=i*50
        missing=200<=t<600
        ld=dict(sdk_ms=max(0,t-50),valid=not missing,reason='missing' if missing else 'normal',stop=missing)
        yield dict(sim_ms=t,speed=1.,outputs=dict(ld=ld),
                   control=dict(sequence=i,brake=1.e-8,accepted=True))


def test_stop_request_while_rolling_and_independent_recovery():
    data=response(samples(),50,500)
    assert data['during']['frames']==9 and data['during']['invalid_decision']==6
    assert [(m['ms'],m['decision_ms']) for m in data['changes']]==[(0,0),(200,150),(600,550)]
    assert data['stop_request']==dict(first_ms=200,last_ms=550,frames=8,speed_mps=[1.,1.],brake=[1.e-8,1.e-8])
    assert data['confirmed_stop_ms'] is None


def test_continuous_stop_requires_full_second():
    trace=list(samples())
    for s in trace[10:]:
        s['speed']=.05
    assert response(trace,50,500)['confirmed_stop_ms']==1500
    trace[11]['speed']=.051
    assert response(trace,50,500)['confirmed_stop_ms'] is None


@pytest.mark.parametrize('bad',['clock','future','nan','brake','short','empty'])
def test_incomplete_or_invalid_window(bad):
    trace=list(samples())
    if bad=='clock':trace.pop(2)
    if bad=='future':trace[2]['outputs']['ld']['sdk_ms']=150
    if bad=='nan':trace[3]['speed']=float('nan')
    if bad=='brake':trace[9]['control']['brake']=1.01
    if bad=='short':trace=trace[:10]
    if bad=='empty':trace=[]
    with pytest.raises(ValueError):
        response(trace,50,500)
