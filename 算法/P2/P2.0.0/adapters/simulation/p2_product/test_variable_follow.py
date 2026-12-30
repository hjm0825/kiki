"""In-memory observations for the four moving-leader ramps. No simulation or archive."""
from copy import deepcopy
from hashlib import sha256
import struct
import unittest

from .cases import compile_case
from .scenarios import digest, header, vehicle, context
from .deployment import PLUGINS
from .test_traffic_window import samples
from .traffic_window import complete_follow, verify_follow
from .verdict_traffic import assess

END = dict(status='observed_follow', reason='follow_window_complete', collision=False,
           measured_stop=False, arrived=False)
# Independently specified core effective speeds, start times and durations.
RAMPS = {1891: [(40000, 5000, .5)], 1930: [(40000, 400, .2)], 1954: [(40000, 2000, 1.5)],
         1981: [(40000+4000*i, 1000, .5 if i%2 else 1.) for i in range(6)]}


def columns(points):
    packed = b''.join(struct.pack('<d', pt[k] if k=='speed' else pt['pose'][k])
                      for k in ('x','y','yaw','speed') for pt in points)
    return sha256(packed).hexdigest()


def artificial(case, skip_first=False):
    # Explicit fixed ramps, independent of the implementation's schedule.
    first = case['slot']-case['rep']+1
    settings=dict(step_ms=50,vehicle=vehicle(),plugins=PLUGINS,interface='p2-simulation-v3',schema=1)
    version=dict(planner=dict(registration='P2Product_Planning',version='P2.0.0',
                 parameters_sha256=digest(settings),build_sha256='c'*64),controller=dict(
                 registration='C1_Control',version='C1.0.0',parameters_sha256='d'*64,build_sha256='e'*64))
    plugins={name:dict(api=api,id=key,version='1',
             parameters_sha256='b4514965eb06a437ecd525d55a23921f69aab8e2df6ab93c450906c99b002bc0')
             for name,(api,key) in PLUGINS.items()}
    events = case['program']['events']
    lead = events['q22_follow']['actions']['spawn']['command']
    starts = {'q22_follow': 0}
    actions = {0: ('q22_follow/1/spawn', lead)}
    clock = {0: ['q22_follow']}
    u = lead['speed']
    number = 0
    for start, duration, target in RAMPS[first]:
        for delta in range(50, duration+1, 50):
            if delta%400 == 50:
                number += 1
                key = f'q22_segment_{number:03d}'
                starts[key] = start+delta-50
                for at in range(starts[key], min(starts[key]+400, start+duration)+1, 50):
                    clock.setdefault(at, []).append(key)
            v = round(u+(target-u)*delta/duration, 10)
            cmd = dict(id=22, kind='vehicle', op='script', speed=v)
            actions[start+delta] = (key+'/1/v'+str((delta-50)%400//50+1), cmd)
        u = target
    frames = []
    x, lx, u, v, acc = 160., lead['x'], lead['speed'], 0., 0.
    for f in samples(case):
        t = f['sim_ms']
        i = t//50
        p = f['p2']
        ctx, d, ctl, packet = p['context'], p['decision'], p['control'], p['input']
        ctx.update(context(ctx['task'],case,digest(dict(version,speed='envelope.v1'))))
        d.update(pauses=[],event_results=[])
        world = f['world']
        world['permits']=dict(sends=[],replies=[])
        world.update(events=[], manual_triggers=[], event_overrides={})
        if t:
            lx += .05*u
        if t in actions:
            uid, command = actions[t]
            u = command['speed']
            world['results'] = [dict(origin='event', event=uid, trigger_ms=t, dispatch_ms=t,
                                     effective_ms=t, scene_epoch=ctx['epoch'], command=command, error='')]
        for key in clock.get(t, ()):
            group = {}
            for name, action in events[key]['actions'].items():
                due = starts[key]+action.get('delay_ms',0)
                sent = due if due <= t else None
                group[name] = dict(command=action['command'], status='done' if sent is not None else 'waiting',
                                   requested_ms=due, sent_ms=sent, effective_ms=sent, completed_ms=sent,
                                   error=None, waiting_for=None, observed_ms=None)
            world['events'].append(dict(event=key, trigger_ms=starts[key], occurrence=1, actions=group,
                                        time_drift_ms=None,position_drift_m=None))
        f['objects'][0].update(x=lx, speed=u)
        f['observation']['objects'][0].update(x=lx, speed=u)
        raw, = f['sensor_input']['objects']
        raw['pose']['x'], raw['vx'] = lx, u
        packet.update(events=[], scene=dict(tracks=[dict(id=raw['id'],kind='vehicle',occluded=False)],
                      overtake=False,allow_opposing=False))
        previous_v = v
        if t:
            v = next_v
            x += .025*(previous_v+v)
        target = min(1.2,u+.1 if 10000 <= t < 13000 else u)
        if skip_first and 40050 <= t < 44050:
            target = .5
        target = max(v-.45,min(v+.128,target)) if t else 0.
        delta_v = min(.02,max(-.025,target-v)) if t else 0.
        next_v = v+delta_v
        old_acc, acc = acc, (v-previous_v)*20.
        gap = 5.+(lx-lead['x'])-(x-160.)
        f.update(x=x,speed=v,acceleration=acc,jerk=(acc-old_acc)*20 if t else None,
                 yaw_rate=0.,steer_deg=0.,target_speed=target if t else None,
                 clearance=gap,swept_clearance_lower_m=gap-.16)
        z = dict(controller_pid=111,request_seq=i+1,measurement_sequence=i+1,
                 measurement_stamp_ms=t,speed_mps=v,lease_receive_s=1+i/32,
                 lease_gap_s=1/32 if t else None,lease_received=True,lease_enabled=bool(t),
                 lease_reason='accepted',tracker_executed=bool(t),wire_version=3,
                 trajectory_layout='xy_yaw_speed_columns_f64')
        ids = dict(planner_instance=ctx['task']+'/222/1',controller_instance=ctx['task']+'/111/2')
        selected = dict(path='offset.v1',speed='envelope.v1',behavior='p2.motion.v1')
        p.update(planner_pid=222,product=dict(installation=dict(**version,planner_instance=ids['planner_instance'],
                 control_adapter='C1Product_Control',plugins=plugins)))
        d['product']['composition']=dict(active=None,attempt=None,trial=None,published=False,
                          planner_instance=ids['planner_instance'],controller_instance=None)
        ctl.update(cte=0. if t else None,target_speed=target)
        f['sdk_ms']=1000+t
        f['observation'].update(capture=dict(ms=t,due_ms=t,expires_ms=t+500,ids=[3221225494],missed=[],
                                  false_ids=[],offsets_m={}),transitions=[],discarded=[],override=None,
                                  sample_event=None,pose={k:f[k] for k in ('x','y','yaw')})
        d['permission']['reason']='route_activated' if t else 'waiting_for_control'
        z.update(authority_phase=d['permission']['phase'],authority_reason=d['permission']['reason'],lease_closed=False)
        if t:
            packet.update(controller_instance=ids['controller_instance'])
            reason = d['trajectory']['reason']
            z.update(trajectory_sequence=i+1,trajectory_stamp_ms=t,behavior='follow',trajectory_reason=reason)
            d['constraints'] = dict(header=header(ctx,'ld',t,i+1),stop=False,speed_limit=1.5,
                                    objects=[deepcopy({k:val for k,val in raw.items() if k!='kind'})])
            d['product']['guard'] = dict(valid=True,emergency=False,stop=False,cap=3.)
            lp = d['product']['lp']
            lp.update(observation_sequence=i+1,request_stop=False,
                      speed_algorithm=selected['speed'],path_algorithm=selected['path'],
                      timed=[[0.,target,0.,0.,1],[.6/target,0.,-target*target/.6,0.,1]])
            if first in (1954,1981) and 3050<=t<40050 or first in (1891,1930) and t>=52000:
                lp['pass']='ABANDONED'
            trace = dict(status={'ok':True},trial=False,state='activated' if t==50 else 'continued',
                         context=ctx,grant=2,stamp_ns=t*1000000,cycle=i+1,observation=i+1,instance=1,
                         previous_instance=None if t==50 else 1,action='B',
                         **selected,path_used=selected['path'],speed_used=selected['speed'],vehicle='T100')
            trial = dict(trace,trial=True,state='prepared') if t==50 else None
            d['product']['composition'] = dict(active=trace,attempt=deepcopy(trace),trial=trial,published=True,**ids)
            for point, dx in zip(d['trajectory']['points'],(0.,.3)):
                point['pose']['x'] = x+dx
                point['speed'] = target if not dx else 0.
            f['control']['reason'] = frames[-1]['p2']['control']['reason']
            # The positive sub-ULP input holds constant speed without coasting.
            ctl.update(throttle=max(1e-18,delta_v/.15) if delta_v>=0 else 0.,
                       brake=max(0.,-delta_v/.15),target_speed=target)
        points = d['trajectory']['points'] if t else []
        z.update(trajectory_points=len(points),trajectory_columns_sha256=columns(points))
        ctl.update(diagnostics=z,reason='tracking' if t else 'preparing')
        frames.append(f)
    report = dict(slot=case['slot'],cid=case['cid'],case_sha256=case['case_sha256'],
                  program_sha256=digest(case['program']),verified_frames=1801,last_ms=90000,
                  dispatch_ms=0,events_first_ms=starts,actors_first_ms={'3221225494':0},
                  actions={'event':len(actions)},errors=[],untriggered=[],unconfirmed=[],
                  incomplete_actions={},missing_external_ops=[],rejected=[],interruption=None,
                  trigger_ms=None,permit_sends=0,permit_replies=0,required_external_evidence=[],
                   receipts=[],incident={},reroute={})
    return frames, report


class VariableFollowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = compile_case(1981)
        cls.rows, cls.trigger = artificial(cls.case)

    def endpoint(self, c, f):
        return complete_follow(c,f['sim_ms'],f,f['p2']['decision'],f['p2']['control'],
                               event_starts=self.trigger['events_first_ms'])

    def test_all_original_repeats_and_changes(self):
        for first, schedule in RAMPS.items():
            for n in range(first,first+3):
                with self.subTest(slot=n):
                    c = compile_case(n)
                    frames, report = artificial(c)
                    self.assertTrue(complete_follow(c,90000,frames[-1],frames[-1]['p2']['decision'],
                                    frames[-1]['p2']['control'],event_starts=report['events_first_ms']))
                    proof = verify_follow(c,frames,END,report)
                    self.assertEqual(proof['distance_trigger_ms'], 40000)
                    self.assertEqual((proof['observed_ms'],proof['frames']),(90000,1801))
                    self.assertTrue(proof['before']['steady'])
                    self.assertTrue(all(m['decision_lag_ms']==0 and m['lag_ms']==50 for m in proof['changes']))
                    self.assertGreater(proof['abandoned_samples'], 0)
                    if first == 1954:
                        self.assertAlmostEqual(proof['tail_speed_error_max_mps'],.3)
                        self.assertEqual(proof['max_speed_mps'],1.2)
                        self.assertIsNone(proof['stable_since_ms'])
                    else:
                        self.assertEqual(proof['tail_speed_error_max_mps'],0.)
                        self.assertIsNotNone(proof['stable_since_ms'])
                    self.assertEqual([(e['ms'],e['end_ms'],e['response_ms'],e['applied_ms'])
                                      for e in proof['changes']],
                                     [(t+50,t+duration,t+50,t+100) for t,duration,_ in schedule])
                    if n == first:
                        result = assess(c,frames,report,END,None)
                        if first == 1954:
                            self.assertTrue(any('同速稳距' in x['reason'] for x in result['findings']))
                        else:
                            self.assertEqual(result['findings'],[])
                        self.assertEqual((result['trigger_ms'],result['response_ms']),(40050,40050))

    def test_wrong_scope_clock_and_original_end(self):
        c, f = self.case, self.rows[-1]
        for n in (1837,1888,1894,1929,1940,1953,1984,2020,2092):
            self.assertFalse(self.endpoint(compile_case(n),f))
        for patch in (dict(rep=True),dict(slot=1983),dict(source='P2-Q28-R1'),dict(timeout_ms=89950),
                      dict(display_id='P1982'),dict(sensor={}),dict(layer='扩展'),dict(supported=False)):
            other = dict(c,**patch)
            other['case_sha256'] = digest({k:v for k,v in other.items() if k!='case_sha256'})
            self.assertFalse(self.endpoint(other,f))
        last = deepcopy(f)
        last['p2']['decision']['trajectory']['points'][0]['speed']=1.5
        self.assertFalse(self.endpoint(c,last))
        self.assertFalse(self.endpoint(c,self.rows[-2]))
        self.assertFalse(self.endpoint(c,dict(f,failed='observation_timeout')))
        for end in (dict(END,status='failed',reason='observation_timeout'),dict(END,collision=0),
                    dict(END,arrived=True),dict(END,measured_stop=True)):
            with self.assertRaises(ValueError):
                verify_follow(c,self.rows,end,self.trigger)
        for rows in (self.rows[1:],self.rows[:-1],self.rows[:1]+self.rows[:-1]):
            with self.assertRaises(ValueError):
                verify_follow(c,rows,END,self.trigger)

    def test_trigger_action_and_actor_disagreements(self):
        for change in (dict(trigger_ms=0),dict(dispatch_ms=False),dict(events_first_ms={}),dict(actors_first_ms={'1':0}),
                       dict(actions={'event':120}),dict(untriggered=['q22_segment_001']),
                       dict(errors=['action']),dict(incomplete_actions={'v1':'waiting'}),
                       dict(rejected=['q22_segment_013']),dict(interruption='fail')):
            with self.subTest(change=change),self.assertRaises(ValueError):
                verify_follow(self.case,self.rows,END,dict(self.trigger,**change))

    def test_adversarial_receipts_and_motion(self):
        for i, path, value in (
            (0,('world','results',0,'effective_ms'),False),
            (5,('p2','input','events'),['unauthorized']),
            (5,('p2','decision','product','lp','pass'),'ABANDONED'),
            (66,('p2','decision','product','lp','pass'),'LEAVING'),
            (67,('p2','decision','product','lp','pass'),'COMPLETED'),
            (68,('p2','decision','product','lp','intent'),'OVERTAKE'),
            (69,('p2','decision','product','guard','emergency'),True),
            (6,('p2','decision','product','composition','planner_instance'),'fake'),
            (7,('p2','decision','product','composition','controller_instance'),'fake'),
            (1,('p2','decision','product','composition','trial','grant'),1),
            (7,('p2','decision','product','lp','speed_algorithm'),'other'),
            (7,('p2','decision','product','lp','timed',0,1),1.5),
            (7,('p2','control','target_speed'),1.5),
            (8,('p2','decision','constraints','objects',0,'id'),'3221225495'),
            (8,('p2','decision','constraints','header','expires_ms'),400),
            (9,('p2','decision','product','lp','observation_sequence'),8),
            (10,('p2','decision','product','ld','left'),True),
            (11,('p2','decision','product','composition','active','trial'),True),
            (12,('p2','decision','product','composition','attempt','instance'),2),
            (13,('p2','control','diagnostics','lease_gap_s'),.5),
            (14,('p2','control','diagnostics','controller_pid'),222),
            (15,('p2','control','diagnostics','trajectory_columns_sha256'),'a'*64),
            (16,('p2','control','receipt','accepted'),1),
            (17,('p2','control','diagnostics','lease_enabled'),False),
            (18,('p2','control','diagnostics','tracker_executed'),False),
            (19,('p2','control','receipt','grant'),9),
            (20,('p2','decision','permission','move'),1),
            (21,('collision',),0),
            (22,('swept_clearance_lower_m',),.09999),
            (23,('sweep_unknown',),True),
            (24,('speed',),float('nan')),
            (800,('world','events',0,'trigger_ms'),40050),
            (800,('world','events',0,'actions','v1','completed_ms'),40000),
            (801,('world','results'),[]),
            (801,('world','results',0,'effective_ms'),40000),
            (801,('world','results',0,'command','speed'),.6),
            (801,('objects',0,'x'),999.),
            (801,('observation','objects',0,'speed'),.5),
            (801,('sensor_input','objects',0,'vx'),.5),
            (801,('p2','decision','product','lp','target'),'123'),
            (801,('p2','decision','product','lp','expires_ns'),40050000000),
            (801,('p2','control','receipt','header','sequence'),801),
            (801,('p2','decision','trajectory','grant'),1),
            (802,('control','source_ms'),40000),
            (802,('control','throttle'),0.),
            (802,('acceleration',),0.),
            (802,('speed',),.5),
            (802,('p2','input','receipt','accepted'),False),
            (809,('world','events',0,'actions','v1','status'),'waiting'),
            (882,('world','results',0,'event'),'q22_segment_001/1/v2'),
            (1602,('p2','protection'),'fault'),
        ):
            rows = self.rows.copy()
            node = rows[i] = deepcopy(rows[i])
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = value
            with self.subTest(i=i,path=path),self.assertRaises(ValueError):
                verify_follow(self.case,rows,END,self.trigger)

    def test_consistent_c1_hash_does_not_authorize_unlawful_plan(self):
        for violation in ('exit', 'speed', 'reverse'):
            rows = self.rows.copy()
            p = rows[75] = deepcopy(rows[75])
            d = p['p2']['decision']
            points = d['trajectory']['points']
            timed = d['product']['lp']['timed']
            if violation=='exit':
                points[1]['pose']['y'] += 1.
            elif violation=='speed':
                points[0]['speed'] = timed[0][1] = 1.5
            else:
                timed[0][4] = -1
            p['p2']['control']['diagnostics']['trajectory_columns_sha256']=columns(points)
            with self.subTest(violation=violation), self.assertRaisesRegex(ValueError,'规划越线'):
                verify_follow(self.case, rows, END, self.trigger)

    def test_later_cycle_does_not_supply_first_response(self):
        frames, trigger = artificial(self.case,skip_first=True)
        proof = verify_follow(self.case,frames,END,trigger)
        self.assertIsNone(proof['changes'][0]['response_ms'])
        self.assertIsNotNone(proof['changes'][2]['response_ms'])
        result = assess(self.case,frames,trigger,END,None)
        self.assertEqual(result['trigger_ms'],40050)
        self.assertIsNone(result['response_ms'])
        self.assertTrue(any('第1次变速' in f['reason'] for f in result['findings']))

    def test_preexisting_acceleration_and_boundary(self):
        from .traffic_window import _responses
        def row(acc, speed, target):
            return dict(acceleration=acc,speed=speed,p2=dict(control=dict(target_speed=target,brake=0.,
                        receipt=dict(grant=2,header={'sequence':2}))))
        # Already accelerating at first observation. The only new acceleration
        # begins exactly at the next segment, and cannot explain the first one.
        changes = [dict(ms=50,sign=1),dict(ms=200,sign=-1)]
        rows = [row(.1,.4,.5),row(.1,.405,.6),row(.1,.41,.7),row(0,.41,.7),
                row(.1,.415,.6),row(-.1,.410,.5)]
        _responses(changes,rows,[5.]*6)
        self.assertTrue(changes[0]['already'])
        self.assertTrue(changes[0]['simultaneous'])
        self.assertIsNone(changes[0]['response_ms'])
        self.assertEqual(changes[1]['applied_ms'],250)

    def test_reset_projection_and_initial_state_cannot_be_self_certified(self):
        for replace in ('parameters','version','api','attempt','published','capture','intervention'):
            rows=self.rows.copy()
            f=rows[0]=deepcopy(rows[0])
            install=f['p2']['product']['installation']
            if replace=='parameters':
                for value in install['plugins'].values():
                    value['parameters_sha256']=digest({})
            elif replace=='version':
                install['plugins']['path']['version']='2'
            elif replace=='api':
                install['plugins']['speed']['api']='p2.speed/2'
            elif replace=='attempt':
                f['p2']['decision']['product']['composition']['attempt']={}
            elif replace=='published':
                f['p2']['decision']['product']['composition']['published']=True
            elif replace=='capture':
                f['observation']['capture']['missed']=[3221225494]
            else:
                f['observation']['override']={}
            with self.subTest(replace=replace), self.assertRaises(ValueError):
                verify_follow(self.case,rows,END,self.trigger)

    def test_valid_hash_cannot_substitute_for_geometry_target_or_generation(self):
        for change in ('negative_dt','backward','join','limits','target','previous','attempt','terminal',
                       'displacement','acceleration','direction','capture','protocol','permission','trial'):
            rows=self.rows.copy()
            f=rows[75]=deepcopy(rows[75])
            d=f['p2']['decision']
            comp=d['product']['composition']
            pts=d['trajectory']['points']
            timed=d['product']['lp']['timed']
            if change=='negative_dt':timed[1][0]=-1.
            if change=='backward':pts[1]['pose']['x']=pts[0]['pose']['x']-.3
            if change=='join':pts[0]['pose']['x']+=.02
            if change=='limits':pts[1]['pose']['x']=351.
            if change=='target':f['target_speed']=f['p2']['control']['target_speed']=.25
            if change=='previous':
                for k in ('active','attempt'):comp[k]['previous_instance']=999
            if change=='attempt':comp['attempt']['instance']=True
            if change=='terminal':pts[1]['speed']=timed[1][1]=.1
            if change=='displacement':pts[1]['pose']['x']+=.01
            if change=='acceleration':timed[1][2]=0
            if change=='direction':timed[1][4]=True
            if change=='capture':f['observation']['capture']['due_ms']+=50
            if change=='protocol':f['execution_receipt']['accepted']=1
            if change=='permission':f['world']['permits']['sends']=[{}]
            if change=='trial':comp['trial']={}
            f['p2']['control']['diagnostics']['trajectory_columns_sha256']=columns(pts)
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_follow(self.case,rows,END,self.trigger)

    def test_observation_requires_actual_event_clock(self):
        f=self.rows[-1]
        args=(self.case,90000,f,f['p2']['decision'],f['p2']['control'])
        self.assertFalse(complete_follow(*args))
        self.assertFalse(complete_follow(*args,event_starts=dict(self.trigger['events_first_ms'],q22_segment_001=40050)))
        self.assertTrue(complete_follow(*args,event_starts=self.trigger['events_first_ms']))
        for bad in (dict(permit_sends=1),dict(permit_replies=True),dict(incident={'foreign':True})):
            with self.assertRaises(ValueError):
                verify_follow(self.case,self.rows,END,dict(self.trigger,**bad))
