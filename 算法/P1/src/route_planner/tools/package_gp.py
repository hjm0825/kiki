#!/usr/bin/env python3
"""Build only GP; consume installed dependencies or explicitly supplied existing DEBs."""
import argparse
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET


def run(args, **kwargs):
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def output(args, **kwargs):
    return run(args, stdout=subprocess.PIPE, text=True, **kwargs).stdout.strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(path):
    root = ET.parse(path).getroot()
    return root.findtext('name'), root.findtext('version')


def validate_package_identity(package, version):
    # Validate recorded input identity; it does not become an installation constraint.
    if not re.fullmatch(r'[a-z0-9][a-z0-9+.-]+', package):
        raise ValueError('Invalid Debian package name: ' + package)
    if not re.fullmatch(r'[0-9][A-Za-z0-9.+:~\-]*', version):
        raise ValueError('Invalid Debian package version: ' + version)


WORK_DIRECTORIES = ('build', 'install', 'log', 'dependencies', 'payload', 'release')
OUTPUT_MARKER = '.gp-native-output'


def checked_path(path):
    path = Path(os.path.abspath(path))
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Output path must not contain symlinks: ' + str(path))
    return path


def output_layout(source, output_root, mode, version, codename, arch):
    for value in (version, codename, arch):
        if not re.fullmatch(r'[A-Za-z0-9.+~-]+', value):
            raise ValueError('Invalid output filename component: ' + value)
    roots = [p for p in source.parents if (p / 'src').is_dir() and source.is_relative_to(p / 'src')]
    if not roots and output_root is None:
        raise ValueError('Use workspace/src layout or provide --output-root')
    if output_root is None:
        products = checked_path(roots[0] / 'build_out')
        work = products / ('gp-r1.3-' + mode.lower())
    else:
        work = checked_path(output_root)
        products = work
    checked_path(work)
    for package in (source, source.parent / 'planning_fault'):
        if work == package or work.is_relative_to(package) or package.is_relative_to(work):
            raise ValueError('Output must not be inside GP source or contain GP source')
    deb = products / 'debs' / ('ros-humble-leador-route-planner-' + version + '_' + codename + '_' + arch + '.deb')
    archive = products / 'pkg_release' / ('route_planner_' + version + '.tar.gz')
    for path in (deb, deb.with_suffix('.json'), archive):
        checked_path(path)
        if path.exists() and not path.is_file():
            raise ValueError('Release target is not a regular file: ' + str(path))
    return work, products, deb, archive


def prepare_output(work, products, explicit, dependency_debs):
    """Reset only owned GP work directories; never recursively remove an output root."""
    for name in WORK_DIRECTORIES:
        target = checked_path(work / name)
        if target.exists() and not target.is_dir():
            raise ValueError('GP work target is not a directory: ' + str(target))
        if any(p.is_relative_to(target) for p in dependency_debs):
            raise ValueError('Dependency DEB is inside a GP cleanup directory: ' + str(target))
    marker = checked_path(work / OUTPUT_MARKER)
    if marker.exists() and marker.read_text() != 'gp-native-output-v1\n':
        raise ValueError('Invalid GP output ownership marker')
    if explicit and work.exists() and any(work.iterdir()) and not marker.exists():
        raise ValueError('Existing custom output is not owned by GP: ' + str(work))
    # Protect both the shared release root and the actual work directory, even
    # when one caller selects the default work directory via --output-root.
    locks = ExitStack()
    try:
        for directory in sorted({products, work}):
            directory.mkdir(parents=True, exist_ok=True)
            lock = locks.enter_context(checked_path(directory / '.gp-package.lock').open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        locks.close()
        raise ValueError('Another GP build is using this output directory')
    except Exception:
        locks.close()
        raise
    marker.write_text('gp-native-output-v1\n')
    for name in WORK_DIRECTORIES:
        target = work / name
        if target.exists():
            shutil.rmtree(target)
    print('GP work directory (replaced on each build):', work, flush=True)
    return locks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', nargs='?')
    parser.add_argument('--dependency-deb', type=Path, action='append', default=[],
                        help='existing dependency DEB; extract locally, never install/rebuild it')
    parser.add_argument('--output-root', type=Path,
                        help='isolated GP work directory; owned outputs are rebuilt in place')
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    packages = {'route_planner': source, 'planning_fault': source.parent / 'planning_fault'}
    for name, path in packages.items():
        if manifest(path / 'package.xml')[0] != name:
            raise ValueError('Missing GP source package: ' + name)
    version = manifest(source / 'package.xml')[1]
    if args.version and args.version != version:
        raise ValueError('Requested version differs from GP package.xml')
    mode = os.environ.get('ENABLE_MODULE_DIAGNOSTICS', 'OFF')
    if mode not in ('ON', 'OFF'):
        raise ValueError('ENABLE_MODULE_DIAGNOSTICS must be ON or OFF')
    if os.environ.get('ROS_DISTRO', 'humble') != 'humble':
        raise ValueError('This GP release targets ROS 2 Humble')
    system = Path('/opt/ros/humble')
    if not (system / 'setup.bash').is_file():
        raise ValueError('ROS 2 Humble is not installed')
    arch = output(['dpkg', '--print-architecture'])
    machines = {'amd64': 'Advanced Micro Devices X86-64', 'arm64': 'AArch64', 'armhf': 'ARM'}
    if arch not in machines:
        raise ValueError('Unsupported native architecture: ' + arch)
    codename = output(['lsb_release', '-cs'])
    out, products, deb, archive = output_layout(source, args.output_root, mode, version, codename, arch)
    dependency_debs = [p.resolve(strict=True) for p in args.dependency_deb]
    # Keep this descriptor alive until publication finishes, including both modes.
    output_lock = prepare_output(out, products, args.output_root is not None, dependency_debs)
    if deb.exists():
        print('Previous DEB retained until this build succeeds:', deb, flush=True)
    env = dict(os.environ, ENABLE_MODULE_DIAGNOSTICS=mode, CMAKE_BUILD_PARALLEL_LEVEL='2')
    for key in ('AMENT_PREFIX_PATH', 'COLCON_PREFIX_PATH', 'CMAKE_PREFIX_PATH', 'LD_LIBRARY_PATH',
                'PYTHONPATH', 'PKG_CONFIG_PATH', 'ROS_PACKAGE_PATH', 'AMENT_CURRENT_PREFIX',
                'COLCON_CURRENT_PREFIX'):
        env.pop(key, None)
    env['LC_ALL'] = 'C'
    prefixes, providers, inputs = [], {}, []
    for number, dependency in enumerate(dependency_debs):
        name, ver, architecture = [output(['dpkg-deb', '-f', dependency, key])
                                   for key in ('Package', 'Version', 'Architecture')]
        validate_package_identity(name, ver)
        if architecture not in (arch, 'all'):
            raise ValueError('Dependency architecture mismatch: ' + str(dependency))
        root = out / 'dependencies' / str(number)
        root.mkdir(parents=True)
        run(['dpkg-deb', '-x', dependency, root])
        prefix = root / 'opt/ros/humble'
        resources = prefix / 'share/ament_index/resource_index/packages'
        if not resources.is_dir():
            raise ValueError('Dependency lacks ROS package index: ' + str(dependency))
        for marker in resources.iterdir():
            if marker.name in providers or marker.name in packages:
                raise ValueError('Duplicate/GP dependency provider: ' + marker.name)
            if manifest(prefix / 'share' / marker.name / 'package.xml')[0] != marker.name:
                raise ValueError('Dependency manifest identity mismatch')
            providers[marker.name] = (prefix, name, ver)
        # Relocate generated install metadata for this explicit extraction only.
        # Sources, messages, headers and shared libraries remain byte-for-byte unchanged.
        for file in prefix.rglob('*'):
            if file.is_file() and file.suffix in ('.cmake', '.sh', '.bash', '.zsh', '.dsv', '.pc'):
                value = file.read_text()
                changed = value.replace(str(system), str(prefix))
                if changed != value:
                    file.write_text(changed)
        prefixes.append(prefix)
        inputs.append({'path': str(dependency), 'sha256': digest(dependency), 'package': name,
                       'version': ver, 'architecture': architecture})
    custom = ['sta_common_msgs', 'sta_nav_msgs', 'sta_nav_srvs', 'route_map_srvs',
              'communication_msgs', 'ld_logger_msgs', 'geo_lib']
    if mode == 'ON':
        custom.append('module_diagnostics')
    for name in custom:
        if name in providers:
            continue
        path = system / 'share' / name / 'package.xml'
        if not path.is_file():
            raise ValueError('Install existing dependency or supply --dependency-deb: ' + name)
        owner = output(['dpkg-query', '-S', path]).splitlines()
        if len(owner) != 1:
            raise ValueError('Ambiguous installed dependency owner: ' + name)
        owner = owner[0].rsplit(': ', 1)[0]
        ver = output(['dpkg-query', '-W', '-f=${Version}', owner])
        providers[name] = (system, owner.split(':')[0], ver)
    build = out / 'build'
    install = out / 'install'
    command = ['colcon', '--log-base', out / 'log', 'build', '--base-paths', *packages.values(),
               '--build-base', build, '--install-base', install, '--parallel-workers', '2',
               '--cmake-args', '-DCMAKE_BUILD_TYPE=Release', '-DBUILD_TESTING=ON',
               '-DCMAKE_POSITION_INDEPENDENT_CODE=ON', '-DENABLE_MODULE_DIAGNOSTICS=' + mode,
               '-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON', '-DCMAKE_INSTALL_RPATH=' + str(system / 'lib')]
    overlays = ':'.join(map(str, prefixes))
    run(['bash', '--noprofile', '--norc', '-c',
         'set -e; source "$1"; overlay="$2"; shift 2; '
         'if [ -n "$overlay" ]; then export AMENT_PREFIX_PATH="$overlay:$AMENT_PREFIX_PATH"; '
         'export CMAKE_PREFIX_PATH="$overlay:${CMAKE_PREFIX_PATH:-}"; fi; exec "$@"',
         '_', system / 'setup.bash', overlays, 'timeout', '--kill-after=15s', '1800', *command], env=env)
    payload = out / 'payload'
    destination = payload / 'opt/ros/humble'
    for name in packages:
        for directory in ('include', 'lib', 'share', 'local/lib'):
            base = install / name / directory
            if base.is_dir():
                for item in base.rglob('*'):
                    target = destination / item.relative_to(install / name)
                    if item.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif item.is_file():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if target.exists() and target.read_bytes() != item.read_bytes():
                            raise ValueError('Conflicting GP payload: ' + str(target))
                        shutil.copy2(item, target, follow_symlinks=True)
        if any((packages[name] / 'debian' / s).exists() for s in ('preinst', 'postinst', 'prerm', 'postrm')):
            raise ValueError('GP maintainer scripts require review')
    previous = prefixes + [install / n for n in packages]
    for file in destination.rglob('*'):
        if file.is_file() and file.suffix in ('.cmake', '.sh', '.bash', '.zsh', '.dsv', '.pc'):
            value = file.read_text()
            for prefix in sorted(previous, key=lambda p: -len(str(p))):
                value = value.replace(str(prefix), str(system))
            file.write_text(value)
    resources = destination / 'share/ament_index/resource_index/packages'
    if {p.name for p in resources.iterdir()} != set(packages):
        raise ValueError('GP payload must own exactly route_planner and planning_fault')
    libdirs = [install / n / 'lib' for n in packages] + [p / 'lib' for p in prefixes] + [system / 'lib']
    for directory in list(libdirs):
        if directory.is_dir():
            libdirs.extend(p for p in directory.rglob('*') if p.is_dir())
    runtime_libraries = {}
    system_libraries = {}
    for line in output(['ldconfig', '-p']).splitlines():
        if ' => ' in line:
            left, path = line.split(' => ', 1)
            system_libraries.setdefault(left.strip().split()[0], Path(path))
    for file in destination.rglob('*'):
        if not file.is_file():
            continue
        with file.open('rb') as stream:
            if stream.read(4) != b'\x7fELF':
                continue
        if machines[arch] not in output(['readelf', '-h', file], env=env):
            raise ValueError('GP ELF architecture mismatch')
        dynamic = output(['readelf', '-d', file], env=env)
        if str(out) in '\n'.join(line for line in dynamic.splitlines() if 'PATH' in line):
            raise ValueError('Build directory leaked into runtime search path')
        for soname in re.findall(r'\(NEEDED\).*?\[(.*?)\]', dynamic):
            matches = [p / soname for p in libdirs if (p / soname).is_file()]
            library = matches[0] if matches else system_libraries.get(soname)
            if library is None:
                raise ValueError('Unresolved runtime library: ' + soname)
            runtime_libraries[soname] = str(library)
    deb_version = version + '-r1.3.' + mode.lower()
    control = payload / 'DEBIAN'
    control.mkdir()
    (control / 'control').write_text(
        'Package: ros-humble-leador-route-planner\nVersion: ' + deb_version + '\nArchitecture: ' + arch +
        '\nMaintainer: Leador <dev@leador.com>\nSection: misc\nPriority: optional\n'
        'Provides: ros-humble-leador-planning-fault (= ' +
        manifest(packages['planning_fault'] / 'package.xml')[1] + '-r1.3.' + mode.lower() +
        ')\nConflicts: ros-humble-leador-planning-fault\nReplaces: ros-humble-leador-planning-fault\n'
        'Description: Global planner and planning fault library\n')
    release = out / 'release'
    release.mkdir()
    staged_deb = release / deb.name
    staged_archive = release / archive.name
    run(['dpkg-deb', '--root-owner-group', '--build', payload, staged_deb])
    def keep(info):
        return None if any(p in ('.git', '__pycache__', '.pytest_cache', 'deb_tmp') for p in Path(info.name).parts) else info
    with tarfile.open(staged_archive, 'w:gz') as tar:
        for name, path in packages.items():
            tar.add(path, arcname=name, filter=keep)
    receipt = {'package': 'route_planner', 'ros_version': version, 'deb_version': deb_version,
               'architecture': arch, 'module_diagnostics': mode, 'contained_ros_packages': list(packages),
               'dependencies': [], 'installation_dependency_policy': 'externally_prepared_no_depends',
               'runtime_libraries': runtime_libraries, 'dependency_debs': inputs,
               'dependency_providers': {n: {'prefix': str(p), 'package': owner, 'version': ver}
                                        for n, (p, owner, ver) in providers.items()},
               'deb_sha256': digest(staged_deb), 'source_sha256': digest(staged_archive),
               'source_files': {str(p.relative_to(source.parent)): digest(p)
                                for root in packages.values() for p in root.rglob('*') if p.is_file()
                                and not any(v in ('.git', '__pycache__', '.pytest_cache') for v in p.parts)}}
    staged_receipt = staged_deb.with_suffix('.json')
    staged_receipt.write_text(json.dumps(receipt, indent=2) + '\n')
    for staged, target in ((staged_archive, archive), (staged_receipt, deb.with_suffix('.json')),
                           (staged_deb, deb)):
        checked_path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged, target)
    output_lock.close()
    print('DEB:', deb)
    print('SOURCE:', archive)


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print('GP packaging failed:', exc, file=sys.stderr)
        sys.exit(1)
