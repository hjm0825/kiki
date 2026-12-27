"""只用内存样本验证触发、补测、未执行和待查路径。"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch
import sys

import critical_review as c
import recovery_review as a
from acceptance_review import critical_coverage
from test_recovery_review import row, lp, link_rows, link_details


def scenario(first,hit=False,expired=False):
    token='run'
    if first==3943:
        key='lp_restart'
        token='token'
        if hit:
            rows,d=lp()
        else:
            rows=[row(0,x=188.,process=dict(phase='armed',receipt=None))]
            d=dict(events={},trajectory={},confirmation=False)
        marks,e=a.restart(rows,token,d)
    elif first==3973:
        key='emergency'
        rows=[row(t,x=(190. if hit else 189.),button=int(hit),button_sequence=1+t//50) for t in range(0,1050,50)]
        d=dict(lp={},samples=len(rows) if hit else 0)
        if hit:
            d['lp']['callback']=dict(text='e_stop=true, raw_data=0x1',line=5)
            reply=dict(request=dict(task='run/1',navigation='continue',scene_epoch=1),sent_ms=None,
                       error='导航请求目标已失效' if expired else '本任务没有可解除的导航暂停请求')
            rows[-1]['ordinary']=reply
            d.update(attempt=reply,forwarded=False)
        marks,e=a.emergency(rows,d)
    else:
        key='control_loss'
        rows,d=link_rows(),link_details()
        if not hit:
            rows=rows[:4]
            d=dict(channel=a.CMD,gate_ms=500,lp={},cut_samples=0,timeout_samples=0)
        marks,e=a.interrupted(rows,d)
    if first in (3943,3973):
        top=max(rows,key=lambda r:r['x'])
        e['furthest']=dict(x=top['x'],ms=top['ms'])
    triggered=a.triggered(first,marks,e)
    review=dict(triggered=triggered,frames=marks,business_metrics={},details={key:d,'stops':[]})
    r=dict(platform='通过',algorithm='证据不足' if triggered else '未触发',triggered=triggered,
           review=review,frame_count=len(rows),last_ms=rows[-1]['ms'])
    rec=dict(token=token,source='unit',result_digest=c.digest(r))
    q=dict(first=first,slot=first,token=token,source='unit',platform=r['platform'],algorithm=r['algorithm'],
           result=rec['result_digest'],frames=len(rows),triggered=triggered,marks=deepcopy(marks),
           samples={k:deepcopy(rows[t//50]) for k,t in marks.items()},metrics={},wrong=[],stops=[],evidence=deepcopy(e))
    return first,first,r,rec,q


def synthetic_frame(t,commands):
    cmd=[]
    check=[]
    for task,seq,used in commands:
        payload=NS(task_id=task,scene_epoch=1,sequence=seq,brake=1.,throttle=0.)
        cmd.append(dict(source='S.rx',message=payload,sdk_ms=t,observed_sdk_ms=t))
        check.append([seq,used])
    return dict(sim_ms=t,sdk_ms=t,x=189.,y=370.,speed=0.,plan_valid=False,plan_ms=None,
                outputs=dict(applied_task='run/1'),navigation=dict(task='run/1',requested=None,commands=[]),
                world=dict(token='run',epoch=1),wire={a.CMD:cmd,a.BUTTON:[
                    dict(source='S.tx',message=NS(data=0),sequence=5,observed_sdk_ms=t)]},
                control_link=dict(callbacks=check,gate_timeout_ms=None),
                control=dict(accepted=False,brake=1.,throttle=0.,sequence=0,
                             reason='startup',source_ms=None,lease_age={}))


def unpack(first,frames):
    run=NS(run_id='run',manifest=dict(frame_count=len(frames)),frames=lambda channels:iter(frames))
    with patch.dict(sys.modules,{'pilot_readback':NS(decode=lambda w:w['message'])}):
        return a.unpack(first,run)[0]


class S09Faults(TestCase):
    def test_unreached_does_not_fabricate_recovery_or_button(self):
        for f in (3943,3973,4021):
            with self.subTest(f):
                args=scenario(f)
                out=c.fault_observation(*args)
                self.assertFalse(out['triggered'] or out['marks'])
                self.assertIn('原判触发 0 次',c.facts(f,[dict(observation=out)]))
                self.assertIsNone(c.fault_observation(f,f,None,args[-2],args[-1]))
                for key,bad in [('result','stale'),('triggered',0),('token','other')]:
                    with self.assertRaises(ValueError):
                        c.fault_observation(*args[:-1],dict(args[-1],**{key:bad}))

    def test_triggered_is_not_recovery_success(self):
        for f in (3943,3973,4021):
            args=scenario(f,True)
            out=c.fault_observation(*args)
            self.assertTrue(out['triggered'])
            self.assertIn('原判触发 1 次',c.facts(f,[dict(observation=out)]))
            sample=next(iter(args[-1]['samples'].values()))
            sample['ms']+=50
            with self.assertRaises(ValueError):
                c.fault_observation(*args)
        bad=c.fault_observation(*scenario(3973,True,expired=True))
        self.assertFalse(bad['triggered'])
        self.assertIn('目标已失效 1 次',c.facts(3973,[dict(observation=bad)]))

    def test_lp_trajectory_does_not_follow_authorization(self):
        rows,d=lp()
        old_gid=d['events']['sent']['before'][a.PLAN][0]
        new_gid=d['events']['online']['after'][a.PLAN][0]
        self.assertNotEqual(old_gid,new_gid)
        pre=dict(sequence=1,ms=0,issued=0,observed=0,publishers=[['/','local_path_planner',old_gid]],estop=0)
        new=dict(pre,sequence=2,ms=1250,issued=1200,observed=1200,publishers=[['/','local_path_planner',new_gid]])
        rows[0]['lp_trajectory']=[pre]
        rows[25]['lp_trajectory']=[new]
        d['trajectory']=deepcopy(dict(last_before=pre,observed_after_spawn=new,unique_publisher_after=new))
        marks,e=a.restart(rows,'token',d)
        self.assertEqual((marks['lp.trajectory_before'],marks['lp.trajectory_after']),(0,1250))
        self.assertIs(e['confirmation'],False)
        rows[25]['lp_trajectory'][0]['publishers']=pre['publishers']
        with self.assertRaisesRegex(ValueError,'发布端'):
            a.restart(rows,'token',d)
        rows[3]['lp_trajectory']=[dict(pre,issued=150,ms=150)]
        with self.assertRaisesRegex(ValueError,'离线'):
            a.restart(rows,'token',d)

    def test_lp_original_clock_and_task(self):
        self.assertIn('wire:'+a.PLAN,a.channels(3943))
        f=synthetic_frame(0,[])
        f['lp_restart']=dict(phase='armed',receipt=None)
        item=dict(sequence=9,source='S.rx',observed_sdk_ms=0,clock_origin_ms=1000,ros_ns=10**9,sdk_ms=0,
                  message=NS(header=NS(stamp=NS(sec=1,nanosec=0)),estop_command=NS(command=0)))
        f['wire'][a.PLAN]=[item]
        self.assertEqual(unpack(3943,[f])[0]['lp_trajectory'][0]['sequence'],9)
        item['sdk_ms']=50
        with self.assertRaisesRegex(ValueError,'轨迹时钟'):
            unpack(3943,[f])
        f['lp_restart']['phase']='sent'
        f['outputs']['applied_task']='run/1-retry'
        with self.assertRaisesRegex(ValueError,'任务变化'):
            unpack(3943,[f])

    def test_serial_reset_only_for_distinct_tasks_and_expired_controls(self):
        frames=[synthetic_frame(0,[('run',7,False)]),synthetic_frame(50,[('run/1',1,True)])]
        self.assertEqual(unpack(4021,frames)[1]['callbacks'][0][:2],[1,True])
        with self.assertRaisesRegex(ValueError,'序号'):
            unpack(4021,frames+[synthetic_frame(100,[('run/1',1,False)])])
        f=frames[-1]
        f['control']['reason']='timeout'
        f['outputs']['applied_task']='run/1-retry'
        f['control_link']['gate_timeout_ms']=50
        with self.assertRaisesRegex(ValueError,'任务变化'):
            unpack(4021,frames)
        f['navigation']['commands']=[dict(navigation='continue')]
        with self.assertRaisesRegex(ValueError,'额外导航'):
            unpack(3973,frames)

    def test_link_incomplete_or_wrong_evidence(self):
        rows,d=link_rows(),link_details()
        for field,bad in [('channel','other'),('last_delivered',None),('first_dropped',None),
                          ('timeout_samples',False),('timeout_samples',2),('timeout',dict(ms=850))]:
            with self.assertRaises(ValueError):
                a.interrupted(rows,dict(d,**{field:bad}))
        rows=rows[:5]
        m,q=a.interrupted(rows,dict(channel=a.CMD,gate_ms=500,lp={},cut_samples=0,timeout_samples=0,
                                    last_delivered=d['last_delivered']))
        self.assertEqual(m,{'link.anchor':200})
        self.assertFalse(a.triggered(4021,m,q))

    def test_retest_identity_and_pending_are_not_interchangeable(self):
        f=3973
        clause=c.FAULT[f][0]
        condition=dict(category='S09',clause=clause)
        cid=c.digest(condition)
        base=list(range(f,f+3))
        extra=10000+f
        runs=[dict(slot=n,rep=i if i<4 else 1,kind='original' if i<4 else 'retest',origin='unit',
                   token=str(n),platform='通过',algorithm='未触发',triggered=False,executed=True,halt=None,
                   parent=None if i<4 else f) for i,n in enumerate([*base,extra],1)]
        group=dict(first=f,selection=base,cid=cid,condition=condition,runs=runs,chains=[dict(slots=[f,extra])])
        report=dict(source='source',ledger='closed')
        data=dict(report,pending=[],waiting=[],runs=[dict(r,first=f,source='unit') for r in runs])
        def perform():
            with patch.object(c,'read',return_value=data):
                return c.recovery_rows(Path(),report,{f:group},{f:(clause,cid)})
        self.assertEqual(set(perform()),set(base+[extra]))
        data['runs'][-1]['triggered']=0
        with self.assertRaises(ValueError):
            perform()
        data['runs'].pop()
        runs[-1]['executed']=False
        with self.assertRaises(ValueError):
            perform()
        data['pending']=[extra]
        self.assertEqual(set(perform()),set(base))
        runs[-1]['parent']=group['chains'][0]['slots'][0]=f+1
        with self.assertRaises(ValueError):
            perform()

    def test_pending_diagnostic_cannot_close_despite_first_conclusive_extra(self):
        first=3943
        cond=dict(name='合成',trigger='合成触发')
        plan=dict(first=first,condition=cond,cid=c.digest(cond))
        originals=[dict(slot=n,rep=i,kind='original',token=str(n),platform='通过',triggered=False,
                        algorithm='未触发' if i<3 else '证据不足',executed=True)
                   for i,n in enumerate(range(first,first+3),1)]
        extra=[dict(slot=n,rep=i,kind='diagnostic',token=str(n),platform='通过',triggered=True,
                    algorithm='失败',executed=i==1) for i,n in enumerate(range(10001,10008),1)]
        state='仍有待执行位置'
        group=dict(plan,state=state,runs=originals+extra)
        leases={r['slot']:r for r in group['runs'] if r['executed']}
        common=dict(source='unit',snapshot='snapshot',ledger='ledger',batch='batch',signed_off=False)
        report=dict(common,groups=[group])
        self.assertEqual(c.select({first:plan},leases,report),{first:group})
        safety=dict(source='原判',violations=[],unresolved=[])
        rows=[dict(r,safety=safety,observation=None) for r in leases.values()]
        result=c.review_group(first,plan,rows,state,extra[1:])
        self.assertEqual(result['pending'],list(range(10002,10008)))
        self.assertIn('已登记待执行位置',c.render(dict(common,groups=[result])))
        with self.assertRaises(ValueError):
            critical_coverage(dict(common,groups=[result]),report)
        with self.assertRaises(ValueError):
            c.review_group(first,plan,rows,'追加后仍未核清',extra[1:])
        with self.assertRaises(ValueError):
            c.review_group(first,plan,rows,state,extra[2:])
        group['state']='追加实录已有触发，保留原判'
        with self.assertRaises(ValueError):
            c.select({first:plan},leases,report)

    def test_final_coverage_needs_real_observation_and_matching_source(self):
        common=dict(source='unit',snapshot='snapshot',ledger='ledger',batch='batch',signed_off=False)
        for f in (3943,3973,4021):
            plan=dict(condition=dict(name='合成',trigger='合成'),cid=c.FAULT[f][1],first=f)
            obs=c.fault_observation(*scenario(f))
            rows=[dict(slot=n,kind='original',platform='通过',executed=True,algorithm='未触发',
                       safety=dict(source='原判',violations=[],unresolved=[]),observation=obs)
                  for n in range(f,f+3)]
            state='仍待追查'
            report=dict(common,groups=[dict(plan,state=state,runs=rows)])
            result=c.review_group(f,plan,rows,state)
            self.assertEqual(critical_coverage(dict(common,groups=[result]),report)['runs'],3)
            rows[0]['observation']=None
            bad=c.review_group(f,plan,rows,state)
            with self.assertRaises(ValueError):
                critical_coverage(dict(common,groups=[bad]),report)
