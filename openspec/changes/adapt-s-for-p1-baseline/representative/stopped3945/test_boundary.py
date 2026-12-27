"""只读复现。冻结原始 ROS 观察，调用派车版本的原函数，绝不把隔离域结论套入 3945。"""
from copy import deepcopy
from pathlib import Path
import unittest

import representative_interruption as inc
from discovery import HERE, INCIDENT, PRIOR, PARAMS, BINARY, frozen_endpoints, lp, dual, receipt, digest_file
from formal import digest

A95=HERE/'domain-95-20261227T143302+0800.json'
A96=HERE/'domain-96-20261227T143155+0800.json'
TOPIC=lp.OUTPUT[0]
FAIL='正式采集核验失败 · 规划输出出现其他发布者'


class Discovery(unittest.TestCase):
    def setUp(self):
        self.d=lp.read(A95)
        self.slow=lp.read(A96)
        self.trace=self.d['raw_changes']
        self.index,=self.d['rejected_indices']
        self.bad=self.trace[self.index]
        self.good=self.trace[self.index+1]
        self.a=lp.read(HERE/'audit.json')
        self.partial=self.a['committed_prefix']
        self.sent,self.off,self.spawn=self.partial['restart']
        self.g=self.partial['observer']

    def test_sources(self):
        self.assertEqual(digest_file(A95),'604ef9aee4faac9d459f61dac64f2435dcbf47f18d990b90797ad43107d86b7f')
        self.assertEqual(digest_file(A96),'11708fa9e61158878e0e2394794bab2a50b789b019ecec7b5316808175032904')
        self.assertEqual(digest_file(HERE/'audit.json'),'f17c8527e33197f9717fbdba15d958f4587b3a7751eff35bfe1c4ff4168010dc')
        self.assertEqual(digest_file(INCIDENT/'worker-error.log'),self.a['raw_files']['worker-error.log']['sha256'])
        self.assertEqual(self.sent['scope'],INCIDENT.name)
        self.assertEqual(digest(lp.lp_parameters(INCIDENT)),PARAMS)
        self.assertEqual(digest_file(Path(lp.original(INCIDENT)['entry'])),BINARY)
        self.assertEqual((self.sent['binary'],self.sent['parameters']),(BINARY,PARAMS))

    def test_local_probes_are_distinct_and_never_authorize(self):
        self.assertEqual([self.d['domain'],self.slow['domain']],[95,96])
        for z in (self.d,self.slow):
            self.assertNotEqual(z['domain'],self.sent['domain'])
            self.assertEqual(z['rmw'],'rmw_fastrtps_cpp')
            self.assertEqual(z['original'],INCIDENT.name)
            self.assertEqual((z['binary'],z['params'],z['checks']),(BINARY,PARAMS,137))
            self.assertTrue(z['pidfd_exit'] and z['old_return']==-15 and z['new_return']==0)
            self.assertTrue(z['diagnostic_only'] and not any(z[k] for k in
                ('confirmed_incident_identity','signed_off','allow_continue','formal')))
            # 分别比对当时实际取材的单车版本和 3945 现场版本。工作树随后已升级。
            self.assertEqual(z['implementation_files'],{m.__name__:digest_file(
                PRIOR.parents[3]/'tools/tad_sim'/Path(m.__file__).name) for m in (lp,dual,receipt)})
            self.assertEqual(z['implementation_files'],{m.__name__:digest_file(
                INCIDENT.parents[3]/'tools/tad_sim'/Path(m.__file__).name) for m in (lp,dual,receipt)})
            self.assertLess(z['joint_ms'],z['readback_ms'])
            self.assertLess(z['readback_ms'],15000)

    def test_reproduce_each_transition(self):
        for z in (self.d,self.slow):
            last=-1
            joint=[]
            for t in z['raw_changes']:
                self.assertLess(last,t['ms_from'])
                self.assertLessEqual(t['ms_from'],t['ms_to'])
                last=t['ms_to']
                seen={side:frozen_endpoints(raw) for side,raw in t['raw'].items()}
                self.assertEqual(seen,t['processed'])
                if not any('refusal' in q for q in seen.values()):
                    ready=dual.unambiguous(z['before'],seen['primary']['ids'],seen['fresh']['ids'])
                    self.assertEqual(ready,t['joint'])
                    if ready:joint.append(t['ms_to'])
            self.assertEqual(joint[0],z['joint_ms'])
        self.assertEqual(self.slow['rejected_indices'],[])
        self.assertTrue(self.slow['raw_changes'][1]['processed']['fresh']['ids'][TOPIC])
        self.assertFalse(self.slow['raw_changes'][1]['joint'])

    def test_unknown_and_known_foreign_raise_same_error(self):
        record=deepcopy(self.bad['raw']['primary'])
        self.assertEqual(frozen_endpoints(record),dict(refusal=FAIL))
        self.assertTrue((INCIDENT/'worker-error.log').read_text().rstrip().endswith('ValueError: '+FAIL))
        record[TOPIC][-1][:2]=['/','another_planner']
        self.assertEqual(frozen_endpoints(record),dict(refusal=FAIL))

    def test_unknown_same_gid_type_and_peer_then_resolved(self):
        item,=self.d['rejected_output_identifiers']
        self.assertEqual((item['index'],item['side'],item['topic']),(self.index,'primary',TOPIC))
        unknown=['_NODE_NAMESPACE_UNKNOWN_','_NODE_NAME_UNKNOWN_']
        self.assertEqual([item['namespace'],item['node']],unknown)
        row=[item['gid'],item['topic_type']]
        self.assertEqual(row,[self.d['after'][TOPIC][0],'ld_planning_msgs/msg/TrajectoryInfos'])
        self.assertEqual(self.bad['raw']['fresh'][TOPIC],[['/',lp.LP,*row]])
        updated=deepcopy(self.bad['raw'])
        self.assertEqual(updated['primary'][TOPIC][-1],[*unknown,*row])
        updated['primary'][TOPIC][-1][:2]=['/',lp.LP]
        self.assertEqual(updated,self.good['raw'])
        self.assertEqual(self.good['number'],self.bad['number']+1)
        self.assertFalse(self.good['joint'])
        self.assertTrue(lp.generation(self.d['after'],self.d['before']))

    def test_wrong_namespace_rejected(self):
        raw=deepcopy(self.good['raw']['primary'])
        raw[TOPIC][-1][0]='/other'
        self.assertIn('命名空间不符',frozen_endpoints(raw)['refusal'])

    def test_old_endpoint_in_fresh_rejected(self):
        old=self.d['before']
        with self.assertRaises(ValueError):
            dual.unambiguous(old,old,old)

    def test_duplicate_or_mixed_publisher_rejected(self):
        current=self.d['after']
        for gid in [current[TOPIC][0],'a'*48]:
            changed=deepcopy(current)
            changed[TOPIC].append(gid)
            with self.assertRaises(ValueError):
                dual.unambiguous(self.d['before'],changed,current)

    def test_reused_cross_topic_or_all_zero_rejected(self):
        current=self.d['after']
        for gid in [current[lp.INPUT][0],'0'*48,self.d['before'][lp.INPUT][0]]:
            changed=deepcopy(current)
            changed[TOPIC]=[gid]
            with self.assertRaises(ValueError):
                dual.unambiguous(self.d['before'],changed,changed)

    def test_peer_missing_not_ready(self):
        a=deepcopy(self.d['after'])
        a[TOPIC]=[]
        self.assertFalse(dual.unambiguous(self.d['before'],a,self.d['after']))

    def test_last_recorded_frame_only(self):
        self.assertEqual((self.partial['last_ms'],self.partial['sdk_last_ms']),(36150,36200))
        self.assertFalse(self.partial['failing_endpoint_trace_available'])
        self.assertFalse(self.g['joint'] or self.g['requested'] or any(self.g['fresh'].values()))
        self.assertEqual(self.g['primary'],self.sent['before'])
        dual.verify_sample(self.sent,self.off,self.spawn,self.g,36150)

    def test_incomplete_cannot_request_or_claim_online(self):
        for field in ('joint','requested','confirmed'):
            with self.assertRaises(ValueError):
                dual.verify_sample(self.sent,self.off,self.spawn,dict(self.g,**{field:True}),36150)

    def test_wrong_domain_pid_or_exit_evidence_rejected(self):
        for g,exit_info in [(dict(self.g,domain=95),self.off),(dict(self.g,new_pid=self.g['old_pid']),self.off),
                            (self.g,dict(self.off,pidfd_exit=False))]:
            with self.assertRaises(ValueError):
                dual.verify_sample(self.sent,exit_info,self.spawn,g,36150)

    def test_original_timeout_and_step_unchanged(self):
        for delta in (0,51,15050):
            t=self.spawn['ms']+delta
            with self.assertRaises(ValueError):
                dual.verify_sample(self.sent,self.off,self.spawn,dict(self.g,ms=t),t)

    def test_new_interruption_cannot_use_3943_identity(self):
        with self.assertRaises(ValueError):
            inc.check_result(self.a['ledger']['interrupted'])
        with self.assertRaises(ValueError):
            inc.raw(INCIDENT,HERE.parents[4]/'S')
        self.assertFalse(self.a['allow_continue'] or self.a['budget']['reconciled'])
        self.assertNotEqual(self.a['ledger']['interrupted_result'],inc.RESULT)


if __name__=='__main__':
    unittest.main(verbosity=2)
