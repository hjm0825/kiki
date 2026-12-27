"""仅临时目录、虚拟预算和时间戳，不启动仿真或打开正式记录。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from formal import APPROVAL, BATCH, GIB, digest
import representative_budget as b
import representative_capacity_recovery as rec
import representative_guard as guard
import representative_wait_recovery as waits


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base=Path(temp.name).resolve()
        self.root=base/'S'
        self.out=self.root/'runs'/rec.SOURCE
        (self.out/'verified').mkdir(parents=True)
        self.evidence=base/'evidence'
        self.evidence.mkdir()
        self.path=self.root/'runs/Q28-R1-budget.jsonl'
        self.proof=self.evidence/rec.FILE
        def replace(module,key,value):
            p=patch.object(module,key,value)
            p.start()
            self.addCleanup(p.stop)
        replace(rec,'ROOT',self.root)
        replace(rec,'EVIDENCE',self.evidence)
        old=dict(point='收尾',source='previous',completed=339,used_ns=rec.BEFORE_NS-1,
                 bytes=6,allocated=dict.fromkeys(b.CLASSES,1))
        old_head=b.append(self.path,old,b.CHECKPOINT)
        grant=dict(batch=BATCH,stage_index=2,selection='selected',blocked_digest=digest([]),
                   scope_digest=digest(['selected']),total_hours=28,
                   anchor=dict(source='previous',budget=old_head,used_ns=old['used_ns']))
        for module in (b,rec,guard):
            replace(module,'TIME_APPROVAL',digest(grant))
        self.policy=dict(time_limit_ns=28*guard.HOUR_NS,time_approval=digest(grant))
        prior=dict(old,point='副本前',source='s-q11-ja4qo03i',used_ns=rec.BEFORE_NS,**self.policy)
        anchor=b.append(self.path,prior,old_head)
        self.ticket=dict(source=prior['source'],out=rec.SOURCE,wait_retry=4255,next=4255,
                         budget=anchor,checkpoint='previous-checkpoint',budget_format=2,
                         time_extension=grant,boot={'id':'boot'},preview_only=False,
                         approval=APPROVAL,stage_index=2,selection='selected',blocked=[],
                         scope=['selected'],used_ns=rec.BEFORE_NS)
        dispatch=dict(prior,point='派发前',source=rec.SOURCE,slot=4255,stop=None)
        head=b.append(self.path,dispatch,anchor)
        replace(rec,'HEAD',head)
        end=1000+rec.ACTIVE_NS
        self.log=[dict(event='派发预算',head=head,slot=4255,completed=339),dict(event='发车写盘检查'),
                  dict(event='开始',slot=4255,token=rec.TOKEN,ns=1000),
                  dict(event='回读',slot=4255,token=rec.TOKEN,ns=end-1),
                  dict(event='归档对账',ns=end),dict(event='异常',ns=end+1,wall=100.)]
        replace(rec,'TICKET',digest(self.ticket))
        replace(rec,'LOG',digest(self.log))
        self.seal=dict(head=head,inputs='inputs',begin=dict(ns=end+2,wall=101.,boot='boot',token=rec.TOKEN,raw='raw'),
                       end_ns=end+2+10**9,wall=102.)
        (self.out/'progress.jsonl').write_text(''.join(json.dumps(m)+'\n' for m in self.log))
        (self.out/'verified/seal-4255.json').write_text(json.dumps(self.seal))
        (self.out/'verified/seal-start-4255.json').write_text(json.dumps(self.seal['begin']))
        (self.out/'pause-request.json').write_text('{}')
        self.fault=SimpleNamespace(SOURCE=rec.SOURCE,SLOT=4255,RECORDS=521,TOKEN=rec.TOKEN,ORDER=(4255,),
                     HEAD=head,TICKET=rec.TICKET,LOG=rec.LOG,BEFORE_NS=rec.BEFORE_NS,ACTIVE_NS=rec.ACTIVE_NS,
                     EXTRA_NS=10**9,RAW='raw',INPUTS='inputs',SEAL=digest(self.seal),
                     CAPACITY_HEAD=None,CAPACITY_PROOF=None,elapsed=Mock(return_value=10**9),verified=Mock())
        p=patch.dict(waits.CASES,{rec.SOURCE:self.fault})
        p.start()
        self.addCleanup(p.stop)
        self.total=rec.BEFORE_NS+rec.ACTIVE_NS+10**9
        self.data=dict(dispatch,point='每十次',completed=340,used_ns=self.total,bytes=12,
                 allocated=dict.fromkeys(b.CLASSES,2),remaining_bytes=b.LIMIT-12,
                 required_bytes=GIB,free_bytes=100*GIB,shortage_bytes=0,disk_shortage_bytes=0,
                 forecast=dict(reference=dict(original=297,diagnostic=156,retest=68,long_samples=376),
                               by_category={'sample':dict(archived=340,remaining=114)},remaining=114,
                               peak_increment=GIB,projected_bytes=210*GIB,stress_bytes=220*GIB,
                               shortfall=10*GIB,stress_shortfall=20*GIB,warning=True))
        self.budget=SimpleNamespace(root=self.root,out=self.out,source=self.out,evidence=self.evidence,
                     path=self.path,ticket=self.ticket,last=head,previous=b.history(self.path,True)[-1]['data'],
                     check=Mock(return_value=self.data))
        self.original=self.path.read_bytes()

    def recover(self):
        return rec.recover_340(self.budget,self.ticket,self.fault)

    def pin(self):
        self.fault.CAPACITY_HEAD,self.fault.CAPACITY_PROOF=self.recover()

    def reconcile(self,closing=True):
        b.reconcile_budget(b.history(self.path,True),self.ticket,self.log,closing=closing,supplement=self.seal)

    def test_once_then_closing_and_later_history(self):
        self.pin()
        self.budget.check.assert_called_once_with('每十次',self.total,4255,save=False)
        self.assertTrue(self.path.read_bytes().startswith(self.original))
        self.assertEqual(len(b.history(self.path,True)),4)
        self.assertEqual(json.loads(self.proof.read_text())['used_ns'],self.total)
        self.reconcile()
        self.assertEqual(self.recover(),(self.fault.CAPACITY_HEAD,self.fault.CAPACITY_PROOF))
        self.assertEqual(len(b.history(self.path,True)),4)
        new=b.append(self.path,dict(self.data,point='收尾',slot=4256,stop='原判保留'),self.budget.last)
        b.append(self.path,dict(self.data,point='副本前'),new)
        self.reconcile(closing=False)
        with self.assertRaises(ValueError):
            self.recover()

    def test_no_forecast_or_pin_is_not_a_closed_case(self):
        with self.assertRaisesRegex(ValueError,'事后预测'):
            self.reconcile()
        self.recover()
        with self.assertRaisesRegex(ValueError,'独立凭证'):
            self.reconcile()
        with self.assertRaisesRegex(ValueError,'独立凭证'):
            self.recover()
        self.assertEqual(len(b.history(self.path,True)),4)

    def test_original_budget_is_immutable(self):
        self.assertEqual(rec.verified_dispatch(self.budget,self.ticket,self.fault)['completed'],339)
        self.ticket['next']=4249
        with self.assertRaises(ValueError):
            self.recover()
        self.assertEqual(self.path.read_bytes(),self.original)
        self.assertFalse(self.proof.exists())

    def test_forecast_rejects_wrong_source_changed_cost_and_shortage(self):
        for change in [dict(used_ns=self.total-10**9),dict(used_ns=rec.BEFORE_NS),dict(time_limit_ns=guard.BUDGET),
                       dict(source='old'),dict(completed=339),dict(slot=4256),dict(free_bytes=51*GIB-1),
                       dict(stop='已暂停'),dict(allocated=dict.fromkeys(b.CLASSES,0))]:
            self.budget.check.return_value=dict(self.data,**change)
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.recover()
        self.assertEqual(self.path.read_bytes(),self.original)
        self.assertFalse(self.proof.exists())

    def test_reject_200_gib_peak_and_time_limit_even_with_clean_stop_field(self):
        previous=self.budget.previous
        usage=b.LIMIT-GIB+1
        allocated=dict.fromkeys(b.CLASSES,2)
        allocated['copies']+=usage-sum(allocated.values())
        bad=dict(self.data,bytes=usage,allocated=allocated,remaining_bytes=b.LIMIT-usage)
        with self.assertRaises(ValueError):
            rec._forecast(self.ticket,previous,bad,self.total)
        limit=28*guard.HOUR_NS
        with self.assertRaises(ValueError):
            rec._forecast(self.ticket,previous,dict(self.data,used_ns=limit),limit)
        self.assertEqual(self.path.read_bytes(),self.original)

    def test_wrong_retest_or_count(self):
        altered=deepcopy(self.data)
        altered['forecast']['reference']['retest']=67
        self.budget.check.return_value=altered
        with self.assertRaisesRegex(ValueError,'补测数'):
            self.recover()
        self.assertEqual(self.path.read_bytes(),self.original)

    def test_pinned_proof_but_changed_seal_or_original_log(self):
        self.pin()
        chain=b.history(self.path,True)[-2:]
        for log,seal in [(self.log[:-1],self.seal),(self.log,dict(self.seal,head=self.fault.CAPACITY_HEAD)),
                         (self.log,dict(self.seal,end_ns=self.seal['end_ns']+1))]:
            with self.assertRaises(ValueError):
                rec.verify_forecast_340(self.ticket,log,chain,seal,self.fault)
        saved=json.loads(self.proof.read_text())
        self.proof.write_text(json.dumps(dict(saved,used_ns=self.total-1)))
        with self.assertRaisesRegex(ValueError,'独立凭证'):
            self.reconcile()

    def test_reject_later_close_with_different_usage(self):
        self.pin()
        b.append(self.path,dict(self.data,point='收尾',used_ns=self.total+1),self.budget.last)
        with self.assertRaisesRegex(ValueError,'收尾'):
            self.reconcile(closing=False)

    def test_interrupted_append_cannot_duplicate_forecast(self):
        self.pin()
        self.proof.rename(self.evidence/'missing')
        with self.assertRaises((ValueError,FileNotFoundError)):
            self.recover()
        self.assertEqual(len(b.history(self.path,True)),4)

    def test_previous_wait_stop_keeps_unmodified_dispatch_head(self):
        ticket=dict(source='prior',out='legacy-wait',budget='base',used_ns=5,budget_format=2)
        log=[dict(event='派发预算',slot=4249,completed=338,head='d'),
             dict(event='开始',slot=4249),dict(event='异常')]
        supplement=dict(head='d')
        previous=SimpleNamespace(HEAD='d',TICKET=digest(ticket),LOG=digest(log),SEAL=digest(supplement),
                                 ORDER=(4249,),RECORDS=520,BEFORE_NS=5)
        chain=[dict(hash='base',data=dict(point='副本前',source='prior',used_ns=5,completed=338)),
               dict(hash='d',data=dict(point='派发前',source=ticket['out'],used_ns=5,completed=338,slot=4249))]
        with patch.dict(waits.CASES,{ticket['out']:previous}):
            b.reconcile_budget(chain,ticket,log,closing=True,supplement=supplement)
            chain.append(dict(hash='illegal',data=dict(point='每十次',source=ticket['out'],completed=339)))
            with self.assertRaises(ValueError):
                b.reconcile_budget(chain,ticket,log,closing=True,supplement=supplement)

    def test_only_210_verifier_for_older_forecast(self):
        import representative_renewal as renewal
        source=renewal.CUT_IN_RETRY.SOURCE
        ticket=dict(source='prior',out=source,budget='base',used_ns=5,budget_format=2)
        chain=[dict(hash='base',data=dict(point='副本前',source='prior',used_ns=5,completed=206))]
        log=[]
        slots=[4182,4183,2741,4184]
        for count,n in enumerate(slots,206):
            chain.append(dict(hash=str(n),data=dict(point='派发前',source=source,completed=count,slot=n)))
            log.extend([dict(event='派发预算',head=str(n),completed=count,slot=n),dict(event='开始',slot=n)])
        log.append(dict(event='异常'))
        chain.append(dict(hash='210',data=dict(point='每十次',source=source,completed=210)))
        previous=SimpleNamespace(TICKET=digest(ticket),LOG=digest(log),records=391,STARTS=slots,HEAD='210')
        with patch.dict(renewal.CASES,{source:previous}), patch.object(renewal,'verify_forecast_210') as verify:
            b.reconcile_budget(chain,ticket,log,closing=True)
            verify.assert_called_once_with(ticket,log,chain[1:])


if __name__=='__main__':
    unittest.main()
