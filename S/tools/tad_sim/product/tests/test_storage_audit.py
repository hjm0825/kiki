"""Independent boundary and corruption checks; no run, vehicle, or recorder is started."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from product import storage_audit as audit


def _queue(diag=False, n=2, events=0):
    received = n if diag else n+events
    q = dict(version='ordered-full-v1', max_items=2048 if diag else 512,
             max_bytes=(32 if diag else 256)*1024**2, peak_items=1, peak_bytes=900,
             received=received, committed=received, blocked=0, blocked_us=0,
             drain_us=9, max_enqueue_us=80000)
    if diag:
        return dict(q, packets_sha256='a'*64)
    return dict(q, live_frames=n, live_max_us=8, live_last_sha256='b'*64)


def _timer(start, read, outer=False):
    deadline = start + (60_000_000_000 if outer else 50_000_000)
    expired = read >= deadline
    return dict(arm_ns=start, arm_done_ns=start+10, deadline_ns=deadline,
                read_before_ns=read, read_after_ns=read+10, disarm_before_ns=read+20,
                disarm_after_ns=read+30, timeout=expired,
                remaining_ns=0 if expired else deadline-read-20,
                expirations=1 if expired else None, read_status='count' if expired else 'would_block',
                reason='timerfd_expired' if expired else 'disarmed_with_remaining')


def _step(z, ms=0):
    return dict(seq=ms//50+1, sdk_ms=ms, completed=True, timer=z)


def _duration(us=31000, after_ms=80, before_ms=40):
    # Deadline 50 ms after arm. Endpoints 40 and 80 give 10 and 30 ms.
    plan = [_step(_timer(1_000_000, (2+after_ms)*1_000_000))]
    row = dict(sdk_ms=0, before_ns=(1+before_ms)*1_000_000, after_ns=(1+after_ms)*1_000_000,
               blocked_before=0, blocked_us_before=0, blocked_after=1, blocked_us_after=us)
    return [row], plan, dict(_queue(n=1), blocked=1, blocked_us=us), {}


class StorageIntervals(TestCase):
    def test_one_wait_must_span_deadline(self):
        args = _duration()
        before = deepcopy(args)
        report = audit._waits(*args)
        self.assertEqual(report['proven_crossings_ms'], [0])
        self.assertEqual(report['append_wait_us'], 31000)
        self.assertEqual(args, before)

    def test_equality_and_shorter_wait_do_not_prove_coverage(self):
        for start, end, maximum in ((40,80,30000), (10,70,40000), (40,60,10000)):
            for us in [0, maximum-1, maximum, maximum+1]:
                with self.subTest(start=start, end=end, us=us):
                    report = audit._waits(*_duration(us, end, start))
                    self.assertTrue(report['spans'][0]['append_straddles'])
                    self.assertEqual(report['proven_crossings_ms'], [0] if us > maximum else [])

    def test_touching_or_outside_deadline_is_not_coverage(self):
        for start, end in ((5,50),(50,80),(10,45),(55,90)):
            result = audit._waits(*_duration(10000, end, start))
            self.assertFalse(result['spans'][0]['append_straddles'])
            self.assertEqual(result['proven_crossings_ms'], [])

    def test_no_wait_even_when_append_takes_a_long_time(self):
        rows, plan, q, events = _duration(0)
        rows[0]['blocked_after'] = q['blocked'] = 0
        self.assertFalse(audit._waits(rows, plan, q, events)['spans'][0]['wait_proven'])

    def test_cumulative_and_frame_corruption(self):
        for key, bad in [('blocked_before',1), ('blocked_after',2), ('blocked_us_after',40001),
                         ('blocked_us_after',-1), ('blocked_us_before',1), ('blocked_after',True),
                         ('before_ns',True), ('sdk_ms',False), ('sdk_ms',50), ('after_ns',82_000_001),
                         ('before_ns',1_000_000), ('after_ns',41_000_000), ('blocked_us_after',1.0)]:
            with self.subTest(key=key, bad=bad):
                rows, plan, q, events = _duration()
                rows[0][key] = bad
                if key == 'blocked_after':
                    q['blocked'] = bad
                if key == 'blocked_us_after':
                    q['blocked_us'] = bad
                with self.assertRaises(ValueError):
                    audit._waits(rows, plan, q, events)

    def test_event_wait_is_never_added_to_append(self):
        rows, plan, q, events = _duration()
        plan.append(_step(_timer(100_000_000, 130_000_000), 50))
        rows.append(dict(sdk_ms=50, before_ns=118_000_000, after_ns=121_000_000,
                         blocked_before=3, blocked_us_before=42000,
                         blocked_after=4, blocked_us_after=43000))
        q.update(live_frames=2, received=4, committed=4, blocked=4, blocked_us=43000)
        events[50] = 2
        result = audit._waits(rows, plan, q, events)
        self.assertEqual(result['append_count'], 2)
        self.assertEqual(result['append_wait_us'], 32000)
        self.assertEqual(result['between'], [dict(before_frame_ms=50,count=2,wait_us=11000)])
        for key, bad in [('blocked_before',0), ('blocked_us_before',30000),
                         ('before_ns',110_000_000), ('blocked_before',4), ('blocked_before',1)]:
            changed = deepcopy(rows)
            changed[1][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit._waits(changed, plan, q, events)
        with self.assertRaises(ValueError):
            audit._waits(rows, plan, q, {0:1,50:1})

    def test_missing_rows_bad_totals_unconfirmed_expiration(self):
        rows, plan, q, events = _duration()
        for key, val in [('received',2),('blocked',0),('blocked_us',30000),
                         ('live_frames',2),('max_enqueue_us',30999)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit._waits(rows, plan, dict(q, **{key:val}), events)
        with self.assertRaises(ValueError):
            audit._waits([], plan, q, events)
        plan[0]['timer']['timeout'] = False
        with self.assertRaises(ValueError):
            audit._waits(rows, plan, q, events)

    def test_sdk_and_diagnostic_limits_and_receipts(self):
        sdk, diag = _queue(events=3), _queue(True)
        m = dict(write_queue=sdk, frame_count=2, event_count=3, events_complete=True,
                 live_publication='ordered-display-v1')
        good = dict(queues=dict(sdk=sdk, diagnostics=diag))
        self.assertEqual(audit._queues(m, good), (sdk,diag))
        for role in ['sdk','diagnostics']:
            for key, val in [('received',True),('committed',0),('peak_items',True),
                             ('max_items',2049),('max_bytes',1),('blocked',-1),('blocked_us',1),
                             ('drain_us',0.0),('peak_bytes',2**31),('max_enqueue_us',None)]:
                with self.subTest(role=role, key=key), self.assertRaises(ValueError):
                    changed = deepcopy(good)
                    changed['queues'][role][key] = val
                    audit._queues(dict(m,write_queue=changed['queues']['sdk']), changed)
        for key, bad in [('live_frames',True),('live_last_sha256','p'*64),('live_max_us',False)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                broken = dict(sdk, **{key:bad})
                audit._queues(dict(m, write_queue=broken), dict(queues=dict(sdk=broken,diagnostics=diag)))
        with self.assertRaises(ValueError):
            audit._queues(dict(m,write_queue=dict(sdk,peak_items=2)),good)


def _clocks():
    data = {role:dict(steps=[]) for role in ('control','planning','dispatch','writes')}
    native = dict(frames=2, control=dict(time_out=0), planning=dict(time_out=1))
    samples = []
    for i in range(2):
        ms, t = 50*i, 3_000_000 + 90_000_000*i
        duration = 70_000_000 if i == 0 else 4_000_000
        data['control']['steps'].append(_step(_timer(t,t+200_000), ms))
        data['planning']['steps'].append(_step(_timer(t+400_000,t+400_000+duration), ms))
        data['writes']['steps'].append(dict(sdk_ms=ms))
        incoming = t+500_000+duration
        modules = [dict(name=name, feedback='', ec=int(role=='planning' and i==1),
                        elapsedTime=0 if role == 'control' else duration//1_000_000)
                   for role,name in audit.timing.ROLES.items()]
        payload = dict(stepMessage=dict(timestamp=ms), moduleStatus=modules, ec=900 if i else 0)
        step = dict(seq=i+1, sdk_ms=ms, received_ns=incoming, packet_sha256=audit._digest(payload),
                    control=_timer(10000+1000*i,incoming+20,True),
                    planning=_timer(10200+1000*i,incoming+80,True))
        data['dispatch']['steps'].append(step)
        samples.append(dict(source='coordinator', quality='recorded', gaps={}, sim_ms=ms,
                            sample_ms=ms, value=dict(packet=payload, monotonic_ns=incoming+500)))
    return data, samples, native, 1, dict(start_ns=50,end_ns=100), 1_000_000, 350_000_000


class IndependentClocks(TestCase):
    def test_one_shot_only(self):
        report = audit._clocks(*_clocks())
        self.assertEqual(report['expirations_ms'], dict(planning=[0], control=[]))
        self.assertEqual(report['native_max_ms'], dict(planning=70, control=0))

    def test_no_timeout_from_inferred_duration_or_native_count(self):
        for field, value in [('expirations',True),('expirations',0),('timeout',1),
                             ('read_status','would_block'),('remaining_ns',False),
                             ('reason','disarmed_with_remaining'),('deadline_ns',999)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                args = _clocks()
                args[0]['planning']['steps'][0]['timer'][field] = value
                audit._clocks(*args)
        for role in ('control','planning'):
            with self.subTest(role=role), self.assertRaises(ValueError):
                args = _clocks()
                args[2][role]['time_out'] ^= 1
                audit._clocks(*args)

    def test_disordered_or_incomplete(self):
        for key, val in [('seq',True),('sdk_ms',50),('completed',1)]:
            args = _clocks()
            args[0]['planning']['steps'][0][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit._clocks(*args)
        args = _clocks()
        args[0]['dispatch']['steps'][0]['received_ns'] = 300
        with self.assertRaises(ValueError):
            audit._clocks(*args)
        args = _clocks()
        args[0]['control']['steps'].pop()
        with self.assertRaises(ValueError):
            audit._clocks(*args)

    def test_dispatch_packet_and_window(self):
        for mutation in ('digest','outer','overlap','packet','sample'):
            args = _clocks()
            data,samples = args[:2]
            entry = data['dispatch']['steps'][0]
            if mutation == 'digest':
                entry['packet_sha256'] = '0'*64
            elif mutation == 'outer':
                entry['control']['remaining_ns'] = 2_000_000
            elif mutation == 'overlap':
                data['control']['steps'][1]['timer'] = data['control']['steps'][0]['timer']
            elif mutation == 'sample':
                samples[0]['sample_ms'] = False
            else:
                packet = samples[0]['value']['packet']
                packet['moduleStatus'][1]['timeout'] = False
                entry['packet_sha256'] = audit._digest(packet)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                audit._clocks(*args)


def _input():
    ident = 'c'*32
    meta = dict(acceptance=False, ego='Ego_001', version='P2.0.0', controller_version='C1.0.0',
                build='1'*64, slot=1, repeat=1, condition_hash='2'*64, case_id='S01-'+'b'*16)
    condition = dict(slot=1, rep=1, case_id=meta['case_id'], cid=meta['condition_hash'])
    members = {k:dict(pid=pid, token=ident, runtime_instance=f'{ident}/{pid}/100',
                       manifest_digest='3'*64, identity=dict(role=k,build_sha256=meta['build']))
               for k,pid in [('planning',23),('control',22)]}
    members['control']['identity']['engineering_edit'] = dict(parameters_sha256='4'*64)
    origin = dict(run_id=ident, case_id=meta['case_id'], repeat=1, slot=1, cid=meta['condition_hash'])
    outcome = dict(collision=False, status='failed')
    stop = dict(pid=22)
    manifest = dict(snapshot=dict(p2_product=meta), frame_count=3, mode='formal', record=True,
                    recording='locked', schema=2, outcome=deepcopy(outcome), condition=condition,
                    binding={k:dict(identity=deepcopy(v['identity'])) for k,v in members.items()})
    run = SimpleNamespace(manifest=manifest, run_id=ident, outcome=deepcopy(outcome))
    loaded = dict(run_id=ident, acceptance=False, frames=3, members=deepcopy(members),
                  proof=dict(input_digest='3'*64))
    audit = dict(status='complete', frames=3, audit=dict(status='verified',gaps=[]),
                 control_sdk=deepcopy(stop), outcome=deepcopy(outcome))
    frozen = dict(acceptance=False, step_ms=50, cases=[deepcopy(condition)],
                  versions={k:deepcopy(v['identity']) for k,v in members.items()})
    return run, loaded, members, audit, frozen, origin, stop


class SourceIdentity(TestCase):
    def test_cross_run_and_missing_receipts(self):
        args = _input()
        audit._source(*args)
        for where, key, wrong in [(1,'run_id','d'*32), (1,'acceptance',0), (3,'status','interrupted'),
                                  (4,'acceptance',True), (5,'cid','9'*64), (5,'repeat',True),
                                  (5,'slot',2), (6,'pid',23)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                args = _input()
                args[where][key] = wrong
                audit._source(*args)

    def test_aggregate_receipts_do_not_replace_single_source(self):
        for issue in ['manifest','profile','identity','generation','gaps','outcome','mixed']:
            args = _input()
            run,loaded,members,receipt,frozen = args[:5]
            if issue == 'manifest':
                loaded['proof']['input_digest'] = '5'*64
            elif issue == 'profile':
                frozen['cases'][0]['rep'] = 2
            elif issue == 'identity':
                loaded['members']['control']['pid'] = 23
            elif issue == 'generation':
                for m in (loaded['members'],members):
                    m['control']['runtime_instance'] = 'c'*32+'/23/100'
            elif issue == 'gaps':
                receipt['audit']['gaps'] = ['ack missing']
            elif issue == 'outcome':
                run.manifest['outcome']['collision'] = 0
            else:
                frozen['versions']['planning']['build_sha256'] = '9'*64
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                audit._source(*args)


def _control():
    run, _, members = _input()[:3]
    ctx = dict(task=run.run_id, ego='Ego_001')
    diag = dict(origin='c1_simulation_adapter', request_seq=2, measurement_sequence=2,
                measurement_stamp_ms=50, controller_pid=22, ros_domain=156, service='/c1',
                wire_version=3, controller=deepcopy(members['control']['identity']),
                lease_received=True, lease_enabled=False, lease_closed=False, tracker_executed=False,
                lease_reason='accepted', lease_receive_s=3.0, lease_gap_s=2., stationary_ms=0,
                authority_phase='running')
    header = dict(source='c1', instance=ctx['task'], stamp_ms=50, sequence=2, version=1, expires_ms=150, context=deepcopy(ctx))
    receipt = dict(accepted=False, stopped=False, header=header)
    control = dict(diagnostics=diag, receipt=receipt, reason='c1_lease_expired_or_withheld')
    p = dict(control=control, origin='S/TAD Sim SDK + T100 simulation', planner_pid=89, context=deepcopy(ctx))
    frame = dict(sim_ms=50, sdk_ms=50, p2=p, resources=dict(wall_ns=3_000_001_000))
    return frame, 50, ctx, members, '/c1', dict(arm_done_ns=2_999_999_000), 3_000_002_000


def _comparison():
    args = _control()
    current = audit._receipt(*args)
    pre = dict(current, ms=0, lease_receive_s=1., lease_gap_s=None, accepted=True, reason='tracking',
               tracker_executed=True, lease_enabled=True)
    post = dict(current, ms=100, lease_receive_s=5., lease_gap_s=2., accepted=True, reason='fault',
                authority_phase='fault', lease_closed=True)
    first = dict(ms=50, reason=current['reason'], lease_gap_s=2.)
    ledger = dict(first_rejected=first, frames=3, accepted_frames=2, planner_pid=89, controller_pid=22,
                  tracker_frames=1, parameters_sha256='4'*64)
    failures = [(50, 'control_rejected:'+current['reason'])]
    return {0:pre,50:current,100:post}, {0,50,100}, failures, ledger, args[3], 100


class ControlReceipts(TestCase):
    def test_receive_is_not_permission_or_execution(self):
        r = audit._compare(*_comparison())
        self.assertEqual(r['rejected_frames'], 1)
        self.assertEqual(r['first_rejected']['ms'], 50)
        self.assertTrue(r['samples'][1]['lease_received'])
        self.assertFalse(r['samples'][1]['accepted'])
        self.assertTrue(r['samples'][2]['accepted'])
        self.assertFalse(r['samples'][2]['lease_enabled'])

    def test_missing_aggregate_does_not_claim_zero_rejections(self):
        samples, points, failures, _, members, last = _comparison()
        r = audit._compare(samples, points, failures, None, members, last)
        self.assertFalse(r['full_readback'])
        self.assertIsNone(r['rejected_frames'])

    def test_reject_substitutions(self):
        for key, val in [('controller_pid',99), ('measurement_sequence',1), ('request_seq',True),
                         ('service','/old'), ('lease_receive_s',float('nan')), ('lease_receive_s',2.8),
                         ('lease_received',1), ('lease_enabled',True), ('lease_gap_s',False),
                         ('lease_gap_s',float('inf')), ('lease_gap_s',0), ('tracker_executed',True),
                         ('controller',{}), ('stationary_ms',False)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                args = _control()
                args[0]['p2']['control']['diagnostics'][key] = val
                audit._receipt(*args)
        for key, val in [('stamp_ms',0), ('source','another'), ('sequence',3), ('instance','f'*32),
                         ('expires_ms',50), ('expires_ms',151), ('version',True), ('version',2)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                args = _control()
                args[0]['p2']['control']['receipt']['header'][key] = val
                audit._receipt(*args)
        for accepted in [True, 0, None]:
            args = _control()
            args[0]['p2']['control']['receipt']['accepted'] = accepted
            with self.subTest(accepted=accepted), self.assertRaises(ValueError):
                audit._receipt(*args)

    def test_wrong_gap_first_refusal_or_count(self):
        for issue in ['gap','pid','substitute','duplicate','receipt','count','incomplete','relabel']:
            args = _comparison()
            samples, _, failures, ledger = args[:4]
            if issue == 'gap':
                samples[50]['lease_receive_s'] += .01
            elif issue == 'pid':
                samples[100]['planner_pid'] = 90
            elif issue == 'substitute':
                ledger['first_rejected']['reason'] = 'other'
            elif issue == 'duplicate':
                samples[100]['accepted'] = False
            elif issue == 'receipt':
                ledger['first_rejected']['lease_gap_s'] = -1
            elif issue == 'count':
                ledger['accepted_frames'] = 3
            elif issue == 'incomplete':
                ledger['tracker_frames'] = False
            else:
                failures[0] = (50,'control_rejected:other')
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                audit._compare(*args)
