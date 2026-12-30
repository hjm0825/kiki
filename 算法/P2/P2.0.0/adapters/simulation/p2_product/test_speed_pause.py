"""Synthetic, in-memory counterexamples only. No SDK, simulation or archive writes."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import catalog, deployment as d, speed_exercise as s, speed_pause
from . import test_speed_exercise as fixtures
from .scenarios import STEP, context, digest, header


ZERO = 5100
STOP = ZERO + 1000
HELD = STOP + STEP
RESUME = HELD + STEP
MOTION = RESUME + 2*STEP
END = MOTION + 1150
SDK_START = 700


def _sample(source, mode):
    case = source.cases[mode]
    request, actual = source.fixture(mode)
    token = 'e'*32
    actual['planner_instance'] = token+'/22/123'
    ctx = context(token, case, digest(request))
    members = {role: dict(pid=pid, token=token, runtime_instance=f'{token}/{pid}/321')
               for role, pid in [('control', 24), ('planning', 25)]}
    controller = members['control']['runtime_instance']
    config = case['speed_exercise']
    speed = actual['plugins']['speed']
    w = dict(pid=23, parent=22, start_ticks=124, task=token, worker_instance=token+'/23/124',
             generation=1, online=True, protocol='local-lp-v1', planner_sha256='a'*64,
             route=1, stage=1, commit=1, slot_clock_ms=-STEP, old_pid=-1, old_start_ticks=0,
             restart_ms=-1, exit_ms=-1, exit_status=-1, reply_seq=0, plans=0, last_active_instance=0,
             last_trial_seq=0, last_trial_instance=0, last_trial_speed='', last_trial_peak_mps=0.,
             last_trial_activation_failure='', speed=speed['id'],
             speed_parameters_sha256=speed['parameters_sha256'])
    witness = dict(pid=23, parent=22, start_ticks=124, same_image=True)
    n = END//STEP+1
    files = {
        'freeze.json': dict(acceptance=False, supplement=config['profile'], cases=[case],
                            versions=dict(planning=source.planner, control=source.control, deployment=request)),
        'route.json': dict(request=dict(private_lp=dict(restart=False), deployment=request),
                           reply=dict(deployment=actual, lp_instance=w.copy(), lp_process_observed=witness)),
        'sdk-members.json': members,
        'sdk-execution.json': dict(first_sdk_ms=SDK_START, steps=n, task_start_ms=0, last_sdk_ms=SDK_START+END)}
    outcome = dict(status='arrived', measured_stop=True, arrived=True, collision=False)
    manifest = dict(status='complete', record=True, step_ms=STEP, last_ms=END, frame_count=n,
                    run_id=token, request_id=token, p2_context=ctx, condition=case, outcome=outcome,
                    deployment=request, snapshot=dict(p2_product=dict(acceptance=False)))
    run = SimpleNamespace(manifest=manifest, path=Path('synthetic/runs')/token, run_id=token,
                          status='complete', sdk_error=None, outcome=outcome)
    rows = []
    previous = None
    status = dict(ok=True, reason='')
    for t in range(0, END+1, STEP):
        seq = t//STEP+1
        stamp = t*1_000_000
        waiting = s.PAUSE <= t < RESUME
        moving = t not in (0, END) and not waiting
        phase = ('preparing' if t == 0 else 'held' if t == HELD else 'stopping' if waiting
                 else 'arrived' if t == END else 'running')
        reason = ('pause_confirmed' if t == HELD else 'stopping_for_pause' if waiting
                  else 'resumed' if t >= RESUME else 'route_activated')
        grant = 1 if not t else 2 if t < s.PAUSE else 3 if waiting else 5 if t == END else 4
        permit = dict(phase=phase, reason=reason, grant=grant, context=ctx, move=moving)
        v = (.15 if STEP < t <= s.PAUSE else .075 if t == s.PAUSE+STEP else
             .04*((t-RESUME)//STEP) if RESUME < t <= MOTION+STEP else 0.)
        since = (t-ZERO if ZERO <= t <= RESUME else max(0, t-MOTION-2*STEP))
        commands, results = [], []
        if t in (s.PAUSE, RESUME):
            commands.append(dict(command='pause' if waiting else 'resume', cause=s.CAUSE,
                                 header=header(ctx, 'supervisor', t, seq*32)))
            results.append(dict(ok=True, reason='revoked' if waiting else 'resumed'))
        obs = dict(header=header(ctx, 'perception', t, seq), complete=True, objects=[])
        previous_receipt = deepcopy(previous['receipt']) if previous else None
        stationary = previous['diagnostics']['stationary_ms'] if previous else None
        packet = dict(now_ms=t, ego=dict(speed=v, measured=True, pose=dict(x=145.),
                                          header=header(ctx, 'vehicle', t, seq)),
                      observations=obs, scene={}, events=commands, receipt=previous_receipt,
                      stationary_ms=stationary, controller_instance=controller if t else None)
        old = w['last_active_instance']
        trace = dict(cycle=seq, observation=seq, context=ctx, vehicle='T100', stamp_ns=stamp,
                     previous_instance=old or None, grant=grant-int(t == END), status=status,
                     path=d.PLUGINS['path'][1], path_used=d.PLUGINS['path'][1],
                     behavior=d.PLUGINS['behavior'][1])
        comp = dict(active=None, attempt=None, published=moving, planner_instance=actual['planner_instance'],
                    controller_instance=controller if t else None, trial=None)
        change = t == RESUME and 'resume_speed' in actual
        rejected = change and mode == 'reject'
        activated = t == STEP or (change and not rejected)
        if t == STEP or change:
            proposed = actual['resume_speed'] if change else speed
            candidate = 2 if change else 1
            failure = s.INIT_FAILURE if rejected else ''
            trial = dict(trace, trial=True, instance=candidate, speed=proposed['id'], speed_used=proposed['id'],
                         reason='speed_on_resume' if change else 'dispatch',
                         state='rejected' if rejected else 'prepared', status=dict(ok=not rejected, reason=failure))
            comp['trial'] = trial
            w.update(last_trial_seq=seq, last_trial_instance=candidate, last_trial_speed=proposed['id'],
                     last_trial_peak_mps=.6 if proposed['id'] == d.CAPPED_SPEED else 1.2,
                     last_trial_activation_failure=failure)
            if change:
                comp['handover'] = dict(candidate=deepcopy(trial), previous_speed=speed['id'],
                                        previous_grant=3, stationary_ns=stationary*1_000_000,
                                        outcome='retained' if rejected else 'switched')
            if activated:
                speed = proposed
                w.update(last_active_instance=candidate, speed=speed['id'],
                         speed_parameters_sha256=speed['parameters_sha256'])
        if moving or t == END:
            attempt = dict(trace, trial=False, instance=w['last_active_instance'],
                           state='activated' if activated else 'continued',
                           speed=speed['id'], speed_used=speed['id'])
            comp.update(attempt=attempt, active=deepcopy(attempt) if moving else None)
            w.update(plans=w['plans']+1, reply_seq=seq)
        ld = dict(valid=True, stop=False, station=5., speed_limit=1.5, source_ns=stamp,
                  deadline_ns=stamp+100_000_000)
        lp = dict(source_ns=stamp, expires_ns=stamp+100_000_000, observation_sequence=seq, accepted=True,
                  timed=[[0, .5]], speed_algorithm=speed['id'], path_algorithm=d.PLUGINS['path'][1])
        product = dict(composition=comp, commit=1, lp_instance=dict(w, slot_clock_ms=t),
                       lp_process_observed=witness.copy(), ld=ld, lp=lp, guard=dict(valid=True, stop=False))
        goal = t >= MOTION+2*STEP
        trajectory = None
        if moving:
            tracks = [dict(source=role, track=kind, usable=True, instance=token,
                           reference=str(previous_receipt['grant']), sequence=seq-int(role == 'c1'),
                           source_ns=stamp-(STEP*1_000_000 if role == 'c1' else 0),
                           deadline_ns=stamp+(STEP if role == 'c1' else 100)*1_000_000)
                      for role, kind in sorted(d.TRACKS)]
            product['feedback'] = dict(context=ctx, evaluated=True, grant=previous_receipt['grant'],
                                       evidence=status, health=status, business=status, tracks=tracks)
            trajectory = dict(header=header(ctx, 'lp', t, seq), grant=grant,
                              behavior='stop' if goal else 'follow', reason='goal_hold' if goal else 'route')
        decision = dict(now_ms=t, permission=permit, event_results=results, trajectory=trajectory,
                        product=product, validation=status, pauses=['supervisor:'+s.CAUSE] if waiting else [])
        receipt = dict(grant=grant, accepted=True, stopped=since >= 1000,
                       at_goal=goal and since >= 1000, header=header(ctx, 'c1', t, seq))
        z = dict(request_seq=seq, controller_pid=24, lease_received=True, lease_enabled=moving,
                 lease_reason='accepted', speed_mps=v, measurement_stamp_ms=t, measurement_sequence=seq,
                 authority_phase=phase, authority_reason=reason, stationary_ms=since,
                 tracker_executed=moving and not goal, trajectory_sequence=seq, trajectory_stamp_ms=t)
        if t == RESUME:
            old = rows[s.PAUSE//STEP-1]['p2']['decision']['trajectory']
            z['revoked_trajectory'] = dict(header=deepcopy(old['header']), prior_grant=old['grant'],
                                           current_grant=grant, at_ms=t, accepted=False, moving=True,
                                           expired=True, reason='lp_sequence_not_increasing')
        if waiting:
            stop_mode = 'controlled' if t < ZERO else 'hard' if t == HELD else 'held'
            stop_reason = 'braking' if t < ZERO else 'stop_unauthorized' if t == HELD else 'zero_speed'
            z['stop'] = dict(mode=stop_mode, reason=stop_reason, brake=1., required_m=.1,
                             available_m=5., remaining_steps=max(0, (ZERO-t)//STEP))
        drive = moving and not goal
        c = dict(receipt=receipt, diagnostics=z, throttle=.1 if drive else 0., steer=0.,
                 brake=0. if drive else 1., target_speed=.5 if drive else 0., reason=phase)
        applied = (dict(source_ms=t-STEP, accepted=True, **{k:previous[k] for k in
                       ('throttle', 'brake', 'steer', 'reason')}) if previous else None)
        p = dict(case_id=case['case_id'], context=ctx, input=packet, decision=decision, control=c,
                 planner_pid=22, product=dict(installation=d.installed_identity(actual)), fault=None, protection='')
        rows.append(dict(sim_ms=t, sdk_ms=t+SDK_START, task_start_ms=0, speed=v, collision=False,
                         failed='', p2=p, execution_receipt=deepcopy(previous_receipt), control=applied,
                         sensor_input=deepcopy(obs), world=dict(ms=t, token=token, epoch=ctx['epoch'],
                                                              entities=[], results=[]),
                         observation=dict(source='S', state='empty', sample_ms=t, expires_ms=t+500, objects=[])))
        previous = c
    events = dict(profile=config['profile'], engineering=True, pause_ms=s.PAUSE, held_ms=HELD,
                  resume_ms=RESUME, measured_resume_ms=MOTION)
    obligations = dict(arrival=True, recovery=True, recovered=True, findings=[], trigger_ms=s.PAUSE,
                       response_ms=s.PAUSE, prohibited_ms=list(range(s.PAUSE, RESUME, STEP)), events=events)
    raw = dict(value=(RESUME-s.PAUSE)/1000, samples=n-1, ms=END, unit='s', verdict='通过')
    supplemental = dict(point_to_point_budget=dict(raw=dict(wait=raw)), deadline_evidence=dict(verified=True))
    metrics = dict(continuous=True, frame_count=n, case_id=case['case_id'], missing_metrics=['wait'],
                   metrics=dict(wait=dict(raw, verdict='缺证', reason='保留原始诊断')), supplementary=supplemental,
                   events=dict(dispatch=0, command=s.PAUSE, c1_stopped=STOP, resumed=MOTION, arrived=END))
    audit = dict(ok=True, issues=[], checked_frames=n, native_frames=n, accepted_frames=n, planner_frames=n,
                 applied_pairs=n-1, guard_frames=0, control_guard_frames=0, route_transitions=0, unconfirmed_frames=0)
    return run, rows, obligations, metrics, audit, files


def _observe(run, rows, obligations, q, audit, files):
    # Only the storage boundary is substituted. Use production case, Reset,
    # plugin selection, process generation, proof, grant and timeline checks.
    with patch.object(catalog, 'secure', lambda path, root: path), \
         patch.object(catalog, 'read', lambda path: files[path.name]):
        return speed_pause.observe(run, rows, obligations, q, audit)


class PauseChronology(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from .cases import compile_case
        source = fixtures.EngineeringSpeed()
        source.setUp()
        source.cases = {mode: compile_case(1, supplement=name) for name, mode in s.PROFILES.items()}
        cls.data = {mode: _sample(source, mode) for mode in source.cases}

    def refused(self, *args):
        result = _observe(*args)
        self.assertIs(result['verified'], False, result)
        self.assertEqual(result['credit_ms'], 0)
        self.assertTrue(result['reason'])
        self.assertNotIn('avoidable_ms', result)

    def test_four_profiles_keep_raw_wait_and_diagnostics(self):
        for mode, args in self.data.items():
            with self.subTest(mode=mode):
                before = deepcopy(args[2:5])
                result = _observe(*args)
                self.assertIs(result['verified'], True, result)
                self.assertEqual(args[2:5], before)
                self.assertEqual(result['raw_wait_ms'], RESUME-s.PAUSE)
                self.assertEqual((result['prior_grant'], result['revoked_grant'], result['resume_grant']),
                                 (2, 3, 4))
                self.assertEqual(result['planner_build_sha256'], 'a'*64)
                self.assertEqual(result['first_zero_ms'], ZERO)
                self.assertEqual(result['first_c1_stopped_ms'], STOP)
                self.assertEqual(result['nav_held_ms'], HELD)
                self.assertEqual(result['first_resume_applied_ms'], RESUME+STEP)
                self.assertEqual(result['first_motion_over_005_ms'], MOTION)
                self.assertEqual(result['response_ms'], MOTION-RESUME)
                self.assertEqual(result['first_sdk_ms'], SDK_START)
                self.assertEqual(result['credit_ms'], 0)
                self.assertNotIn('avoidable_ms', result)
                self.assertNotIn('verdict', result)
                self.assertEqual(result['resume_speed'], d.CAPPED_SPEED if mode in ('switch', 'capped')
                                 else d.DEFAULT_SPEED)
                self.assertEqual(result['resume_instance'], 2 if mode == 'switch' else 1)
                self.assertEqual(result['handover'], {'switch': 'switched', 'reject': 'retained'}.get(mode))

    def test_missing_duplicate_late_and_rebounding_frames(self):
        run, rows, *rest = self.data['native']
        i = RESUME//STEP
        for bad in (rows[:i]+rows[i+1:], rows[:i]+[rows[i-1]]+rows[i+1:],
                    rows[:i-1]+[rows[i], rows[i-1]]+rows[i+1:]):
            self.refused(run, bad, *rest)
        # A complete, in-order stream with two held ticks must still fail even
        # if the accompanying summary was moved forward to agree with the delay.
        bad = rows.copy()
        bad[i] = deepcopy(rows[i-1])
        bad[i].update(sim_ms=RESUME, sdk_ms=RESUME+SDK_START)
        o = deepcopy(rest[0])
        o['events']['resume_ms'] += STEP
        o['prohibited_ms'].append(RESUME)
        self.refused(run, bad, o, *rest[1:])
        with self.assertRaisesRegex(ValueError, '首次可恢复拍'):
            speed_pause._times(bad)
        for t, v in ((ZERO+STEP, .001), (HELD, .01), (RESUME+STEP, .0), (MOTION+STEP, .01)):
            bad = rows.copy()
            i = t//STEP
            bad[i] = deepcopy(rows[i])
            bad[i]['speed'] = bad[i]['p2']['input']['ego']['speed'] = v
            bad[i]['p2']['control']['diagnostics']['speed_mps'] = v
            self.refused(run, bad, *rest)

    def test_sequences_grants_process_and_control_sources(self):
        run, rows, *rest = self.data['switch']
        changes = (
            (STEP, 'p2.decision.product.lp_instance.stage', True),
            (STEP, 'p2.decision.product.commit', True),
            (STEP, 'p2.decision.product.lp_instance.route', True),
            (STEP, 'p2.decision.product.composition.trial.vehicle', 'T200'),
            (RESUME, 'p2.decision.product.composition.handover.candidate.trial', 1),
            (RESUME, 'p2.decision.product.composition.active.instance', 2.0),
            (RESUME, 'p2.decision.product.composition.attempt.previous_instance', True),
            (RESUME, 'p2.decision.product.composition.trial.status.ok', 1),
            (RESUME, 'p2.decision.product.lp.accepted', 1),
            (RESUME, 'p2.decision.product.feedback.grant', 3.0),
            (RESUME, 'p2.decision.product.feedback.context.route', True),
            (RESUME, 'execution_receipt.header.context.route', True),
            (RESUME+STEP, 'p2.control.receipt.stopped', 0),
            (RESUME+STEP, 'p2.decision.trajectory.grant', 4.0),
            (0, 'sim_ms', False), (0, 'p2.decision.product.lp_instance.generation', True),
            (s.PAUSE-STEP, 'sdk_ms', s.PAUSE), (s.PAUSE, 'p2.input.now_ms', s.PAUSE-STEP),
            (s.PAUSE, 'p2.decision.pauses', ['supervisor:'+s.CAUSE, 'other:reason']),
            (s.PAUSE, 'p2.input.events.0.header.sequence', 101),
            (s.PAUSE, 'p2.decision.event_results.0.reason', 'resumed'),
            (s.PAUSE, 'p2.control.diagnostics.stop.remaining_steps', 3),
            (ZERO, 'p2.decision.product.guard.stop', True), (ZERO, 'p2.decision.product.outage', {'x': 1}),
            (ZERO, 'p2.decision.product.ld.speed_limit', 0.), (ZERO, 'p2.input.scene.operation_request', {'id': 1}),
            (STOP, 'p2.control.diagnostics.stationary_ms', 999), (STOP, 'p2.control.receipt.stopped', False),
            (HELD, 'p2.control.receipt.header.expires_ms', RESUME),
            (HELD, 'p2.control.receipt.header.sequence', 1), (HELD, 'p2.control.receipt.grant', 4),
            (RESUME, 'execution_receipt.accepted', 1), (RESUME, 'execution_receipt.grant', 3.),
            (RESUME, 'execution_receipt.accepted', False), (RESUME, 'p2.input.receipt.header.expires_ms', RESUME),
            (RESUME, 'p2.input.receipt.header.source', 'lp'), (RESUME, 'p2.input.stationary_ms', 1000),
            (RESUME, 'p2.decision.permission.grant', 3), (RESUME, 'p2.decision.trajectory.grant', 3),
            (RESUME, 'p2.decision.product.feedback.grant', 4), (RESUME, 'p2.control.receipt.grant', 3),
            (RESUME, 'p2.decision.product.composition.active.trial', True),
            (RESUME, 'p2.decision.product.composition.attempt.instance', 1),
            (RESUME, 'p2.decision.product.lp_instance.generation', 2),
            (RESUME, 'p2.decision.product.lp_instance.old_pid', 23),
            (RESUME, 'p2.decision.product.lp_instance.restart_ms', RESUME),
            (RESUME, 'p2.decision.product.lp_instance.start_ticks', 125),
            (RESUME, 'p2.decision.product.lp_process_observed.same_image', False),
            (RESUME, 'p2.control.diagnostics.controller_pid', 25), (RESUME, 'p2.planner_pid', 23),
            (RESUME, 'p2.control.diagnostics.measurement_sequence', 1),
            (RESUME, 'p2.control.diagnostics.lease_enabled', False), (RESUME, 'p2.control.receipt.accepted', False),
            (RESUME+STEP, 'control.source_ms', HELD), (RESUME+STEP, 'control.accepted', False),
            (MOTION, 'control.throttle', 0.), (MOTION, 'p2.input.observations.complete', False),
            (MOTION, 'p2.decision.product.lp_instance.reply_seq', 1),
            (END, 'p2.decision.product.lp_process_observed.start_ticks', 125),
        )
        for t, field, value in changes:
            with self.subTest(ms=t, field=field):
                bad = rows.copy()
                i = t//STEP
                bad[i] = elem = deepcopy(rows[i])
                *path, key = field.split('.')
                for part in path:
                    elem = elem[int(part) if part.isdigit() else part]
                elem[key] = value
                self.refused(run, bad, *rest)

    def test_consistently_wrong_trial_is_not_a_vehicle_witness(self):
        for profile in ('switch', 'reject'):
            run, rows, *rest = self.data[profile]
            for field, wrong in (('vehicle', 'T200'), ('previous_instance', True), ('grant', 4.0)):
                with self.subTest(profile=profile, field=field):
                    bad = rows.copy()
                    i = RESUME//STEP
                    bad[i] = deepcopy(rows[i])
                    comp = bad[i]['p2']['decision']['product']['composition']
                    comp['trial'][field] = comp['handover']['candidate'][field] = wrong
                    self.refused(run, bad, *rest)

    def test_revoked_trajectory_is_rejected_exactly_on_resume(self):
        run, rows, *rest = self.data['switch']
        i = RESUME//STEP
        key = 'revoked_trajectory'
        for field, value in (('accepted', True), ('accepted', 0), ('expired', False),
                             ('moving', False), ('at_ms', HELD), ('reason', 'unexpected'),
                             ('prior_grant', 3), ('current_grant', 3), ('header', {}),
                             ('missing', None), ('extra', None)):
            with self.subTest(field=field, value=value):
                bad = rows.copy()
                bad[i] = deepcopy(rows[i])
                diag = bad[i]['p2']['control']['diagnostics']
                if field == 'missing':
                    del diag[key]
                elif field == 'extra':
                    bad[i+1] = deepcopy(rows[i+1])
                    bad[i+1]['p2']['control']['diagnostics'][key] = deepcopy(diag[key])
                else:
                    diag[key][field] = value
                self.refused(run, bad, *rest)

    def test_rejected_candidate_cannot_replace_the_adopted_plan(self):
        run, rows, *rest = self.data['reject']
        bad = rows.copy()
        i = RESUME//STEP
        bad[i] = deepcopy(rows[i])
        comp = bad[i]['p2']['decision']['product']['composition']
        comp['active'] = comp['attempt'] = deepcopy(comp['trial'])
        self.refused(run, bad, *rest)
        comp['attempt'].update(trial=False, state='continued', status=dict(ok=True, reason=''))
        self.refused(run, bad, *rest)

    def test_only_explicit_boolean_no_collision_in_both_outcomes_and_each_frame(self):
        run, rows, *rest = self.data['native']
        # bool is an int subclass. Manifest and runtime can compare equal while
        # expressing different safety evidence. Mutate either and both copies.
        for field in ('outcome', 'manifest', 'both', 'frame'):
            for bad in ({}, *({'collision': x} for x in (None, 0, 0., '', [], {}, True, 'false'))):
                with self.subTest(field=field, collision=bad):
                    other = deepcopy(run)
                    other.manifest['outcome'] = deepcopy(other.outcome)
                    data = rows.copy()
                    if field == 'frame':
                        data[-1] = deepcopy(rows[-1])
                        copies = [data[-1]]
                    elif field == 'outcome':
                        copies = [other.outcome]
                    elif field == 'manifest':
                        copies = [other.manifest['outcome']]
                    else:
                        copies = [other.outcome, other.manifest['outcome']]
                    for record in copies:
                        del record['collision']
                        record.update(bad)
                    self.refused(other, data, *rest)

    def test_preserve_failures_and_refuse_wrong_archive_or_score(self):
        run, rows, obligations, q, audit, files = self.data['native']
        failure = deepcopy(q)
        failure['metrics']['wait'].update(verdict='失败', reason='原始失败')
        failure.update(failed_metrics=['wait'], missing_metrics=[])
        before = deepcopy(failure)
        self.assertEqual(_observe(run, rows, obligations, failure, audit, files)['credit_ms'], 0)
        self.assertEqual(before, failure)
        for key, value in [('value', 0.), ('samples', len(rows)), ('verdict', '通过')]:
            changed = deepcopy(q)
            changed['metrics']['wait'][key] = value
            self.refused(run, rows, obligations, changed, audit, files)
        for bad in (dict(audit, issues=[{'reason':'保留错误'}]), dict(audit, ok=False),
                    dict(audit, applied_pairs=len(rows))):
            self.refused(run, rows, obligations, q, bad, files)
        self.refused(run, rows, dict(obligations, prohibited_ms=[]), q, audit, files)
        for freeze in (dict(files['freeze.json'], acceptance=True), dict(files['freeze.json'], interactive=True),
                       self.data['switch'][-1]['freeze.json']):
            self.refused(run, rows, obligations, q, audit, dict(files, **{'freeze.json':freeze}))
        for key, value in [('generation', 2), ('pid', 24), ('start_ticks', 125), ('commit', True),
                           ('last_trial_instance', 2), ('last_trial_speed', 'old-speed'),
                           ('last_trial_peak_mps', 9.), ('last_trial_peak_mps', False),
                           ('last_trial_activation_failure', s.INIT_FAILURE)]:
            changed = deepcopy(files['route.json'])
            changed['reply']['lp_instance'][key] = value
            self.refused(run, rows, obligations, q, audit, dict(files, **{'route.json':changed}))
