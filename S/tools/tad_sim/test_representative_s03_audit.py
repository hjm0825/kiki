"""独立反例。不启动 P1、TAD Sim 或 ROS 节点。"""
from copy import deepcopy
from math import atan2,pi
from types import SimpleNamespace

import pytest

from adapter.adapter_core import convex_polygons_distance, oriented_box_corners
from adapter.editable_world import box, ego_box
from formal import digest
from formal_native_inputs import frozen_car
import representative_s03 as s03
from representative_s03_audit import Audit, Receipts
from representative_s03_events import pair, pose
from representative_s03_sweep import Sweep, actor_boundary, actor_wall, dynamic, motion, road_margin, static
import representative_s03_trace as trace

STOP = dict(throttle=0.,brake=1.,steer=0.)
DRIVE = dict(throttle=1.,brake=0.,steer=0.)


def test_arc_and_road_seams():
    car = frozen_car()
    shape = car['envelope_m']
    for n in (1066,1246):
        row = s03.conditions()[n]
        turns = s03.geo.turns(row)
        assert s03.blockers(row)
        assert s03.by_cid(digest(row))==row
        for arc in turns:
            for theta in (0.,.1,pi/4,pi/2):
                p = arc.pose(theta)
                poly = ego_box(p,shape)
                assert road_margin(turns,poly)>1.95
                for sign in (-1,1):
                    off = arc.pose(theta,sign*2.9)
                    assert road_margin(turns,ego_box(off,shape))<0
        for wall in s03.geo.walls(row):
            ref = s03.geo.arc_for(wall)
            a,b = ref.pose(.6),ref.pose(.61)
            low,hit,unsure = static(a,b,shape,lambda p:s03.geo.clearance(wall,p))
            assert low>0 and hit is None and not unsure
    with pytest.raises(ValueError):
        s03.by_cid('0'*64)


def test_static_crossing_between_samples():
    a,b = pose(40),pose(40.10)
    tiny = dict(left=.005,right=.005,front=.005,rear=.005)
    target = oriented_box_corners(190.05,370.,0.,.002,.01)
    def measure(poly):
        return convex_polygons_distance(poly,target)
    assert all(measure(ego_box(p,tiny))>0 for p in (a,b))
    low,hit,unsure = static(a,b,tiny,measure)
    assert low<=0 and hit==.5 and not unsure


def test_motion_clamps_speed_and_checks_endpoints():
    car = frozen_car()
    a,b = pose(40),pose(40+.5*3*.05**2,.15)
    at,bound = motion(car,a,b,DRIVE)
    assert at(.5).x==pytest.approx(190.+.5*3*.025**2)
    assert bound==pytest.approx(.0075)
    at,_ = motion(car,pose(40,.03),pose(40.00015),STOP)
    assert at(.5).x==pytest.approx(190.00015)
    at,_ = motion(car,pose(40,2.97),pose(40.14985,3.),DRIVE)
    assert at(.5).x==pytest.approx(190.07485)
    with pytest.raises(ValueError):
        motion(car,a,pose(40.004,.15),DRIVE)
    with pytest.raises(ValueError):
        motion(car,a,pose(40.00375,.14),DRIVE)
    with pytest.raises(ValueError):
        motion(car,a,b,dict(DRIVE,brake=float('nan')))


@pytest.mark.parametrize('key,sign',[('brake',-1),('throttle',1)])
def test_motion_nearly_constant_speed(key,sign):
    # 652 在 110700 ms 的实录制动量，以及同幅值驱动。
    car = frozen_car()
    v = .10000000149844863
    command = dict.fromkeys(STOP,0.)
    command[key] = 1.4413100704255277e-12
    acc = sign*3*command[key]
    end = v+acc*.05
    distance = v*.05+.5*acc*.05**2
    start = pose(40,v)
    at,_ = motion(car,start,pose(40+distance,end),command)
    assert at(.5).x==pytest.approx(190.+v*.025+.5*acc*.025**2,abs=1e-12)
    with pytest.raises(ValueError,match='实测速度'):
        motion(car,start,pose(40+distance,end+2e-8),command)
    with pytest.raises(ValueError,match='实测姿态'):
        motion(car,start,pose(40+distance+2e-8,end),command)


def test_actor_midpoint_and_turn_uncertainty():
    car = frozen_car()
    p = pose(40)
    actor = dict(length=.5,width=.5,x=190.,y=368.,yaw=0.)
    legs = [(0.,1.,190.,368.,0.,0.,4.)]
    for start in (368.,372.):
        assert convex_polygons_distance(ego_box(p,car['envelope_m']),box(dict(actor,y=start)))>0
    assert dynamic(car,p,p,STOP,actor,legs)==(0.,.5,False)
    wall = dict(length=.5,width=.5,x=190.,y=370.,yaw=0.)
    margin,t,uncertain = actor_wall(actor,legs,wall)
    assert margin==0. and t==pytest.approx(.375) and not uncertain
    clear = [(0.,1.,190.,368.,0.,0.,.05)]
    margin,t,uncertain = dynamic(car,p,p,STOP,actor,clear)
    assert margin==pytest.approx(2.-.05-.25-car['envelope_m']['right'])
    assert t is None and not uncertain
    legs = [(0.,1.,190.,369.45,pi/2,0.,0.)]
    margin,t,uncertain = actor_wall(actor,legs,wall)
    assert margin<0 and t is None and uncertain
    with pytest.raises(ValueError):
        dynamic(car,p,p,STOP,actor,[(.2,1.,190.,368.,0.,0.,4.)])


def test_removal_preserves_prior_interval_and_creation_does_not_backdate():
    row = s03.conditions()[1789]
    car = frozen_car()
    a,b = pose(40,1.5),pose(40+.05*1.5-.5*3*.05**2,1.35)
    actor = dict(id=8,kind='static',length=.01,width=.1,x=190.+car['envelope_m']['front']+.04,
                 y=370.,yaw=0.)
    scan = Sweep(row,car)
    scan.step(0,a,STOP,{}, {8:actor}, [])
    scan.step(50,b,STOP,{8:actor},{},[])
    assert scan.result()['contacts']['object_8']['ms']==50
    assert scan.result()['contacts']['object_8']['interval_start']==0
    scan = Sweep(row,car)
    scan.step(0,a,STOP,{},{},[])
    past = dict(actor,x=190.-car['envelope_m']['rear']+.04)
    scan.step(50,b,STOP,{}, {8:past}, [])
    assert not scan.result()['contacts'] and not scan.result()['unresolved']
    with pytest.raises(ValueError):
        scan.step(150,b,STOP,{}, {}, [])


def test_real_source_required_and_layers_stay_separate():
    r = Receipts()
    record = dict(source='S.monitor',clock_origin_ms=1000,observed_sdk_ms=50,sequence=5)
    item = SimpleNamespace(obstacle_id='1',predicted_trajectories=[SimpleNamespace(points=[0]*101)])
    msg = SimpleNamespace(header=SimpleNamespace(timestamp=1.),obstacles=[item])
    r.source(0,['1'],3)
    with pytest.raises(ValueError):
        r.bridge(50,dict(record,source='S.rx'),msg)
    with pytest.raises(ValueError):
        r.bridge(0,record,msg)
    with pytest.raises(ValueError):
        r.source(100,['1'],3)
    for change in ('id','prediction','duplicate','source'):
        broken = deepcopy(msg)
        if change=='id':
            broken.obstacles[0].obstacle_id = '2'
        elif change=='prediction':
            broken.obstacles[0].predicted_trajectories[0].points.pop()
        elif change=='duplicate':
            broken.obstacles.append(item)
        else:
            broken.header.timestamp = 1.1
        with pytest.raises(ValueError):
            r.bridge(50,record,broken)
    r.bridge(50,record,msg)
    assert r.result()['transitions'][0]['ld'] is None
    assert r.result()['transitions'][0]['grid'] is None
    invalid = SimpleNamespace(header=msg.header,obstacle_map_valid=False,failure_reason='unknown')
    r.bridge(50,record,invalid,grid=True)
    assert r.result()['invalid_grid'][0]['reason']=='unknown' and not r.grids
    invalid.obstacle_map_valid = True
    invalid.occupied_cells = [0,1]
    with pytest.raises(ValueError):
        r.bridge(50,record,invalid,grid=True)
    invalid.occupied_cells.append(2)
    r.bridge(50,record,invalid,grid=True)
    snap = dict(sample_ms=0,objects=1,snapshot_ms=40,received_ms=20)
    with pytest.raises(ValueError):
        r.marker(50,record,dict(snap,objects=0))
    with pytest.raises(ValueError):
        r.marker(50,record,dict(snap,received_ms=41))
    r.marker(50,record,snap)
    r.source(50,[],0)
    result = r.result()
    assert result['counts']==dict(samples=2,forwarded=1,grid=1,ld=1)
    assert result['visible']['1']['ld_snapshot']['received_ms']==20
    assert result['transitions'][1]['forwarded'] is None


def test_first_hit_uses_actual_heading_and_first_transition():
    row = s03.conditions()[1516]
    review = Audit(row,row['id'],1)
    review.previous = pose(55.)
    p = pose(55.22)
    p.yaw = .04
    world = dict(formal_obstacle=dict(fired_ms=50),results=[])
    review.check_first(50,p,world)
    p.yaw = 0.
    with pytest.raises(ValueError):
        review.check_first(50,p,world)
    review.previous = None
    p.yaw = .04
    with pytest.raises(ValueError):
        review.check_first(50,p,world)


def test_unsupported_wall_cannot_become_empty_road():
    row = s03.conditions()[1066]
    review = Audit(row,row['id'],1)
    owner,_,_ = pair(row)
    p = pose(10)
    w = owner.step(0,p,[],[])
    with pytest.raises(ValueError,match='解析墙'):
        review.step(dict(vars(p),world=w,sim_ms=0,sdk_ms=0,manual_requests=[],fixed_inputs=[],
                         tuning=dict(events=[])))


def test_mesh_is_seamless_and_preserves_logical_walls():
    walls = s03.inputs(s03.conditions()[1246])['s03_walls']
    assert len(walls)==4
    for wall in walls:
        blocks = s03.geo.mesh(wall)
        assert len(blocks)==192
        for i,part in enumerate(blocks):
            assert sum(part[j-1][0]*y-part[j-1][1]*x for j,(x,y) in enumerate(part))>0
            if i:
                shared = set(map(tuple,blocks[i-1]))&set(map(tuple,part))
                assert len(shared)==2
    left = walls[0]
    assert s03.geo.occludes(left,(189.,372.),(191.,372.))
    assert not s03.geo.occludes(left,(189.,372.),(190.,372.))
    assert not s03.geo.occludes(left,(189.,372.),(189.,371.))
    assert not s03.geo.occludes(left,(189.,370.),(191.,370.))
    tapered = s03.inputs(s03.conditions()[1426])['s03_walls'][0]
    assert s03.geo.mesh(tapered)==[tapered['points']]
    assert not s03.geo.occludes(tapered,(190.,370.),(195.,371.))
    assert s03.geo.occludes(tapered,(190.,370.),(195.,372.))
    with pytest.raises(ValueError):
        s03.geo.occludes(tapered,(190.,370.),(190.,370.))


def test_nominal_continuous_geometry_and_second_turn_witness():
    from representative_s03_geometry_check import centered
    shape = frozen_car()['envelope_m']
    rows = s03.conditions()
    curve = centered(rows[1246],shape)
    assert curve['parts']==506
    assert min(item['lower_m'] for item in curve['minimum'].values())==pytest.approx(.104066,abs=.000001)
    assert {k:v['sample'] for k,v in curve['second_wall_sample'].items()}=={'left':63,'right':90}
    gate = centered(rows[652],shape)
    assert gate['minimum'][1]['lower_m']==pytest.approx(1.-shape['left'])
    assert gate['minimum'][2]['lower_m']==pytest.approx(1.-shape['right'])


def test_original_two_metre_diagonal_fails_but_waiting_pose_does_not():
    rows = s03.conditions()
    actor = s03.Runtime(rows[1555]).spawn
    parked = s03.Runtime(rows[1558]).spawn
    low,hit,uncertain = actor_boundary(parked,[(0.,1.,parked['x'],parked['y'],pi,0.,0.)])
    assert low>0 and hit is None and not uncertain
    for d in (2.,1.8):
        leg = (0.,1.,188.,370.,atan2(d,-6.),-6.,d)
        low,hit,uncertain = actor_boundary(actor,[leg])
        assert not uncertain
        if d==2.:
            assert low==pytest.approx(-.0859867538) and hit==1.
        else:
            assert low==pytest.approx(.1448522800) and hit is None


def test_closed_trace_does_not_bypass_identity(monkeypatch):
    row = s03.conditions()[652]
    with pytest.raises(ValueError,match='关闭台账'):
        trace.recorded(None,'unknown',row)
    calls = []
    def identity(catalog,token,actual):
        assert (catalog,token,actual)==('ledger','token',row)
        calls.append('identity')
        return 'run','info','config'
    def service(run,actual,info,config):
        assert (run,actual,info,config)==('run',row,'info','config')
        calls.append('trace')
        return 'checked'
    monkeypatch.setattr(trace,'identity',identity)
    monkeypatch.setattr(trace,'trace',service)
    assert trace.recorded('ledger','token',row)=='checked' and calls==['identity','trace']


def test_serialize_and_audit_stationary_frames():
    pytest.importorskip('rclpy')
    from probes.formal_wall_gap_check import runtime
    from representative_s03_wire import sample

    for n in (652,1516,1555,1576,1762,1789):
        row = s03.conditions()[n]
        review = Audit(row,row['id'],1)
        owner,_,_ = pair(row)
        p = pose(10)
        node = runtime(review.shape)
        for t in (0,50):
            w = owner.step(t,p,[],[],channels={'perception':node.sensor.apply})
            sample(node,t,p,w['entities'])
            frame = dict(vars(p),world=w,sim_ms=t,sdk_ms=t,manual_requests=[],fixed_inputs=[],
                         tuning=dict(events=[]),control=STOP,task_start_ms=None,collision=False,
                         arrived=False,objects=w['entities'],acceleration=0.,observation=node.observation)
            review.step(frame)
        result = review.result()
        assert result['sweep']['intervals']==1 and not result['sweep']['contacts']
        assert result['receipts']['counts']==dict(samples=2,forwarded=0,grid=0,ld=0)
        assert 'dispatch' in result['gaps']


@pytest.mark.parametrize('s,hidden',[(45.,False),(45.1,True),(50.,True),(54.9,True),(55.,False)])
def test_measured_long_passage_range_and_clipped_walls(s,hidden):
    pytest.importorskip('rclpy')
    from probes.formal_wall_gap_check import runtime
    from representative_s03_wire import sample
    row = s03.conditions()[973]
    review = Audit(row,row['id'],1)
    owner,_,_ = pair(row)
    p = pose(s)
    node = runtime(review.shape)
    w = owner.step(0,p,[],[],channels={'perception':node.sensor.apply})
    sample(node,0,p,w['entities'])
    frame = dict(vars(p),world=w,sim_ms=0,sdk_ms=0,manual_requests=[],fixed_inputs=[],
                 tuning=dict(events=[]),control=STOP,task_start_ms=None,collision=False,
                 arrived=False,objects=w['entities'],acceleration=0.,observation=node.observation,
                 outputs=dict(steer_deg=0.))
    review.step(frame)
    data = review.result()['long_passage']
    assert data['both_visible_ms']==data['no_end_in_view_ms']==([0] if hidden else [])
    assert not data['exposed'] and not data['both_linked_ms']


@pytest.mark.parametrize('n,end_ms',[(1516,8000),(1762,1150),(1789,6200)])
def test_synthetic_event_frame_chain(n,end_ms):
    """从触发前 2 mm 静止起步，按 T100 真实积分通过阈值，保持静止至关键事件后。"""
    pytest.importorskip('rclpy')
    from probes.formal_wall_gap_check import runtime
    from representative_s03_wire import sample

    row = s03.conditions()[n]
    audit = Audit(row,row['id'],1)
    owner,_,_ = pair(row)
    node = runtime(audit.shape)
    start = (57.-audit.shape['front'] if n==1516 else 50.)-.002
    for t in range(0,end_ms+1,50):
        p = pose(start+min(t//50,2)*.00375,.15 if t==50 else 0.)
        w = owner.step(t,p,[],[],channels={'perception':node.sensor.apply},
                       dispatch_ms=None if t==0 else 0)
        sample(node,t,p,w['entities'])
        frame = dict(vars(p),world=w,sim_ms=t,sdk_ms=t,manual_requests=[],fixed_inputs=[],
                     tuning=dict(events=[]),control=DRIVE if t==50 else STOP,task_start_ms=0,
                     collision=False,arrived=False,objects=w['entities'],
                     acceleration={50:3.,100:-3.}.get(t,0.),observation=node.observation)
        audit.step(frame)
    result = audit.result()
    assert not result['sweep']['contacts'] and not result['sweep']['unresolved']
    assert result['marks']['trigger']==50 and result['receipts']['counts']['forwarded']==0
    assert result['gaps'] and all('快照' in gap for gap in result['gaps'])
    if n==1516:
        assert result['marks']['hold']==1400 and result['marks']['s03_resume']==6400
        assert result['marks']['actor_displaced']==100
        assert result['marks']['s03_cross']<result['marks']['crossing_visible']<result['marks']['crossed']
    elif n==1762:
        assert result['missed_ms']==list(range(50,1050,50))
        assert any(row['action']=='perception' for row in audit.index)
    else:
        assert result['marks']['s03_clear']==6100 and result['actions'][-1]['target_created_ms']==50
        assert result['stops']==[dict(low=100,confirmed=1100)]
