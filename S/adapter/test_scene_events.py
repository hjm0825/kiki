from copy import deepcopy
from types import SimpleNamespace

import pytest

from adapter.scene_events import Engine
from adapter.editable_world import Owner,Receiver


def actor(x,speed=1):
    return dict(x=x,y=0,speed=speed)


def rule(c,**values):
    return dict(condition=c,actions={'action':dict(command='go')},**values)


def sent(u,cmd):
    return {}


def test_composite_repeat_condition_and_fixed():
    condition=dict(type='all',items=[
        dict(type='speed',value=1,compare='ge'),
        dict(type='distance',points=[[20,0]],value=15,approaching=True)])
    events={'cross':rule(condition,limit=1)}
    def run(start,base=None,fixed=False):
        runner=Engine(events,baseline=base,fixed=fixed)
        observed=[]
        for i,(x,speed) in enumerate([(0,1),(4,1),(5,.5),(4,1),(7,1),(12,1),(4,1),(7,1)]):
            t=i*50
            frame=runner.step(t,{'ego':actor(x+start,speed)},lambda u,c:dict(completed_ms=t))
            observed.extend(frame)
        result,=observed
        return result
    original=run(0)
    assert original['trigger_ms']==200
    saved={'cross':[original]}
    live=run(2,saved)
    assert (live['trigger_ms'],live['time_drift_ms'],live['position_drift_m'])==(50,-150,1)
    replay=run(2,saved,True)
    assert replay['trigger_ms']==200 and replay['position_drift_m']==2
    assert replay['actions']['action']['sent_ms']==200


def test_disabled_copy_never_dispatches_or_changes_shared_actor():
    crossing=rule(dict(type='line',actor=1,points=[[1,-1],[1,1]]))
    duplicate=deepcopy(crossing)
    duplicate.update(enabled=False)
    duplicate['condition']['points']=[[2,-1],[2,1]]
    events={'原件':crossing,'副本':duplicate}
    for remove in (False,True):
        if remove:
            del events['副本']
        runner=Engine(events)
        calls=[]
        for t in (0,50,100,150):
            people={'ego':actor(0),1:actor(t/50)}
            runner.step(t,people,lambda uid,cmd:calls.append((uid,t)) or dict(completed_ms=t))
            assert people[1]==actor(t/50)
        assert calls==[(('原件',1,'action'),50)]


def test_parallel_and_observation_is_not_effect():
    island=dict(type='region',actor=5,edge='inside',points=[[5,-1],[6,-1],[6,1],[5,1]])
    events={'start':dict(condition=dict(type='time',ms=8000),actions={
        'pedestrian':dict(command='walk',until=island,timeout_ms=1500),
        'car':dict(command='brake'),
        'other':dict(command='start',after=['car']),
        'resume':dict(command='walk',wait=['pedestrian'],delay_ms=2000)})}
    def run(arrival,rejected=False):
        runner=Engine(events)
        calls=[]
        for t in range(0,12001,50):
            def send(uid,cmd):
                calls.append((uid[2],t))
                if uid[2]=='pedestrian':
                    return dict(error='未执行') if rejected else {}
                return dict(effective_ms=t,completed_ms=t)
            feedback={('start',1,'pedestrian'):dict(observed_ms=t)} if t==8100 else {}
            trace=runner.step(t,{'ego':actor(0),5:actor(5 if t>=arrival else 0)},send,feedback=feedback)
            if trace:
                last=trace[0]['actions']
        assert calls[:3]==[('pedestrian',8000),('car',8000),('other',8000)]
        return calls[3:],last
    for arrival in [8300,9000]:
        calls,record=run(arrival)
        assert calls==[('resume',arrival+2000)]
        assert record['pedestrian']['observed_ms']==8100
        assert record['pedestrian']['effective_ms'] is None
        assert record['pedestrian']['completed_ms']==arrival
    for arrival,rejected in [(10000,False),(8300,True)]:
        calls,record=run(arrival,rejected)
        assert not calls and record['resume']['status']=='blocked' and record['resume']['error']


def test_edges_state_link_and_manual():
    events={'line':rule(dict(type='line',target='entrance'),limit=2),
            'entry':rule(dict(type='region',edge='enter',target='zone')),
            'exit':rule(dict(type='region',edge='exit',target='zone')),
            'both':rule(dict(type='all',items=[dict(type='state',value=.05,hold_ms=100),dict(type='complete',event='entry')])),
            'manual':rule(dict(type='any',items=[dict(type='manual'),dict(type='time',ms=9999)]))}
    engine=Engine(events,dict(zone=dict(points=[[1,-1],[3,-1],[3,1],[1,1]]),entrance=dict(points=[[1,-1],[1,1]])))
    fired=[]
    for i,(x,v) in enumerate([(0,1),(2,1),(2,0),(2,-.06),(2,-.05),(2,0),(2,0),(0,1),(2,1)]):
        t=i*50
        fired.extend((t,e['event']) for e in engine.step(t,{'ego':actor(x,v)},lambda u,c:dict(completed_ms=t),
                                                          manual=['manual'] if i==3 else []))
    assert fired==[(50,'line'),(50,'entry'),(150,'manual'),(300,'both'),(350,'line'),(350,'exit')]
    with pytest.raises(ValueError,match='连续'):
        engine.step(400,{},sent)


def test_graph_and_readback():
    ev=dict(condition=dict(type='manual'),actions={'put':dict(command=dict(
        op='add',id=1,x=5,y=0,yaw=0,length=1,width=1,height=1))})
    program=dict(events={'gate':ev})
    owner=Owner('a',7,dict(front=1,rear=.5,left=.5,right=.5),[],[],program=program)
    state=SimpleNamespace(x=0,y=0,yaw=0,speed=0)
    manual=[dict(trigger='gate',scene_epoch=7,event='click',at_ms=0)]
    p=owner.step(0,state,[],manual)
    assert len(Receiver('a',7,program).accept(0,p,[],[],state,manual))==1
    wrong=deepcopy(p)
    wrong['events'][0]['trigger_ms']=1
    with pytest.raises(RuntimeError,match='记录不一致'):
        Receiver('a',7,program).accept(0,wrong,[],[],state,manual)
    ev['actions']['put']['wait']=['put']
    with pytest.raises(ValueError,match='成环'):
        Engine(**program)


def test_pending_reason_and_repeated_completion():
    ev=rule(dict(type='manual'),limit=2)
    ev['actions']['next']=dict(command='advance',wait=['action'])
    events={'start':ev,'end':rule(dict(type='complete',event='start'),limit=2)}
    clock=Engine(events)
    for t in range(0,201,50):
        def send(uid,cmd):
            return {} if t==0 else dict(completed_ms=t)
        frame=clock.step(t,{'ego':actor(0)},send,manual=['start'] if t in (0,150) else [],
                         feedback={('start',1,'action'):dict(completed_ms=t)} if t==50 else {})
        if t==0:
            actions=frame[0]['actions']
            assert actions['action']['waiting_for']=='缺少完成反馈'
            assert 'action' in actions['next']['waiting_for'] and actions['next']['sent_ms'] is None
        assert any(r['event']=='end' for r in frame)==(t in (50,150))
    with pytest.raises(ValueError,match='需要触发条件'):
        Engine({'draft':dict(targets=[])})
