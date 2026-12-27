"""按真实世界包格式重建停派安全检查。静止帧不等于实测结果。"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from adapter import editable_world
from formal_native_inputs import frozen_car
from representative_cases import driver,selected,by_cid,world_program,blockers
from representative_incident_safety import scan
from test_representative_cases import fixtures


def sample(row):
    info,snap=fixtures(row)
    program=world_program(snap,info,row)
    factory=editable_world.Owner
    if row['category']=='S04':
        from representative_s04_world import Owner as factory
    elif 'formal_walls' in program:
        from representative_walls import Owner as factory
    x,y,yaw=driver(row).positions(row)['start']['pose']
    pose=SimpleNamespace(x=x,y=y,yaw=yaw,speed=0.)
    m=dict(snapshot=snap,formal=info,run_id='offline')
    owner=factory(m['run_id'],43,frozen_car()['envelope_m'],snap['barriers'],[],program=program)
    frames=[]
    latest={}
    for ms in (0,50,100):
        p=deepcopy(owner.step(ms,pose,[],[],dispatch_ms=50 if ms>50 else None))
        for e in p['events']:
            for a in e['actions'].values():
                if a['effective_ms'] is not None:
                    a.update(observed_ms=a['effective_ms'],observation_source='sdk_world')
            latest[e['event']]=deepcopy(e)
        if latest:
            p['latest_events']=deepcopy(latest)
        p.update(traffic_received=False,traffic_time=None,observed_ms=ms)
        f=dict(sim_ms=ms,sdk_ms=ms,task_start_ms=50 if ms>=50 else None,
               world=p,manual_requests=[],fixed_inputs=[],tuning=dict(events=[]),navigation=dict(commands=[]),
               native_messages=dict(TRAFFIC=''),objects=deepcopy(p['entities']),collision=False,
               control=dict(accepted=False,throttle=0.,brake=0.,steer=0.,source_ms=None),**vars(pose))
        if row['clause']=='Q27.9':
            f['navigation'].update(task='offline/1',requested=None)
            f['representative_business']=dict(ms=ms,cid=info['condition_sha256'],
                old_plan=dict(op=None,pause=None,low=None,attempt=None))
        frames.append(f)
    return m,frames


@pytest.mark.parametrize('cid',[k for k in selected() if not blockers(by_cid(k))],
                         ids=lambda k:str(selected()[k][0]))
def test_stationary_world_matches_source_and_receipt(cid):
    row=by_cid(cid)
    m,frames=sample(row)
    value=scan(frames,row,m,43,50)
    assert value['frames']==3 and value['intervals']==2 and value['rejected_in_motion_ms']==[]
    assert not value['violations'] and not value['unresolved']
    frames[1]['world']['observed_ms']=100
    with pytest.raises(ValueError):
        scan(frames,row,m,43,50)


def test_tamper_and_collision_are_not_lost():
    row=next(by_cid(k) for k,v in selected().items() if v[0]==1837)
    m,frames=sample(row)
    frames[-1]['collision']=True
    assert scan(frames,row,m,43,50)['violations']['sdk_collision']['ms']==100
    frames[-1]['objects'][0]['x']+=.01
    with pytest.raises(ValueError):
        scan(frames,row,m,43,50)


@pytest.mark.parametrize('slot',[1837,4003])
def test_no_unscheduled_navigation_in_halted_archive(slot):
    row=next(by_cid(k) for k,v in selected().items() if v[0]==slot)
    m,frames=sample(row)
    frames[-1]['navigation']['commands']=[dict(request=dict(navigation='pause'))]
    with pytest.raises(ValueError,match='导航'):
        scan(frames,row,m,43,50)
