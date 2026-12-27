"""小型内存样本。验收只读关闭凭证、报告和单车摘要，不在这里重新解码实录。"""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import unittest

import acceptance_review as a
import wait_terminal_review as w


def group_fixture():
    condition=dict(clause='Q26.1')
    cid=a.digest(condition)
    source='s-q11-closed'
    v=dict(source=source,ledger='ledger')
    ck=dict(source=source,records=[])
    block=dict(v,runs=[],pending=[])
    stage=dict(source=source,parts=[dict(source='old',implementation='a'),dict(source='new',implementation='b')])
    report=dict(v,cid=cid,prior=[],runs=[],pending=[],unresolved=[])
    links={4255:4249,4256:4255,4257:4252}
    group=dict(condition=condition,slots=[])
    for n in sorted(w.EARLIER | {4250,4251,4252,4253,4254,4256,4257}):
        kind='original' if n<4027 else 'diagnostic' if 4248<=n<=4254 else 'retest'
        status='证据不足' if n==4252 else '通过'
        token=f'{n:032x}'
        result=dict(run_id=token,condition=cid,locked=True,executed=True,audit='verified',
                    platform=status,algorithm='证据不足' if n==4252 else '失败')
        row=dict(slot=n,cid=cid,kind=kind,result=result)
        if n in links:
            row['retest_of']=links[n]
        group['slots'].append(row)
        rec=dict(slot=n,kind=kind,token=token,source='old' if n in w.EARLIER else 'new')
        ck['records'].append(dict(rec,result_digest=a.digest(result)))
        item=dict(rec,platform=status,algorithm=result['algorithm'],result=a.digest(result))
        block['runs'].append(dict(item,first=3682,triggered=None))
        report['prior' if n in w.EARLIER else 'runs'].append(item)
    return v,ck,dict(groups=[group]),stage,block,report


def car_fixture(n=4257):
    origin=Path(w.UNREAD_ORIGIN)
    token=w.UNREAD_TOKEN if n==4252 else 'a'*32
    status='证据不足' if n==4252 else '通过'
    d=dict(ms=182250.,dispatch_ms=2250.,offset_before=10,offset_after=20,
           start_ns=100,end_ns=200,sequence_before=100,sequence_after=102)
    if n==4257:
        d.update(second=dict(sequence_before=101,first_end_ns=135,start_ns=165,offset_before=15),
                 result_unrecorded=False)
    log=dict(slot=n,token=token,manifest=w.UNREAD_MANIFEST,environment='env',frames=3646,
             log_sha256='log',bytes=70,final=dict(offset=20))
    window=dict(native_sha256='log',offset=20,bytes=70,read_rows=5164,branch_rows=5167,unread_before_end=3,
                after_end_rows=0,after_end_waits=0,wall_bounds_ns=[99999,100002],last_before_ns=90000)
    extra=dict(receipt=d,received=[dict(topic='/x',sequence=i,ns=t,source='S.rx') for i,t in [(101,125),(102,175)]],
               topics={'/x':2},frame_end_ns=215,elapsed_ns=100)
    facts=dict(frames=3646,waits=1421,last_wait={'ms':182200},cycles=1800,errors=1800,
               dispatch_ms=2250,end_ms=182250,counts_sha256='counts',window=window,drain=extra,clock_samples=10)
    q=dict(calls=1421,sequence_sha256='counts',last={'ms':182200},branch_logs=[dict(calls=1421)])
    result=dict(task_failed=False,outcome=dict(status='timeout',arrived=False),last_ms=182250,frame_count=3646,
                review=dict(details=dict(waiting=q),frames=dict(dispatch=2250)),platform=status,
                algorithm=status,run_id=token)
    block=dict(frames=3646,calls=1421,counts='counts',logs=deepcopy(q['branch_logs']))
    docs={}
    replay=dict(token=token,platform=status,algorithm=status,mapping={'review.dispatch':2250},
                entry=dict(slot=n,origin=origin.name,manifest=w.UNREAD_MANIFEST,campaign=dict(kind='diagnostic',rep=5)))
    if n==4252:
        del result['review']
        replay['entry']['result']=a.digest(result)
        window.update(first_unread_line=36089,last_unread_line=36091)
        facts.update(cycles=1801,logged=1422,errors_sha256='errors',last_error=[4,117316,7475830715682],
                     missing_callbacks=dict(errors=1,waiting=1),unread_before_end=dict(read_rows=5164,unread_rows=3,
                     cycles=1,waiting=1,first_glog_line=36089,last_glog_line=36091))
        q.update({k:deepcopy(facts[k]) for k in ('cycles','errors','logged','errors_sha256','last_error',
                                                'missing_callbacks','unread_before_end')})
        q.update(drain=dict(d),wall_bounds_ns=window['wall_bounds_ns'],last_wait_wall_ns=90000)
        trace=dict(triggered=None,business_metrics={},frames=dict(dispatch=2250),details=dict(waiting=q))
        safety=dict(token=token,entry=replay['entry'],algorithm_changed=False,unresolved=[],violations={})
        proof=dict(kind='wait_unread_review',slot=n,source=origin.name,original=token,frame_count=3646,
                   result_sha256=a.digest(result),platform=status,algorithm=status,review_frames=trace['frames'],
                   trace=a.digest(trace),safety=a.digest(safety))
        replay['proof']=a.digest(proof)
        docs['repair-4252.json']=dict(original=token,original_digest=replay['proof'],retry_slot=4257,
                                      trace=proof['trace'],safety=proof['safety'])
        docs.update({'position-4252.json':proof,'safety-4252.json':safety,'wait-count-4252.json':trace,
                     'replay-4252.json':replay})
    ticket=dict(out=origin.name,implementation='version')
    timing=dict(slot=n,token=token,origin=origin.name,manifest=w.UNREAD_MANIFEST,samples=3646,
                platform=status,terminal=dict(at=182250))
    ready=dict(slot=n,token=token,manifest=w.UNREAD_MANIFEST,replay=a.digest(replay),
               ticket=a.digest(ticket),log=a.digest(log),timing=a.digest(timing))
    docs.update({'dispatch':ticket, f'{n}.ready':ready,f'{n}.json':timing,f'log-receipt-{n}.json':log})
    record=dict(source=origin.name,manifest_sha256=w.UNREAD_MANIFEST,archive_digest='archive',replay=a.digest(replay))
    item=dict(slot=n,token=token,manifest=w.UNREAD_MANIFEST,archive='archive',implementation='version',
              platform=status,environment='env',ready=a.digest(ready),scope='正式等待超时收尾',facts=facts)
    if n==4252:
        item['scope']='4252 末帧前未读一周期，平台和算法均保留证据不足'
    return (item,result,record,block,'version'),docs


class TestWaitTerminalAcceptance(unittest.TestCase):
    def test_coverage_is_the_whole_frozen_group(self):
        inputs=group_fixture()
        with patch.object(w,'CID',inputs[-1]['cid']),patch.object(a,'terminal_car') as car:
            summary=a.terminal_coverage(*inputs)
            self.assertEqual((summary['prior'],summary['runs'],car.call_count),(9,7,7))
            for mutate in (lambda x:x[-1]['runs'].pop(),lambda x:x[-1]['prior'].pop(),
                           lambda x:x[-1]['runs'].append(x[-1]['runs'][0]),
                           lambda x:x[-1].update(unresolved=[{'slot':4253}]),
                           lambda x:x[-1].update(pending=[4254]),lambda x:x[-1].update(ledger='old'),
                           lambda x:x[4]['runs'].pop(),lambda x:x[-1]['runs'][-1].update(algorithm='通过'),
                           lambda x:x[2]['groups'][0]['slots'][-1].update(retest_of=4249),
                           lambda x:x[2]['groups'][0]['slots'][-1]['result'].update(locked=False),
                           lambda x:x[1]['records'][0].update(result_digest='forged')):
                changed=deepcopy(inputs)
                mutate(changed)
                with self.assertRaises(ValueError):
                    a.terminal_coverage(*changed)

    def test_independent_reports_and_versions(self):
        args,docs=car_fixture()
        with patch.object(a,'read',side_effect=lambda p:docs[p.name]):
            a.terminal_car(*args)
            for mutation in (lambda x:x[0].update(implementation='earlier'),
                             lambda x:x[0].update(ready='other'),lambda x:x[2].update(archive_digest='wrong'),
                             lambda x:x[0].pop('facts'),lambda x:x[0]['facts'].update(waits=1420),
                             lambda x:x[3].update(counts='wrong'),lambda x:x[0]['facts'].update(errors=1799),
                             lambda x:x[0]['facts']['drain']['receipt'].update(result_unrecorded=True),
                             lambda x:x[0]['facts']['drain']['receipt'].update(result_unrecorded=0),
                             lambda x:x[0]['facts']['drain']['receipt'].pop('second'),
                             lambda x:x[0]['facts']['drain']['received'][1].update(ns=150)):
                data=deepcopy(args)
                mutation(data)
                with self.assertRaises(ValueError):
                    a.terminal_car(*data)
            item,result,*_=args
            result['outcome'].update(arrived=True,status='arrived')
            with self.assertRaises(ValueError):
                a.terminal_car(*args)
            item.pop('facts')
            item.update(scope='任务已结束，无超时收尾',arrived=True,failed=False,end_ms=182250)
            a.terminal_car(*args)

    def test_unread_period_cannot_be_reclassified_or_replaced(self):
        args,docs=car_fixture(4252)
        def load(p):
            return docs[p.name]
        with patch.object(a,'read',side_effect=load),patch.object(w,'read',side_effect=load), \
             patch.object(w,'UNREAD_RESULT',a.digest(args[1])):
            a.terminal_car(*args)
            for mutate in (lambda f:f['missing_callbacks'].update(waiting=True),
                           lambda f:f['missing_callbacks'].update(errors=0),
                           lambda f:f['window'].update(unread_before_end=0,after_end_rows=3),
                           lambda f:f['unread_before_end'].update(cycles=2),
                           lambda f:f.update(counts_sha256='different'),lambda f:f.update(waits=1422),
                           lambda f:f['drain']['receipt'].update(second=None)):
                changed=deepcopy(args)
                mutate(changed[0]['facts'])
                with self.assertRaises(ValueError):
                    a.terminal_car(*changed)
            docs['repair-4252.json']['retry_slot']=4256
            with self.assertRaises(ValueError):
                a.terminal_car(*args)
            docs['repair-4252.json']['retry_slot']=4257
            docs['safety-4252.json']['algorithm_changed']=True
            with self.assertRaises(ValueError):
                a.terminal_car(*args)


if __name__=='__main__':
    unittest.main()
