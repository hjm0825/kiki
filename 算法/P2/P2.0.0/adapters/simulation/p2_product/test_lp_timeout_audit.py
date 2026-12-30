"""Synthetic unit evidence only. No ROS, planner, C1 or simulation is started."""
from copy import deepcopy
from hashlib import sha256
import json
import struct
import unittest

if __package__:
    from .cases.compiler import compile_case
    from .lp_timeout_audit import verify
else:
    from p2_product.cases.compiler import compile_case
    from lp_timeout_audit import verify


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def fixture(case, *, stride=50_000_000, wake_offset=0):
    """Tiny synthetic stream. Simulation and wall periods deliberately differ."""
    ctx = dict(ego='Ego_001', task='a'*32, epoch=int('a'*13, 16), composition=1234,
               map=int(case['bundle_id'][:13], 16), scene=int(case['case_sha256'][:13], 16),
               route=1, stage=1, segment=1, vehicle=int('08f65584104f0', 16))
    path = '/p2/simulation/v3/run_'+digest(ctx)[:32]+'/control'
    who = dict(pid=93, parent=81, start_ticks=100)
    identity = dict(who, task=ctx['task'], generation=1, commit=1)
    start = 2_000_000_000
    sent = start+3*stride+500_000
    resumed = sent+150_100_000+wake_offset
    discard_i = (resumed+10_000-start)//stride+1
    previous = last_wall = None
    frames = []
    for i in range(discard_i+2):
        ms = i*50
        seq = i+1
        clock = start+stride*i
        plan_time = 18_000_000 if i == 3 else 2_000_000
        service = clock+plan_time+100_000
        times = dict(planning_ns=clock, planned_ns=clock+plan_time,
                     request_ns=service, received_ns=service+1_000_000)
        lease = (service+500_000)/1e9
        x = 190.+(i-3)*.05
        speed = 1. if i >= 2 else 0.
        def header(source):
            return dict(context=ctx.copy(), instance=ctx['task'], source=source,
                        sequence=seq, stamp_ms=ms, expires_ms=ms+100, version=1)

        moving = i in (1, 2)
        phase = 'running' if moving else 'preparing' if not i else 'stopping'
        reason = 'lp_worker_timeout' if i == 3 else 'red_intrusion' if i > 3 else 'initial'
        grant = 2 if moving else 1 if not i else 3
        permission = dict(context=ctx.copy(), grant=grant, phase=phase, reason=reason, move=moving)
        trace = dict(identity, state='ready', clock='CLOCK_MONOTONIC', reason='', at_ms=-1,
                     budget_ns=16_000_000, delay_ns=150_000_000, grant=0, seq=0,
                     previous_expiry_ms=min(200, ms+100) if i else 0,
                     entry_bytes=0, checkpoint=0, entry_read_ns=0, entered_ns=0,
                     request_ns=0, sent_ns=0, expired_ns=0, expirations=0, deadline_ns=0,
                     resumed_ns=0, returned_ns=0, discarded_ns=0, late_bytes=0,
                     late_points=None, late_result=None, late_accepted=None)
        if i >= 3:
            trace.update(state='pending', grant=2, seq=4, at_ms=150, checkpoint=3, entry_bytes=204,
                         request_ns=sent, sent_ns=sent+50_000, entered_ns=sent+100_000,
                         entry_read_ns=sent+140_000, deadline_ns=sent+16_000_000, expirations=1,
                         expired_ns=sent+16_009_000)
        if i >= discard_i:
            trace.update(state='discarded', late_bytes=264, late_points=0, late_accepted=False,
                         late_result='solver_timeout', resumed_ns=resumed, returned_ns=resumed+10_000,
                         discarded_ns=start+discard_i*stride+250_000)
        instance = dict(identity, timeout=trace, slot_clock_ms=ms, route=1, stage=1,
                        parameters='P2::MotionConfig/defaults', protocol='local-lp-deadline-v1',
                        online=True, old_pid=-1, old_start_ticks=0, restart_ms=-1,
                        exit_status=-1, exit_ms=-1, plans=min(i, 2), reply_seq=min(seq, 3) if i else 0,
                        input_bytes=4320 if 1 <= i <= 3 else 0, output_bytes=1130 if moving else 0)
        product = dict(commit=1, lp_instance=instance, lp_process_observed=dict(who, same_image=True),
                       lp_held_plan_checked=False, ld=dict(valid=True, stop=False, source_ns=ms*10**6),
                       guard=dict(valid=True, stop=False, emergency=False))
        trajectory, coords, columns = None, [], b''
        elapsed = {}
        if moving:
            coords = [[x, 330.], [x+1., 330.]]
            points = [dict(pose=dict(x=a, y=b, yaw=0.), speed=1.) for a,b in coords]
            columns = struct.pack('<8d', x, x+1., 330., 330., 0., 0., 1., 1.)
            trajectory = dict(header=header('lp'), points=points, grant=2, behavior='follow', reason='cruise')
            product['lp'] = dict(accepted=True, status=2, source_ns=ms*10**6,
                                 expires_ns=(ms+100)*10**6, previous_success=0 if i == 1 else 2,
                                 observation_sequence=seq, timed=[[0.,1.,0.,0.,1],[1.,1.,0.,0.,1]])
            elapsed['lp'] = 500.
        elif i == 3:
            product['lp'] = dict(accepted=False, status=4, state=3, safety='EMERGENCY_STOP',
                                 block=reason, reason=reason, source_ns=150_000_000,
                                 expires_ns=150_000_000, request_stop=True, previous_success=3,
                                 observation_sequence=4, timed=[], scores=[])
            elapsed['lp'] = 16100.
        worker = plan_time/1000-600.
        transport = dict(input_ms=ms, worker_us=worker, bytes_in=1830, bytes_out=4320,
                         through_read_us=worker+200.)
        decision = dict(permission=permission, product=product, trajectory=trajectory,
                        version=1, now_ms=ms, compute_us=worker, elapsed_us=elapsed,
                        transport_timing=transport, roundtrip_us=worker+400.,
                        validation=dict(ok=moving, reason=reason))
        receipt = dict(header=header('c1'), grant=grant, accepted=True, stopped=False, at_goal=False)
        diag = dict(origin='c1_simulation_adapter', service=path, controller_pid=76, wire_version=3,
                    request_seq=seq, ros_domain=156, measurement_stamp_ms=ms, measurement_sequence=seq,
                    controller=dict(frozen=True, role='control', version='C1.0.0', registration='C1_Control'), speed_mps=speed,
                    lease_received=True, lease_enabled=moving, lease_reason='accepted',
                    authority_phase=phase, authority_reason=reason, tracker_executed=moving, fault='',
                    trajectory_points=len(coords), trajectory_columns_sha256=sha256(columns).hexdigest(),
                    trajectory_layout='xy_yaw_speed_columns_f64', processing_ns=201_000, round_trip_ns=808_000,
                    lease_receive_s=lease, lease_gap_s=None if not i else lease-last_wall)
        if moving:
            diag.update(trajectory_sequence=seq, trajectory_stamp_ms=ms,
                        behavior='follow', trajectory_reason='cruise')
        ctrl = dict(diagnostics=diag, receipt=receipt, throttle=.05 if moving else 0.,
                    steer=0., brake=0. if moving else 1., target_speed=1. if moving else 0.,
                    state='tracking' if moving else 'braking', reason=phase)
        prior = previous['receipt'] if previous else None
        applied = dict(source_ms=ms-50, accepted=True,
                       **{k:previous[k] for k in ('steer','brake','throttle','reason')}) if previous else {}
        packet = dict(version=1, op='step', now_ms=ms, scene={'lp_block':True} if i == 3 else {},
                      ego=dict(header=header('vehicle'), speed=speed, measured=True), receipt=deepcopy(prior),
                      observations=dict(header=header('perception'), objects=[], complete=True))
        p2 = dict(context=ctx.copy(), planner_pid=81, case_id=case['case_id'], input=packet,
                  decision=decision, control=ctrl, protection='', fault=None,
                  origin='S/TAD Sim SDK + T100 simulation')
        action = 'compound_first' if i == 3 else 'compound_second'
        incident = dict(id=case['display_id']+'/'+action, source_ms=ms, action=action,
                        params=deepcopy(case['condition']['params']), op='compound_fault') if i in (3,4) else {}
        frames.append(dict(p2=p2, sim_ms=ms, sdk_ms=ms, task_start_ms=0, speed=speed, x=x,
                           lp_clock=times, resources=dict(wall_ns=service+2_000_000), incident_request=incident,
                           execution_receipt=deepcopy(prior), control=applied, navigation=dict(task=ctx['task'],phase=phase),
                           trajectory=coords, plan_valid=moving, plan_ms=ms if moving else None,
                           plan_status='valid' if moving else 'missing'))
        previous, last_wall = ctrl, lease
    return frames, case

_ROOT = 'p2.decision.product.'
_LP = _ROOT+'lp_instance.'
_TRIAL = _LP+'timeout.'
_CTRL = 'p2.control.'
_DIAG = _CTRL+'diagnostics.'


class TimeoutAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [compile_case(n) for n in range(4018, 4021)]
        cls.frames, cls.case = fixture(cls.rows[0])

    def reject(self, i, path, value):
        with self.subTest(frame=i, path=path, value=value):
            frames = deepcopy(self.frames)
            obj = frames[i]
            *keys, field = path.split('.')
            for key in keys:
                obj = obj[int(key) if key.isdigit() else key]
            if value is ...:
                del obj[field]
            else:
                obj[field] = value
            with self.assertRaises(ValueError):
                verify(frames, self.case, 150)

    def test_binding_and_time_domains(self):
        for row in self.rows:
            frames, case = fixture(row)
            before = deepcopy(frames)
            self.assertEqual(verify(frames, case, 150), dict(
                lp_previous_plan=100, lp_previous_expiry=200, lp_timeout=150,
                lp_timeout_control=150, lp_red_control_while_blocked=200, lp_late_discard=350))
            self.assertEqual(frames, before)
            faster = fixture(row, stride=30_000_000)
            self.assertEqual(verify(*faster, 150)['lp_late_discard'], 450)
        # A scheduling delay between sendmsg and the parent's timestamp
        # can let the child report entry first. The entry must still be read.
        frames = deepcopy(self.frames)
        for f in frames[3:]:
            t = f['p2']['decision']['product']['lp_instance']['timeout']
            t['sent_ns'] = t['entered_ns'] + 1
        self.assertEqual(verify(frames, self.case, 150)['lp_timeout'], 150)

    def test_position_scope_and_missing_frames(self):
        for key, value in [('slot',4021),('slot',4019),('rep',True),('cid','a'*64),
                           ('step_ms',50.),('clause','Q27.6'),('display_id','P4019'),
                           ('source','S-Q28-R1'),('objects',[{}]),('program',{'events':[{}]}),
                           ('external_ops',['module_exit']),('bundle_id','b'*64)]:
            changed = dict(self.case)
            del changed['case_sha256']
            changed[key] = value
            changed['case_sha256'] = digest(changed)
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(self.frames, changed, 150)
        for begin in (None,False,150.,0,100,149,200):
            with self.assertRaises(ValueError):
                verify(self.frames, self.case, begin)
        for stream in (None, [], self.frames[1:], self.frames[:-2], self.frames[:3]+self.frames[4:],
                       self.frames[:3]+self.frames[2:]):
            with self.assertRaises(ValueError):
                verify(stream, self.case, 150)

    def test_context_and_process(self):
        for path, value in [
            ('sim_ms',150.), ('sdk_ms',999), ('x',189.), ('speed',0.),
            ('p2.context.stage', True), ('p2.context.task','x'*32), ('p2.planner_pid',93),
            ('p2.decision.permission.context.epoch',None), ('p2.decision.origin','independent_guard'),
            (_ROOT+'commit',True), (_ROOT+'lp_process_observed.same_image',1),
            (_ROOT+'lp_process_observed.start_ticks',101), (_ROOT+'lp_process_observed.pid',81),
            (_LP+'generation',2), (_LP+'pid',99), (_LP+'protocol','local-lp-v1'),
            (_LP+'online',1), (_LP+'exit_status',75), (_LP+'slot_clock_ms',151),
            (_LP+'old_pid',93), (_LP+'parameters','other'), (_LP+'restart_ms',150),
            ('p2.input.scene.lp_block',1), ('p2.input.scene.lp_block',...), ('p2.input.scene.lp_exit',False),
            ('incident_request.op','reset'), ('incident_request.source_ms',100),
            ('p2.input.observations.complete',False), ('p2.input.observations.objects',[{}]),
            (_ROOT+'ld.stop',True), (_ROOT+'guard.valid',False)]:
            self.reject(3, path, value)
        self.reject(4, 'p2.input.scene.lp_block', False)
        self.reject(2, 'p2.input.scene.lp_block', True)
        self.reject(2, 'x', 190.)
        self.reject(0, _TRIAL+'request_ns', 1)
        self.reject(1, _TRIAL+'state', 'armed')

    def test_prior_solution_and_grant(self):
        for path, value in [
            ('p2.decision.trajectory.header.expires_ms',150),
            ('p2.decision.trajectory.grant',1), ('p2.decision.trajectory.header.source','gp'),
            ('p2.decision.trajectory.points.0.speed',0.), ('p2.decision.trajectory.points.1.pose.yaw',.5),
            ('p2.decision.validation.ok',False), (_ROOT+'lp.timed',[]), (_ROOT+'lp.accepted',1),
            (_ROOT+'lp.observation_sequence',1), (_ROOT+'lp.previous_success',1),
            (_LP+'reply_seq',4), (_LP+'output_bytes',0), (_LP+'plans',True),
            (_CTRL+'receipt.accepted',False), (_CTRL+'receipt.stopped',True),
            (_DIAG+'tracker_executed',False), (_DIAG+'trajectory_stamp_ms',50),
            (_DIAG+'trajectory_columns_sha256','0'*64), ('plan_valid',False)]:
            self.reject(2, path, value)
        self.reject(3, 'execution_receipt.grant', 1)
        self.reject(3, 'p2.input.receipt.header.sequence', 2)
        self.reject(3, 'p2.decision.permission.grant', 2)

    def test_cutoff_and_solver_identity(self):
        for key, value in [
            ('clock','CLOCK_REALTIME'), ('request_ns',True), ('budget_ns',16000001),
            ('entered_ns',0), ('entry_read_ns',2_166_500_000), ('entry_bytes',177),
            ('sent_ns',0), ('checkpoint',2), ('expired_ns',2_166_499_999),
            ('deadline_ns',2_166_499_999), ('expirations',True), ('delay_ns',1),
            ('state','invalid'), ('reason','missing'), ('previous_expiry_ms',150),
            ('parent',99), ('pid',91), ('commit',0), ('task','b'*32), ('start_ticks',99),
            ('seq',3), ('grant',3), ('at_ms',100), ('generation',True), ('late_points',0)]:
            self.reject(3, _TRIAL+key, value)
        for k, v in [('status',2),('state',1),('safety','NORMAL'),('reason','solver_timeout'),
                     ('block',''),('source_ns',1),('expires_ns',2),('request_stop',1),('timed',[[1]]),
                     ('accepted',True),('previous_success',1),('observation_sequence',3)]:
            self.reject(3, _ROOT+'lp.'+k, v)
        self.reject(3, 'p2.decision.elapsed_us.lp', 15999.)
        self.reject(3, _LP+'output_bytes', 1)
        self.reject(3, _LP+'input_bytes', 0)

    def test_real_control_while_worker_is_blocked(self):
        for i in (3,4):
            for path, value in [
                ('lp_clock.planning_ns',False), ('lp_clock.planned_ns',0),
                ('lp_clock.request_ns',...), ('lp_clock.received_ns',10**11),
                ('resources.wall_ns',0), ('p2.decision.roundtrip_us',32001),
                ('p2.decision.compute_us',float('nan')), ('p2.decision.transport_timing.bytes_out',0),
                (_CTRL+'receipt.accepted',False), (_CTRL+'receipt.grant',2),
                (_CTRL+'receipt.header.sequence',2), (_CTRL+'throttle',.1),
                (_CTRL+'brake',0.), (_CTRL+'target_speed',1.), (_DIAG+'wire_version',2),
                (_DIAG+'controller_pid',93), (_DIAG+'service','/other'),
                (_DIAG+'lease_receive_s',1.), (_DIAG+'processing_ns',True),
                (_DIAG+'round_trip_ns',1_000_001), (_DIAG+'request_seq',3),
                (_DIAG+'trajectory_points',2), (_DIAG+'tracker_executed',True)]:
                self.reject(i, path, value)
        self.reject(4, 'control.brake', 0.)
        self.reject(4, _CTRL+'brake', .9)
        self.reject(5, 'incident_request', {'action':'compound_first'})
        self.reject(4, _DIAG+'controller.registration', 'Other_Control')
        self.reject(4, _DIAG+'controller.extra', 1)
        self.reject(4, 'p2.decision.permission.reason', 'lp_worker_timeout')
        self.reject(5, 'control.source_ms', 150)
        # A late SDK cycle cannot be treated as overlapping the solver just
        # because it is the next simulation tick or the trace says pending.
        with self.assertRaisesRegex(ValueError, '第二拍'):
            verify(*fixture(self.rows[0], stride=155_000_000, wake_offset=30_000_000), 150)

    def test_discard_and_no_resolve(self):
        for key, value in [
            ('state','pending'), ('seq',5), ('task','a'*31), ('checkpoint',4),
            ('entered_ns',2_150_600_001), ('resumed_ns',2_300_599_999),
            ('returned_ns',2_300_599_999), ('discarded_ns',2_349_999_999),
            ('discarded_ns',2_352_000_001), ('late_result','success'), ('late_accepted',0),
            ('late_points',False), ('late_points',1), ('late_bytes',237)]:
            self.reject(7, _TRIAL+key, value)
        for i in (4, 7, 8):
            for path, value in [(_LP+'plans',3), (_LP+'reply_seq',4), (_LP+'input_bytes',1000),
                                (_LP+'output_bytes',1000), (_ROOT+'lp',{}),
                                ('p2.decision.elapsed_us.lp',1.), ('p2.decision.trajectory',{}),
                                ('p2.decision.permission.move',True), ('trajectory',[[1.,2.]])]:
                self.reject(i, path, value)
        self.reject(8, _TRIAL+'discarded_ns', 2_350_250_001)
        self.reject(5, _TRIAL+'returned_ns', 2_258_000_000)


if __name__ == '__main__':
    unittest.main()
