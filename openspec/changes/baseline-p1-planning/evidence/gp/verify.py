"""P1 GP 原始源码本机验证。仅在外部目录生成接口替身、对象和覆盖率原始记录。"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
SRC = ROOT/'算法/P1/src'
TOOLS = Path(os.environ.get('P1_TOOLS', 'D:/kiki-p1-tools')).resolve()
BIN = TOOLS/'llvm-mingw-20241217-ucrt-x86_64/bin'
GTEST = TOOLS/'googletest-1.14.0/googletest'
JSONCPP = TOOLS/'gp/jsoncpp-1.9.6'
WORK = TOOLS/'gp/build'
SHIM = WORK/'shim'
CXX = BIN/'clang++.exe'
PROF = ['-fprofile-instr-generate', '-fcoverage-mapping']
GPU = SRC/'route_planner'
P1 = WORK/'src'
SOURCES = [
    *sorted((GPU/'core/src').glob('*.cpp')),
    *[GPU/'src'/f'{f}.cpp' for f in ('dji', 'plan_validation', 'road_geometry', 'route_planner_config')],
    SRC/'planning_fault/src/plan_fault.cpp', SRC/'geo_lib/src/geo_ulti.cpp',
    SRC/'route_map_server/src/map_parser.cpp', SRC/'route_map_server/src/route_map.cpp',
]
TESTS = [
    *sorted((GPU/'test').glob('*.cpp')), GPU/'core/test/consumer/installed_core_test.cpp',
    SRC/'planning_fault/test/plan_fault_test.cpp', SRC/'route_map_server/test/route_map_test.cpp',
    SRC/'communication_msgs/test/global_planner_fault_test.cpp'
]
THIRD = [GTEST/'src/gtest-all.cc', GTEST/'src/gtest_main.cc', *sorted((JSONCPP/'src/lib_json').glob('*.cpp'))]


def put(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding='utf8')


def message_shape(name, body):
    lines = [f'struct {name} {{']
    for raw in body.splitlines():
        pair = raw.split('#', 1)[0].strip()
        if not pair:
            continue
        kind, field = pair.split()
        scalar = kind.removesuffix('[]')
        cpp = {'float64':'double', 'float32':'float', 'string':'std::string',
               'bool':'bool'}.get(scalar, scalar.replace('/', '::msg::'))
        if re.fullmatch(r'u?int\d+', scalar):
            cpp = f'std::{scalar}_t'
        if kind.endswith('[]'):
            cpp = f'std::vector<{cpp}>'
        lines.append(f'static constexpr {cpp} {field};' if '=' in field else f'{cpp} {field}{{}};')
    return '\n'.join([*lines, f'bool operator==(const {name}&) const = default;', '};'])


def make_shims():
    # 只生成数据形状，不生成 ROS 类型支持或序列化代码。
    header = """#pragma once
#include <cstdint>
#include <string>
#include <vector>
namespace builtin_interfaces::msg { struct Time { int32_t sec{}; uint32_t nanosec{}; bool operator==(const Time&) const = default; }; }
namespace std_msgs::msg { struct Header { builtin_interfaces::msg::Time stamp; std::string frame_id; bool operator==(const Header&) const = default; }; }
namespace geometry_msgs::msg {
struct Quaternion { double x{},y{},z{},w{1}; bool operator==(const Quaternion&) const = default; };
struct Point { double x{},y{},z{}; bool operator==(const Point&) const = default; };
struct Pose { Point position; Quaternion orientation; bool operator==(const Pose&) const = default; };
}
"""
    for pkg, names in [('sta_common_msgs','SelfDefine PointLimit NavLimit'),
                       ('sta_nav_msgs','SelfDefine Node Edge Area GeometryGraph Curve RoutePath'),
                       ('communication_msgs','GlobalPlannerFault')]:
        for name in names.split():
            shape = message_shape(name, (SRC/pkg/'msg'/f'{name}.msg').read_text('utf8'))
            header += f'namespace {pkg}::msg {{ {shape} }}\n'
    for name in ['GetRoutePath', 'GetTspPath']:
        req, res = (SRC/f'sta_nav_srvs/srv/{name}.srv').read_text('utf8').split('---')
        header += ('namespace sta_nav_srvs::srv { struct '+name+' { ' +
                   message_shape('Request', req) + message_shape('Response', res) + ' }; }\n')
    put(SHIM/'messages.hpp', header)
    for name in ('geometry_msgs/msg/point geometry_msgs/msg/pose sta_nav_msgs/msg/geometry_graph '
                 'sta_nav_msgs/msg/edge sta_nav_srvs/srv/get_route_path sta_nav_srvs/srv/get_tsp_path '
                 'communication_msgs/msg/global_planner_fault tf2_geometry_msgs/tf2_geometry_msgs').split():
        put(SHIM/f'{name}.hpp', '#include "messages.hpp"\n')
    put(SHIM/'jsoncpp/json/json.h', '#include <json/json.h>\n')
    put(SHIM/'glog/logging.h', '#pragma once\n#include <iostream>\n#define LOG(level) if (false) std::cerr\n')
    put(SHIM/'tf2/LinearMath/Quaternion.h', """#pragma once
#include <cmath>
namespace tf2 { struct Quaternion {
 double a{};
 void setRPY(double r, double p, double y){if (r || p) std::abort(); a=y/2;}
 double x(){return 0;} double y(){return 0;} double z(){return std::sin(a);} double w(){return std::cos(a);}
};}
""")
    put(SHIM/'rclcpp/rclcpp.hpp', """#pragma once
#include "messages.hpp"
#include <any>
#include <cmath>
#include <map>
#include <memory>
#include <set>
#define RCLCPP_INFO(...) ((void)0)
#define RCUTILS_LOG_SEVERITY_INFO 20
#define RCUTILS_LOG_SEVERITY_WARN 30
#define RCUTILS_LOG_SEVERITY_ERROR 40
#define RCUTILS_LOG_SEVERITY_DEBUG 10
struct rcutils_log_location_t { const char* fn; const char* file; size_t line; };
inline bool rcutils_logging_logger_is_enabled_for(const char*, int){return false;}
inline void rcutils_log(...) {}
namespace rclcpp {
struct Clock { builtin_interfaces::msg::Time now() {return {};} };
struct Logger { const char* get_name() const {return "";} };
inline Logger get_logger(const char*) {return {};}
inline bool started{};
inline void init(int, char**){started=true;}
inline bool ok(){return started;}
inline void shutdown(){started=false;}
struct Parameter {
 std::string key; std::any value;
 template<typename T> Parameter(std::string k, T v):key(k),value(v){}
};
struct NodeOptions {
 std::map<std::string,std::any> items;
 void use_global_arguments(bool){}
 void parameter_overrides(const std::vector<Parameter>& p){for(auto& e:p) items[e.key]=e.value;}
};
struct Node {
 NodeOptions opts; std::set<std::string> declared;
 Node(std::string, const NodeOptions& o):opts(o){}
 bool has_parameter(std::string key){return declared.count(key);}
 template<typename T>T declare_parameter(std::string key,T v){
   declared.insert(key); return opts.items.count(key)?std::any_cast<T>(opts.items.at(key)):v;
 }
};
}
#ifdef _WIN32
#include <filesystem>
#include <random>
inline char* mkdtemp(char* p){
 auto s=p+std::strlen(p)-6;
 for(int i=0;i<32;i++){
   std::snprintf(s,7,"%06x",std::random_device{}()&0xffffff);
   if (std::filesystem::create_directory(p)) return p;
 }
 return nullptr;
}
#endif
""")
    # 两个 ROS 包装方法逐字取自 P1，其余节点运行时不进入本机测试。
    cpp = (GPU/'src/route_planner.cpp').read_text('utf8').splitlines()
    wrappers = '\n'.join(cpp[1126:1133]+cpp[1147:1154])
    assert 'Planner::updateGraph' in wrappers and 'Planner::updatepointcloudobstacle' in wrappers
    put(SHIM/'route_planner/route_planner.h', """#pragma once
#include <rclcpp/rclcpp.hpp>
#include <route_planner/core_conversion.hpp>
#include <route_planner_core/planner.hpp>
namespace route_planner {
using planning_fault::PlanErrorCode;
struct RoutePlanner: gp_core::Planner {
 explicit RoutePlanner(const char*) {}
 bool updateGraph(sta_nav_msgs::msg::GeometryGraph&,const geometry_msgs::msg::Pose&,int&,bool,
                  PlanErrorCode = PlanErrorCode::GP4002_GOAL_OFF_GRAPH);
 bool updatepointcloudobstacle(sta_nav_msgs::msg::GeometryGraph&,std::vector<int>,const geometry_msgs::msg::Pose&);
};
""" + wrappers + '\n}\n')


def run(args, **kw):
    return subprocess.run([str(a) for a in args], cwd=WORK, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, encoding='utf8', errors='replace', **kw)


def build():
    inc = [SHIM, GTEST, GTEST/'include', JSONCPP/'include', P1/'route_planner/core/include',
           *[P1/p/'include' for p in ('route_planner','geo_lib','planning_fault','route_map_server','communication_msgs')]]
    args = [CXX,'-std=c++20','-O0','-D_USE_MATH_DEFINES','-include','cstring','-include','cmath','-include','algorithm',
            *['-I'+str(d) for d in inc]]
    units = [*SOURCES,*TESTS,HERE/'probe.cpp',*THIRD]
    # 在临时目录使用逐字副本，避开 Windows 跨编码路径。对象缓存区分全部项目头文件和命令行。
    for folder in ['route_planner','geo_lib','planning_fault','route_map_server','communication_msgs']:
        shutil.copytree(SRC/folder, P1/folder, dirs_exist_ok=True)
    shutil.copy2(HERE/'probe.cpp',WORK/'probe.cpp')
    # Windows 的 path 隐式转 wstring，仅临时副本的两处参数显式转 string。
    route_file = P1/'route_map_server/src/route_map.cpp'
    body = route_file.read_text('utf8')
    needle = 'parseFromFile(_map.source_path)'
    assert body.count(needle) == 2
    put(route_file, body.replace(needle, 'parseFromFile(_map.source_path.string())'))
    fingerprint = hashlib.sha256(str(args).encode())
    for d in (SHIM, P1):
        for path in sorted(d.rglob('*.h*')):
            if path.is_file():
                fingerprint.update(path.read_bytes())
    def compile_one(entry):
        index, path = entry
        src = P1/path.relative_to(SRC) if path.is_relative_to(SRC) else WORK/path.name if path.parent==HERE else path
        flags = PROF if path in SOURCES else []
        digest = fingerprint.copy()
        digest.update(str([src, flags]).encode())
        digest.update(src.read_bytes())
        obj = WORK/f'{index}-{digest.hexdigest()[:16]}.o'
        if not obj.exists():
            result = run([*args,*flags,'-c',src,'-o',obj])
            if result.returncode:
                print(result.stdout[:2200], flush=True)
                return None
        return obj
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        objs = list(executor.map(compile_one,enumerate(units)))
    if None in objs:
        raise RuntimeError('编译失败')
    exe = WORK/'gp.exe'
    link = run([CXX, '-static', *PROF, *objs, '-o', exe])
    if link.returncode:
        raise RuntimeError(link.stdout)
    return exe



def package_checks():
    test = P1/'route_planner/tools/test_package_gp.py'
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
               TEMP=str(WORK), TMP=str(WORK), TMPDIR=str(WORK))
    native = run([sys.executable, '-B', test, '-v'], env=env)
    results = {'native': {'exit_code': native.returncode, 'output':native.stdout.replace(str(WORK),'$WORK')}}
    if 'No module named \'fcntl\'' not in native.stdout:
        return results
    # 只测导入之后能独立执行的路径和参数检查。禁止进入锁逻辑。
    put(WORK/'import_only/fcntl.py', """LOCK_EX=2
LOCK_NB=4
def flock(*args):
    raise AssertionError('不可在本机模拟 POSIX 锁')
""")
    env['PYTHONPATH'] = str(WORK/'import_only')
    names=['invalid_mode_does_not_create_output','version_mismatch_does_not_create_output',
           'legacy_filename_and_default_workspace_layout','cleanup_cannot_remove_dependency_input',
           'symlink_cleanup_is_rejected','source_ancestor_and_symlink_release_rejected']
    checks={}
    for name in names:
        case = 'PackagingBoundaryTest.test_'+name
        result = run([sys.executable,'-B',test,case],env=env)
        checks[case] = ('passed' if not result.returncode else
                        '环境阻断 WinError 1314，无法创建符号链接' if 'WinError 1314' in result.stdout else
                        result.stdout.replace(str(WORK),'$WORK'))
    results['import_only'] = checks
    return results


def coverage(exe):
    run([BIN/'llvm-profdata.exe','merge','-sparse','cases.profraw','-o','gp.profdata'],check=True)
    output=run([BIN/'llvm-cov.exe','export','-summary-only',exe,'-instr-profile=gp.profdata'],check=True)
    metrics=('lines','functions','branches')
    files={}
    for record in json.loads(output.stdout)['data'][0]['files']:
        f=Path(record['filename'])
        if not f.is_relative_to(P1) or 'test' in f.parts or not record['summary']['lines']['count']:
            continue
        key=(SRC/f.relative_to(P1)).relative_to(ROOT).as_posix()
        files[key]={m:{n:record['summary'][m][n] for n in ('count','covered')} for m in metrics}
    totals={m:{n:sum(row[m][n] for row in files.values()) for n in ('count','covered')} for m in metrics}
    totals['files']={'count':len(files),'covered':sum(row['lines']['covered']>0 for row in files.values())}
    assert all(f.relative_to(ROOT).as_posix() in files for f in SOURCES)
    put(HERE/'coverage.json',json.dumps({'totals':totals,'files':files},ensure_ascii=False,indent=2)+'\n')
    print('Coverage', totals)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def execute(exe):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        env=dict(os.environ,LLVM_PROFILE_FILE='cases.profraw',TEMP=tmp,TMP=tmp,TMPDIR=tmp)
        for path in [WORK/'cases.profraw',WORK/'cases.json']:
            path.unlink(missing_ok=True)
        proc=run([exe,'--gtest_output=json:cases.json','--gtest_brief=1'],env=env)
        print(proc.stdout)
    data=json.loads((WORK/'cases.json').read_text('utf8'))
    cases=[]
    for suite in data['testsuites']:
        for case in suite['testsuite']:
            row={'name':suite['name']+'.'+case['name'],
                 'result':'failed' if case.get('failures') else 'passed' if case['result']=='COMPLETED' else 'skipped'}
            attrs={k:v for k,v in case.items() if k not in {'name','file','line','status','result','timestamp','time','classname'}}
            if attrs:
                row['evidence']=attrs
            cases.append(row)
    counts={k:sum(c['result']==k for c in cases) for k in ('passed','failed','skipped')}
    assert counts['passed']==data['tests']-data['failures']-data.get('skipped',0)
    assert counts['failed']==data['failures']
    tracked=[*SOURCES,*TESTS,GPU/'src/route_planner.cpp',GPU/'tools/package_gp.py',GPU/'tools/test_package_gp.py',
             HERE/'probe.cpp',HERE/'verify.py',*sorted((SRC/'route_map_server/test').glob('map*.json'))]
    for p in ('route_planner','geo_lib','planning_fault','communication_msgs','route_map_server'):
        tracked.extend((SRC/p).rglob('*.h*'))
    for p in ('sta_nav_msgs','sta_common_msgs','communication_msgs','sta_nav_srvs'):
        tracked.extend((SRC/p).rglob('*.msg' if p!='sta_nav_srvs' else '*.srv'))
    output={
        'revision':run(['git','-C',ROOT,'rev-parse','HEAD'],check=True).stdout.strip(),
        'compiler':run([CXX,'--version'],check=True).stdout.splitlines()[:2],
        'flags':['-std=c++20','-O0','-static','-D_USE_MATH_DEFINES',*PROF],
        'python':platform.python_version(),
        'gtest_all_sha256':sha(THIRD[0]),
        'jsoncpp_sha256':{f.name:sha(f) for f in THIRD[2:]},
        'inputs_sha256':{f.relative_to(ROOT).as_posix():sha(f) for f in sorted(tracked) if f.is_file()},
        'scope':'核心库、地图解析和缓存、故障库、转换与参数校验。使用消息结构、参数、时钟、日志和偏航四元数替身，未运行 ROS 节点和服务。Windows 地图缓存副本两处参数显式转字符串。',
        'exit_code':proc.returncode,'counts':counts,'cases':cases,'packaging':package_checks()
    }
    put(HERE/'results.json',json.dumps(output,indent=2,ensure_ascii=False)+'\n')
    coverage(exe)
    print('Packaging', {k:str(v)[:100] for k,v in output['packaging'].get('import_only',{}).items()})
    return proc.returncode


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True, parents=True)
    make_shims()
    exe = build()
    sys.exit(execute(exe))
