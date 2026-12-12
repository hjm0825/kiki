"""Run the P1 diagnostic-source state machine in a single-threaded test process."""
import hashlib
import json
import os
import subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[4]
src = root / '算法/P1/src/module_diagnostics'
work = Path(os.getenv('DIAG_BUILD', 'D:/kiki-p1-tools/diag')).resolve()
compiler = os.getenv('CXX', 'D:/kiki-p1-tools/llvm-mingw-20241217-ucrt-x86_64/bin/clang++.exe')
hashes = {}


def read(path):
    hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return path.read_text('utf8')


def message(name):
    result = 'struct ' + name + ' {\n'
    for field in read(src / 'msg' / (name + '.msg')).splitlines():
        if not field.strip() or field.startswith('#'):
            continue
        kind, key = field.split()
        base = kind.split('[')[0].split('/')[-1]
        if base.startswith('uint'):
            base += '_t'
        if base == 'string':
            base = 'std::string'
        if kind.endswith('[]'):
            base = 'std::vector<' + base + '>'
        result += f'  {base} {key}{{}};\n'
    return result + '};\n'


(work / 'rclcpp').mkdir(parents=True, exist_ok=True)
(work / 'rclcpp/rclcpp.hpp').write_text("""
struct rmw_gid_t;
namespace rclcpp {
struct Node {};
template<class T> struct Publisher {using SharedPtr=void*;};
}
""", 'utf8')
read(src / 'include/module_diagnostics/diagnostic_source.hpp')
lines = read(src / 'diagnostic_source.cpp').splitlines(keepends=True)
assert len(lines) == 495 and 'struct Flight' in lines[25] and 'Source::begin' in lines[280]
unit = lines[0] + ''.join(lines[2:14]) + '\nnamespace module_diagnostics::msg {\n'
unit += message('DiagnosticIssue') + message('ModuleHealth') + '}\n'
unit += ''.join(lines[16:19]) + """
static uint64_t clock_ns = 1000000000;
static uint64_t now_ns() {return clock_ns;}
"""
unit += ''.join(lines[25:219]) + """
static std::shared_ptr<Source::State> state;
std::shared_ptr<Source> Source::create(rclcpp::Node &, const std::string & id,
                                      const std::vector<ModuleSpec> &) noexcept {
    state=std::make_shared<State>();
    state->instance="fixture";
    state->modules[id].value.module_id=id;
    return std::shared_ptr<Source>(new Source(state));
}
Source::~Source() = default;
"""
unit += ''.join(lines[280:443]) + ''.join(lines[451:]) + '\n' + read(here / 'probe.cpp')
(work / 'test.cpp').write_text(unit, 'utf8')
subprocess.run([compiler, '-std=c++17', '-static', '-I.', '-I', src / 'include',
                'test.cpp', '-o', 'test.exe'], cwd=work, check=True)
run = subprocess.run([work / 'test.exe'], cwd=work, capture_output=True, encoding='utf8')
cases = []
for line in run.stdout.splitlines():
    name, expected, actual = line.split('\t')
    cases.append(dict(name=name, result='passed' if expected == actual else 'failed',
                      expected=expected, actual=actual))
failed = sum(c['result'] == 'failed' for c in cases)
report = dict(revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
              compiler=subprocess.check_output([compiler, '--version'],text=True).splitlines()[0],
              inputs_sha256=hashes, scope='R8 诊断源原文隔离运行，注入时钟和消息结构，无 ROS 或 move_base 进程',
              exit_code=run.returncode, stderr=run.stderr, cases=cases,
              counts=dict(passed=len(cases)-failed, failed=failed, skipped=0))
(here / 'results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', 'utf8')
print(report['counts'], [c for c in cases if c['result']=='failed'], run.stderr)
raise SystemExit(bool(run.returncode or failed or not cases))
