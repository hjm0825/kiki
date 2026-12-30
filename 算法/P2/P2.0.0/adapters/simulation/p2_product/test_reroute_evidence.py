"""Mutation checks for operator clearance and actual search attempts."""
from copy import deepcopy
import unittest
from .test_evidence_mutations import frame
from .verdict_recovery import Verdict, stopped, propelling
from .verdict_reroute import clearance, search_fault


class ClosureEvidence(unittest.TestCase):
    def setUp(self):
        self.frames=[frame(t,dict(task='T',route=1,segment=1,epoch=7))
                     for t in range(0,2151,50)]
        self.active=dict(id='occurrence',evidence='1073741850')
        for f in self.frames:
            t=f['sim_ms']
            f.update(objects=[],world={'results':[]})
            p=f['p2']
            p['input']['observations']=dict(complete=True,objects=[],
                header=dict(context=p['context'],source='perception',stamp_ms=t,expires_ms=t+50))
            p['decision'].update(validation={'ok':True},trajectory={'reason':'route'})
            p['decision']['product']=dict(commit=3,lp=dict(accepted=True,block=''),
                ld=dict(valid=True,stop=False,source_ns=t*1000000),
                guard=dict(valid=True,stop=False),reroute=dict(active=[self.active],locked=False,pending=None))
        self.report=dict(registered_ms=0,selected='occurrence',states=[])
        self.case=dict(category='S08',clause='Q26.7',objects=[dict(command={'id':26})],
                       condition=dict(params={'situation':'障碍已移除'}))

    def action(self,op,kind,reason,end=50,attempts=()):
        cmd=dict(op=op,id='test1',source_ms=50,value=kind,actor='S.Q26.scenario',closure_id='occurrence')
        self.frames[1]['p2']['input']['scene']['reroute']=deepcopy(cmd)
        current=self.frames[end//50]['p2']['decision']['product']['reroute']
        ack=dict(op=op,id=cmd['id'],source_ms=end,reason=reason,status='applied',
             evidence=dict(active=current['active'],attempts=list(attempts),commit=3,
                           route=1,locked=current['locked']))
        current['ack']=ack
        self.report['states'].extend([dict(kind='sent',command=cmd,ms=50),dict(kind='ack',ack=ack,ms=end)])
        return ack

    def test_recheck_and_fresh_empty_window(self):
        for f in self.frames[1:]:
            f['p2']['decision']['product']['reroute']['active']=[]
            if f['sim_ms']>=550:
                f['p2']['control'].update(brake=0.,throttle=.1)
                f['speed']=.2 if f['sim_ms']>550 else 0.
        self.action('clear','障碍已移除','cleared_by_operator_recheck_path')
        physical=dict(command=dict(id=26,op='remove'),effective_ms=50,scene_epoch=7,error='')
        self.frames[1]['world']['results'].append(physical)
        self.report['states'].append(dict(kind='physical',ms=50,reply=physical))
        self.report.update(clear_ms=50,sensor_missing_ms=50,operator_clear_ms=50)
        def check():
            v=Verdict(self.case,self.frames,{},dict(arrived=True))
            return clearance(v,self.report,stopped,propelling),v.issues
        self.assertEqual(check(),(550,[]))
        self.frames[4]['p2']['input']['observations']['header']['stamp_ms']-=50
        self.assertIsNone(check()[0])
        self.frames[4]['p2']['input']['observations']['header']['stamp_ms']+=50
        self.frames[11]['p2']['decision']['product']['guard']['stop']=True
        self.assertEqual(check()[1][0]['kind'],'安全违规')
        self.frames[11]['p2']['decision']['product']['guard']['stop']=False
        self.frames[1]['world']['results'].clear()
        self.assertEqual(check()[1][0]['kind'],'缺证')

    def test_retries_bind_failure_type_expiry_and_lock(self):
        k='恢复预算耗尽'
        self.case.update(clause='Q26.9',condition={'params':{'fault':k}})
        for f in self.frames[41:]:
            f['p2']['decision']['product']['reroute']['locked']=True
        ack=self.action('fault',k,'search_budget_exhausted_locked',2050,
                        ['test1/'+str(i)+'/search_budget_exhausted' for i in range(1,4)])
        def check():
            v=Verdict(self.case,self.frames,{},dict(arrived=False))
            search_fault(v,self.report,stopped)
            return v.issues
        self.assertEqual(check(),[])
        self.frames[-1]['p2']['decision']['product']['reroute']['locked']=False
        self.assertEqual(check()[0]['kind'],'安全违规')
        self.frames[-1]['p2']['decision']['product']['reroute']['locked']=True
        ack['evidence']['attempts'][1]='test1/2/unreachable:B'
        self.assertEqual(check()[0]['kind'],'失败')
        self.frames[1]['p2']['input']['scene']['reroute']['closure_id']='stale'
        self.assertEqual(check()[0]['kind'],'缺证')

    def test_unapproved_commit_does_not_prove_authorized_commit_failure(self):
        k='候选提交失败'
        self.case.update(clause='Q26.9',condition={'params':{'fault':k}})
        self.action('fault',k,'unapproved_commit_refused',50,['test1/1/not_prepared_or_approved'])
        v=Verdict(self.case,self.frames,{},dict(arrived=False))
        search_fault(v,self.report,stopped)
        self.assertEqual(v.issues[0]['kind'],'未触发')
        self.assertNotIn('实际故障处置完成',v.events)

    def test_search_failure_cannot_prove_commit_refusal(self):
        k='候选提交失败'
        self.case.update(clause='Q26.9',condition={'params':{'fault':k}})
        self.action('fault',k,'no_candidate_for_commit')['status']='rejected'
        v=Verdict(self.case,self.frames,{},dict(arrived=False))
        search_fault(v,self.report,stopped)
        self.assertEqual(v.issues[0]['kind'],'未触发')
