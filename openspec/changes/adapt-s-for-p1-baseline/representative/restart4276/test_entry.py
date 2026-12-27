"""当前独立单车只读制票。禁止在测试中创建运行副本或开始采样。"""
from pathlib import Path
import pytest
from formal import digest
from probes import representative_run as ctl
from representative import ROOT,EVIDENCE,read
from representative_interruption import THIRD,FIRST,SECOND,require_vehicle_release
from release_store import digest_file


def test_previous_case_test_source():
    here=Path(__file__).resolve().parent
    signed=read(here.parent/'restart3945/regression-20261227T153517+0800/regression.json')
    assert digest_file(here/'test-account-before.txt')==signed['verification_files']['restart3945/test_account.py']


def test_actual_launch_preflight(monkeypatch):
    source=ROOT/'runs'/THIRD.SOURCE
    tag='R1-'+source.name
    prior=read(ctl.checkpoint(tag))
    queue=read(source/'next-stage.json')
    assert prior['previous']==SECOND.SOURCE and len(prior['records'])==561
    assert prior['repair_links'][-1]==dict(original=3945,retry=4276)
    assert prior['interruptions']==[r.marker() for r in (FIRST,SECOND,THIRD)]
    with pytest.raises(ValueError):require_vehicle_release(prior)
    assert not (EVIDENCE/'lp-recovery-4276.json').exists()
    # 只做本次关闭源的制票对照，后续复算仍固定在原来源。
    monkeypatch.setattr(ctl,'latest',lambda:(source,tag,THIRD.USED_NS))
    ticket=ctl.prepare(launch=True)
    assert {k:ticket[k] for k in queue}==queue and 'lp_release' not in queue and 'lp_retry' not in queue
    assert ticket['source']==THIRD.SOURCE and ticket['lp_retry']==ticket['next']==4277
    assert ticket['transition']==digest(read(EVIDENCE/f'migration-R1-{source.name}.json'))
    assert not ticket['preview_only'] and ticket['lp_release']==FIRST.require_vehicle_release(prior)
    assert 'budget' not in ticket and 'out' not in ticket
    monkeypatch.setattr(ctl,'schedule',lambda _:dict(queue,queue=queue['queue'][:-1]))
    with pytest.raises(ValueError,match='指定补测队列变动'):ctl.prepare(launch=True)
    def refuse_copy(*args,**kwargs):
        pytest.fail('错误准入进入副本准备')
    monkeypatch.setattr(ctl.transition,'describe',refuse_copy)
    monkeypatch.setattr(ctl,'protected',refuse_copy)
    for wrong in (dict(pause_after=2),dict(pause_after=1,next=3945),dict(pause_after=1,lp_retry=4276),
                  dict(pause_after=1,lp_release='wrong'),dict(pause_after=1,lp_release=None)):
        with pytest.raises(ValueError,match='独立单车|前次单车'):
            ctl.isolate(dict(ticket,**wrong))
