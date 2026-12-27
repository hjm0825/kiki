"""双入口许可离线检查不能将测试输入、回显、驶过停车点相互替换。"""
from collections import Counter
from copy import deepcopy
import gzip
import json
from types import SimpleNamespace as Record

import pytest
import yaml

from adapter.traffic_permits import TOPIC,REPLY,wire
from first_trace import T100
from formal_permits import prepare,exercise,preflight,disposition,ZONE
from formal_scene import _source
from pilot_yard import generate
from probes.formal_permit_check import message,pair
from site_map import SiteMap


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


@pytest.fixture(scope='module')
def suite(tmp_path_factory,rows):
    site=SiteMap.publish(tmp_path_factory.mktemp('q23'),generate())
    return preflight(site,rows,yaml.safe_load(T100.read_bytes())['envelope_m'])


def test_visits_and_transmissions(suite):
    data=suite['cases']
    assert suite['formal_executed']==0 and len(data)==68
    assert [e['id'] for e in suite['projected']]==['S_stop_A1','S_stop_A2','s_23']
    assert len([r for r in data if r['scope']=='许可身份能力缺口'])==10
    for index in ['1','2']:
        traces=[r['offline'] for r in data if r.get('offline') and r['entry']==index]
        assert len(traces)==10
        assert Counter(t['visit']['stop'] for t in traces)=={'A'+index:10}
        assert all(t['algorithm_ack'] is None and t['steps']==525 for t in traces)
        assert [[s['sent_ms'] for s in t['sends']] for t in traces]==[
            [10000],[12000],[26000],[],[8000],[9900],[10050],[11000],[10000,10100,10200],[10000,10100]]
        assert [t['sends'][0]['visit']['visit'] for t in traces[4:6]]==[0,0]
        assert [s['seq'] for s in traces[-1]['synthetic_replies']]==[None,2]
        assert traces[-1]['completed_ms']==10200


def test_reject_wrong_scope_and_entry(suite,rows):
    candidates=[r for r in rows if r['category']=='S05']
    assert len(candidates)==68
    for row in candidates:
        if disposition(row)!='单次访问':
            with pytest.raises(ValueError):
                prepare(row,suite['layout'])
    with pytest.raises(ValueError):
        prepare(dict(candidates[0],seed=23),suite['layout'])
    row=candidates[0]
    command=prepare(row,deepcopy(suite['layout']))
    command['elements']['A']['entries']['entry1']='A2'
    with pytest.raises(ValueError):
        exercise(row,command,yaml.safe_load(T100.read_bytes())['envelope_m'])


def decoded(raw):
    return Record(header=Record(frame_id=raw['header']['frame_id'],stamp=Record(**raw['header']['stamp'])),
                  point=Record(**raw['point']))


def packet(source,sequence):
    return dict(type='geometry_msgs/msg/PointStamped',source=source,clock_origin_ms=1000,ros_ns=1050000000,
                sdk_ms=50,observed_sdk_ms=50,monotonic_ns=sequence*100,sequence=sequence,cdr_zlib='captured')


@pytest.mark.parametrize('key,value',[('source','S.rx'),('type','Point'),('ros_ns',0),('clock_origin_ms',0),
                                      ('observed_sdk_ms',150),('sdk_ms',0)])
def test_reject_wrong_clock_or_role(key,value):
    with pytest.raises(ValueError):
        message(dict(packet('S.tx',1),**{key:value}),50,TOPIC,lambda _:decoded(wire(ZONE,50)))


@pytest.mark.parametrize('change',['zone','timestamp','frame','candidate','sequence','wall','missing','duplicate'])
def test_echo_requires_unique_correspondence(change):
    raw=wire(ZONE,50)
    tx=message(packet('S.tx',1),50,TOPIC,lambda _:decoded(raw))
    rx=message(packet('S.rx',2),50,REPLY,lambda _:decoded(raw))
    s=dict(raw=raw,seq=1,sent_ms=50,replay_seq=None)
    r=dict(raw=raw,seq=1,candidates=[1],observed_ms=50,frame_ms=50,monotonic_ns=201)
    pair([s],[r],[tx],[rx])
    pair([s],[],[tx],[])
    if change=='zone':
        rx['raw']=wire(ZONE+1,50)
    elif change=='timestamp':
        rx['raw']=wire(ZONE,100)
    elif change=='frame':
        r['frame_ms']=0
    elif change=='candidate':
        r['candidates'].append(2)
    elif change=='sequence':
        rx['sequence']=1
    elif change=='wall':
        rx['monotonic_ns']=99
    with pytest.raises(ValueError):
        pair([s],[r],[tx],[] if change=='missing' else [rx,rx] if change=='duplicate' else [rx])
