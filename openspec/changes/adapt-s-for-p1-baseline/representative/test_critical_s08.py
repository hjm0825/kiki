"""3703、3715 组独立反例。仅使用内存数据，禁止读取实录、报告或正式台账。"""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch
import critical_review as r


class Sample:
    """模拟调查、原判和独立专项三种视图。临时条件只在本进程内绑定。"""
    def __init__(self, first=3703):
        self.first = first
        self.clause = r.BLOCK[first][0]
        c = dict(category='S08',clause=self.clause,name='示例',trigger='模拟条件')
        self.cid = r.digest(c)
        self.plan = dict(first=first,condition=c,cid=self.cid)
        self.group = dict(self.plan,selection=list(range(first,first+3)),chains=[],runs=[],state='三次均未触发，待补测')
        self.report = dict(source='共同关闭点',ledger='同一账',batch='当次批次',groups=[self.group])
        self.block = dict(source='共同关闭点',ledger='同一账',pending=[],runs=[],waiting=[3820,3821,3822])
        self.records, self.leases = {}, {}
        self.files = {'block-review.json':self.block}
        for n in self.group['selection']:
            self.add(n)

    def add(self,n=4300, *, pending=False, gap=False, triggered=False, algorithm='未触发'):
        first = self.first
        original = n in self.group['selection']
        kind = 'original' if original else 'retest'
        rep = n-first+1 if original else 1
        row = dict(slot=n,kind=kind,executed=not pending,parent=None if original else first,rep=rep)
        self.group['runs'].append(row)
        if not original:
            self.group['chains'].append(dict(slots=[first,n]))
            self.group['state'] = ('仍有待执行位置' if pending else '追加实录已有触发，保留原判'
                                    if triggered and algorithm in ('通过','失败') else '追加后仍未核清')
        if pending:
            self.block['pending'].append(n)
            return
        source, token = f'原始副本{n}', f'原运行{n}'
        status = dict(token=token,algorithm='证据不足' if gap else algorithm,platform='证据不足' if gap else '通过')
        row.update(status,origin=source,triggered=None if gap else triggered,halt='停派' if gap else None)
        q = dict(status,slot=n,first=first,kind=kind,source=source,triggered=row['triggered'])
        self.block['runs'].append(q)
        campaign = dict(slot=n,kind=kind,batch=self.report['batch'],cid=self.cid,rep=rep)
        common = dict(slot=n,kind=kind,source=source,token=token)
        total = 261
        if gap:
            result_hash = '缺证保留'
            entry = dict(slot=n,origin=source,manifest='原清单',archive='原档',result=result_hash,campaign=campaign)
            self.files[f'safety-{n}.json'] = dict(frames=total,intervals=total-1,entry=entry,
                                                 unresolved=[],violations={},rejected_in_motion_ms=[])
            doc = dict(status,original=token,result=None,source=source,slot=n,frame_count=total)
        else:
            branch = dict(front_to_fork_m=5.5,rear_to_fork_m=7.,front_to_wall_m=17.5)
            stop = dict(branch,low_ms=1000,confirmed_ms=2000,within_entry=True,calls=1,first_source=2100,last_source=2100)
            ref = dict(branch=branch,low=1000,confirmed=2000)
            marks = dict(stopped=2000,wait_source=2100,wait_callback=2150,
                         simultaneous_stop_and_wait=2100,**{'wait_stop.0':2100})
            calls = 3 if first==3703 else 1
            logs = [dict(file='模拟记录',calls=calls,replans=[35] if triggered else [])]
            waits = dict(calls=calls,sequence_sha256='等待序列',branch_logs=logs,groups=[dict(calls=calls,logged=1)],
                         stopped=[dict(stop=0,start=2000,first=2100,last=2100,calls=1,branch=branch)],
                         intervals_ms={'9900':1,'100':1} if calls==3 else {})
            detail = dict(waiting=waits,stops=[ref])
            if first==3703:
                waits.update(first=dict(stamp_ms=2100,observed_ms=2100,frame_ms=2150),
                             last=dict(stamp_ms=12100,observed_ms=12100,frame_ms=12150))
                stop['resume_ms'] = ref['resume'] = 12500
                marks.update(remove=12000,empty_after_remove=12000,resumed_after_remove=12500)
                waits['from_stop'] = [10000]
                q.update(clear=dict(low=1000,confirmed=2000,remove=12000),
                         before=dict(ms=11950,box=True,trace=dict(trigger_ms=None)),
                         after=dict(ms=12000,box=False,visible=[],trace=dict(trigger_ms=12000)),
                         simultaneous=[dict(stamp_ms=12000,observed_ms=12050,frame_ms=12100,
                                            sequence=110,monotonic_ns=7300000)])
            else:
                detail['alternative'] = dict(route_B='实物封路',route_C='场地预置开放',authorized=None,actual_entry=[branch])
            q.update(frames=total,timeline='运动序列',issues=[],marks=deepcopy(marks),calls=calls,counts='等待序列',
                     stops=[stop],periods=deepcopy(waits['intervals_ms']),logs=deepcopy(logs),groups=deepcopy(waits['groups']))
            view = dict(issues=[],frames=marks,details=detail,triggered=triggered,unresolved_sweep=[])
            actual = dict(status,review=view,triggered=triggered,frame_count=total,last_ms=13000,executed=True,
                          condition=self.cid,locked=True,run_id=token,audit='verified',actual_failures={},
                          verdicts=dict.fromkeys(r.LABELS,'通过'),not_applicable={})
            result_hash = r.digest(actual)
            doc = dict(campaign=campaign,result=actual,root=source,run_id=token)
        q['result'] = result_hash
        self.records[n] = dict(common,result_digest=result_hash,manifest_sha256='原清单',archive_digest='原档')
        self.leases[n] = dict(common,algorithm=row['algorithm'],platform=row['platform'],result=result_hash,
                              archive='原档',frames=total)
        self.files[f'position-{n}.json'] = dict(doc,result_sha256=result_hash,archive_sha256='原档')

    def refresh(self):
        """在模拟三种视图一致的情况下，单验业务矛盾。"""
        n = self.first
        doc = self.files[f'position-{n}.json']
        key = r.digest(doc['result'])
        doc['result_sha256'] = self.block['runs'][0]['result'] = key
        self.records[n]['result_digest'] = self.leases[n]['result'] = key

    def run(self):
        with patch.object(r,'read',side_effect=lambda p: deepcopy(self.files[p.name])), \
                patch.dict(r.BLOCK,{self.first:(self.clause,self.cid)}):
            observations = r.block_rows(Path('虚拟报告'),self.report,self.records,self.leases)
            selected = r.select({self.first:self.plan},self.leases,self.report)
            if self.first not in selected:
                return None
            rows = []
            for n,lease in self.leases.items():
                v,a = r.receipt(Path('虚拟位置'),self.records[n],lease,self.report['batch'],self.cid)
                obs = r.observations(self.first,n,v,self.records[n],{'block':observations})
                rows.append(dict(lease,safety=r.safety(n,v,a),observation=obs))
            return r.review_group(self.first,self.plan,rows,self.group['state'])


class CheckBlock(unittest.TestCase):
    def test_clearance_is_not_navigation_confirmation(self):
        result = Sample().run()
        self.assertEqual(result['state'],'三次均未触发，待补测')
        self.assertEqual(result['observed'],[3703,3704,3705])
        self.assertIn('原判触发 0 次',result['findings'])
        self.assertIn('不能据此核定',result['findings'])
        row = result['rows'][0]['observation']
        self.assertEqual((row['simultaneous'],row['calls'],row['stops'][0]['calls']),(1,3,1))
        self.assertIs(row['nav_start_verified'],False)

    def test_no_clearance_receipt(self):
        x = Sample()
        q = x.block['runs'][0]
        review = x.files['position-3703.json']['result']['review']
        for key in ('clear','before','after','simultaneous'):
            del q[key]
        for marks in (q['marks'],review['frames']):
            for k in ('remove','empty_after_remove','resumed_after_remove'):
                del marks[k]
        del review['details']['waiting']['from_stop']
        x.refresh()
        self.assertIsNone(x.run()['rows'][0]['observation']['clear'])

    def test_retest_registered_but_unexecuted(self):
        x = Sample(3715)
        x.add(pending=True)
        result = x.run()
        self.assertEqual((result['state'],len(result['rows'])),('仍有待执行位置',3))

    def test_same_stamp_rows_must_be_distinct(self):
        x = Sample()
        seq = x.block['runs'][0]['simultaneous']
        seq.append(deepcopy(seq[0]))
        with self.assertRaisesRegex(ValueError,'清障边界'):
            x.run()
        seq[-1].update(sequence=111,monotonic_ns=7500000)
        wait = x.files['position-3703.json']['result']['review']['details']['waiting']
        wait['last'] = dict(seq[-1])
        x.block['runs'][0]['periods'] = wait['intervals_ms'] = {'9900':1,'0':1}
        x.refresh()
        rows = x.run()['rows'][0]['observation']['same_source']
        self.assertEqual([v['sequence'] for v in rows],[110,111])

    def test_clear_time_is_separate_from_last_source_and_resume(self):
        # 人造等间隔消息。不能将实收末帧、源戳和清障后复驶帧混为同一时刻。
        wait = dict(calls=114,intervals_ms={'100':113},
                    first=dict(stamp_ms=1200,observed_ms=1200,frame_ms=1250),
                    last=dict(stamp_ms=12500,observed_ms=12500,frame_ms=12550))
        clear = dict(confirmed=2000,remove=12000)
        marks = dict(wait_source=1200,wait_callback=1250,resumed_after_remove=12750)
        same = [dict(stamp_ms=12000,observed_ms=12000,frame_ms=12050)]
        timing = r.clear_timing(99,wait,clear,marks,13000)
        r.verify_same_stamp(99,wait,12000,same,timing)
        self.assertEqual(timing['source_counts'],dict(before_confirmed=8,confirmed_to_remove=100,
                                                     at_remove=1,after_remove=5))
        self.assertEqual(timing['last_source_delta_ms'],500)
        self.assertEqual(timing['resume_delta_ms'],750)
        text = r.clear_line(99,dict(clear=clear,clear_timing=timing))
        self.assertIn('比清障晚 500 毫秒',text)
        self.assertIn('记录帧 12550',text)
        with self.assertRaisesRegex(ValueError,'同戳实收数'):
            r.verify_same_stamp(99,wait,12000,[],timing)
        wait['last']['stamp_ms'] -= 50
        with self.assertRaisesRegex(ValueError,'首末源戳'):
            r.clear_timing(99,wait,clear,marks,13000)

    def test_no_uniform_cadence_no_count_inference(self):
        result = Sample().run()
        obs = result['rows'][0]['observation']
        self.assertIsNone(obs['clear_timing']['source_counts'])
        self.assertIn('间隔不一',r.clear_line(3703,obs))
        x = Sample()
        wait = x.files['position-3703.json']['result']['review']['details']['waiting']
        x.block['runs'][0]['groups'][0]['logged'] = wait['groups'][0]['logged'] = 2
        x.refresh()
        with self.assertRaisesRegex(ValueError,'实收次数'):
            x.run()

    def test_after_frame_proof_must_be_bound(self):
        x = Sample(3715)
        wait = x.files['position-3715.json']['result']['review']['details']['waiting']
        q = x.block['runs'][0]
        wait['branch_logs'][0]['calls'] = wait['groups'][0]['calls'] = 2
        q['logs'][0]['calls'] = q['groups'][0]['calls'] = 2
        end = dict(observed=1,offset=3000,cycles=100,after_calls=1)
        wait['after_frame'] = end
        q['after_frame'] = dict(observed=1,cut=3000,error_codes=100,calls=1,first_after_ns=4300,
                                last_after_ns=5700,proof=r.digest(end))
        x.refresh()
        obs = x.run()['rows'][0]['observation']
        self.assertEqual((obs['calls'],obs['logged'],obs['after_calls']),(1,2,1))
        for k,v in (('first_after_ns',500),('cut',2999),('calls',2),('proof','旧凭证')):
            original = q['after_frame'][k]
            q['after_frame'][k] = v
            with self.subTest(field=k), self.assertRaisesRegex(ValueError,'末帧后分支'):
                x.run()
            q['after_frame'][k] = original

    def test_post_retest_unresolved_for_both(self):
        for first in r.BLOCK:
            x = Sample(first)
            x.add()
            result = x.run()
            self.assertEqual((result['state'],len(result['observed'])),('追加后仍未核清',4))
            self.assertEqual(result['rows'][-1]['kind'],'retest')

    def test_gap_receipt_cannot_supply_observation(self):
        x = Sample(3715)
        x.add(gap=True)
        result = x.run()
        self.assertEqual(result['stopped'],[4300])
        self.assertEqual(result['missing'],[4300])
        self.assertEqual(result['observed'],[3715,3716,3717])
        self.assertIn('不能推断从未搜索',result['findings'])
        self.assertIsNone(result['rows'][0]['observation']['alternative']['authorized'])

    def test_independently_recorded_trigger_and_inconclusive_result_are_distinct(self):
        # 仅模拟独立复核层收到新反例，不修改旧版 block_review 对真实重规划日志的守卫。
        x = Sample(3715)
        x.add(triggered=True,algorithm='证据不足')
        result = x.run()
        self.assertEqual(result['state'],'追加后仍未核清')
        self.assertIn('原判触发 1 次',result['findings'])
        y = Sample(3715)
        y.add(triggered=True,algorithm='失败')
        self.assertIsNone(y.run())

    def test_forged_positive_before_exclusion(self):
        x = Sample(3715)
        x.add(algorithm='失败')
        x.group['runs'][-1]['triggered'] = True
        x.group['state'] = '追加实录已有触发，保留原判'
        with self.assertRaisesRegex(ValueError,'原判不符'):
            x.run()

    def test_source_slot_and_parent_guards(self):
        for change in ('ledger','source','first','token','origin','missing','duplicate','cross','gap','parent','chain'):
            with self.subTest(change=change), self.assertRaises(ValueError):
                x = Sample()
                x.add()
                if change in ('ledger','source'):
                    x.block[change] = '旧关闭点'
                elif change in ('first','token'):
                    x.block['runs'][0][change] = 0
                elif change=='origin':
                    x.group['runs'][1]['origin'] = '错误副本'
                elif change=='missing':
                    x.block['runs'].pop()
                elif change=='duplicate':
                    x.block['runs'].append(x.block['runs'][0])
                elif change=='cross':
                    x.block['pending'].append(4300)
                elif change=='gap':
                    x.block['waiting'].append(4300)
                elif change=='parent':
                    x.group['runs'][-1]['parent'] = 3705
                else:
                    x.group['chains'] = []
                x.run()

    def test_observation_counterexamples(self):
        for change in ('after','timer','simultaneous','call','tail','entry','authorized','replans','position'):
            with self.subTest(change=change), self.assertRaises(ValueError):
                x = Sample(3715 if change in ('entry','authorized','replans','position') else 3703)
                q = x.block['runs'][0]
                if change=='after':
                    q['after']['box'] = True
                elif change=='timer':
                    q['clear']['confirmed'] -= 50
                elif change=='simultaneous':
                    q['simultaneous'][0]['stamp_ms'] += 50
                elif change=='call':
                    q['stops'][0]['last_source'] = 12000
                elif change=='tail':
                    q['after_frame'] = {'calls':1}
                elif change=='position':
                    q['stops'][0]['front_to_fork_m'] = -1
                else:
                    details = x.files['position-3715.json']['result']['review']['details']
                    if change=='entry':
                        details['alternative']['actual_entry'] = []
                    elif change=='authorized':
                        details['alternative']['authorized'] = True
                    else:
                        q['logs'][0]['replans'] = [12]
                        details['waiting']['branch_logs'][0]['replans'] = [12]
                    x.refresh()
                x.run()


if __name__=='__main__':
    unittest.main()
