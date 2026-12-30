import gc
import unittest
from .step_memory import MemoryWindow


class Memory(unittest.TestCase):
    def test_collect_and_restore(self):
        initial=gc.get_threshold()
        before=list(gc.callbacks)
        record=MemoryWindow()
        record.start()
        try:
            self.assertTrue(gc.isenabled())
            with self.assertRaises(RuntimeError):record.start()
            gc.collect(0)
        finally:
            proof=record.finish()
        self.assertEqual(before,gc.callbacks)
        self.assertEqual(initial,gc.get_threshold())
        self.assertTrue(proof['events'])
        self.assertTrue(all(e['start_ns']<=e['end_ns'] for e in proof['events']))
        self.assertIsNone(record.finish())
