"""停车定位切换检查真实请求方向、地图边界、时间窗、实速和质量位。"""
from types import SimpleNamespace as Item
import pytest

import representative_localization as loc
import representative_permit_proof as signals


def script(monkeypatch,bad=True,code='g2l',interrupt=False,late=False,change=None,edge=180.):
    key='Q27.2' if bad else 'Q27.1'
    world=loc.Input(key,loc.CLAUSES[key])
    replay=Item(switch=loc.Input(key,loc.CLAUSES[key]))
    audit=loc.Audit(bad)
    monkeypatch.setattr(loc,'readback',lambda path:dict(need_locate_stop=False,quality=['test']))
    monkeypatch.setattr(signals,'take',lambda f,k,s:f['wire'].get(k,()))
    for t in range(0,2050,50):
        pose=Item(x=177. if not t else edge,y=370.,speed=1. if t==0 or t==500 and interrupt else 0.)
        f=dict(sim_ms=t,wire={},**vars(pose))
        sources=[['/','move_base','std_msgs/msg/String','1'*32]]
        if t==50:
            f['locate_publishers']=sources
        if t==150 and code:
            stamp=t if late else t-50
            if not late:
                world.receive(stamp,code)
            if change=='foreign':
                sources[0][-1]='a'*32
            if change=='missing':
                sources=[]
            f['wire'][loc.TOPIC]=[(dict(observed_sdk_ms=stamp,sequence=9,publishers_at_callback=sources),Item(data=code))]
        a=world.sample(t,pose)
        if late and t==150 and code:
            world.receive(t,code)
        assert a==world.sample(t,pose)
        loc.replay(replay,audit,f)
        assert replay.switch.sample(t,pose)==a
        if t==1050 and change:
            if change=='permit':
                f['wire'][loc.PERMIT]=[{}]
            else:
                a[change]=None
        audit.step(f,a,dict(t=t))
    return audit.finish(None),a


@pytest.mark.parametrize('late',[False,True])
@pytest.mark.parametrize('bad',[False,True])
def test_stationary_indoor_candidate_is_not_authorization(monkeypatch,late,bad):
    (triggered,proof,marks,issues),a=script(monkeypatch,bad=bad,late=late)
    assert triggered and marks['locate.input']==1050 and marks['locate.request']==(150 if late else 100)
    assert proof['requests']==1 and proof['quality_samples']==20 and issues
    assert a['input']['code']==0 and a['x_dev']==(2 if bad else 0)


@pytest.mark.parametrize('code',['l2g','other',None])
def test_no_missing_or_reverse_request_as_approval(monkeypatch,code):
    (triggered,_,marks,_),a=script(monkeypatch,code=code)
    assert not triggered and 'locate.input' not in marks and a['input']['code']==2 and a['x_dev']==0.


def test_interrupted_hold_and_area_edge(monkeypatch):
    (_,_,marks,_),_=script(monkeypatch,interrupt=True)
    assert marks['locate.input']==1550
    s=loc.Input('Q27.1',loc.CLAUSES['Q27.1'])
    assert not s.sample(0,Item(x=210.,y=370.,speed=0.))['input']['inside']
    with pytest.raises(ValueError):
        loc.Input('Q27.1',loc.CLAUSES['Q27.2'])


def test_near_entry_is_not_a_completed_zone_entry(monkeypatch):
    (triggered,_,marks,_),_=script(monkeypatch,edge=179.5)
    assert not triggered and 'locate.enter' not in marks


@pytest.mark.parametrize('change',['permit','x_dev','start_ms','request_ms','low_ms','foreign','missing'])
def test_quality_timestamp_and_illegal_release_are_detected(monkeypatch,change):
    with pytest.raises(ValueError):
        script(monkeypatch,change=change)
