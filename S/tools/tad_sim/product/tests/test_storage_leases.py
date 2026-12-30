"""Synthetic clock counterexamples, with no SDK, control service or run."""
from copy import deepcopy
from unittest import TestCase

from product import storage_leases as lease


def fixture():
    run = '1'*32
    context = dict(task=run)
    clock = dict(kind='CLOCK_MONOTONIC', resolution_ns=1, offset_ns=0, namespace='time:[9]')
    steps = [dict(timer=dict(arm_ns=a, arm_done_ns=a+1_000_000, read_before_ns=b))
             for a,b in ((990_000_000,1_610_000_000), (1_615_000_000,1_628_000_000))]
    write = dict(sdk_ms=0, before_ns=1_002_000_000, after_ns=1_600_000_000, blocked_before=0,
                 blocked_after=1, blocked_us_before=0, blocked_us_after=590_000)
    members = dict(planning=dict(pid=11,token=run), control=dict(pid=12,token=run))
    data = dict(dispatch=dict(token=run,clock=clock,coordinator_time_ns=clock['namespace']),
                planning=dict(members['planning'],clock=clock.copy(),steps=steps),
                control=dict(members['control'],clock=clock.copy()),
                writes=dict(token=run,clock='monotonic_ns',steps=[write,{}]))
    span = dict(ms=0,count=1,wait_us=590_000,append_ns=598_000_000,deadline_offset_ns=38_000_000)
    items = {}
    for ms,received,wall in [(0,1.,1_001_000_000), (50,1.625,1_626_000_000)]:
        sample = dict(ms=ms, planner_pid=19,lease_received=True,lease_reason='accepted',lease_closed=False,
                      lease_receive_s=received,lease_gap_s=.625 if ms else None,authority_phase='running',
                      lease_enabled=not ms,tracker_executed=not ms,accepted=not ms)
        auth = dict(context=context,phase='running',grant=2,move=True,reason='source')
        diag = dict(request_seq=ms//50+1,authority_reason='source')
        control = dict(diagnostics=diag,receipt=dict(grant=2))
        frame = dict(resources=dict(wall_ns=wall),p2=dict(context=context,control=control,
                                                          decision=dict(permission=auth)))
        items[ms] = sample, frame
    controls = dict(full_readback=True, samples=[items[0][0]],first_rejected=dict(ms=50),rejected_frames=1)
    return dict(run_id=run, service='test', members=members, data=data, waits=dict(spans=[span],append_count=1),
                controls=controls, read=items.__getitem__)


class LeaseWindows(TestCase):
    def test_outward_rounding_and_conservative_upper_bound(self):
        args = fixture()
        untouched = deepcopy(args['data'])
        result = lease.review(**args)
        row, = result['rows']
        self.assertEqual(lease._bounds(1.), (999_999_999,1_000_000_001))
        self.assertEqual((row['boundary'], row['remainder_upper_ns']), ('crossed',35_000_002))
        self.assertEqual([r['ms'] for r in result['receipts']], [0,50])
        self.assertFalse(result['receipts'][1]['accepted'])
        self.assertTrue(result['receipts'][1]['lease_received'])
        self.assertEqual(args['data'], untouched)

    def test_strict_inequality_and_touching_are_not_confused_with_crossing(self):
        for us, expected in [(0,'uncertain'), (498_000,'uncertain'), (498_001,'crossed')]:
            with self.subTest(us=us):
                args = fixture()
                args['data']['writes']['steps'][0]['blocked_us_after']=us
                args['waits']['spans'][0]['wait_us']=us
                self.assertEqual(lease.review(**args)['rows'][0]['boundary'],expected)
        for end, expected in [(1_499_999_998,'outside'), (1_499_999_999,'uncertain'),
                              (1_500_000_001,'uncertain')]:
            with self.subTest(end=end):
                args = fixture()
                args['data']['writes']['steps'][0].update(after_ns=end, blocked_us_after=400_000)
                args['waits']['spans'][0].update(append_ns=end-1_002_000_000,wait_us=400_000)
                self.assertEqual(lease.review(**args)['rows'][0]['boundary'],expected)

    def test_integer_nanoseconds_survive_beyond_javascript_safe_integer(self):
        self.assertEqual(lease._bounds(float(2**24)),(16_777_215_999_999_998,16_777_216_000_000_004))
        for v in (True, 1, -1., 0., float('inf'), float('nan')):
            with self.assertRaises(ValueError):
                lease._bounds(v)

    def test_last_and_event_waits_do_not_invent_adjacent_pairs(self):
        args = fixture()
        args['data']['writes']['steps'].pop()
        row, = lease.review(**args)['rows']
        self.assertEqual((row['boundary'],row['remainder_upper_ns']), ('last',None))
        args['waits'] = dict(spans=[dict(count=0,ms=0)],append_count=0,between_count=2)
        args['read'] = lambda _: self.fail('no frame wait')
        self.assertEqual(lease.review(**args)['rows'], [])

    def test_a_closed_lease_can_cross_a_clock_boundary_without_rejection(self):
        args = fixture()
        for ms in (0,50):
            p,f = args['read'](ms)
            p.update(accepted=True,authority_phase='fault',lease_closed=True,lease_enabled=False,
                     tracker_executed=False)
            f['p2']['decision']['permission'].update(phase='fault',move=False)
        args['controls'].update(first_rejected=None,rejected_frames=0)
        result = lease.review(**args)
        self.assertEqual(result['rows'][0]['boundary'],'crossed')
        self.assertTrue(all(p['accepted'] and p['lease_closed'] for p in result['receipts']))

    def test_inconsistent_sources_gaps_and_clock_domains_have_no_links(self):
        for mutate in (
            lambda a:a['data']['control']['clock'].update(namespace='time:[10]'),
            lambda a:a['data']['dispatch'].update(coordinator_time_ns='time:[8]'),
            lambda a:a['data']['writes'].update(clock='sim_ms'),
            lambda a:a['data']['writes']['steps'][0].update(blocked_after=2),
            lambda a:a['data']['writes']['steps'][0].update(before_ns=1_000_000_000),
            lambda a:a['data']['planning'].update(token='other'),
            lambda a:a['members']['control'].update(pid=99),
            lambda a:a['controls'].update(full_readback=False),
            lambda a:a['controls'].update(rejected_frames=0),
            lambda a:a['waits']['spans'][0].update(wait_us=1),
            lambda a:a['read'](50)[0].update(planner_pid=999),
            lambda a:a['read'](50)[0].update(lease_gap_s=.5),
            lambda a:a['read'](50)[0].update(lease_enabled=True),
            lambda a:a['read'](50)[0].update(lease_received=False),
            lambda a:a['read'](50)[1]['resources'].update(wall_ns=1_624_000_000),
            lambda a:a['read'](50)[1]['p2']['control']['receipt'].update(grant=5),
            lambda a:a['read'](50)[1]['p2']['decision']['permission'].update(move=False),
            lambda a:a['read'](50)[1]['p2']['control']['diagnostics'].update(request_seq=1),
            lambda a:a['read'](50)[1]['p2']['decision'].pop('permission')):
            with self.subTest(line=mutate.__code__.co_firstlineno):
                args = fixture()
                mutate(args)
                self.assertEqual(set(lease.review(**args)), {'scope','unavailable'})
