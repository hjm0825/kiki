from types import SimpleNamespace as Obj

import pytest

from adapter.tracker_core import State
from formal_dock_control import measure,stamp,precision


def test_later_odom_on_same_path():
    def point(x,v):
        return Obj(pose=Obj(position=Obj(x=x,y=0.)),longitudinal_velocity_mps=v)
    msg = Obj(header=Obj(frame_id='map'),trajectory=Obj(points=[point(0.,.5),point(.1,.1)]))
    states = {0:State(0.,0.,0.,1.),50:State(.05,0.,0.,1.)}
    tracker = dict(sequence=12,scene_epoch=1,task_id='s/1',reason='tracking',fault='',
                   sim_time=1.05,trajectory_stamp=1.,odom_stamp=1.05,target_speed=.3)
    frame = dict(sim_ms=100,speed=.9,plan_valid=True,plan_ms=0,target_speed=.5,
                 world=dict(token='s',epoch=1),outputs=dict(tracker=tracker,clock_origin_ms=1000,applied_task='s/1'),
                 control=dict(accepted=True,sequence=12,source_ms=50,throttle=0.,brake=.2))
    item = measure(frame,states,{0:msg},'s')
    assert item['same_path'] and item['planner']==.5 and item['tracker']==pytest.approx(.3)
    for key,v in [('sequence',11),('scene_epoch',2),('odom_stamp',1.),('trajectory_stamp',1.05),
                  ('task_id','s/2'),('target_speed',.5)]:
        changed = dict(frame,outputs=dict(frame['outputs'],tracker=dict(tracker,**{key:v})))
        with pytest.raises(ValueError):
            measure(changed,states,{0:msg},'s')
    with pytest.raises(ValueError):
        stamp(1.051,1000)


def test_comparison_to_float32_is_not_a_new_threshold():
    def point(x,v):
        return Obj(pose=Obj(position=Obj(x=x,y=0.)),longitudinal_velocity_mps=v)
    pts = [point(0.,.10000000149011612),point(1.,.10000000149011612)]
    msg = Obj(trajectory=Obj(points=pts))
    assert precision(msg,State(.5,0.,0.,0.),.1)=='仅门限编码值参与插值'
    pts[1] = point(1.,.75)
    assert precision(msg,State(.5,0.,0.,0.),.1)=='高于编码门限且有更高端点'
    assert precision(msg,State(0.,0.,0.,0.),.1)=='仅门限编码值参与插值'
    assert precision(msg,State(0.,0.,0.,0.),.3)=='未超原值'
