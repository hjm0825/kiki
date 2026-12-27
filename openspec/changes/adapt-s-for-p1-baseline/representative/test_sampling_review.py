"""运行 python3 -B test_sampling_review.py。仅使用内存样例。"""
import unittest
from pathlib import Path
from unittest.mock import patch

import sampling_review as sr


class WindowTests(unittest.TestCase):
    def test_distinguish_start_and_end_edges(self):
        v=sr.clock_evidence(dict(wall=9,ns=0),dict(wall=11,ns=2_000_000_050),
                            [9_000_000_000,10_000_000_000,11_000_000_000])
        self.assertEqual(v['residual_ns'],50)
        self.assertEqual([a['within'] for a in v['files'].values()],[False,True,False])

    def test_two_clocks(self):
        for w,n in ((8,1),(10,-1)):
            with self.assertRaises(ValueError):
                sr.clock_evidence(dict(wall=9,ns=0),dict(wall=w,ns=n),[0,1,2])

    def test_relocated_metadata_advisory_but_hash_mandatory(self):
        old,new=dict(slot=1,token='a'),dict(slot=2)
        marks=dict(source='copy',token='a',next=2,
                   files=[[v,sr.sha(b'x')] for v in (9_000_000_000,10_000_000_000,11_000_000_000)])
        window=dict(wall=9,ns=10),dict(wall=11,ns=2_000_000_010)
        alerts=[]
        with patch.object(sr,'small',return_value=b'x'),patch.object(Path,'stat') as stat:
            stat.return_value.st_mtime_ns=200
            x=sr.evidence_clock(Path('copy'),Path('formal'),old,new,window,marks,alerts)
            self.assertTrue(x['files']['log']['within'])
            self.assertEqual(len(alerts),3)
            for bad in (dict(next=3),dict(token='b'),dict(source='another'),
                        dict(files=[[10,'wrong']]*3)):
                with self.assertRaises(ValueError):
                    sr.evidence_clock(Path('copy'),Path('formal'),old,new,window,marks|bad,[])

    def test_impossible_interval_or_sample_count(self):
        v=dict(samples=10,first_ms=1,tail_ms=2,max_interval_ms=1)
        c=dict(slot=2,start_ns=1_000_000,read_ns=13_000_000)
        sr.check_samples(dict(c,pressure=v),'pressure')
        for bad in (dict(samples=1),dict(samples=8),dict(first_ms=15),
                    dict(tail_ms=22),dict(max_interval_ms=9.01),dict(max_interval_ms=float('nan'))):
            with self.assertRaises(ValueError):
                sr.check_samples(dict(c,pressure=v|bad),'pressure')


class SerialTests(unittest.TestCase):
    def setUp(self):
        self.cars=[dict(slot=1,sealed_ns=3_000_000),dict(slot=2,start_ns=9_000_000)]
        self.a=dict(slot=1,next_slot=2,seconds=.001,margin_ms=3.)
        self.b=dict(slot=2,next_slot=3,seconds=.001,margin_ms=2.)

    def check(self,cars,items,halt=None):
        proof=dict(verified=len(cars),completed_before_stop=len(items),intervals=items)
        p=dict(cars=cars,independent_reviews=proof,blocked_before_start=halt)
        margins=[r['margin_ms'] for r in items if r['next_slot'] is not None]
        q=dict(serial=len(cars),completed=len(items),next_checks=len(margins),
               min_margin_ms=min(margins,default=None))
        return sr.check_serial(p,q)

    def test_held_budget_is_not_dispatch(self):
        actual,held=self.check(self.cars,[self.a,self.b],dict(slot=3))
        self.assertEqual(actual,[self.a])
        self.assertEqual(held,[self.b])
        with self.assertRaises(ValueError):
            self.check(self.cars,[self.a,self.b],dict(slot=5))

    def test_last_review_not_promoted(self):
        self.assertEqual(self.check(self.cars,[self.a,dict(self.b,next_slot=None)]),([self.a],[]))
        self.assertEqual(self.check(self.cars,[self.a]),([self.a],[]))

    def test_wrong_or_missing_next_or_too_short(self):
        for rows in ([],[dict(self.a,next_slot=3)],[dict(self.a,slot=2)],
                     [dict(self.a,seconds=.003)],[dict(self.a,margin_ms=0.)],
                     [dict(self.a,next_slot=None)]):
            with self.assertRaises(ValueError):
                self.check(self.cars,rows)

    def test_late_source_with_missing_receipt(self):
        with self.assertRaises(ValueError):
            sr.check_serial(dict(cars=self.cars,independent_reviews=None),dict(serial=0))


class CrossCheckTests(unittest.TestCase):
    def test_single_metric_failure_does_not_change_algorithm(self):
        rows=[dict(car=dict(slot=n,cpu=(dict(value=111,verdict='失败') if q else None),
                            algorithm=('未触发' if q else '证据不足'),
                            native=dict(samples=10,max_interval_ms=1),
                            pressure=dict(max_interval_ms=1),long_steps=[]))
              for n,q in [(1,True),(2,False)]]
        out=sr.split(rows)
        self.assertEqual((out['metrics'],out['over'],out['missing']),(1,1,[2]))
        self.assertEqual({q['algorithm'] for q in out['results']},{'未触发','证据不足'})

    def test_receipt_identity_and_reversed_time(self):
        record=dict(token='a',source='d',manifest_sha256='m')
        clock=dict(start_ns=100,read_ns=300,files=dict(timing=dict(offset_ns=80)))
        car=dict(slot=654,token='a',condition='c',coordinator=dict(max_ms=900))
        pair=dict(previous=653,source='d',clock=clock,car=car)
        base=dict(slot=654,token='a',origin='d',manifest='m')
        state=dict(speed=0,accepted=False,age={})
        trace=dict(at_ms=69050,total_ms=900,modules=dict(Traffic=800),waits=[],
                   current=state,following=state)
        timing=dict(base,trace=[trace])
        frames=[dict(ms=t,speed=0,control=dict(accepted=False,lease_age={}),receipt=dict(ms=t,ns=v))
                for t,v in ((69050,110),(69100,199))]
        doc=dict(base,source='d',condition='c',frames=frames)
        self.assertEqual(sr.example_654(pair,record,doc,timing)['applied_offsets_ns'],[10,99])
        for bad in (dict(source='other'),dict(token='b'),dict(manifest='z')):
            with self.assertRaises(ValueError):
                sr.example_654(pair,record,doc|bad,timing)
        frames[0]['receipt']['ns']=203
        with self.assertRaises(ValueError):
            sr.example_654(pair,record,doc,timing)


if __name__=='__main__':
    unittest.main()
