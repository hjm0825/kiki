"""帧间几何、干预与新输入的时间顺序。"""
import math
from types import SimpleNamespace

import pytest
import yaml

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import ego_box,box
from first_trace import T100
from formal_sweep import examine,midpoint
from formal_obstacle_review import ObstacleAudit
from formal_review import verdict
from test_formal_review import plan,waiting


def test_clear_endpoints_but_curving_contact():
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    radius=math.hypot(shape['front'],shape['left'])
    a=SimpleNamespace(x=178.7084327501543,y=332.4313601119161,yaw=-.4690605899365634)
    b=SimpleNamespace(x=178.75322790696902,y=332.4091490758189,yaw=-.45156058993656345)
    obj=box(dict(x=180,y=330,yaw=0,length=2,width=2))
    for pos in [a,b]:
        assert convex_polygons_distance(ego_box(pos,shape),obj)>1e-4
    middle=midpoint(a,b)
    assert convex_polygons_distance(ego_box(middle,shape),obj)==0
    assert examine(a,b,shape,radius,obstacle=obj)[1:]==(.5,False)
    assert examine(a,b,shape,radius,bounds=(130.,230.,331.,338.))[1:]==(.5,False)
    for pos in [a,b]:
        pos.y+=.00005
    # 凸包外扩仍与障碍重叠，细分后足以排除实际接触。
    lower,hit,uncertain=examine(a,b,shape,radius,obstacle=obj)
    assert lower>0 and hit is None and not uncertain
    assert examine(a,b,shape,radius,bounds=(130.,230.,331.,338.))[1:]==(None,False)
    b.x+=.2
    with pytest.raises(ValueError):
        examine(a,b,shape,radius,obstacle=obj)


def test_recompute_preserves_sdk_and_safety_precedes_unconfirmed(waiting):
    row,result,values,_,data=waiting
    row=dict(row,cases=['S01-11'])
    waiting[0]=row
    result['outcome']['status']='arrived'
    values['accel']['value']=4.
    values['collision']['value']=0
    data.update(arrived=True,goal_error_m=.01,obstacle_event=dict(
        case='S01-11',status='已生效',sensor_confirmed=True,planning_input_confirmed=False))
    data['frames'].update(trigger=30000)
    out=verdict(*waiting)
    assert out['algorithm']==out['platform']=='证据不足'
    data['frames'].update(recomputed_collision=30050)
    out=verdict(*waiting)
    assert (out['algorithm'],out['reason'],out['ms'])==('失败','collision',30050)
    assert out['metrics']['collision']['sdk_value']==0 and out['metrics']['collision']['value']==1
    assert out['verdicts']['collision']=='失败'
    assert 'collision' not in data['frames']


def test_no_contact_claim_from_inconclusive_sweep(waiting):
    waiting[2]['collision']['value']=0
    waiting[-1]['unresolved_sweep']=[dict(ms=30050,kind='collision',object='A')]
    assert verdict(*waiting)['verdicts']['collision']=='证据不足'


def test_no_recovery_from_old_motion(waiting):
    waiting[0]=dict(waiting[0],cases=['S01-05'])
    waiting[1]['outcome']['status']='arrived'
    data=waiting[-1]
    data.update(arrived=True,goal_error_m=.012,obstacle_event=dict(
        case='S01-05',status='已生效',sensor_confirmed=True,planning_input_confirmed=True))
    marks=data['frames']
    marks.update(trigger=30550,forwarded=19000,event_motion=30600,event_forwarded=30800,
                 event_plan_after_input=31000,arrived=80400)
    assert verdict(*waiting)['metrics']['recovery']['value'] is None
    audit=object.__new__(ObstacleAudit)
    audit.applied,audit.epoch,audit.case,audit.target,audit.spec=30550,3,'S01-05',7,{}
    f=dict(sim_ms=31000,plan_ms=30950,plan_valid=True,target_speed=0,speed=.6,acceleration=.2,
           world=dict(token='r'),control=dict(source_ms=30950,sequence=4,accepted=True,throttle=.2,brake=0),
           outputs=dict(applied_task='r/1',tracker=dict(task_id='r/1',scene_epoch=3,sequence=3)))
    audit.observation(f,[],marks)
    assert 'event_forward_plan' not in marks
    f['target_speed']=1
    audit.observation(f,[],marks)
    assert 'event_forward_control' not in marks
    f['outputs']['tracker']['sequence']=4
    audit.observation(f,[],marks)
    assert marks['event_forward_control']==31000 and 'event_recovery_motion' not in marks
    f['sim_ms']+=50
    audit.observation(f,[],marks)
    assert verdict(*waiting)['metrics']['recovery']['value']==100
    marks['event_recovery_motion']=30700
    assert verdict(*waiting)['metrics']['recovery']['value'] is None
