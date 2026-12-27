"""停派后未分析的尾部仍可发现碰撞和路界风险，禁借分界与真实路界分列。"""
import math
import pytest
import yaml
from first_trace import T100
from probes.formal_safety import scan


def point(i,x,y,*,collision=False):
    return dict(sim_ms=i*50,sdk_ms=i*50,x=x,y=y,yaw=0.,collision=collision,objects=[],
                world=dict(ms=i*50,epoch=1,token='test',results=[]))


def replay(samples,*,deny=None,barriers=None):
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    return scan(samples,bounds=(0,10,-1.5,4.5),shape=shape,barriers=barriers or [],
                epoch=1,token='test',deny=deny)


def test_later_outside_and_stop_crossing_do_not_vanish():
    path=[dict(point(i,5,2.59+.05*i,collision=(i==3)),yaw=math.pi/2) for i in range(4)]
    result=replay(path,deny=4.43)
    assert result['frames']==4 and result['intervals']==3
    assert {k:v['ms'] for k,v in result['violations'].items()}==dict(no_borrow=100,boundary=150,sdk_collision=150)
    assert 'no_borrow' not in replay(path)['violations']
    with pytest.raises(ValueError):
        replay(path[1:])


def test_interframe_contact_without_endpoint_contact():
    from adapter.editable_world import object_id
    command=dict(id=1,op='add',x=5.,y=0.,yaw=0.,width=2.,length=2.,height=1.)
    barrier=dict(event='test',at_ms=0,command=command)
    action=dict(event='test',command=command,origin='scene',error='',scene_epoch=1,
                trigger_ms=0,dispatch_ms=0,effective_ms=0)
    # test_formal_sweep 中已独立测得两端无碰撞、弧线中点接触的实车轮廓。
    path=[dict(point(0,3.7084327501543,2.4313601119161),yaw=-.4690605899365634),
          dict(point(1,3.75322790696902,2.4091490758189),yaw=-.45156058993656345)]
    path[0]['world']['results']=[action]
    key=object_id(command)
    for sample in path:
        sample['objects']=[dict(command,id=key,speed=0.,source='S',kind='static')]
    contact=replay(path,barriers=[barrier])['violations']['object_'+str(key)]
    assert contact['ms']==50 and 0<contact['fraction']<1
    path[1]['objects'][0]['width']=.41
    with pytest.raises(ValueError):
        replay(path,barriers=[barrier])


def test_check_epoch_even_for_stationary_pose():
    first=point(0,5,0)
    stationary=point(1,5,0)
    data=replay([first,stationary])
    assert not data['violations'] and not data['unresolved']
    stationary['world']['epoch']=2
    with pytest.raises(ValueError):
        replay([first,stationary])
