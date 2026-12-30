"""Rejection and isolation checks only. These fixtures are not driving evidence."""

from pathlib import Path
from unittest import TestCase

from product.diagnose import available
from product.live import S
from product.trace import Trace


ID = '1'*32
REQ = '2'*32
CTX = dict(task=ID, ego='Ego_001')


def frame(ms, **product):
    return dict(sim_ms=ms,p2=dict(context=CTX,product=product))


class MarkerBinding(TestCase):
    def test_future_unknown_and_repeated_faults(self):
        trace=Trace(ID)
        fault=dict(id='e1',level=4,state='latched',source_ms=100)
        trace.observe(frame(50,fault=fault))
        trace.observe(frame(100,fault=fault))
        trace.observe(frame(150,fault=dict(fault,source_ms=150)))
        trace.observe(frame(200,fault=dict(fault,source_ms=200,level=3)))
        trace.observe(frame(250,fault=dict(fault,level=True)))
        self.assertEqual([(r['ms'],r['fault']['level']) for r in trace.rows],[(100,4),(200,3)])

    def test_no_wrong_run_or_timestamp_claims(self):
        trace=Trace(ID)
        receipt=dict(run_id=ID,request_id=REQ,source_ms=200,status='accepted',action='pause')
        for changed in ({'request_id':''}, {'run_id':'4'*32}, {'source_ms':100}, {'action':'reset'}):
            trace.observe(frame(200,ui_receipts=[dict(receipt,**changed)]))
        self.assertFalse(trace.rows)
        body=dict(run_id=ID,request_id=REQ,ego=CTX['ego'],at_ms=50)
        trace.observe(frame(200,ui_request=body,ui_receipts=[receipt]))
        self.assertIsNone(trace.rows[-1]['request'])
        trace.observe(frame(250,ui_request=dict(body,action='pause')))
        trace.observe(frame(350,ui_receipts=[dict(receipt,source_ms=350,status='applied')]))
        self.assertIsNone(trace.rows[-1]['request'])

    def test_rejected_control_never_invents_later_application(self):
        head=dict(context=CTX,instance=ID,stamp_ms=100)
        for wrong in (dict(head,instance='3'*32),dict(head,stamp_ms=150),head):
            trace=Trace(ID)
            f=frame(100)
            f['p2']['control']=dict(receipt=dict(accepted=False,header=wrong))
            trace.observe(f)
            trace.observe(frame(200))
            self.assertEqual([r['kind'] for r in trace.rows],['refused'] if wrong==head else [])

    def test_event_ack_requires_same_slot_time_id_and_reason(self):
        event=dict(id='P3943/exit_module',source_ms=50,state='applied',reason='lp_restarted_held')
        ack=dict(id=event['id'],source_ms=50,status='applied',reason=event['reason'])
        for slot,events,change in [(3943,[event],{}),(3934,[event],{}),(3943,[event,event],{}),
                (3943,[event],dict(source_ms=100)),(3943,[event],dict(reason='other')),
                (3943,[event],dict(status='rejected')),(3943,[],{}),(3943,[None],{})]:
            with self.subTest(slot=slot,events=events,change=change):
                trace=Trace(ID,slot)
                trace.observe(frame(50,events=events,incident=dict(source_ms=50,ack=dict(ack,**change))))
                self.assertEqual(bool(trace.rows),slot==3943 and events==[event] and not change)

    def test_no_clock_inference_from_hold_or_wrong_interval(self):
        event=dict(id='P3799/wait',source_ms=50,state='applied',reason='simulation_clock_freeze_verified')
        freeze=dict(before_ns=0,after_ns=0,wall_ns=2000000001)
        for change in [{},{'after_ns':25},{'wall_ns':0},{'wall_ns':True},{'before_ns':100000000,'after_ns':100000000}]:
            trace=Trace(ID,3799)
            ack=dict(id=event['id'],source_ms=50,status='applied',reason=event['reason'],
                     op='wait',evidence=dict(freeze=dict(freeze,**change)))
            trace.observe(frame(0,reroute=dict(state='held')))
            trace.observe(frame(50,events=[event],reroute=dict(source_ms=50,ack=ack)))
            self.assertEqual(len(trace.rows),1)
            self.assertEqual('freeze' in trace.rows[0],not change)

    def test_supervisor_ack_never_becomes_operator_action(self):
        event=dict(id='supervisor:432',source_ms=50,state='accepted',reason='resumed')
        trace=Trace(ID,3799)
        for ms in [0,50,100]:
            trace.observe(frame(ms,events=[event]))
        self.assertEqual([(r['kind'],r['ms']) for r in trace.rows],[('supervision',50)])

    def test_rejected_resume_is_not_recovery(self):
        trace=Trace(ID,3799)
        approval=dict(id='supervisor:432',source_ms=50,state='rejected',reason='resumed')
        trigger=dict(id='P3799/choose',source_ms=50,state='rejected',reason='customer_resumed')
        reply=dict(id=trigger['id'],source_ms=50,status='rejected',reason=trigger['reason'])
        trace.observe(frame(50,events=[approval,trigger],incident=dict(source_ms=50,ack=reply)))
        self.assertEqual([r['label'] for r in trace.rows],['专项处置 · 已拒绝','导航权限 · 拒绝恢复'])
        self.assertEqual([r['event'] for r in trace.rows],[trigger,approval])

    def test_diagnostics_scope(self):
        self.assertTrue(available(S/'runs/p2-product-probe-aaa'))
        for path in (None,Path('/tmp/p2-product-probe-aaa'),S/'runs/p2-product-batch-a',
                     S/'runs/p2-mvp-a',S/'runs/p2-product-probe-a/other'):
            self.assertFalse(available(path))
