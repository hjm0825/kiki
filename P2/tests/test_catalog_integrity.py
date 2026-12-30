"""Regression tests for the read-only P2 report and native playlist.

Only the SDK reader is doubled. Dispatch, GP responses, archive bytes and report
digests live in a new temporary directory for each test, never under S/runs.
"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from P2.adapters.simulation.scenarios import SITE, context, digest, header, pose
from P2.tools import catalog


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False) + '\n', encoding='utf-8')


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


class SmallRun:
    """Stand in for the already audited SDK stream, not the catalog checks."""

    def __init__(self, root, token):
        self.path = root / token
        self.manifest = catalog.read(self.path / 'manifest.json')
        self.run_id = self.manifest['run_id']
        self.status = self.manifest['status']
        self.outcome = self.manifest['outcome']

    def listing(self):
        return dict(run_id=self.run_id, status=self.status, outcome=self.outcome,
                    snapshot=self.manifest['snapshot'], first_ms=0, last_ms=50, frame_count=2,
                    sdk_members={k: self.manifest['binding'][k]['identity']
                                 for k in ('planning', 'control')})

    def audit(self):
        return dict(status='verified', gaps=[])


class CatalogIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'p2-mvp-fixture'
        self.root.mkdir()
        self.dispatch = self.root / 'dispatch.jsonl'
        self.report = self.root / 'assessment.json'
        self.plan = self.root / 'freeze.json'
        self.mock_reader = patch.object(catalog, 'read_run', SmallRun)
        self.mock_reader.start()
        self.addCleanup(self.mock_reader.stop)
        self.versions = dict(planning=dict(version='P2.0.0-MVP', build_sha256='c' * 64,
                                           interface='p2-simulation-v3'),
                             control=dict(version='C1.0.0'), sources={})
        cases = [dict(case_id='M01'), dict(case_id='M03')]
        freeze = dict(site=SITE, versions=self.versions, cases=cases, repetitions=1, step_ms=50,
                      gates=dict(rules='e' * 64))
        save(self.plan, freeze)
        rows = [self.make_record(case, letter * 32) for case, letter in zip(cases, 'ab')]
        self.first = self.root / 'runs' / rows[0]['run_id']
        self.dispatch.write_text(''.join(json.dumps({k: row[k] for k in ('case_id', 'repeat', 'run_id')})
                                          + '\n' for row in rows), encoding='utf-8')
        self.data = dict(campaign=self.root.name, official=True, freeze_digest=digest(freeze),
                         dispatch_sha256=checksum(self.dispatch), runs=rows)
        save(self.report, self.data)

    def make_record(self, case, token):
        run = self.root / 'runs' / token
        session = self.root / 'sessions' / token
        run.mkdir(parents=True)
        session.mkdir(parents=True)
        meta = dict(case_id=case['case_id'], repeat=1)
        ctx = context(token, case, self.versions['planning']['build_sha256'])
        binding = {k: dict(identity=self.versions[k]) for k in ('planning', 'control')}
        ok = case['case_id'] != 'M03'
        reply = dict(check=dict(ok=ok, reason='ok' if ok else 'unreachable:B'),
                     permission=dict(context=ctx, move=False))
        if ok:
            reply['route'] = dict(header=header(ctx, 'gp', 0, 1),
                                  samples=[dict(pose=pose(x, 0, 0)) for x in (0, 1)])
        save(run / 'route.json', dict(reply=reply))
        outcome = dict(status='arrived' if ok else 'rejected', reason='goal_stopped' if ok else
                       'unreachable:B', arrived=ok, collision=False, measured_stop=True)
        save(run / 'manifest.json', dict(run_id=token, request_id=token, p2_context=ctx,
             condition=case, snapshot=dict(bundle_id=SITE, p2_mvp=meta), binding=dict(ego='Ego_001', **binding),
             status='complete', outcome=outcome, mode='formal', frame_count=2, step_ms=50,
             last_ms=50, events_complete=True))
        for name in ('sdk-members.json', 'sdk-execution.json', 'history.db', 'sdk.blocks',
                     'diagnostics.blocks', 'audit.json'):
            save(run / name, dict(token=token))
        for stem in ('control-deadlines', 'planning-deadlines', 'dispatch-deadlines', 'planning-reset',
                     'control-reset', 'control-stop', 'native-pose', 'interval', 'service-ready', 'resume'):
            save(session / (stem + '.json'), dict(token=token))
        raw = {p.name: checksum(p) for p in run.iterdir()}
        raw.update({'sessions/' + p.name: checksum(p) for p in session.iterdir()})
        return dict(**meta, run_id=token, outcome=outcome, complete=True, expected=True,
                    frames=2, last_ms=50, at_ms=50, verdict='功能符合', reason=outcome['reason'],
                    functional=dict(ok=True, triggered=True, violations=[]), audit=dict(ok=True),
                    safety=dict(known=True, observed=False), raw_sha256=raw,
                    evidence=dict(archive=dict(raw), markers=[]),
                    metrics=dict(case_id=case['case_id'], frame_count=2, rules_sha256='e' * 64,
                                 metrics=dict(jerk=dict(verdict='通过', value=1)), service_metrics={}))

    def rows(self, assessed=True):
        return list(catalog.Catalog(self.root).rows(use_assessment=assessed))

    def assert_playable(self, pair):
        item, listing = pair
        self.assertIs(item['complete'], True, item)
        self.assertIs(listing['snapshot']['p2_mvp']['complete'], True)

    def assert_blocked(self, pair):
        item, listing = pair
        self.assertIs(item['complete'], False, item)
        if listing:
            self.assertIs(listing['snapshot']['p2_mvp']['complete'], False)
        self.assert_no_pass(item)

    def assert_no_pass(self, item):
        self.assertNotIn('功能符合', item['verdict'])
        self.assertNotIn('通过', item['verdict'])
        self.assertTrue(item.get('reason'))
        self.assertFalse(any(m.get('verdict') == '通过' for m in item.get('metrics', {}).values()))

    def assert_original(self):
        pairs = self.rows()
        self.assertEqual(len(pairs), 2)
        for pair in pairs:
            self.assert_playable(pair)
            self.assertEqual(pair[0]['verdict'], '功能符合')
            self.assertEqual(pair[0]['metrics']['jerk']['verdict'], '通过')

    def test_changed_archive_or_missing_hash_rejects_only_stale_conclusions(self):
        self.assert_original()
        row = self.data['runs'][0]
        for name in ('manifest.json', 'route.json', 'sdk.blocks', 'sessions/native-pose.json'):
            for corruption in ('mismatch', 'missing'):
                with self.subTest(name=name, corruption=corruption):
                    for index in (row['raw_sha256'], row['evidence']['archive']):
                        if corruption == 'missing':
                            del index[name]
                        else:
                            index[name] = '0' * 64
                    save(self.report, self.data)
                    bad, unaffected = self.rows()
                    self.assert_no_pass(bad[0])
                    self.assert_playable(unaffected)
                    self.assertEqual(unaffected[0]['verdict'], '功能符合')
                    path = (self.root / 'sessions' / row['run_id'] / name.split('/')[1]
                            if name.startswith('sessions/') else self.first / name)
                    for index in (row['raw_sha256'], row['evidence']['archive']):
                        index[name] = checksum(path)

    def test_failure_with_matching_archive_hash_cannot_inherit_success(self):
        self.assert_original()
        path = self.first / 'manifest.json'
        manifest = catalog.read(path)
        manifest['outcome'].update(status='failed', arrived=False, reason='control_rejected')
        save(path, manifest)
        row = self.data['runs'][0]
        row['raw_sha256'][path.name] = row['evidence']['archive'][path.name] = checksum(path)
        save(self.report, self.data)
        failed, other = self.rows()
        self.assert_playable(failed)
        self.assert_no_pass(failed[0])
        self.assertIn('失败', failed[0]['verdict'])
        self.assert_playable(other)  # M03 legitimately rejected the goal without a route.
        self.assertEqual(other[0]['verdict'], '功能符合')

    def test_changed_dispatch_digest_preserves_bound_replay_but_not_metrics(self):
        self.assert_original()
        self.dispatch.write_bytes(self.dispatch.read_bytes().replace(b': ', b':'))
        for pair in self.rows():
            self.assert_playable(pair)
            self.assert_no_pass(pair[0])

    def test_lost_dispatch_does_not_authorize_orphans(self):
        self.assert_original()
        self.dispatch.unlink()
        for assessed in (True, False):
            pairs = self.rows(assessed)
            self.assertEqual(len(pairs), 2)
            for pair in pairs:
                self.assert_blocked(pair)
                self.assertNotEqual(pair[0]['verdict'], '未执行')

    def test_invalid_gp_binding_blocks_both_entries_but_not_m03(self):
        self.assert_original()
        path = self.first / 'route.json'
        original = path.read_bytes()
        for target in ('permission', 'header', 'samples'):
            with self.subTest(target=target):
                record = json.loads(original)
                reply = record['reply']
                if target == 'permission':
                    reply['permission']['context']['task'] = 'b' * 32
                elif target == 'header':
                    reply['route']['header']['context']['task'] = 'b' * 32
                else:
                    reply['route']['samples'] = []
                save(path, record)
                for assessed in (True, False):
                    bad, other = self.rows(assessed)
                    self.assert_blocked(bad)
                    self.assert_playable(other)

    def test_unavailable_manifest_and_unfinished_recordings_never_play(self):
        self.assert_original()
        path = self.first / 'manifest.json'
        original = path.read_bytes()
        for state in ('recording', 'interrupted', 'wrong_task', 'missing'):
            with self.subTest(state=state):
                value = json.loads(original)
                if state == 'wrong_task':
                    value['p2_context']['task'] = 'b' * 32
                else:
                    value['status'] = state
                save(path, value)
                if state == 'missing':
                    path.unlink()
                for assessed in (True, False):
                    bad, other = self.rows(assessed)
                    self.assert_blocked(bad)
                    self.assert_playable(other)

    def test_unsupported_slot_has_explicit_non_playable_entry(self):
        self.assert_original()
        self.report.unlink()
        plan = catalog.read(self.plan)
        plan['cases'].append(dict(case_id='M99'))
        save(self.plan, plan)
        first, second, unknown = self.rows()
        self.assert_playable(first)
        self.assert_playable(second)
        self.assert_blocked(unknown)
        self.assertIn('不支持', unknown[0]['verdict'] + unknown[0]['reason'])

    def test_progress_is_bound_to_this_failed_dispatch_and_never_admits_replay(self):
        self.assert_original()
        log = self.root / 'progress.log'
        line = self.dispatch.read_text().splitlines()[0]
        start = 'START '+str(json.loads(line))+'\n'
        failure = 'ValueError: TAD Sim run 调度失败 (3000) Ego_001-P2MVP_Planning (3) 终点实收不一致\n'
        (self.first/'manifest.json').unlink()
        for content in (failure, start+failure[:-1], start+'END failed\n'+failure,
                        start.replace('a'*32, 'c'*32)+failure):
            with self.subTest(content=content):
                log.write_text(content)
                bad, good = self.rows()
                self.assert_blocked(bad)
                self.assertNotIn('dispatch_error',bad[0])
                self.assert_playable(good)
        log.write_text(start+failure)
        bad, good = self.rows()
        self.assert_blocked(bad)
        self.assertIn('终点实收不一致',bad[0]['reason'])
        self.assertIn('manifest.json',bad[0]['recording_error'])
        self.assertEqual(bad[0]['dispatch_error'],failure.strip())
        self.assertNotIn('dispatch_error',good[0])
        self.assert_playable(good)

    def test_assessment_not_bound_to_campaign_cannot_override_valid_recordings(self):
        self.assert_original()
        for key, value in [('campaign','another-run'), ('freeze_digest','0'*64), ('runs',[])]:
            with self.subTest(key=key):
                save(self.report,{**self.data,key:value})
                for pair in self.rows():
                    self.assert_playable(pair)
                    self.assert_no_pass(pair[0])
        self.report.write_bytes(b'{"runs":')
        for pair in self.rows():
            self.assert_playable(pair)
            self.assert_no_pass(pair[0])

    def test_no_pass_with_conflicting_trigger_audit_or_safety_details(self):
        self.assert_original()
        for group, key, value in [('functional','triggered',False),('audit','ok',False),
                                  ('safety','known',False),('safety','observed',True),
                                  ('metrics','frame_count',3),('metrics','rules_sha256','0'*64)]:
            with self.subTest(group=group,key=key):
                sample = json.loads(json.dumps(self.data))
                sample['runs'][0][group][key] = value
                save(self.report,sample)
                mismatch, valid = self.rows()
                self.assert_playable(mismatch)
                self.assert_no_pass(mismatch[0])
                self.assertEqual(valid[0]['verdict'],'功能符合')

    def test_wrong_archive_in_second_copy_stops_display_of_old_success(self):
        self.assert_original()
        self.data['runs'][0]['evidence']['archive']['history.db'] = '0'*64
        save(self.report,self.data)
        item, valid = self.rows()
        self.assert_playable(item)
        self.assert_no_pass(item[0])
        self.assert_playable(valid)

    def test_planner_timer_missing_or_unconfirmed_never_credits_timeout(self):
        self.assert_original()
        plan = catalog.read(self.plan)
        plan['versions']['sources']['adapters/simulation/deadline.py'] = '2'*64
        save(self.plan,plan)
        self.data['freeze_digest'] = digest(plan)
        target = self.data['runs'][0]
        for name in ('planning.timeout','control.timeout'):
            target['metrics']['metrics'][name] = dict(verdict='通过', value=0)
        for proof in (None, {'verified':False, 'error':'missing'}):
            if proof:
                target['deadline_evidence'] = proof
            save(self.report,self.data)
            record = self.rows()[0][0]
            self.assertIn('时限缺证',record['verdict'])
            for name in ('planning.timeout','control.timeout'):
                self.assertEqual(record['metrics'][name]['verdict'],'缺证')
                self.assertIsNone(record['metrics'][name]['value'])

    def test_bad_stamp_or_unrecognized_claim(self):
        self.assert_original()
        self.data['runs'][0]['verdict'] = '通过'
        save(self.report,self.data)
        self.assert_no_pass(self.rows()[0][0])
        path = self.first/'route.json'
        obj = catalog.read(path)
        for t in (None,-1,False,'0'):
            with self.subTest(t=t):
                obj['reply']['route']['header']['stamp_ms'] = t
                save(path,obj)
                self.assert_blocked(self.rows(False)[0])

    def test_timed_hashes_bound_to_current_report_and_raw(self):
        plan = catalog.read(self.plan)
        plan['versions']['sources']['adapters/simulation/deadline.py'] = '2'*64
        save(self.plan,plan)
        self.data['freeze_digest'] = digest(plan)
        row = self.data['runs'][0]
        names = ('planning.timeout','control.timeout')
        for name in names:
            row['metrics']['metrics'][name] = dict(verdict='通过', value=0)
        receipts = {k.split('/')[1]:v for k,v in row['raw_sha256'].items() if k.endswith('-deadlines.json')}
        proof = dict(verified=True, summary=dict(sha256=receipts))
        row['deadline_evidence'] = proof
        row['metrics']['supplementary'] = dict(deadline_evidence=proof)
        # deadline_issue exercises actual timer bytes in test_catalog_deadlines.
        # Here isolate the binding of that proof to the two archive indexes.
        with patch.object(catalog.Catalog,'deadline_issue',return_value=''):
            save(self.report,self.data)
            self.assertEqual(self.rows()[0][0]['verdict'],'功能符合')
            for file in receipts:
                with self.subTest(name=file):
                    sample = json.loads(json.dumps(self.data))
                    bad = sample['runs'][0]
                    for raw in (bad['raw_sha256'],bad['evidence']['archive']):
                        raw['sessions/'+file] = '0'*64
                    save(self.report,sample)
                    result = self.rows()[0][0]
                    self.assertIn('时限缺证',result['verdict'])
                    for name in names:
                        self.assertEqual(result['metrics'][name]['verdict'],'缺证')


class RealInterruptedIndex(unittest.TestCase):
    """Use the S archive writer in a private temp directory, never an MVP sample."""

    def setUp(self):
        from history import RunArchive
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        token = 'e'*32
        case = dict(case_id='M09')
        versions = dict(planning=dict(version='P2.0.0-MVP'),control=dict(version='C1.0.0'))
        meta = dict(case_id=case['case_id'], repeat=1)
        save(self.base/'freeze.json', dict(site=SITE,cases=[case],versions=versions,repetitions=1))
        save(self.base/'dispatch.jsonl',dict(**meta,run_id=token))
        binding = {k:dict(identity=v) for k,v in versions.items()}
        manifest = dict(request_id=token,p2_context=dict(task=token),step_ms=50,condition=case,
                        snapshot=dict(bundle_id=SITE,p2_mvp=meta),version=versions['planning'],
                        binding=dict(ego='Ego_001',**binding))
        self.writer = RunArchive(self.base/'runs',manifest,run_id=token)
        self.addCleanup(self.writer.interrupt,'test cleanup')
        self.c = catalog.Catalog(self.base)

    def append(self, ms):
        self.writer.append(dict(sim_ms=ms, x=0., y=0., yaw=0., speed=0.,
                                plan_ms=ms, trajectory=[], plan_valid=False, plan_status='missing'))

    def reason(self):
        result, listing = next(self.c.rows())
        self.assertEqual(result['verdict'],'录制中断')
        self.assertFalse(result['complete'])
        self.assertFalse(listing['snapshot']['p2_mvp']['complete'])
        self.assertIsNone(result['at_ms'])
        return result['reason']

    def test_committed_times_and_unknown_end(self):
        for ms in (0,50,150):
            self.append(ms)
        self.writer.interrupt('任务中断测试')
        note = self.reason()
        for word in ('任务中断测试','已提交 3 帧','0–150 ms','[100, 150)','终点时刻未知'):
            self.assertIn(word,note)
        self.assertEqual(self.c.get(self.writer.run_id).at(50)['frame']['sim_ms'],50)

    def test_failed_commit_retains_previous_frames(self):
        self.append(0)
        with patch.object(self.writer.writer,'commit', side_effect=OSError('测试写入错误')):
            with self.assertRaises(OSError):
                self.append(50)
        note = self.reason()
        for word in ('已提交 1 帧','写入失败时刻 50 ms','测试写入错误','终点时刻未知'):
            self.assertIn(word,note)

    def test_no_frames_does_not_make_a_time_window(self):
        self.writer.interrupt('启动中断测试')
        note = self.reason()
        self.assertIn('已提交 0 帧',note)
        self.assertNotIn('首末时刻',note)
