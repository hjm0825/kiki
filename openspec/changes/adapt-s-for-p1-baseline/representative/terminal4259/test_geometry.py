"""合成单票与多票、错车和停后位姿反例。无需访问历史库、地图或 ROS 服务。"""
from copy import deepcopy
from types import SimpleNamespace
import pytest

from review_index import digest
from terminal4259 import geometry as geo


def closed(n,slots):
    src='s-q11-example'
    token=lambda i:f'{i:032x}'
    kind,rep,parent=geo.ROLES[n]
    q=dict(slot=n,source=src,token=token(n),implementation='impl',kind=kind,rep=rep,parent=parent,
           platform='通过',algorithm='失败',triggered=True,result='r',manifest='m',order=dict(waits=1),
           source_time=dict(ok=True,conflicts=[],waits=1),clock_pause=dict(status='resumed'))
    ticket=dict(source='s-q11-prior',out=src,next=slots[0],queue=[3823,*slots],implementation='impl',
                scope=[geo.CID],stage_index=2,preview_only=False)
    if len(slots)==1:
        ticket['pause_after']=1
    starts=[dict(event='开始',ns=i*2,slot=k,token=token(k),cid=geo.CID,rep=geo.ROLES[k][1],recover=False)
            for i,k in enumerate(slots,1)]
    events=[e for start in starts for e in (start,dict(start,event='回读',ns=start['ns']+1,
                    platform='通过',algorithm='失败',audit='verified'))]
    ck=dict(source=src,previous=ticket['source'],implementation='impl',before_after_equal=True,
            pending_attempts=0,services=[],representative=dict(ticket=digest(ticket)),
            last_dispatch=starts[-1:],repair_links=[dict(original=4259,retry=4267)],
            records=[dict(slot=k,source=src,token=token(k),kind=geo.ROLES[k][0],
                          manifest_sha256='m',result_digest='r') for k in slots])
    doc=dict(source=src,slot=n,token=token(n),wait=q,concerns=[],implementation='impl')
    return doc,ck,ticket,events


@pytest.mark.parametrize('n',[4267,4260,4261,4262,4263,4264])
def test_single_or_multi_ticket_must_follow_the_actual_run(n):
    slots=[n] if n in geo.SINGLE else [4262,4263,4264]
    doc,ck,ticket,log=closed(n,slots)
    assert geo.dispatch(doc,ck,ticket,log)['token']==doc['token']
    for wrong in (dict(doc,signed_off=True),dict(doc,ticket='other'),dict(doc,implementation='old'),dict(doc,concerns=['复核未完']),
                  dict(doc,wait=dict(doc['wait'],rep=8)),dict(doc,wait=dict(doc['wait'],triggered=None)),
                  dict(doc,wait=dict(doc['wait'],source_time=dict(ok=False)))):
        with pytest.raises(ValueError):
            geo.dispatch(wrong,ck,ticket,log)


def test_multi_ticket_cannot_borrow_a_neighbour_or_use_the_last_dispatch_as_a_fallback():
    doc,ck,ticket,events=closed(4263,[4262,4263,4264])
    for key,value in (('token','0'*32),('slot',4264),('source','s-q11-other'),
                      ('parent',4259),('kind','retest')):
        wrong=deepcopy(doc)
        wrong['wait'][key]=value
        with pytest.raises(ValueError):
            geo.dispatch(wrong,ck,ticket,events)
    for i,key,value in ((2,'token',doc['token'][::-1]),(2,'cid','other'),(2,'rep',7),
                        (3,'platform','证据不足'),(3,'ns',1)):
        changed=deepcopy(events)
        changed[i][key]=value
        with pytest.raises(ValueError):
            geo.dispatch(doc,ck,ticket,changed)
    for log in (events[:2]+events[4:],events+events[2:4],events[:-1]):
        with pytest.raises(ValueError):
            geo.dispatch(doc,ck,ticket,log)
    for limit in (1,2,3):
        t=dict(ticket,pause_after=limit)
        receipt=dict(ck,representative=dict(ticket=digest(t)))
        if limit==3:
            assert geo.dispatch(doc,receipt,t,events)['slot']==4263
        else:
            with pytest.raises(ValueError,match='本票上限'):
                geo.dispatch(doc,receipt,t,events)


def test_first_three_cannot_share_a_ticket_and_retest_needs_the_original_parent():
    for slots in ([4267,4260],[4260,4261],[4261,4262]):
        with pytest.raises(ValueError,match='单车票'):
            geo.dispatch(*closed(slots[0],slots))
    doc,ck,ticket,events=closed(4267,[4267])
    with pytest.raises(ValueError,match='补测关联'):
        geo.dispatch(doc,dict(ck,repair_links=[dict(original=4265,retry=4267)]),ticket,events)
    for n in (4259,4265,4266,4258,4268):
        with pytest.raises(ValueError):
            geo.identity(dict(doc,slot=n,wait=dict(doc['wait'],slot=n)))


def series():
    rows=[dict(sim_ms=t,sdk_ms=t,x=180.,y=510.,yaw=0.,speed=0.,acceleration=a)
          for t,a in zip((0,50,100,150),(1.,0.,1.,1.))]
    q=dict(source='s-q11-example',slot=4267,token='0'*32,result='r',manifest='m',frames=4)
    result=dict(metrics=dict(jerk=dict(value=20.,ms=100,samples=3)),not_applicable={},
                verdicts=dict(unauthorized='证据不足'))
    block=dict(frames=4,marks=dict(stopped=50,freeze_frozen=100),stops=[dict(confirmed_ms=50)])
    replay=dict(mapping={'metric.jerk':100},samples={'100':{}})
    return rows,q,result,block,replay,dict(front=2.,rear=1.,left=1.,right=1.)


def test_jerk_uses_last_tied_peak_and_geometry_never_grants_authorization():
    args=series()
    report=geo.measure(*args)
    assert report['jerk_at_ms']==100 and report['jerk_mps3']==20 and report['min_fork_m']==10.
    assert report['max_stop_delta_m']==report['max_stop_yaw_delta_rad']==report['held_speed_mps']==0
    assert report['unauthorized']=='证据不足' and report['signed_off'] is False
    for change in (dict(ms=50),dict(value=19.999),dict(samples=4)):
        x=deepcopy(args)
        x[2]['metrics']['jerk'].update(change)
        with pytest.raises(ValueError,match='加加速度'):
            geo.measure(*x)


@pytest.mark.parametrize('i,change',[(0,dict(x=190.)),(0,dict(y=513.001)),(2,dict(yaw=1.e-8)),
                                    (3,dict(x=180.00001)),(3,dict(speed=1.e-10)),
                                    (3,dict(acceleration=float('nan'))),(1,dict(sdk_ms=0))])
def test_road_crossing_post_stop_changes_and_corrupt_samples_are_not_tolerated(i,change):
    args=series()
    args[0][i].update(change)
    with pytest.raises(ValueError):
        geo.measure(*args)


def test_native_map_all_coordinates_and_nonstop_keyframes_are_recomputed():
    frame=dict(world=dict(token='unit'),sim_ms=50,sdk_ms=50,x=178.,y=510.,speed=0.,
               target_speed=None,collision=False)
    point={k:frame[k] for k in ('x','y','speed','target_speed','collision')}
    sample=dict(status='ok',sample_ms=50,frame=frame,gaps={})
    run=SimpleNamespace(run_id='unit',at=lambda t,observed:sample,manifest=dict(snapshot=dict(map_name='road')))
    view=SimpleNamespace(name='road',frame=lambda s:dict(ego=[121.,31.,0.]))
    proof=dict(replayed={'50':point})
    mapping={'metric.jerk':50}
    replay=dict(mapping=mapping,samples={'50':dict(point,native=[121.,31.,0.])})
    geo.native_samples(run,proof,replay,view,mapping)
    for change in (dict(native=[121.,31.,1.]),dict(y=509.99),dict(speed=0.1),dict(collision=True)):
        bad=deepcopy(replay)
        bad['samples']['50'].update(change)
        with pytest.raises(ValueError):
            geo.native_samples(run,proof,bad,view,mapping)
    for changed in (dict(replay,mapping={'review.last':50}),dict(replay,samples={})):
        with pytest.raises(ValueError):
            geo.native_samples(run,proof,changed,view,mapping)
    frame['world']['token']='neighbour'
    with pytest.raises(ValueError,match='串车'):
        geo.native_samples(run,proof,replay,view,mapping)
