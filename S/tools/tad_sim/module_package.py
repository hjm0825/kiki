"""Build and install independently relocatable TAD SIM runtime packages."""
import argparse
import fcntl
import json
import os
import platform
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

from release_store import (FROZEN, NAME, PLATFORM, PORTS, PROTOCOL, VERSION, check_binding,
                           contract, digest_file, fingerprint,
                           identity, module_metadata, verify)

ROOT = Path(__file__).resolve().parents[2]
MAX_EXPANDED = 2 * 1024 ** 3


def check_contract(spec):
    if not isinstance(spec, dict) or spec.get('format') not in ('tadsim-module/v1', 'tadsim-module/v2'):
        raise ValueError('未知模块包格式')
    for field in ('id', 'version', 'role', 'platform', 'entry'):
        if not isinstance(spec.get(field), str) or not spec[field].strip():
            raise ValueError('清单缺少字段 ' + field)
    for field in ('source_sha256', 'build_sha256', 'protocol_sha256', 'parameter_sha256'):
        if not re.fullmatch('[0-9a-f]{64}', str(spec.get(field))):
            raise ValueError('清单缺少有效摘要 ' + field)
    if spec['format'] == 'tadsim-module/v2':
        if not VERSION.fullmatch(spec['version']) or not spec['id'].startswith(spec['version'][0]):
            raise ValueError('模块包缺少与类别一致的完整版本')
    for field in ('inputs', 'outputs'):
        value = spec.get(field)
        if not isinstance(value, list) or not all(isinstance(p, dict) and
                all(isinstance(p.get(k), str) and p[k] for k in ('name', 'interface')) for p in value):
            raise ValueError('清单接口无效 ' + field)
    deps = spec.get('requires')
    if not isinstance(deps, list) or not all(isinstance(d, str) and d for d in deps):
        raise ValueError('清单运行依赖无效')
    path = PurePosixPath(spec['entry'])
    if path.is_absolute() or '..' in path.parts or not path.parts:
        raise ValueError('启动入口必须位于安装前缀内')


def pack(source, prefix, dest):
    name = json.loads((source/'release.json').read_text())['name']
    if not NAME.fullmatch(name):
        raise ValueError('本版仅支持 P/C 运行模块')
    info = dict(id=name, source_sha256=fingerprint(source, source_tree=True),
                build_sha256=fingerprint(prefix), **module_metadata(source, prefix, name))
    spec = contract(info)
    identity(info)
    if spec['protocol_sha256'] != PROTOCOL:
        raise ValueError('构建使用的 ROS 接口与桌面版本不符')
    dest.mkdir(parents=True, exist_ok=True)
    target = dest/(name+'.tadmod')
    with tempfile.NamedTemporaryFile(dir=dest,delete=False) as temporary:
        temporary_path=Path(temporary.name)
    try:
        with ZipFile(temporary_path,'w',compression=ZIP_DEFLATED,compresslevel=3) as archive:
            archive.writestr(ZipInfo('package.json'), json.dumps(spec, sort_keys=True))
            for item in sorted(prefix.rglob('*')):
                rel = item.relative_to(prefix)
                if not item.is_file() or '__pycache__' in rel.parts or item.suffix=='.pyc':
                    continue
                # Normalized metadata makes repeated packaging of identical installs reproducible.
                member=ZipInfo('install/'+rel.as_posix())
                member.compress_type=ZIP_DEFLATED
                member.external_attr=(stat.S_IFREG | (0o755 if os.access(item,os.X_OK) else 0o644))<<16
                with item.open('rb') as reader, archive.open(member,'w') as writer:
                    shutil.copyfileobj(reader,writer)
        temporary_path.chmod(0o644)
        temporary_path.replace(target)
    finally:
        temporary_path.unlink(missing_ok=True)
    return target


def host_compatible():
    os_info=Path('/etc/os-release').read_text()
    return Path('/opt/ros/humble/setup.bash').is_file() and platform.machine()=='x86_64' and re.search(r'^ID="?ubuntu"?$',os_info,re.M) and re.search(r'^VERSION_ID="?22\.04"?$',os_info,re.M)


def unpack(archive_path, scratch):
    """Validate all bytes and stage only regular files under an isolated prefix."""
    if not archive_path.is_file() or archive_path.suffix!='.tadmod':
        raise ValueError('请选择本地 .tadmod 文件')
    try:
        with ZipFile(archive_path) as archive:
            header=archive.getinfo('package.json')
            if header.file_size>65536:
                raise ValueError('清单过大')
            spec=json.loads(archive.read(header))
            check_contract(spec)
            name=spec['id']
            if (not NAME.fullmatch(name) or spec['role'] not in PORTS or spec['platform']!=PLATFORM
                    or spec['protocol_sha256']!=PROTOCOL or not host_compatible()):
                raise ValueError('模块与本机运行时不兼容')
            if sum(item.file_size for item in archive.infolist())>MAX_EXPANDED:
                raise ValueError('展开后的模块过大')
            stage=scratch/name
            stage.mkdir()
            seen=set()
            for member in archive.infolist():
                path=PurePosixPath(member.filename)
                if member.filename in seen:
                    raise ValueError('包内存在重名文件')
                seen.add(member.filename)
                if member.filename=='package.json':
                    continue
                mode=member.external_attr >> 16
                if (len(path.parts)<2 or path.parts[0]!='install' or '..' in path.parts
                        or path.as_posix()!=member.filename or not stat.S_ISREG(mode)):
                    raise ValueError('模块载荷路径或类型无效')
                target=stage/path
                target.parent.mkdir(exist_ok=True,parents=True)
                with archive.open(member) as src, target.open('xb') as dst:
                    header=src.read(20)
                    if header.startswith(b'\x7fELF') and (header[4:6]!=b'\x02\x01'
                            or int.from_bytes(header[18:20],'little')!=62):
                        raise ValueError('模块载荷包含非 x86-64 二进制文件')
                    dst.write(header)
                    shutil.copyfileobj(src,dst)
                target.chmod(0o755 if mode&0o111 else 0o644)
    except (BadZipFile, KeyError, UnicodeError, RuntimeError, EOFError, NotImplementedError) as e:
        raise ValueError('模块包损坏或缺少清单') from e
    prefix=stage/'install'
    data=dict(id=name, source_sha256=spec['source_sha256'], build_sha256=fingerprint(prefix),
              **module_metadata(None,prefix,name))
    if contract(data)!=spec or not (prefix/'local_setup.bash').is_file():
        raise ValueError('模块内容、入口或接口与清单不一致')
    identity(data)
    (stage/'package.json').write_text(json.dumps(spec,sort_keys=True))
    (stage/'import.json').write_text(json.dumps(data,sort_keys=True))
    return stage,data


def verify_frozen(path, store):
    """Verify the delivery, payload and installed entry independently."""
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch)/'delivery.tadmod'
        shutil.copyfile(path, copy)
        _, record = unpack(copy, Path(scratch))
        resolved = identity(record)
        if not resolved['frozen'] or digest_file(copy) != FROZEN[record['id']]['archive']:
            raise ValueError('模块包与冻结交付物不一致')
        if record != verify(store, record['id']):
            raise ValueError('已安装模块与冻结交付物不一致')
        return resolved


def install_package(path, store, expected=None, register=None):
    if path.suffix != '.tadmod' or not path.is_file():
        raise ValueError('请选择本地 .tadmod 文件')
    store.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=store) as temporary:
        scratch=Path(temporary)
        # Snapshot the selected file so replacement between listing and import
        # cannot change the bytes that get installed.
        copy=scratch/'selected.tadmod'
        with path.open('rb') as src, copy.open('wb') as dst:
            shutil.copyfileobj(src,dst)
        if expected and digest_file(copy)!=expected:
            raise ValueError('候选模块包已变化，请重新扫描')
        stage,data=unpack(copy,scratch)
        target=store/data['id']
        with (store/'.import.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            check_binding(store, data)
            existing=target.exists()
            if existing:
                if verify(store,data['id'])!=data:
                    raise ValueError('模块编号已绑定其他内容，请使用新编号')
            else:
                stage.rename(target)
            try:
                if register:
                    register(data)
            except BaseException:
                if not existing:
                    target.rename(stage)
                raise
    return data


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_subparsers(dest='action',required=True)
    make=actions.add_parser('pack')
    for arg in ('source','prefix','output'):
        make.add_argument(arg,type=Path)
    load=actions.add_parser('import')
    load.add_argument('packages',type=Path,nargs='+')
    load.add_argument('--store',type=Path,default=ROOT/'runs/tad-sim/modules')
    args=parser.parse_args()
    if args.action=='pack':
        print(pack(args.source,args.prefix,args.output))
    else:
        for path in args.packages:
            print(install_package(path,args.store)['id'])


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,KeyError) as exc:
        sys.exit(str(exc))
