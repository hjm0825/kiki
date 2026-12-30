"""Only the proven terminal stop diagnostic may coexist with the M04 input."""
from copy import deepcopy
import unittest

from P2.tests.m04_supplement import split_events


def fixture():
    received=dict(accepted=True,stopped=True,grant=2)
    reason='goal_stopped'
    status=dict(mode='hard',reason='stop_unauthorized',required_m=None,remaining_steps=0,
                available_m=None,brake=1.0)
    events=[dict(action='scene',object_id=1,sim_ms=0,params=dict(at_ms=0,command=dict(id=1))),
            dict(action='stop_mode',object_id=0,sim_ms=76600,
                 params=dict(**status,grant=2,reason_code=reason))]
    previous=dict(sim_ms=76550,speed=0.,p2=dict(control=dict(
        receipt=dict(accepted=True,stopped=True,at_goal=True,grant=1),brake=1.,reason='goal_hold')))
    last=dict(sim_ms=76600,speed=0.,arrived=True,failed='',collision=False,
              control=dict(accepted=True,source_ms=76550,throttle=0.,brake=1.),
              p2=dict(control=dict(receipt=received,throttle=0.,brake=1.,diagnostics=dict(stop=status)),
                      decision=dict(settled=True,permission=dict(phase='arrived',reason=reason,move=False,grant=2))))
    return events,previous,last,dict(status='arrived',reason=reason,collision=False,arrived=True,measured_stop=True)


class TerminalEvidence(unittest.TestCase):
    def test_untouched(self):
        args=fixture()
        copy=deepcopy(args)
        self.assertEqual(list(split_events(*args)),args[0])
        self.assertEqual(copy,args)

    def test_extra_actions_and_changed_diagnostic(self):
        for replace in (dict(action='scene'),dict(sim_ms=76550),dict(object_id=1),
                        dict(action='cancel'),dict(params=dict(command='add'))):
            args=fixture()
            args[0][1].update(replace)
            with self.assertRaises(ValueError):
                split_events(*args)
        args=fixture()
        args[0].append(deepcopy(args[0][1]))
        with self.assertRaises(ValueError):
            split_events(*args)

    def test_missing_arrival_or_moving_or_mismatched_control(self):
        for target in ('prior','speed','commit','outcome','proof','grant'):
            args=fixture()
            _,previous,last,outcome=args
            if target=='prior':previous['p2']['control']['receipt']['at_goal']=False
            if target=='speed':previous['speed']=0.0001
            if target=='commit':last['p2']['decision']['settled']=False
            if target=='outcome':outcome['measured_stop']=False
            if target=='proof':last['control']['brake']=0
            if target=='grant':last['p2']['control']['receipt']['grant']=3
            with self.assertRaises(ValueError):
                split_events(*args)
