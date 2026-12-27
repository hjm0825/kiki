"""关闭前的局部反例。只使用人工构造的输入。"""
from types import SimpleNamespace

import pytest

import recovery_sources as s


def test_no_event_can_have_no_receipt():
    run=SimpleNamespace()
    for first,detail in ((3943,dict(lp_restart=dict(events={}))),
                         (3973,dict(emergency=dict(lp={}))),
                         (4003,dict(old_plan=dict(responses={}))),
                         (4021,dict(control_loss=dict(lp={})))):
        s.corroborate(first,run,{},detail)
    assert s.navigation([])==s.emergency([])=={}


def test_restart_requires_initial_parameters_and_new_endpoints():
    params={str(n):n for n in range(137)}
    initial=dict(token='A',differences=[],parameters={'local_path_planner/'+k:v for k,v in params.items()})
    keys=['/trajectory_infos','/local_planner/planning_input','/local_planner/planning_result']
    def endpoints(seed):
        return {k:[f'{seed+i:032x}'] for i,k in enumerate(keys)}
    events=dict(sent=dict(ms=50,domain=1,scope='A',parameters=s.digest(params),before=endpoints(1)),
                offline=dict(ms=100),starting=dict(ms=1100,domain=1),
                online=dict(ms=1200,parameters=params,after=endpoints(4)))
    s.lp_generation(initial,'A',events)
    events['online']['after'][keys[0]]=events['sent']['before'][keys[-1]]
    with pytest.raises(ValueError):
        s.lp_generation(initial,'A',events)
    events['online']['after']=endpoints(4)
    params['0']=42
    events['sent']['parameters']=s.digest(params)
    with pytest.raises(ValueError):
        s.lp_generation(initial,'A',events)


def test_callbacks_preserve_location_and_absence():
    lines=['prefix\n','[uipause_cb] control is pause\n','[uicontinue_cb] control is continue\n']
    q=s.navigation(lines)
    assert (q['pause']['line'],q['continue']['line'])==(2,3)
    assert set(s.navigation(lines[:2]))=={'pause'}
    raw=['ERRORCODE001 [AEB] e_stop=true, raw_data=0x1',
         'ERRORCODE003 [AEB] e_stop=1','[AEB] 急停按钮已释放']
    r=s.emergency([('log',i,text) for i,text in enumerate(raw,1)])
    assert r['callback']==dict(file='log',line=1,text=raw[0])
    assert (r['protection']['line'],r['release']['line'])==(2,3)
