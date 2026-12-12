"""离线编译 P1 局部决策的 GoogleTest 套件。编译产物及临时消息结构体均在仓库外。"""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
SRC = ROOT / '算法/P1/src/local_decision'
MSG = SRC.parent / 'ld_local_decision_output_msgs/msg'
SETTINGS = SRC / 'config/local_decision.yaml'


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def message_headers(folder):
    """从仓库内 .msg 生成只含数据字段和常量的类型。未知语法一律报错。"""
    folder.mkdir(parents=True)
    types = {'bool': 'bool', 'float64': 'double', 'int8': 'std::int8_t',
             'int32': 'std::int32_t', 'uint64': 'std::uint64_t', 'string': 'std::string'}
    schemas = {path.stem: path for path in MSG.glob('*.msg')}
    for name, path in schemas.items():
        includes = ['#pragma once', '#include <cstdint>', '#include <string>', '#include <vector>']
        lines = ['namespace ld_local_decision_output_msgs::msg {', 'struct ' + name + ' {']
        for line in path.read_text(encoding='utf8').splitlines():
            field = line.split('#')[0].strip()
            if not field:
                continue
            token, key = field.split()
            base = token.removesuffix('[]')
            if base in schemas:
                header = re.sub(r'(?<!^)(?=[A-Z])', '_', base).lower()
                includes.append(f'#include "{header}.hpp"')
                cpp_type = base
            else:
                cpp_type = types[base]
            if token.endswith('[]'):
                cpp_type = f'std::vector<{cpp_type}>'
            if '=' in key:
                assert re.fullmatch(r'[A-Z_]+=\d+', key) and cpp_type == 'std::int32_t'
                lines.append(f'  static constexpr {cpp_type} {key};')
            else:
                assert key.isidentifier()
                lines.append(f'  {cpp_type} {key}{{}};')
        lines.extend(['};', '}', ''])
        header = re.sub(r'(?<!^)(?=[A-Z])', '_', name).lower()
        (folder / (header + '.hpp')).write_text('\n'.join(includes + lines), encoding='utf8')


def baseline_header(folder):
    # 仅采用下列标量，避免把 C++ 构造器默认值误认为当前部署参数。
    keys = {
        'enabled': 'enabled', 'force_all_scenes': 'force_all_scenes',
        'authoritative_obstacle_behavior': 'authoritative_obstacle_behavior',
        'release_cycles': 'stop_release_confirm_cycles',
        'motion_speed': 'authoritative_default_motion_speed',
        'horizon': 'algorithm.horizon', 'step': 'algorithm.time_step',
        'dt': 'prediction.dt', 'static_gap': 'static_overtake_min_gap'
    }
    settings = dict(re.findall(r'^\s*dynamic_decision\.([\w.]+):\s*([\w.]+)',
                               SETTINGS.read_text(encoding='utf8'), re.MULTILINE))
    lines = ['#pragma once', 'namespace baseline {']
    for name, key in keys.items():
        value = settings[key]
        if not re.fullmatch(r'true|false|\d+(\.\d+)?', value):
            raise ValueError((key, value))
        lines.append(f'constexpr auto {name} = {value};')
    (folder / 'baseline.hpp').write_text('\n'.join(lines + ['}', '']), encoding='utf8')
    return {key: settings[key] for key in keys.values()}


def export_coverage(compiler, work, binary):
    prof = work / 'ld.profdata'
    subprocess.run([compiler.with_name('llvm-profdata.exe'), 'merge', '-sparse',
                    work / 'default.profraw', '-o', prof], check=True, cwd=work)
    exported = subprocess.check_output([compiler.with_name('llvm-cov.exe'), 'export',
                                        '-summary-only', binary, '-instr-profile', prof], cwd=work)
    data = json.loads(exported)['data'][0]
    files = {}
    for entry in data['files']:
        path = Path(entry['filename']).resolve()
        if (SRC / 'src') not in path.parents and (SRC / 'include') not in path.parents:
            continue
        files[path.relative_to(ROOT).as_posix()] = {
            key: {k: entry['summary'][key][k] for k in ['count', 'covered']}
            for key in ('lines', 'functions', 'branches')}
    if not files:
        raise RuntimeError('没有本模块覆盖信息')
    totals = {key: {k: sum(row[key][k] for row in files.values())
                    for k in ['count', 'covered']} for key in ('lines', 'functions', 'branches')}
    totals['files'] = {'count': len(files), 'covered': sum(row['lines']['covered'] > 0
                                                          for row in files.values())}
    return {'totals': totals, 'files': files}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cxx', required=True, help='clang++ 或 g++ 路径')
    parser.add_argument('--gtest', type=Path, required=True, help='含 src/gtest-all.cc 的目录')
    parser.add_argument('--build', type=Path, required=True, help='仓库外构建目录')
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--out', type=Path, default=HERE / 'results.json')
    args = parser.parse_args()
    compiler = Path(shutil.which(args.cxx) or args.cxx).resolve(strict=True)
    gtest = args.gtest.resolve(strict=True)
    if ROOT in args.build.resolve().parents or ROOT == args.build.resolve():
        raise ValueError('构建目录需在仓库外')
    args.build.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='ld-', dir=args.build.resolve()))
    os.environ['PATH'] = str(compiler.parent) + os.pathsep + os.environ.get('PATH', '')
    print('build', work, flush=True)
    (work / 'glog').mkdir()
    shutil.copyfile(HERE / 'logging.h', work / 'glog/logging.h')
    message_headers(work / 'ld_local_decision_output_msgs/msg')
    config = baseline_header(work)

    blocked = {'local_decision_node.cpp', 'dynamic_decision_ros_adapter.cpp'}
    sources = [p for p in sorted((SRC / 'src').glob('*.cpp')) if p.name not in blocked]
    sources += [SRC / 'src/simulation/narrow_channel_simulation.cpp']
    sources += sorted((SRC / 'test').glob('test_*.cpp'))
    sources += [HERE / 'baseline.cpp', gtest / 'src/gtest-all.cc']
    flags = ['-std=c++17', '-O0', '-pthread', '-static', '-D_USE_MATH_DEFINES']
    profile = ['-fprofile-instr-generate', '-fcoverage-mapping']
    inc = [arg for d in [work, SRC / 'include', gtest / 'include', gtest] for arg in ('-I', str(d))]

    def compile_one(path):
        obj = work / (path.stem + '.o')
        cov = profile if (SRC / 'src') in path.parents else []
        subprocess.run([compiler, *flags, *cov, *inc, '-c', path, '-o', obj], cwd=work, check=True)
        return obj

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        objects = list(pool.map(compile_one, sources))
    binary = work / 'test_ld.exe'
    subprocess.run([compiler, *flags, *profile, *objects, '-o', binary], cwd=work, check=True)
    os.environ['LLVM_PROFILE_FILE'] = 'default.profraw'
    xml = work / 'tests.xml'
    completed = subprocess.run([binary, '--gtest_color=no', '--gtest_output=xml:' + str(xml)],
                               cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (work / 'console.log').write_bytes(completed.stdout)
    cases = []
    for case in ET.parse(xml).iter('testcase'):
        result = 'passed'
        failures = [item.attrib['message'] for item in case.findall('failure')]
        if failures:
            result = 'failed'
        elif case.get('status') != 'run' or case.find('skipped') is not None:
            result = 'skipped'
        item = {'name': case.get('classname') + '.' + case.get('name'), 'result': result}
        if failures:
            item['failures'] = failures
            print(item)
        cases.append(item)
    inputs = sorted({*sources[:-1], *SRC.rglob('*.hpp'), *MSG.glob('*.msg'),
                     SETTINGS, HERE / 'logging.h', Path(__file__).resolve()})
    report = {
        'revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'compiler': subprocess.check_output([compiler, '--version'], text=True).splitlines()[:2],
        'flags': flags, 'gtest_all_sha256': hash_file(sources[-1]),
        'inputs_sha256': {p.relative_to(ROOT).as_posix(): hash_file(p) for p in inputs},
        'scope': '原始 C++ 计算、场景与转换。使用日志接收适配和由 .msg 生成的普通结构体。未运行 ROS 2 节点、序列化、TF 或仿真。',
        'probe_yaml': config, 'exit_code': completed.returncode,
        'counts': {key: sum(c['result'] == key for c in cases)
                   for key in ('passed', 'failed', 'skipped')},
        'cases': cases
    }
    print(report['counts'])
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
    coverage = export_coverage(compiler, work, binary)
    coverage['flags'] = profile
    args.out.with_name('coverage.json').write_text(json.dumps(coverage, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
    print(coverage['totals'])
    if not cases or any(c['result'] != 'passed' for c in cases):
        raise SystemExit(1)
    raise SystemExit(completed.returncode)


if __name__ == '__main__':
    main()
