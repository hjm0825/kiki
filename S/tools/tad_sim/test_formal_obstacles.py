"""独立逐步回放正式静障条件，覆盖初始输入、无触发、拒放与回执篡改。"""
from copy import deepcopy
import gzip
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from adapter.editable_world import Owner,Receiver,object_id
from adapter.formal_obstacles import definition
import formal_scene

ROOT=Path(__file__).resolve().parents[2]
SHAPE=yaml.safe_load((ROOT/'vehicle/t100.yaml').read_bytes())['envelope_m']
ROWS=json.loads(gzip.decompress(formal_scene._source().read_bytes()))['conditions']


class Stream:
    def __init__(self,number):
        self.row=ROWS[number-1]
        self.initial=formal_scene.inputs(self.row)['barriers']
        self.spec=definition(self.row,self.initial,(130.,330.))
        p=dict(events={},elements={},formal_obstacle=self.spec)
        self.owner=Owner('fixture',19,SHAPE,self.initial,[],program=p)
        self.receiver=Receiver('fixture',19,p,SHAPE)
        self.ms=-50
        self.actions=[]
        self.frames=[]
        self.step(10,0)

    def step(self,s,speed,y=0,yaw=0,edit=None):
        self.ms+=50
        t=self.ms
        state=SimpleNamespace(x=130.+s,y=330.+y,yaw=yaw,speed=speed)
        packet=self.owner.step(t,state,[],[],dispatch_ms=0)
        if edit:
            edit(packet)
        expected=[('scene',r['event'],0,r['command']) for r in self.initial] if t==0 else []
        entities=self.receiver.accept(t,packet,[],expected,state,dispatch_ms=0)
        assert packet['entities']==entities
        self.actions.extend(r for r in packet['results'] if r['origin']=='formal')
        self.frames.append((t,state,packet))
        return packet


def test_frozen_scope_and_changed_clock():
    numbers=[i for i,r in enumerate(ROWS,1) if formal_scene.event_supported(r)]
    assert numbers==[5,*range(85,91),*range(208,212)]
    assert sum(map(formal_scene.implemented,ROWS))==208
    for i in numbers:
        row=ROWS[i-1]
        for key in ('id','trigger','seed'):
            assert not formal_scene.event_supported(dict(row,**{key:'changed'}))
        changed=deepcopy(row)
        changed['params']['borrow']='右'
        assert not formal_scene.event_supported(changed)
    stream=Stream(5)
    with pytest.raises(RuntimeError,match='时钟'):
        stream.owner.step(100,stream.frames[0][1],[],[],dispatch_ms=0)


def test_clearance_actual_time_and_reset():
    s=Stream(5)
    for _ in range(130):
        s.step(10,0)
    assert not s.actions
    s.step(30,1)
    for _ in range(116):
        s.step(31,0)
    assert not s.actions
    s.step(31,.051)
    for _ in range(120):
        s.step(31,.05)
    assert not s.actions
    packet=s.step(31,.05)
    assert not packet['entities']
    result,=s.actions
    assert result['command']==dict(op='remove',id=1) and result['target_created_ms']==0
    clock=packet['formal_obstacle']['clearance']
    assert clock['confirmed_ms']-clock['low_ms']==1000
    assert result['effective_ms']==clock['confirmed_ms']+5000
    s.step(32,1)
    assert len(s.actions)==1


def test_deceleration_and_lateral_motion_distinct():
    s=Stream(85)
    s.step(20,1.3)
    s.step(20.05,.9)
    for i in range(21):
        s.step(22+i*.05,1.000001)
    s.step(25,1)
    assert not s.actions
    assert not s.step(25.05,.94)['entities']
    s=Stream(86)
    s.step(27,1)
    s.step(27.05,.94,.5)
    assert not s.actions
    packet=s.step(27.1,.91,.79,.08)
    assert not packet['entities'] and s.actions[0]['effective_ms']==150


@pytest.mark.parametrize('n',range(87,91))
def test_add_effective_pose_and_gap(n):
    s=Stream(n)
    for i in range(21):
        s.step(11+i*.05,1,yaw=.12)
    result,=s.actions
    assert result['trigger_ms']==result['dispatch_ms']==result['effective_ms']==1050
    c=result['command']
    assert c['yaw']==.12
    gap=(c['x']-142)*math.cos(.12)+(c['y']-330)*math.sin(.12)-1-SHAPE['front']
    assert gap==pytest.approx((n-86)*5)
    s.step(12.05,1)
    assert len(s.actions)==1


@pytest.mark.parametrize('n',range(208,212))
def test_b_added_only_at_first_crossing(n):
    s=Stream(n)
    s.step(40,1,3)
    assert not s.actions
    out=s.step(40.05,1,3)
    assert len(out['entities'])==2
    result,=s.actions
    assert result['command']['id']==2
    assert out['formal_obstacle']['placement']['projected_gap_m']==pytest.approx((n-207)*5)
    s=Stream(n)
    s.step(39.97,1,1.48)
    out=s.step(40.02,1,1.5)
    assert out['formal_obstacle']['decision']['fire'] is False
    s.step(40.1,1,2.8)
    assert not s.actions


@pytest.mark.parametrize('case',['trigger','gap','effective','entry','command','second'])
def test_receipt_drift(case):
    s=Stream(208)
    s.step(40,1,3)
    def corrupt(packet):
        result=packet['results'][0]
        if case=='trigger':
            packet['formal_obstacle']['decision']['ms']-=50
        elif case=='gap':
            packet['formal_obstacle']['placement']['projected_gap_m']=6.
        elif case=='entry':
            result['target_created_ms']=0
        elif case=='effective':
            result['effective_ms']+=50
        elif case=='second':
            packet['results'].append(deepcopy(result))
        else:
            result['command']['x']+=.31
    with pytest.raises(RuntimeError):
        s.step(40.05,1,3,edit=corrupt)


def test_rejected_add_is_one_shot(monkeypatch):
    s=Stream(208)
    s.step(40,1,3)
    monkeypatch.setattr(s.owner,'execute',lambda *a:'实际落点或移动扫掠与实体冲突')
    packet=s.step(40.05,1,3)
    assert len(packet['entities'])==1 and s.actions[0]['effective_ms'] is None
    s.step(40.1,1,3)
    assert len(s.actions)==1

def audit(stream,alter=None):
    from formal_obstacle_review import ObstacleAudit
    audit=ObstacleAudit(stream.spec,SHAPE,19,[])
    barriers={object_id(a['command']):a['command'] for a in stream.initial}
    marks={}
    for t,q,packet in stream.frames:
        out=deepcopy(packet)
        if alter:
            alter(out)
        for r in packet['results']:
            audit.events.append(dict(sim_ms=t,object_id=object_id(r['command']),action='barrier',params=r))
        f=dict(sim_ms=t,world=out,objects=out['entities'],x=q.x,y=q.y,yaw=q.yaw,
               speed=q.speed,acceleration=0,task_start_ms=0,plan_valid=True,plan_ms=t)
        barriers=audit.check(f,barriers,marks)
        audit.observation(f,list(barriers),marks)
        audit.forwarded(t,t,[str(k) for k in barriers],marks)
    return audit.finish(marks),marks


@pytest.mark.parametrize('n',[5,85,86,*range(87,91),*range(208,212)])
def test_readback_audits_all_eleven(n):
    s=Stream(n)
    if n==5:
        s.step(30,1)
        for _ in range(121):
            s.step(30.05,.04)
    elif n==85:
        s.step(31,1)
        s.step(31.05,.9)
    elif n==86:
        s.step(33,1,1.2)
    elif n<=90:
        for i in range(21):
            s.step(15+i*.05,1,yaw=-.02)
    else:
        s.step(39.96,1,3.)
        s.step(40.01,1,3.)
    report,marks=audit(s)
    assert report['status']=='已生效' and marks['trigger']==marks['event_capture']==marks['event_forwarded']
    assert report['sensor_confirmed'] and report['planning_input_confirmed']


@pytest.mark.parametrize('damage',['deleted','target','time','position','decision'])
def test_audit_rejects_unreliable_raw_action(damage):
    s=Stream(209)
    s.step(39.96,1,3.)
    s.step(40.01,1,3.)
    def tamper(packet):
        if packet['ms']!=100:
            return
        a=packet['results'][0]
        if damage=='deleted':
            packet['results']=[]
        elif damage=='time':
            a['trigger_ms']+=50
        elif damage=='target':
            a['command']['id']=9
        elif damage=='position':
            a['command']['x']+=1
        else:
            packet['formal_obstacle']['decision']['fire']=False
    with pytest.raises(ValueError):
        audit(s,tamper)


def test_unmet_no_effect_or_bad_generation():
    s=Stream(210)
    s.step(40,1,.75)
    s.step(40.05,1,1.2)
    s.step(41,1,2.9)
    report,marks=audit(s)
    assert report['status']=='未触发' and 'section_40' in marks and 'trigger' not in marks
    s=Stream(5)
    key=object_id(s.initial[0]['command'])
    s.owner.live[key]['created_ms']=10
    with pytest.raises(ValueError,match='代次'):
        s.step(10.05,1)
