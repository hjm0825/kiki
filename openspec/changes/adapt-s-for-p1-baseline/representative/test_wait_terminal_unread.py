"""仅用内存构造末帧回执。覆盖 4252 的未读缺口和其后两次就绪快照。"""
from collections import Counter
from copy import deepcopy
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import sys
import unittest

import wait_terminal_review as r
from test_wait_terminal_review import fixture, frame, LIMITS


def two_round():
    prev, last, raw, glog = fixture()
    last['wire'][r.WAIT][0]['monotonic_ns'] = 180000280
    last[r.DRAIN]['result_unrecorded'] = False
    last[r.DRAIN]['second'] = dict(offset_before=raw.find(b'\n')+1, sequence_before=101,
                                    first_end_ns=180000210, start_ns=180000270)
    return prev, last, raw, glog


def unread_fixture():
    # 前 3 个周期无等待，接着 2 次等待，成功重置后最后连续 1420 次等待。
    cycles = ([(0,None)]*3 + [(4,0),(4,1)] + [(0,None)]*376 + [(4,i) for i in range(1420)])
    evidence, items = [], []
    for i, (code, branch) in enumerate(cycles[:-1]):
        at = i*100
        evidence.append((r.CODE,code,2*i+1,at+1))
        if branch is not None:
            evidence.append((r.WAIT,branch,2*i+2,at+2))
            items.append(dict(stamp_ms=at,sequence=2*i+2,monotonic_ns=at+2))
    evidence[-2:] = [(r.CODE,4,117316,7475830715682),(r.WAIT,1418,117317,7475830734810)]
    items[-1] = dict(sequence=117317,monotonic_ns=7475830734810,stamp_ms=182150,
                     observed_ms=182150.,frame_ms=182200,point=[5000.,141.,4859.])
    errors = [list(v[1:]) for v in evidence if v[0] == r.CODE]
    stamp = 7475910686121
    end = [1798261993241516096,1798261993241530366]
    d = dict(ms=182250.,dispatch_ms=2250.,offset_before=5412358,offset_after=5413222,
             sequence_before=117371,sequence_after=117379,start_ns=7475908421854,end_ns=7475910657703)
    transfer = dict(offset=5413222,transferred=5413222)
    boundary = dict(native_sha256=r.UNREAD_LOGS['native'],glog_sha256=r.UNREAD_LOGS['glog'],
                    branch_rows=5167,read_rows=5164,unread_before_end=3,after_end_rows=0,after_end_waits=0,
                    after_end_errors=0,first_after_ns=None,first_unread_ns=1798261993239964000,
                    last_before_ns=1798261993239984000,first_unread_line=36089,last_unread_line=36091,
                    wall_bounds_ns=end,offset=5413222,bytes=5422485)
    groups = [dict(calls=c,logged=l,first=dict(line=i),last=dict(line=j))
              for c,l,i,j in ((2,1,200,220),(1420,142,7427,36091))]
    waiting = dict(calls=1421,logged=1422,errors=1800,cycles=1801,groups=groups,
                   first=items[0],last=items[-1],last_error=errors[-1],missing_callbacks=dict(errors=1,waiting=1),
                   sequence_sha256=r.digest(items),errors_sha256=r.digest(errors),
                   intervals_ms=dict(Counter(str(y['stamp_ms']-x['stamp_ms']) for x,y in zip(items,items[1:]))),
                   stamp=stamp,end_ms=182250,offset=5413222,transfer=transfer,tail_bytes=9263,
                   log_hashes=dict(r.UNREAD_LOGS),lines=5167,last_glog_line=36091,last_native_line=56859,
                   last_wait_wall_ns=1798261993239984000,wall_bounds_ns=end,clock_samples=4380,
                   last_wait_before_frame_ns=[1532096,1546366],drain=dict(d),
                   unread_before_end=dict(read_rows=5164,unread_rows=3,cycles=1,waiting=1,
                                          first_glog_line=36089,last_glog_line=36091))
    return cycles,evidence,items,boundary,dict(receipt=d,frame_end_ns=stamp),4380,transfer,waiting


class TestUnread(unittest.TestCase):
    def test_unread_scope_requires_frozen_origin_and_original_result(self):
        original = dict(platform='证据不足',algorithm='证据不足',triggered=None)
        trace = dict(triggered=None,business_metrics={},frames=dict(dispatch=2250),details=dict(waiting={'calls':1421}))
        proof = dict(slot=4252,original=r.UNREAD_TOKEN,source=r.UNREAD_ORIGIN,kind='wait_unread_review',
                     frame_count=3646,result_sha256=r.digest(original),trace=r.digest(trace),
                     platform='证据不足',algorithm='证据不足',review_frames=trace['frames'])
        replay = dict(token=r.UNREAD_TOKEN,platform='证据不足',algorithm='证据不足',mapping={'review.dispatch':2250},
                      entry=dict(slot=4252,origin=r.UNREAD_ORIGIN,manifest=r.UNREAD_MANIFEST,
                                 result=r.digest(original),campaign=dict(kind='diagnostic',rep=5)))
        with patch.object(r,'read',return_value=trace), patch.object(r,'UNREAD_RESULT',r.digest(original)):
            for result in (None,original):
                self.assertEqual(r.unread_trace(proof,replay,result),trace['details']['waiting'])
            for k,v in [('kind','wait_missing_review'),('algorithm','失败'),('frame_count',3647),
                        ('original','x'),('source','x'),('slot',4253),('trace','x')]:
                with self.subTest(field=k),self.assertRaises(ValueError):
                    r.unread_trace(dict(proof,**{k:v}),replay,None)
            for key,value in [('triggered',True),('algorithm','通过')]:
                with self.assertRaises(ValueError):
                    r.unread_trace(proof,replay,dict(original,**{key:value}))
            replay['mapping']['review.dispatch'] = 2300
            with self.assertRaises(ValueError):
                r.unread_trace(proof,replay,None)

    def test_one_missing_pair_retained_only_after_exact_alignment(self):
        data = unread_fixture()
        with self.assertRaises(ValueError):
            r.align(data[0],data[1])
        report = r.unread_gap(*data)
        self.assertEqual(report['missing_callbacks'],{'errors':1,'waiting':1})
        self.assertEqual(report['unread_before_end'],data[-1]['unread_before_end'])
        for target,k,v in [(3,'unread_before_end',2),(3,'after_end_rows',3),(3,'first_unread_line',36088),
                           (3,'native_sha256','bad'),(3,'first_unread_ns',1798261993239150000),
                           (3,'wall_bounds_ns',[1798261993239985000,1798261993241530366]),
                           (-1,'after_frame',{}),(-1,'after_frame',{'after_calls':1}),(-1,'errors_sha256','bad'),
                           (-1,'unread_before_end',dict(data[-1]['unread_before_end'],waiting=True)),
                           (-1,'missing_callbacks',{'errors':True,'waiting':1}),
                           (-1,'sequence_sha256','bad'),(-1,'missing_callbacks',{'errors':0,'waiting':1}),
                           (-1,'drain',dict(data[4]['receipt'],sequence_before=117372))]:
            changed = list(data)
            changed[target] = dict(data[target],**{k:v})
            with self.subTest(field=k),self.assertRaises(ValueError):
                r.unread_gap(*changed)
        for changed in (data[1][:-1],data[1]+[data[1][-1]],[(r.CODE,4,1,1)]+data[1][1:]):
            with self.assertRaises(ValueError):
                r.unread_gap(data[0],changed,*data[2:])

    def test_exception_must_not_apply_to_other_sources_or_slots(self):
        with self.assertRaises(ValueError):
            r.inspect_frames(None,None,4256,None,None,unread={})
        with self.assertRaises(ValueError):
            r.inspect_frames(None,None,4252,None,None)

    def test_poll_versions_and_legitimate_empty_rounds(self):
        a,b,_,_ = fixture()
        for n in (4250,4251,4252,4256):
            r.terminal(a,b,n)
        for n in (4253,4254,4257):
            with self.assertRaises(ValueError):
                r.terminal(a,b,n)
        b[r.DRAIN].update(sequence_before=102,start_ns=180000250,second=None,result_unrecorded=False)
        self.assertFalse(r.terminal(a,b,4257)['received'])
        with self.assertRaises(ValueError):
            r.terminal(a,b,4256)
        a,b,_,_ = two_round()
        self.assertEqual([x['sequence'] for x in r.terminal(a,b,4253)['received']],[101,102])
        b[r.DRAIN]['second'].update(sequence_before=102,first_end_ns=180000285,start_ns=180000295)
        self.assertEqual(r.terminal(a,b,4257)['topics'],{r.CODE:1,r.WAIT:1})

    def test_action_completed_during_collection_is_not_proof_of_timeout(self):
        for idle in (False, True):
            a,b,_,_ = two_round()
            if idle:
                b[r.DRAIN].update(sequence_before=102,start_ns=180000290,second=None)
            r.terminal(a,b,4257)
            del b[r.DRAIN]['result_unrecorded']
            with self.assertRaisesRegex(ValueError,'动作结果'):
                r.terminal(a,b,4257)
            for value in (True,0,0.0,1,None,'false',[]):
                b[r.DRAIN]['result_unrecorded'] = value
                with self.subTest(idle=idle,value=value), self.assertRaisesRegex(ValueError,'动作结果'):
                    r.terminal(a,b,4257)
        a,b,_,_ = fixture()
        b[r.DRAIN]['result_unrecorded'] = True
        with self.assertRaisesRegex(ValueError,'动作结果'):
            r.terminal(a,b,4256)

    def test_bad_poll_boundaries_and_callbacks_between_rounds(self):
        a,b,_,_ = two_round()
        mid = b[r.DRAIN]['second']
        for second in (None,False,dict(mid,sequence_before=100),dict(mid,sequence_before=103),
                       dict(mid,first_end_ns=180000200),dict(mid,start_ns=180000281),
                       dict(mid,first_end_ns=180000275),dict(mid,offset_before=True),
                       dict(mid,offset_before=b[r.DRAIN]['offset_after']+1),dict(mid,extra=1)):
            bad=deepcopy(b)
            bad[r.DRAIN]['second']=second
            with self.subTest(second=second),self.assertRaises(ValueError):
                r.terminal(a,bad,4257)

    def test_second_read_needs_whole_first_line(self):
        a,b,native,glog = two_round()
        path=Path('fake')
        run=NS(path=path,run_id='fixture',connect=lambda:nullcontext(NS(
               execute=lambda *args:NS(fetchone=lambda:(1,)))),
               _sample=lambda *args:(b,{}),frames=lambda columns:iter_frames())
        def iter_frames():
            for t in range(0,179950,50):
                yield frame(t,100,0)
            yield a
            yield b
        def decode(rec):
            if rec['type']=='std_msgs/msg/Int16':
                return NS(data=4)
            return NS(header=NS(stamp=NS(sec=181,nanosec=0),frame_id=''),
                      point=NS(x=5000.,y=0.,z=5000.))
        mods = dict(recording_storage=NS(logs=lambda *args:[path/'glog'],
                    open_binary=lambda folder,file:BytesIO(glog if file=='glog' else native)),
                    pilot_readback=NS(decode=decode),
                    representative_wait_window=NS(monitor_offsets=lambda root,n,token,t:[w-t for w in LIMITS]))
        log=dict(final=b['planning_log_read'],log_sha256=r.sha(native),consumed_sha256=r.sha(native))
        sdk=dict(last_sdk_ms=180000,task_start_ms=0,steps=3601)
        with patch.dict(sys.modules,mods):
            result = r.inspect_frames(run,path,4257,sdk,log)
            self.assertEqual(result['waits'],1)
            b[r.DRAIN]['second']['offset_before']-=1
            with self.assertRaises(ValueError):
                r.inspect_frames(run,path,4257,sdk,log)


if __name__=='__main__':
    unittest.main()
