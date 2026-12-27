"""纯内存反例。审计异常证据与认定一次正式实测有效必须分离。"""
from copy import deepcopy
import unittest

import wait_order_trace as o
from wait_terminal_review import align


def record(seq,t,**fields):
    return dict(sequence=seq,monotonic_ns=seq*100,frame_ms=t,**fields)


def pair():
    return ([(0,None),(4,0),(4,1)],
            [record(1,0,code=0),record(4,50,code=4),record(8,50,code=4)],
            [record(2,50,branch_index=0),record(5,50,branch_index=1)],
            {o.CODE:800.,o.WAIT:600.})


def paused():
    rows=[]
    hold=2_001_580_338
    for t in range(0,41901,50):
        clock=1000000*(t+50)+(hold if t>40900 else 0)
        rows.append(dict(ms=t,stamp=clock,speed=float(t<39850),x=184,y=510,
                         due=40850 if t>=40850 else None,accepted=not 40950<=t<=41100,
                         age=dict(wall_only_expired=t in (40950,41000),confirming_renewal=t in (41050,41100)),
                         brake=1,sequence=851,reason='control_not_allowed' if 40950<=t<=41100 else 'accepted'))
    start=rows[40900//50]['stamp']+1000
    end=start+hold
    def frame(t):
        return dict(ms=t,due=40850,stamp=rows[t//50]['stamp'],speed=0.)
    claim=dict(token=o.TOKEN,cid=o.CID,status='resumed',resume=dict(token=o.TOKEN,phase='running'),
               begin_ns=start,end_ns=end,request=frame(40850),frozen=frame(40900),request_ns=start-5000)
    waits=[dict(stamp_ms=40800,monotonic_ns=start-2000)]
    waits.extend(dict(stamp_ms=40900,frame_ms=40900 if not i else 41450,
                      monotonic_ns=start-1500 if not i else end+i) for i in range(22))
    waits.append(dict(stamp_ms=40950,monotonic_ns=end+50))
    return rows,[dict(monotonic_ns=end+60)],waits,claim


class TestOrder3801(unittest.TestCase):
    def test_disjoint_same_frame_wait_first_remains_ineligible(self):
        cycles,errors,waits,since=pair()
        q=o.order(cycles,errors,waits,since)
        self.assertEqual(q,dict(wait_first=2,same_frame=2,min_ns=200,max_ns=300,monitor_since_ms=since))
        with self.assertRaises(ValueError):
            align(cycles,[(o.CODE,0,1,100),(o.WAIT,0,2,200),(o.CODE,4,4,400),
                          (o.WAIT,1,5,500),(o.CODE,4,8,800)])

    def test_loss_wrong_order_or_crossed_frame(self):
        for mut in (lambda a:a[1].pop(),lambda a:a[2].pop(),lambda a:a[2].append(a[2][-1]),
                    lambda a:a[2].reverse(),lambda a:a[1][1].update(code=0),
                    lambda a:a[2][1].update(branch_index=0),lambda a:a[2][0].update(frame_ms=0),
                    lambda a:a[2][0].update(sequence=4),lambda a:a[2][1].update(monotonic_ns=400),
                    lambda a:a[2][0].update(monotonic_ns=401)):
            inputs=pair()
            mut(inputs)
            with self.subTest(line=mut.__code__.co_firstlineno),self.assertRaises(ValueError):
                o.order(*inputs)

    def test_frozen_stamp_does_not_imply_frozen_receipt(self):
        inputs=paused()
        freeze,marks=o.pause_detail(*inputs)
        self.assertFalse(freeze['received_during_hold'])
        self.assertEqual((len(freeze['at_hold']),marks['freeze_resumed']),(22,40950))
        for mut in (lambda a:a[3].update(end_ns=a[3]['end_ns']-10_000_000),
                    lambda a:a[1][0].update(monotonic_ns=a[3]['begin_ns']),
                    lambda a:a[2][1].update(monotonic_ns=a[3]['end_ns']-1),
                    lambda a:a[2].pop(4),lambda a:a[3]['frozen'].update(ms=40950),
                    lambda a:a[0][818].update(speed=.2),lambda a:a[0][819].update(accepted=True),
                    lambda a:a[0][820]['age'].update(wall_only_expired=False),
                    lambda a:a[0][822].update(reason='accepted'),
                    lambda a:a[0][823].update(sequence=0)):
            values=paused()
            mut(values)
            with self.subTest(line=mut.__code__.co_firstlineno),self.assertRaises(ValueError):
                o.pause_detail(*values)

    def test_journal_window_is_not_the_full_monitor_range(self):
        log=[dict(event='发车写盘检查',ok=True,ns=10,wall=.001),dict(event='开始',ns=20,wall=.001,slot=3801,token=o.TOKEN),
             dict(event='回读',ns=1000,token=o.TOKEN),dict(event='归档对账'),dict(event='异常',error='等待回调早于错误码')]
        limits=dict(last_before_ns=999000,first_after_ns=1001200)
        self.assertEqual(o.dispatch_bounds(log,100,limits),[1000080,1000090])
        for args in [(log,dict(limits,first_after_ns=1001090)),(log,dict(limits,last_before_ns=999080)),
                     (log+[log[1]],limits),(log[:-1],limits)]:
            with self.assertRaises(ValueError):
                o.dispatch_bounds(args[0],100,args[1])

    def test_report_does_not_upgrade_or_relabel_unobserved_callback(self):
        waiting=dict(missing_callbacks=dict(errors=0,waiting=0),after_end=dict(waiting=1),
                     order=dict(same_frame=1444),clock_samples=4453)
        report=dict(slot=3801,token=o.TOKEN,admissible=False,algorithm_changed=False,signed_off=False,
                    frame_count=3647,marks=dict(freeze_due=40850),clock_pause=dict(elapsed_ns=2001580338),
                    waiting=waiting,stopped=dict(start=40850,calls=1435))
        trace=dict(triggered=None,business_metrics={},drift=False,count=3647,sweep=dict(frames=3647),
                   frames=dict(last=182300,freeze_due=40850),details=dict(clock_pause=report['clock_pause'],
                   waiting=dict(waiting,stopped=[report['stopped']])))
        o.check_trace(report,trace)
        for mut in (lambda q:q.update(triggered=False),lambda q:q.update(business_metrics={'wait':0}),
                    lambda q:q['details']['waiting']['missing_callbacks'].update(waiting=False),
                    lambda q:q['details']['waiting'].update(after_frame={'after_calls':1}),
                    lambda q:q['details']['waiting'].update(unread_before_end={}),
                    lambda q:q['details']['waiting']['order'].update(same_frame=1443),
                    lambda q:q['details']['clock_pause'].update(elapsed_ns=0),
                    lambda q:q['details']['waiting']['stopped'][0].update(calls=1444)):
            bad=deepcopy(trace)
            mut(bad)
            with self.assertRaises(ValueError):
                o.check_trace(report,bad)


if __name__=='__main__':
    unittest.main()
