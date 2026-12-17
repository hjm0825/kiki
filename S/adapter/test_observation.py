import math

import pytest

from adapter.adapter_core import Pose2D, oriented_box_corners
from adapter.observation import Sensor
from adapter.sensor_config import factory
from adapter.visibility import View

ORIGIN = Pose2D(0.,0.,0.)


def actor(k=1,x=5.,y=0.,length=2.,width=1.,yaw=0.):
    return dict(id=k,x=x,y=y,length=length,width=width,height=1.,yaw=yaw,speed=0.,kind='vehicle')


def cell(grid,x,y):
    return grid[math.floor((y+10)*20)*600 + math.floor((x+5)*20)]


def test_hidden_and_partial_surfaces():
    view = View(factory())
    truck = actor()
    hidden = actor(3,7.,0.,.5,.5,.7854)
    wide = actor(2,10.,0.,2.,6.)
    assert view.observe(ORIGIN,[truck]) == view.observe(ORIGIN,[truck,hidden])
    ref = view.observe(ORIGIN,[truck,wide])
    assert view.observe(ORIGIN,[hidden,truck,wide]) == view.observe(ORIGIN,[truck,hidden,wide]) == ref
    objects, _, cloud, grid = ref
    assert cell(grid,10,0) == 255 and cell(grid,3,0) == 0
    assert len(objects) == 2 and cell(grid,10,objects[1]['y']) == 100
    assert all(abs(y) >= .125*x-1e-9 for x,y,z in cloud if x>8)
    seen, _, _, grid = view.observe(ORIGIN,[truck,dict(hidden,y=3.)])
    assert [o['id'] for o in seen] == [1,3] and cell(grid,7,3) == 100
    view = View(dict(factory(),front_m=24))
    objects, _, cloud, grid = view.observe(ORIGIN,[actor(1,25.1,0.,2.,2.,math.pi/4)])
    o, = objects
    assert cell(grid,o['x'],o['y']) == 100
    assert max(x for x,y in oriented_box_corners(o['x'],o['y'],o['yaw'],o['length']/2,o['width']/2)) <= 24+1e-8
    assert max(x for x,y,z in cloud) <= 24+1e-8


def test_pose_range_grid_and_occlusion_are_independent():
    cfg = dict(factory(),x_m=2.,y_m=1.,yaw_deg=90.,front_m=5.,blind_m=1.,fov_deg=90.)
    view = View(cfg)
    pose = Pose2D(20.,30.,math.pi/2)
    rows = [actor(1,16.,32.,.4,.4),actor(2,18.9,32.,.2,.2),actor(3,24.,32.),actor(4,10.,32.)]
    targets, _, _, grid = view.observe(pose,rows)
    assert [a['id'] for a in targets] == []  # blind object still blocks the ray
    targets, _, _, grid = view.observe(pose,[rows[0],*rows[2:]])
    assert [a['id'] for a in targets] == [1]
    assert cell(grid,2,4) == 100 and cell(grid,2,1) == cell(grid,2,-4) == 255
    assert cell(grid,2,2.5) == 0
    spec = dict(width=100,height=80,resolution=.1,origin_x=-2.,origin_y=-4.)
    targets,_,_,raw = View(dict(cfg,grid=spec)).observe(pose,[dict(rows[0],x=17.)])
    assert raw[70*100+40] == 100 and targets[0]['x'] == pytest.approx(17.)
    targets,_,_,raw = View(dict(cfg,mode='truth')).observe(pose,rows)
    assert len(targets) == 4 and 255 not in raw
    assert not View(dict(factory(),fov_deg=270)).observe(ORIGIN,[actor(x=-4.)])[0]


@pytest.mark.parametrize('cells',range(28,57,2))
def test_no_phantom_row(cells):
    grid = View(factory()).observe(ORIGIN,[actor(width=cells*.05)])[3]
    assert grid.count(100) == 40*cells


def test_first_entry_and_no_future_script():
    for mode in ('truth','ideal','simulated'):
        view = View(dict(factory(),mode=mode))
        obj = actor(1,50.,0.,2.,2.)
        for x in (10,24,24.001):
            pose = Pose2D(x,0.,0.)
            result = view.observe(pose,[obj])
            assert result == view.observe(pose,[dict(obj,route=[[55.,0.]],remove_at_ms=100)])
            targets,_,cloud,grid = result
            assert bool(targets) == bool(cloud) == (mode=='truth' or x>24)
            assert (100 in grid) == (x>24)


def test_frequency():
    sensor = Sensor(dict(factory(),hz=7))
    updates = [t for t in range(0,1000,50) if sensor.step(t,ORIGIN,[])[0]]
    assert updates == [0,150,300,450,600,750,900]

def command(action,**kw):
    return dict(op='perception',ego='Ego_001',action=action,**kw)


def test_deterministic_perturbation_and_delay():
    def run(seed):
        sensor = Sensor(dict(factory(),mode='simulated',noise_m=.2,delay_ms=80,false_rate=1.,seed=seed))
        steps = [sensor.step(ms,Pose2D(ms/100.,0,0),[actor()]) for ms in range(0,201,50)]
        assert steps[0][1]['state'] == steps[1][1]['state'] == 'pending'
        sample, log = steps[2]
        assert log['delivered_ms'] == 100 and log['sample_ms'] == 0 and log['pose']['x'] == 0
        assert sample.objects[0]['x'] == pytest.approx(5+steps[0][1]['capture']['offsets_m']['1'][0])
        assert len(sample.objects) == 2 and steps[0][1]['capture']['false_ids'] == [3<<30]
        return steps
    assert run(17) == run(17) != run(18)


def test_empty_interrupt_recovery_expiry_and_late():
    sensor = Sensor(factory())
    assert sensor.step(0,ORIGIN,[])[1]['state'] == 'empty'
    sensor.apply(50,'lag',command('perturb',values=dict(delay_ms=150)))
    sensor.step(50,ORIGIN,[actor()])
    sensor.apply(100,'drop',command('interrupt'))
    sample, log = sensor.step(100,ORIGIN,[actor()])
    assert not sample and log['state']=='interrupted' and log['capture'] is None
    assert log['discarded']==[dict(ms=50,reason='interrupt')]
    assert sensor.step(150,ORIGIN,[actor()])[0] is None
    sensor.apply(200,'up',command('recover'))
    sample, log = sensor.step(200,ORIGIN,[actor()])
    assert sample.ms == log['recovered_delivery_ms'] == log['recovery_ms'] == 200
    sensor.apply(250,'lag2',command('perturb',values=dict(delay_ms=100),frames=1))
    assert not sensor.step(250,ORIGIN,[actor()])[0]
    assert sensor.step(300,ORIGIN,[])[1]['state']=='empty'
    sample, log = sensor.step(350,ORIGIN,[])
    assert sample.ms == 350 and log['discarded']==[dict(ms=250,reason='late')]
    sensor = Sensor(dict(factory(),mode='simulated',delay_ms=150,ttl_ms=50))
    for t in (0,50,100):
        sample, log = sensor.step(t,ORIGIN,[actor()])
        assert not sample
    assert log['state']=='expired' and log['discarded']==[dict(ms=0,reason='expired')]


@pytest.mark.parametrize('n',[1,2,5,10,20])
def test_wall_miss_in_update_cycles(n):
    sensor = Sensor(factory())
    sensor.apply(0,'wall',command('perturb',values=dict(miss_rate=1.),target_id=1,frames=n))
    for t in range(0,n*50+1,50):
        sample, log = sensor.step(t,ORIGIN,[actor(y=2.),actor(2,y=-2.)])
        if t < n*50:
            assert log['capture']['missed']==[1] and log['capture']['ids']==[2]
            assert cell(sample.grid,5,2)==255 and cell(sample.grid,5,-2)==100
            assert all(y<0 for x,y,z in sample.cloud)
        else:
            assert len(sample.objects)==2 and log['recovered_delivery_ms']==n*50


def test_command_evidence():
    from adapter.editable_world import Owner, Receiver, validate, schedule
    from types import SimpleNamespace
    cmd = command('interrupt',frames=1)
    event = dict(condition=dict(type='time',ms=0),actions=dict(cut=dict(command=cmd)))
    program = dict(events=dict(outage=event))
    shape = dict(front=1.,rear=1.,left=.5,right=.5)
    state = SimpleNamespace(x=0.,y=0.,yaw=0.,speed=0.)
    owner = Owner('run',1,shape,[],[],program=program)
    receiver = Receiver('run',1,program,shape)
    sensor = Sensor(factory())
    for t in (0,50):
        packet = owner.step(t,state,[],[],channels={'perception':sensor.apply})
        assert receiver.accept(t,packet,[],[],state)==[]
        sample, log = sensor.step(t,state,[])
        assert (sample is None)==(t==0)
        assert log['transitions'][0]['effective_ms']==t
    with pytest.raises(ValueError):
        schedule([dict(command=cmd,event='bad',at_ms=0)])
    for bad in (dict(cmd,ego='Ego_002'),dict(cmd,frames=0),command('recover',frames=1),
                command('perturb',target_id=1,values=dict(delay_ms=50))):
        with pytest.raises(ValueError):
            validate(bad)
