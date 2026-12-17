"""Frozen deliveries and the new explicit-version contract."""
import json
from pathlib import Path
import shutil
from zipfile import ZipFile

import pytest

from module_package import ROOT, check_contract, install_package, pack, verify_frozen
from release_store import FROZEN, contract, identity, resolve_version, verify

INSTALLED = ROOT / 'runs/tad-sim/modules'


@pytest.mark.parametrize('name', sorted(FROZEN))
def test_frozen_deliveries(name):
    archive = ROOT / 'packages/module-bundles' / (name + '.tadmod')
    if not archive.exists() or not (INSTALLED/name).is_dir():
        pytest.skip('需要冻结包及已安装的运行前缀')
    actual = verify_frozen(archive, INSTALLED)
    assert actual['frozen'] and actual['version'] == FROZEN[name]['display']
    assert resolve_version(INSTALLED, actual['version']) == actual
    for field in ('source_sha256', 'build_sha256', 'parameter_sha256', 'protocol_sha256'):
        changed = identity(dict(FROZEN[name]['registration'], **{field: '0'*64}))
        assert changed['legacy'] and not changed['frozen'] and changed['version'] is None


@pytest.mark.parametrize('name', ['P2_Planning', 'C2_Control'])
def test_legacy_is_not_full_version(name):
    if not (INSTALLED/name).is_dir():
        pytest.skip('本机没有旧测试包')
    assert identity(verify(INSTALLED, name))['version'] is None
    with pytest.raises(ValueError, match='缺失'):
        resolve_version(INSTALLED, name[:2] + '.0.0')


def build_test_package(root, number, version, config='speed: 0.5'):
    # An inert test prefix with the actual message definitions, never launched.
    name = f'C{number}_Control'
    pkg = name.lower()
    folder = root / pkg
    source, prefix = folder/'src', folder/'install'
    source.mkdir(parents=True)
    share = prefix/'share'/pkg
    (share/'launch').mkdir(parents=True)
    (share/'config').mkdir()
    (share/'launch/control.launch.py').touch()
    (share/'config/default.yaml').write_text(config)
    (share/'package.xml').write_text(f'<package><name>{pkg}</name><version>{version[1:]}</version></package>')
    meta = dict(name=name, kind='control', interface='t100-ros-v1', algorithm_version=version,
                launch_file='control.launch.py', launch_package=pkg)
    for location in [share, source]:
        (location/'release.json').write_text(json.dumps(meta))
    (prefix/'local_setup.bash').touch()
    (prefix/'lib'/pkg).mkdir(parents=True)
    (prefix/'lib'/pkg/'tracker').touch(mode=0o755)
    messages = INSTALLED/'C1_Control/install/share'
    for sub in messages.glob('*/*/*'):
        if sub.suffix in ('.msg', '.srv', '.action'):
            target = prefix/'share'/sub.relative_to(messages)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(sub, target)
    return pack(source, prefix, root/'pkgs')


@pytest.mark.skipif(not (INSTALLED/'C1_Control').is_dir(), reason='依赖本机 ROS 消息定义')
def test_publish_distinct_versions(tmp_path):
    store = tmp_path/'store'
    original = build_test_package(tmp_path, 31, 'C3.1.0')
    installed = install_package(original, store)
    assert install_package(original, store) == installed
    spec = contract(installed)
    assert spec['format'] == 'tadsim-module/v2' and spec['version'] == 'C3.1.0'
    for bad in ['P3.1.0', 'C3.1', 'C03.1.0', '3.1.0']:
        with pytest.raises(ValueError):
            check_contract(dict(spec, version=bad))
    new = build_test_package(tmp_path, 32, 'C3.2.0')
    install_package(new, store)
    assert resolve_version(store, 'C3.2.0')['registration'] == 'C32_Control'
    assert resolve_version(store, 'C3.1.0')['registration'] == 'C31_Control'
    for base, number in [('same', 31), ('other', 33)]:
        changed = build_test_package(tmp_path/base, number, 'C3.1.0', 'speed: 0.8')
        with pytest.raises(ValueError, match='已绑定'):
            install_package(changed, store)
    with pytest.raises(ValueError, match='冻结版本'):
        build_test_package(tmp_path, 34, 'C1.0.0')
    assert verify(store, 'C31_Control') == installed
    metadata = store/'C31_Control/package.json'
    metadata.write_text(json.dumps(dict(spec, protocol_sha256='a'*64)))
    with pytest.raises(ValueError, match='不兼容'):
        resolve_version(store, 'C3.1.0')
