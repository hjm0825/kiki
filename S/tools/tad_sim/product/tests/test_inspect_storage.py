from unittest import TestCase
from product.inspect_storage import HZ, STEP_NS, observe


class Storage(TestCase):
    def test_exact_deadline_resets_the_full_streak(self):
        rows = iter([1]*(HZ-1)+[STEP_NS]+[1]*HZ)
        result = observe(lambda:next(rows))
        self.assertEqual(len(result['sample_ns']),2*HZ)
        self.assertEqual(result['consecutive'],HZ)
        self.assertTrue(result['ready'])

    def test_persistent_pressure_and_invalid_samples(self):
        result = observe(lambda:STEP_NS+1)
        self.assertFalse(result['ready'])
        self.assertEqual(len(result['sample_ns']),HZ*10)
        for invalid in (True,0,-1,1.0):
            with self.assertRaises(ValueError):
                observe(lambda:invalid)

    def test_partial_recovery_is_not_a_healthy_window(self):
        result = observe(lambda:1, maximum=HZ-1)
        self.assertFalse(result['ready'])
