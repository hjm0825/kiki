"""S08 的每段计数须有原始控制日志依据。"""
from types import SimpleNamespace as NS

import pytest

from representative_business_findings import WaitSequence


def branch():
    return 'error_obstacle_stop\n'


def group(n):
    return ''.join(branch()+(f'sleep {i//10} of 5000 seconds, and replan globalpath\n' if i%10==0 else '')
                   for i in range(n))


def prepare(tmp_path,text,wait=5000.):
    path=tmp_path/'glog/a/move_base'
    path.mkdir(parents=True,exist_ok=True)
    (path/'move_base_2026-a').write_text(text)
    return WaitSequence(NS(path=tmp_path,manifest={'binding':{'planning':{'values':{'move_base/obs_time':wait}}}}))


def sample(i,y,ms=150):
    rec=dict(sequence=i,monotonic_ns=i+100,clock_origin_ms=1000,source='S.monitor',clock='raw_only',
             sdk_ms=None,ros_ns=None,type='geometry_msgs/msg/PointStamped',observed_sdk_ms=200,cdr_zlib=str(i))
    msg=NS(header=NS(stamp=NS(sec=1,nanosec=ms*10**6),frame_id=''),point=NS(x=5000.,y=y,z=5000.-y))
    return rec,250,msg


RESET='compute_velocity_command:1 setlimitok:1\n'


def test_two_runs_of_wait_callbacks_have_independent_counters_even_at_frozen_time(tmp_path):
    w=prepare(tmp_path,group(2)+RESET+group(11))
    for j in range(13):
        w.receive(*sample(j,int(j>=11)))
    a,b=w.finish()
    assert (a['calls'],b['calls'],b['logged'],b['reset']['line'])==(2,11,2,4)
    assert b['first_ms']==b['last_ms']==150
    assert [v['branch_index'] for v in w.items]==[0,1,*range(11)]
    with pytest.raises(ValueError,match='多于'):
        w.receive(*sample(13,1))


def test_no_reset_without_success_and_no_silent_parameter_change(tmp_path):
    with pytest.raises(ValueError):
        prepare(tmp_path,group(2)+'compute_velocity_command:1 setlimitok:0\n'+group(11))
    with pytest.raises(ValueError):
        prepare(tmp_path,group(2),wait=0.)
    with pytest.raises(ValueError):
        prepare(tmp_path,group(2)+'obs wait over. start replan\n')
    w=prepare(tmp_path,group(2)+RESET+group(11))
    for i in range(9):
        w.receive(*sample(i,0))
    with pytest.raises(ValueError,match='计数值'):
        w.receive(*sample(9,1))
    with pytest.raises(ValueError,match='缺少'):
        w.finish()


@pytest.mark.parametrize('seq,ms',[(1,150),(2,100)])
def test_arrival_and_stamp_are_checked_across_reset(tmp_path,seq,ms):
    w=prepare(tmp_path,group(1)+RESET+group(1))
    w.receive(*sample(1,0))
    w.receive(*sample(seq,0,ms))
    with pytest.raises(ValueError,match='接收顺序'):
        w.finish()
