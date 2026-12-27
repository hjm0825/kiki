"""同一停派的许可、进度停滞和规划故障必须能独立复核。"""
import pytest

from dock_stop import HERE,read,separate,navigation,motion,REGIONAL
from lease_context import context


def test_two_dock_interruptions_and_same_sequence():
    first,second=context(3518),context(3518,1)
    assert [first,second]==read(HERE/'lease-context-3518.json')['cases']
    assert [x['pressure']['io_full_us'] for x in (first,second)]==[[1934681,2025695],[4345758,4473608]]
    assert [x['step']['at_ms'] for x in (first,second)]==[34250,149250]
    a,b=first['windows'][0],second['windows'][0]
    assert a['denied_displacement_m']==pytest.approx(.024731804) and b['denied_displacement_m']==0
    assert [(q['sequence'],q['matched']) for q in a['differences']]==[(726,'no_task_lease'),
                                                                       (727,'tracking'),(728,'tracking')]
    assert b['differences'][0]['sequence']==3071 and b['differences'][0]['matched']=='no_task_lease'


@pytest.mark.parametrize('bad',['clear','another','stale','omitted'])
def test_fault_100_persists_while_progress_recovers(bad):
    data=read(HERE/'diagnostics-3518.json')
    a=separate(data)
    assert a==read(HERE/'dock-stop-3518.json')['alarms']
    assert (a['first'],a['last'],a['snapshots'],a['frames'])==(60800,181850,243,250)
    severe={q['ms'] for q in data['severe']}
    emergency={q['ms'] for q in data['emergency_messages']}
    assert emergency=={2550,2650} and not severe&emergency and len(severe|emergency)==252
    if bad=='clear':
        data['final']['local_planner']['health']='OK'
    if bad=='another':
        next(k for k in data['severe'] if k['module']=='local_planner')['active'][0]['id']='different'
    if bad=='stale':
        data['first_inactive'].clear()
    if bad=='omitted':
        data['severe']=[v for v in data['severe'] if v['ms']!=60800]
    with pytest.raises(ValueError):
        separate(data)


def test_first_independent_diagnostic_has_separate_stale_and_terminal_faults():
    data=read(HERE/'diagnostics-4229.json')
    a=separate(data)
    saved=read(HERE/'dock-stop-4229.json')
    assert a=={k:v for k,v in saved['alarms'].items() if k!='emergency_window'}
    assert (a['first'],a['last'],a['snapshots'],a['frames'])==(61750,182350,242,250)
    assert saved['motion']['drive']['ms']<saved['traffic']['signal']['ms']<saved['traffic']['first_wait']
    assert saved['motion']['stationary_frames']==2415
    early=next(e for e in data['severe'] if e['module']=='local_planner' and e['ms']<61750)
    early['active'][0]['id']='absent'
    with pytest.raises(ValueError):
        separate(data)


def test_diagnostic_tail_cannot_borrow_original_denial():
    rows=[dict(ms=t,x=179.9 if t<30750 else 182.,y=370.,speed=.2 if t<30750 or 32050<=t<61650 else 0,
               throttle=.15 if 31950<=t<61650 else 0,brake=1 if t>=61650 else 0,front=183.77,
               accepted=True) for t in range(0,182351,50)]
    assert motion(rows,36750,4229)['stationary_frames']==2415
    rows[149300//50]['accepted']=False
    with pytest.raises(ValueError):
        motion(rows,36750,4229)


def test_receive_permit_before_switch_is_not_authorization_at_line():
    call=dict(topic=REGIONAL,line=10,zone=23,area='s_23',run=True,wait=False)
    switch=dict(line=20,curve_end='localcurve end. currentcurve_ 1, curvenum 2')
    wait=dict(line=30,check='wait')
    assert navigation([call,switch,wait])['waits']==1
    for wrong in [[call,switch,dict(wait,check='allow')],[dict(call,line=21),switch,wait],
                  [dict(call,wait=True),switch,wait],[call,switch,wait,dict(wait,line=40,check='allow')]]:
        with pytest.raises(ValueError):
            navigation(wrong)


@pytest.mark.parametrize('bad',['behind','brake','denied','roll','drive','late','split','front'])
def test_same_visit_and_full_brake_to_end(bad):
    rows=[dict(ms=t,x=179.9 if t<35800 else 182.,y=370.,speed=.2 if t<35800 or 38300<=t<60400 else 0,
               throttle=.15 if 38150<=t<60400 else 0,brake=1 if t>=60400 else 0,front=183.77,
               accepted=t not in (149300,149350,149400)) for t in range(0,182301,50)]
    assert motion(rows,41800)['stationary_frames']==2439
    if bad=='behind':
        rows[-2]['x']=190.
    if bad=='brake':
        rows[-1]['brake']=.8
    if bad=='denied':
        rows[-1]['accepted']=False
    if bad=='roll':
        rows[-12]['speed']=.01
    if bad=='drive':
        rows[38150//50]['accepted']=False
        for v in rows[38150//50:42000//50]:
            v['throttle']=0
    if bad=='split':
        rows[35850//50]['speed']=.1
    if bad=='front':
        rows[41750//50]['front']=190.
    with pytest.raises(ValueError):
        motion(rows,41850 if bad=='late' else 41800)
