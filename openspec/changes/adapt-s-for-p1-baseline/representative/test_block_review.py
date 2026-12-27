"""S08 等待源戳、真实冻结、无候选授权与清障边界的独立反例。"""
from types import SimpleNamespace as NS
import math
import pytest

import block_review as a

SHAPE=dict(front=2.,rear=.8,left=.7,right=.75)


def row(t,x=187.,speed=0.,**values):
    return dict(ms=t,x=x,y=510.,yaw=0.,speed=speed,**values)


@pytest.mark.parametrize('x,entry',[(189.999,True),(190,False),(192,False),(150,False)])
def test_whole_body_before_fork(x,entry):
    v=a.position(row(0,x),SHAPE)
    assert v['within_entry']==entry and v['front_to_fork_m']==pytest.approx(190-x)
    assert v['front_to_wall_m']==pytest.approx(202-x)
    turned=a.position(dict(row(0,x),yaw=math.pi/2),SHAPE)
    assert turned['front_to_fork_m']==pytest.approx(192-x-.75) and not turned['within_entry']


def callback(at=150):
    rec=dict(clock='raw_only',source='S.monitor',type='geometry_msgs/msg/PointStamped',clock_origin_ms=1000,
             sdk_ms=None,ros_ns=None,observed_sdk_ms=200,sequence=15,monotonic_ns=333,cdr_zlib='payload')
    msg=NS(header=NS(stamp=NS(sec=1,nanosec=at*10**6),frame_id=''),point=NS(x=5000.,y=0,z=5000.))
    return rec,msg


def test_navigation_error_alone_cannot_reset_the_branch_counter():
    from wait_3682 import compare
    commands=[(1,True,0),(2,False,4),(3,False,0),(4,False,4),(5,True,0),(6,False,4)]
    errors=[(2*i,10*i,code) for i,(_,ok,code) in enumerate(commands)]
    counts=[dict(sequence=2*i+1,monotonic_ns=10*i+1,branch_index=k,point=[5000,0,5000])
            for i,k in ((1,0),(3,1),(5,0))]
    items,diffs=compare(commands,errors,counts)
    assert [r[1] for r in items]==[1,1,5] and not diffs
    with pytest.raises(ValueError):
        compare(commands,errors[:-1]+[(10,50,0)],counts)
    with pytest.raises(ValueError):
        compare(commands,errors,counts[:-1])
    for field,bad in [('sequence',6),('monotonic_ns',30),('branch_index',0)]:
        with pytest.raises(ValueError):
            compare(commands,errors,[counts[0],dict(counts[1],**{field:bad}),counts[2]])


def test_real_resets_only_and_no_missing_receipts(tmp_path):
    folder=tmp_path/'glog/a/move_base'
    folder.mkdir(parents=True)
    log=folder/'move_base_20261225'
    start='error_obstacle_stop\nsleep 0 of 5000 seconds, and replan globalpath\n'
    reset='compute_velocity_command:1 setlimitok:1\n'
    log.write_text(start+'error_obstacle_stop\n'+reset+start)
    files,groups,idx=a.counter_log(tmp_path)
    assert files[0]['calls']==3 and [i for g,i in idx]==[0,1,0]
    assert groups[1]['reset']['line']==4
    counts=[dict(stamp_ms=100,sequence=n,monotonic_ns=n+100,branch_index=i) for n,(g,i) in enumerate(idx)]
    a.callback_order(counts,idx)
    assert groups[1]['first_ms']==groups[1]['last_ms']==100
    for field,bad in [('monotonic_ns',101),('sequence',1),('stamp_ms',50),('branch_index',2)]:
        with pytest.raises(ValueError):
            a.callback_order(counts[:2]+[dict(counts[2],**{field:bad})],idx)
    with pytest.raises(ValueError):
        a.callback_order(counts[:2],idx)
    for text in [start+start,start+'obs time set to 5000\n',start+'obs wait over. start replan\n',
                 start+reset+'error_obstacle_stop\n',start.replace('sleep 0','sleep 1')]:
        log.write_text(text)
        with pytest.raises(ValueError):
            a.counter_log(tmp_path)


def test_same_stamp_and_first_increment():
    r,m=callback()
    assert a.count_item(r,m,250,8)['stamp_ms']==150
    with pytest.raises(ValueError):
        a.count_item(r,m,250,9)
    m.point.y,m.point.z=1.,4999.
    assert a.count_item(r,m,250,9)['point']==[5000.,1.,4999.]
    with pytest.raises(ValueError):
        a.count_item(r,m,250,19)


@pytest.mark.parametrize('t',[-50,155,250])
def test_bad_stamp(t):
    with pytest.raises(ValueError):
        a.count_item(*callback(t),250,0)


def test_two_obstructions_distinct():
    p=dict(kind='static',source='S',created_ms=0,speed=0.,yaw=0.,id=a.WALL_A,
           x=205.,y=510.,length=2.,width=6.,height=1.)
    q=dict(p,id=a.WALL_B,x=213.5,y=537.7217460130578)
    a.walls(3715,[q,p],False)
    a.walls(3703,[],True)
    for group,actors,clear in [(3715,[p],False),(3715,[p,p],False),(3682,[q],False),(3799,[],True),
                                (3703,[p],True),(3682,[dict(p,width=5.99)],False)]:
        with pytest.raises(ValueError):
            a.walls(group,actors,clear)


def test_removal_requires_approach_and_first_motion():
    seq=[row(t) for t in range(0,12200,50)]
    assert a.removal(seq)=={}
    seq[1]=row(50,speed=.2)
    assert a.removal(seq[:222])=={}
    assert a.removal(seq[:223])==dict(low=100,confirmed=1100,remove=11100)
    seq[10]=row(500,178.99)
    assert a.removal(seq)['remove']==11550
    seq[12]=row(600,speed=.051)
    assert a.removal(seq)['remove']==11650


def test_original_box_still_valid_in_removal_step():
    rows=[]
    for t in range(0,11200,50):
        trace=dict(started_ms=50 if t else None,target_valid=0<t<=11100,near=0<t<=11100,
                   forward_m=17.,lateral_m=0.,low_ms=100 if t>=100 else None,
                   confirmed_ms=1100 if t>=1100 else None,trigger_ms=11100 if t>=11100 else None)
        rows.append(row(t,speed=float(t==50),dispatch=0,trace=trace,box=t<11100))
    assert a.clear_trace(rows)==11100 and a.pause_due(rows)==1100
    rows[-2]['trace']['target_valid']=False
    with pytest.raises(ValueError):
        a.clear_trace(rows)
    rows[7]['x']=204.
    assert a.pause_due(rows)==1400


def test_empty_observation_does_not_substitute_for_receipt():
    q=dict(status='done',observation_source='sdk_world',requested_ms=500,sent_ms=500,effective_ms=500,
           observed_ms=500,completed_ms=500)
    w=dict(events=[dict(event='q26_clear',trigger_ms=500,occurrence=1,actions=dict(remove=q))])
    a.receipt(500,w)
    q['effective_ms']=450
    with pytest.raises(ValueError):
        a.receipt(500,w)


def test_callback_arrival_does_not_move_start():
    rows=[row(t,speed=.1 if t==0 else 0) for t in range(0,1600,50)]
    v=a.position(rows[21],SHAPE)
    counts=[dict(stamp_ms=t,observed_ms=t+100,point=[]) for t in [1000,1050,1100,1150]]
    d=dict(stops=[dict(low=50,confirmed=1050,branch=v)],waiting=dict(stopped=[
        dict(stop=0,start=1050,first=1050,last=1100,calls=2,branch=v)]))
    stop,=a.stopped(rows,counts,1150,d,SHAPE)
    assert stop['calls']==2 and stop['last_observed']==1200 and stop['last_source']==1100


def pause():
    rows=[row(i*50,stamp=t,accepted=True,age=10,sequence=3,brake=1,reason='ok')
          for i,t in enumerate((10,20,30,2_000_000_100))]
    claim=dict(token='x',status='resumed',resume=dict(token='x',phase='running'),request_ns=27,
               begin_ns=40,end_ns=2_000_000_040,request=dict(ms=50,speed=0,stamp=20,due=0),
               frozen=dict(ms=100,speed=0,stamp=30,due=0))
    return rows,claim


def test_pause_distinguishes_source_and_arrival():
    rows,claim=pause()
    counts=[dict(stamp_ms=50,monotonic_ns=60),dict(stamp_ms=100,monotonic_ns=70),
            dict(stamp_ms=100,monotonic_ns=2_000_000_090)]
    p,m=a.freeze(rows,counts,claim,'x',0)
    assert m['freeze_resumed']==150 and p['at_hold']==counts[1:] and p['received_during_hold']==counts[:2]
    assert p['elapsed_ns']==2_000_000_000 and p['simulation_advance_ms']==0


@pytest.mark.parametrize('change',['stamp','moving','clock','duration','task'])
def test_ambiguous_pause(change):
    rows,claim=pause()
    if change=='stamp':
        rows[3]['stamp']=2_000_000_039
    if change=='moving':
        rows[1]['speed']=.1
    if change=='clock':
        rows[3]['ms']=200
    if change=='duration':
        claim['end_ns']-=1
    if change=='task':
        claim['resume']['token']='other'
    with pytest.raises(ValueError):
        a.freeze(rows,[],claim,'x',0)
