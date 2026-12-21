"""S 路障管理方和 SDK 独立回读均逐步运行。速度与位置为边界测试输入。"""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from adapter.editable_world import Owner, Receiver
from adapter.q18_timing import clearance_event


SHAPE = dict(front=1.768,rear=.5,left=.7,right=.7)
BARRIER = dict(op='add', id=7, x=50., y=1.5, length=2., width=6., yaw=0., height=1.)


def world(**limits):
    program=dict(events=clearance_event(BARRIER,**limits))
    events=[dict(event='block',at_ms=0,command=BARRIER)]
    owner=Owner('run',1,SHAPE,events,[],program=program)
    sdk=Receiver('run',1,program,SHAPE)
    def step(ms, speed, x=40., *, tamper=False):
        state=SimpleNamespace(x=x,y=0.,yaw=0.,speed=speed)
        dispatch=3300 if ms>3300 else None
        packet=owner.step(ms,state,[],[],dispatch_ms=dispatch)
        if tamper:
            packet['clearances']['q18_clear']['confirmed_ms']=ms
        sent=[('scene','block',0,BARRIER)] if ms==0 else []
        sdk.accept(ms,packet,[],sent,state,dispatch_ms=dispatch)
        return packet
    return step


@pytest.mark.parametrize('reset,end',[(False,16000),(True,20050)])
def test_two_clocks_and_freeze(reset,end):
    step=world()
    records={}
    for ms in range(0,end+101,50):
        speed = 0. if ms < 8000 else 1. if ms < 10000 else -.06 if reset and ms==14000 else -.05
        # 冻结期间没有 SDK 步。13.00 s 已等待 2 s，恢复后按剩余 3 s 计时。
        with patch('time.monotonic', return_value=ms/1000 + (60 if ms>13000 else 0)):
            packet=step(ms,speed)
        records[ms]=packet['clearances']['q18_clear']
        assert bool(packet['entities'])==(ms < end)
        if ms==end:
            result,=packet['results']
            assert result['event']=='q18_clear/1/remove'
            assert result['dispatch_ms']==result['effective_ms']==end
            assert packet['events'][0]['trigger_ms']==end
        elif ms:
            assert not packet['results']
    assert records[7950]['near'] and records[7950]['low_ms'] is None
    assert records[10950]['low_ms']==10000 and records[10950]['confirmed_ms'] is None
    assert records[11000]['confirmed_ms']==11000
    if reset:
        assert records[14000]['low_ms'] is records[14000]['confirmed_ms'] is None
        assert records[15050]['confirmed_ms']==15050
        assert records[16000]['trigger_ms'] is None
    assert records[end]['trigger_ms']==end


def test_approach_and_reversal_during_confirmation():
    step=world(approach_m=5.,speed_mps=.03,confirm_ms=500,wait_ms=1000)
    for ms in range(0,9551,50):
        speed=.1 if ms in (100,3350) else -.04 if ms==8000 else -.03
        packet=step(ms,speed,x=43.99 if 3350<=ms<7600 else 44.)
        clock=packet['clearances']['q18_clear']
        if ms<3350:
            assert clock['started_ms'] is None
        if ms<7600:
            assert clock['low_ms'] is None
        if ms==8000:
            assert clock['low_ms'] is None and clock['confirmed_ms'] is None
        assert bool(packet['entities'])==(ms<9550)
    assert (clock['started_ms'],clock['low_ms'],clock['confirmed_ms'],clock['trigger_ms'])==(3350,8050,8550,9550)


def test_reject_bad_settings_and_forged_readback():
    for cfg in (dict(approach_m=float('nan')),dict(wait_ms=-1),dict(confirm_ms=25),dict(speed_mps=True)):
        with pytest.raises(ValueError):
            world(**cfg)
    with pytest.raises(RuntimeError,match='清障'):
        world()(0,0.,tamper=True)
