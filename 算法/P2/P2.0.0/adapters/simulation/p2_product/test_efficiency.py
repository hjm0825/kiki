"""The signed numeric rules and their applicability are separate obligations."""
from copy import deepcopy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from .cases import compile_case
from .efficiency import apply,approved,scope
from .metrics import _rules,RULES_FILE


class Budget(unittest.TestCase):
    def setUp(self):
        self.rules=_rules()

    def example(self,slot):
        case=compile_case(slot)
        items={}
        for key,val in dict(duration=170.,mean_speed=.47,wait=11.6,detour=10.1,jerk=10.1).items():
            r=self.rules['metrics'][key]
            failed=val>r['limit'] if r['direction']=='lower' else val<r['limit']
            items[key]=dict(**r,value=val,verdict='失败' if failed else '通过')
        return SimpleNamespace(condition=case,o=dict(arrival=True,events={}),metrics=items,supplement={})

    def test_hard_limits_and_comparison_tolerance(self):
        t=self.example(1)
        original=deepcopy(t.metrics)
        apply(t)
        self.assertEqual(t.metrics,original)
        self.assertEqual([t.metrics[k]['verdict'] for k in ('wait','mean_speed','detour','jerk')],['失败']*4)
        self.assertEqual(t.metrics['duration']['verdict'],'通过')

    def test_authorized_budget_does_not_change_raw_measurement(self):
        for n in (3181,3382,3703):
            t=self.example(n)
            t.o['events']={'阻塞计时':52650,'实际清障':62650}
            original=deepcopy(t.metrics)
            apply(t)
            rec=t.supplement['point_to_point_budget']
            self.assertEqual(t.metrics['jerk'],original['jerk'])
            for k in ('duration','mean_speed','wait','detour'):
                self.assertEqual(t.metrics[k]['verdict'],'不适用')
                self.assertEqual(t.metrics[k]['value'],original[k]['value'])
                self.assertEqual(rec['raw'][k],original[k])
            if n==3703:
                self.assertEqual((rec['required_wait_ms'],rec['actual_business_wait_ms']),(10000,10000))
                self.assertEqual(rec['raw']['wait']['limit'],10.)

    def test_uncertain_wait_or_incomplete_evidence_cannot_pass(self):
        t=self.example(1)
        t.metrics['wait'].update(value=1.,verdict='通过')
        apply(t)
        self.assertEqual(t.metrics['wait']['verdict'],'缺证')
        t=self.example(3703)
        t.metrics['duration'].update(value=None,verdict='缺证')
        apply(t)
        self.assertEqual(t.metrics['duration']['verdict'],'缺证')
        t=self.example(1)
        t.condition['layout']['station'][0]+=2.
        with self.assertRaises(ValueError):
            scope(t.condition,t.o)

    def test_change_to_scope_approval_refused(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            from .efficiency import sources
            target=Path(d)/'formal/rules.json'
            for old,new in zip(sources(RULES_FILE),sources(target)):
                new.parent.mkdir(exist_ok=True)
                shutil.copyfile(old,new)
            approved(target,self.rules)
            for orig,p in zip(sources(RULES_FILE),sources(target)):
                p.write_bytes(orig.read_bytes()+b' ')
                with self.assertRaises(ValueError):
                    approved(target,self.rules)
                shutil.copyfile(orig,p)
