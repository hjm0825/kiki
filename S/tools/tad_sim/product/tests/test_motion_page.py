"""In-memory recorded inputs. No desktop, controller or simulation needed."""
from copy import deepcopy
import sqlite3
from unittest import TestCase

from product.channels import analysis
from product.motion_page import _applied


class Run:
    run_id = 'c'*32
    events = []
    manifest = dict(step_ms=50,snapshot=dict(p2_product=dict(ego='Ego_001',case_id='case',
                                                             version='P2.0.0',controller_version='C1.0.0')))
    _ref = 'ref'

    def __init__(self):
        self.frames, self.errors, self.reads = {}, {}, []
        for t in range(0,451,50):
            control = dict(brake=.75,throttle=0.,source_ms=200 if t==300 else t-50 if t else None)
            ctx = dict(task=self.run_id, ego='Ego_001', route=1)
            seq = t//50 + 1
            header = dict(context=deepcopy(ctx), source='c1', instance=self.run_id, version=1,
                          stamp_ms=t, expires_ms=t+100, sequence=seq)
            reply = dict(header=header, grant=1, accepted=True, stopped=False, at_goal=False)
            ctl = dict(target_speed=1.5, cte=.06, state='tracking', receipt=reply)
            permission = dict(context=deepcopy(ctx), grant=1, move=True)
            ld = dict(valid=True, stop=False, source_ns=t*1_000_000, deadline_ns=(t+100)*1_000_000,
                      speed_limit=1.75)
            product = dict(events=[], control=dict(source_ms=t, instance=self.run_id, version='C1.0.0',
                           state='tracking', input=dict(grant=1,sequence=seq),
                           output=deepcopy(reply), elapsed_ms=.3),
                           ld=dict(source_ms=t, instance=self.run_id, version='P2.0.0', state='evaluated',
                                   input=seq, output=deepcopy(ld), elapsed_ms=.2))
            decision = dict(permission=permission, product=dict(ld=ld), constraints=dict(speed_limit=1.75))
            p = dict(context=ctx, case_id='case', decision=decision, control=ctl, product=product)
            self.frames[t] = dict(p2=p,sim_ms=t,control=control,speed=2.,acceleration=t/1000)

    def connect(self):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE frames(t INTEGER PRIMARY KEY,ref INTEGER)')
        db.executemany('INSERT INTO frames VALUES(?,?)',((t,t) for t in self.frames))
        db.commit()
        return db

    def _sample(self,db,t,ref,channels):
        self.reads.append(t)
        return self.frames[t],self.errors.get(t,{})


class MotionPageTest(TestCase):
    def setUp(self):
        self.run = Run()

    def page(self,start=0,end=450):
        page = analysis(self.run,start,end)
        self.assertEqual(page['run_id'],self.run.run_id)
        return {r['t']:r for r in page['rows']}

    def test_direct_source_and_distinct_c1_measurements(self):
        original = deepcopy(self.run.frames)
        row = self.page(300,300)[300]
        self.assertEqual(self.run.reads,[250,300])
        self.assertEqual(row['motion'],dict(state='bound',source_ms=200,present=True))
        self.assertEqual(row['values']['applied_age'],100)
        self.assertEqual(row['values']['brake'],.75)
        self.assertEqual(row['values']['target'],1.5)
        self.assertEqual(row['values']['lateral'],.06)
        self.assertEqual(row['values']['speed_error'],.5)
        self.assertEqual(row['values']['maximum'],1.75)
        self.assertEqual(self.run.frames,original)

    def test_no_fill_during_source_loss(self):
        for t in (250,300,350):
            self.run.frames[t]['control']['source_ms'] = None
        rows = self.page()
        self.assertEqual(rows[0]['motion']['state'],'initial')
        for t in (250,300,350):
            self.assertEqual(rows[t]['motion'],dict(state='unbound',present=True))
            self.assertNotIn('applied_age',rows[t]['values'])
            self.assertEqual(rows[t]['values']['brake'],.75)
        self.assertEqual(rows[400]['values']['applied_age'],50)

    def test_absent_frame_is_not_an_empty_event_lane_or_an_interpolation(self):
        del self.run.frames[200]
        rows = self.page()
        self.assertEqual(rows[200]['states'],[None]*7)
        self.assertFalse(rows[200]['motion']['present'])
        self.assertFalse(rows[200]['values'])
        self.assertNotIn('jerk',rows[250]['values'])
        self.assertAlmostEqual(rows[300]['values']['jerk'],1.)
        self.assertTrue(rows[250]['motion']['present'])
        self.assertIsNone(rows[250]['states'][0])

    def test_invalid_identity_and_context_boundary(self):
        self.run.frames[150]['p2']['context']['task'] = 'x'*32
        self.run.frames[350]['p2']['context']['route'] = 2
        rows = self.page()
        self.assertFalse(rows[150]['motion']['present'])
        for t in (200,350,400):
            self.assertNotIn('jerk',rows[t]['values'])
        self.assertIn('jerk',rows[450]['values'])

    def test_damaged_control_only(self):
        self.run.errors[200] = {'control':'bad block'}
        self.run.frames[250]['control'].update(throttle=True,brake=float('inf'))
        self.run.frames[300].pop('control')
        rows = self.page()
        for t in (200,250,300):
            self.assertNotIn('brake',rows[t]['values'])
            self.assertNotIn('throttle',rows[t]['values'])
            self.assertIn('speed',rows[t]['values'])
        for t in (200,300):
            self.assertEqual(rows[t]['motion']['state'],'absent')
            self.assertNotIn('applied_age',rows[t]['values'])

    def test_clock_domain_and_offsets(self):
        for value in (True,'250',250.,-50,300,350,249):
            self.assertEqual(_applied(dict(source_ms=value),{},300,50),dict(state='invalid'))
        self.assertEqual(_applied(dict(source_ms=0),{},50,50),dict(state='bound',source_ms=0))

    def test_missing_foreign_or_unconfirmed_c1_cannot_supply_the_target(self):
        for alter in (
                lambda p: p['product'].pop('control'),
                lambda p: p['product']['control'].update(instance='x'*32),
                lambda p: p['product']['control'].update(version='C2.0.0'),
                lambda p: p['product']['control'].update(source_ms=250),
                lambda p: p['product']['control']['input'].update(sequence=6),
                lambda p: p['product']['control']['output'].update(grant=99),
                lambda p: p['control'].pop('receipt'),
                lambda p: p['decision']['permission'].update(grant=2),
                lambda p: p['decision']['permission']['context'].update(route=2),
                lambda p: p['decision']['permission'].update(grant=True)):
            with self.subTest(line=alter.__code__.co_firstlineno):
                self.run = Run()
                alter(self.run.frames[300]['p2'])
                row = self.page(300,300)[300]
                self.assertIsNone(row['states'][6])
                self.assertIsNone(row['sources'][6])
                self.assertIn('c1_report',row['gaps'])
                self.assertFalse({'target','speed_error','lateral','c_ms'} & row['values'].keys())
                self.assertEqual(row['values']['maximum'],1.75)
                self.assertEqual(row['values']['brake'],.75)
                self.assertEqual(row['values']['applied_age'],100)

    def test_consistently_copied_but_wrong_c1_header(self):
        for change in [dict(source='other'),dict(sequence=6),dict(instance='x'*32),
                       dict(stamp_ms=250),dict(expires_ms=300),dict(version=True),
                       dict(context=dict(task=self.run.run_id,ego='Ego_001',route=True))]:
            with self.subTest(change=change):
                self.run = Run()
                p = self.run.frames[300]['p2']
                p['control']['receipt']['header'].update(change)
                p['product']['control']['output'] = deepcopy(p['control']['receipt'])
                row = self.page(300,300)[300]
                self.assertIsNone(row['states'][6])
                self.assertFalse({'target','speed_error','lateral'} & row['values'].keys())
                self.assertEqual(row['values']['brake'],.75)

    def test_c1_rejection_keeps_state_without_promoting_a_failsafe_zero_to_a_target(self):
        p = self.run.frames[300]['p2']
        p['control']['receipt']['accepted'] = False
        p['control'].update(state='rejected',target_speed=0.,cte=None)
        p['product']['control'].update(state='rejected',output=deepcopy(p['control']['receipt']))
        row = self.page(300,300)[300]
        self.assertEqual(row['states'][6],'rejected')
        self.assertEqual(row['sources'][6],300)
        self.assertFalse({'target','speed_error','lateral'} & row['values'].keys())
        self.assertEqual(row['values']['brake'],.75)

    def test_unbound_ld_does_not_reuse_decision_constraints(self):
        for alter in (
                lambda p: p['product'].pop('ld'),
                lambda p: p['product']['ld'].update(version='P1.0.0'),
                lambda p: p['product']['ld'].update(instance='x'*32),
                lambda p: p['product']['ld'].update(source_ms=250),
                lambda p: p['product']['ld']['output'].update(speed_limit=3.),
                lambda p: p['decision'].update(origin='independent_guard'),
                lambda p: p['decision']['product'].pop('ld')):
            with self.subTest(line=alter.__code__.co_firstlineno):
                self.run = Run()
                alter(self.run.frames[300]['p2'])
                row = self.page(300,300)[300]
                self.assertIsNone(row['states'][4])
                self.assertIsNone(row['sources'][4])
                self.assertIn('ld_report',row['gaps'])
                self.assertFalse({'maximum','ld_ms'} & row['values'].keys())
                self.assertEqual(row['values']['speed_error'],.5)
                self.assertEqual(row['values']['brake'],.75)

    def test_invalid_or_expired_ld_does_not_set_a_cap(self):
        for change in [dict(valid=False),dict(deadline_ns=300_000_000),
                       dict(source_ns=299_999_999),dict(speed_limit=True),dict(speed_limit=-1.)]:
            with self.subTest(change=change):
                self.run = Run()
                p = self.run.frames[300]['p2']
                ld = p['decision']['product']['ld']
                ld.update(change)
                p['product']['ld']['output'] = deepcopy(ld)
                if not ld['valid']:
                    p['product']['ld']['state'] = 'invalid'
                row = self.page(300,300)[300]
                self.assertNotIn('maximum',row['values'])
                if not ld['valid']:
                    self.assertEqual(row['states'][4],'invalid')
                self.assertEqual(row['values']['speed_error'],.5)
                self.assertEqual(row['values']['applied_age'],100)

    def test_numeric_truth_values_are_not_observations(self):
        self.run.frames[300]['p2']['control'].update(target_speed=True,cte='bad')
        row = self.page(300,300)[300]
        self.assertFalse({'target','lateral','speed_error'} & row['values'].keys())
        self.assertEqual(row['values']['brake'],.75)
