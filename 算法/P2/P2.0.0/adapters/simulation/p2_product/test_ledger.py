"""Pure aggregation tests. No physical run or replay is claimed by a fixture."""
from copy import deepcopy
import unittest

from .ledger import binding,check_slot,dimensions,empty,summarize
from .cases.compiler import _rows
from .catalog import digest
from .metrics import _rules,RULES_SHA
from .scenarios import vehicle


class TestLedger(unittest.TestCase):
    def test_immutable_boundaries(self):
        master=_rows()
        self.assertEqual([sum(r['layer']==k for r in master) for k in ('核心','能力缺口','扩展')],
                         [411,252,3363])
        self.assertEqual(sum(r['priority'] for r in master),12)
        row=master[3822]
        case=dict(row,case_id=row['id'],category=row['condition']['category'],
                  sensor_seed=row['condition']['sensor_seed'])
        self.assertEqual(check_slot(case,master,None),(None,3823))
        for change in (dict(layer='新增'),dict(rep=2),dict(supplement='extra'),dict(seed=-1),
                       dict(condition={}),dict(slot=True),dict(sensor_seed=-1)):
            with self.assertRaises(ValueError):check_slot(dict(case,**change),master,None)
        extra=dict(case,supplement='extra',layer='新增')
        self.assertEqual(check_slot(extra,master,'extra'),('extra',3823))
        with self.assertRaises(ValueError):check_slot(extra,master,'different')

    def test_denominator(self):
        master=_rows()
        rows=[empty(r) for r in master[:3]]
        def passed(row):
            return dict(row,complete=True,passed=True,verdict='符合',safety=dict(observed=False,known=True))
        rows[:2]=map(passed,rows[:2])
        self.assertEqual(summarize(rows)['all_three'],0)
        self.assertEqual(summarize(rows)['safety_unknown'],1)
        rows[2]=passed(rows[2])
        self.assertEqual(summarize(rows)['all_three'],1)
        self.assertEqual(summarize(rows[:2]+[rows[1]])['all_three'],0)
        rows[2].update(layer='新增',supplement='extra')
        self.assertEqual(summarize(rows)['all_three'],0)

    def test_inputs(self):
        f=dict(versions=dict(sources={},planning=dict(version='P2.0.0',frozen=True,
                        source_sha256=digest({})),control=dict(version='C1.0.0',frozen=True)),
               acceptance=True,vehicle=vehicle(),step_ms=50,cases=[],
               gates=dict(scope='Q28-R1',rules=RULES_SHA,zero_safety_violations=True,
                          exact_replay_required=True))
        identifier=binding(f)
        self.assertEqual(identifier,binding(dict(f,cases=[1],supplement='separate')))
        for item in (dict(acceptance=False),dict(interactive=True),dict(step_ms=100),
                     dict(gates=dict(f['gates'],rules='revised'))):
            with self.assertRaises(ValueError):binding(dict(f,**item))
        for item in (dict(inputs={'a':'b'}),dict(budgets_ms={'sdk':90}),
                     dict(versions=dict(f['versions'],build_record='different'))):
            self.assertNotEqual(identifier,binding(dict(f,**item)))

    def test_dimensions(self):
        checks={k:dict(v,verdict='不适用') for k,v in _rules()['metrics'].items()}
        r=dict(metrics=dict(metrics=checks,rules_sha256=RULES_SHA,
               failed_metrics=[],missing_metrics=[]),safety=dict(failed_metrics=[],missing_metrics=[]))
        self.assertEqual(len(dimensions(r)),6)
        for changes in (dict(verdict='失败'),dict(limit=777),dict(verdict='缺证')):
            broken=deepcopy(r)
            broken['metrics']['metrics']['collision'].update(changes)
            with self.assertRaises(ValueError):dimensions(broken)
