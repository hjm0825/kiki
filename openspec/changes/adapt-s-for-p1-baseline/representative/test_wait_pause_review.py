"""只构造内存记录，不调用关闭库读取、ROS 或真实回放。"""
import unittest
from copy import deepcopy
from datetime import datetime
from review_index import sha

from wait_pause_review import (CODE, WAIT, CID, TOKEN, SOURCE, DIAGNOSTICS, ORIGINALS,
                               ZONE, OrderConflict, audited_order, order_basis, order_context, unresolved,
                               digest, monitor, strict_order, pause_check, pause_logs, parse, tail_check, jobs_for_group)
from test_wait_order_trace import paused, record, pair
from block_review import freeze


def correct():
    return ([(0,None),(4,0),(4,1)],
            [record(1,0,code=0),record(2,50,code=4),record(5,100,code=4)],
            [record(3,100,branch_index=0),record(7,100,branch_index=1)])


def closed_group():
    entries,records=[],{}
    for slot in sorted(ORIGINALS|DIAGNOSTICS|{4265}):
        kind='original' if slot in ORIGINALS else 'diagnostic' if slot in DIAGNOSTICS else 'retest'
        rep=slot-3798 if slot in ORIGINALS else slot-4257 if slot in DIAGNOSTICS else 1
        result=None
        if slot not in DIAGNOSTICS:
            token=TOKEN if slot==3801 else str(slot)
            result=dict(condition=CID,run_id=token,executed=True,locked=True,audit='verified',
                        platform='通过',algorithm='失败',triggered=True)
            if slot==3801:
                result.update(platform='证据不足',algorithm='证据不足',triggered=None,halt='等待回调早于错误码')
            records[slot]=dict(kind=kind,source=SOURCE if slot in ORIGINALS else 's-q11-next',
                               token=token,result_digest=digest(result))
        entries.append(dict(slot=slot,kind=kind,rep=rep,result=result,parent=3801 if slot==4265 else None))
    return entries,records


def tail():
    raw=b'base\npost\n'
    stamp=100
    errors=[record(1,0,code=4)]
    journal=[dict(event='发车写盘检查',ok=True,ns=10,wall=.001),
             dict(event='开始',ns=20,wall=.001,slot=4265,token='new')]
    lines=[(i,None,{6:code}) for i,code in enumerate((b'3226',b'3227',b'3274')*2,1)]
    w=dict(offset=5,read_rows=3,unread_before_end=0,after_end_rows=3,
           after_end_errors=1,after_end_waits=1,last_before_ns=999000,first_after_ns=1002000)
    q=dict(observed=1,cycles=1,errors_sha256=digest([(4,1,100)]),end_ms=0,stamp=stamp,offset=5,
           tail_bytes=5,tail_sha256=sha(raw[5:]),after_cycles=1,after_calls=1,first_line=6,last_line=6,
           after_sleep=0,wall_bounds_ns=[1000080,1000090])
    return (dict(calls=1,after_frame=q),w,errors,stamp,0,raw,lines,journal,4265,'new')


class TestPauseReview(unittest.TestCase):
    def test_original_s_branch_is_not_assumed(self):
        q=dict(calls=1,branch_logs=[dict(calls=1)])
        self.assertEqual(order_basis(q),dict(received=1,logged=1,after_calls=0,s_checked_cross_topic_order=False))
        self.assertFalse(order_basis(dict(calls=0,branch_logs=[dict(calls=0)]))['s_checked_cross_topic_order'])
        for bad in (dict(q,calls=False),dict(q,calls=2),dict(q,branch_logs=[]),dict(q,after_frame=None),
                    dict(q,calls=0),dict(q,calls=0,after_frame=dict(observed=1,after_calls=1)),
                    dict(q,calls=0,after_frame=dict(observed=0,after_calls=True))):
            with self.assertRaises((ValueError,TypeError)):
                order_basis(bad)
        q.update(calls=0,after_frame=dict(observed=0,after_calls=1))
        self.assertTrue(order_basis(q)['s_checked_cross_topic_order'])

    def test_supplemental_order_never_turns_into_pass_or_halt(self):
        entries,records=closed_group()
        entry=entries[-1]
        self.assertEqual(entry['slot'],4265)
        cycles,errors,waits,_=pair()
        # 单话题均完整，但第一组等待先于错误，第二组错误先于等待。
        errors[2]=record(5,50,code=4)
        waits[1]=record(8,100,branch_index=1)
        for branch in (False,True):
            facts=dict(order_basis=dict(s_checked_cross_topic_order=branch),clock_pause=dict(status='resumed'))
            with self.assertRaises(OrderConflict) as failure:
                audited_order(cycles,errors,waits,facts)
            row=unresolved(entry,records[4265],failure.exception)
            self.assertEqual((row['platform'],row['algorithm'],row['halt']),('通过','失败',None))
            self.assertIn('收尾核验冲突' if branch else '仅核等待单话题',row['reason'])
            detail=row['independent_evidence']
            self.assertEqual(detail['clock_pause'],facts['clock_pause'])
            audit=detail['order']
            self.assertTrue(audit['paired'] and audit['per_topic_match'])
            self.assertFalse(audit['strict_order'])
            self.assertEqual((audit['wait_first'],audit['error_first'],audit['first_reverse']),(1,1,2))
        self.assertEqual(audited_order(*correct(),facts),strict_order(*correct()))
        stopped=unresolved(entries[2],records[3801],ValueError('保留原判'))
        self.assertEqual((stopped['halt'],stopped['platform']),('等待回调早于错误码','证据不足'))
        self.assertNotIn('independent_evidence',stopped)

    def test_distinct_channels_matching_still_may_be_interleaved_across_cycles(self):
        cycles=[(4,0),(4,1)]
        for seq in ((1,2,3,4),(3,4,1,2)):
            errors=[record(n,50,code=4) for n in seq[:2]]
            waits=[record(n,50,branch_index=i) for i,n in enumerate(seq[2:])]
            facts=dict(order_basis=dict(s_checked_cross_topic_order=False))
            with self.assertRaises(OrderConflict) as failure:
                audited_order(cycles,errors,waits,facts)
            order=failure.exception.facts['order']
            self.assertTrue(order['per_topic_match'])
            self.assertFalse(order['paired'] or order['strict_order'])
            self.assertNotIn('wait_first',order)
            self.assertIn('pairing_error',order)

    def test_wait_lead_uses_receiver_clock_even_for_equal_source_stamps(self):
        cycles,errors,waits,_=pair()
        for item in waits:
            item['stamp_ms']=50
        errors[2]['frame_ms']=100
        before=deepcopy((cycles,errors,waits))
        audit=order_context(cycles,errors,waits)
        self.assertEqual((audit['reverse_same_frame'],audit['wait_lead_min_ns'],audit['wait_lead_max_ns']),(1,200,300))
        self.assertEqual(audit['first_reverse_sample'],dict(cycle=2,error=errors[1],wait=waits[0]))
        self.assertEqual(audit['last_reverse_sample'],dict(cycle=3,error=errors[2],wait=waits[1]))
        self.assertNotIn('stamp_ms',audit['first_reverse_sample']['error'])
        self.assertEqual((cycles,errors,waits),before)

    def test_order_context_cannot_hide_other_evidence_faults(self):
        for mutate in (lambda a:a[1].pop(),lambda a:a[2][0].update(sequence=4),
                       lambda a:a[2][0].update(monotonic_ns=400),lambda a:a[2][0].update(frame_ms=100),
                       lambda a:a[1][0].update(code=4),lambda a:a[2][0].update(branch_index=1),
                       lambda a:a[1][1].update(sequence=9),lambda a:a[0].__setitem__(0,(4,None))):
            args=pair()[:3]
            mutate(args)
            with self.assertRaises(ValueError):
                order_context(*args)

    def test_year_boundary_and_overlap_stay_separate(self):
        seconds=int(datetime(2027,1,1,tzinfo=ZONE).timestamp())
        claim=dict(status='resumed',begin_ns=(seconds-1)*10**9,end_ns=(seconds+1)*10**9)
        raw=b''.join(b'I'+s+b' 7 move_base.cpp:3274] error_obstacle_stop\n'
                     for s in (b'1231 23:59:59.000001',b'1231 23:59:59.999000',
                               b'0101 00:00:00.000200',b'0101 00:00:01.000001'))
        self.assertEqual(pause_logs(parse(raw,False),claim,(0,0),(seconds+2)*10**9),
                         dict(wait_lines=[2,3],boundary_unknown=[1,4]))
        self.assertIsNone(pause_logs([],dict(status='unreached'),None,None))

    def test_monitor_must_stay_registered_from_zero(self):
        status=dict(monitor_since_ms={CODE:0.,WAIT:0.},watched=[CODE,WAIT],unsupported={})
        monitor(status,0)
        monitor(status,1500)
        for mutate in (lambda s:s['monitor_since_ms'].update({CODE:800.,WAIT:600.}),
                       lambda s:s['monitor_since_ms'].update({WAIT:False}),
                       lambda s:s['monitor_since_ms'].pop(CODE),lambda s:s['watched'].remove(WAIT),
                       lambda s:s['unsupported'].update({CODE:['x']})):
            bad=deepcopy(status)
            mutate(bad)
            with self.assertRaises(ValueError):
                monitor(bad,0)

    def test_order_including_legitimate_frame_boundary(self):
        result=strict_order(*correct())
        self.assertEqual((result['waits'],result['error_first'],result['same_frame']),(2,2,1))
        self.assertEqual(strict_order([(0,None)],[record(1,50,code=0)],[])['waits'],0)
        with self.assertRaises(ValueError):
            strict_order(*pair()[:3])
        for mutate in (lambda args:args[1].pop(),lambda args:args[2].pop(),
                       lambda args:args[1][1].update(sequence=3),
                       lambda args:args[2][0].update(monotonic_ns=90),
                       lambda args:args[2][0].update(sequence=6),
                       lambda args:args[2][0].update(frame_ms=150),
                       lambda args:args[2][1].update(branch_index=0),
                       lambda args:args[1][1].update(code=0)):
            args=correct()
            mutate(args)
            with self.assertRaises(ValueError):
                strict_order(*args)

    def test_unreached_has_no_fabricated_pause(self):
        rows=[dict(speed=0,ms=0,due=None)]
        receipt=dict(status='unreached',token='new',cid=CID)
        review=dict(triggered=False,frames={},details=dict(clock_pause=dict(receipt=receipt)))
        self.assertEqual(pause_check(rows,[],[],receipt,'new',review)['status'],'unreached')
        with self.assertRaises(ValueError):
            pause_check(rows,[],[],dict(receipt,begin_ns=4),'new',review)
        for triggered in (None,True,0):
            with self.assertRaises(ValueError):
                pause_check(rows,[],[],receipt,'new',dict(review,triggered=triggered))

    def test_pause_proof_and_same_stamp(self):
        rows,errors,waits,claim=paused()
        det,marks=freeze(rows,waits,claim,TOKEN,40850)
        review=dict(triggered=True,frames=marks,details=dict(clock_pause=det))
        data=pause_check(rows,waits,errors,claim,TOKEN,review)
        with self.assertRaises(ValueError):
            pause_check(rows,waits,errors,claim,TOKEN,dict(review,triggered=False))
        self.assertEqual((data['same_stamp_before'],data['same_stamp_during'],data['same_stamp_after']),(1,0,21))
        self.assertEqual(data['simulation_advance_ms'],0)
        review['frames']['freeze_resumed']=41000
        with self.assertRaises(ValueError):
            pause_check(rows,waits,errors,claim,TOKEN,review)

    def test_tail_boundaries_and_no_wait(self):
        self.assertEqual(tail_check(*tail())['calls'],1)
        args=tail()
        args[1].update(after_end_waits=0)
        with self.assertRaises(ValueError):
            tail_check(*args)
        args[0].pop('after_frame')
        self.assertIsNone(tail_check(*args))
        for mutate in (lambda args:args[0].pop('after_frame'),lambda args:args[1].update(offset=4),
                       lambda args:args[1].update(unread_before_end=1),
                       lambda args:args[1].update(first_after_ns=1001090),
                       lambda args:args[0]['after_frame'].update(first_line=5),
                       lambda args:args[0]['after_frame'].update(tail_sha256='other'),
                       lambda args:args[0]['after_frame'].update(after_cycles=2),
                       lambda args:args[0]['after_frame'].update(wall_bounds_ns=[1000000,1001000])):
            args=tail()
            mutate(args)
            with self.assertRaises(ValueError):
                tail_check(*args)

    def test_closed_snapshot_keeps_old_and_pending_separate(self):
        jobs,prior,pending=jobs_for_group(*closed_group())
        self.assertEqual([r['slot'] for r,_ in jobs],[4265])
        self.assertEqual([r['slot'] for r in prior],[3799,3800,3801])
        self.assertEqual(pending,sorted(DIAGNOSTICS))
        for mutate in (lambda e,r:e.pop(4),lambda e,r:e[-1].update(parent=3799),lambda e,r:e[-1].update(rep=2),
                       lambda e,r:e[4].update(rep=1),lambda e,r:r[4265].update(source=SOURCE),
                       lambda e,r:r[3801].update(token='wrong'),lambda e,r:r.pop(4265)):
            args=closed_group()
            mutate(*args)
            with self.assertRaises(ValueError):
                jobs_for_group(*args)


if __name__=='__main__':
    unittest.main()
