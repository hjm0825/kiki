"""Q28-R1 S04 只读选样、临时场景、真实接入防漂移和动态反例。"""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from adapter import editable_world as world
from adapter.observation import Sensor
from business_elements import freeze as ordinary_freeze,write
from business_map import canonical
from first_cases import observation
from formal import digest
from formal_native_inputs import frozen_car,verify
from native_scene import scene_task
import representative_s04 as s04
from representative_s04_check import Workspace,sources
from representative_s04_wait import Restricted
from representative_s04_world import Crossing,Owner,Receiver,Runtime,program


@pytest.fixture(scope='module')
def rows():
    return sources()[0]


def pose(row,station=None,y=0.,v=0.,yaw=0.):
    axis = s04.roads.axis(row)
    x,y = axis.xy(axis.span[0] if station is None else station,y)
    return SimpleNamespace(x=x,y=y,yaw=axis.heading+yaw,speed=v)


def pair(row):
    cfg = program(row)
    shape = frozen_car()['envelope_m']
    return Owner('test',7,shape,[],[],program=cfg),Receiver('test',7,cfg,shape)


def world_packet(owner,t,where,**options):
    return json.loads(canonical(owner.step(t,where,[],[],**options)))


def test_selection_unchanged_and_not_dispatch(rows):
    assert tuple(rows)==s04.FIRST and sum(3 for row in rows.values())==123
    available = [n for n,row in rows.items() if not s04.blockers(row)]
    assert available==[1837,1891,1930,1954,1981,2020,2092,2119,2149,2194,2224,2269,2740,2812,2833,2983,3004]
    for n,row in rows.items():
        assert s04.matches(row) and s04.by_cid(digest(row))==row
        assert s04.definition(row)['first']==n
        assert not s04.matches(dict(row,seed=54))
        assert not s04.matches(dict(row,sensor_seed=True))
    assert rows[2443]['params']==dict(rows[2446]['params'],overtake=True)
    assert s04.hashes(rows[2443])==s04.hashes(rows[2446])
    assert not s04.matches(dict(rows[2443],params=rows[2446]['params']))
    with pytest.raises(ValueError):
        s04.definition(dict(rows[2983],params=dict(rows[2983]['params'],trigger_gap_m=3)))
    clone = s04.selected()[1837]
    clone['params']['gap_m'] = 100
    assert s04.selected()[1837]['params']['gap_m']==5


@pytest.mark.parametrize('n',[2251,2284,2446,2590,2677,3040,3052,3070,3088,3100,3118,3136,3154,3172])
def test_unsupported_inputs_cannot_be_routed(rows,n):
    row = rows[n]
    assert s04.blockers(row)
    with pytest.raises(ValueError,match='通道未核实'):
        pair(row)
    with pytest.raises(ValueError,match='接入未完成'):
        s04.validate({}, {},row)


def test_preserve_permission_audit_and_reopen(rows,tmp_path):
    workspace = Workspace(tmp_path,sources()[1])
    for n in (2251,2725):
        result = workspace.exercise(n,rows[n])
        assert result['file_check']=='地图审计阻断' and '借道授权需核对独立执行通道' in result['reason']
        assert 'loaded' not in result
    for n in (2020,2224,3004,3118,3172):
        result = workspace.exercise(n,rows[n])
        assert result['loaded'] and result['sealed']
        assert ('待核实' in result['file_check'])==bool(s04.blockers(rows[n]))
        assert ('traffic_map' in result)==(n==2224)
    site = workspace.sites[s04.hashes(rows[2251])[0]]
    site.audit['issues'].pop('pilot_follow')
    with pytest.raises(ValueError,match='场地'):
        s04.geometry(site,rows[2251])


def test_binding_goal_script_and_revision(rows,tmp_path):
    row = rows[1891]
    workspace = Workspace(tmp_path,sources()[1])
    site,scene,business,binding = workspace.create(1891,row)
    with pytest.raises(ValueError,match='关联原生对象'):
        ordinary_freeze(workspace.store,1891,site,[])
    snapshot = workspace.snapshot(1891,site,scene,business,scene_task(scene,site,frozen_car()))
    verify(scene,site,snapshot)
    info = s04.validate(snapshot,binding,row)
    assert info['s04']==program(row)['formal_s04']
    for key,value in [('step_ms',100),('scene_objects',[dict(id=1)]),('traffic_events',[{}]),
                      ('waypoints',[[0.,0.,0.]]),('coincident_goal_waypoints',[0]),
                      ('start_speed',.01),('traffic_random_seed',54),('goal_wgs84',[0.,0.]),
                      ('goal_pose',[1.,2.,0.]),('map_sha256',''),('ego_geometry',{}),
                      ('business_sha256',''),('scene_id',True),('pilot',{})]:
        with pytest.raises(ValueError):
            s04.validate(dict(snapshot,**{key:value}),binding,row)
    for key,value in [('weather',{}),('observation',dict(observation(),seed=4)),('barriers',[{}]),
                      ('ego','Ego_002'),('planning',dict(binding['planning'],overrides={'x':True}))]:
        with pytest.raises(ValueError):
            s04.validate(snapshot,dict(binding,**{key:value}),row)
    altered = deepcopy(snapshot)
    draft = altered['business']['draft']
    cmd = draft['events']['q22_follow']['actions']['spawn']['command']
    cmd['x'] += .1
    altered['business_sha256'] = digest(altered['business'])
    with pytest.raises(ValueError,match='业务变化'):
        s04.validate(altered,binding,row)
    with pytest.raises(ValueError,match='原生对象'):
        s04.freeze(workspace.store,1891,site,row,[dict(id=world.object_id(cmd))])
    with workspace.store.transaction() as db:
        write(db,1891,1,site.bundle.identity,s04.inputs(row)['draft'])
    with pytest.raises(ValueError,match='修订'):
        s04.freeze(workspace.store,1891,site,row)
    with workspace.store.transaction() as db:
        write(db,1891,0,'',s04.inputs(row)['draft'])
    with pytest.raises(ValueError):
        s04.freeze(workspace.store,1891,site,row)


def test_scene_traffic_xml_and_wrong_lane(rows,tmp_path):
    work = Workspace(tmp_path,sources()[1])
    row = rows[2983]
    site,scene,_,_ = work.create(2983,row)
    bad = tmp_path/'changed.xml'
    bad.write_text('<traffic/>')
    edited = SimpleNamespace(name=scene.name,map_path=scene.map_path,scenario_path=scene.scenario_path,traffic_path=bad)
    with pytest.raises(ValueError,match='原生任务'):
        s04.native_site(site,edited,row)
    site.source.references['ordinary_approach']['maxspeed'] = 1.23
    with pytest.raises(ValueError,match='路段'):
        s04.geometry(site,row)


def test_program_cannot_change_after_selection(rows):
    row = rows[1954]
    cfg = program(row)
    shape = frozen_car()['envelope_m']
    for key,value in [('formal_s04',dict(cfg['formal_s04'],implementation='0'*64)),('events',{}),
                      ('formal_obstacle',{}),('elements',{'foreign':{}})]:
        with pytest.raises(ValueError):
            Receiver('test',7,dict(cfg,**{key:value}),shape)
    with pytest.raises(ValueError):
        Owner('test',7,dict(shape,front=1.),[],[],program=cfg)
    with pytest.raises(ValueError):
        Owner('test',7,shape,[],[22],program=cfg)
    source = Owner('test',7,shape,[],[],program=cfg)
    cfg['events'].clear()
    assert world_packet(source,0,pose(row))['entities']


@pytest.mark.parametrize('n',[1837,2020,2224,2269,2740,2812,2833,2983,3004])
def test_live_sdk_readback_and_extra_commands(rows,n):
    row = rows[n]
    actual = pose(row)
    owner,sdk = pair(row)
    for ms in (0,50):
        packet = world_packet(owner,ms,actual)
        assert sdk.accept(ms,packet,[],[],actual)==packet['entities']
        assert all(o['source_ms']==ms and 'route' not in o for o in packet['entities'])
    with pytest.raises((ValueError,RuntimeError)):
        sdk.accept(50,packet,[],[],actual)
    with pytest.raises(ValueError):
        owner.step(100,actual,[],[dict(trigger='unplanned')])
    with pytest.raises(ValueError):
        owner.step(100,actual,[dict(id=1)],[])
    with pytest.raises(ValueError):
        owner.step(100,actual,[],[],patch={'external':{}})
    with pytest.raises(ValueError):
        owner.step(100,pose(row,v=float('nan')),[],[])
    with pytest.raises(ValueError):
        world_packet(pair(row)[0],0,pose(row,v=.1))


@pytest.mark.parametrize('key',['entity','route','contact','role','clock','proof','unexpected'])
def test_receiver_rejects_changed_world(rows,key):
    row = rows[2812]
    owner,sdk = pair(row)
    here = pose(row)
    packet = world_packet(owner,0,here)
    if key=='entity':
        packet['entities'][1]['x'] += .005
    if key=='route':
        packet['entities'][0]['route'] = [[0,0]]
    if key=='contact':
        packet['ego_contacts'].append({})
    if key=='role':
        packet['epoch'] += 1
    if key=='clock':
        packet['ms'] = 100
    if key=='proof':
        packet['s04']['trigger_ms'] = 0
    if key=='unexpected':
        packet['foreign'] = True
    with pytest.raises((ValueError,RuntimeError)):
        sdk.accept(0,packet,[],[],here)


def test_observation_uses_sdk_zero_not_navigation_dispatch(rows):
    config = s04.definition(rows[1837])
    info = dict(s04=config,condition_sha256=config['cid'],observation_ms=90000)
    def frame(t,dispatch=2300):
        return dict(failed=False,arrived=False,collision=False,task_start_ms=dispatch,
                    sim_ms=t,sdk_ms=t,world=dict(ms=t))
    assert s04.observation_end(info,frame(89950)) is None
    assert s04.observation_end(info,frame(90000))['status']=='observed'
    assert not s04.observation_end(info,dict(frame(90000),arrived=True))
    assert s04.observation_end(info,dict(frame(90000),collision=True))['collision']
    with pytest.raises(ValueError):
        s04.observation_end(info,frame(92300))
    with pytest.raises(ValueError):
        s04.observation_end(info,frame(90000,None))


def test_crossing_front_projection_drop_and_recovery(rows):
    row = rows[3004]
    p = row['params']
    car = frozen_car()
    axis = s04.roads.axis(row)
    sensor = Sensor(observation())
    owner,sdk = pair(row)
    gap = p['trigger_gap_m']
    center = axis.crossing-gap-car['envelope_m']['front']
    first = None
    missed = []
    for ms in range(0,11151,50):
        actual = pose(row) if ms==0 else pose(row,center-.01,yaw=.04 if ms==100 else 0.)
        packet = world_packet(owner,ms,actual,channels={'perception':sensor.apply})
        obj, = sdk.accept(ms,packet,[],[],actual)
        proof = packet['s04']
        if proof['trigger_ms'] is not None:
            first = first if first is not None else ms
            assert first==proof['trigger_ms']==100
        if ms<100:
            assert proof['trigger_ms'] is None and obj['speed']==0
        if 3100<=ms<8100:
            assert obj['speed']==0 and abs(axis.local(SimpleNamespace(**obj)).y)<1e-8
        if 4050<=ms<=4650:
            sample,log = sensor.step(ms,actual,[obj])
            if 4100<=ms<4600:
                assert log['capture']['missed']==[obj['id']]
                assert not sample.objects and not sample.cloud and not sample.grid.count(100)
                missed.append(ms)
            else:
                assert sample.objects and sample.cloud and sample.grid.count(100)
    assert len(missed)==10 and proof['stopped_ms']==3100 and proof['resume_ms']==8100
    assert proof['finished_ms']==11100 and obj['speed']==0


def test_missing_fault_channel_and_no_threshold_crossing(rows):
    row = rows[3004]
    actor = Crossing(row['params'],35.)
    for t in (0,50,100):
        items,proof,cmd = actor.step(t,28.)
        assert proof['trigger_ms'] is cmd is None and items[0]['speed']==0
    owner,_ = pair(row)
    world_packet(owner,0,pose(row))
    close = pose(row,26.)
    for t in range(50,4050,50):
        world_packet(owner,t,close)
    with pytest.raises(ValueError,match='漏检'):
        world_packet(owner,4050,close)


def test_curve_clearance_and_no_cut_in_before_trigger(rows):
    row = rows[2020]
    r = Runtime(row)
    proof = r.step(0,pose(row))['s04']
    assert abs(proof['longitudinal_m']-5.)<1e-7 and abs(proof['clearance_m']-5.)<1e-7
    for t in range(50,20051,50):
        proof = r.step(t,pose(row))['s04']
    assert proof['station_m']==pytest.approx(.05) and proof['turning']
    for n in (2740,2833):
        row = deepcopy(rows[n])
        r = Runtime(row)
        row['params']['trigger_gap_m'] = 1000
        r.step(0,pose(row))
        assert r.step(50,pose(row))['s04']['trigger_ms'] is None
        with pytest.raises(ValueError):
            r.step(150,pose(row))


def test_overtake_new_cars_atomic_and_rejection_sticky(rows,monkeypatch):
    row = rows[2725]
    for refuse in (False,True):
        runtime = Runtime(row)
        packet = runtime.step(0,pose(row))
        leader, = packet['entities']
        align = pose(row,leader['x']-150.,y=3.)
        if refuse:
            original = runtime.trial.command
            def collide(key,near,v,*args):
                if key==4:
                    near = leader['x']-150.-leader['length']/2
                return original(key,near,v,*args)
            monkeypatch.setattr(runtime.trial,'command',collide)
        packet = runtime.step(50,align)
        assert [o['script_id'] for o in packet['entities']]==([1] if refuse else [1,3,4])
        if refuse:
            assert packet['s04']['rejected']['ms']==50
            assert runtime.step(100,align)['s04']['rejected']==packet['s04']['rejected']
            assert set(runtime.trial.live)=={1}
        else:
            assert [a['created_ms'] for a in packet['entities']]==[0,50,50]
            assert packet['s04']['trigger_ms']==50


def test_junction_restarts_confirmation_and_never_assumes_signal(rows):
    row = rows[3154]
    gate = Restricted(row,frozen_car())
    local = SimpleNamespace(x=28.,y=0.,yaw=0.,speed=0.)
    line = gate.axis.stop_line
    for ms in range(0,5000,50):
        assert gate.step(ms,local,line-.4)[1]['confirmed_ms'] is None
    for ms in range(5000,12200,50):
        local.speed = .06 if ms in (5000,7000) else 0.
        _,p,_ = gate.step(ms,local,line-.4)
        if 7000<=ms<8050:
            assert p['confirmed_ms'] is None
        if ms<11050:
            assert p['release_request_ms'] is None
    assert p['release_request_ms']==11050 and p['cleared_ms'] is None and p['pending']==['红转绿']
    assert gate.step(12200,local,line+.1)[1]['early_crossing']


def test_probe_needs_same_event_and_measured_distance(rows):
    row = rows[3088]
    gate = Restricted(row,frozen_car())
    place = SimpleNamespace(x=10.,y=0.,yaw=0.,speed=.2)
    assert gate.step(0,place,12.)[1]['probe'] is None
    place.x += 1.
    assert gate.step(50,place,13.)[1]['trigger_ms'] is None
    for i in range(52):
        place.x = 11.+i*.01
        t = 100+50*i
        gate.probe(t,place,event='same',stopped=False,insufficient=False,blocked=True)
        record = gate.step(t,place,place.x+1.768)[1]
    assert record['trigger_ms']==2600 and record['probe']['remaining_m']==pytest.approx(1.49)
    with pytest.raises(ValueError):
        gate.probe(t+50,place,event='foreign',stopped=False,insufficient=False,blocked=True)
    with pytest.raises(ValueError):
        gate.step(t+50,place,13.)
