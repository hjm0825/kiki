"""Frozen live authority and original world receipt checks, without a drive."""
from unittest import TestCase
from product.contract import current, request
from product.tests.test_world import IDENT, STATE, command, packet


def preview(**payload):
    return command('preview_pedestrian', **dict(dict(reference='boundary',longitudinal=6,
                                                     lateral=-2,travel=4,speed=1),**payload))


def live(**world):
    view = packet()
    view['frame']['p2']['product']['freeze'] = {**STATE,'can_edit':True,**world}
    return dict(run=dict(status='recording', run_id=IDENT), packet=view)


class FrozenPedestrian(TestCase):
    def test_only_the_current_frozen_engineering_world(self):
        body = preview()
        self.assertEqual(request(body),'preview_pedestrian')
        current(body,live())
        for change in ({'epoch':40},{'run_id':'a'*32},{'revision':4},{'frozen':False},
                       {'source_ms':950},{'can_edit':False},{'draft':{'preview_id':'a'*32}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                current(body,live(**change))
        stale = live()
        stale['run']['status'] = 'complete'
        manual = live()
        manual['packet']['frame']['p2']['product']['operator_actions'] = ['reset']
        for case in (manual, stale):
            with self.assertRaises(ValueError):
                current(body,case)
        with self.assertRaises(ValueError):
            current(dict(body,at_ms=950),live())

    def test_no_coerced_numbers_or_extra_commands(self):
        for change in (dict(lateral=True),dict(speed='4'),dict(speed=0),dict(travel=0),
                       dict(travel=float('inf')),dict(longitudinal=float('nan')),
                       dict(reference='unknown'),dict(steps=1),dict(route=[])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                request(preview(**change))

    def test_undo_names_the_exact_preview(self):
        key='b'*32
        body = command('undo_pedestrian',preview_id=key)
        self.assertEqual(request(body),'undo_pedestrian')
        current(body,live(draft={'preview_id':key}))
        for draft in (None,{'preview_id':'c'*32}):
            with self.assertRaises(ValueError):
                current(body,live(draft=draft))
        with self.assertRaises(ValueError):
            request(command('undo_pedestrian',preview_id=key,steps=1))
