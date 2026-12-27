"""仅在内存构造停派与新补测关系。独立原件报告来自测试夹具，绝不打开批次库。"""
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import wait_pause_review as w
from test_wait_order_trace_4265 import trace_fixture
from test_wait_pause_review import closed_group


def fixture():
    report,trace=trace_fixture()
    entries,records=closed_group()
    entry=entries[-1]
    result=entry['result']
    result.update(run_id=w.INCIDENT_TOKEN,platform='证据不足',algorithm='证据不足',triggered=None,
                  halt='复核发生异常，导航错误码或等待到达顺序不符',last_ms=182250,frame_count=3646)
    proof=dict(slot=4265,original=w.INCIDENT_TOKEN,source=w.INCIDENT_SOURCE,platform='证据不足',algorithm='证据不足',
               kind='wait_interleave_review',result_sha256=w.digest(result),archive_sha256='archive',
               review_frames=trace['frames'],trace=w.digest(trace),frame_count=3646)
    campaign=dict(slot=4265,kind='retest',rep=1,cid=w.CID,versions=dict(planning='P1.0.0',control='C1.0.0'))
    link=dict(slot=4265,origin=w.INCIDENT_SOURCE,campaign=campaign,archive='archive',
              manifest=report['manifest'],result=w.digest(result))
    replay=dict(entry=link,proof=w.digest(proof),token=w.INCIDENT_TOKEN,platform='证据不足',algorithm='证据不足')
    rec=records[4265]
    rec.update(slot=4265,source=w.INCIDENT_SOURCE,token=w.INCIDENT_TOKEN,manifest_sha256=report['manifest'],
               archive_digest='archive',result_digest=w.digest(result),replay=w.digest(replay))
    ck=dict(recovery=dict(source=w.INCIDENT_SOURCE,slot=4265,original=w.INCIDENT_TOKEN,retry=4266,
                          trace=w.digest(trace)),repair_links=[dict(original=3801,retry=4265)])
    return entries,records,ck,(report,trace,proof,replay)


def new_job(slot,entries,records):
    if slot==4266:
        e=dict(slot=4266,kind='retest',rep=2,parent=4265,result=None)
        entries.append(e)
    else:
        e=next(row for row in entries if row['slot']==slot)
    result=dict(condition=w.CID,run_id='new'+str(slot),executed=True,locked=True,audit='verified',
                platform='通过',algorithm='失败',triggered=True)
    e['result']=result
    records[slot]=dict(kind=e['kind'],source='s-q11-future',token=result['run_id'],result_digest=w.digest(result))


class PauseIncidentTests(TestCase):
    def setUp(self):
        self.entries,self.records,self.ck,self.proofs=fixture()
        self.root=NS(name=w.INCIDENT_SOURCE)
        def incident(root,entry,record):
            return w.stopped_4265(entry,record,*self.proofs)
        p=patch.multiple(w,PARENT_RESULT=self.records[3801]['result_digest'],
                         INCIDENT_RESULT=self.records[4265]['result_digest'],
                         INCIDENT_TRACE=w.digest(self.proofs[1]),incident=incident)
        p.start()
        self.addCleanup(p.stop)

    def split(self):
        jobs,doc=w.split_closed(self.root,self.ck,self.entries,self.records)
        doc.update(runs=[],unresolved=[],signed_off=False)
        return jobs,doc

    def stage(self):
        self.root.name='s-q11-future'
        self.ck['repair_links'].append(dict(original=4265,retry=4266))
        new_job(4266,self.entries,self.records)

    def test_no_real_4266_in_old_database(self):
        for partial in (False,True):
            jobs,doc=self.split()
            self.assertEqual(jobs,[])
            self.assertEqual(doc['pending'],sorted(w.DIAGNOSTICS))
            self.assertEqual(doc['retry'],dict(slot=4266,parent=4265,registered=False,executed=False))
            self.assertEqual([q['slot'] for q in doc['prior']],[3799,3800,3801])
            self.assertEqual(doc['stopped'][0]['slot'],4265)
            self.assertFalse(doc['stopped'][0]['admissible'])
            w.select_jobs(jobs,doc,partial,None)
            self.assertEqual(w.finish(doc),int(not partial))
            self.assertFalse(doc['complete'])
            self.assertEqual(doc['runs'],[])

    def test_old_database_cannot_be_given_projected_retry(self):
        self.stage()
        self.root.name=w.INCIDENT_SOURCE
        with self.assertRaises(ValueError):
            self.split()
        self.root.name='s-q11-future'
        self.ck['repair_links'].pop()
        with self.assertRaises(ValueError):
            self.split()

    def test_independent_and_original_bindings(self):
        entry=self.entries[-1]
        record=self.records[4265]
        for change in (lambda e,r,i,t,p,x:r.update(token='bad'),
                       lambda e,r,i,t,p,x:e.update(parent=3799),
                       lambda e,r,i,t,p,x:e['result'].update(triggered=False),
                       lambda e,r,i,t,p,x:e['result'].update(platform='通过'),
                       lambda e,r,i,t,p,x:e['result'].update(halt='等待回调早于错误码'),
                       lambda e,r,i,t,p,x:r.update(manifest_sha256='different'),
                       lambda e,r,i,t,p,x:i.update(signed_off=True),
                       lambda e,r,i,t,p,x:t['details']['waiting']['order'].update(wait_first=6),
                       lambda e,r,i,t,p,x:p.update(kind='wait_order_review'),
                       lambda e,r,i,t,p,x:p.update(trace='bad'),
                       lambda e,r,i,t,p,x:x['entry']['campaign'].update(rep=2),
                       lambda e,r,i,t,p,x:x['entry'].update(origin='other')):
            args=deepcopy((entry,record,*self.proofs))
            change(*args)
            with self.assertRaises(ValueError):
                w.stopped_4265(*args)

    def test_registered_but_not_dispatched_is_pending(self):
        self.stage()
        self.entries[-1]['result']=None
        self.records.pop(4266)
        jobs,doc=self.split()
        self.assertEqual(doc['retry'],dict(slot=4266,parent=4265,registered=True,executed=False))
        self.assertIn(4266,doc['pending'])
        self.assertEqual(jobs,[])

    def test_subset_separate_from_full_even_when_all_selected(self):
        self.stage()
        new_job(4258,self.entries,self.records)
        jobs,doc=self.split()
        selected=w.select_jobs(jobs,doc,True,[4266])
        self.assertEqual([e['slot'] for e,r in selected],[4266])
        self.assertEqual(doc['not_reviewed'],[4258])
        doc['runs']=[dict(slot=4266)]
        self.assertEqual(w.finish(doc),0)
        self.assertFalse(doc['complete'])
        for n in w.DIAGNOSTICS-{4258}:
            new_job(n,self.entries,self.records)
        for partial,slots in ((True,None),(True,sorted(w.DIAGNOSTICS|{4266})),(False,None)):
            jobs,doc=self.split()
            chosen=w.select_jobs(jobs,doc,partial,slots)
            doc['runs']=[dict(slot=e['slot']) for e,r in chosen]
            self.assertEqual(w.finish(doc),0)
            self.assertIs(doc['complete'],not partial)
            self.assertFalse(doc['signed_off'])
            doc['unresolved']=[doc['runs'].pop()]
            self.assertEqual(w.finish(doc),1)
            self.assertFalse(doc['complete'])

    def test_invalid_scope_or_source(self):
        self.stage()
        jobs,doc=self.split()
        for partial,slots in ((False,[4266]),(True,[4265]),(True,[4258]),(True,[4266,4266])):
            with self.assertRaises(ValueError):
                w.select_jobs(jobs,doc,partial,slots)
        w.select_jobs(jobs,doc,True,[4266])
        with self.assertRaises(ValueError):
            w.finish(doc)
        self.records[4266]['source']=w.INCIDENT_SOURCE
        with self.assertRaises(ValueError):
            self.split()
        self.records[4266]['source']='s-q11-future'
        self.entries[-1]['rep']=1
        with self.assertRaises(ValueError):
            self.split()
