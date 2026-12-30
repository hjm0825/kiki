"""Synthetic counterexamples for the Q22.2 endpoint. No run, replay or rating is created."""
import unittest
from copy import deepcopy

from .cases import compile_case
from .scenarios import context, digest, header, pose
from .traffic_window import complete_follow, verify_follow


def samples(case, close=True):
    """Artificial straight-line kinematics, explicit receipts and one spawn."""
    ctx = context('b'*32, case, 'a'*64)
    command = case['program']['events']['q22_follow']['actions']['spawn']['command']
    lead = 3221225494
    x, y, v = 160., 400., 0.
    previous = None
    for t in range(0, 90001, 50):
        seconds = max(0., (t-50)/1000.)
        old = v
        v = min(.3*seconds, 1.+min(.2, max(0., (20-seconds)*.1)) if close else 1.)
        x += .025*(old+v)
        seq = t//50+1
        grant = 2 if t else 1
        actor = dict(command, id=lead, script_id=22, source='S', created_ms=0, source_ms=t,
                     x=command['x']+t/1000.)
        events = [] if t else [dict(origin='event', event='q22_follow/1/spawn', scene_epoch=ctx['epoch'],
                                    command=command, trigger_ms=0, dispatch_ms=0, effective_ms=0, error='')]
        world = dict(ms=t, token=ctx['task'], epoch=ctx['epoch'], entities=[actor], results=events,
                     ego_contacts=[], script_contacts=[])
        observation = dict(source='S', state='observed', mode='ideal', sample_ms=t, delivered_ms=t,
                           expires_ms=t+500, objects=[dict(actor)])
        seen = dict(id=str(lead), kind='vehicle', pose=pose(actor['x'], actor['y'], 0.),
                    length=actor['length'], width=actor['width'], dynamic=True, vx=1., vy=0.)
        obs = dict(complete=True, header=header(ctx, 'perception', t, seq), objects=[seen])
        r = dict(header=header(ctx, 'c1', t, seq), grant=grant, accepted=True, stopped=False, at_goal=False)
        p = dict(context=ctx, grant=grant, phase='running' if t else 'preparing', move=bool(t))
        ld = dict(source_ns=t*1000000, deadline_ns=(t+100)*1000000, speed_limit=1.5, valid=True,
                  stop=False, left=False, right=False, overtake=False)
        lp = dict(source_ns=t*1000000, expires_ns=(t+100)*1000000, intent='FOLLOW', accepted=True,
                  target=str(lead), safety='NORMAL', reason='follow:'+str(lead), **{'pass':'NONE'})
        trajectory = dict(behavior='follow', reason=lp['reason'], grant=grant, header=header(ctx, 'lp', t, seq),
                          points=[dict(pose=pose(x+dx,y,0.), speed=max(.1,v)) for dx in (0., .1)])
        decision = dict(now_ms=t, permission=p, settled=False, validation=dict(ok=bool(t)),
                        trajectory=trajectory if t else None, product=dict(ld=ld, lp=lp) if t else {})
        control = dict(receipt=r, state='tracking' if t else 'braking', target_speed=max(.1,v),
                       throttle=.1 if t and v > old else 0., brake=0. if t else 1., steer=0.)
        applied = dict(source_ms=t-50, accepted=True,
                       **{k:previous[k] for k in ('throttle','steer','brake')}) if t else {}
        last = previous['receipt'] if previous else None
        packet = dict(receipt=last, observations=obs, now_ms=t)
        p2 = dict(context=ctx, case_id=case['case_id'], decision=decision, control=control, input=packet,
                  protection='', fault=None)
        gap = 5.+t/1000.-(x-160.)
        yield dict(sim_ms=t, task_start_ms=0, failed='', arrived=False, speed=v, x=x, y=y, yaw=0.,
                   collision=False, road_contact=None, sweep_unknown=False, road_margin=.7,
                   swept_road_lower_m=.6, swept_clearance_lower_m=gap-.1, clearance=gap,
                   world=world, objects=[actor], observation=observation, sensor_input=obs,
                   execution_receipt=last, control=applied, p2=p2)
        previous = control


class TrafficWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = compile_case(1837)
        cls.frames = list(samples(cls.case))
        cls.end = dict(status='observed_follow', reason='follow_window_complete',
                       arrived=False, collision=False, measured_stop=False)
        cls.trigger = dict(slot=1837, cid=cls.case['cid'], case_sha256=cls.case['case_sha256'],
                           program_sha256=digest(cls.case['program']), verified_frames=1801, last_ms=90000,
                           dispatch_ms=0, events_first_ms={'q22_follow':0}, actors_first_ms={'3221225494':0},
                           actions={'event':1}, errors=[], untriggered=[], unconfirmed=[], incomplete_actions={},
                           missing_external_ops=[], rejected=[], interruption=None)

    def endpoint(self, f, case=None):
        return complete_follow(case or self.case, f['sim_ms'], f, f['p2']['decision'], f['p2']['control'])

    def test_interval_not_arrival_or_stop(self):
        self.assertTrue(self.endpoint(self.frames[-1]))
        self.assertFalse(self.endpoint(self.frames[-2]))
        proof = verify_follow(self.case, self.frames, self.end, self.trigger)
        self.assertEqual((proof['frames'],proof['follow_samples'],proof['first_follow_ms']), (1801,1800,50))
        self.assertEqual(proof['tail_speed_error_max_mps'], 0.)
        self.assertGreater(proof['approach_to_stable_ms'], 0)
        self.assertLess(proof['tail_mean_gap_m'], 5.)
        for slot in (1838,1839):
            c = compile_case(slot)
            self.assertTrue(self.endpoint(list(samples(c))[-1],c))

    def test_no_timeout_reclassification(self):
        for change in (dict(status='failed',reason='observation_timeout'), dict(status='observed_stop'),
                       dict(reason='observation_timeout'), dict(measured_stop=True), dict(arrived=True),
                       dict(collision=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_follow(self.case,self.frames,dict(self.end,**change))
        failed = dict(self.frames[-1],failed='observation_timeout')
        self.assertFalse(self.endpoint(failed))
        with self.assertRaises(ValueError):
            verify_follow(self.case,self.frames[:-1]+[failed],self.end)
        self.assertEqual(failed['failed'],'observation_timeout')
        stale = deepcopy(self.frames[-1])
        stale['p2']['control']['target_speed'] = 1.1
        self.assertFalse(self.endpoint(stale))

    def test_scope_complete_clock_and_trigger(self):
        for other in (compile_case(1888), dict(self.case,slot=1840), dict(self.case,rep=2),
                      dict(self.case,timeout_ms=89950), dict(self.case,category='S05')):
            self.assertFalse(self.endpoint(self.frames[-1],other))
        modified = deepcopy(self.case)
        modified['condition']['params']['front_mps'] = 1.2
        modified['cid'] = digest(modified['condition'])
        modified['case_sha256'] = digest({k:v for k,v in modified.items() if k!='case_sha256'})
        self.assertFalse(self.endpoint(self.frames[-1],modified))
        for rows in (self.frames[1:], self.frames[:-1], self.frames[:1]+self.frames[:-1]):
            with self.assertRaises(ValueError):
                verify_follow(self.case,rows,self.end)
        for change in (dict(errors=['spawn']),dict(interruption='abort'),dict(verified_frames=1800),
                       dict(events_first_ms={}),dict(actors_first_ms={'3221225495':0}),dict(last_ms=89950)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_follow(self.case,self.frames,self.end,dict(self.trigger,**change))

    def test_reject_corruption_outside_end_frame(self):
        for i,path,value in (
            (0,('world','results'),[]),
            (0,('speed',),.1),
            (2,('sim_ms',),50),
            (3,('objects',),[]),
            (5,('objects',0,'x'),185.),
            (5,('objects',0,'id'),99),
            (5,('observation','sample_ms'),0),
            (6,('sensor_input','objects',0,'vx'),.9),
            (7,('p2','input','observations','complete'),False),
            (8,('p2','decision','product','lp','target'),'1234'),
            (8,('p2','decision','product','lp','intent'),'KEEP'),
            (9,('p2','decision','product','ld','valid'),False),
            (9,('p2','decision','trajectory','grant'),1),
            (10,('p2','decision','validation','ok'),False),
            (11,('p2','control','receipt','accepted'),False),
            (12,('p2','control','receipt','header','sequence'),1),
            (13,('control','source_ms'),0),
            (14,('road_contact',),'left'),
            (15,('collision',),True),
            (16,('swept_clearance_lower_m',),.099),
            (17,('sweep_unknown',),True),
            (18,('speed',),float('nan')),
            (19,('p2','protection'),'controller_timeout'),
            (20,('speed',),1.5001),
            (21,('y',),401.2),
            (22,('failed',),'failure'),
            (23,('p2','control','throttle'),2.),
            (24,('swept_clearance_lower_m',),float('inf')),
            (25,('road_margin',),True),
            (26,('p2','decision','permission','grant'),-1),
            (27,('speed',),.3),
            (1601,('p2','control','target_speed'),.96),
            (1610,('speed',),.96),
        ):
            rows = self.frames.copy()
            node = rows[i] = deepcopy(rows[i])
            for field in path[:-1]:
                node = node[field]
            node[path[-1]] = value
            with self.subTest(i=i,path=path), self.assertRaises(ValueError):
                verify_follow(self.case,rows,self.end,self.trigger)

    def test_matching_end_speed_without_closing_is_insufficient(self):
        rows = list(samples(self.case,close=False))
        self.assertTrue(self.endpoint(rows[-1]))
        with self.assertRaisesRegex(ValueError,'未实际接近'):
            verify_follow(self.case,rows,self.end,self.trigger)
