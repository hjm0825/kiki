"""Immutable local imports of planning and control source/build pairs."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from xml.etree import ElementTree as ET

NAME = re.compile(r'P[1-9][0-9]*_Planning|C[1-9][0-9]*_Control')
VERSION = re.compile(r'[PC](?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)')
FROZEN = json.loads(Path(__file__).with_name('frozen_modules.json').read_bytes())


PLATFORM = 'ubuntu-22.04-amd64'
PROTOCOL = '4c04f826437b129562e55c1bdb0810762fc591519832c4586e1bcf125bb8da21'
PORTS = {
    'planning': (['pose', 'traffic', 'task'], ['trajectory']),
    'control': (['pose', 'trajectory'], ['control']),
}


def ports(names):
    return [dict(name=name, interface='t100-ros-v1') for name in names]


def contract(data):
    role = data['kind']
    ins, outs = PORTS[role]
    explicit = data.get('algorithm_version')
    return dict(format='tadsim-module/v2' if explicit else 'tadsim-module/v1', id=data['id'], role=role,
                version=explicit or data['id'].split('_',1)[0][1:],
                platform=PLATFORM, requires=['ros-humble', 't100-ros-v1'],
                inputs=ports(ins), outputs=ports(outs),
                entry=f"share/{data['launch_package']}/launch/{data['launch_file']}",
                **{k:data[k] for k in ('source_sha256','build_sha256','protocol_sha256','parameter_sha256')})


def identity(record):
    """Resolve an already verified registration without rewriting legacy manifests."""
    name = record['id']
    frozen = FROZEN.get(name)
    exact = frozen is not None and frozen['registration'] == record
    version = frozen['display'] if exact else record.get('algorithm_version')
    if version is not None:
        prefix = 'P' if record['kind'] == 'planning' else 'C'
        if not isinstance(version, str) or not VERSION.fullmatch(version) or not version.startswith(prefix):
            raise ValueError('算法完整版本与角色不匹配')
        if not exact and any(item['display'] == version for item in FROZEN.values()):
            raise ValueError('冻结版本已绑定其他内容')
    return dict(registration=name, role=record['kind'], version=version, frozen=exact,
                legacy=version is None, **{k: record[k] for k in (
                    'interface', 'launch_file', 'launch_package', 'source_sha256',
                    'build_sha256', 'parameter_sha256', 'protocol_sha256')})


def check_binding(root, record):
    resolved = identity(record)
    if not resolved['version']:
        return
    for previous in registered(root):
        if previous['id'] != record['id'] and identity(previous)['version'] == resolved['version']:
            raise ValueError('完整版本已绑定其他注册名，不能覆盖')


def resolve_version(root, version):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError('请选择具体算法版本')
    choices = [r for r in registered(root) if identity(r)['version'] == version]
    if len(choices) != 1:
        raise ValueError(f'{version} 缺失或有歧义')
    resolved = identity(verify(root, choices[0]['id']))
    if resolved['version'] != version or resolved['protocol_sha256'] != PROTOCOL:
        raise ValueError(f'{version} 的运行协议不兼容或版本已变化')
    return resolved


def digest_file(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(directory, source_tree=False):
    h = hashlib.sha256()
    for path in sorted(directory.rglob('*')):
        parts = path.relative_to(directory).parts[:-1]
        if source_tree and any(p in ('build', 'install', 'log', '.build', '.git') for p in parts):
            continue
        if path.is_file() and path.suffix != '.pyc' and '__pycache__' not in parts:
            h.update(path.relative_to(directory).as_posix().encode() + b'\0')
            h.update(digest_file(path).encode() + b'\n')
    return h.hexdigest()


def protocol_hash(prefix):
    shared = ('carla_sim_msgs', 'ld_control_feedback_msgs', 'ld_decider_msgs',
              'ld_planning_msgs', 'module_diagnostics', 'sta_common_msgs', 'sta_nav_msgs')
    signature = hashlib.sha256()
    base = prefix/'share'
    for package in shared:
        definitions = sorted(path for path in (base/package).glob('*/*')
                             if path.suffix in ('.msg', '.srv', '.action'))
        if not definitions:
            raise ValueError(f'缺少规划与控制的 ROS 接口定义 {package}')
        for path in definitions:
            signature.update(path.relative_to(base).as_posix().encode() + b'\0')
            signature.update(digest_file(path).encode())
    return signature.hexdigest()


def module_metadata(source, prefix, name):
    share = prefix / 'share' / name.lower()
    metadata = json.loads(((source or share) / 'release.json').read_text())
    planning = name.startswith('P')
    kind = 'planning' if planning else 'control'
    package = name.lower()
    launch_file = kind + '.launch.py'
    expected = dict(name=name, kind=kind, interface='t100-ros-v1',
                    launch_package=package, launch_file=launch_file)
    if any(metadata.get(key) != value for key, value in expected.items()):
        raise ValueError(f'{name} 的源码清单、模块类型或 ROS 接口不匹配')
    if json.loads((share / 'release.json').read_text()) != metadata:
        raise ValueError(f'{name} 的构建前缀与源码清单不符')
    if 'algorithm_version' in metadata:
        version = metadata['algorithm_version']
        if (not isinstance(version, str) or not VERSION.fullmatch(version)
                or version[0] != name[0] or (planning != name.endswith('_Planning'))):
            raise ValueError('算法完整版本与角色不匹配')
        try:
            package_version = ET.parse(share/'package.xml').findtext('version')
        except (ET.ParseError, OSError) as error:
            raise ValueError('无法核对启动包版本') from error
        if package_version != version[1:]:
            raise ValueError('启动包版本与算法版本不匹配')
        expected['algorithm_version'] = version
    if not (share / 'launch' / launch_file).is_file():
        raise ValueError(f'{name} 的启动文件缺失')
    nodes = ('route_map_server/route_map_server', 'route_planner/route_planner_node',
             'move_base/move_base', 'local_decision/local_decision_node',
             'local_path_planner/local_path_planner') if planning else (package+'/tracker',)
    for node in nodes:
        path = prefix/'lib'/node
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f'{name} 缺少可执行程序 {node}')
    configs = list(share.rglob('*.yaml'))
    config_root = share
    if planning:
        config_root = prefix/'share'
        for dependency in ('local_decision','move_base','route_planner','local_path_planner'):
            configs.extend((config_root/dependency/'config').glob('*.yaml'))
    if not configs:
        raise ValueError(f'{name} 的运行参数缺失')
    config_digest = hashlib.sha256()
    for path in sorted(configs):
        config_digest.update(path.relative_to(config_root).as_posix().encode() + b'\0')
        config_digest.update(digest_file(path).encode())
    return dict(expected, parameter_sha256=config_digest.hexdigest(), protocol_sha256=protocol_hash(prefix))


def descriptor(path):
    data = json.loads((path/'import.json').read_text())
    if data['name'] != path.name or not NAME.fullmatch(path.name):
        raise ValueError('模块目录和注册名不一致')
    return data


def verify(root, name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError('无效的主车模块注册名')
    path = root/name
    if not (path/'import.json').is_file():
        raise ValueError(f'尚未导入 {name}')
    data = descriptor(path)
    if data.get('id') != name:
        raise ValueError('模块 ID 与注册名不一致')
    source = path/'source'
    metadata = module_metadata(None if (path/'package.json').is_file() else source, path/'install', name)
    if any(data.get(key) != value for key, value in metadata.items()):
        raise ValueError(f'{name} 的注册清单不一致')
    if data.get('algorithm_version') != metadata.get('algorithm_version'):
        raise ValueError(f'{name} 的算法版本与构建不一致')
    identity(data)
    if (path/'package.json').is_file() and json.loads((path/'package.json').read_bytes()) != contract(data):
        raise ValueError(f'{name} 包清单和注册记录不兼容')
    if fingerprint(path/'install') != data['build_sha256'] or (source.exists() and fingerprint(source) != data['source_sha256']):
        raise ValueError(f'{name} 构建或源码内容已变化')
    return data


def registered(root):
    return [descriptor(p.parent) for p in sorted(root.glob('*/import.json')) if NAME.fullmatch(p.parent.name)]


def publish(root, source, prefix, name):
    if not NAME.fullmatch(name):
        raise ValueError('模块名需使用 P1_Planning 或 C1_Control 形式')
    source, prefix = source.resolve(), prefix.resolve()
    if not prefix.is_dir() or not source.is_dir() or not (prefix/'local_setup.bash').is_file():
        raise ValueError('缺少独立构建的 ROS 安装前缀')
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        stage = Path(scratch)/'bundle'
        shutil.copytree(source, stage/'source', ignore=shutil.ignore_patterns('build','install','log','.git','.build','__pycache__','*.pyc'))
        shutil.copytree(prefix, stage/'install', ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        metadata = module_metadata(stage/'source', stage/'install', name)
        data = dict(id=name, source_sha256=fingerprint(stage/'source'),
                    build_sha256=fingerprint(stage/'install'), **metadata)
        (stage/'import.json').write_text(json.dumps(data, sort_keys=True))
        with (root/'.import.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            check_binding(root, data)
            if (root/name).exists():
                if verify(root,name) != data:
                    raise ValueError(f'{name} 已绑定其他内容，请使用新的版本号')
            else:
                stage.rename(root/name)
        return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='导入已独立构建的规划或控制版本')
    parser.add_argument('name')
    parser.add_argument('source', type=Path)
    parser.add_argument('prefix', type=Path)
    parser.add_argument('--store', type=Path, default=Path(__file__).resolve().parents[2]/'runs/tad-sim/modules')
    args = parser.parse_args()
    print(json.dumps(publish(args.store, args.source, args.prefix, args.name),ensure_ascii=False))
