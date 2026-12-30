"""Control guard counterexamples. Does not start S or create a ROS context."""
from types import SimpleNamespace
import subprocess
import unittest
from unittest.mock import Mock
from P2.adapters.simulation.runtime import Planner, expected_fault, event_records, check_reply


class Guard(unittest.TestCase):
    def make(self):
        p=Planner.__new__(Planner)
        p.context={'task':'isolated'}
        p.case={'commands':[dict(at_ms=5000,source='operator',command='resume',cause='user')],
                'fault':None}
        p.latch=''
        p.fault=None
        p.last_grant=3
        p.proc=Mock(pid=32)
        p.proc.poll.return_value=None
        p.exchange=Mock()
        return p

    @staticmethod
    def step(p,t):
        return p.step(t,SimpleNamespace(x=0.,y=0.,yaw=0.,speed=.25),{},None)

    def test_unexpected_failures_are_not_injections(self):
        for error,kind in ((TimeoutError('planner_wait'),'planner_timeout'),
                           (BrokenPipeError('planner_eof'),'planner_exit'),
                           (ValueError('bad_schema'),'planner_invalid')):
            with self.subTest(kind):
                p=self.make()
                p.exchange.side_effect=error
                packet,d=self.step(p,4950)
                self.assertEqual(d['origin'],'independent_guard')
                self.assertEqual(p.fault['observed'],kind)
                self.assertNotIn('at_ms',p.fault)
                self.assertEqual(list(event_records(4950,packet,d,p.fault)),[('fault',p.fault)])
                self.assertFalse(expected_fault(p.case,p.fault,kind))
                packet,d=self.step(p,5000)
                self.assertFalse(d['permission']['move'])
                self.assertEqual(d['permission']['grant'],4)
                self.assertEqual(p.exchange.call_count,1)
                [(action,info)]=list(event_records(5000,packet,d,p.fault))
                self.assertEqual(action,'navigation_unprocessed')
                self.assertNotIn('ack',info)
                self.assertEqual(info['event']['command'],'resume')

    def test_control_denial_never_restores_grant(self):
        p=self.make()
        p.revoke('missing_control_receipt')
        p.revoke('different_failure')
        p.case['fault']={'at_ms':5000,'kind':'planner_timeout'}
        packet,d=self.step(p,5000)
        self.assertEqual(d['permission']['grant'],4)
        self.assertFalse(d['permission']['move'])
        self.assertEqual(d['permission']['reason'],'missing_control_receipt')
        self.assertIsNone(p.fault)
        p.exchange.assert_not_called()
        p.proc.send_signal.assert_not_called()
        self.assertEqual(check_reply({},p.context,5000,4),'missing_control_receipt')

    def test_bad_event_ack_is_not_accepted(self):
        p=self.make()
        p.exchange.return_value={'permission':{'context':p.context,'grant':3},'event_results':[]}
        _,d=self.step(p,5000)
        self.assertEqual(d['permission']['reason'],'planner_invalid')
        self.assertFalse(d['permission']['move'])

    def test_hung_shutdown_is_not_a_confirmed_exit(self):
        p=self.make()
        p.case['fault']={'at_ms':5000,'kind':'planner_exit'}
        p.proc.wait.side_effect=subprocess.TimeoutExpired('worker',.2)
        packet,d=self.step(p,5000)
        self.assertEqual(d['permission']['reason'],'planner_timeout')
        self.assertFalse(d['permission']['move'])
        self.assertNotIn('exit_code',p.fault)
        self.assertLessEqual(p.proc.wait.call_args.kwargs['timeout'],.2)
        self.assertFalse(expected_fault(p.case,p.fault,'planner_timeout'))
        self.assertEqual(p.fault['detail'],'planner_exit_wait')
        self.assertEqual([n for n,_ in event_records(5000,packet,d,p.fault)],
                         ['navigation_unprocessed','fault'])
        p.exchange.assert_not_called()

    def test_named_branch_requires_exact_observation(self):
        key='planner_timeout'
        spec=dict(at_ms=5000,kind=key)
        case={'fault':spec}
        f=dict(spec,observed_ms=5000,observed=key,pid=1)
        self.assertTrue(expected_fault(case,f,key))
        for bad in (dict(f,observed='planner_exit'),dict(f,observed_ms=5050),dict(f,kind='planner_exit'),{}):
            self.assertFalse(expected_fault(case,bad,key))
        stale=dict(kind='stale_perception',at_ms=5000)
        self.assertTrue(expected_fault({'fault':stale},stale,'perception_invalid_or_expired'))
        self.assertFalse(expected_fault({'fault':stale},stale,'planner_exit'))
