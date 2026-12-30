"""Read-only verifier regressions. Use the same S/venv and PYTHONPATH as test_receipt_audit."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from history import read_run
from P2.tests.assessment import functional, receipt_audit


class FaultEvidence(unittest.TestCase):
    """Exercise only the fault gate with mutually consistent event and frame copies."""

    def check_case(self, key, change=None, *, budget=32, tail=None, duplicate=False, early=False):
        cause = functional.FAULTS[key]
        fault = dict(at_ms=5000, kind=cause, pid=9, observed_ms=5000, observed=cause)
        if key == 'M11':
            fault.update(detail='planner_wait', elapsed_us=budget * 1000 + 100)
        else:
            fault.update(detail='module_exit', exit_code=0, elapsed_us=1200.)
        fault.update(change or {})
        event = dict(action='fault', sim_ms=5000, params=deepcopy(fault))
        run = SimpleNamespace(path=Path('/batch/runs/id'), events=[event] * (2 if duplicate else 1),
                              outcome=dict(status='fault', measured_stop=True))
        before = dict(sim_ms=4950, speed=1., p2=dict(fault=fault if early else None,
                      decision=dict(permission=dict(move=True, grant=1))))
        first = dict(sim_ms=5000, p2=dict(planner_pid=9, fault=fault, control=dict(throttle=0.),
                     decision=dict(origin='independent_guard',
                                   permission=dict(phase='fault', move=False, grant=2))))
        following = deepcopy(first)
        following['sim_ms'] = 5050
        following['p2']['fault'].update(tail or {})
        frames = [before, first, following]
        verdict = functional.Verdict()
        verdict.first('confirmed_stop', 6700)
        with patch.object(functional, 'read', return_value=dict(budgets_ms=dict(planner_wait=budget))):
            functional._fault(verdict, key, run, frames, {f['sim_ms']: f for f in frames})
        return verdict.summary()

    def test_fault_reason_and_timing(self):
        for key in ('M11', 'M12'):
            self.assertTrue(self.check_case(key)['ok'])
            self.assertTrue(self.check_case(key, budget=200)['ok'])
        for key, change in [('M11', dict(detail='module_exit')), ('M11', dict(exit_code=0)),
                            ('M11', dict(elapsed_us=31999)), ('M11', dict(elapsed_us=500001)),
                            ('M12', dict(detail='planner_wait')), ('M12', dict(exit_code=False)),
                            ('M12', dict(elapsed_us=32001)), ('M12', dict(elapsed_us=750000)),
                            ('M12', dict(elapsed_us=None)), ('M12', dict(elapsed_us=True)),
                            ('M12', dict(elapsed_us=0)), ('M12', dict(elapsed_us=float('inf')))]:
            with self.subTest(key=key, change=change):
                self.assertFalse(self.check_case(key, change)['ok'])
        self.assertTrue(self.check_case('M12', dict(elapsed_us=32000))['ok'])
        self.assertTrue(self.check_case('M12', dict(elapsed_us=32001), budget=200)['ok'])

    def test_fault_sequence(self):
        for options in (dict(duplicate=True), dict(early=True), dict(tail=dict(elapsed_us=1300.)),
                        dict(tail=dict(exit_code=False)), dict(tail=dict(detail='planner_wait'))):
            with self.subTest(options=options):
                self.assertFalse(self.check_case('M12', **options)['ok'])


class Functional(unittest.TestCase):
    def load(self, case, candidate='A'):
        suffix = {'A': 'dri1k6cf', 'B': 'yx8yru93'}[candidate]
        root = Path(__file__).resolve().parents[3] / 'S/runs' / ('p2-probe-' + suffix)
        dispatch = root / 'dispatch.jsonl'
        if not dispatch.is_file():
            self.skipTest('未保留对应工程实录')
        rows = [json.loads(line) for line in dispatch.read_text().splitlines()]
        token, = [r['run_id'] for r in rows if r['case_id'] == case]
        self.run_data = read_run(root / 'runs', token)
        self.assertEqual(self.run_data.status, 'complete')
        self.frames = list(self.run_data.frames())
        self.transport = receipt_audit.audit(self.run_data, self.frames)
        return functional.evaluate(self.run_data, self.frames, self.transport)

    def counterexample(self, ms, mutate, reason):
        # Keep the original transport verdict, isolating the functional check.
        sample = self.frames.copy()
        row = sample[ms//50] = deepcopy(sample[ms//50])
        mutate(row)
        result = functional.evaluate(self.run_data, sample, self.transport)
        self.assertFalse(result['ok'])
        self.assertTrue(any(reason in x['reason'] for x in result['issues']), result)
        return result

    def test_original_failed_bypass_is_still_a_failure(self):
        result = self.load('M04')
        self.assertTrue(result['triggered'])
        self.assertEqual(result['verdict'], '失败')
        self.assertEqual(self.run_data.outcome['reason'], 'bypass_object_changed')

    def test_bypass_authorization_and_observation(self):
        self.assertTrue(self.load('M04', 'B')['ok'])
        self.counterexample(5000, lambda f: f['p2']['decision']['constraints']['header'].update(
            expires_ms=5000), 'LD 身份')
        self.counterexample(5000, lambda f: f['p2']['decision']['constraints'].update(
            speed_limit=0.), '有效授权')
        self.counterexample(5000, lambda f: f['p2']['decision']['trajectory']['points'][10].update(
            speed=2.8), '有效授权')
        self.counterexample(13000, lambda f: f['p2']['input']['observations']['objects'][0]['pose'].update(
            x=279.), '可见几何')
        self.counterexample(32950, lambda f: f.update(swept_clearance_lower_m=5.), '扫掠下界')
        self.counterexample(32950, lambda f: f.update(arrived=True), '虚报到达')

    def test_blocked_road_hold_and_body_clearance(self):
        self.assertTrue(self.load('M05', 'B')['ok'])
        self.counterexample(16000, lambda f: f['p2']['decision'].update(constraints=None), '缺少 LD')
        self.counterexample(16000, lambda f: f['p2']['decision']['constraints'].update(
            stop=False, speed_limit=1.), '丢失停车约束')
        result = self.counterexample(13000, lambda f: f['objects'][0].update(x=f['x']), '复算净距')
        self.assertTrue(result['violations'])

    def test_crossing_requires_full_clear_interval(self):
        result = self.load('M06')
        self.assertTrue(result['ok'])
        self.assertEqual(result['events']['resume'] - result['events']['clear_begin'], 500)
        self.counterexample(20100, lambda f: f['p2']['decision']['constraints'].update(
            reason='clear'), '连续清空')
        self.counterexample(19800, lambda f: f['p2']['input']['observations'].update(
            objects=[]), '同一目标')
        result = self.counterexample(18000, lambda f: f['objects'][0].update(x=210.), '冻结场景')
        self.assertFalse(result['triggered'])

    def test_pause_must_remain_released(self):
        self.assertTrue(self.load('M09')['ok'])
        self.counterexample(12050, lambda f: f['p2']['decision'].update(
            pauses=['supervisor:upstream']), '停因账本')


if __name__ == '__main__':
    unittest.main()
