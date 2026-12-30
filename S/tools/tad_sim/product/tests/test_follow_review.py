"""Boundary checks for the read-only follow pane. No simulator or real run is needed."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from product.follow_review import _applied, _braking, eligible, read_follow
from product.service import Product


def _input():
    case = dict(clause='Q22.3', slot=1891, layer='核心', category='S04', rep=1, supported=True,
                cid='a'*64, case_id='S04-x')
    row = dict(slot=1891, repeat=1, condition_hash=case['cid'], case_id=case['case_id'],
               complete=True, recomputed=True, passed=False, obligations=dict(events=dict(timed_follow={})))
    return case, row


def _continuing():
    # A tiny continuing brake force precedes a stronger one. The current
    # LP target sits on the terminal speed ramp with PI memory carried over.
    v0, b0 = 1., 0.0001
    v1 = v0-.15*b0
    target = .99985
    b1 = -2*((.55+.05*.25)*(target-v1)-b0/2)
    points = []
    for i,(lead,x,ego,accel,brake,speed) in enumerate((
            (1.,0.,1.00002,-.0004,.00012,1.),
            (.995,.05,v0,-.0004,b0,1.),
            (.99,.05+.995*.05,v1,-3*b0,b1,target),
            (.985,.14925,v1-.15*b1,-3*b1,.001,.9996))):
        gap = 1.05+speed/.6
        pos = dict(x=5.,y=2.)
        pts = [dict(pose=pos,speed=speed),dict(pose=dict(x=5.+gap-1.,y=2.),speed=0.)]
        receipt = dict(accepted=True,grant=7,header=dict(sequence=i+1))
        control = dict(receipt=receipt, target_speed=speed,throttle=0.,brake=brake,steer=0.,state='tracking',
                       diagnostics=dict(tracker_executed=True,controller=dict(
                           effective_parameters=dict(speed_kp=.55,speed_ki=.25))))
        delivered = dict(throttle=0.,steer=0.,brake=points[-1]['p2']['control']['brake'] if points else 0.,
                         accepted=True,source_ms=(i-1)*50)
        points.append(dict(sim_ms=i*50,speed=ego,acceleration=accel,clearance=gap,objects=[dict(x=x,speed=lead)],
                           x=5.,y=2.,yaw=0.,control=delivered,p2=dict(control=control,
                           decision=dict(trajectory=dict(points=pts)))))
    return points


class FollowQuery(TestCase):
    def test_closed_diagnosis_is_required_and_query_is_unique(self):
        ident='1'*32
        api=SimpleNamespace(catalog=SimpleNamespace(diagnostics=True),historical=False)
        for query in ({},{'run_id':None},{'run_id':ident},{'run_id':['x']},{'run_id':[]},
                      {'run_id':[ident,ident]}, {'run_id':[ident],'slot':[1891]}):
            with self.subTest(query=query), self.assertRaises(ValueError):
                Product.get(api,'/api/p2/follow-review',query)
        for catalog in (object(),SimpleNamespace(diagnostics=True),SimpleNamespace(diagnostics=1)):
            with self.assertRaises(ValueError):
                read_follow(catalog,ident)

    def test_matching_dashboard_only(self):
        case,row=_input()
        self.assertTrue(eligible(case,row))
        for changes in (dict(recomputed=1),dict(complete=False),dict(scope_issue='broken'),
                        dict(passed=True),dict(case_id=None),dict(slot=1892),dict(repeat=True),
                        dict(condition_hash='b'*64),dict(obligations={}),dict(complete=1)):
            with self.subTest(changes=changes):
                self.assertFalse(eligible(case,dict(row,**changes)))
        for changes in (dict(clause='Q22.7'),dict(supported=False),dict(category='S03'),
                        dict(layer='新增'),dict(slot=1890),dict(rep=0),dict(supplement='other')):
            self.assertFalse(eligible(dict(case,**changes),row))

    def test_continued_braking_is_not_an_original_score(self):
        frames=_continuing()
        original=deepcopy(frames)
        evidence=_braking(frames,1)
        self.assertEqual(evidence['scope'],'observed_brake_increase')
        self.assertEqual(evidence['measured_lag_ms'],100)
        self.assertEqual(evidence['delivery']['source_ms'],100)
        self.assertEqual(evidence['delivery']['received_ms'],150)
        self.assertAlmostEqual(evidence['comparison']['target_delta_mps'],-.00015)
        self.assertAlmostEqual(evidence['comparison']['accel_delta_mps2'],-.00050625)
        self.assertNotIn('passed',evidence)
        self.assertNotIn('response_ms',evidence)
        self.assertEqual(frames,original)

    def test_changed_terminal_law_or_wrong_controller_never_yields_a_comparison(self):
        for edit in (lambda f: f[2].update(yaw=.2),
                     lambda f: f[2].update(clearance=1.2),
                     lambda f: f[2]['objects'][0].update(x=.1),
                     lambda f: f[1]['p2']['control']['receipt'].update(grant=9),
                     lambda f: f[1]['p2']['control']['diagnostics']['controller']['effective_parameters'].update(speed_kp=.57),
                     lambda f: f[2]['p2']['decision']['trajectory']['points'][-1].update(speed=.2)):
            data=_continuing()
            edit(data)
            with self.subTest(line=edit.__code__.co_firstlineno):
                self.assertIsNone(_braking(data,1))

    def test_refusal_delayed_feedback_or_replayed_command_is_not_application(self):
        for edit in (lambda f: f[3]['control'].update(source_ms=50),
                     lambda f: f[3]['control'].update(accepted=1),
                     lambda f: f[3]['control'].update(brake=0),
                     lambda f: f[3].update(speed=.8),
                     lambda f: f[2]['p2']['control']['receipt'].update(accepted=False),
                     lambda f: f[2]['p2']['control']['diagnostics'].update(tracker_executed=False)):
            data=_continuing()
            edit(data)
            with self.subTest(line=edit.__code__.co_firstlineno), self.assertRaises(ValueError):
                _applied(data,2)
