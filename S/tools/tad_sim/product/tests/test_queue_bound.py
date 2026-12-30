"""Closed evidence only. These are stream-index examples, never drive receipts."""
from unittest import TestCase

from product.queue_bound import bounds


def fixture(n=7, cap=4, crossings=(3, 4), diagnostics_first=False):
    # SQLite stores all time coordinates as REAL.
    sdk = [('sdk', 0., None, 0.)]
    diag = [('diagnostics', -1., None, None)]
    writes, received = [], []
    blocked = 0
    for i in range(n):
        t = 50*i
        sdk.append(('sdk', float(t), float(t), None))
        diag.append(('diagnostics', float(t), None, None))
        writes.append(dict(sdk_ms=t, before_ns=10*i+1, after_ns=10*i+4,
                           blocked_before=blocked, blocked_after=blocked+int(i in crossings)))
        blocked = writes[-1]['blocked_after']
        received.append(dict(sdk_ms=t, received_ns=10*i+6))
    rows = (diag+sdk if diagnostics_first else sdk+diag) + [('diagnostics', -1., None, None)]
    def queue(limit):
        return dict(received=n+1, committed=n+1, peak_items=min(limit, n+1),
                    max_items=limit, peak_bytes=64, max_bytes=128)
    return dict(rows=[(i+1, *r) for i, r in enumerate(rows)], writes=writes, dispatch=received,
                sdk=dict(queue(cap), live_frames=n, blocked=blocked), diagnostics=queue(2048),
                waits=dict(proven_crossings_ms=[i*50 for i in crossings]))


class QueueBounds(TestCase):
    def test_event_and_frame_heads_include_inflight_and_omit_last_possible_receive(self):
        data = bounds(**fixture())
        self.assertTrue(data['count_only'])
        self.assertEqual(data['untimed_blocks'], 2)
        first, second = data['crossings']
        self.assertEqual((first['kind'], first['head_ms'], first['block'], first['successor_block']),
                         ('event', 0, 1, 2))
        self.assertEqual((first['diagnostics_pending_min'], first['elapsed_min_ns']), (2, 27))
        self.assertEqual((second['kind'], second['head_ms'], second['diagnostics_pending_min'],
                          second['elapsed_min_ns']), ('frame', 0, 3, 37))

    def test_if_bytes_cannot_be_ruled_out_do_not_name_a_head(self):
        args = fixture()
        args['sdk']['peak_bytes'] += 1
        result = bounds(**args)
        self.assertFalse(result['count_only'])
        self.assertEqual(result['crossings'], [])
        self.assertEqual(args['waits']['proven_crossings_ms'], [150, 200])

    def test_short_wait_also_needs_full_queue_and_enough_predecessors(self):
        args = fixture()
        args['waits']['proven_crossings_ms'] = []
        self.assertEqual(bounds(**args)['crossings'], [])
        args['sdk']['peak_items'] -= 1
        with self.assertRaises(ValueError):
            bounds(**args)
        with self.assertRaises(ValueError):
            bounds(**fixture(crossings=(2,)))
        args = fixture(crossings=())
        for w in args['writes']:
            w.update(blocked_before=1, blocked_after=1)
        args['sdk']['blocked'] = 1
        with self.assertRaises(ValueError):
            bounds(**args)
        # Even when byte pressure is plausible, a completely empty queue
        # cannot block its very first event.
        args['sdk']['peak_bytes'] = 96
        with self.assertRaises(ValueError):
            bounds(**args)

    def test_between_waits_use_available_event_positions_only(self):
        args = fixture(crossings=())
        for w in args['writes'][3:]:
            w.update(blocked_before=1, blocked_after=1)
        args['sdk']['blocked'] = 1
        args['rows'].insert(4, (5, 'sdk', 150., None, 150.))
        args['rows'] = [(i+1, *r[1:]) for i, r in enumerate(args['rows'])]
        args['sdk'].update(received=9, committed=9)
        self.assertEqual(bounds(**args)['crossings'], [])
        for w in args['writes'][3:]:
            w.update(blocked_before=2, blocked_after=2)
        args['sdk']['blocked'] = 2
        with self.assertRaises(ValueError):
            bounds(**args)

    def test_only_frames_returned_before_receive_are_counted(self):
        args = fixture(5, 8, (), True)
        # The next frame returns at exactly the receive timestamp.
        args['dispatch'][-2]['received_ns'] = args['writes'][-1]['after_ns']
        args['rows'][4], args['rows'][6] = ((5, 'sdk', 0., None, 0.), (7, 'diagnostics', 200., None, None))
        args['rows'][5] = (6, 'diagnostics', 150., None, None)
        data = bounds(**args)
        self.assertEqual((data['peak']['ms'], data['peak']['pending_frames_min']), (200, 5))
        # Switch to 4 frames indexed before the last diagnostic, so the
        # conservative maximum is at the previous receipt and ties are excluded.
        first = args['rows'][:6]
        ordered = first+args['rows'][7:11]+args['rows'][6:7]+args['rows'][11:]
        args['rows'] = [(i+1, *r[1:]) for i, r in enumerate(ordered)]
        peak = bounds(**args)['peak']
        self.assertEqual((peak['ms'], peak['returned_frames'], peak['indexed_before']), (150, 4, 0))

    def test_sparse_points_include_first_peak_last_and_each_fifteen_seconds(self):
        data = bounds(**fixture(605, 800, (), True))
        self.assertEqual([r['ms'] for r in data['checkpoints']], [0, 15000, 30000, 30200])
        self.assertEqual(data['peak']['pending_frames_min'], 605)

    def test_never_use_inconsistent_or_unbound_evidence(self):
        for edit in (
                lambda a: a['dispatch'][0].update(received_ns=1),
                lambda a: a['writes'][0].update(sdk_ms=False),
                lambda a: a['writes'][3].update(blocked_after=0),
                lambda a: a['rows'].pop(1),
                lambda a: a['rows'].pop(),
                lambda a: a['rows'].__setitem__(0, (1, 'sdk', 0., False, None)),
                lambda a: a['rows'].__setitem__(0, (1, 'sdk', 1., None, 1.)),
                lambda a: a['rows'].__setitem__(0, (1, 'other', 0., 0., None)),
                lambda a: a['rows'].__setitem__(9, (10, 'diagnostics', 51., None, None)),
                lambda a: a['waits'].update(proven_crossings_ms=[150, 150]),
                lambda a: a['waits'].update(proven_crossings_ms=[100]),
                lambda a: a['sdk'].update(peak_items=3),
                lambda a: a['sdk'].update(max_items=5, peak_items=5),
                lambda a: a['diagnostics'].update(peak_items=1),
                lambda a: a['diagnostics'].update(committed=4)):
            with self.subTest(line=edit.__code__.co_firstlineno), self.assertRaises(ValueError):
                args = fixture()
                edit(args)
                bounds(**args)
