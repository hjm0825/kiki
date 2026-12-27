"""内存反例，只读取同目录的独立报告，不访问实录或生产凭证。"""
from unittest import TestCase
from copy import deepcopy
from pathlib import Path
from review_index import read
from test_wait_order_trace import record,paused
from wait_order_trace_4265 import order,strict_failure,temporal,check_trace,projected_order,TOKEN


def fixture(names):
    cycles=[(0,None),(4,0),(4,1),(4,2)]
    errors=[record(1,0,code=0)]
    waits=[]
    for i,name in enumerate(names,2):
        if name=='E':
            errors.append(record(i,50,code=4))
        else:
            waits.append(record(i,50,branch_index=len(waits),stamp_ms=50))
    return cycles,errors,waits


class Order4265Tests(TestCase):
    def test_normal(self):
        out,blocks,pairs=order(*fixture('EWEWEW'))
        self.assertTrue(out['paired'] and out['strict_order'])
        self.assertFalse(blocks)
        self.assertEqual((len(pairs),out['boundaries']),(3,0))

    def test_unpaired_crossing_cannot_be_called_wait_first(self):
        args=fixture('EEWWEW')
        prior=deepcopy(args)
        out,blocks,_=order(*args)
        self.assertEqual(args,prior)
        self.assertTrue(out['per_topic_match'])
        self.assertFalse(out['paired'] or out['strict_order'])
        self.assertEqual((out['error_first'],out['wait_first'],out['boundaries']),(3,0,1))
        self.assertEqual((out['mismatch_positions'],out['cross_cycle_indices']),(2,[[2,3]]))
        self.assertEqual(out['first_boundary']['cycle'],3)
        self.assertEqual([q['sequence'] for q in blocks[0]['events']],[3,4])

    def test_mixed_wait_first_vs_cross_cycle(self):
        out,_,_=order(*fixture('WEEWWE'))
        self.assertEqual((out['wait_first'],out['error_first'],out['boundaries']),(2,1,0))
        self.assertTrue(out['paired'])
        self.assertFalse(out['strict_order'])
        q,_,_=order(*fixture('EEEWWW'))
        self.assertEqual(q['boundaries'],2)
        self.assertEqual(q['cross_cycle_indices'],[[2,4]])

    def test_preserve_first_production_failure(self):
        for names,valid in [('EEWWEW',True),('EWEWEW',False),('WEEEWW',False)]:
            cycles,errors,waits=fixture(names)
            codes=[(r['code'],r['sequence'],r['monotonic_ns']) for r in errors]
            observed,_,_=order(cycles,errors,waits)
            if valid:
                self.assertEqual(strict_failure(cycles,codes,waits,observed)['cycle'],3)
            else:
                with self.assertRaises(ValueError):
                    strict_failure(cycles,codes,waits,observed)

    def test_invalid_topic_data_clock_and_missing(self):
        for bad in (lambda x:x[2].pop(),lambda x:x[1].pop(),lambda x:x[1][1].update(code=0),
                    lambda x:x[2][1].update(branch_index=0),lambda x:x[2][0].update(sequence=3),
                    lambda x:x[2][1].update(monotonic_ns=350),lambda x:x[1].reverse(),
                    lambda x:x[2][0].update(frame_ms=100)):
            args=fixture('EEWWEW')
            bad(args)
            with self.assertRaises(ValueError):
                order(*args)

    def test_equal_stamp_does_not_imply_received_inside_pause(self):
        rows,errors,waits,claim=paused()
        def evaluate():
            return temporal(rows,waits,errors,claim,claim['token'],[],(0,0),rows[-1]['stamp'])[2]
        stats=evaluate()
        self.assertEqual(stats['held'],dict(before=1,during=0,after=21))
        self.assertEqual(stats['first_accepted_after'],41150)
        waits[2]['monotonic_ns']=claim['end_ns']-1
        self.assertEqual(evaluate()['held'],dict(before=1,during=1,after=20))
        claim['end_ns']=claim['begin_ns']+1999999999
        with self.assertRaises(ValueError):
            evaluate()


def trace_fixture():
    report=read(Path(__file__).with_name('wait-order-4265.json'))
    waiting=deepcopy(report['waiting'])
    del waiting['monitor_since_ms']
    waiting['order']=dict(error_first=1443,wait_first=0,same_frame=1440,min_ns=25873,max_ns=46610692,
                          late_wait_cycles=[409,410,411,412,413,414],
                          first_conflict=dict(frame_ms=41500,error_sequence=26238,wait_sequence=26239,lead_ns=44639),
                          monitor_since_ms={'/nav_error_code':0.,'/obstime_count':0.})
    branch={'authorized_change':None}
    waiting['stopped']=[dict(stop=0,start=40900,first=40950,last=182150,calls=1434,branch=branch)]
    stop=dict(low=39900,confirmed=40900,point=dict(ms=40900,task=TOKEN+'/1',speed=0.,brake=1.),branch=branch)
    marks={'start':0,'dispatch':2250,'last':182250,'stopped':40900,'stop.0.low':39900,
           'stop.0.confirmed':40900,'wait_callback':40050,'wait_source':40050,
           'freeze_due':40900,'freeze_request':40900,'freeze_frozen':40950,'freeze_resumed':41000}
    trace=dict(triggered=None,business_metrics={},drift=False,arrived=False,count=3646,
               purpose='仅核对停派事实，保留原判证据不足',sweep=dict(frames=3646,intervals=3645),frames=marks,
               details=dict(clock_pause=deepcopy(report['clock_pause']),waiting=waiting,stops=[stop]))
    return report,trace


class Trace4265Tests(TestCase):
    def test_read_only(self):
        report,trace=trace_fixture()
        originals=deepcopy((report,trace))
        self.assertEqual(projected_order(report),trace['details']['waiting']['order'])
        check_trace(report,trace)
        self.assertEqual((report,trace),originals)

    def test_crossing_cannot_be_rearranged_or_hidden(self):
        report,trace=trace_fixture()
        for change in (lambda w:w['order']['late_wait_cycles'].reverse(),
                       lambda w:w['order']['first_conflict'].update(lead_ns=44640),
                       lambda w:w['order']['first_conflict'].update(error_sequence=26239),
                       lambda w:w['order'].update(wait_first=6),
                       lambda w:w['order']['monitor_since_ms'].update({'/nav_error_code':False}),
                       lambda w:w['stopped'][0].update(calls=1435),lambda w:w['after_end'].update(waiting=0),
                       lambda w:w.update(after_frame={}),lambda w:w.pop('errors_sha256'),
                       lambda w:w.update(missing_callbacks={'errors':0,'waiting':False}),
                       lambda w:w['transfer'].update(transferred=5475985)):
            other=deepcopy(trace)
            change(other['details']['waiting'])
            with self.assertRaises(ValueError):
                check_trace(report,other)

    def test_cannot_change_original_or_declare_result(self):
        for change in (lambda r,t:r.update(admissible=True),lambda r,t:t.update(triggered=False),
                       lambda r,t:t.update(business_metrics={'recovery':1}),
                       lambda r,t:t['details']['clock_pause']['receipt'].update(end_ns=0),
                       lambda r,t:t['details']['stops'][0].update(resume=41000),
                       lambda r,t:t['frames'].update(freeze_resumed=40950),
                       lambda r,t:t['frames'].update(dispatch=2300),
                       lambda r,t:t['frames'].update(wait_callback=40000),
                       lambda r,t:t['sweep'].update(intervals=3644)):
            report,trace=trace_fixture()
            change(report,trace)
            with self.assertRaises(ValueError):
                check_trace(report,trace)
