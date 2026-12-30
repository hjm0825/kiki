"""Exercise the log transfer in a fresh temporary sandbox, without a simulator."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from P2.adapters.simulation import log_spool as spool


INFO='txsim-local-service.host.invalid-user.log.INFO.20261227-235848.3'
TRAFFIC='txSimTraffic.host.invalid-user.log.WARNING.stlog20261227-235850.25'
PAYLOAD=b'copied byte for byte\x00\xff\n'


def populate(folder):
    for name in ('Enviroment.log','Traffic.log',INFO,TRAFFIC):
        (folder/name).write_bytes(PAYLOAD)
    for name in ('Ego_001-C1MVP_Control.log','Ego_001-P2MVP_Planning.log'):
        (folder/name).touch()
    (folder/'txsim-local-service.INFO').symlink_to(INFO)
    (folder/'UNKNOWN.WARNING').symlink_to(TRAFFIC)


class SpoolTest(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.state=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.ram=self.state/'private-test-root'
        self.ram.mkdir()
        self.dst=self.state/'native-profile/log'
        self.dst.parent.mkdir()
        self.journal=self.state/'native-logs.jsonl'
        stack.enter_context(patch.object(spool,'_RAM',self.ram))
        stack.enter_context(patch.object(spool,'_isolated'))

    def events(self):
        return [json.loads(line) for line in self.journal.read_text().splitlines()]

    def test_success_preserves_existing_directory_bytes_links_and_hashes(self):
        self.dst.mkdir()
        before=self.dst.stat().st_ino
        with spool.native_logs(self.state) as src:
            self.assertTrue(src.is_absolute())
            self.assertEqual(stat.S_IMODE(src.stat().st_mode),0o700)
            self.assertEqual(self.events()[0]['source'],str(src))
            self.assertEqual(self.events()[-1]['event'],'recording')
            populate(src)
            self.assertFalse(list(self.dst.iterdir()))
        self.assertFalse(src.exists())
        self.assertEqual(self.dst.stat().st_ino,before)
        events=self.events()
        self.assertEqual(events[-1]['event'],'verified')
        manifest=events[-2]['entries']
        self.assertEqual(set(manifest),set(os.listdir(self.dst)))
        self.assertEqual(manifest[INFO]['sha256'],hashlib.sha256(PAYLOAD).hexdigest())
        for name,target in [('txsim-local-service.INFO',INFO),('UNKNOWN.WARNING',TRAFFIC)]:
            self.assertEqual(os.readlink(self.dst/name),target)
            self.assertEqual((self.dst/name).read_bytes(),PAYLOAD)
            self.assertEqual(manifest[name]['target'],target)
        self.assertEqual((self.dst/'Ego_001-C1MVP_Control.log').stat().st_size,0)

    def test_interruption_archives_partial_logs_and_retains_source(self):
        with self.assertRaisesRegex(RuntimeError,'coordinator died'):
            with spool.native_logs(self.state) as src:
                (src/'Enviroment.log').write_bytes(PAYLOAD)
                raise RuntimeError('coordinator died')
        self.assertEqual((src/'Enviroment.log').read_bytes(),PAYLOAD)
        self.assertEqual((self.dst/'Enviroment.log').read_bytes(),PAYLOAD)
        events=[e['event'] for e in self.events()]
        self.assertIn('interrupted',events)
        self.assertEqual(self.events()[-1]['phase'],'dispatch')
        self.assertNotIn('verified',events)

    def test_refuse_nonempty_destination_and_existing_journal(self):
        self.dst.mkdir()
        other=self.dst/'prior.log'
        other.write_bytes(PAYLOAD)
        with self.assertRaisesRegex(ValueError,'必须为空'):
            with spool.native_logs(self.state):
                self.fail('dispatch')
        self.assertEqual(other.read_bytes(),PAYLOAD)
        self.assertFalse(list(self.ram.iterdir()))
        other.unlink()
        self.journal.write_bytes(PAYLOAD)
        with self.assertRaises(FileExistsError):
            with spool.native_logs(self.state):
                self.fail('dispatch')
        self.assertEqual(self.journal.read_bytes(),PAYLOAD)

    def test_refuse_symlink_destination(self):
        self.dst.symlink_to(self.ram,target_is_directory=True)
        with self.assertRaises(OSError):
            with spool.native_logs(self.state):
                self.fail('dispatch')
        self.assertFalse(list(self.ram.iterdir()))

    def test_no_overwrite_after_start(self):
        with self.assertRaisesRegex(ValueError,'混入'):
            with spool.native_logs(self.state) as src:
                populate(src)
                (self.dst/INFO).write_bytes(b'foreign')
        self.assertEqual((self.dst/INFO).read_bytes(),b'foreign')
        self.assertEqual((src/INFO).read_bytes(),PAYLOAD)
        self.assertEqual(self.events()[-1]['phase'],'persist')

    def test_refuse_outside_link(self):
        with self.assertRaisesRegex(ValueError,'软链越界'):
            with spool.native_logs(self.state) as src:
                (src/'txsim-local-service.INFO').symlink_to('../'+INFO)
        self.assertTrue(src.exists())
        self.assertFalse(list(self.dst.iterdir()))

    def test_refuse_dangling_link(self):
        with self.assertRaisesRegex(ValueError,'软链缺少'):
            with spool.native_logs(self.state) as src:
                (src/'txsim-local-service.INFO').symlink_to(INFO)
        self.assertTrue(src.exists())

    def test_refuse_hard_link(self):
        outside=self.state/'other.log'
        outside.write_bytes(PAYLOAD)
        with self.assertRaisesRegex(ValueError,'独立文件'):
            with spool.native_logs(self.state) as src:
                os.link(outside,src/'Enviroment.log')
        self.assertEqual(outside.read_bytes(),PAYLOAD)
        self.assertFalse(list(self.dst.iterdir()))

    def test_refuse_non_native_file(self):
        with self.assertRaisesRegex(ValueError,'混入'):
            with spool.native_logs(self.state) as src:
                populate(src)
                (src/'unknown.log').touch()
        self.assertTrue(src.exists())
        self.assertFalse(list(self.dst.iterdir()))

    def test_insufficient_space_prevents_launch(self):
        with patch.object(spool,'_RESERVE',10**30),self.assertRaisesRegex(ValueError,'空间'):
            with spool.native_logs(self.state):
                self.fail('dispatch')
        self.assertFalse(list(self.ram.iterdir()))

    def test_empty_environment_kept_but_not_certified(self):
        with self.assertRaisesRegex(ValueError,'为空'):
            with spool.native_logs(self.state) as src:
                populate(src)
                (src/'Enviroment.log').write_bytes(b'')
        self.assertTrue(src.exists())
        self.assertEqual(self.events()[-1]['phase'],'verify')

    def test_short_destination_write_retains_source_and_trace(self):
        write=os.write
        def short(fd,data):
            return write(fd,data[:3] if data==PAYLOAD else data)
        with patch.object(os,'write',short),self.assertRaisesRegex(OSError,'短写'):
            with spool.native_logs(self.state) as src:
                populate(src)
        self.assertEqual((src/'Enviroment.log').read_bytes(),PAYLOAD)
        self.assertEqual(self.events()[-1]['event'],'failed')
        self.assertEqual(self.events()[-1]['phase'],'persist')
        self.assertEqual(self.events()[-2]['event'],'inventory')

    def test_readback_catches_silent_corruption(self):
        write=os.write
        def corrupt(fd,data):
            return write(fd,b'?'*len(data) if data==PAYLOAD else data)
        with patch.object(os,'write',corrupt),self.assertRaisesRegex(ValueError,'SHA-256'):
            with spool.native_logs(self.state) as src:
                populate(src)
        self.assertEqual((src/'Enviroment.log').read_bytes(),PAYLOAD)
        self.assertNotIn('verified',[e['event'] for e in self.events()])


if __name__=='__main__':
    unittest.main()
