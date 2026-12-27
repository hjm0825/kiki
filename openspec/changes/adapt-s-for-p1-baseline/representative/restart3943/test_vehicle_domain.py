"""用留存材料确认两车车辆域。错误的桌面域、时限或参数均不能通过。"""
from copy import deepcopy
import pytest
from formal import digest
from representative import EVIDENCE,read
from pathlib import Path
from vehicle import compare_runtime

HERE=Path(__file__).resolve().parent


def pair():
    original=read(HERE.parent/'stopped3943/audit.json')['committed_prefix']['restart'][0]
    current=read(EVIDENCE/'position-4268.json')['result']['review']['details']['lp_restart']['events']
    return original,current


def test_real_worker_not_launcher():
    old,events=pair()
    assert old['domain']==30==events['sent']['domain']
    compare_runtime(old,events)


@pytest.mark.parametrize('phase,key,bad',[
    ('sent','domain',71),('offline','observer_domain',71),('starting','domain',71),
    ('sent','parameters','other'),('starting','binary','other'),('online','binary','other'),
    ('online','parameters',[]),('online','ms',51250),('starting','ms',36250)])
def test_reject_invalid_runtime(phase,key,bad):
    old,events=pair()
    original=digest(events)
    changed=deepcopy(events)
    changed[phase][key]=bad
    assert digest(changed)!=original
    with pytest.raises(ValueError):
        compare_runtime(old,changed)
