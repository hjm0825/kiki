import io
import json
import queue
import sqlite3
from http.client import RemoteDisconnected

import pytest

import coordinator_commands as native
import profile as native_profile


class StatusSocket:
    def __init__(self):
        self.events = queue.Queue()

    def settimeout(self, timeout):
        pass

    def recv(self):
        return self.events.get(timeout=3)

    def abort(self):
        self.events.put('')

    def shutdown(self):
        pass


@pytest.mark.parametrize('code,success', [(100, True), (900, True), (3000, False)])
@pytest.mark.parametrize('command', ['run', 'resume'])
def test_command_receipt_after_http_disconnect(monkeypatch, command, code, success):
    sock = StatusSocket()
    monkeypatch.setattr(native.websocket,'create_connection',lambda *args,**kw: sock)
    calls = []
    def post(req, timeout):
        calls.append(req.full_url)
        for value in [0, 0, code]:
            sock.events.put(json.dumps(dict(ec=value, moduleStatus=[dict(name='Traffic', ec=0)])))
        raise RemoteDisconnected()
    monkeypatch.setattr(native,'urlopen',post)
    def send():
        native.play_command('http://localhost:8302', command, {}, 2)
    if success:
        send()
    else:
        with pytest.raises(ValueError, match='3000'):
            send()
    assert calls == ['http://localhost:8302/api/play/'+command]


def test_lost_status_and_successful_http(monkeypatch):
    sock = StatusSocket()
    monkeypatch.setattr(native.websocket,'create_connection',lambda *args,**kw: sock)
    sock.events.put('')
    monkeypatch.setattr(native,'urlopen',lambda *a,**kw: io.BytesIO(b'{"code":100}'))
    native.play_command('http://localhost:8302','run',{},1)
    sock.events.put('')
    def failed(*a,**kw):
        raise RemoteDisconnected()
    monkeypatch.setattr(native,'urlopen',failed)
    with pytest.raises(ValueError,match='原生调度完成回执'):
        native.play_command('http://localhost:8302','run',{},1)


def test_traffic_setup_budget_new_and_existing_profiles(tmp_path, monkeypatch):
    app = tmp_path/'app'
    service = app/'service'
    service.mkdir(parents=True)
    src = dict(name='Traffic', execPeriod=20, stepTimeout=30000, cmdTimeout=60000)
    (service/'local_service.config.in').write_text(json.dumps(dict(configs=[src])))
    (tmp_path/'vehicle').mkdir()
    (tmp_path/'vehicle/t100.yaml').write_text('{}')
    monkeypatch.setattr(native_profile,'registered',lambda _: [
        dict(name=name,interface='v1',protocol_sha256='abc') for name in ['P1_Planning','C1_Control']])
    monkeypatch.setattr(native_profile,'add_t100',lambda *_:None)
    profile = tmp_path/'native-profile'
    native_profile.configure(tmp_path,app,profile)
    cfg = json.loads((profile/'sys/local_service.config').read_text())
    traffic = cfg['configs'][0]
    assert traffic['cmdTimeout'] == native.TRAFFIC_COMMAND_TIMEOUT_MS
    assert traffic['stepTimeout'] == src['stepTimeout']
    assert native.SETUP_HTTP_TIMEOUT_S > traffic['cmdTimeout']/1000
    with sqlite3.connect(profile/'data/service.sqlite') as db:
        db.execute('CREATE TABLE module_config(name TEXT, cmd_timeout INTEGER, step_timeout INTEGER)')
        db.executemany('INSERT INTO module_config VALUES(?,?,?)', [('Traffic',60000,30000),('C1_Control',120000,60000)])
    native_profile.configure(tmp_path,app,profile)
    with sqlite3.connect(profile/'data/service.sqlite') as db:
        assert db.execute('SELECT * FROM module_config ORDER BY name').fetchall() == [
            ('C1_Control',120000,60000),('Traffic',native.TRAFFIC_COMMAND_TIMEOUT_MS,30000)]
