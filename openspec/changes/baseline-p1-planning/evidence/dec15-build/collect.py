"""在仓库根目录执行，参数为包含 release、test、extra 三个目录的独立输出根。"""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

run = Path(sys.argv[1]).resolve()
out = Path(__file__).resolve().parent
build = run / 'test/build'
src = run / '算法/P1/src'
installed = run / 'release/install'
deployed = Path('S/runs/tad-sim/modules/P1_Planning')
summary = {}


def table(name, header, rows):
    with (out / name).open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(header)
        writer.writerows(sorted(rows))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


metadata = json.loads((deployed / 'import.json').read_text())
release = json.loads((src.parent / 'release.json').read_text())
assert all(metadata[k] == v for k, v in release.items())
files = ['p1_planning/launch/planning.launch.py', 'p1_planning/config/planning.yaml',
         'route_planner/config/route_planner_params.yaml', 'move_base/config/move_base_params.yaml',
         'local_decision/config/local_decision.yaml']
files.extend(f'local_path_planner/config/{key}.yaml'
             for key in ('vehicle', 'gridmap_generator', 'lidar', 'control'))
for name in files:
    assert sha(src / name) == sha(installed / 'share' / name) == sha(deployed / 'install/share' / name), name
summary['release'] = release
summary['configs_sha256'] = {k: sha(src / k) for k in files}
nodes = ['route_map_server/route_map_server', 'route_planner/route_planner_node',
         'move_base/move_base', 'local_decision/local_decision_node', 'local_path_planner/local_path_planner']
summary['node_sha256'] = {k: {'release': sha(installed / 'lib' / k),
                              'deployed': sha(deployed / 'install/lib' / k)} for k in nodes}
summary['inputs'] = (run / 'input.sha256').read_text().splitlines()
for line in summary['inputs']:
    digest, path = line.split()
    if path.endswith('source.tar'):
        path = run / 'source.tar'
    assert sha(Path(path)) == digest

registered, cases, missing, totals = [], [], [], []
for manifest in sorted(src.glob('*/package.xml')):
    pkg = manifest.parent.name
    directory = build / pkg
    cache = (directory / 'CMakeCache.txt').read_text()
    assert 'BUILD_TESTING:' in cache and re.search(r'BUILD_TESTING:\w+=ON', cache)
    tests = {}
    for report in directory.glob('Testing/*/Test.xml'):
        for test in ET.parse(report).findall('Testing/Test'):
            name = test.findtext('Name')
            tests[name] = test.attrib['Status']
    ctest = directory / 'CTestTestfile.cmake'
    entries = set(re.findall(r'^add_test\(([^ ]+)', ctest.read_text(), re.M)) if ctest.exists() else set()
    assert entries == tests.keys(), (pkg, entries ^ tests.keys())
    functional = 0
    covered = set()
    for name, status in tests.items():
        kind = 'check' if name.startswith(('cppcheck', 'cpplint', 'copyright', 'flake8', 'pep257',
                                           'uncrustify', 'lint_cmake', 'xmllint')) else 'functional'
        registered.append((pkg, name, kind, status))
        functional += kind == 'functional'
        objdir = directory / 'CMakeFiles' / (name + '.dir')
        covered.update(str(f.relative_to(objdir))[:-2] for f in objdir.rglob('*.cpp.o'))
        if name == 'local_decision_bridge_test':
            covered.add('test/test_local_decision_bridge.py')
    for f in manifest.parent.rglob('*'):
        path = str(f.relative_to(manifest.parent))
        if f.suffix in ('.py', '.cpp', '.sh') and ('test/' in path or 'test' in f.stem) and path not in covered:
            missing.append((pkg, path))
    for f in directory.glob('test_results/*/*.xml'):
        for case in ET.parse(f).iter('testcase'):
            state = next((k for k in ['failure', 'error', 'skipped'] if case.find(k) is not None), 'passed')
            cases.append((pkg, f.name, case.get('classname'), case.get('name'), state))
    totals.append((pkg, len(tests), functional, list(tests.values()).count('failed')))
assert len(totals) == 30
table('packages.csv', ['包', '注册入口', '功能入口', '失败入口'], totals)
table('registered.csv', ['包', '入口', '类型', '结果'], registered)
table('unregistered.csv', ['包', '未单独或合并注册的测试与辅助源码'], missing)
table('cases.csv', ['包', '报告', '套件', '检查项', '结果'], cases)
summary['ctest'] = Counter((kind + '/' + state) for _, _, kind, state in registered)
summary['xunit'] = Counter(c[-1] for c in cases)
summary['gtest'] = Counter(c[-1] for c in cases if c[1].endswith('.gtest.xml'))
summary['pytest'] = Counter(c[-1] for c in cases if c[1] == 'local_decision_bridge_test.xunit.xml')
summary['colcon'] = (run / 'result.log').read_text().strip().splitlines()[-1]
extra = Counter()
for f in (run / 'extra').glob('*/*.xml'):
    for case in ET.parse(f).iter('testcase'):
        failure = case.find('failure')
        if failure is None:
            extra['pass'] += 1
        elif 'unhandled character' in failure.get('message', ''):
            extra['unreadable'] += 1
        else:
            extra['other_failure'] += 1
summary['cppcheck_retry'] = extra
print({k: v for k, v in summary.items() if k not in ('configs_sha256','node_sha256','inputs')})
(out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
