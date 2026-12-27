"""后段场景的触发与实际履责分列。合成帧仅用于找误判。"""
from math import pi
from types import SimpleNamespace

import pytest

import representative_s03 as narrow
import representative_s04 as dynamic
from representative_obligations import narrow as judge_narrow,traffic
from representative_interaction import Interaction
from formal_native_inputs import frozen_car


def case(n):
    row=dynamic.selected()[n]
    a=dict(target='1',ms=50,last_ms=150,calls=3)
    facts=dict(ld=dict(first_forward={'1':{}},first_matched_ld={'1':{}},follow_transitions=[a]),
               last_ms=3000,started_ms=50,first_visible_ms={'1':0},stops=[],missed_ms=[],milestones=[],
               truth={1:[]},permit_echoes=[],curve_stage='弯后')
    view=dict(leader='1',actual_travel_m=1.,changes=[],stops=[],first_shift=500,first_follow_ms=50,
              first_out=None,first_overlap=600,first_brake=550,entered_lane=True,final_y=0.,
              first_free=2000,first_conflict=50,first_ego_cross=2500,crossing_occupied=None,
              vehicle_preserved=True,retained=False,final_gap=1.,phases={'ego':{'exit':dict(samples=0)}},
              stats=dict(target=dict(n=1),lead=dict(minimum=1.,maximum=1.)))
    def judge():
        return traffic(row,n,facts,view,True)
    return facts,view,judge


def test_all_admitted_s04_obligations():
    keys=[n for n,v in dynamic.selected().items() if not dynamic.blockers(v)]
    assert len(keys)==17
    for n in keys:
        facts,view,judge=case(n)
        assert type(judge()['obligations']) is bool


def test_follow_cannot_be_implied_by_constant_leader_or_one_command():
    facts,view,judge=case(1837)
    assert judge()['triggered'] and not judge()['obligations']
    view.update(first_follow_ms=None,retained=True)
    assert not judge()['checks']['confirmed_follow']
    view.update(actual_travel_m=0)
    assert not judge()['triggered']
    facts,view,judge=case(2020)
    assert judge()['triggered'] and not judge()['checks']['both_through']


def test_cut_in_not_out_or_partial():
    facts,view,judge=case(2740)
    assert judge()['triggered'] and judge()['checks']['cut_in_response']
    for y in (3.,1.5,.01):
        view['final_y']=y
        assert not judge()['triggered']
    view.update(final_y=0.,first_brake=None)
    assert judge()['triggered'] and not judge()['obligations']
    facts['ld']['follow_transitions'].append(dict(target='1',ms=600,last_ms=950))
    assert judge()['checks']['cut_in_response']
    view.update(first_shift=None)
    assert not judge()['triggered']


def test_second_target_receipt_not_handover():
    facts,view,judge=case(2812)
    facts['truth'][2]=[]
    facts['ld']['first_forward']['2']={}
    facts['ld']['first_matched_ld']['2']={}
    view.update(final_y=3.,first_out=850)
    assert judge()['triggered'] and not judge()['checks']['lead_handover']
    facts['ld']['follow_transitions'].append(dict(target='2',ms=600,last_ms=800,calls=3))
    assert not judge()['checks']['lead_handover']
    facts['ld']['follow_transitions'][-1].update(last_ms=1300,calls=1)
    assert not judge()['checks']['lead_handover']
    facts['ld']['follow_transitions'][-1].update(calls=4)
    assert judge()['checks']['lead_handover']
    facts['ld']['follow_transitions'].append(dict(target='1',ms=1500,last_ms=1600))
    assert not judge()['checks']['lead_handover']
    facts,view,judge=case(2833)
    view.update(final_y=3.,entered_lane=False)
    assert judge()['triggered'] and not judge()['checks']['no_false_follow']


def test_disabling_borrow_does_not_imply_fault_received():
    facts,view,judge=case(2269)
    view['stops']=[dict(stop=600,ego_confirmed=1750)]
    answer=judge()
    assert answer['triggered'] and answer['checks']['held_behind'] and not answer['obligations']
    view.update(first_out=2300)
    assert not judge()['checks']['no_borrow']
    view['stops'][0]['resume']=2500
    assert not judge()['triggered']
    view.update(vehicle_preserved=False)
    assert not judge()['triggered']


def test_crossing_exact_drop_and_recovery():
    facts,view,judge=case(3004)
    view.update(first_rear_clear=2850)
    facts.update(milestones=[dict(ms=400,events=['stopped_ms'])],
                 missed_ms=list(range(1400,1900,50)),recovered_after_drop=1900,
                 stop_release=dict(counts=dict(valid=12),gaps=[],events=[]),
                 drop=dict(active_ms=list(range(1400,1900,50)),released_ms=[1900],absent_ms=[]))
    assert judge()['triggered'] and judge()['obligations']
    facts['recovered_after_drop']=1950
    assert not judge()['triggered'] and not judge()['platform_issues']
    facts['recovered_after_drop']=1900
    missing=facts['missed_ms'].pop()
    assert not judge()['triggered'] and judge()['platform_issues']
    facts['drop']['absent_ms'].append(missing)
    assert not judge()['triggered'] and not judge()['platform_issues']
    facts['drop']['released_ms']=[1950]
    assert not judge()['triggered'] and judge()['platform_issues']


def test_waiting_for_echo_does_not_forbid_approaching_the_stop_point():
    from representative_permit_proof import queue_consumption,TOPIC
    facts,view,judge=case(2224)
    view.update(stops=[dict(stop=22000,resume=37000,ego_confirmed=24000,ego_resume=37500)],
                moving_after_echo=43400)
    facts.update(last_ms=45000,permit_echoes=[dict(seq=1)],queue_logs=[dict(allowed=None)])
    assert not judge()['obligations']
    visit=dict(permit_before=1,echo_before=[1],cross=43000)
    facts.update(visits=dict(sends=[dict(ms=42000,valid=True,seq=1,visit='A.1')],
                             visits={'A.1':visit}))
    assert not judge()['obligations']
    msg=dict(line=2,topic=TOPIC,area='s_22',zone=22,run=True)
    after=dict(line=3,check='allow')
    assert queue_consumption([after]) is None
    assert queue_consumption([dict(msg,area='s_23'),after]) is None
    assert queue_consumption([msg,dict(after,line=1)]) is None
    facts['queue_logs'][0]['allowed']=queue_consumption([msg,after])
    assert judge()['obligations']
    visit['echo_before']=[]
    assert not judge()['obligations']
    visit.update(echo_before=[1],cross=42000)
    assert not judge()['obligations']


def test_conflict_starts_at_near_edge_and_ends_with_ego_rear():
    row=dynamic.selected()[2983]
    shape=frozen_car()['envelope_m']
    scan=Interaction(row,shape,[2.,.6,2.5])
    axis=scan.axis
    x,y=axis.xy(axis.crossing,0.)
    ped=dict(x=x,y=y,yaw=axis.heading+pi/2,length=.5,width=.5,speed=1.,id=32,kind='pedestrian')
    for i,offset in enumerate((-.3,-.24,0.,4.)):
        x,y=axis.xy(axis.crossing-shape['front']+offset,0.)
        scan.step(dict(sim_ms=i*50,x=x,y=y,yaw=axis.heading,speed=1.,objects=[ped],plan_valid=True,
                       plan_ms=i*50,plan_speed=1.,target_speed=1.,acceleration=0.))
    data=dict(observed_frames=4,dispatch_ms=0,stops=[],trigger_ms=0)
    result=scan.finish(data)
    assert result['first_ego_cross']==result['crossing_occupied']==50
    assert result['first_center_cross']==100 and result['first_rear_clear']==150
    assert not scan.series[-1]['in_conflict']


def test_pedestrian_stop_requires_real_release_after_clearance():
    facts,view,judge=case(2983)
    view.update(first_rear_clear=2850)
    facts.update(stops=[dict(low_ms=350,confirmed_ms=1350,resume_ms=2450)],trigger_ms=100)
    assert not judge()['obligations']
    events=[dict(phase='stop',source_ms=150,matched=True,receipt=dict(target='1',ms=200)),
            dict(phase='release',source_ms=1850,matched=True,receipt=dict(target='',ms=2100),
                 held_by=dict(target='1',source_ms=150,in_source=True))]
    facts.update(stop_release=dict(events=events,verified=True))
    assert not judge()['obligations']
    events[1]['source_ms']=2000
    assert judge()['obligations']
    events[1]['receipt']['ms']=2500
    assert not judge()['obligations']
    events[1]['receipt']['ms']=2400
    facts['stops'][0]['resume_ms']=2350
    assert not judge()['obligations']
    facts['stops'][0]['resume_ms']=2450
    events[1]['held_by']['target']='other'
    assert not judge()['obligations']
    events[1]['held_by'].update(target='1',in_source=False)
    assert not judge()['obligations']


def test_narrow_wall_never_substitutes_for_a_pedestrian_or_block():
    obs=dict(visible={'wall':{},'actor':{}},linked_ms={'wall':[50,1200]},
             required_id='actor',counts=dict(forwarded=2,grid=2))
    facts=dict(marks=dict(moving=0,trigger=100,crossed=1400,block_visible=100,crossing_visible=150,arrived=1800),
               signals={},receipts=obs,stops=[dict(confirmed=1150,resume=1550)],missed_ms=[],
               gates=dict(entry=dict(ms=100),rear_out=dict(ms=1700)),gaps=[],timeline=dict(last=1850))
    for n in (1516,1786,1789):
        obs['linked_ms']['actor']=[50]
        assert not judge_narrow(n,facts,True)['observed']
        obs['linked_ms']['actor'].append(1000)
        assert judge_narrow(n,facts,True)['observed']
    facts['gates'].pop('rear_out')
    assert not judge_narrow(1516,facts,True)['checks']['whole_vehicle_exit']
    obs.update(required_id='wall')
    facts.update(missed_ms=list(range(100,1100,50)))
    assert judge_narrow(1762,facts,True)['triggered']
    facts['missed_ms'].pop()
    assert judge_narrow(1762,facts,True)['platform_issues']


def test_opposing_actor_wait_report_and_meeting_are_distinct():
    obs=dict(visible={'opposing':{}},linked_ms={'opposing':[350]},
             required_id='opposing',counts=dict(forwarded=1,grid=1))
    marks=dict(moving=50,trigger=100,actor_visible_before_entry=150,actor_out=2400,entry=2800,
               moving_after_actor_out=2500,arrived=5000)
    facts=dict(marks=marks,signals={},receipts=obs,stops=[],missed_ms=[],
               gates=dict(entry=dict(ms=2800),rear_out=dict(ms=4000)))
    assert not judge_narrow(1555,facts,True)['obligations']
    facts['stops']=[dict(confirmed=1300,resume=2300)]
    assert not judge_narrow(1555,facts,True)['obligations']
    facts['stops'][0].update(resume=2500)
    assert judge_narrow(1555,facts,True)['obligations']
    marks.update(entry=2400)
    assert not judge_narrow(1555,facts,True)['obligations']
    del marks['actor_out']
    marks.update(both_in=300,entry=250)
    facts['gates']['entry']['ms']=250
    facts['stops']=[dict(confirmed=1400)]
    report=judge_narrow(1561,facts,True)
    assert report['checks']['hold'] and not report['checks']['blockage_report'] and not report['obligations']
    assert not judge_narrow(1576,facts,True)['obligations']
    marks.update(side_by_side=2100,passed=2000)
    assert not judge_narrow(1576,facts,True)['obligations']
    facts['stops']=[]
    marks.update(passed=2600)
    assert judge_narrow(1576,facts,True)['obligations']
    facts['gates'].pop('rear_out')
    assert not judge_narrow(1576,facts,True)['obligations']


def test_long_passage_does_not_extrapolate_a_single_input_receipt():
    section=dict(no_end_in_view_ms=[200,250],both_visible_ms=[200,250],both_linked_ms=[200],exposed=[])
    obs=dict(visible={'1':{},'2':{}},linked_ms={'1':[200],'2':[200]},counts=dict(forwarded=2,grid=2))
    facts=dict(marks=dict(moving=0,entry=100,arrived=600),signals=dict(ld_entry=dict(ms=50),lp_centerline={}),
               receipts=obs,gates=dict(entry=dict(ms=100),rear_out=dict(ms=500)),missed_ms=[],long_passage=section)
    assert not judge_narrow(973,facts,True)['obligations']
    section['both_linked_ms'].append(250)
    assert judge_narrow(973,facts,True)['obligations']
    section['exposed'].append(dict(ms=200))
    assert judge_narrow(973,facts,True)['platform_issues']
    section.update(no_end_in_view_ms=[],both_visible_ms=[],both_linked_ms=[],exposed=[])
    assert not judge_narrow(973,facts,True)['obligations']


def test_actual_bend_reference_rejects_shifted_segment():
    turns=narrow.geo.turns(narrow.conditions()[1246])
    for i in range(4):
        points=[turns[i//2].pose((i%2+u)*pi/4) for u in (0.,.4,1.)]
        key='s03_arc_'+str(i)
        limit=SimpleNamespace(name=key,lanewidth=6.,left_lanenum=0,right_lanenum=0,obstype=0,maxspeed=1.5,direct=3)
        curve=SimpleNamespace(id=key,limit=limit,points=points,lanewidth=[6.]*3,llanenum=[0]*3,rlanenum=[0]*3)
        narrow.geo.reference_points(curve,turns)
        for changed in (points[::-1],[SimpleNamespace(x=p.x+10,y=p.y) for p in points]):
            curve.points=changed
            with pytest.raises(ValueError):
                narrow.geo.reference_points(curve,turns)


@pytest.mark.parametrize('first', [1066, 1246])
def test_gp_and_lp_keep_the_first_name_when_joining_neighboring_roads(first):
    from math import cos, sin
    from formal_bend_export import controls
    turns = narrow.geo.turns(narrow.conditions()[first])
    def point(x, y):
        return SimpleNamespace(x=x, y=y)
    def validate(points, name='s03_in'):
        limit = SimpleNamespace(name=name, lanewidth=6., left_lanenum=0, right_lanenum=0,
                                obstype=0, maxspeed=1.5, direct=3)
        count = len(points)
        curve = SimpleNamespace(id=name, limit=limit, points=points, lanewidth=[6.]*count,
                                llanenum=[0]*count, rlanenum=[0]*count)
        return narrow.geo.reference_points(curve, turns)
    # 按实际地图的三次贝塞尔段独立采样，保留接头重复点。
    points = [point(189 + i/20, 370.) for i in range(21)]
    for arc in turns:
        for half in (0, 1):
            knots = controls(arc, half, 2)
            for i in range(129):
                t = i/128
                weights = ((1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3)
                points.append(point(*(sum(a*b for a, b in zip(values, weights)) for values in zip(*knots))))
    end = turns[-1].pose(pi/2)
    points.extend(point(end.x + cos(end.yaw)*i/20, end.y + sin(end.yaw)*i/20) for i in range(21))
    validate(points)
    validate(points[21:], 's03_arc_0')
    for bad in (points[:21] + points[150:], points[:19] + points[61:],
                points[:125] + points[119:], points + [points[0]],
                points[:80] + [turns[0].pose(pi/8, .021)] + points[86:]):
        with pytest.raises(ValueError):
            validate(bad)
    with pytest.raises(ValueError):
        validate(points, 's03_arc_0')


def test_curve_phase_real_projections_and_mismatched_actor():
    row=dynamic.selected()[2020]
    shape=frozen_car()['envelope_m']
    scan=Interaction(row,shape,[2.,.6,2.5])
    for j,s in enumerate((-12.,-6.,0.,5.,12.,22.,26.,29.)):
        a,b=scan.route.pose(s),scan.route.pose(s+4.)
        actor=dict(scan.route.actor(s+4.,1.,shape),id=dynamic.world.object_id(dict(kind='vehicle',id=22)))
        actor['x'],actor['y']=scan.axis.xy(actor['x'],actor['y'])
        actor['yaw']+=scan.axis.heading
        x,y=scan.axis.xy(a.x,a.y)
        scan.step(dict(sim_ms=j*50,x=x,y=y,yaw=a.yaw+scan.axis.heading,speed=1.,objects=[actor],
            world=dict(s04=dict(scan.route.measure(a,b,shape),station_m=s+4.)),plan_valid=True,plan_ms=j*50,
            acceleration=0.,plan_speed=1.,target_speed=1.))
    key=scan.series[0]['id']
    data=dict(observed_frames=len(scan.series),dispatch_ms=0,stops=[],ld=dict(first_follow={key:dict(ms=0)},
              follow_transitions=[dict(ms=0,last_ms=350,target=key,calls=8)]))
    result=scan.finish(data)
    assert result['retained'] and all(v['samples'] and v['follow_intervals']==1
               for actor in result['phases'].values() for v in actor.values())
    assert 'clearance' in result['phases']['ego']['bend']['stats']
    scan.series[-1]['id']='foreign'
    with pytest.raises(ValueError,match='目标身份'):
        scan.finish(data)
