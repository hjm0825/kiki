"""按发布、接收、执行和事件号独立核验模块健康，不把快照数当故障数。"""
from types import SimpleNamespace as Record

import pytest

from diagnostic_review import scan,HEALTH,APPLIED,TRAJECTORY


def make(index,active=True):
    ms=index*50
    issue=Record(event_id='event',code='WORK_PROGRESS_STALE',active=active,severity=1,detected_monotonic_ns=90)
    msg=Record(module_id='local_planner',scene_epoch=0,source_instance_id='module',
               published_monotonic_ns=100+index*20,snapshot_sequence=1+index,
               health='FAULT' if active else 'OK',issues=[issue])
    raw=dict(sequence=index*3+1,monotonic_ns=190+index*30,source='S.monitor',
             type='module_diagnostics/msg/ModuleHealth',decoded=msg)
    mark=dict(reason='severe',topic=HEALTH,sequence=raw['sequence'])
    return dict(sim_ms=ms,sdk_ms=ms,speed=.04,tracker_reason='stale_trajectory',
                control=dict(accepted=not active,lease_age=dict(wall_only_expired=active,confirming_renewal=False)),
                wire={HEALTH:[raw],APPLIED:[dict(sequence=index*3+2,monotonic_ns=160+index*30,sdk_ms=ms)],
                      TRAJECTORY:[dict(sequence=index*3+3,source='S.rx')]},
                safety_events=([mark] if active else [])+
                    [dict(reason='emergency_stop',topic=TRAJECTORY,sequence=index*3+3)])


def test_publication_fault_and_receipt_are_distinct():
    evidence=scan([make(0),make(1),make(2,False)],lambda v:v['decoded'])
    assert len(evidence['severe'])==len(evidence['lease_denied'])==2
    assert evidence['work_stalls']==['event']
    assert evidence['first_inactive']=={'event':dict(ms=100,wire=7,module='local_planner')}
    first=evidence['severe'][0]
    assert first['published_ns']<evidence['lease_denied'][0]['ns']<first['received_ns']
    assert evidence['tracker_stale']==[dict(first=0,last=100)] and len(evidence['emergency_messages'])==3


@pytest.mark.parametrize('status,active,level,expected',[
    ('UNKNOWN',True,2,True),('WARN',True,3,True),('FAULT',False,1,True),
    ('UNKNOWN',False,2,False),('UNKNOWN',True,1,False),('OK',False,3,False)])
def test_severe_marker_requires_exact_match(status,active,level,expected):
    f=make(0)
    msg=f['wire'][HEALTH][0]['decoded']
    msg.health=status
    msg.issues[0].active=active
    msg.issues[0].severity=level
    marker=f['safety_events'].pop(0)
    if expected:
        f['safety_events'].append(marker)
    result=scan([f],lambda w:w['decoded'])
    assert len(result['severe'])==int(expected)
    if expected and status!='FAULT':
        assert result['severe'][0]['severe_by_issue']==[dict(id='event',severity=level)]
    if expected:
        f['safety_events'].remove(marker)
    else:
        f['safety_events'].append(marker)
    with pytest.raises(ValueError,match='严重标记'):
        scan([f],lambda w:w['decoded'])


@pytest.mark.parametrize('bad',['future','missing','cross','order','status','duplicate','clock','trajectory'])
def test_invalid_matching_rejected(bad):
    f=make(1)
    row=f['wire'][HEALTH][0]
    if bad=='future':row['decoded'].published_monotonic_ns=230
    if bad=='missing':f['wire'][HEALTH]=[]
    if bad=='cross':row['decoded'].source_instance_id='other'
    if bad=='order':row['decoded'].snapshot_sequence=1
    if bad=='status':row['decoded'].health='OK'
    if bad=='duplicate':f['safety_events']*=2
    if bad=='clock':f['sdk_ms']=0
    if bad=='trajectory':f['wire'][TRAJECTORY][0]['source']='S.tx'
    with pytest.raises(ValueError):
        scan([make(0),f],lambda v:v['decoded'])
