"""Real timerfd receipts and counterexamples without loading the SDK or S."""
import errno
import json
import os
from pathlib import Path
import select
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from P2.adapters.simulation import deadline as d


class DeadlineTest(unittest.TestCase):
    def setUp(self):
        self.timer=d.StepDeadline()
        self.addCleanup(self.timer.close)

    def verify(self,row,expired,duration_ns=50_000_000):
        self.assertEqual(json.loads(json.dumps(row,allow_nan=False)),row)
        self.assertIs(row['timeout'],expired)
        self.assertEqual(row['deadline_ns']-row['arm_ns'],duration_ns)
        times=[row[key] for key in ('arm_ns','arm_done_ns','read_before_ns','read_after_ns',
                                    'disarm_before_ns','disarm_after_ns')]
        self.assertTrue(all(type(x) is int and x>0 for x in times))
        self.assertEqual(times,sorted(times))
        if expired:
            self.assertEqual(row['reason'],'timerfd_expired')
            self.assertEqual(row['read_status'],'count')
            self.assertEqual(row['expirations'],1)
            self.assertEqual(row['remaining_ns'],0)
            self.assertGreaterEqual(row['read_after_ns'],row['deadline_ns'])
        else:
            self.assertEqual(row['reason'],'disarmed_with_remaining')
            self.assertEqual(row['read_status'],'would_block')
            self.assertIsNone(row['expirations'])
            self.assertGreater(row['remaining_ns'],0)
            self.assertLessEqual(row['disarm_before_ns'],row['deadline_ns']-row['remaining_ns'])
            self.assertLessEqual(row['deadline_ns']-row['remaining_ns'],row['disarm_after_ns'])

    def wait_expiration(self,fd):
        self.assertEqual(select.select([fd],[],[],.5)[0],[fd])

    def test_short_and_expired_reuse(self):
        fd=None
        for expired in (False,True,False,False):
            self.timer.arm()
            if fd is None:
                fd=self.timer._fd
            self.assertEqual(self.timer._fd,fd)
            self.assertFalse(os.get_blocking(fd))
            self.assertFalse(os.get_inheritable(fd))
            if expired:
                self.wait_expiration(fd)
            self.verify(self.timer.finish(),expired)
        self.assertIsNone(self.timer.close())

    def test_outer_and_inner_have_independent_receipts(self):
        outer=d.StepDeadline(duration_ns=60_000_000_000)
        self.addCleanup(outer.close)
        outer.arm()
        self.timer.arm()
        self.assertNotEqual(outer._fd,self.timer._fd)
        self.verify(self.timer.finish(),False)
        row=outer.finish()
        self.verify(row,False,60_000_000_000)
        self.assertGreater(row['remaining_ns'],50_000_000)

    def test_only_strict_integer_approved_durations(self):
        for value in (True,False,50_000_000.,'60000000000',None):
            with self.subTest(value=value),self.assertRaises(TypeError):
                d.StepDeadline(value)
        for value in (-1,0,49_999_999,50_000_001,59_999_999_999,60_000_000_001):
            with self.subTest(value=value),self.assertRaises(ValueError):
                d.StepDeadline(value)

    def test_repeated_arm_and_unpaired_finish_refused(self):
        self.timer.arm()
        with self.assertRaises(RuntimeError):
            self.timer.arm()
        self.verify(self.timer.finish(),False)
        with self.assertRaises(RuntimeError):
            self.timer.finish()

    def test_expiration_between_read_and_disarm_is_unknown(self):
        self.timer.arm()
        real=d._set
        def delay(fd,deadline):
            self.wait_expiration(fd)
            return real(fd,deadline)
        with patch.object(d,'_set',delay):
            row=self.timer.finish()
        self.assertEqual(row['read_status'],'would_block')
        self.assertEqual(row['remaining_ns'],0)
        self.assertIsNone(row['expirations'])
        self.assertIsNone(row['timeout'])
        self.assertEqual(row['reason'],'expiry_race_unproven')
        self.timer.arm()
        self.verify(self.timer.finish(),False)

    def test_delay_after_disarm_does_not_rewrite_kernel_receipt(self):
        self.timer.arm()
        real=d._set
        def delay(fd,deadline):
            old=real(fd,deadline)
            time.sleep(.06)
            return old
        with patch.object(d,'_set',delay):
            row=self.timer.finish()
        self.assertGreater(row['disarm_after_ns'],row['deadline_ns'])
        self.verify(row,False)

    def test_expired_counter_taken_elsewhere_is_missing(self):
        self.timer.arm()
        fd=self.timer._fd
        self.wait_expiration(fd)
        self.assertEqual(int.from_bytes(os.read(fd,8),sys.byteorder),1)
        row=self.timer.finish()
        self.assertIsNone(row['timeout'])
        self.assertEqual(row['reason'],'expiry_race_unproven')

    def test_bad_reads_do_not_count_as_timely(self):
        for data in (b'',b'x',bytes(8),(2).to_bytes(8,sys.byteorder)):
            with self.subTest(data=data):
                self.timer.arm()
                with patch.object(os,'read',return_value=data):
                    row=self.timer.finish()
                self.assertIsNone(row['timeout'])
                self.assertIsNone(row['remaining_ns'])

    def test_kernel_failures_stay_unknown(self):
        with patch.object(d,'_set',side_effect=OSError(errno.EIO,'arm')):
            self.timer.arm()
        row=self.timer.finish()
        self.assertEqual(row['reason'],'arm_error')
        self.assertIsNone(row['timeout'])
        self.timer.arm()
        with patch.object(d,'_set',side_effect=OSError(errno.EIO,'disarm')):
            row=self.timer.finish()
        self.assertEqual(row['reason'],'disarm_error')
        self.assertIsNone(row['remaining_ns'])
        self.assertIsNone(row['timeout'])
        self.timer.arm()
        with patch.object(os,'read',side_effect=OSError(errno.EIO,'read')):
            row=self.timer.finish()
        self.assertEqual(row['reason'],'read_error')
        self.assertIsNone(row['timeout'])

    def test_external_close_or_flag_change_not_success(self):
        for change in (os.close,lambda fd: os.set_inheritable(fd,True),
                       lambda fd: os.set_blocking(fd,True)):
            self.timer.arm()
            change(self.timer._fd)
            row=self.timer.finish()
            self.assertIsNone(row['timeout'])
            self.assertIsNone(row['read_status'])

    def test_close_active_invalidates_timer(self):
        self.timer.arm()
        row=self.timer.close()
        self.assertEqual(row['reason'],'closed_while_active')
        self.assertIsNone(row['timeout'])
        with self.assertRaises(RuntimeError):
            self.timer.arm()
        self.assertIsNone(self.timer.close())

    def test_pending_count_blocks_reuse(self):
        self.timer.arm()
        self.verify(self.timer.finish(),False)
        fd=self.timer._fd
        d._set(fd,d._clock()+1_000_000)
        self.wait_expiration(fd)
        self.timer.arm()
        row=self.timer.finish()
        self.assertEqual(row['reason'],'timer_not_idle')
        self.assertIsNone(row['timeout'])

    def test_mismatched_remaining_never_accepted(self):
        self.timer.arm()
        real=d._set
        def impossible(fd,deadline):
            real(fd,deadline)
            return 50_000_001
        with patch.object(d,'_set',impossible):
            row=self.timer.finish()
        self.assertEqual(row['reason'],'inconsistent_remaining')
        self.assertIsNone(row['timeout'])


if __name__=='__main__':
    unittest.main()
