"""Isolated host evidence tests. No S files, simulator or real host process scan."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from P2.tools import capture as cap


class CaptureTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state=Path(tmp.name)
        (self.state/'runs').mkdir()
        self.samples=[]
        self.ticks=threading.Event()
        self.tail=threading.Event()
        self.fourth=threading.Event()
        self.owner=threading.current_thread()
        settings=patch.multiple(cap,S=self.state,host=self.sample,_PERIOD_S=.015,_JOIN_S=2.)
        settings.start()
        self.addCleanup(settings.stop)

    def sample(self):
        n=len(self.samples)
        row=dict(utc=str(n),monotonic_ns=time.monotonic_ns(),cpu_ticks=[n]*8,load=[0]*3,
                 processes={'p2_sim':1} if n else {},coordinator_tree={},
                 psi={'io':['some total='+str(n)]},vmstat={'nr_written':n})
        self.samples.append(row)
        if threading.current_thread() is self.owner and n:
            self.tail.set()
        if n>=1:
            self.ticks.set()
        if n>=4:
            self.fourth.set()
        return row

    def rows(self):
        return list(map(json.loads,(self.state/'host.jsonl').read_text().splitlines()))

    def test_stalled_write_does_not_stall_sampling_and_drains_before_seal(self):
        append=cap._append
        def stalled(fd,row,**kwargs):
            if row['sample_seq']==1:
                self.assertTrue(self.tail.wait(2))
            append(fd,row,**kwargs)
        with patch.object(cap,'_append',stalled),self.assertRaises(SystemExit) as result:
            with cap.capture(self.state,True):
                self.assertTrue(self.fourth.wait(1))
                self.assertEqual(len(self.rows()),1)
                raise SystemExit(0)  # actual runner exit path
        self.assertEqual(result.exception.code,0)
        rows=self.rows()
        self.assertEqual(rows[0]['kind'],'host')
        self.assertTrue(rows[0]['exclusive'])
        self.assertTrue(rows[-1]['end'])
        self.assertEqual(len(rows),len(self.samples))
        for seq,(row,original) in enumerate(zip(rows,self.samples)):
            self.assertEqual(row['sample_seq'],seq)
            self.assertEqual({k:row[k] for k in original},original)
        q=rows[-1]['host_queue']
        self.assertEqual(q['submitted'],len(rows)-2)
        self.assertEqual(q['committed'],q['submitted'])
        self.assertGreaterEqual(q['peak_pending'],2)

    def test_queue_overflow_drains_prefix_without_end(self):
        append=cap._append
        def stalled(fd,row,**kwargs):
            if row['sample_seq']==1:
                self.assertTrue(self.tail.wait(2))
            append(fd,row,**kwargs)
        with patch.object(cap,'_MAX_PENDING',2),patch.object(cap,'_append',stalled):
            with self.assertRaisesRegex(RuntimeError,'队列已满'):
                with cap.capture(self.state,True):
                    self.assertTrue(self.fourth.wait(1))
        rows=self.rows()
        self.assertEqual([s['sample_seq'] for s in rows],list(range(4)))
        self.assertFalse(any(s.get('end') for s in rows))

    def test_short_write_rolls_back_fragment(self):
        write=os.write
        def partial(fd,data):
            if threading.current_thread() is self.owner:
                return write(fd,data)
            return write(fd,data[:9])
        with patch.object(os,'write',partial),self.assertRaisesRegex(RuntimeError,'写入失败') as err:
            with cap.capture(self.state,True):
                self.assertTrue(self.ticks.wait(1))
        self.assertIsInstance(err.exception.__cause__,OSError)
        self.assertEqual([s['sample_seq'] for s in self.rows()],[0])

    def test_final_sync_failure_cannot_leave_a_valid_end(self):
        with patch.object(os,'fsync',side_effect=OSError('sync')),self.assertRaisesRegex(OSError,'sync'):
            with cap.capture(self.state,True):
                self.assertTrue(self.ticks.wait(1))
        self.assertGreaterEqual(len(self.rows()),2)
        self.assertFalse(self.rows()[-1].get('end'))

    def test_sampler_error_reaches_caller(self):
        def failing():
            if threading.current_thread() is not self.owner:
                self.ticks.set()
                raise OSError('stat unavailable')
            return self.sample()
        with patch.object(cap,'host',failing),self.assertRaisesRegex(RuntimeError,'stat unavailable'):
            with cap.capture(self.state,True):
                self.assertTrue(self.ticks.wait(1))
        self.assertEqual(len(self.rows()),1)

    def test_drain_timeout_cannot_seal_late(self):
        append=cap._append
        release=threading.Event()
        waiting=threading.Event()
        writers=[]
        def stalled(fd,row,**kwargs):
            if row['sample_seq']==1:
                writers.append(threading.current_thread())
                waiting.set()
                self.assertTrue(release.wait(2))
            append(fd,row,**kwargs)
        with patch.object(cap,'_append',stalled),patch.object(cap,'_JOIN_S',.15):
            try:
                with self.assertRaisesRegex(RuntimeError,'排空超时'):
                    with cap.capture(self.state,True):
                        self.assertTrue(waiting.wait(1))
            finally:
                release.set()
                for writer in writers:
                    writer.join(1)
                    self.assertFalse(writer.is_alive())
        self.assertFalse(any(s.get('end') for s in self.rows()))

    def test_exclusive_lock_conflict_before_log_creation(self):
        other=self.state/'other'
        other.mkdir()
        with cap.capture(self.state,True):
            with self.assertRaises(BlockingIOError):
                with cap.capture(other,True):
                    self.fail('second dispatch')
        self.assertFalse((other/'host.jsonl').exists())

    def test_other_process_refuses_dispatch_preserving_header(self):
        snapshot=self.sample()
        snapshot['processes']={'ctest':1}
        with patch.object(cap,'host',return_value=snapshot),self.assertRaisesRegex(RuntimeError,'ctest'):
            with cap.capture(self.state,True):
                self.fail('unexpected dispatch')
        self.assertEqual(self.rows()[0]['processes'],{'ctest':1})
        self.assertEqual(len(self.rows()),1)


if __name__=='__main__':
    unittest.main()
