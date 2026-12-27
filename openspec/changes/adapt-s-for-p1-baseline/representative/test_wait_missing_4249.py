"""小型合成反例。无需实录、台账、ROS 或仿真。"""
import unittest
from pathlib import Path
from unittest.mock import patch

import wait_missing_4249 as gap
from review_index import digest


def waiting():
    return dict(calls=1423, logged=1424, errors=1800, cycles=1801, offset=5343787,
                end_ms=182300, stamp=1778857293457, missing_callbacks={'errors':1,'waiting':1})


def trace_data():
    w=waiting()
    t=w['stamp']
    w.update(transfer={'transferred':w['offset'],'offset':w['offset']},
             lines=5169,last_native_line=56863,last_glog_line=36095,groups=[dict(calls=1424,logged=143)],
             clock_samples=2,wall_bounds_ns=[t+100,t+120],last_wait_wall_ns=t-4000,
             last_wait_before_frame_ns=[4100,4120],last_error=[4,117321,1778781371400],
             last={'sequence':117322,'monotonic_ns':1778781371435})
    return dict(details={'waiting':w},triggered=None,business_metrics={},drift=False,count=3647,
                frames={'last':182300},sweep={'frames':3647,'minimum':{}})


def queue():
    slots = list(range(3703,3736))
    scope = dict(stage_index=2, pending_originals=slots, available_originals=slots,
                 new_rechecks=[], waiting_for_integration=81, selected_executed=197)
    return (dict(scope,next=4248,full_plan_next=4248,queue=slots+list(range(4248,4255))),
            dict(scope,next=4255,full_plan_next=4255,queue=[4255,*slots,*range(4250,4255)]))


class MissingTest(unittest.TestCase):
    def test_before_frame_cannot_be_classified_as_a_tail(self):
        w=waiting()
        gap.check_waiting(w)
        variants = [dict(w,after_frame=None),dict(w,after_frame={'after_calls':1}),
                    dict(w,missing_callbacks={'errors':1,'waiting':True}),
                    dict(w,missing_callbacks={'errors':0,'waiting':0}),
                    dict(w,cycles=1802,errors=1801),dict(w,logged=1423,calls=1422)]
        variants.extend(dict(w,**{k:v+1}) for k,v in w.items() if type(v) is int)
        for bad in variants:
            with self.subTest(w=bad), self.assertRaisesRegex(ValueError,'4249'):
                gap.check_waiting(bad)

    def test_order_and_time_are_independent(self):
        active = 242571596583
        car = dict(start_ns=100,read_ns=active,sealed_ns=active+100,elapsed_ns=active)
        pause = dict(origin='本机服务异常', ns=active+110)
        stop = dict(ns=active+120)
        begin = dict(ns=active+700_000_000_000,wall=943.,boot='boot',token=gap.TOKEN,raw='raw')
        seal = dict(begin=begin,end_ns=begin['ns']+9_000_000_000,wall=952.,head=gap.HEAD,inputs='inputs')
        proof = dict(active_ns=active,supplement_ns=9_000_000_000,raw='raw',inputs='inputs',seal=digest(seal))
        args = [car,proof,seal,begin,pause,stop,'boot']
        self.assertEqual(gap.check_incident(*args),9_000_000_000)
        for index,bad in ((0,dict(car,elapsed_ns=active-1)),(1,dict(proof,supplement_ns=709_000_000_000)),
                          (1,dict(proof,seal='wrong')),(2,dict(seal,head='wrong')),
                          (3,dict(begin,token='old')),(4,dict(pause,ns=stop['ns'])),(6,'different boot')):
            with self.subTest(index=index),self.assertRaisesRegex(ValueError,'4249'):
                gap.check_incident(*args[:index],bad,*args[index+1:])

    def test_trace_cannot_infer_trigger_or_move_callback_after_frame(self):
        trace=trace_data()
        gap.check_trace(trace)
        w=trace['details']['waiting']
        for update in [{'triggered':True},{'triggered':False},{'business_metrics':{'waiting':True}},
                       {'details':dict(waiting=dict(w,last_wait_wall_ns=w['stamp']+1000))},
                       {'details':dict(waiting=dict(w,last_error=[4,117322,1778781371400]))},
                       {'details':dict(waiting=dict(w,groups=[dict(calls=1423,logged=143)]))}]:
            with self.assertRaisesRegex(ValueError,'4249'):
                gap.check_trace(dict(trace,**update))

    def test_queue_preserves_five_diagnostics_and_all_originals(self):
        ticket,q=queue()
        gap.check_queue(ticket,q)
        for bad in (dict(q,queue=q['queue'][:-1]),dict(q,queue=q['queue'][1:]+[4255]),
                    dict(q,next=4250),dict(q,new_rechecks=[4249]),dict(q,selected_executed=198),
                    dict(q,pending_originals=q['pending_originals'][:-1])):
            with self.assertRaisesRegex(ValueError,'4249'):
                gap.check_queue(ticket,bad)

    def test_successor_keeps_chain_and_first_retry_can_be_paused(self):
        links=[dict(original=3682,retry=4245),dict(original=4245,retry=4246),dict(original=4246,retry=4247)]
        prior=dict(source=gap.SOURCE,repair_links=links,records=[{'slot':4249}])
        ck=dict(previous=gap.SOURCE,repair_links=links+[dict(original=4249,retry=4255)])
        t=dict(source=gap.SOURCE,wait_retry=4255,next=4255,full_plan_next=4255,queue=[4255,3703])
        cars=[dict(slot=4255,kind='retest')]
        gap.check_successor(prior,ck,t,[])
        gap.check_successor(prior,ck,t,cars)
        for changed,ticket,trips in ((dict(ck,repair_links=links),t,cars),
                                     (ck,dict(t,wait_retry=4247),cars),
                                     (ck,t,[dict(slot=4255,kind='diagnostic')]),
                                     (ck,t,[dict(slot=4250,kind='diagnostic')])):
            with self.assertRaisesRegex(ValueError,'4249'):
                gap.check_successor(prior,changed,ticket,trips)

    def test_unsigned_or_invalid_evidence_blocks_review(self):
        with patch.object(gap,'PINS',{'seal':None}),self.assertRaisesRegex(ValueError,'4249'):
            gap.inspect(Path('none'),{},[],{'recovery':{}},{},[],{},[])
        trace=trace_data()
        pos=dict(original=gap.TOKEN,kind='wait_missing_review',result_sha256='result',trace=digest(trace))
        repair=dict(retry_slot=4255,original=gap.TOKEN,original_digest=digest(pos),trace=digest(trace))
        files={'position-4249.json':pos,'repair-4249.json':repair,'wait-count-4249.json':trace}
        pins=dict(position=digest(pos),repair=digest(repair),trace=digest(trace))
        row=dict(slot=4249,first=3682,source=gap.SOURCE,token=gap.TOKEN,kind='diagnostic',
                 platform='证据不足',algorithm='证据不足',result='result')
        with patch.object(gap,'PINS',pins),patch.object(gap,'read',lambda path:files[path.name]):
            self.assertIn('各少一条',gap.notice(row))
            for bad in (dict(row,frames=3647),dict(row,platform='通过'),dict(row,algorithm='失败'),
                        dict(row,slot=4246),dict(row,token='another'),dict(row,kind='original')):
                with self.assertRaisesRegex(ValueError,'4249'):
                    gap.notice(bad)

    def test_stop_binds_archive_result_and_counts_only_sealing(self):
        ticket,q = queue()
        ticket.update(used_ns=77557223393649,boot={'id':'boot'})
        active=242571596583
        cars=[dict(slot=4248,kind='diagnostic',platform='通过',algorithm='失败',elapsed_ns=250024801578),
              dict(slot=4249,kind='diagnostic',platform='证据不足',algorithm='证据不足',token=gap.TOKEN,
                   start_ns=100,read_ns=active,sealed_ns=100+active,elapsed_ns=active,frames=3647)]
        logs=[dict(event='开始',slot=4248,rep=1,cid=gap.CID),dict(event='开始',slot=4249,rep=2,cid=gap.CID),
              dict(event='回读'),dict(event='归档对账'),
              dict(event='异常',error='两份原始控制、错误与等待日志不符',ns=active+120)]
        begin=dict(ns=active+700_000_000_000,wall=943.,boot='boot',token=gap.TOKEN,raw='raw')
        seal=dict(begin=begin,end_ns=begin['ns']+9_000_000_000,wall=952.,head=gap.HEAD,
                  inputs='inputs',archive='archive')
        pause=dict(origin='本机服务异常',ns=active+110)
        trace=trace_data()
        entry=dict(slot=4249,origin=gap.SOURCE,campaign=dict(kind='diagnostic',rep=2,cid=gap.CID),
                   manifest=gap.MANIFEST,result='result',archive='archive')
        safety=dict(entry=entry,token=gap.TOKEN,algorithm_changed=False,frames=3647,intervals=3646,
                    minimum={},violations={},unresolved=[],rejected_in_motion_ms=[])
        pos=dict(slot=4249,original=gap.TOKEN,kind='wait_missing_review',source=gap.SOURCE,frame_count=3647,
                 platform='证据不足',algorithm='证据不足',control_rejections=[],result_sha256='result',
                 wait_frames={'last_receive':182250},review_frames=trace['frames'],
                 archive_sha256='archive',seal=digest(seal),raw='raw',trace=digest(trace),safety=digest(safety))
        repair=dict(retry_slot=4255,original=gap.TOKEN,original_digest=digest(pos),trace=digest(trace),
                    safety=digest(safety))
        proof=dict(inputs='inputs',raw='raw',supplement_ns=9_000_000_000,seal=digest(seal),trace=digest(trace),
                   safety=digest(safety),position=digest(pos),repair=digest(repair),slot=4249,retry=4255,
                   source=gap.SOURCE,original=gap.TOKEN,active_ns=active)
        replay=dict(proof=digest(pos),token=gap.TOKEN,samples={'182300':{},'182250':{}},
                    mapping={'last':182300,'review.last':182300,'wait.last_receive':182250})
        files={'verified/seal-start-4249.json':begin,'verified/seal-4249.json':seal,'pause-request.json':pause,
               'replay-4249.json':replay,
               'next-stage.json':q,'safety-4249.json':safety,'repair-4249.json':repair,
               'wait-count-4249.json':trace,'position-4249.json':pos}
        def read(path):
            return files['verified/'+path.name if path.name.startswith('seal-') else path.name]
        args=(Path(gap.SOURCE),ticket,logs,
              dict(records=[None]*520,last_event='异常',recovery=proof,next_stage_digest=digest(q)),
              dict(recovery=proof,pause_request=pause,next=4255),cars,
              {4249:dict(manifest_sha256=gap.MANIFEST,result_digest='result',archive_digest='archive')},
              [dict(slot=4248,stop=None)])
        with patch.multiple(gap,TICKET=digest(ticket),LOG=digest(logs),read=read,
                            PINS={k:proof[k] for k in gap.PINS}):
            for key,bad in [('slot',4246),('retry',4250),('position','unauthorized'),('active_ns',0)]:
                with patch.dict(proof,{key:bad}), self.assertRaisesRegex(ValueError,'4249'):
                    gap.inspect(*args)
            with patch.dict(replay['mapping'],{'wait.last_receive':182300}),self.assertRaisesRegex(ValueError,'4249'):
                gap.inspect(*args)
            gap.inspect(*args)
        self.assertEqual(cars[-1]['elapsed_ns'],active+9_000_000_000)
        self.assertEqual(cars[-1]['initial_receipt_ns'],active+100)
        self.assertEqual(cars[-1]['sealed_ns'],seal['end_ns'])


if __name__ == '__main__':
    unittest.main()
