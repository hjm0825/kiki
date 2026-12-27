"""用留存材料确认两车车辆域。错误的桌面域、时限或参数均不能通过。"""
from copy import deepcopy
import pytest
from formal import digest
from representative import EVIDENCE,read
from pathlib import Path
from review_vehicle import compare_runtime

HERE=Path(__file__).resolve().parent


def pair():
    original=read(HERE.parent/'stopped3945/audit.json')['committed_prefix']['restart'][0]
    current=read(EVIDENCE/'position-3944.json')['result']['review']['details']['lp_restart']['events']
    return original,current


def test_real_worker_not_launcher():
    old,events=pair()
    assert old['domain']==30==events['sent']['domain']
    compare_runtime(old,events)


@pytest.mark.parametrize('phase,key,bad',[
    ('sent','domain',71),('offline','observer_domain',71),('starting','domain',71),
    ('sent','parameters','other'),('starting','binary','other'),('online','binary','other'),
    ('online','parameters',[]),('starting','ms',36250)])
def test_reject_invalid_runtime(phase,key,bad):
    old,events=pair()
    original=digest(events)
    changed=deepcopy(events)
    changed[phase][key]=bad
    assert digest(changed)!=original
    with pytest.raises(ValueError):
        compare_runtime(old,changed)


@pytest.mark.parametrize('slot',[3944,4268])
@pytest.mark.parametrize('elapsed,allowed',[
    (-50,False),(0,False),(14800,True),(14950,True),(15000,True),(15050,False)])
def test_runtime_limit_relative_to_own_start(slot,elapsed,allowed):
    # 两车重启时刻相差 250 毫秒。只修改内存中的参数回读时刻，保留实录原时钟。
    old,_=pair()
    events=read(EVIDENCE/f'position-{slot}.json')['result']['review']['details']['lp_restart']['events']
    original=digest(events)
    changed=deepcopy(events)
    changed['online']['ms']=events['starting']['ms']+elapsed
    if allowed:
        compare_runtime(old,changed)
    else:
        with pytest.raises(ValueError):
            compare_runtime(old,changed)
    assert digest(events)==original
