"""No drive is launched. Synthetic counterexamples for consecutive SDK resets."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
import json
from unittest.mock import patch

from . import dispatch_guard as guard, receipt_audit
from .catalog import digest


def _outcome(**kw):
    base=dict(status='held',arrived=False,collision=False,measured_stop=True,reason='red_intrusion')
    return dict(base,**kw)


def _result(**kw):
    return dict(status='complete',audit=dict(status='verified',gaps=[]),frames=21,outcome=_outcome(**kw))


def _case():
    return dict(slot=7,cid='a'*64,case_sha256='b'*64,program={'start':1},requirements=[],timeout_ms=1000,
                graph=dict(edges=[dict(speed_limit=1.5)]))


def _frame(ms):
    ctx = dict(task='a'*32,route=1,epoch=4)
    prior=dict(header=dict(context=deepcopy(ctx)),accepted=True,stopped=False) if ms else None
    return dict(sim_ms=ms,execution_receipt=prior,speed=0.,collision=False,sweep_unknown=False,road_contact=None,road_margin=.1,
        clearance=.1,swept_clearance_lower_m=.1,swept_road_lower_m=0.,failed='',arrived=False,
        control=dict(accepted=False,reason='initial_idle'),objects=[{'id':1}],
        world=dict(ms=ms,token=ctx['task'],epoch=4,entities=[{'id':1}],ego_contacts=[]),
        p2=dict(protection='',fault=None,context=ctx,input=dict(receipt=deepcopy(prior),
                stationary_ms=ms-50 if ms else None,events=[],observations=dict(complete=True)),
                decision=dict(pauses=[],event_results=[],permission=dict(move=False,phase='held',grant=1,
                        reason='red_intrusion',context=deepcopy(ctx))),
                control=dict(throttle=0.,brake=1.,target_speed=0.,receipt=dict(header=dict(context=deepcopy(ctx)),accepted=True,stopped=ms>=1000),
                             diagnostics=dict(fault='',stationary_ms=ms))))


def _archive():
    c=_case()
    token='a'*32
    m=dict(request_id=token,run_id=token,status='complete',record=True,recording='locked',frame_count=21,
           step_ms=50,last_ms=1000,condition=c,ego='Ego_001',binding=dict(control='original'),
           p2_context=dict(task=token),deployment=dict(schema=1),outcome=_outcome(),event_count=1)
    trigger=dict(slot=7,cid=c['cid'],case_sha256=c['case_sha256'],program_sha256=digest(c['program']),
                 verified_frames=21,last_ms=1000,dispatch_ms=0,interruption=None,errors=[],incomplete_actions={},unconfirmed=[],
                 required_external_evidence=[],reroute={},incident={})
    run=SimpleNamespace(run_id=token,status='complete',sdk_error=None,outcome=_outcome(),
                        manifest=deepcopy(m),events=[dict(action='world')])
    return run,_result(),m,trigger


class DispatchGate(unittest.TestCase):
    def test_complete_and_verified_do_not_substitute_for_boolean_collision(self):
        guard.closed(_result())
        for bad in [None,0,0.,'',[],{},True,1,'false']:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                guard.closed(_result(collision=bad))
        row=_result()
        del row['outcome']['collision']
        with self.assertRaises(ValueError):
            guard.closed(row)
        for report in [dict(status='verified',gaps=[1]),dict(status='verified'),dict(status='missing',gaps=[])]:
            with self.subTest(report=report),self.assertRaises(ValueError):
                guard.closed(dict(_result(),audit=report))
        for reason in guard.SAFETY:
            with self.subTest(reason=reason),self.assertRaises(ValueError):
                guard.closed(_result(reason=reason))

    def test_execution_failures_do_not_become_business_results_after_a_stop(self):
        for reason in ['control_rejected:c1_lease_expired_or_withheld','control_instance_mismatch',
                       'control_instance_unavailable','invalid_actuators','control_identity_or_time',
                       'missing_control_receipt','unknown_protection','motion_without_grant','']:
            with self.subTest(reason=reason),self.assertRaises(ValueError):
                guard._ending(_outcome(status='failed',reason=reason))
        for bad in [dict(measured_stop=False),dict(measured_stop=1),dict(status='unspecified'),dict(arrived=True),
                    dict(arrived=0),dict(status='observed_follow'),dict(status='arrived')]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                guard._ending(_outcome(**bad))
        for status,reason in [('fault','localization_identity'),('failed','observation_timeout'),
                              ('cancelled','operator_cancel'),('held','red_intrusion'),('rejected','no_route'),
                              ('observed_stop','target_occupied')]:
            guard._ending(_outcome(status=status,reason=reason))

    def test_earlier_fault_and_bad_intermediate_measurement_cannot_be_overwritten(self):
        frames=[_frame(t) for t in range(0,1001,50)]
        guard._safe_samples(frames,_case(),_outcome())
        for path,bad in [('collision',0),('collision',None),('collision',True),('sweep_unknown',0),
                ('swept_road_lower_m',-.01),('swept_clearance_lower_m',.0999),('clearance',False),
                ('road_margin',float('nan')),('road_contact',{}),('speed',1.50001),('speed',-1e-8),
                ('speed',float('inf')),('sim_ms',0),('p2.protection','control_rejected:wrong_grant'),
                ('p2.control.receipt.accepted',1),('p2.control.receipt.accepted',False),
                ('p2.control.receipt.stopped',0),('p2.control.receipt.header.context.route',True),
                ('p2.control.diagnostics.fault','latched'),('p2.decision.permission.grant',True),
                ('failed','control_instance_mismatch'),('world.token','foreign'),('world.epoch',True),
                ('world.ego_contacts',[1]),('world.entities',[]),('clearance',None),
                ('swept_clearance_lower_m',None),('p2.decision.origin','independent_guard')]:
            copy=deepcopy(frames)
            part=copy[2]
            *parents,key=path.split('.')
            for parent in parents:
                part=part[parent]
            part[key]=bad
            with self.subTest(path=path,bad=bad),self.assertRaises(ValueError):
                guard._safe_samples(copy,_case(),_outcome())
        frames[-1]['failed']='observation_timeout'
        guard._safe_samples(frames,_case(),_outcome(status='failed',reason='observation_timeout'))
        with self.assertRaises(ValueError):
            guard._safe_samples(frames,_case(),_outcome())

    def test_version_frozen_program_preceding_event_and_declared_count(self):
        guard._bind(*_archive())
        for change in [lambda r,a,m,t:r.events[0].update(action='control_failure'),
                       lambda r,a,m,t:r.events[0].update(missing='lost'),
                       lambda r,a,m,t:r.manifest.update(event_count=True),
                       lambda r,a,m,t:r.manifest['deployment'].update(schema=True),
                       lambda r,a,m,t:r.manifest['condition'].update(slot=8),
                       lambda r,a,m,t:r.manifest.update(step_ms=50.),
                       lambda r,a,m,t:r.outcome.update(collision=0),
                       lambda r,a,m,t:m.update(request_id='b'*32),
                       lambda r,a,m,t:t.update(last_ms=950),
                       lambda r,a,m,t:t.update(verified_frames=20),
                       lambda r,a,m,t:t.update(incident={'conflicts':['time']})]:
            args=_archive()
            change(*args)
            with self.subTest(change=change),self.assertRaises(ValueError):
                guard._bind(*args)

    def test_only_the_business_grade_is_separate_from_execution_proof(self):
        last=_frame(1000)
        last['failed']='observation_timeout'
        end=_outcome(status='failed',reason=last['failed'])
        for grade in [True,False]:
            a=receipt_audit._Audit()
            a.proven_stop=True
            a.finish(end,last,grade=grade)
            self.assertEqual(a.result()['ok'],not grade)
            a=receipt_audit._Audit()
            a.finish(end,last,grade=grade)
            self.assertFalse(a.result()['ok'])
            self.assertIn(receipt_audit.MISSING,[r['kind'] for r in a.issues])
        a=receipt_audit._Audit()
        a.proven_stop=True
        a.finish(end,last)
        self.assertFalse(a.result()['ok'])

    def test_incomplete_control_audit_cannot_authorize_another_reset(self):
        good=dict(issues=[],checked_frames=21,native_frames=21,accepted_frames=21,unconfirmed_frames=0,
                  control_guard_frames=0)
        for invalid in [dict(issues=[dict(ms=150,reason='wrong')]),dict(checked_frames=20),dict(native_frames=20),
                        dict(accepted_frames=20),dict(unconfirmed_frames=1),dict(control_guard_frames=1)]:
            with patch.object(receipt_audit,'_review',return_value=dict(good,**invalid)),self.assertRaises(ValueError):
                receipt_audit.verify_continuation(None,range(21))

    def test_moving_endpoint_needs_full_trigger_and_follow_profile(self):
        run,_,_,trigger=_archive()
        run.outcome=_outcome(status='observed_follow',reason='follow_window_complete',measured_stop=False)
        guard._ending(run.outcome)
        with patch('p2_product.route_chain.trace'),patch.object(receipt_audit,'verify_continuation') as proof:
            with self.assertRaises(ValueError):
                guard._receipt_gate(run,[_frame(0)],trigger)
            proof.assert_not_called()

    def test_pause_or_guard_restriction_cannot_coexist_with_motion(self):
        frames=[_frame(t) for t in range(0,1001,50)]
        p=frames[3]['p2']
        p['decision'].update(product=dict(guard=dict(stop=True,valid=True,emergency=False),ld=dict(valid=True,speed_limit=1.5,source_ns=150000000)))
        p['decision']['permission']['move']=True
        with self.assertRaises(ValueError):
            guard._safe_samples(frames,_case(),_outcome())
        p['decision']['product']['guard']['stop']=False
        first=frames[1]['p2']
        first['input']['events']=[dict(command='pause',header=dict(source='nav'),cause='test')]
        first['decision']['event_results']=[dict(ok=True,reason='ok')]
        with self.assertRaises(ValueError):
            guard._safe_samples(frames,_case(),_outcome())
        p['input']['events']=[dict(command='resume',header=dict(source='nav'),cause='test')]
        p['decision']['event_results']=[dict(ok=True,reason='ok')]
        guard._safe_samples(frames,_case(),_outcome())

    def test_ordered_dispatch_prefix_skips_only_unsupported_positions(self):
        a,b,c,d=[dict(_case(),slot=i,rep=i,supported=i!=2,case_id='case-'+str(i)) for i in (1,2,3,4)]
        plan={'cases':[a,b,c,d]}
        rows=[dict(case_id=x['case_id'],repeat=x['rep'],slot=x['slot'],cid=x['cid'],run_id=k*32)
              for x,k in [(a,'a'),(c,'b')]]
        def lines(items):
            return b''.join(json.dumps(r).encode()+b'\n' for r in items)
        log=lines(rows)
        guard._prefix(log,plan,rows,d)
        guard._prefix(lines(rows[:1]),plan,rows[:1],c)
        for bad in (log[:-1],log+b'\n',lines(rows[::-1]),lines(rows[1:]),lines(rows*2),
                    lines([dict(rows[0],slot=True),rows[1]]),lines([dict(rows[0],run_id='f'*32),rows[1]]),
                    log.replace(b'"slot": 1',b'"slot": 1, "slot": 1')):
            with self.assertRaises(ValueError):
                guard._prefix(bad,plan,rows,d)
        for nxt in [a,b,c,dict(d,cid='wrong')]:
            with self.assertRaises(ValueError):
                guard._prefix(log,plan,rows,nxt)
        repeated=[rows[0],dict(rows[1],run_id=rows[0]['run_id'])]
        with self.assertRaises(ValueError):
            guard._prefix(lines(repeated),plan,repeated,d)

    def test_previous_receipt_stationarity_and_motion_proof_are_typed(self):
        frames=[_frame(t) for t in range(0,1001,50)]
        for key,value in [('execution_receipt.accepted',1),('p2.input.receipt.accepted',1),
                ('p2.input.stationary_ms',1000),('p2.fault',{'at_ms':250}),('p2.input.stationary_ms',200.)]:
            rows=deepcopy(frames)
            item=rows[5]
            *parents,field=key.split('.')
            for k in parents:
                item=item[k]
            item[field]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                guard._safe_samples(rows,_case(),_outcome())
        p=deepcopy(frames[5]['p2'])
        d=p['decision']
        d['permission']['move']=True
        d.update(product=dict(guard=dict(stop=False,valid=True,emergency=False),
                              ld=dict(valid=True,speed_limit=1.5,source_ns=250000000)))
        guard._motion_permission(p,set(),250)
        for change in [lambda d:d.update(pauses=['supervisor:held']),
                       lambda d:d['product']['ld'].update(valid=False),lambda d:d['product'].pop('ld'),
                       lambda d:d['product']['guard'].update(valid=1),
                       lambda d:d['product']['guard'].update(emergency=True)]:
            row=deepcopy(p)
            change(row['decision'])
            with self.assertRaises(ValueError):
                guard._motion_permission(row,set(),250)
        p['input']['events']=[dict(command='pause')]
        for bad in [1,0,'true',None]:
            d['event_results']=[dict(ok=bad,reason='invalid')]
            with self.assertRaises(ValueError):
                guard._motion_permission(p,set(),250)

    def test_measured_stop_alone_cannot_authorize_last_positive_command(self):
        for change in [dict(throttle=.1),dict(target_speed=.2),dict(brake=0),dict(receipt=dict(stopped=False))]:
            f=_frame(1000)
            f['p2']['control'].update(change)
            with self.assertRaises(ValueError):
                guard._endpoint(_case(),f,_outcome())
        f=_frame(1000)
        d=f['p2']['decision']
        d['permission'].update(phase='running',move=True)
        observed=_outcome(status='observed_stop',reason='occupied')
        with self.assertRaises(ValueError):
            guard._endpoint(_case(),f,observed)
        d.update(trajectory=dict(behavior='stop',reason='occupied'))
        guard._endpoint(_case(),f,observed)
        with self.assertRaises(ValueError):
            guard._endpoint(_case(),f,dict(observed,reason='wrong'))
        expired=_outcome(status='failed',reason='observation_timeout')
        guard._endpoint(_case(),f,expired)
        with self.assertRaises(ValueError):
            guard._endpoint(dict(_case(),timeout_ms=1050),f,expired)

    def test_business_failure_is_not_clearance_to_ignore_a_safety_violation(self):
        frames=[_frame(0)]
        def check(kind):
            with patch('p2_product.assessment.evaluate_function',return_value=dict(
                       findings=[dict(kind=kind,reason='test')],prohibited_ms=[0])):
                guard._obligations(_case(),frames,_outcome(),{},{})
        for kind in ['失败','未触发','缺证']:
            check(kind)
        with self.assertRaises(ValueError):
            check('安全违规')
        frames[0]['p2']['control']['target_speed']=.1
        with self.assertRaises(ValueError):
            check('失败')

    def test_world_counters_and_unfinished_permits(self):
        f=_frame(0)
        f['world'].update(results=[],events=[],permits=dict(sends=[],replies=[]))
        trigger=dict(actions={},actors_first_ms={'1':0},events_first_ms={},permit_sends=0,permit_replies=0)
        permits=dict(receipts=[],pending=[],received=[],sends=[],publications_pending=0,replies_pending=0)
        guard._trigger_evidence([f],trigger,permits)
        for bad in [dict(pending=[1]),dict(sends=[{}]),dict(publications_pending=1),dict(replies_pending=True)]:
            with self.assertRaises(ValueError):
                guard._trigger_evidence([f],trigger,dict(permits,**bad))
        with self.assertRaises(ValueError):
            guard._trigger_evidence([f],dict(trigger,actors_first_ms={}),permits)
        for bad in [dict(dispatch_ms=False),dict(errors=['failure']),dict(interruption='cut'),
                    dict(unconfirmed=[1]),dict(incomplete_actions={'1':'waiting'})]:
            run,result,manifest,report=_archive()
            with self.assertRaises(ValueError):
                guard._bind(run,result,manifest,dict(report,**bad))

    def test_recheck_all_prior_recordings_immediately_before_dispatch(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            state=Path(tmp).resolve()
            cases=[dict(_case(),slot=i,rep=i,supported=True,case_id=str(i)) for i in (1,2,3)]
            plan=dict(cases=cases)
            (state/'freeze.json').write_text(json.dumps(plan))
            (state/'active.json').write_text(json.dumps(dict(token=None)))
            rows=[dict(case_id=str(i),slot=i,cid=cases[i-1]['cid'],repeat=i,run_id=str(i)*32) for i in (1,2)]
            (state/'dispatch.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
            verified={}
            for row in rows:
                token=row['run_id']
                folder=state/'runs'/token
                session=state/'sessions'/token
                folder.mkdir(parents=True)
                (session/'data/scenario/scene').mkdir(parents=True)
                for key in (*guard.RECORD_FILES,'audit.json','permits.json'):
                    (folder/key).write_text('{}')
                for key in ('data/scenario/scene/run.t100.json','control-reset.json','planning-reset.json',
                            'control-stop.json','service-ready.json','interval.json','resume.json',
                            'planning-deadlines.json','control-deadlines.json','dispatch-deadlines.json',
                            'planning-archive-writes.json'):
                    (session/key).write_text('{}')
                verified[token]=guard._signature(state,token)
            guard.recheck(state,plan,rows,cases[2],verified)
            prior=state/'runs'/rows[0]['run_id']/'sdk.blocks'
            prior.write_text('replacement')
            with self.assertRaises(ValueError):
                guard.recheck(state,plan,rows,cases[2],verified)
            prior.unlink()
            with self.assertRaises(ValueError):
                guard.recheck(state,plan,rows,cases[2],verified)

    def test_traffic_crossing_without_this_visits_permission_proof(self):
        from .cases import compile_case
        from .test_verdict_traffic import frame
        from .verdict_traffic import assess
        case=compile_case(3187)
        x,y=case['program']['elements']['A1']['points'][0]
        f=frame(case,0,x+.01,y)
        f['world']['permits']=dict(visits=dict(A=dict(inside=True,visit=1,stop='A1',entered_ms=0)))
        f['p2']['decision']['product']['ld']['visits']=[dict(zone='A',inside=True,stop_id='A1',
                    arrived_ns=0,request='current',granted=False)]
        permits=dict(sends=[],received=[],receipts=[])
        original=assess(case,[f],{},_outcome(),permits)
        self.assertTrue(any(i['kind']=='安全违规' for i in original['findings']))
        with self.assertRaises(ValueError):
            guard._obligations(case,[f],_outcome(),{},permits)
        f['p2']['decision']['product']['ld']['visits']=[]
        archived=assess(case,[f],{},_outcome(),permits)
        self.assertTrue(any(i['kind']=='缺证' and '越线' in i['reason'] for i in archived['findings']))
        with self.assertRaisesRegex(ValueError,'越线'):
            guard._obligations(case,[f],_outcome(),{},permits)
        self.assertEqual(archived,assess(case,[f],{},_outcome(),permits))
