"""Small synthetic glog records. Tests neither run S nor modify an existing archive."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import UUID

from P2.tests.assessment import coordinator_counts as cc


ROOT = Path('/isolated-test')
PLAN = 'Ego_001-P2MVP_Planning'
CTRL = 'Ego_001-C1MVP_Control'


def fixture(reset=False):
    rows, lines, files = [], [], {}
    cases = [dict(case_id=k) for k in ('M11', 'M12')]
    versions = dict(planning='P2.0.0-MVP', control='C1.0.0')

    def put(path, value):
        files[ROOT / path] = json.dumps(value).encode()

    def log(msg, source='coordinator'):
        lines.append(f'I1227 23:50:00.000001  4 {source}.cc:85] {msg}')

    put('freeze.json', dict(step_ms=50, cases=cases, repetitions=1, versions=versions))
    log('coordinator constructed.')
    for i, case in enumerate(cases):
        token = f'{i+1:032x}'
        meta = dict(case, repeat=1)
        rows.append(dict(meta, run_id=token, frames=3))
        run, session = ROOT / 'runs' / token, ROOT / 'sessions' / token
        put(run / 'manifest.json', dict(frame_count=3, run_id=token, request_id=token, step_ms=50,
            status='complete', condition=case, snapshot=dict(p2_mvp=meta), binding=dict(ego='Ego_001'),
            version=dict(id=cc.ROLES['planning']), control=dict(id=cc.ROLES['control'])))
        clock = dict(steps=3, first_sdk_ms=0, last_sdk_ms=100)
        put(run / 'sdk-execution.json', clock)
        put(session / 'control-stop.json', clock)
        members = {}
        for role, name in cc.ROLES.items():
            members[role] = dict(registration=name, token=token, role=role, identity=versions[role])
            put(session / (role + '-reset.json'), members[role])
        put(run / 'sdk-members.json', members)
        log('===> coordinator executing command CMD_SETUP ...')
        counts = {}
        for k, name in enumerate(sorted(cc.MODULES), 1):
            replace = reset and i and name == PLAN
            reg = 'added new' if not i or replace else 'reuse'
            instance = UUID(int=k + 10 if replace else k)
            log(f'{reg} module status: {name}({instance}).', 'module_mgr')
            if reg == 'added new':
                log(f'registering module {name}<{instance}> ...', 'registry')
                log(f'module {name}<{instance}> registered.', 'registry')
            log(f'got registered module {name} address: {instance}', 'module_mgr')
            steps = (3 if name in (PLAN, CTRL) else 2) * (1 if replace else i+1)
            counts[name] = dict(stepCount=steps, timeOut=int(name == PLAN and not replace), executePeriod=50)
        log(f"reseting scenario {session}/data/scenario/scene/{case['case_id']}.sim ...")
        for name in sorted(cc.MODULES):
            log('setup finish module name: ' + name)
        log('<=== coordinator executing command CMD_SETUP finished: CMD_SUCCEED. >>> took 10ms <<<')
        log('===> coordinator executing command CMD_RUN ...')
        log('module status: ' + json.dumps(counts, indent=2))
        log('total sim time: 150')
        log('<=== coordinator executing command CMD_RUN finished: CMD_SCENARIO_STOPPED. >>> took 150ms <<<')
    log('coordinator destructed.')
    files[ROOT / cc.LOG] = ('\n'.join(lines) + '\n').encode()
    files[ROOT / 'dispatch.jsonl'] = b''.join((json.dumps(dict(run_id=r['run_id'], case_id=r['case_id'],
        repeat=r['repeat'])) + '\n').encode() for r in rows)
    return rows, files


def review(rows, files):
    with patch.object(Path, 'resolve', lambda p, **kw: p), \
         patch.object(Path, 'is_file', lambda p: p in files), \
         patch.object(Path, 'read_bytes', lambda p: files[p]):
        return cc.summarize(ROOT, rows)


class CoordinatorCounts(unittest.TestCase):
    def test_counts_are_deltas_not_cycle_flags(self):
        rows, files = fixture()
        result = review(rows, files)
        self.assertEqual(result['status'], '仅旁证', result)
        self.assertTrue(result['stable_instances'])
        raw = files[ROOT / cc.LOG]
        self.assertEqual(result['sha256'], hashlib.sha256(raw).hexdigest())
        a, b = result['runs']
        self.assertEqual((a['planning']['time_out'], b['planning']['time_out']), (1, 0))
        self.assertEqual((b['control']['step_count'], b['control']['cumulative_steps']), (3, 6))
        self.assertNotIn('timeout', b['planning'])
        self.assertTrue(raw.splitlines()[b['status_line'] - 1].endswith(b'module status: {'))
        self.assertEqual(review(rows, files), result)

    def test_new_instance_only_resets_one_module(self):
        result = review(*fixture(reset=True))
        self.assertFalse(result['stable_instances'])
        a, b = result['runs']
        self.assertNotEqual(a['planning']['instance'], b['planning']['instance'])
        self.assertEqual((b['planning']['cumulative_steps'], b['control']['cumulative_steps']), (3, 6))
        self.assertEqual(b['planning']['time_out'], 0)

    def test_registry_and_address_chain_is_required_independent_of_counters(self):
        for module in (PLAN, CTRL, 'Traffic', 'Enviroment'):
            ident = str(UUID(int=sorted(cc.MODULES).index(module) + 1))
            request = f'registering module {module}<{ident}> ...'.encode()
            ack = f'module {module}<{ident}> registered.'.encode()
            address = f'got registered module {module} address: {ident}'.encode()
            for message in (request, ack, address):
                rows, files = fixture()
                raw = files[ROOT / cc.LOG]
                line = next(line for line in raw.splitlines(keepends=True) if message in line)
                changed = line.replace(ident.encode(), str(UUID(int=77)).encode())
                for new in (b'', line + line, changed, line.replace(b'registry.cc', b'http_session.cc')
                            if message != address else line.replace(b'module_mgr.cc', b'http_session.cc')):
                    with self.subTest(module=module, message=message, replacement=new):
                        files[ROOT / cc.LOG] = raw.replace(line, new, 1)
                        result = review(rows, files)
                        self.assertFalse(result['stable_instances'])
                        self.assertEqual(result['status'], '仅旁证')
                        self.assertEqual(len(result['runs']), 2)

    def test_same_uuid_re_registration_after_reuse_is_not_stable(self):
        rows, files = fixture()
        raw = files[ROOT / cc.LOG]
        registration = b''.join(line for line in raw.splitlines(keepends=True)
                                if b'registry.cc:' in line and PLAN.encode() in line)
        self.assertEqual(len(registration.splitlines()), 2)
        reuse = next(line for line in raw.splitlines(keepends=True)
                     if b'reuse module status: ' + PLAN.encode() in line)
        for modified in (raw.replace(reuse, reuse + registration), raw + registration):
            files[ROOT / cc.LOG] = modified
            result = review(rows, files)
            self.assertFalse(result['stable_instances'])
            self.assertEqual(result['runs'][1]['planning']['cumulative_steps'], 6)

    def test_address_in_wrong_setup_or_changed_on_reuse(self):
        rows, files = fixture()
        raw = files[ROOT / cc.LOG]
        address = next(line for line in raw.splitlines(keepends=True)
                       if b'got registered module ' + CTRL.encode() in line)
        first, second, tail = raw.split(address)
        for modified in (first + address * 2 + second + tail,
                         first + address + second + address.replace(b'0001', b'0009') + tail):
            files[ROOT / cc.LOG] = modified
            self.assertFalse(review(rows, files)['stable_instances'])

    def test_consistently_malformed_uuid_does_not_attest_one_instance(self):
        for value in (b'-' * 36, str(UUID(int=0)).encode()):
            rows, files = fixture()
            key = ROOT / cc.LOG
            files[key] = files[key].replace(str(UUID(int=1)).encode(), value)
            self.assertFalse(review(rows, files)['stable_instances'])

    def test_corrupt_log_never_returns_partial_or_default_zeros(self):
        for old, new in [(b'M12.sim', b'M11.sim'), (b'0002/data/', b'0001/data/'),
                         (b'reuse module', b'added new module'), (b'stepCount": 6', b'stepCount": 3'),
                         (b'timeOut": 1', b'timeOut": 2'), (b'timeOut": 0', b'timeOut": false'),
                         (b'timeOut": 0', b'timeOut": 0, "timeOut": 0'),
                         (b'timeOut": 0', b'timeOut": 4'), (b'executePeriod": 50', b'executePeriod": 10'),
                         (b'C1MVP_Control', b'P2MVP_Planning'), (b'coordinator destructed.', b''),
                         (b'CMD_SCENARIO_STOPPED', b'CMD_FAILED'), (b'module status: {', b'other: {')]:
            with self.subTest(old=old, new=new):
                rows, files = fixture()
                files[ROOT / cc.LOG] = files[ROOT / cc.LOG].replace(old, new, 1)
                result = review(rows, files)
                self.assertEqual(result['status'], '缺证')
                self.assertEqual(result['runs'], [])
                self.assertFalse(result['stable_instances'])
                self.assertTrue(result['sha256'])

    def test_inputs_must_match(self):
        rows, files = fixture()
        self.assertEqual(review(rows[::-1], files)['status'], '缺证')
        self.assertEqual(review(rows[:-1], files)['status'], '缺证')
        for k in ('control-reset.json', 'control-stop.json', 'sdk-members.json', 'manifest.json'):
            path = next(p for p in files if p.name == k)
            self.assertEqual(review(rows, {**files, path: b'{}'})['status'], '缺证')
        files[ROOT / 'dispatch.jsonl'] = files[ROOT / 'dispatch.jsonl'].rstrip()
        self.assertEqual(review(rows, files)['status'], '缺证')
        del files[ROOT / cc.LOG]
        self.assertIsNone(review(rows, files)['sha256'])
        self.assertFalse(review(rows, files)['stable_instances'])


if __name__ == '__main__':
    unittest.main()
