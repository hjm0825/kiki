"""原生重开内的参数读取。每次读取独立验包，运行与其他线程保留全量验证。"""
from concurrent.futures import ThreadPoolExecutor
import os
from types import SimpleNamespace

import pytest

from probes import representative_server as server


@pytest.fixture
def sample(tmp_path, monkeypatch):
    control = object.__new__(server.RestrictedControl)
    control.modules = SimpleNamespace(store=tmp_path/'modules')
    path = control.modules.store/'P1_Planning'/'install'
    path.mkdir(parents=True)
    control.vehicle = tmp_path/'T100'
    control.vehicle.write_bytes(b'T100')
    file = path/'frozen'
    file.write_bytes(b'abcd')
    calls=[]
    def fetch(self, version):
        calls.append(version)
        return SimpleNamespace(identity=dict(version=version,frozen=True),
                               values=dict(key=[file.read_bytes()]))
    def read(self, body):
        return [self.parameter_set(v) for v in server.INITIAL.values()]
    monkeypatch.setattr(server.Control,'parameter_set',fetch)
    monkeypatch.setattr(server.Control,'scene_config',read)
    return control, file, calls


def test_two_reads_and_two_bindings_do_not_share_state(sample):
    control, _, calls = sample
    with control.preread():
        for r, body in enumerate([{'action':'read'}, {}, {}],1):
            first = control.scene_config(body)
            first[0].values['key'].clear()
            assert control.scene_config({'action':'batch'})[0].values['key']==[b'abcd']
            control.parameter_set('P1.0.0')
            assert calls==list(server.INITIAL.values())*r
    for _ in range(2):
        control.parameter_set('P1.0.0')
    assert len(calls)==8 and control._reader is None


def test_parallel_and_nondefault_do_not_reuse(sample):
    control, _, calls = sample
    with control.preread(), ThreadPoolExecutor(1) as pool:
        control.scene_config({})
        for _ in range(2):
            pool.submit(control.scene_config,{}).result()
            control.parameter_set('P2.0.0')
        control.parameter_set('P1.0.0')
        assert calls.count('P1.0.0')==3 and calls.count('P2.0.0')==2


@pytest.mark.parametrize('mutation',['same_size','replace','add','unlink','vehicle','symlink','saved_at_exit'])
def test_unexpected_changes_fail_closed(sample, mutation):
    control, f, _ = sample
    with pytest.raises(ValueError,match='模块'):
        with control.preread():
            control.scene_config({})
            st=f.stat()
            if mutation=='vehicle':
                control.vehicle.write_bytes(b'T999')
            elif mutation=='replace':
                other=f.with_name('copy')
                other.write_bytes(f.read_bytes())
                os.utime(other,ns=(st.st_atime_ns,st.st_mtime_ns))
                os.replace(other,f)
            elif mutation=='add':
                (control.modules.store/'C1_Control').mkdir()
            elif mutation=='unlink':
                f.unlink()
            elif mutation=='symlink':
                f.with_name('redirect').symlink_to(f)
            else:
                f.write_bytes(b'efgh')
                os.utime(f,ns=(st.st_atime_ns,st.st_mtime_ns))
            if mutation!='saved_at_exit':
                control.parameter_set('P1.0.0')
                pytest.fail('变化后不应返回参数')
    assert control._reader is None


def test_raises_and_reentry(sample):
    control, _, calls=sample
    with pytest.raises(ValueError,match='重入'):
        with control.preread(), control.preread():
            pytest.fail()
    assert control._reader is None
    control.authorized=(1,'x')
    with pytest.raises(ValueError,match='派发'):
        with control.preread():
            pytest.fail()
    assert not calls


def test_second_freeze_replacement_and_restart(sample):
    control, file, calls = sample
    with pytest.raises(ValueError,match='模块或车型变化'):
        with control.preread():
            control.scene_config({})
            replacement = file.with_name('new')
            replacement.write_bytes(b'efgh')
            os.replace(replacement,file)
            control.scene_config({})
    assert control._reader is None and calls.count('P1.0.0')==2
    with control.preread():
        assert control.scene_config({})[0].values['key']==[b'efgh']
    assert calls.count('P1.0.0')==3


def test_change_during_first_load(sample,monkeypatch):
    control, file, _ = sample
    fetch = server.Control.parameter_set
    def changed(self, version):
        ans=fetch(self,version)
        file.write_bytes(b'1234')
        return ans
    monkeypatch.setattr(server.Control,'parameter_set',changed)
    with pytest.raises(ValueError,match='模块或车型变化'):
        with control.preread():
            control.scene_config({})
    assert control._reader is None


def test_missing_watch_always_verifies(sample,monkeypatch):
    control, _, calls=sample
    monkeypatch.setattr(server.CatalogWatch,'observe',lambda watch,path:watch.close())
    with control.preread():
        for _ in range(3):
            control.parameter_set('P1.0.0')
    assert calls==['P1.0.0']*3 and control._reader is None


def test_restored_content_still_invalidates_and_closes(sample,monkeypatch):
    control, file, _ = sample
    stamp=server.catalog_stamp(control.modules.store,control.vehicle)
    # 使元数据始终看似一致，单独验证短暂复写与粘性错误。
    with pytest.raises(ValueError,match='模块或车型变化'):
        with control.preread():
            control.scene_config({})
            watch=control._reader.watch
            assert watch.fd>=0
            monkeypatch.setattr(server,'catalog_stamp',lambda *_:stamp)
            file.write_bytes(b'efgh')
            file.write_bytes(b'abcd')
            with pytest.raises(ValueError,match='模块或车型变化'):
                control.parameter_set('P1.0.0')
    assert watch.changed and watch.fd<0 and control._reader is None


@pytest.mark.parametrize('changed',[dict(version='P2.0.0',frozen=True),dict(version='P1.0.0',frozen=False)])
def test_unexpected_version_never_cached(sample, monkeypatch, changed):
    control, _, _ = sample
    monkeypatch.setattr(server.Control,'parameter_set',lambda *_:SimpleNamespace(identity=changed))
    with pytest.raises(ValueError,match='冻结模块'):
        with control.preread():
            control.scene_config({})
    assert control._reader is None
