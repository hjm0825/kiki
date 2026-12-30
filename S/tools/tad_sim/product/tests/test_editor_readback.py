"""Readback counterexamples for a saved profile. No private library, ROS or simulator."""
from copy import deepcopy
from unittest import TestCase

from product.engineering_release import digest
from product.live import bootstrap
from product.module_evidence import _bind, _tracker_readback


class EditorReadback(TestCase):
    def setUp(self):
        bootstrap()
        self.ident = '7'*32
        self.params = dict(lookahead_base=.6, lookahead_time=.8, lookahead_max=2.5, speed_kp=.55,
                           speed_ki=.25, throttle_limit=.15, steer_rate=1.)
        self.controller = dict(engineering_edit=dict(parameters_sha256=digest(self.params)),
                               effective_parameters=self.params)
        self.members = dict(planning=dict(pid=31), control=dict(pid=32, identity=self.controller))
        self.service = dict(path='/example', domain=156, wire_version=3)

    def frame(self, i):
        ctx = dict(task=self.ident, ego='Ego_001')
        header = dict(instance=self.ident,source='c1',context=ctx,stamp_ms=i*50,sequence=i+1)
        diag = dict(origin='c1_simulation_adapter', controller=deepcopy(self.controller), controller_pid=32,
                    tracker_executed=i==1, tracker_parameters=self.params.copy(), ros_domain=156,
                    service=self.service['path'], wire_version=3, measurement_stamp_ms=i*50,
                    request_seq=i+1, measurement_sequence=i+1)
        control = dict(receipt=dict(accepted=True,header=header), diagnostics=diag)
        return dict(sim_ms=i*50, p2=dict(origin='S/TAD Sim SDK + T100 simulation',context=ctx,
                                       planner_pid=33,control=control))

    def readback(self, rows):
        return _tracker_readback(iter(rows),4,self.ident,self.members,self.service,33)

    def test_edited_input_requires_reset_evidence_before_binding_members(self):
        manifest = dict(run_id=self.ident,condition=dict(module_profile={}))
        with self.assertRaisesRegex(ValueError,'Reset'):
            _bind(manifest,{},dict(request_id=self.ident),{},{})

    def test_tracking_and_idle_ticks_are_both_checked(self):
        rows = [self.frame(i) for i in range(4)]
        self.assertEqual(self.readback(rows),dict(frames=4, tracker_frames=1, accepted_frames=4, first_rejected=None,
                         planner_pid=33, controller_pid=32, parameters_sha256=digest(self.params)))
        rows[2]['p2']['control']['receipt']['accepted'] = False
        control = rows[2]['p2']['control']
        control['reason'] = 'c1_lease_expired_or_withheld'
        control['diagnostics']['lease_gap_s'] = 2.2
        observed = self.readback(rows)
        self.assertEqual(observed['accepted_frames'],3)
        self.assertEqual(observed['first_rejected'],dict(ms=100,reason=control['reason'],lease_gap_s=2.2))
        for bad in (False,0,-.1,float('nan'),float('inf')):
            control['diagnostics']['lease_gap_s'] = bad
            with self.assertRaises(ValueError):
                self.readback(rows)
        control['diagnostics']['lease_gap_s'] = 2.2
        with self.assertRaises(ValueError):
            self.readback(rows[:3])

    def test_interior_changes_cannot_hide_between_sampled_ticks(self):
        for change in (lambda p,z:z.pop('tracker_parameters'),
                       lambda p,z:z['tracker_parameters'].update(lookahead_base=.5),
                       lambda p,z:z['tracker_parameters'].update(steer_rate=1),
                       lambda p,z:z.update(controller_pid=34),
                       lambda p,z:z.update(request_seq=2),
                       lambda p,z:p.update(planner_pid=34),
                       lambda p,z:p['context'].update(task='4'*32)):
            rows = [self.frame(i) for i in range(4)]
            p = rows[2]['p2']
            change(p,p['control']['diagnostics'])
            with self.assertRaises(ValueError):
                self.readback(rows)
