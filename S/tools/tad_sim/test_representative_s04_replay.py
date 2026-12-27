"""只在内存构造归档形状。独立 ROS CDR 原件核对在 representative_s04_channels.py。"""
from copy import deepcopy
import math
import struct
from types import SimpleNamespace as Data

import pytest

from adapter import editable_world as world,weather
from adapter.adapter_core import convex_polygons_distance
from adapter.observation import Sensor
from first_cases import observation
from formal_native_inputs import frozen_car
import representative_s04 as s04
import representative_s04_replay as replay
from representative_s04_world import Owner,program


def point(x=0.,y=0.,z=0.):
    return Data(x=x,y=y,z=z)


def header(ms,name='map'):
    sec,ms = divmod(ms+1000,1000)
    return Data(frame_id=name,stamp=Data(sec=sec,nanosec=ms*10**6))


def fixture_messages(sample):
    ms = sample.ms
    base = header(ms,'base_link')
    objs = []
    for src in sample.objects:
        x,y,z = src['x'],src['y'],src['height']/2
        yaw = src['yaw']
        vx,vy = src['speed']*math.cos(yaw),src['speed']*math.sin(yaw)
        pose = Data(position=point(x,y,z),orientation=Data(x=0.,y=0.,z=math.sin(yaw/2),w=math.cos(yaw/2)))
        predictions = [Data(header=header(ms+100*i),point=point(x+vx*(i*.1),y+vy*(i*.1),z)) for i in range(101)]
        objs.append(Data(id=src['id'],label=src['kind'],heading=yaw,valid=True,pose_reliable=True,
                         velocity_reliable=True,space_frame='map',header=header(ms),pose=pose,
                         dimensions=point(src['length'],src['width'],src['height']),
                         velocity=Data(linear=point(vx,vy)),predicted_trajectory=predictions))
    origin = Data(position=point(-5.,-10.),orientation=Data(x=0.,y=0.,z=0.,w=1.))
    info = Data(origin=origin,width=600,height=400,resolution=.05)
    data = b''.join(struct.pack('<fff',*v) for v in sample.cloud)
    fields = [Data(name=k,offset=i*4,datatype=7,count=1) for i,k in enumerate('xyz')]
    return {replay.OBJECTS_TOPIC:Data(header=header(ms),objects=objs),
            replay.GRID:Data(header=base,info=info,data=bytearray(sample.grid)),
            replay.CLOUD:Data(header=base,height=1,width=len(sample.cloud),point_step=12,row_step=len(data),
                              data=data,is_dense=True,is_bigendian=False,fields=fields)}


class Example:
    def __init__(self,n):
        self.row = s04.selected()[n]
        self.shape = frozen_car()['envelope_m']
        x,y,yaw = s04.positions(self.row)['start']['pose']
        self.pose = Data(x=x,y=y,yaw=yaw,speed=0.)
        self.owner = Owner('offline',201,self.shape,[],[],program=program(self.row))
        self.weather = weather.Weather(dict(weather.factory(),override_file=True))
        self.sensor = Sensor(observation())
        self.frames = replay.Frames(self.row,'offline',201)
        self.latest = {}

    def frame(self,ms):
        packet = deepcopy(self.owner.step(ms,self.pose,[],[],channels={'perception':self.sensor.apply}))
        actors = packet['entities']
        sample,obs = self.sensor.step(ms,self.pose,actors)
        self.messages = fixture_messages(sample)
        obs.update(cdr_zlib={k:k for k in self.messages},occupied=sample.grid.count(100),
                   unknown=sample.grid.count(255),cloud_points=len(sample.cloud))
        for event in packet['events']:
            for a in event['actions'].values():
                if a['effective_ms'] is not None:
                    a.update(observed_ms=a['effective_ms'],observation_source='sdk_world')
            self.latest[event['event']] = event
        if self.latest:
            packet['latest_events'] = deepcopy(self.latest)
        packet.update(traffic_received=False,traffic_time=None,observed_ms=ms)
        c = min(convex_polygons_distance(world.ego_box(self.pose,self.shape),world.box(o)) for o in actors)
        native = dict(quality='valid',values=weather.factory()['initial'],file='generated')
        return dict(sim_ms=ms,sdk_ms=ms,task_start_ms=50 if ms else None,world=packet,
                    objects=deepcopy(actors),manual_requests=[],fixed_inputs=[],tuning=dict(events=[]),
                    navigation=dict(commands=[]),native_messages=dict(TRAFFIC=''),weather=self.weather.step(ms,native),
                    control=dict(accepted=False,throttle=0.,brake=0.,steer=0.,source_ms=None),
                    plan_ms=None,target_speed=None,plan_speed=None,plan_valid=False,
                    clearance=c,collision=False,observation=obs,grid_polygons=sample.polygons,**vars(self.pose))


@pytest.mark.parametrize('n',[1837,2020,2812,3004])
def test_clean_two_frames(monkeypatch,n):
    case = Example(n)
    monkeypatch.setattr(replay,'_ros',lambda key,kind:case.messages[key])
    for t in (0,50):
        case.frames.step(case.frame(t))
    assert case.frames.clock==case.frames.dispatch==50
    assert case.frames.result['observed_frames']==2
    # 路口初始车头至横穿线约 28.232 米，行人仍在 25 米视距外。
    assert bool(case.frames.result['first_visible_ms'])==(n!=3004)
    assert case.frames.result['missing_plan']==1 and not case.frames.result['contacts_ms']


def test_real_sensor_drop_and_release_distinct_from_visibility(monkeypatch):
    from representative_s04_probe import Reference
    case=Example(3004)
    route=Reference(case.row)
    monkeypatch.setattr(replay,'_ros',lambda key,kind:case.messages[key])
    for t in range(0,26000,50):
        case.pose=route.pose(t,None)
        case.frames.step(case.frame(t))
    proof=case.frames.result
    drop=proof['drop']
    stop=next(s['ms'] for s in proof['milestones'] if 'stopped_ms' in s['events'])
    assert drop['active_ms']==proof['missed_ms']==list(range(stop+1000,stop+1500,50))
    assert drop['released_ms']==[proof['recovered_after_drop']]==[stop+1500]
    assert drop['absent_ms']==[]


@pytest.mark.parametrize('field',['time','world','creation','foreign','initial','source','latest','weather',
                                  'truth','sensor','velocity','forecast','forecast_clock','grid','cloud','collision'])
def test_archive_damage_fails_closed(monkeypatch,field):
    case = Example(1837)
    frame = case.frame(0)
    monkeypatch.setattr(replay,'_ros',lambda key,kind:case.messages[key])
    msg, = case.messages[replay.OBJECTS_TOPIC].objects
    if field=='time':
        frame['sdk_ms'] = 50
    if field=='world':
        frame['world']['observed_ms'] = 50
    if field=='creation':
        frame['world']['entities'][0]['created_ms'] = 50
    if field=='foreign':
        frame['manual_requests'].append({'event':'external'})
    if field=='initial':
        frame['yaw'] = .1
    if field=='source':
        frame['world']['events'][0]['actions']['spawn']['observation_source'] = 'P1'
    if field=='latest':
        frame['world']['latest_events'] = {}
    if field=='weather':
        frame['weather']['native']['values']['rain_mmh'] = 12.
    if field=='truth':
        frame['objects'][0]['speed'] = 0.
    if field=='sensor':
        frame['observation']['capture']['ids'] = []
    if field=='velocity':
        msg.velocity.linear.x += .001
    if field=='forecast':
        msg.predicted_trajectory[-1].point.x += .001
    if field=='forecast_clock':
        msg.predicted_trajectory[3].header.stamp.nanosec += 1
    if field=='grid':
        case.messages[replay.GRID].data[100] ^= 1
    if field=='cloud':
        case.messages[replay.CLOUD].data += b'X'
    if field=='collision':
        frame['collision'] = True
    with pytest.raises((ValueError,RuntimeError)):
        case.frames.step(frame)


def test_damaged_second_frame_and_clock_do_not_interpolate(monkeypatch):
    case = Example(2983)
    monkeypatch.setattr(replay,'_ros',lambda key,kind:case.messages[key])
    case.frames.step(case.frame(0))
    with pytest.raises(ValueError):
        case.frames.step(dict(case.frame(50),sim_ms=100,sdk_ms=100))


@pytest.mark.parametrize('n,end,commands',[(2224,42100,42),(2119,40600,11)])
def test_world_replay_after_delayed_events(n,end,commands):
    """验证等待中、已生效、后续事件和许可的 SDK 标注剥离，只向内存列表写入。"""
    from representative_s04_probe import Reference
    case = Example(n)
    ref = Reference(case.row)
    sent = []
    count = 0
    for t in range(0,end+1,50):
        pose = ref.pose(t,None)
        packet = deepcopy(case.owner.step(t,pose,[],[],publish=sent.append))
        count += len(packet['results'])
        for record in packet['events']:
            for action in record['actions'].values():
                if action['effective_ms'] is not None:
                    action.update(observed_ms=action['effective_ms'],observation_source='sdk_world')
            case.latest[record['event']] = record
        packet.update(latest_events=deepcopy(case.latest),observed_ms=t,traffic_received=False,traffic_time=None)
        raw = case.frames._packet(t,dict(world=packet,native_messages={'TRAFFIC':''}))
        assert case.frames.receiver.accept(t,raw,[],[],pose)==packet['entities']
    assert count==commands and len(sent)==(1 if n==2224 else 0)
