"""不能由同一指标的汇总值推定判定帧正确。"""
from copy import deepcopy
import math
from types import SimpleNamespace

import pytest
import yaml

from first_trace import T100
from probes.formal_peak_controls import resolve
from probes.formal_peaks import compare, cycles, motion


VEHICLE=yaml.safe_load(T100.read_bytes())


def step(i,speed,accel,steer=0.):
    angle=steer*VEHICLE['equivalent_front_steer_limit_deg']
    return dict(sim_ms=50*i,sdk_ms=50*i,speed=speed,acceleration=accel,
                yaw_rate=-speed*math.tan(math.radians(angle))/VEHICLE['dimensions']['wheelbase_m'],
                outputs=dict(steer_deg=angle),tracker_reason='tracking',
                control=dict(steer=steer,sequence=i,accepted=True,brake=0.,throttle=0.),
                resources={'rss_mib':20,**({'cpu_pct':101.} if i else {})})


def packet(i,terminal=False):
    status=[dict(name='Ego_001-P1_Planning',ec=int(terminal),elapsedTime=i%10)]
    if terminal:
        status.append(dict(name='P1_Planning',ec=0,feedback='end',elapsedTime=0))
    else:
        status.append(dict(name='C1_Control',ec=0,elapsedTime=1))
    return dict(sim_ms=i*50,sample_ms=i*50,gaps=[],source='coordinator',
                value=dict(packet=dict(ec=900 if terminal else 0,stepMessage={'timestamp':50*i},moduleStatus=status)))


def test_percentile_rank_feedback_and_terminal_control():
    samples=[packet(i,i==99) for i in range(100)]
    data=cycles(samples,100)
    assert data['planning.p95']==dict(value=9,ms=2450,samples=100)
    assert data['planning.p99']==dict(value=9,ms=4450,samples=100)
    assert data['planning.mean']==dict(value=4.5,ms=4950,samples=100)
    assert data['control.max']==dict(value=1,ms=4900,samples=99)
    samples[-1]['value']['packet']['moduleStatus'].append(dict(name='C1_Control',ec=0,elapsedTime=17))
    assert cycles(samples,100)['control.max']==dict(value=17,ms=4950,samples=100)


@pytest.mark.parametrize('bad',['duplicate','incomplete','nan','gap','timestamp','source','stop'])
def test_bad_packet_cannot_appear_as_zero_cost(bad):
    s=[packet(0),packet(1,True)]
    rows=s[0]['value']['packet']['moduleStatus']
    if bad=='duplicate':rows.append(dict(rows[0],name='P1_Planning'))
    if bad=='incomplete':rows.pop()
    if bad=='nan':rows[0]['elapsedTime']=math.nan
    if bad=='gap':s[0]['gaps']=['late']
    if bad=='timestamp':s[0]['sample_ms']=50
    if bad=='source':s[0]['source']='SDK'
    if bad=='stop':s[-1]['value']['packet']['ec']=0
    with pytest.raises(ValueError):
        cycles(s,2)


def test_differencing_uses_adjacent_frames_and_last_tie():
    seq=[step(0,0,0),step(1,.125,2.5,.1),step(2,.125,0,.1),step(3,0,-2.5)]
    values,pair=motion(seq,VEHICLE)
    assert values['jerk']==dict(value=50.,ms=150,samples=3)
    assert [v['ms'] for v in pair]==[100,150]
    assert values['curvature_change']==dict(value=0.,ms=100,samples=1)
    assert values['cpu_pct']==dict(value=101.,ms=50,samples=3)
    assert values['steer_jitter']==dict(value=2.5,ms=150,samples=3)
    assert values['accel']==dict(value=2.5,ms=50,samples=4)
    seq[1]['resources'].pop('cpu_pct')
    assert motion(seq,VEHICLE)[0]['cpu_pct']==dict(value=None,ms=None,samples=2)
    for key in ('speed','yaw_rate','sim_ms','acceleration'):
        changed=deepcopy(seq)
        changed[1][key]+=.1
        with pytest.raises(ValueError):
            motion(changed,VEHICLE)


@pytest.mark.parametrize('key',['value','ms','samples'])
def test_comparison_checks_all_three_fields(key):
    values,_=motion([step(0,0,0),step(1,.1,2.)],VEHICLE)
    compare(values,values)
    changed=deepcopy(values)
    changed['jerk'][key]+=1
    with pytest.raises(ValueError,match='jerk'):
        compare(values,changed)


def control_inputs():
    key=(15,'a/1',7)
    raw=dict(throttle=0.,brake=1.,steer=0.)
    ctrl=dict(sequence=7,accepted=True,reason='accepted',sdk_source_ms=100,**raw)
    applied=SimpleNamespace(scene_epoch=15,task_id='a/1',source_sequence=7,applied_frame=4,
                            accepted=True,reason='accepted',**raw)
    cmd=SimpleNamespace(**raw)
    peak=dict(ms=150,tracker='tracking',**ctrl)
    source=dict(control=ctrl,tracker_reason='tracking')
    status=dict(reason='stale_trajectory',sim_time=1.1)
    return peak,source,applied,{key:[(150,100,cmd)]},{key:[(200,150,status)]},15,'a/1'


def test_applied_command_uses_identity_even_when_status_arrives_later():
    args=control_inputs()
    got=resolve(*args)
    assert got['matched']=='stale_trajectory' and got['latest']=='tracking'
    assert got['command_ms']==100 and got['ms']==150 and got['status_frame_ms']==200
    rows=args[4].pop((15,'a/1',7))
    for key in ((14,'a/1',7),(15,'b/1',7),(15,'a/1',8)):
        args[4][key]=rows
    assert resolve(*args)['matched'] is None


def test_rejection_does_not_imply_execution_of_the_selected_sequence():
    args=control_inputs()
    args[0]['accepted']=args[1]['control']['accepted']=args[2].accepted=False
    args[1]['control']['reason']=args[2].reason='control_not_allowed'
    result=resolve(*args)
    assert result['matched'] is None and 'command_ms' not in result


@pytest.mark.parametrize('error',['frame','task','brake','source','duplicate','missing','status'])
def test_command_receipts_cannot_be_substituted(error):
    args=control_inputs()
    _,src,receipt,commands,statuses,*_=args
    key=15,'a/1',7
    if error=='frame':receipt.applied_frame=5
    if error=='task':receipt.task_id='a/2'
    if error=='brake':commands[key][0][-1].brake=.9
    if error=='source':src['control']['sdk_source_ms']=50
    if error=='duplicate':commands[key]*=2
    if error=='missing':commands.clear()
    if error=='status':statuses[key]*=2
    with pytest.raises(ValueError):
        resolve(*args)
