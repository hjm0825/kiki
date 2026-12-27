"""只读回放 4276 的冻结识别器，用内存对照区分输入端未知与真实异名输出。"""
from copy import deepcopy
import unittest
from rejection_review import TRACE,TRACE_SHA,original_identity,endpoint_check,FAIL,lp,digest_file,read


class Rejection(unittest.TestCase):
    def setUp(self):
        self.module=original_identity()
        self.trace=read(TRACE)
        self.before=self.trace['process']['sent']['before']
        self.raw=self.trace['observations']['raw']

    def tearDown(self):
        self.assertEqual(digest_file(TRACE),TRACE_SHA)
        self.assertEqual(self.trace,read(TRACE))

    def test_actual_raw_pair_and_order(self):
        result=endpoint_check(self.trace)
        self.assertEqual(result['original_refusal'],FAIL)
        self.assertEqual(len(result['observed_unknown_subscriptions']),2)
        self.assertFalse(result['request'] or result['confirmed'] or result['recovery_authorized'])

    def test_actual_one_unknown_with_named_peer(self):
        for record in self.raw['fresh'][lp.INPUT]:
            if tuple(record[:2])!=self.module.UNKNOWN:continue
            with self.subTest(gid=record[2]):
                raw=deepcopy(self.raw)
                raw['fresh'][lp.INPUT]=[record]
                with self.assertRaisesRegex(ValueError,'同一标识被其他节点使用'):
                    self.module.Identity(self.before).observe(raw)

    def test_ordinary_named_subscribers_are_not_candidates(self):
        raw=deepcopy(self.raw)
        raw['fresh'][lp.INPUT]=[r for r in raw['primary'][lp.INPUT] if r[1]!=lp.LP]
        state=self.module.Identity(self.before)
        result=state.observe(raw)
        self.assertFalse(result['pending'] or result['joint'] or state.published or state.requested)

    def test_foreign_output_is_an_independent_rejection(self):
        for topic in lp.OUTPUT:
            for side in ('primary','fresh'):
                with self.subTest(topic=topic,side=side):
                    raw=deepcopy(self.raw)
                    raw['fresh'][lp.INPUT]=[]
                    raw[side][topic].append(['/','foreign_planner','ab'*24,self.module.TYPES[topic]])
                    with self.assertRaisesRegex(ValueError,'规划输出出现其他发布者'):
                        self.module.Identity(self.before).observe(raw)

    def test_old_endpoint_cannot_authenticate_as_new(self):
        for topic in self.before:
            with self.subTest(topic=topic):
                raw=deepcopy(self.raw)
                raw['fresh'][lp.INPUT]=[]
                raw['fresh'][topic]=[r for r in raw['primary'][topic] if r[1]==lp.LP]
                with self.assertRaisesRegex(ValueError,'旧端点'):
                    self.module.Identity(self.before).observe(raw)

    def test_candidate_does_not_become_proof_without_identity(self):
        for topic in self.before:
            with self.subTest(topic=topic):
                raw=deepcopy(self.raw)
                raw['fresh'][lp.INPUT]=[]
                raw['fresh'][topic]=[[*self.module.UNKNOWN,'ab'*24,self.module.TYPES[topic]]]
                state=self.module.Identity(self.before)
                for _ in range(300):
                    result=state.observe(raw)
                    self.assertTrue(result['pending'])
                    self.assertFalse(result['joint'] or state.requested)
                raw['fresh'][topic]=[]
                with self.assertRaisesRegex(ValueError,'消失'):
                    state.observe(raw)

    def test_refuse_identity_swap_partial_and_duplicate(self):
        for mutation in ('zero','partial','kind','duplicate','swap'):
            with self.subTest(mutation=mutation):
                raw=deepcopy(self.raw)
                raw['fresh'][lp.INPUT]=[]
                topic=lp.OUTPUT[0]
                row=[*self.module.UNKNOWN,'ab'*24,self.module.TYPES[topic]]
                raw['fresh'][topic]=[row]
                state=self.module.Identity(self.before)
                if mutation=='zero':row[2]='0'*48
                if mutation=='partial':row[0]='/'
                if mutation=='kind':row[3]=self.module.TYPES[lp.INPUT]
                if mutation=='duplicate':raw['fresh'][topic].append(deepcopy(row))
                if mutation=='swap':
                    self.assertFalse(state.observe(raw)['joint'])
                    row[2]='cd'*24
                with self.assertRaises(ValueError):
                    state.observe(raw)

    def test_trace_tampering(self):
        for key,value in [('requested',True),('accepted',True),('ms',38100),('scope','other')]:
            with self.subTest(key=key):
                changed=deepcopy(self.trace)
                changed[key]=value
                with self.assertRaises(ValueError):
                    endpoint_check(changed)


if __name__=='__main__':
    unittest.main(verbosity=2)
