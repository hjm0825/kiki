"""Q26，避免将起点连通、低速、计数或收到感知错误当作换路授权。"""
from copy import deepcopy
import gzip
import json
from types import SimpleNamespace as Record
from xml.etree import ElementTree as ET

import pytest
import yaml

from first_trace import T100
from formal_blockage import check_link,parking,preflight,prepare
from formal_scene import _source
from pilot_yard import generate
from probes.formal_block_check import counted
from site_map import SiteMap


@pytest.fixture(scope='module')
def shape():
    return yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


@pytest.fixture(scope='module')
def site(tmp_path_factory):
    return SiteMap.publish(tmp_path_factory.mktemp('q26'),generate())


def test_wait_edges(rows,site,shape):
    result=preflight(site,rows,shape)
    assert result['formal_executed']==0
    assert result['counts']=={'授权或封路缺口':24,'清障计时':5,'待独立验证':19}
    routes=result['paths']
    assert [v['length_m'] for v in routes.values()]==pytest.approx([100,140,180])
    assert all(routes[k]['wall_to_reference_lower_m']>3 for k in ('B','C'))
    checks=[case['offline'] for case in result['cases'] if 'offline' in case]
    assert [c['removed_ms'] for c in checks]==[41050,46000,46050,46100,None]
    assert all(c['confirmed_ms']==36050 and c['boundary_ms']==46050 and c['steps']==924
               and c['registration'] is None and c['algorithm_ack'] is None for c in checks)
    assert checks[-1]['actions']==[(0,'add')]
    assert checks[-1]['last_ms']>46100
    assert checks[0]['stopped']['remaining_reference_m']=={'A':65,'B':105,'C':145}


def test_deny_altered_inputs(rows,site,shape):
    bad=list(rows)
    bad[1232]=deepcopy(rows[1232])
    bad[1232]['params']['clear_after_ms']=5050
    with pytest.raises(ValueError):
        prepare(bad[1232])
    bad[1232]['params']['clear_after_ms']=9950
    with pytest.raises(ValueError):
        preflight(site,bad,shape)
    with pytest.raises(ValueError):
        prepare(rows[1231])


@pytest.mark.parametrize('key,value',[('x',191.),('x',195.),('y',512.4),('speed',.051),('yaw',.3)])
def test_at_fork_or_moving(shape,key,value):
    state=Record(x=185.,y=510.,yaw=0.,speed=.05)
    assert parking(state,shape)['front_to_fork_m']==pytest.approx(5.232,abs=1e-6)
    setattr(state,key,value)
    with pytest.raises(ValueError):
        parking(state,shape)


@pytest.mark.parametrize('choice',['pilot_a_in','pilot_b0','pilot_c0'])
def test_branch_direction_and_lane(site,choice):
    doc=ET.parse(site.bundle.xodr_path)
    a=doc.find("road[@name='pilot_in']")
    b=doc.find(f"road[@name='{choice}']")
    check_link(doc,a,b)
    doc.find(f"junction/connection[@connectingRoad='{b.get('id')}']/laneLink").set('to','1')
    with pytest.raises(ValueError):
        check_link(doc,a,b)


def point(n):
    t=Record(sec=41,nanosec=400000000)
    header=Record(frame_id='',stamp=t)
    return Record(header=header,point=Record(x=5000.,y=n,z=5000.-n))


def wire():
    return dict(source='S.monitor',clock='raw_only',clock_origin_ms=1000,sdk_ms=None,ros_ns=None,
                observed_sdk_ms=40400,sequence=1,monotonic_ns=1,cdr_zlib='raw',type='geometry_msgs/msg/PointStamped')


def test_wait_quotient():
    assert counted(wire(),40450,point(0),8,5000.)['stamp_ms']==40400
    assert counted(wire(),40450,point(1),9,5000.)['point']==[5000.,1.,4999.]
    with pytest.raises(ValueError):
        counted(wire(),40450,point(1),8,5000.)
    with pytest.raises(ValueError):
        counted(wire(),40450,point(0),8,10.)


@pytest.mark.parametrize('key,value',[('source','S.tx'),('clock','sim'),('clock_origin_ms',0),('sdk_ms',40400),
                                      ('observed_sdk_ms',40350),('observed_sdk_ms',40500)])
def test_wrong_clock(key,value):
    rec=wire()
    rec[key]=value
    with pytest.raises(ValueError):
        counted(rec,40450,point(0),8,5000.)
