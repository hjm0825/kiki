from copy import deepcopy
from types import SimpleNamespace
import json

import pytest

from adapter.editable_world import Owner, Receiver
from adapter.traffic_map import project, compare
from adapter.traffic_permits import wire
from business_elements import inspect


ELEMENTS = dict(A=dict(kind='traffic', zone=17, points=[[12,-2],[21,-2],[21,1],[12,1]],
                       entries=dict(west='p',east='q')),
                west=dict(kind='trigger', points=[[12,-2],[12,1]]),
                east=dict(kind='trigger', points=[[21,-2],[21,1]]),
                p=dict(kind='stop', points=[[14,0]]),
                q=dict(kind='stop', points=[[19,0]]),
                w=dict(kind='wait', points=[[13,0]]))


def event(mode='once', **opts):
    return dict(condition=dict(type='time',ms=0),
                actions=dict(send=dict(command=dict(op='permit',target='A',mode=mode,**opts))))


def callback(raw, t):
    return dict(raw=raw,observed_ms=t,monotonic_ns=1000+t)


def setup_world(**events):
    program=dict(elements=ELEMENTS,events=events)
    assert not inspect(ELEMENTS,dict(events=events),actors=set())['issues']
    owner=Owner('test',2,dict(front=2,rear=1,left=1,right=1),[],[],program=program)
    receiver=Receiver('test',2,program)
    sent=[]
    def step(ms,x=15,replies=(),after=(),tamper=False):
        state=SimpleNamespace(x=x,y=0,yaw=0,speed=0)
        packet=owner.step(ms,state,[],[],replies,sent.append)
        owner.permits.receive(after,'after')
        if tamper:
            packet['permits']['sends'].clear()
        receiver.accept(ms,packet,[],[],state)
        assert not packet['results']
        return packet
    return step,sent


def test_boundary_reentry_and_old_message():
    first=event()
    first['condition']=dict(type='region',target='A',edge='enter')
    old=event(replay_seq=1)
    old['condition']['ms']=300
    step,sent=setup_world(first=first,old=old)
    visits=[step(i*50,x)['permits']['visits']['A'] for i,x in enumerate([11,12,14,22,21,20.98])]
    assert visits[1]['entry']=='west' and visits[3]['exited_ms']==150
    assert visits[-1]['entry']=='east' and visits[-1]['visit']==2
    p=step(300,after=[callback(sent[0],300)])['permits']
    assert sent==[wire(17,50)]*2 and p['replies'][0]['candidates']==[1,2]
    assert p['last_reply']['seq'] is None and p['last_send']['visit']['visit']==2


def test_ack_deadline_and_mismatched_stamp():
    e=event('reply',interval_ms=100)
    e['actions']['send']['timeout_ms']=100
    step,sent=setup_world(ack=e)
    step(0)
    step(50,replies=[callback(wire(17,50),0)])
    f=step(100,replies=[callback(sent[0],50)])
    assert f['events'][0]['actions']['send']['completed_ms']==100 and len(sent)==1
    assert f['permits']['last_reply']['observed_ms']==50
    step,sent=setup_world(ack=e)
    step(0)
    step(50)
    assert step(100)['events'][0]['actions']['send']['status']=='failed' and len(sent)==1


def test_same_wire_never_stops_retry_or_confirms_effect():
    step,sent=setup_world(a=event('reply',interval_ms=100),b=event())
    step(0)
    assert step(50,replies=[callback(sent[0],0)])['permits']['last_reply']['seq'] is None
    step(100,after=[callback(wire(17,100),100)])
    f=step(150)
    action=f['events'][0]['actions']['send']
    assert action['status']=='done' and action['send_count']==2
    assert action['effective_ms'] is None and action['observed_ms'] is None


def test_periodic_until_count_none_and_wrong_number():
    tick=event('periodic',interval_ms=100,duration_ms=1000,send_zone=42)
    tick['actions']['send']['until']=dict(type='time',ms=200)
    step,sent=setup_world(tick=tick,three=event('count',interval_ms=100,count=3),off=event('none'))
    frames=[step(t) for t in range(0,351,50)]
    assert [r['sent_ms'] for f in frames for r in f['permits']['sends']]==[0,0,100,100,200]
    assert [m['point']['x'] for m in sent]==[42,17,42,17,17]
    assert frames[0]['events'][2]['actions']['send']['sent_ms'] is None
    with pytest.raises(RuntimeError,match='许可访问'):
        setup_world(a=event())[0](0,tamper=True)


@pytest.mark.parametrize('cmd',[dict(target='w'),dict(target=''),dict(send_zone=2**31),
                               dict(mode='count',count=0,interval_ms=100),
                               dict(mode='reply',interval_ms=75),dict(metadata=dict(expires_ms=-1))])
def test_invalid_permit(cmd):
    e=event()
    e['actions']['send']['command'].update(cmd)
    assert inspect(ELEMENTS,dict(events=dict(a=e)),actors=set())['issues']


def test_run_map_and_readback(tmp_path):
    source=tmp_path/'source.json'
    source.write_text('{"features":[]}')
    rows=deepcopy(ELEMENTS)
    rows['inactive']=dict(kind='stop',enabled=False,points=[[17,0]])
    path,expected=project(source,tmp_path,rows)
    items=json.loads(path.read_text())['features']
    assert [p['properties']['id'] for p in items]==['s_17','S_stop_p','S_stop_q']
    assert items[0]['geometry']['coordinates'][0][-1]==[12,-2]
    assert source.read_text()=='{"features":[]}'
    diff={}
    compare(SimpleNamespace(areas=[],nodes=[]),expected,{},diff)
    assert 'traffic' in diff
    rows['A']['enabled']=False
    assert project(source,tmp_path,rows)==(source,None)
