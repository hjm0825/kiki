"""等号、有限月台端点、非对称车宽及原始浮点输入。"""
import gzip
import json
import math
from types import SimpleNamespace

import pytest
import yaml

from adapter.adapter_core import Pose2D
from first_trace import T100
from formal_dock import TOPIC,expected,line,clearance,preflight,decisions
from formal_scene import _source
from pilot_yard import generate
from probes.formal_dock_check import outgoing
from site_map import SiteMap

SHAPE=yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.mark.parametrize('threshold,at,after',[(.05,0,.1),(.35,.1,.3),(.5,.3,.5),(1.,.5,None)])
def test_exact_threshold(threshold,at,after):
    assert expected(threshold)==expected(math.nextafter(threshold,0.))==at
    assert expected(math.nextafter(threshold,math.inf))==after


@pytest.mark.parametrize('value',[None,False,-.1,math.nan,math.inf,'missing'])
def test_never_treat_invalid_as_clear(value):
    with pytest.raises(ValueError):
        expected(value)


def test_all_layouts_and_right_hand_counterexample(tmp_path):
    site=SiteMap.publish(tmp_path,generate())
    rows=json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    d=preflight(site,rows,SHAPE)
    assert len(d['conditions'])==47 and d['formal_executed']==0
    assert sum('geometry' in v for v in d['conditions'])==22
    parallel=[v['geometry'] for v in d['conditions'] if v['clause']=='Q24.3']
    assert len(parallel)==10
    for c in parallel:
        assert c['pilot_geometry']['matches']==(c['side']=='左')
        assert c['samples'][4]['distance_m']==pytest.approx(c['nominal_m'])
    assert sum(v.get('geometry',{}).get('stop',False) for v in d['conditions'])==4


def test_asymmetric_body_and_finite_edge():
    pose=Pose2D(195.,370.,0.)
    left,right=line('左',.1,SHAPE),line('右',.1,SHAPE)
    assert left[0][1]-370.>370.-right[0][1]
    for side,edge in [('左',left),('右',right)]:
        c=clearance(pose,SHAPE,side,edge)
        assert c['parallel'] and c['distance_m']==pytest.approx(.1)
        near=clearance(Pose2D(180-SHAPE['front']-1,370.,0.),SHAPE,side,edge)
        assert not near['parallel'] and near['distance_m']==pytest.approx(math.hypot(1.,.1))
        assert all(p['edge']==edge[0] for p in near['pairs'])
    with pytest.raises(ValueError):
        clearance(pose,SHAPE,'右',left)


def test_rotated_front_corner_and_endpoint_projection():
    angle=.15
    pose=Pose2D(196,370,angle)
    c=clearance(pose,SHAPE,'左',line('左',1.,SHAPE))
    assert c['distance_m']==pytest.approx(1+SHAPE['left']*(1-math.cos(angle))-SHAPE['front']*math.sin(angle))
    assert set(c['faces'])=={'车头','左侧'}
    near=clearance(Pose2D(179.8,370.,-.1),SHAPE,'左',line('左',.8,SHAPE))
    assert near['parallel'] and all(p['edge'][0]==180. for p in near['pairs'])


def test_formatted_values_do_not_prove_exact_payload():
    value=.3500000378674627
    assert format(value,'.6g')==format(.35,'.6g')
    rec=dict(type='std_msgs/msg/Float64',source='S.tx',observed_sdk_ms=50,sequence=1,cdr_zlib='sample')
    frame=dict(sim_ms=50,wire={TOPIC:[rec]},pilot_business=dict(topic=TOPIC,sent_ms=50,input_m=value))
    _,proof=outgoing(frame,lambda _:SimpleNamespace(data=value))
    assert proof['hex']==value.hex() and expected(value)==.3
    with pytest.raises(ValueError):
        outgoing(frame,lambda _:SimpleNamespace(data=.35))
    frame['wire'][TOPIC].append(rec)
    with pytest.raises(ValueError):
        outgoing(frame,lambda _:SimpleNamespace(data=value))


def test_decision_threads_are_paired_independently():
    def event(thread,signal):
        return f'I0101 12:00:00 {thread} platform_scene_handler.cpp:12] platform_{signal}'
    rows=[event(1,'static_obs_distance:0.35'),event(2,'static_obs_distance:0.351'),
          event(2,'target_v:0.3'),event(1,'target_v:1.5')]
    assert [(d['thread'],d['input_line'],d['output_line']) for d in decisions(rows)]==[(2,2,3),(1,1,4)]
    for invalid in (rows[:-1],rows[1:],[rows[0]]+rows):
        with pytest.raises(ValueError):
            list(decisions(invalid))
