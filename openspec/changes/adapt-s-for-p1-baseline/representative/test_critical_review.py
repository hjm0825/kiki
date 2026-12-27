"""仅合成小样本，不接触录制、仿真服务和正式台账。"""
import unittest
from unittest.mock import patch
from pathlib import Path

import critical_review as c


class CriticalReviewTest(unittest.TestCase):
    def setUp(self):
        self.plan = dict(first=256, condition={'name':'S01-10','trigger':'开始绕行后移除'})
        self.plan['cid'] = c.digest(self.plan['condition'])
        self.runs = [dict(slot=n, kind='original' if n<4000 else 'retest',
                          executed=True, platform='通过', algorithm='未触发', token=str(n),
                          triggered=False) for n in (256,257,258,4108)]
        self.group = dict(self.plan, runs=self.runs, state='追加后仍未核清')
        self.leases = {r['slot']:dict(r) for r in self.runs}

    def test_no_missing_original_group(self):
        with self.assertRaisesRegex(ValueError,'遗漏'):
            c.select({256:self.plan}, self.leases, {'groups':[]})
        with self.assertRaisesRegex(ValueError,'未列全'):
            c.select({256:self.plan}, self.leases, {'groups':[dict(self.group,runs=self.runs[1:])]})
        self.assertEqual(list(c.select({256:self.plan},self.leases,{'groups':[self.group]})),[256])

    def test_cannot_clear_untriggered_recheck(self):
        self.group['state']='追加实录已有触发，保留原判'
        with self.assertRaisesRegex(ValueError,'触发状态'):
            c.select({256:self.plan},self.leases,{'groups':[self.group]})
        self.runs[-1].update(triggered=True,algorithm='失败')
        self.leases[4108].update(algorithm='失败')
        self.assertEqual(c.select({256:self.plan},self.leases,{'groups':[self.group]}),{})
        self.leases[4108]['token']='stale'
        with self.assertRaisesRegex(ValueError,'错配'):
            c.select({256:self.plan},self.leases,{'groups':[self.group]})

    def test_mixed_group_still_needs_review(self):
        self.group['state']='仍待追查'
        self.runs[0].update(algorithm='失败',triggered=True)
        self.leases[256].update(algorithm='失败')
        self.assertIn(256,c.select({256:self.plan},self.leases,{'groups':[self.group]}))

    def test_do_not_extrapolate_motion(self):
        row=dict(observation=dict(key='front',value=187.,threshold=190.,hit=None))
        self.assertIn('未达',c.facts(1558,[row,dict(observation=None)]))
        row['observation'].update(value=190.,hit=0)
        self.assertIn('反例',c.facts(1558,[row]))
        self.assertIn('缺少',c.facts(1558,[dict(observation=None)]))
        row['observation']=dict(key='longitudinal_gap',value=2.,threshold=2.,trigger=None,shift=None,entered=False)
        self.assertIn('反例',c.facts(2740,[row]))

    def test_reply_does_not_prove_decision(self):
        row=dict(observation=dict(key='permit',occupied=True,verified=False,echoed=[1],
                                  decision={'valid':False,'object':''}))
        self.assertIn('缺同一行人',c.facts(3238,[row]))
        row['observation'].update(verified=True)
        self.assertIn('须逐次核对',c.facts(3238,[row]))

    def test_interrupted_motion_is_separate(self):
        rows=[]
        for r in self.runs:
            s=c.safety(r['slot'],None,dict(unresolved=[],violations={}))
            rows.append(dict(r,safety=s,observation=None))
        rows[1]['safety']['unresolved']=[{'ms':50}]
        result=c.review_group(256,self.plan,rows,self.group['state'])
        self.assertEqual(result['conflicts'],[257])
        self.assertEqual(result['missing'],[256,257,258,4108])
        self.assertEqual(result['stopped'],[256,257,258,4108])

    def test_result_binding(self):
        record=dict(slot=256,token='a',kind='original',source='x',result_digest='r',archive_digest='d')
        lease=dict(slot=256,token='a',kind='original',source='x',result='r',archive='d')
        with patch.object(c,'read',return_value={'result_sha256':'changed','archive_sha256':'d'}):
            with self.assertRaisesRegex(ValueError,'摘要'):
                c.receipt(Path('.'),record,lease,'b','c')

    def test_wrong_restart_distinct_from_recovery(self):
        verdict=dict.fromkeys(c.LABELS,'通过')
        verdict['recovery']='证据不足'
        result=dict(verdicts=verdict,not_applicable={},actual_failures={},review={'unresolved_sweep':[]})
        rows=[dict(r,safety=c.safety(r['slot'],result,None),observation=None) for r in self.runs]
        view=c.review_group(256,self.plan,rows,self.group['state'])
        self.assertEqual(view['unresolved'],{'恢复成功率证据不足':4})
        self.assertEqual(view['conflicts'],[])
        rows[0]['safety']['metrics']['wrong_restart']='失败'
        rows[1]['safety']['metrics']['unauthorized']='证据不足'
        view=c.review_group(256,self.plan,rows,self.group['state'])
        self.assertEqual(view['conflicts'],[256,257])
        self.assertEqual(view['unresolved']['错误恢复失败'],1)

    def test_missing_diagnostics_do_not_count_as_finished(self):
        rows = [dict(r,safety=c.safety(r['slot'],None,dict(unresolved=[],violations={})),observation=None)
                for r in self.runs]
        rows[0]['algorithm']='证据不足'
        with self.assertRaisesRegex(ValueError,'诊断'):
            c.review_group(256,self.plan,rows,self.group['state'])

    def test_final_collection(self):
        root=Path('representative')
        source='s-q11-abcdefgh'
        records=[dict(slot=r['slot'],kind=r['kind']) for r in self.runs]
        report=dict(source=source,ledger='ledger',signed_off=False,batch='batch',
                    snapshot='snapshot-R1-test',groups=[self.group])
        docs={f'checkpoint-R1-{source}.json':dict(source=source,batch='batch',records=records,
                                                 sha256={'S/runs/tad-sim/batches.sqlite':'ledger'}),
              f'lease-{source}.json':dict(source=source,records=c.digest(records),runs=self.runs),
              'selection.json':dict(batch='batch',groups=[self.plan]),
              'investigation-review.json':report,
              'narrow-review.json':dict(source=source,ledger='ledger',snapshot=report['snapshot'],runs=[]),
              's01-s02-rechecks.json':dict(groups=[])}
        audit=dict(unresolved=[],violations={})
        with patch.object(c,'read',side_effect=lambda p:docs[p.name]), \
             patch.object(c,'receipt',return_value=(None,audit)), \
             patch.object(c,'observations',return_value=None):
            result=c.collect(root,source)
            self.assertFalse(result['signed_off'])
            self.assertIn('重大安全缺证未解释前不能签认',c.render(result))
            docs['narrow-review.json']['ledger']='other'
            with self.assertRaisesRegex(ValueError,'同一关闭点'):
                c.collect(root,source)


if __name__ == '__main__':
    unittest.main()
