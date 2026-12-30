"""Build and verify a private P2Product bundle for the S engineering editor.

The input is always this checkout. Neither the renderer nor a module package
can choose a compiler, binary, source path, startup script or adapter.
"""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from ego_config import encode
from release_store import FROZEN, digest_file, identity

from .contract import ensure
from .live import Build, PRODUCT, PROJECT, bootstrap


VERSION = 'P2.0.0'
NAME = 'P2Product_Planning'
PACKAGE = VERSION + '.p2mod'
RECORD = 'p2-engineering-build.json'
PROGRAM = 'adapters/simulation/p2_sim'
SPEED = 'p2_product/speed'
DEFAULT = 'envelope.v1'
CAPPED = 'envelope.capped.v1'


def digest(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def plain(path):
    ensure(path.is_file() and path.resolve(strict=True) == path,
           '工程文件缺失或路径不受信任 · '+path.name)
    return path


def inputs(build):
    from p2_product.candidate import files, resources
    sources = {str(p):digest_file(plain(PRODUCT/p)) for p in files(PRODUCT)}
    interfaces = resources(build.control)
    ensure(sources and interfaces and 'adapters/simulation/planner.cpp' in sources and
           'adapters/simulation/p2_product/run_sdk.sh' in sources,
           '独立规划源码或接口不完整')
    return dict(sources=sources, interfaces=interfaces)


def commands(build):
    return [['cmake', '-S',str(PRODUCT),'-B',str(build.folder),'-DP2_BUILD_SIMULATION=ON',
             '-DBUILD_TESTING=ON','-DCMAKE_BUILD_TYPE=Release'],
            ['cmake','--build',str(build.folder),'--target','p2_sim','--parallel','2']]


def metadata(build, snapshot):
    from p2_product import deployment
    from p2_product.scenarios import PLANNER, CONTROLLER, STEP, vehicle
    build.validate()
    cache = plain(build.folder/'CMakeCache.txt').read_text().splitlines()
    ensure(all(cache.count(row)==1 for row in ('CMAKE_BUILD_TYPE:STRING=Release',
           'CMAKE_PROJECT_VERSION:STATIC=2.0.0')), '工作台需要 P2.0.0 的 Release 工程构建')
    ensure(PLANNER == NAME and CONTROLLER == 'C1Product_Control' and
           STEP == 50 and deployment.DEFAULT_SPEED == DEFAULT, '运行适配器或默认组合已变化')
    plugins = {name:dict(api=value[0], id=value[1]) for name,value in deployment.PLUGINS.items()}
    ensure(set(plugins) == {'behavior','path','speed'} and plugins['speed']['id'] == DEFAULT,
           '规划组合登记不完整')
    plan = dict(registration=NAME, version=VERSION, role='planning', frozen=False,
                candidate=True, source_sha256=digest(snapshot['sources']),
                build_sha256=digest_file(plain(build.binary)), interface='p2-simulation-v3')
    control = identity(FROZEN['C1_Control']['registration'])
    requested = deployment.selection(plan, control)
    ensure(requested['speed'] == DEFAULT and requested['planner']['build_sha256'] == plan['build_sha256']
           and requested['controller']['build_sha256'] == control['build_sha256'],
           '控制适配器或登记组合不匹配')
    member = dict(plan, legacy=False, engineering=True,
                  launch_package='adapters/simulation/p2_product', launch_file='run_sdk.sh',
                  parameter_sha256=requested['planner']['parameters_sha256'],
                  protocol_sha256=digest(snapshot['interfaces']))
    return dict(schema=1, kind='p2-simulation-engineering', identity=member,
                adapter=CONTROLLER, control=control, plugins=plugins, vehicle=vehicle(),
                step_ms=STEP, commands=commands(build), **snapshot,
                logs={name:digest_file(plain(build.folder/name)) for name in ('configure.log','compile.log')})


def package_files(build, meta):
    yield 'module.json', encode(meta).encode()
    yield PROGRAM, plain(build.binary).read_bytes()
    for relative,checksum in sorted(meta['sources'].items()):
        blob = plain(PRODUCT/relative).read_bytes()
        ensure(hashlib.sha256(blob).hexdigest() == checksum, '打包期间源文件变化 · '+relative)
        yield 'source/'+relative, blob


def entries(build, meta):
    """Only exact, stored entries from the known build, never extract archive paths."""
    for name, data in package_files(build, meta):
        entry = ZipInfo(name)
        entry.compress_type = ZIP_STORED
        entry.external_attr = (0o100755 if name == PROGRAM or name.endswith('.sh') else 0o100644) << 16
        yield entry,data


def verify(build, archive=None):
    """Recompute the full expected record, including bytes, after a clean build."""
    record = plain(build.folder/RECORD)
    package = plain(build.folder/PACKAGE if archive is None else archive)
    meta = metadata(build, inputs(build))
    checksum = digest_file(package)
    expected = dict(metadata=meta, package_sha256=checksum)
    ensure(record.read_bytes() == encode(expected).encode(),
           '工程包、工程构建、当前源码或控制接口已改变，请新建工程构建目录')
    # Compare the archive to the trusted inputs, not just to its own manifest.
    with ZipFile(package) as z:
        sequence = iter(z.infolist())
        for entry, data in entries(build, meta):
            got = next(sequence, None)
            ensure(got and got.filename == entry.filename and got.compress_type == ZIP_STORED
                   and got.external_attr == entry.external_attr and got.file_size == got.compress_size == len(data)
                   and not got.flag_bits & 1 and z.read(got) == data,
                   '工程交付物与实际源或程序不一致 · '+entry.filename)
        ensure(next(sequence, None) is None, '工程包中有未登记项目')
    ensure(digest_file(package) == checksum, '核对期间工程包发生变化')
    return expected


def build_private(folder, control):
    bootstrap()
    ensure(folder.is_absolute() and control.is_absolute() and folder.resolve() == folder and
           not folder.is_relative_to(PROJECT) and not folder.is_relative_to(control.resolve()),
           '请使用仓库和接口安装目录以外的新绝对路径')
    folder.mkdir(mode=0o700)
    build = Build.resolve(folder, control)
    before = inputs(build)
    env = dict(PATH='/usr/local/bin:/usr/bin:/bin', HOME=str(Path.home()), LANG='C.UTF-8',
               PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    for command, log in zip(commands(build), ('configure.log','compile.log')):
        print(' '.join(command), flush=True)
        with (folder/log).open('xb') as out:
            subprocess.run(command, cwd=PROJECT, check=True, env=env, stdout=out, stderr=subprocess.STDOUT)
    ensure(before == inputs(build), '工程构建期间源码或控制接口发生变化')
    meta = metadata(build, before)
    with ZipFile(folder/PACKAGE, 'x') as z:
        for entry,data in entries(build, meta):
            z.writestr(entry, data)
    record = dict(metadata=meta, package_sha256=digest_file(folder/PACKAGE))
    with (folder/RECORD).open('xb') as out:
        out.write(encode(record).encode())
        out.flush()
        os.fsync(out.fileno())
    ensure(verify(build) == record, '构建记录未能独立复核')
    return record


def main():
    parser = argparse.ArgumentParser(description='从本机 P2.0.0 源码独立构建 S 工程模块包，无发车权限')
    parser.add_argument('--build', type=Path, required=True, help='尚不存在的、仓库外的绝对路径')
    parser.add_argument('--development-control', type=Path, required=True)
    args = parser.parse_args()
    record = build_private(args.build, args.development_control)
    print('ENGINEERING_MODULE',args.build/PACKAGE,record['package_sha256'],flush=True)
    print(encode(record['metadata']['identity']),flush=True)


if __name__ == '__main__':
    main()
