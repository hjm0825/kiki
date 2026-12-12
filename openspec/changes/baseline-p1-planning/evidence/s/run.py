"""在仓库外构建测试副本，只读取发行包中的指定 OpenDRIVE 文件。"""
import argparse
import collections
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET

from deadline_probe import run as deadline_probe

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
S = ROOT / 'S'
CITY = 'opt/tadsim/resources/app/scenario/hadmap/sim_map_downtown_001.xodr'
TESTS = ['test_navigation_goal', 'test_replay_map', 'test_ready_deadline', 'test_runtime_diagnostics']


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_city(deb, target):
    item = next(i for i in json.loads((S/'distribution.json').read_bytes())['files']
                if i['path'] == 'packages/tadsim_1.0.0_amd64.deb')
    with deb.open('rb') as stream:
        if deb.stat().st_size != item['bytes'] or hashlib.file_digest(stream, 'sha256').hexdigest() != item['sha256']:
            raise ValueError('TAD Sim 安装包 SHA-256 或长度与 S/distribution.json 不符')
        stream.seek(0)
        if stream.read(8) != b'!<arch>\n':
            raise ValueError('无效 Debian 包')
        while header := stream.read(60):
            size = int(header[48:58])
            if header.startswith(b'data.tar.gz/'):
                with tarfile.open(fileobj=stream, mode='r|gz') as archive:
                    for member in archive:
                        if member.name.removeprefix('./') == CITY and member.isfile():
                            target.parent.mkdir(parents=True)
                            target.write_bytes(archive.extractfile(member).read())
                            return item['sha256']
                break
            stream.seek(size + size % 2, 1)
    raise ValueError('未找到城区地图')


def suite(work, targets, name):
    xml = work / (name + '.xml')
    cmd = [sys.executable, '-X', 'utf8', '-B', '-m', 'pytest', '-p', 'no:cacheprovider',
           '--tb=short', '-q', '-rs', '--basetemp', str(work / ('pytest-' + name)),
           '--junitxml', str(xml), *targets]
    done = subprocess.run(cmd, cwd=work, env={**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'},
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (work / (name + '.log')).write_bytes(done.stdout)
    cases = []
    for test in ET.parse(xml).iter('testcase'):
        item = dict(name=test.get('classname') + '.' + test.get('name'), result='passed')
        for tag, state in [('skipped', 'skipped'), ('failure', 'failed'), ('error', 'error')]:
            issue = test.find(tag)
            if issue is not None:
                detail = issue.get('message', '').replace(repr(str(work))[1:-1], '<work>')
                item.update(result=state, detail=detail.replace(str(work), '<work>'))
        cases.append(item)
    if not cases or done.returncode not in (0, 1):
        raise RuntimeError(done.stdout.decode('utf8', 'replace'))
    counts = dict(collections.Counter(c['result'] for c in cases))
    print(name, counts, flush=True)
    return dict(exit_code=done.returncode, counts=counts, cases=cases)


def graph_metrics(work, city_file):
    from city_map import CityMap, WIDTH_POLICY
    city = CityMap.open(city_file, work / 'audit')
    data = json.loads(city.bundle.effective_path.read_bytes())
    edges = [f['properties'] for f in data['features'] if f['geometry']['type'] == 'LineString']
    audit = json.loads((city.directory/'connections.json').read_bytes())
    widths = [e['lanewidth'] for e in edges]
    counts = dict(nodes=sum(f['geometry']['type'] == 'Point' for f in data['features']),
                  edges=len(edges), both_zero=sum(e['leftlanenum'] == e['rightlanenum'] == 0 for e in edges),
                  direction_108=sum(e['direct'] == 108 for e in edges),
                  lane_width_m=[min(widths), max(widths)],
                  lane_width_nonpositive=sum(w <= 0 for w in widths),
                  accepted=len(audit['accepted']), rejected=len(audit['rejected']),
                  width_estimated=sum(a['width_source'] == WIDTH_POLICY for a in audit['accepted']))
    # 不依赖符号链接，以独立副本重放原测试的缓存损坏条件。
    old = city.bundle.effective_path.stat().st_mtime_ns
    reused = CityMap.open(city_file, work / 'audit')
    assert reused.bundle.identity == city.bundle.identity and reused.bundle.effective_path.stat().st_mtime_ns == old
    broken = work / 'broken' / city.bundle.identity
    shutil.copytree(city.directory, broken)
    (broken / 'effective.json').write_bytes(b'{}')
    try:
        CityMap.open(city_file, broken.parent)
    except ValueError as err:
        assert '内容已变更' in str(err)
        counts['cache_copy_probe'] = 'passed'
    else:
        raise AssertionError('缓存损坏未被识别')
    print('city', counts, flush=True)
    return dict(counts=counts, manifest=city.manifest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--deb', type=Path, help='可选，使用清单中的 1.0.0 安装包读取原图')
    parser.add_argument('--out', type=Path, default=HERE / 'results.json')
    args = parser.parse_args()
    if ROOT == args.build.resolve() or ROOT in args.build.resolve().parents:
        raise ValueError('请指定仓库外构建目录')
    args.build.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='s-', dir=args.build.resolve()))
    print(work, flush=True)
    app = work / 'S'
    tools = Path('tools/tad_sim')
    tests = [str(Path('S')/tools/(name+'.py')) for name in TESTS]
    files = [Path('maps/city_map.py'), Path('maps/test_city_map.py'), tools/'desktop/scenes/横车穿行.sim',
             Path('adapter/tad_ros_runtime.py'), Path('adapter/tracker_core.py')]
    files += [tools/(name+'.py') for name in TESTS + ['release_store', 'native_scene', 'replay_map', 'runtime_diagnostics']]
    files += [p.relative_to(S) for p in (S/'maps/imports').glob('et3-*/*') if p.name in ['roads.xodr','map_manifest.json']]
    files += [p.relative_to(S) for p in (S/'vendor/tad-python-sdk-1.0.0').glob('*_pb2.py')]
    for file in files:
        (app/file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(S/file, app/file)
    sys.path[:0] = [str(app/'maps'), str(app/'adapter')]
    report = dict(revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                  python=sys.version,
                  scripts_sha256={name: digest(HERE/name) for name in ['run.py', 'deadline_probe.py']},
                  versions={d: importlib.metadata.version(d) for d in ['pytest','pyproj','protobuf','websocket-client']},
                  inputs_sha256={p.as_posix(): digest(app/p) for p in sorted(files)})
    if args.deb:
        city_file = app / 'vendor/tadsim-1.0.0' / CITY
        report['deb_sha256'] = read_city(args.deb, city_file)
        tests.append('S/maps/test_city_map.py')
        report['city'] = graph_metrics(work, city_file)
    else:
        report['city'] = '未传入 DEB，未收集城区用例'
    report['original'] = suite(work, tests, 'original')
    road = next((app/'maps/imports').glob('et3-84e8f2ac*/roads.xodr'))
    expected = json.loads((road.parent/'map_manifest.json').read_bytes())['xodr_sha256']
    report['ring_map'] = dict(checkout=digest(road), expected=expected)
    if digest(road) != expected:
        blob = subprocess.check_output(['git', 'show', 'HEAD:' + road.relative_to(work).as_posix()], cwd=ROOT)
        if hashlib.sha256(blob).hexdigest() == expected and road.read_bytes().replace(b'\r\n', b'\n') == blob:
            road.write_bytes(blob)
            report['ring_map']['lf_retry'] = suite(work, ['S/tools/tad_sim/test_replay_map.py::test_archive_road_5_matches_native_road_with_west_south_offset'], 'lf')
    report['deadline_probe'] = deadline_probe(app)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
    return report['original']['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
