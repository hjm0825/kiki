"""急停输入只允许作用于给定正式条件。未停稳、未确认或没有普通继续入口回执均不能冒充恢复。"""
from types import SimpleNamespace as NS
from pathlib import Path
import pytest

from representative import CHANGE,read
from representative_business_runtime import Runtime
import representative_emergency as emergency
import representative_permit_proof as wire


def test_button_waits_for_one_continuous_second_and_stays_down():
    button=emergency.Button()
    attempts=[]
    for t in range(0,2600,50):
        state=NS(x=189.99 if not t else (190. if t<500 else 189.95),speed=.05001 if t==950 else -.05)
        data=button.step(t,state)
        assert data['diagnose']==int(t>0)
        if data['attempt']:
            attempts.append(t)
    assert attempts==[2000]
    with pytest.raises(ValueError):
        button.step(2650,state)


def test_emergency_is_an_attempt_with_no_reset(monkeypatch):
    run=NS(task='test/1',run_dir=Path('test'),epoch=4,representative=NS(cid=emergency.CID),nav_request=None)
    def navigate(requests,active):
        v,=requests
        assert v['navigation']=='continue' and active
        return [dict(request=v,sent_ms=None,error='本任务没有可解除的导航暂停请求')]
    run._navigation=navigate
    assert emergency.request(run,True)['sent_ms'] is None
    run.nav_request=dict(task='test/1',op='pause')
    with pytest.raises(ValueError):
        emergency.request(run,True)
    run.nav_request=None
    run._navigation=lambda requests,active:[dict(request=requests[0],sent_ms=1300,error=None)]
    with pytest.raises(ValueError):
        emergency.request(run,True)


def audit(monkeypatch,inject=None):
    row=next(g['condition'] for g in read(CHANGE/'representative/selection.json')['groups'] if g['first']==3973)
    runtime=Runtime(row)
    audit=emergency.Audit()
    monkeypatch.setattr(emergency,'receipt',lambda _:{'callback':dict(line=1)})
    for t in range(0,1301,50):
        pose=NS(x=180. if t==0 else 190.,y=370.,yaw=0.,speed=1. if t<100 or t==1200 else 0.)
        value=runtime.step(t,pose)['emergency']
        def mock(f,topic,*args):
            if topic==emergency.TOPIC:
                return [({},NS(data=0 if inject=='drop' else int(t>=50)))]
            return []
        monkeypatch.setattr(wire,'take',mock)
        f=dict(sim_ms=t,x=pose.x,speed=pose.speed,world=dict(epoch=4),wire={},
               navigation=dict(task='test/1',requested=None,commands=[]))
        if t==1100 and inject!='skip':
            f['ordinary_continue']=dict(request=dict(navigation='continue',scene_epoch=4,task='test/1'),
                                        sent_ms=None,error='本任务没有可解除的导航暂停请求')
        if t==1150 and inject=='sent':
            f['wire']['/ui/continue']=[{}]
        audit.step(f,value,dict(accepted=True,brake=int(t>=100)))
    return audit.finish(None)


def test_real_clock_stopped_and_no_wrong_restart_suppression(monkeypatch):
    triggered,data,marks,issues=audit(monkeypatch)
    assert triggered and not data['forwarded'] and marks['ordinary_continue']==1100
    assert marks['emergency_wrong_restart']==1200 and any('再次运动' in k for k in issues)
    for fault in ('drop','skip','sent'):
        with pytest.raises(ValueError):
            audit(monkeypatch,fault)
