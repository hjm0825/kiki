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
