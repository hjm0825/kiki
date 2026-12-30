"""Read-only viewer cannot rely on a historical timer summary after file loss."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from P2.tools.catalog import Catalog, digest


class ProofIntegrity(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.c=Catalog.__new__(Catalog)
        self.c.state=root
        token='a'*32
        self.run=SimpleNamespace(run_id=token,manifest={'frame_count':4},path=root/'runs'/token)
        self.session=root/'sessions'/token
        log='native-profile/log/txsim.INFO.1'
        self.paths={name:self.session/name for name in (
            'control-deadlines.json','planning-deadlines.json','dispatch-deadlines.json',
            'control-stop.json','interval.json','service-ready.json','resume.json')}
        self.paths['local_service.config']=root/'native-profile/sys/local_service.config'
        self.paths['sdk-members.json']=self.run.path/'sdk-members.json'
        resets={'sessions/'+k+'-reset.json':self.session/(k+'-reset.json') for k in ('control','planning')}
        for path in [root/log,*self.paths.values(),*resets.values()]:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b'one')
        sha=sha256(b'one').hexdigest()
        count=dict(run_id=token,frames=4)
        self.report=dict(native_counters=dict(stable_instances=True,log=log,sha256=sha,runs=[count]))
        self.summary=dict(sha256={k:sha for k in self.paths},steps=4,source='linux_timerfd_sdk_and_dispatch_v1',
                          run_id=token,counts_sha256=digest(count))
        self.row=dict(deadline_evidence=dict(verified=True,summary=self.summary),raw_sha256={k:sha for k in resets})

    def problem(self):
        return self.c.deadline_issue(self.report,self.row,self.run)

    def test_current_valid_then_changed(self):
        self.assertFalse(self.problem())
        for key,path in self.paths.items():
            with self.subTest(key=key):
                path.write_bytes(b'two')
                self.assertTrue(self.problem())
                path.write_bytes(b'one')
                self.assertFalse(self.problem())

    def test_missing_source_and_stale_summary(self):
        self.paths['dispatch-deadlines.json'].unlink()
        self.assertTrue(self.problem())
        self.summary['sha256'].pop('dispatch-deadlines.json')
        self.assertTrue(self.problem())

    def test_registration_and_count_must_match(self):
        self.report['native_counters']['runs'][0]['frames']=3
        self.assertTrue(self.problem())
        self.report['native_counters']['runs'][0]['frames']=4
        self.report['native_counters']['stable_instances']=False
        self.assertTrue(self.problem())
