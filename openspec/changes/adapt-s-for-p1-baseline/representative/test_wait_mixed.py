"""同一话题有序并不能单独排除跨周期错配。"""
import unittest
from unittest.mock import patch

import wait_terminal_review as r


class MixedReceiptTests(unittest.TestCase):
    cycles = [(0, None), (4, 0), (4, 1)]

    @staticmethod
    def sample():
        return [(r.CODE, 0, 9, 900), (r.WAIT, 0, 12, 960), (r.CODE, 4, 15, 973),
                (r.CODE, 4, 16, 1001), (r.WAIT, 1, 18, 1007)]

    def test_mixed_not_strict(self):
        rows = self.sample()
        with self.assertRaises(ValueError):
            r.align(self.cycles, rows)
        observed = r.receipt_order(self.cycles, rows)
        self.assertEqual((1,1,2,2,False), tuple(observed[k] for k in
                         ('error_first','wait_first','first_reverse','last_reverse','strict_order')))
        self.assertEqual(observed['actual_sha256'], r.digest(self.sample()))
        self.assertEqual(observed['reverse_cycles_sha256'], r.digest([2]))

    def test_neighbor_boundaries(self):
        rows = self.sample()
        for order in ((0,1,4,2,3),(0,2,3,1,4),(0,2,4,3,1)):
            sample = [rows[j][:2]+rows[i][2:] for i,j in enumerate(order)]
            with self.subTest(order=order), self.assertRaises(ValueError):
                r.receipt_order(self.cycles, sample)

    def test_loss_extra_order_and_values(self):
        rows = self.sample()
        for altered in (rows[:-1],rows + [(r.CODE,0,20,1100)],
                        [(r.CODE,4,9,900)] + rows[1:],
                        rows[:2] + [(r.CODE,3,15,973)] + rows[3:],
                        rows[:2] + [(r.CODE,4,12,973)] + rows[3:],
                        rows[:3] + [(r.CODE,4,16,973)] + rows[4:]):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                r.receipt_order(self.cycles, altered)

    def test_limits_to_recording(self):
        args = [r.MIXED_ORIGIN,r.MIXED_TOKEN,{'after_end_waits':0},r.MIXED_ITEMS,r.MIXED_ACTUAL,r.MIXED_TRACE]
        with patch.object(r,'MIXED_WINDOW', r.digest(args[2])):
            r.check_mixed(*args)
            for i,bad in enumerate(['other','a'*32,{'after_end_waits':1},'',None,dict(r.MIXED_TRACE, strict_order=True)]):
                with self.subTest(i=i), self.assertRaises(ValueError):
                    r.check_mixed(*(args[:i]+[bad]+args[i+1:]))
