"""In-memory Q22 receipts and geometry, no transport, SDK or native replay."""
import math
import unittest
from copy import deepcopy
from types import SimpleNamespace

from .cases import compile_case
from .curve_geometry import LEADER
from .observation import complete_hold
from .scenarios import SPEC, STEP, header, context, pose
from .sequence_follow import (_curve_pair, _curve_report, _decision, _feedback, _standstill,
                              selected, verify_hold)
from .test_curve_geometry import _frame
from .test_stop_profile import samples
from .traffic_window import complete_follow, verify_follow
from .dispatch_guard import _receipt_gate
from unittest.mock import patch


def command(frame,ctx,leader,holding):
    t=frame['sim_ms']
    seq=t//STEP+1
    origin={k:frame[k] for k in ('x','y','yaw')}
    span=.1 if holding else .3
    end=pose(frame['x']+span*math.cos(frame['yaw']),frame['y']+span*math.sin(frame['yaw']),frame['yaw'])
    speed=0. if holding else 1.
    reason='follow:'+str(leader)
    pts=[dict(pose=origin,speed=speed),dict(pose=end,speed=0.)]
    tr=dict(behavior='stop' if holding else 'follow',header=header(ctx,'lp',t,seq),grant=2,
            points=pts,reason=reason)
    room=frame['clearance']-1.
    lead=frame['objects'][0]['speed']
    raw=max(0.,lead+.45*(room-lead*1.5))
    limit=dict(object=str(leader),merging=False,lead_mps=lead,available_m=room,
               original_mps=raw,limited_mps=raw,continuity_mps=None)
    lp=dict(source_ns=t*1000000,expires_ns=(t+100)*1000000,status=2,accepted=True,
            headway=[limit],station=1.,terminal_s=1.+(0. if holding else room),
            target=str(leader),reason=reason,block=reason,intent='FOLLOW',safety='NORMAL',
            state=4 if holding else 3,**{'pass':'NONE'},replan=False,request_stop=False,
            path_algorithm='' if holding else 'offset.v1',speed_algorithm='' if holding else 'envelope.v1',
            behavior_cap_mps=min(raw,1.2),timed=[[0.,speed,0.,0.,1],
                         [.1,0.,0.,0.,1] if holding else [.6,0.,-1/.6,0.,1]])
    ld=dict(source_ns=t*1000000,deadline_ns=(t+100)*1000000,headway_s=1.5,margin_m=.1,
            station=1.,valid=True,stop=False,overtake=False,left=False,right=False,speed_limit=1.5)
    product=dict(lp=lp,ld=ld,guard=dict(valid=True,stop=False,emergency=False,cap=3.))
    d=dict(permission=dict(context=ctx,phase='running',grant=2,move=True),now_ms=t,settled=False,
           trajectory=tr,product=product,validation=dict(ok=True))
    c=dict(receipt=dict(grant=2,accepted=True,at_goal=False,stopped=holding,header=header(ctx,'c1',t,seq)),
           throttle=0.,brake=1. if holding else 0.,steer=0.,cte=None if holding else 0.,
           target_speed=speed,state='braking' if holding else 'tracking',reason=reason if holding else 'tracking')
    return d,c


def curved(case):
    t=150000
    f=_frame(case,t)
    obj=f['objects'][0]
    ctx=context(f['world']['token'],case,'a'*64)
    f['observation']=dict(source='S',mode='ideal',state='observed',objects=[deepcopy(obj)],
                          sample_ms=t,delivered_ms=t,expires_ms=t+500)
    state=dict(id=str(LEADER),kind='vehicle',dynamic=True,pose=pose(obj['x'],obj['y'],obj['yaw']),
               vx=math.cos(obj['yaw']),vy=math.sin(obj['yaw']),length=obj['length'],width=obj['width'])
    f['sensor_input']=dict(objects=[state],complete=True,header=header(ctx,'perception',t,t//STEP+1))
    return (case,t,f,*command(f,ctx,LEADER,False))


class SequenceTests(unittest.TestCase):
    def test_distinct_curve_endpoint_and_end_observation(self):
        for slot in (2020,2021,2022):
            args=curved(compile_case(slot))
            self.assertTrue(complete_follow(*args,event_starts={}))
            self.assertFalse(complete_follow(*args,event_starts={'q22_follow':0}))
            self.assertFalse(complete_follow(args[0],90000,*args[2:],event_starts={}))
        self.assertFalse(selected(compile_case(2023)))
        self.assertFalse(selected(compile_case(2019)))
        self.assertFalse(selected(compile_case(2068)))
        self.assertFalse(selected({'slot':2020.}))
        for mutate in (
            lambda c,f,d,u:c.update(rep=2),
            lambda c,f,d,u:f['world']['s04'].update(longitudinal_m=f['clearance']+1),
            lambda c,f,d,u:f['sensor_input']['objects'][0].update(vx=1.,vy=0.),
            lambda c,f,d,u:f['observation']['objects'][0].update(yaw=0.),
            lambda c,f,d,u:d['product']['lp'].update(target='22'),
            lambda c,f,d,u:d['product']['lp']['headway'][0].update(original_mps=0),
            lambda c,f,d,u:d['product']['lp'].update(behavior_cap_mps=.99),
            lambda c,f,d,u:d['product']['ld'].update(left=True),
            lambda c,f,d,u:d['trajectory']['points'][1]['pose'].update(x=412.),
            lambda c,f,d,u:d['product']['lp'].update(intent='STOP'),
            lambda c,f,d,u:u['receipt'].update(stopped=True),
            lambda c,f,d,u:u.update(target_speed=.98),
            lambda c,f,d,u:f.update(failed='observation_timeout'),
        ):
            c,t,f,d,u=curved(compile_case(2020))
            mutate(c,f,d,u)
            self.assertFalse(complete_follow(c,t,f,d,u,event_starts={}))
        self.assertRaises(ValueError,_curve_report,c,{},LEADER,3001)

    def test_curve_swept_and_turn_flag(self):
        case=compile_case(2020)
        old,f=(_frame(case,t) for t in (149950,150000))
        f['swept_clearance_lower_m']=f['clearance']-.1
        _curve_pair(old,f)
        f['world']['s04']['ego_turning']=True
        self.assertRaises(ValueError,_curve_pair,old,f)
        f['world']['s04']['ego_turning']=False
        f['swept_clearance_lower_m']+=.001
        self.assertRaises(ValueError,_curve_pair,old,f)

    def test_stationary_anchor_and_clock(self):
        case,rows,ctx,report=samples(2119)
        f=rows[-1]
        f.pop('p2')
        f['traffic_changes']=[]
        # Build a stationary car within the actual 8 cm LP goal tolerance.
        d,c=command(f,ctx,3221225494,True)
        self.assertFalse(complete_hold(case,90000,f,d,c,event_starts=report['events_first_ms']))
        f['x']+=f['clearance']-1.04
        f['observation']['pose']['x']=f['x']
        f.update(clearance=1.04,swept_clearance_lower_m=.99)
        d,c=command(f,ctx,3221225494,True)
        starts=report['events_first_ms']
        self.assertTrue(complete_hold(case,90000,f,d,c,event_starts=starts))
        self.assertFalse(complete_follow(case,90000,f,d,c,event_starts=starts))
        self.assertFalse(complete_hold(case,90000,f,d,c,event_starts={}))
        for mutate in (
            lambda m,u:m['trajectory']['points'][1]['pose'].update(x=f['x']),
            lambda m,u:m['trajectory']['points'][1].update(speed=.001),
            lambda m,u:m['product']['lp']['timed'][1].__setitem__(0,.2),
            lambda m,u:m['product']['lp'].update(speed_algorithm='envelope.v1'),
            lambda m,u:u.update(brake=.99),
            lambda m,u:u['receipt'].update(stopped=False),
            lambda m,u:u.update(cte=0.),
        ):
            p,u=deepcopy((d,c))
            mutate(p,u)
            self.assertFalse(complete_hold(case,90000,f,p,u,event_starts=starts))

    def test_standstill_timer_clears_at_first_positive_sample(self):
        v=dict(diagnostics=['lead_stop:22:unknown','standstill_ms:5000/5000','wait_reason_unverified:22'])
        self.assertEqual(_standstill(v,47000,0.,22,42000),42000)
        self.assertRaises(ValueError,_standstill,v,47000,.005,22,42000)
        self.assertRaises(ValueError,_standstill,v,47000,0.,22,None)
        self.assertIsNone(_standstill(dict(diagnostics=[]),47000,.005,22,42000))
        self.assertRaises(ValueError,_standstill,dict(diagnostics=[]),47000,0.,22,None)

    def test_reset_denies_truncation_even_if_label_changed(self):
        for n in (2020,2092,2119,2149,2194):
            case=compile_case(n)
            for status in ('observed_stop','failed','observed_follow'):
                run=SimpleNamespace(manifest={'condition':case},outcome=dict(status=status))
                with patch('p2_product.route_chain.trace'), patch('p2_product.receipt_audit.verify_continuation') as gate:
                    self.assertRaises(ValueError,_receipt_gate,run,[{}],{})
                    gate.assert_not_called()

    def test_resume_interval_cannot_borrow_from_next_cycle(self):
        from .sequence_report import _recovery_tail
        def frame(t):
            return SimpleNamespace(t=t,f={'objects':[{'speed':1.}], 'clearance':2.4},ack=True,
                                   planned=True,lp={'intent':'FOLLOW'},control={'target_speed':1.},v=1.)
        a=SimpleNamespace(by_ms={t:frame(t) for t in range(62000,89100,STEP)})
        cycle=dict(restored_ms=62000,until_exclusive_ms=67050)
        _recovery_tail(a,cycle)
        self.assertIsNone(cycle['stable_since_ms'])
        self.assertEqual(cycle['cruise_observed_ms'],5000)
        cycle['until_exclusive_ms']=72050
        _recovery_tail(a,cycle)
        self.assertEqual(cycle['stable_since_ms'],62000)
        a.by_ms[62000].control.update(target_speed=.99)
        _recovery_tail(a,cycle)
        self.assertIsNone(cycle['stable_since_ms'])
        self.assertEqual(cycle['same_speed_duration_ms'],9950)

    def test_feedback_is_paired_with_the_previous_c1_receipt(self):
        case=compile_case(2092)
        ctx=context('d'*32,case,'a'*64)
        old=dict(throttle=.1,brake=0.,steer=0.,
                 receipt=dict(grant=2,stopped=False),diagnostics=dict(stationary_ms=0))
        applied=dict(source_ms=50,accepted=True,throttle=.1,brake=0.,steer=0.)
        tracks=[]
        for source in ('map','gp','ld','lp','c1'):
            stamp=0 if source in ('map','gp') else 50 if source=='c1' else 100
            for track in ('business','health'):
                tracks.append(dict(source=source,track=track,instance=ctx['task'],usable=True,
                                   sequence=stamp//STEP+1,source_ns=stamp*1000000,deadline_ns=200000000,
                                   cause='follow:3221225494',code='accepted'))
        lp=dict(intent='FOLLOW',state=3,safety='NORMAL',station=.05,remaining=179.95,reason='follow:3221225494',status=2)
        motion=dict(measured_speed=.5,cause=lp['reason'],result=2,**lp)
        feedback=dict(motion=motion,evaluated=True,stopped=False,at_goal=False,progress='monitor',
                      grant=2,context=ctx,scene=ctx['scene'],map=ctx['map'],tracks=tracks,
                      business=dict(ok=True),health=dict(ok=True),evidence=dict(ok=True))
        data=dict(input=dict(ego=dict(header=header(ctx,'vehicle',100,3),measured=True,speed=.5,
                                     pose=dict(x=160.,y=400.,yaw=0.)),stationary_ms=0),
                  decision=dict(product=dict(feedback=feedback,lp=lp)))
        f=dict(sim_ms=100,speed=.5,x=160.,y=400.,yaw=0.,control=applied,p2=data)
        prev=dict(p2=dict(control=old))
        _feedback(f,prev,False,ctx)
        for change in (
            lambda f:f['control'].update(source_ms=100),
            lambda f:f['control'].update(throttle=.08),
            lambda f:f['p2']['decision']['product']['feedback']['tracks'][-1].update(source_ns=100000000),
            lambda f:f['p2']['decision']['product']['feedback']['tracks'][0].update(deadline_ns=100000000),
            lambda f:f['p2']['decision']['product']['feedback']['tracks'].pop(),
            lambda f:f['p2']['decision']['product']['feedback'].update(progress='following_stop'),
            lambda f:f['p2']['input']['ego'].update(speed=.5001),
        ):
            other=deepcopy(f)
            change(other)
            self.assertRaises(ValueError,_feedback,other,prev,False,ctx)

    def test_project_actual_heading_early_ties_and_discontinuity(self):
        from .follow_route import project,segments,values
        points=[dict(pose=dict(x=i*1.,y=0.,yaw=.05*i),s=1.*i,left=1.5,right=1.5,
                     edge='turn',speed_limit=1.5) for i in range(4)]
        r=dict(samples=points,goal=points[-1]['pose'],edges=['turn'])
        path=segments(r)
        self.assertEqual(project(path,dict(x=1.,y=.1)),(0,1.,.05))
        actor=dict(x=2.5,y=.4,yaw=.2,length=2.4,width=1.1,speed=1.)
        index,s,v,d=values(path,dict(x=.9,y=.2,objects=[actor]))
        self.assertEqual((index,s),(0,.9))
        self.assertAlmostEqual(v,math.cos(.075))
        self.assertAlmostEqual(d,2.5-.9-1.2*v-.55*math.sin(.075)-SPEC['envelope_m']['front']-1.)
        for row in (dict(speed_limit=2.),dict(s=1.),dict(edge='tamper'),
                    dict(pose=dict(x=2.,y=0.,yaw=1.))):
            other=deepcopy(r)
            other['samples'][2].update(row)
            self.assertRaises(ValueError,segments,other)

    def test_braking_cannot_use_a_response_before_the_accepted_reduction(self):
        from .sequence_report import _braking
        a=SimpleNamespace(by_ms={},start=lambda *x:None,response=lambda *x:None,miss=lambda *x:None)
        for t in range(0,301,STEP):
            a.by_ms[t]=SimpleNamespace(t=t,v=1.-.001*t,planned=True,ack=True,stopping=True,
                  f={'acceleration':-.1 if t in (100,200) else 0.,'control':{'source_ms':t-STEP}},
                  control={'target_speed':.9 if t>=150 else 1.})
        cycle=dict(cycle=1,brake_ms=50,restart_ms=None,until_exclusive_ms=350)
        _braking(a,cycle)
        self.assertEqual((cycle['first_command_ms'],cycle['measured_brake_ms']),(150,200))
        a.by_ms[200].f['control'].update(source_ms=100)
        _braking(a,cycle)
        self.assertIsNone(cycle['measured_brake_ms'])

    def test_moving_endpoint_is_not_a_stop(self):
        case,rows,ctx,report=samples(2149)
        f=rows[-1]
        f.pop('p2')
        f['traffic_changes']=[]
        d,c=command(f,ctx,3221225494,False)
        starts=report['events_first_ms']
        self.assertTrue(complete_follow(case,90000,f,d,c,event_starts=starts))
        self.assertFalse(complete_hold(case,90000,f,d,c,event_starts=starts))
        c['receipt'].update(stopped=True)
        self.assertFalse(complete_follow(case,90000,f,d,c,event_starts=starts))
