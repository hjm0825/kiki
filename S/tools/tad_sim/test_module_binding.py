import json
import sqlite3
import threading

import pytest

import control
from adapter.module_readback import differences
from control import Session
from module_binding import check_receipts, digest
from module_registry import ModuleRegistry
from test_live_session import isolated_control


@pytest.fixture
def api(tmp_path):
    service = isolated_control(tmp_path)
    registry = service.modules = ModuleRegistry(tmp_path, tmp_path)
    with registry.connection() as db:
        db.executescript("""
        CREATE TABLE module_scheme(id INTEGER PRIMARY KEY,name TEXT,modules TEXT);
        CREATE TABLE module_config(name TEXT PRIMARY KEY,bin_path,bin_args,category,exec_period,response_time,auto_launch);
        INSERT INTO multiego_scheme VALUES ('Ego_001',1,1),('Scene',99999,0);
        """)
        db.executemany('INSERT INTO module_scheme VALUES(?,?,?)',
                       [(1,'old','P2_Planning:50\nC1_Control:50'), (2,'new','P1_Planning:50\nC1_Control:50')])
        for name, category in [('P1_Planning', 103), ('C1_Control', 104)]:
            db.execute('INSERT INTO module_config VALUES(?,?,?,?,50,50,1)',
                       (name, '/bin/bash', str(tmp_path/'tools/tad_sim/run_module.sh')+'\n'+name, category))
    return service


@pytest.fixture
def job(api):
    token = 'a'*32
    job = Session(token, api.state/'sessions'/token, phase='ready')
    job.directory.mkdir(parents=True)
    job.binding = dict(planning=dict(identity='P'), control=dict(identity='C'))
    job.manifest = dict(scheme_id=2, version=dict(id='P1_Planning'), control=dict(id='C1_Control'),
                        request_id=token, binding=job.binding)
    api.sessions[token] = job
    return job


def test_wrong_members_and_concurrency(api, job):
    registry = api.modules
    with pytest.raises(ValueError, match='成员'):
        registry.claim(dict(job.manifest, scheme_id=1))
    assert registry.selected()['selected_scheme_id'] == 1
    registry.claim(job.manifest)
    assert registry.selected()['selected_scheme_id'] == 2
    second = ModuleRegistry(api.state, api.state)
    with pytest.raises(ValueError, match='禁止切换'):
        second.activate(dict(scheme_id=1, expected_id=2))
    with pytest.raises(ValueError, match='禁止切换'):
        second.claim(job.manifest)
    with pytest.raises(ValueError, match='会话'):
        registry.check_owner('old', restore=True)
    registry.check_owner(job.token, restore=True)
    assert registry.selected()['selected_scheme_id'] == 1
    with registry.connection() as db:
        db.execute("DELETE FROM module_config WHERE name='P1_Planning'")
    with pytest.raises(ValueError, match='入口'):
        registry.claim(job.manifest)


@pytest.mark.parametrize('fail_restore', [False, True])
def test_setup_failure(api, job, monkeypatch, fail_restore):
    monkeypatch.setattr(control, 'check_prepared', lambda *a: None)

    def command(name, payload, timeout=None):
        if name == 'run':
            if fail_restore:
                with api.modules.connection() as db:
                    db.execute("DELETE FROM module_scheme WHERE id=1")
            raise RuntimeError('reset failed')
    api.command = command
    api.start(dict(token=job.token))
    assert job.completed.wait(3) and job.phase == 'failed'
    assert 'reset failed' in job.error and api.active_token is None
    if fail_restore:
        assert '调度恢复失败' in job.error
        with pytest.raises(ValueError, match='禁止切换'):
            ModuleRegistry(api.state, api.state).claim(job.manifest)
    else:
        assert api.modules.selected()['selected_scheme_id'] == 1


def test_cancel_reset(api, job, monkeypatch):
    monkeypatch.setattr(control, 'check_prepared', lambda *a: None)
    entered, finish = threading.Event(), threading.Event()

    def command(name, payload, timeout=None):
        if name == 'run':
            entered.set()
            assert finish.wait(5)
        if name == 'terminate_setup':
            finish.set()
    api.command = command
    api.start(dict(token=job.token))
    assert entered.wait(3)
    api.stop(dict(token=job.token))
    assert job.phase == 'interrupted' and api.modules.selected()['selected_scheme_id'] == 1


@pytest.mark.parametrize('receipt', [[], None, {'identity':{'version':'P9.0.0'}}])
def test_bad_reset_stops_before_resume(api, job, monkeypatch, receipt):
    monkeypatch.setattr(control, 'check_prepared', lambda *a: None)
    calls = []
    job.binding['planning']['identity'] = dict(version='P1.0.0')
    (job.directory/'planning-reset.json').write_text(json.dumps(receipt))
    api.command = lambda name, payload, timeout=None: calls.append(name)
    api.start(dict(token=job.token))
    assert job.completed.wait(3) and job.phase == 'failed'
    assert calls == ['run', 'stop'] and not job.sdk_members
    assert api.modules.selected()['selected_scheme_id'] == 1
    assert '回执' in job.error
    if receipt:
        assert 'P1.0.0' in job.error and 'P9.0.0' in job.error


def test_stale_receipt(job):
    for role in ('planning', 'control'):
        receipt = dict(token=job.token, role=role, identity=job.binding[role]['identity'],
                       scheme_id=2, manifest_digest=digest(job.manifest))
        (job.directory/(role+'-reset.json')).write_text(json.dumps(receipt))
    assert len(check_receipts(job)) == 2
    job.manifest['version']['id'] = 'P2_Planning'
    with pytest.raises(ValueError, match='回执'):
        check_receipts(job)
    assert set(differences(dict(a=True, b=1., c=2, d=4), dict(a=1, b=1., d=5, e=1))) == {'a','c','d','e'}
