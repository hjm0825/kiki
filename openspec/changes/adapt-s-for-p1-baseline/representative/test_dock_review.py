"""有限边缘、精确等号、同段新规划和日志配对的独立反例。"""
import math
import pytest

import dock_review as d


@pytest.mark.parametrize('v,expected',[(None,'断流'),(.05,0.),(.05001,.1),(.35,.1),
                                        (math.nextafter(.35,1.),.3),(.5,.3),(.50001,.5),(1.,.5),(1.0001,None)])
def test_thresholds(v,expected):
    assert d.gear(v)==expected


@pytest.mark.parametrize('v',[-.01,float('inf'),float('nan')])
def test_never_treat_invalid_as_clear(v):
    with pytest.raises(ValueError):
        d.gear(v)


@pytest.mark.parametrize('value,limit',[(.04,0.),(0.,0.),(None,'断流')])
def test_restricted_window_separates_posted_inputs_and_motion(value,limit):
    rows=[dict(ms=i*50,x=100+i*.01,plan=i*50,valid=True,request=1.,sent=value,speed=.05,
               accepted=True,throttle=.1,brake=0.) for i in range(24)]
    rows[0]['sent']=.4
    rows[1].update(speed=.051)
    rows[2].update(accepted=False,throttle=0.,brake=1.)
    rows[3].update(throttle=0.,brake=.2,request=0.)
    rows[23].update(sent=.2)
    series=[dict(ms=0,limit=.3),dict(ms=50,limit=limit),dict(ms=1150,limit=.1)]
    event,=d.restricted(rows,series)
    assert (event['start'],event['last'],event['last_sent_before'])==(50,1100,.4)
    assert event['longest_slow_samples']==21 and event['net_m']==pytest.approx(.21)
    assert event['brakes']==1 and event['drive']==20 and event['rejected']==1
    assert event['new_plans']==21 and event['positive_steps']==20 and event['target_zero']==150
    rows[4]['sent']=.5
    with pytest.raises(ValueError):
        d.restricted(rows,series)


@pytest.mark.parametrize('a,b,gap',[
    ((-8.,3.),(8.,3.),2.),((4.,5.),(5.,5.),math.sqrt(17)),((-4.,0.),(7.,0.),0.),
    ((1.,1.),(4.,5.),0.),((1.,0.),(2.,.5),0.),((3.,5.),(7.,1.),math.sqrt(8)),
    ((-5.,-4.),(-5.,8.),3.),((0.,0.),(0.,0.),0.)])
def test_segment_box_minimum(a,b,gap):
    for x,y in [(a,b),(b,a)]:
        assert d.segment_gap(x,y,((-2.,3.),(-1.,1.)))==pytest.approx(gap)


def test_box_center_and_bent_edge():
    shape=dict(front=3.,rear=1.,left=.75,right=.5)
    f=dict(x=2.,y=2.,yaw=0.,speed=0.)
    edge=[[0.,4.],[5.,3.],[10.,4.]]
    assert d.geometry(f,shape,edge)==pytest.approx((.25,True))
    f['yaw']=math.pi/2
    assert d.geometry(f,shape,edge)==pytest.approx((0.,True))
    assert d.geometry(f,shape,[[4.,5.],[7.,5.]])==pytest.approx((1.5,False))


@pytest.mark.parametrize('case',['good','not_equal','source','missing','float32','wrong_side','wrong_distance',
                                 'not_parallel','dupe','wrong_limit','cut','retained'])
def test_wire_geometry_and_interrupt(case):
    item=dict(measured_m=.34977,parallel=True,direction='全方向',input_m=.35,expected_mps=.1,
              side='左',topic=d.DISTANCE,source='S模拟精确输入')
    wire=[.35]
    along=True
    cut=None
    first=3406
    if case=='not_equal':item['input_m']=math.nextafter(.35,0)
    if case=='source':item['source']='S轮廓复算'
    if case=='missing':wire=[]
    if case=='float32':wire=[.3499999940395355]
    if case=='wrong_side':item['side']='右'
    if case=='wrong_distance':item['measured_m']=.35
    if case=='not_parallel':along=False
    if case=='dupe':wire*=2
    if case=='wrong_limit':item['expected_mps']=.3
    if case in ('cut','retained'):
        first,cut=3499,200
        item.update(interrupted_ms=cut,source='S轮廓复算',input_m=None,expected_mps=None)
        if case=='cut':wire=[]
    if case in ('good','cut'):
        assert d.compare_input(first,200,item,.34977,along,wire,cut)==('断流' if cut else .1)
    else:
        with pytest.raises(ValueError):
            d.compare_input(first,200,item,.34977,along,wire,cut)


def test_projected_target_was_generated_during_exact_input():
    def row(t,stamp,v,ok=True):
        return dict(ms=t,plan=stamp,request=v,valid=ok)
    rows=[row(50,50,2.),row(100,50,2.),row(150,100,.10000000149011612),row(200,150,.1),
          row(250,200,1.5,False),row(300,250,.6),row(350,250,.6),row(400,450,1.9)]
    assert d.exact_plans(rows)==dict(received_steps=4,plans=3,above_raw=3,above_report=2,
                                     over_limit=300,peak=rows[5])


def test_later_duplicate_keeps_both_sequences_and_both_payloads():
    def seen(t,stamp,n):
        return dict(sim_ms=t,wire={'topic':[dict(sdk_ms=stamp,source='S.rx',observed_sdk_ms=t,
                                               sequence=n,cdr_zlib='raw'+str(n))]})
    original=seen(150,150.,1)
    other=seen(200,200.,2)
    assert not d.duplicate_plans([original,other],'topic')
    q=d.duplicate_plans([original,other,seen(250,150.,3)],'topic')
    assert list(q)==[150] and [v['sequence'] for v in q[150]]==[1,3]
    assert q[150][0]['payload']!=q[150][1]['payload']
    for bad in (seen(250,200.,1),seen(250,250.01,5),seen(250,300.,6)):
        with pytest.raises(ValueError):
            d.duplicate_plans([original,bad],'topic')


def test_overlay_wait_and_speed_limit_do_not_cancel_each_other():
    rows=[dict(ms=t,speed=.2 if t<=100 or t>=6300 else .0,sent=.4) for t in range(0,6500,50)]
    visit=dict(entry=50,exit=None,line=190.,candidates=1,cross=6400)
    packet=dict(ms=6150,visit='A.1',valid=True,responses=[6200])
    proof=dict(visits={'A.1':visit},sends=[packet],global_sends=[],navigation={'wait':100,'allow':6250})
    result=d.overlay(rows,proof)
    assert result['times']==dict(confirmed=1150,wait=100,send=6150,echo=6200,allow=6250,resume=6300,cross=6400)
    assert result['samples']['cross']['limit']==.3
    for changes in (dict(ms=6100),dict(visit='A.2'),dict(valid=False)):
        with pytest.raises(ValueError):
            d.overlay(rows,dict(proof,sends=[dict(packet,**changes)]))


def test_logs_concurrent_inputs_and_missing_results():
    def line(thread,field,v):
        return f'INFO {thread} platform_scene_handler.cpp:20] platform_{field}:{v}'
    a=line(10,'static_obs_distance',.35)
    b=line(20,'static_obs_distance',.4)
    x=line(10,'target_v',1.5)
    y=line(20,'target_v',.3)
    assert [(v['thread'],v['formatted_m'],v['mps']) for v in d.handler([a,b,y,x])]==[(20,.4,.3),(10,.35,1.5)]
    for rejected in [[a,y],[x],[a,b,x],[a,a,x]]:
        with pytest.raises(ValueError):
            list(d.handler(rejected))
