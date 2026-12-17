from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from adapter.tuning import Tuning
from module_parameters import tuning_allowed, tuning_target
from test_paused import fixture
from world_actions import Inbox


KEY = 'fixture/gain'
CHANGE = dict(role='control', version='C3.0.0', key=KEY, value=2.)
REQUEST = dict(tune=CHANGE, scene_epoch=9, at_ms=50, event='r')


def binding(effect='immediate', condition='静止时'):
    rule = dict(effect=effect, condition=condition, limits=dict(gt=0))
    return dict(ego='Ego_001', revision=1, scene_id=2, planning=dict(rules={}),
                control=dict(identity=dict(version='C3.0.0'), values={KEY:1.,'fixture/clock':True}, rules={KEY:rule}))


class Transport:
    def __init__(self, node, targets, observe):
        self.setter, self.getter = Future(), Future()
        self.observe = observe
        self.sent = []
        self.unique = lambda key: True

    def send(self, key, value):
        self.sent.append((key,value))
        return self.setter

    def read(self, key):
        return self.getter

    def value(self, reply):
        return reply

    def reply(self, success=True):
        self.setter.set_result(SimpleNamespace(result=SimpleNamespace(successful=success,reason='test')))


def engine(*args):
    return Tuning(None,'token',9,binding(*args),True,Transport)


def test_separate_ros_receipt_commit_and_readback():
    run = engine()
    start = run.step(100,True,[REQUEST],1.)
    assert start['latest'][0]['sent_ms'] == 100
    for node,value,stamp in [('/other',2.,1100),('/fixture',2.,1050),('/fixture',3.,1100),
                             ('/fixture',2,1100),('/fixture',2.,1150)]:
        run.observe(node, 'gain', value, stamp*1000000)
    assert not run.step(150,True,[],1.)['events']
    run.observe('/fixture','gain',2.,1150000000)
    assert run.step(200,True,[],1.)['events'][0]['effective_ms'] is None
    run.transport.reply()
    duplicate = run.step(250,True,[dict(REQUEST,event='again')],1.)
    assert duplicate['events'][-1]['status']=='rejected'
    assert len(run.transport.sent)==1 and duplicate['latest'][0]['effective_ms'] is None
    run.transport.getter.set_result(2.)
    final = run.step(300,True,[],1.)['latest'][0]
    assert final['before']==1. and final['effective_ms']==150 and final['confirmed_ms']==300
    assert start['latest'][0]['receipt'] is None and run.binding['control']['values'][KEY]==1.
    assert run.step(350,True,[dict(REQUEST,event='next',tune=dict(CHANGE,value=3.))],1.)['events'][0]['before']==2.


@pytest.mark.parametrize('case',['missing','conflict','rejected','service','readback','duplicate','moving'])
def test_missing_or_inconsistent_evidence(case):
    run = engine('conditional')
    first = run.step(100,True,[REQUEST],-.01)
    assert first['events'][0]['status']=='waiting_condition' and not run.transport.sent
    if case=='service':
        run.transport.send=lambda *x:None
    if case=='duplicate':
        run.transport.unique=lambda key:False
    run.step(150,True,[],0.)
    run.step(200,True,[],1. if case=='moving' else 0.)
    run.observe('/fixture','gain',2.,1200000000)
    if case!='missing':
        run.transport.reply(case!='rejected')
    if case=='conflict':
        run.transport.unique=lambda key:False
    run.transport.getter.set_result(1. if case=='readback' else 2.)
    result = run.step(250,True,[],1.)['latest'][0]
    assert result['effective_ms'] is None and result['status'] in ('unconfirmed','rejected')
    assert not run.current['control']


def test_unknown_condition_and_invalid_writes():
    run = engine('conditional','未知条件')
    assert run.step(100,True,[REQUEST],0.)['events'][0]['error']
    assert not run.transport.sent
    for patch in [dict(value=True),dict(value=-1),dict(version='C1.0.0'),dict(key='fixture/clock'),
                  dict(scope='scene'),dict(role='other')]:
        with pytest.raises(ValueError):
            tuning_target(binding(),dict(CHANGE,**patch))
    for req in [dict(REQUEST,scene_epoch=8),dict(REQUEST,at_ms=200)]:
        with pytest.raises(ValueError):
            run.step(150,True,[req],0.)


def test_live_guard_and_frozen_undo(tmp_path):
    ctl,job,send = fixture(tmp_path)
    job.binding = binding('next_start')
    current = ctl.latest(job)
    ctl.latest = lambda j:current
    current['packet']['frame']['tuning']=dict(ready=True,latest=[])
    for mode in ['baseline','platform_check','batch','formal','pilot',None]:
        job.manifest = dict(mode=mode)
        for field in [dict(tune=CHANGE),dict(save_tuning='r')]:
            with pytest.raises(ValueError,match='锁定'):
                send('r',**field)
    for key in ['baseline','batch_id','baseline_id']:
        assert not tuning_allowed({'mode':'manual',key:'x'})
    job.manifest=dict(mode='manual')
    with pytest.raises(ValueError):
        send('r',tune=CHANGE,trigger='malformed')
    assert send('r',tune=CHANGE) == send('r',tune=CHANGE)
    with pytest.raises(ValueError):
        send('r',tune=dict(CHANGE,value=3.))
    with pytest.raises(ValueError):
        send('save',save_tuning='r',revision=1,defaults_revision=0)
    send('undo',undo='r')
    assert not job.previews
    assert [e['event'] for e in Inbox(tmp_path,9).poll()] == ['r','undo']
    test = Tuning(None,job.token,9,job.binding,False,Transport)
    with pytest.raises(ValueError):
        test.step(100,True,[REQUEST],0.)
