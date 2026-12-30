"""Negative and lifecycle checks for the engineering-only request journal."""
from pathlib import Path
import json
import tempfile
import unittest

from .interactive import Commands,submit,receipt


class Actions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix='p2-product-probe-')
        self.addCleanup(tmp.cleanup)
        self.state=Path(tmp.name)
        self.token='3'*32
        for key in ('in','out'):
            (self.state/'interactive'/key).mkdir(parents=True)
        (self.state/'active.json').write_text(json.dumps(dict(token=self.token)))
        self.plan=dict(acceptance=False,interactive=True,versions=dict(planning=dict(frozen=False)),cases=[{}])
        self.save()
        self.q=Commands(self.state,self.token)

    def save(self):
        (self.state/'freeze.json').write_text(json.dumps(self.plan))

    def request(self,action='pause',key='6',**kw):
        d=dict(request_id=key*32,run_id=self.token,at_ms=50,action=action,ego='Ego_001',payload={})
        return dict(d,**kw)

    def test_restrictions(self):
        for extra in (dict(run_id='2'*32),dict(ego='Ego_002'),dict(payload={'token':1}),
                      dict(request_id='../other'),dict(at_ms=True),dict(action='unknown')):
            with self.assertRaises(ValueError):
                submit(self.state,self.request(**extra))
        self.plan.update(acceptance=True)
        self.save()
        with self.assertRaises(ValueError):
            submit(self.state,self.request())

    def test_once(self):
        req=self.request()
        self.assertEqual('pending',submit(self.state,req)['status'])
        self.assertIsNone(receipt(self.state,req['request_id']))
        with self.assertRaises(ValueError):
            submit(self.state,req)
        self.assertEqual(self.q.take(100)[0]['command'],'pause')
        def observe(ms,phase,stopped):
            ctx={'task':self.token}
            d=dict(permission=dict(phase=phase,grant=3,move=False,context=ctx),
                   event_results=[dict(ok=True,reason='revoked')])
            r=dict(accepted=True,stopped=stopped,grant=3,header=dict(context=ctx,stamp_ms=ms))
            self.q.observe(ms,d,dict(throttle=0,brake=1,receipt=r),'')
            return receipt(self.state,req['request_id'])['status']
        self.assertEqual(observe(100,'stopping',False),'accepted')
        self.assertFalse(self.q.take(150))
        self.assertEqual(observe(150,'held',False),'accepted')
        self.assertFalse(self.q.take(200))
        self.assertEqual(observe(200,'held',True),'applied')

    def test_stale_and_priority(self):
        submit(self.state,self.request())
        submit(self.state,self.request('cancel','7'))
        self.assertEqual(self.q.take(100)[0]['command'],'cancel')
        self.assertEqual(receipt(self.state,'6'*32)['status'],'rejected')
        submit(self.state,self.request('resume','9'))
        self.assertFalse(self.q.take(600))
        self.assertEqual(receipt(self.state,'9'*32)['status'],'rejected')
