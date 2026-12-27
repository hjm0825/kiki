"""复用纯合成样本，对照 S 的实际等待路径和 R 的独立核验。"""
from copy import deepcopy
import unittest

from test_wait_window_integration import (
    WindowRun,actual_step,crossing,END_NS,END_MS,CODE,COUNT,window,raw_copy)
import wait_pause_review as pause
import wait_terminal_review as terminal


def sections(run):
    offsets=window.monitor_offsets(run.root,run.slot,run.run_id,END_NS)
    bounds=(END_NS+min(offsets),END_NS+max(offsets))
    return terminal.log_window(run.native.read_bytes(),run.log.read_bytes(),
                               run.terminal['planning_log_read']['offset'],bounds)


def heard(run):
    """按各帧保存的原始全局序号合流，不以源戳或预期分支排序。"""
    waits=run.audit.waiting.items
    errors=[]
    actual=[]
    k=0
    for frame in run.frames(None):
        rows=[]
        for topic in (CODE,COUNT):
            for item in frame['wire'].get(topic,[]):
                seq=item['sequence']
                ns=item['monotonic_ns']
                if topic==CODE:
                    value=run.recorded[id(item)].data
                    errors.append(dict(code=value,sequence=seq,monotonic_ns=ns,frame_ms=frame['sim_ms']))
                else:
                    value=waits[k]['branch_index']
                    k+=1
                rows.append((topic,value,seq,ns))
        actual.extend(sorted(rows,key=lambda x:x[2]))
    return errors,waits,actual


def tail_check(run,bounds,errors):
    return pause.tail_check(run.audit.data['waiting'],bounds,errors,END_NS,END_MS,
                            run.native.read_bytes(),terminal.parse(run.log.read_bytes(),False),[],run.slot,run.run_id)


class IndependentReview(unittest.TestCase):
    def test_same_4265_projection_without_extra_wait_is_not_a_pass_for_R(self):
        run=crossing(self,post=())
        basis=pause.order_basis(run.review())
        self.assertFalse(basis['s_checked_cross_topic_order'])
        cycles,bounds=sections(run)
        self.assertEqual((len(cycles),bounds['after_end_waits']),(410,0))
        errors,waits,actual=heard(run)
        self.assertEqual(cycles[408:410],[(4,30),(4,31)])
        self.assertEqual([(r[0],r[1],r[2]) for r in actual[-4:]],
                         [(CODE,4,26237),(CODE,4,26238),(COUNT,30,26239),(COUNT,31,26274)])
        self.assertEqual(waits[30]['monotonic_ns']-errors[409]['monotonic_ns'],44639)
        with self.assertRaisesRegex(ValueError,'第 440 个回调'):
            terminal.align(cycles,actual)
        with self.assertRaisesRegex(ValueError,'第 409 个周期错值或跨周期错配'):
            terminal.receipt_order(cycles,actual)
        with self.assertRaises(pause.OrderConflict) as caught:
            pause.audited_order(cycles,errors,waits,dict(order_basis=basis))
        order=caught.exception.facts['order']
        self.assertTrue(order['per_topic_match'])
        self.assertFalse(order['paired'] or order['strict_order'])
        self.assertNotIn('wait_first',order)

    def test_single_wait_before_error_with_no_extra_branch(self):
        for clause in ('Q26.1','Q26.8'):
            run=WindowRun(self,clause=clause,post=())
            run.send('WE')
            basis=pause.order_basis(run.review())
            self.assertEqual(run.server(),'前车复核完成')
            self.assertFalse(basis['s_checked_cross_topic_order'])
            errors,waits,actual=heard(run)
            cycles,_=sections(run)
            with self.assertRaises(ValueError):
                terminal.align(cycles,actual)
            order=terminal.receipt_order(cycles,actual)
            self.assertEqual((order['wait_first'],order['error_first'],order['strict_order']),(1,0,False))
            with self.assertRaises(pause.OrderConflict) as caught:
                pause.audited_order(cycles,errors,waits,dict(order_basis=basis))
            self.assertTrue(caught.exception.facts['order']['paired'])

    def test_no_tail_missing_duplicate_or_wrong_error_absent_from_wait_check(self):
        for clause in ('Q26.1','Q26.8'):
            for codes in ([],[4,4],[0]):
                run=WindowRun(self,clause=clause,post=())
                for code in codes:
                    run.push(CODE,value=code)
                run.push(COUNT)
                self.assertEqual(run.review()['calls'],1)
                run.boundary.assert_not_called()
                cycles,_=sections(run)
                e,w,actual=heard(run)
                with self.assertRaises(ValueError):
                    terminal.align(cycles,actual)
                with self.assertRaises(ValueError):
                    pause.strict_order(cycles,e,w)

    def test_wait_count_can_match_even_with_an_extra_callback_and_outside_log(self):
        run=WindowRun(self)
        run.send('EWEW')
        q=run.review()
        self.assertEqual(q['calls'],2)
        self.assertNotIn('after_frame',q)
        cycles,bounds=sections(run)
        self.assertEqual((len(cycles),bounds['after_end_waits']),(1,1))
        e,w,actual=heard(run)
        with self.assertRaisesRegex(ValueError,'末帧后等待凭证'):
            tail_check(run,bounds,e)
        with self.assertRaisesRegex(ValueError,'总数不符'):
            terminal.align(cycles,actual)
        with self.assertRaisesRegex(ValueError,'错误码数量不符'):
            pause.strict_order(cycles,e,w)

    def test_equal_payload_and_frozen_stamp_do_not_prove_publish_identity(self):
        run=WindowRun(self,pre=(4,4),post=())
        _,w1,_,w2=run.send('EWEW')
        w2['cdr_zlib']=w1['cdr_zlib']
        q=run.review()
        self.assertEqual(q['first']['payload_sha256'],q['last']['payload_sha256'])
        self.assertEqual(q['first']['stamp_ms'],q['last']['stamp_ms'])
        e,w,actual=heard(run)
        cycles,_=sections(run)
        terminal.align(cycles,actual)
        self.assertEqual(pause.strict_order(cycles,e,w)['same_frame'],2)
        self.assertNotEqual(q['first']['sequence'],q['last']['sequence'])

    def test_control_receipts_can_cross_frames_despite_equal_values(self):
        run=WindowRun(self,post=())
        run.frame(END_MS-50,END_NS-50_000_000)
        run.push(CODE,ms=END_MS-50)
        run.push(COUNT,stamp=END_MS-50)
        run.review()
        cycles,_=sections(run)
        e,w,actual=heard(run)
        terminal.align(cycles,actual)
        self.assertEqual(pause.strict_order(cycles,e,w)['same_frame'],0)

    def test_no_tail_native_copy_divergence_and_partial_marker(self):
        run=WindowRun(self,post=())
        run.send('EW')
        run.native.write_bytes(run.native.read_bytes().replace(b'error_code:4',b'error_code:0',1))
        self.assertNotIn('after_frame',run.review())
        with self.assertRaisesRegex(ValueError,'原始日志分支不同'):
            sections(run)
        run=WindowRun(self)
        run.send('EW')
        # 有正文但内容不合法，原准入会拒绝。只剩行号标记时不会命中 S 的完整行表达式。
        glog,native=run.log.read_bytes(),run.native.read_bytes()
        bad=b'I1225 17:29:05.500999 1 move_base.cpp:3226]'
        run.log.write_bytes(glog+bad+b' unterminated')
        run.native.write_bytes(native+raw_copy(bad+b' unterminated'))
        with self.assertRaisesRegex(ValueError,'未知控制计算日志'):
            run.review()
        run.log.write_bytes(glog+bad)
        run.native.write_bytes(native+raw_copy(bad))
        run.review()
        self.assertEqual(run.server(),'前车复核完成')
        with self.assertRaisesRegex(ValueError,'末行不完整'):
            sections(run)

    def test_ordinary_non_waiting_tail_must_not_create_an_extra_wait(self):
        run=WindowRun(self,post=(0,))
        run.send('EW')
        q=run.review()
        self.assertNotIn('after_frame',q)
        cycles,bounds=sections(run)
        self.assertEqual((len(cycles),bounds['after_end_errors'],bounds['after_end_waits']),(1,1,0))
        e,w,actual=heard(run)
        self.assertIsNone(tail_check(run,bounds,e))
        terminal.align(cycles,actual)
        self.assertEqual(pause.strict_order(cycles,e,w)['waits'],1)

    def test_q261_last_callback_intact_but_drain_boundaries_inconsistent(self):
        run,_=actual_step(self,post=())
        run.review()
        previous=dict(sim_ms=END_MS-50,monotonic_ns=END_NS-50_000_000,planning_log_read=dict(offset=0),
                      wire_status=dict(last_sequence=100),resources={})
        last=run.terminal
        last['resources']={}
        actual=terminal.terminal(previous,last,slot=4257)
        self.assertEqual(actual['topics'],{CODE:1,COUNT:1})
        for change in (lambda f:f['wait_terminal_drain'].update(second=None),
                       lambda f:f['wait_terminal_drain']['second'].update(start_ns=END_NS),
                       lambda f:f['wait_terminal_drain']['second'].update(sequence_before=102),
                       lambda f:f['wait_terminal_drain'].update(result_unrecorded=True),
                       lambda f:f['wire'][COUNT][0].update(monotonic_ns=END_NS+1),
                       lambda f:f['wire'][CODE][0].update(sequence=102)):
            bad=deepcopy(last)
            change(bad)
            with self.assertRaises(ValueError):
                terminal.terminal(previous,bad,slot=4257)
        # 只改两轮分界，单通道内容与动作结果标记不变。S 的 Findings.wait 不核这项。
        last['wait_terminal_drain']['second']['sequence_before']=102
        self.assertEqual(run.review()['calls'],1)

    def test_no_wait_untriggered_and_non_waiting_code_only_are_not_missing(self):
        run=WindowRun(self,pre=(0,),post=())
        run.push(CODE,value=0)
        basis=pause.order_basis(run.review())
        self.assertFalse(run.triggered or basis['s_checked_cross_topic_order'])
        cycles,bounds=sections(run)
        e,w,actual=heard(run)
        self.assertIsNone(tail_check(run,bounds,e))
        terminal.align(cycles,actual)
        self.assertEqual(pause.strict_order(cycles,e,w)['waits'],0)
