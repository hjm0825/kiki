"""只重放两次隔离观测和实际拒绝路径。无 ROS 节点、无发车、无台账写入。"""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from audit_incident import (BATCH,HERE,P,STATE,TOKEN,ReadLedger,digest_file,lp,read)
from campaign import Ledger
from formal_writer import completion
from fresh_graph import compare, Witness


class GraphChecks(unittest.TestCase):
    def setUp(self):
        self.a = read(HERE/'baseline-20261227T125037+0800.json')
        self.b = read(HERE/'fresh-20261227T125206+0800.json')
        self.old = self.b['before']
        self.main = self.b['at_limit']['ids']
        self.fresh = self.b['at_limit']['fresh']
        self.key = lp.INPUT

    def test_observation_provenance(self):
        incident = read(HERE/'audit.json')['committed_prefix']['restart'][0]
        for obs in (self.a,self.b):
            self.assertEqual((obs['original'],obs['checks'],obs['rmw']),(TOKEN,137,'rmw_fastrtps_cpp'))
            self.assertEqual((obs['binary'],obs['params']),(incident['binary'],incident['parameters']))
            self.assertEqual(obs['before'],obs['before_spawn'])
            self.assertTrue(obs['pidfd_exit'])
            self.assertNotEqual(obs['old_pid'],obs['new_pid'])
            self.assertEqual((obs['old_return'],obs['new_return']),(-15,0))
            self.assertTrue(1000<=obs['gap_ms']<1050)
            self.assertFalse(obs['formal'] or obs['signed_off'])
        self.assertNotEqual(self.a['domain'],self.b['domain'])

    def test_gate_in_old_observer(self):
        for obs in (self.a,self.b):
            limit = obs['at_limit']
            self.assertTrue(15000<=limit['ms']<15100)
            self.assertEqual([1,1,1],limit['old_counts'])
            self.assertFalse(lp.generation(limit['ids'],obs['before']))
            self.assertTrue(all(set(limit['ids'][k])==set(obs['before'][k]+obs['after'][k])
                                for k in obs['before']))
            first = next(r for r in obs['transitions'] if lp.generation(r['ids'],obs['before']))
            self.assertEqual(first['ids'],obs['after'])
            self.assertGreater(first['ms'],limit['ms'])
        self.assertFalse(self.a['at_limit']['requested'] or self.a['at_limit']['readback'])
        self.assertGreater(self.a['readback_ms'],15000)
        self.assertFalse(self.a['within_15000_ms'])

    def test_two_views_and_eventual_convergence(self):
        self.assertTrue(self.b['at_limit']['requested'] and self.b['at_limit']['readback'])
        self.assertEqual(self.fresh,self.b['after'])
        self.assertTrue(self.b['within_15000_ms'] and self.b['readback_ms']<15000)
        for item in self.b['transitions']:
            self.assertEqual(item['joint'],compare(self.old,item['ids'],item['fresh']))
        self.assertTrue(compare(self.old,self.main,self.fresh))
        self.assertTrue(compare(self.old,self.fresh,self.fresh))

    def test_unknown_extra_on_primary(self):
        for key in self.main:
            extra = deepcopy(self.main)
            extra[key].append('fe'*24)
            self.assertFalse(compare(self.old,extra,self.fresh))

    def test_duplicate_on_primary(self):
        self.main[self.key] *= 2
        self.assertFalse(compare(self.old,self.main,self.fresh))

    def test_new_not_in_primary(self):
        self.main[self.key] = self.old[self.key]
        self.assertFalse(compare(self.old,self.main,self.fresh))

    def test_two_candidates_in_fresh_view(self):
        self.fresh[self.key] += self.old[self.key]
        self.assertFalse(compare(self.old,self.main,self.fresh))

    def test_old_identity_reused(self):
        self.fresh[self.key] = self.old[self.key]
        self.assertFalse(compare(self.old,self.main,self.fresh))

    def test_missing_topic(self):
        for view in (self.old,self.main,self.fresh):
            missing = view.pop(self.key)
            self.assertFalse(compare(self.old,self.main,self.fresh))
            view[self.key] = missing

    def test_missing_or_repeated_endpoint(self):
        for broken in ([],['0'*48],self.fresh[lp.OUTPUT[0]]):
            self.fresh[self.key] = broken
            self.assertFalse(compare(self.old,self.main,self.fresh))

    def test_exit_proof_required_before_starting(self):
        with self.assertRaisesRegex(ValueError,'旧 LP 未证实退出'):
            Witness(self.b['domain'],dict(pidfd_exit=False,old_pid=self.b['old_pid']))

    def test_refuse_same_pid_before_observation(self):
        witness = Witness.__new__(Witness)
        witness.receipt = dict(old_pid=self.b['old_pid'],pidfd_exit=True)
        with self.assertRaisesRegex(ValueError,'进程身份重复'):
            witness.check(None,SimpleNamespace(child=SimpleNamespace(pid=self.b['old_pid'])))


class OriginalChecks(unittest.TestCase):
    def test_no_completion_inferred_from_committed_prefix(self):
        manifest=read(P/'manifest.json')
        run=SimpleNamespace(run_id=TOKEN,path=P,manifest=manifest,status=manifest['status'],
                            locked=manifest['recording']=='locked')
        with self.assertRaisesRegex(ValueError,'未取得完整正式录制'):
            completion(run)
        self.assertFalse((P/'formal-finished.json').exists())

    def test_actual_ledger_does_not_skip_unresolved_halt(self):
        before=digest_file(STATE/'batches.sqlite')
        with ReadLedger(STATE).transaction() as db:
            with self.assertRaisesRegex(ValueError,'正式录制中断或证据缺失.*须先复核修复结果'):
                Ledger._repair_target(db,BATCH)
        self.assertEqual(before,digest_file(STATE/'batches.sqlite'))

    def test_isolated_observations_cannot_replace_missing_receipt(self):
        diagnostic=read(HERE/'lp-prefix.json')
        self.assertEqual(diagnostic['audit_sha256'],digest_file(HERE/'audit.json'))
        self.assertFalse(diagnostic['allow_continue'])
        self.assertEqual(diagnostic['phase'],'starting')
        self.assertIn('未完整重启并读回',diagnostic['completion_refusal'])
        self.assertFalse(any(k.startswith('lp.online') for k in diagnostic['marks']))
        self.assertEqual(diagnostic['from_spawn_wire'][lp.OUTPUT[0]],0)
        self.assertEqual(diagnostic['from_spawn_wire'][lp.OUTPUT[1]],0)


if __name__=='__main__':
    unittest.main(verbosity=2)
