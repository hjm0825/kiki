"""离线构造 S 的输入，调用实际 ROS 序列化和反序列化，禁止发车和启动节点。"""
from collections import defaultdict
from copy import deepcopy
import gzip
import json
from types import SimpleNamespace

import pytest

from adapter.editable_world import Owner,Receiver,advance
from adapter.observation import Sensor
from adapter.traffic_permits import TOPIC,REPLY
from first_cases import observation
from formal import digest
from formal_native_inputs import frozen_car
from formal_scene import _source
from representative_business import inputs
from representative_business_probe import _trajectory
from representative_business_runtime import PERSON,ALT_PERSON,LOCATION,Runtime
from representative_business_safety import Sweep
from representative_business_trace import location_frame,capture
from representative_permit_proof import Visits
from representative_s04_replay import packet_before_receipt


@pytest.fixture(scope='module')
def rows():
    table=json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    return {n:table[(n-1)//3] for n in range(3181,4027,3)}


def memory(row):
    pytest.importorskip('rclpy')
    from adapter.recording import Wire
    from adapter.tad_ros_runtime import TadRosRuntime
    node=TadRosRuntime.__new__(TadRosRuntime)
    node.representative=Runtime(row)
    node.sensor=Sensor(observation())
    node.grid_spec=node.sensor.view.grid
    node.collision=False
    node.spec=frozen_car()
    node.sent=defaultdict(list)
    node.pub=defaultdict(lambda:SimpleNamespace(publish=lambda msg:None))
    node.pilot_inputs={}
    node.tf=SimpleNamespace(sendTransform=node.sent['/tf'].append)
    node.wire=Wire(None,1000)
    return node


def world(row):
    config=inputs(row)
    program=dict(elements=config['draft'].get('added',{}),events=config['draft'].get('events',{}))
    shape=frozen_car()['envelope_m']
    return (Owner('memory',3,shape,config['barriers'],[],program=program),
            Receiver('memory',3,program=program,shape=shape),program['elements'])


def echoed(packet,t):
    packet=deepcopy(packet)
    for rec in packet['events']:
        for action in rec['actions'].values():
            if action['effective_ms'] is not None:
                op=action['command']['op']
                action['observed_ms']=action['effective_ms']
                action['observation_source']='S_sensor_config' if op=='perception' else 'sdk_world'
    packet.update(traffic_time=None,traffic_received=False,observed_ms=t)
    return packet


@pytest.mark.parametrize('n,end',[(3181,17200),(3193,2000),(3208,1400),(3214,14100),
        (3226,52000),(3238,16200),(3271,1300),(3517,17200),(3901,1250)])
def test_serialized_requests_and_responses(n,end,rows):
    node=memory(rows[n])
    from pilot_readback import decode
    from formal_permit_conflict import GLOBAL
    from formal_dock import TOPIC as DISTANCE
    row=rows[n]
    owner,receiver,elements=world(row)
    visits=Visits(row,elements)
    log,seen,latest={},{},{}
    mirror=Runtime(row)
    issued={}
    for t in range(0,end+1,50):
        pose=_trajectory(row['clause'],t)
        node.state=pose
        node.sim_ms=node.wire.sdk_ms=t
        extra={}
        replies=[]
        if n==3208 and t==1150:
            send=issued[1100]['wire'][TOPIC][0]
            node.wire.save(REPLY,decode(send),'S.rx')
            replies=[dict(raw=issued[1100]['world']['permits']['sends'][0]['raw'],observed_ms=t,monotonic_ns=200)]
        packet=owner.step(t,pose,[],[],replies,node._signal,dispatch_ms=0,
                          channels={'perception':node.sensor.apply})
        extra['world']=packet
        if n==3901:
            extra['location_input']=node.representative.location(t,pose)['input']
        node._representative_inputs(extra)
        f=dict(extra,sdk_ms=t,sim_ms=t,x=pose.x,native_messages={'TRAFFIC':''},**node.wire.drain())
        f['world']=echoed(packet,t)
        latest.update({r['event']:r for r in f['world']['events']})
        if latest:
            f['world']['latest_events']=deepcopy(latest)
        restored=packet_before_receipt(f,t,log,seen)
        assert digest(restored)==digest(packet)
        receiver.accept(t,restored,[],[],pose,dispatch_ms=0)
        again=mirror.step(t,pose,world=restored)
        assert again==extra['representative_business']
        visits.step(f,again.get('global_permit'))
        if packet['permits']['sends']:
            issued[t]=f
        if n==3517:
            assert decode(f['wire'][DISTANCE][0]).data==again['dock']['input_m']
        if n==3271 and t==1100:
            assert decode(f['wire'][GLOBAL][0]).point.x==1
    proof,marks,issues,metric=visits.facts()
    if n==3208:
        assert proof['echoed']==[2] and sorted(issued)==[1000,1100] and not issues
    if n==3226:
        assert proof['visits']['A.1']['permit_before']==1
        assert metric['value']==1 and metric['ms']==marks['cross.B.1']
    if n in (3193,3271):
        assert proof['sends'][0]['valid'] is False
    if n==3214:
        assert not proof['sends'] and proof['visits']['A.1']['stop'] is None
    if issued:
        f=deepcopy(next(iter(issued.values())))
        f['wire'][TOPIC][0]['observed_sdk_ms']+=50
        with pytest.raises(ValueError):
            visits.step(f)


@pytest.mark.parametrize('n',[3901,3919])
def test_location_dropout_keeps_lease_speed_and_clock(n,rows):
    node=memory(rows[n])
    from adapter.tad_ros_runtime import _stamp,Clock,ControlLease,Header,TaskContext
    from representative_business_trace import Lease
    lease=Lease()
    row=rows[n]
    suppress=[]
    for t in range(0,5300,50):
        node.sim_ms=node.wire.sdk_ms=t
        pose=node.state=_trajectory(row['clause'],t)
        stamp=_stamp(t+1000)
        node._send('/clock',Clock(clock=stamp))
        node._truth(stamp,0.,0.)
        record=node.representative.step(t,pose)['location']
        sent=t==0 or t>=150 and (t-150)%100==0
        if sent:
            ctx=TaskContext(header=Header(stamp=stamp,frame_id='map'),scene_epoch=3,
                            task_id='memory/1',control_allowed=True)
            ctx.goal.header=ctx.header
            node._send('/sim/task_context',ctx)
            node._send('/sim/control_lease',ControlLease(header=Header(stamp=stamp,frame_id='base_link'),
                       scene_epoch=3,task_id='memory/1',enabled=True,sequence=1 if t==0 else 2+(t-150)//100))
        f=dict(sdk_ms=t,location_input=record['input'],navigation=dict(task='memory/1',active=True),
               lease_readback_step=t==100,task_start_ms=None if t<=100 else 150,
               world=dict(epoch=3),**vars(pose),**node.wire.drain())
        previous=deepcopy(lease)
        assert bool(location_frame(f,record,lease))==sent
        if t==150:
            bad=deepcopy(f)
            bad['wire'].pop('/sim/task_context')
            with pytest.raises(ValueError,match='成对'):
                location_frame(bad,record,previous)
        if record['suppressed']:
            suppress.append(t)
            assert set(LOCATION).isdisjoint(f['wire'])
            if t==100:
                f['wire']['/pose']=f['wire']['/chassis_info']
                with pytest.raises(ValueError):
                    location_frame(f,record,previous)
    assert lease.max_interval==150 and lease.sync==100 and lease.sequence==53
    assert suppress==(list(range(100,5100,50)) if n==3919 else [])
    assert len(node.sent['/tf'])==106-len(suppress)


@pytest.mark.parametrize('n,end',[(3661,350),(3676,400),(3901,1250),(3430,100)])
def test_actual_message_rename_and_stream_break(n,end,rows):
    row=rows[n]
    node=memory(row)
    owner,_,elements=world(row)
    again=Runtime(row)
    mirror=Sensor(observation())
    series=[]
    for ms in range(0,end+1,50):
        pose=node.state=_trajectory(row['clause'],ms)
        node.sim_ms=node.wire.sdk_ms=ms
        packet=owner.step(ms,pose,[],[],[],node._signal,dispatch_ms=0,channels={'perception':node.sensor.apply})
        for event in packet['results']:
            if event['command']['op']=='perception':
                assert not mirror.apply(ms,event['event'],event['command'])
        node.representative.step(ms,pose,world=packet)
        again.step(ms,pose,world=packet)
        traffic=packet['entities']
        _,polygons,_=node._traffic(None,traffic)
        ids=capture(again,node.observation,mirror,ms,pose,traffic,polygons)
        series.append(ids)
        if ids==[str(ALT_PERSON)]:
            assert traffic[0]['id']==PERSON==node.observation['original_objects'][0]['id']
    if n==3661:
        assert series[2:4]==[[str(PERSON)],[str(ALT_PERSON)]]
    if n==3901:
        assert series[2:22]==[None]*20 and series[22]==[]


def test_branch_and_static_approach(rows):
    check=Sweep(rows[3715],{})
    shape=check.shape
    pose=SimpleNamespace(x=150.,y=510.,yaw=0.,speed=0.)
    assert check.road(pose,pose,0)[0]>0.
    pose.x,pose.y=201.,525.
    assert check.road(pose,pose,0)[0]>0.
    pose.x=213.
    assert check.road(pose,pose,0)[1]==0.
    assert check.road(pose,pose,0)[2] is False


def test_dock_true_contact_and_clearance(rows):
    row=rows[3430]
    check=Sweep(row,inputs(row)['draft']['added'])
    pose=SimpleNamespace(x=195.,y=370.1,yaw=0.,speed=0.)
    check.step(0,pose,{}, {},{}, {},dict(script_contacts=[]))
    assert 'wall_dock_0' in check.result()['contacts']
    assert 'boundary' not in check.result()['contacts']
