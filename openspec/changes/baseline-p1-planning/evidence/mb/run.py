"""Windows 离线测试。编译完整 decider 和 MB 的逐行原文切片。"""
import os, sys, json, subprocess, re, tempfile, hashlib, runpy
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[4]
src = root/'算法/P1/src'
tools = Path(os.environ.get('P1_TOOLS', r'D:\kiki-p1-tools'))
bin_dir = tools/'llvm-mingw-20241217-ucrt-x86_64/bin'
gt = tools/'googletest-1.14.0/googletest'
build = tools/'mb'
build.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(dir=build))
print(work, flush=True)
cc = [bin_dir/'clang++.exe','-std=c++17','-O0','-static','-I',gt,'-I',gt/'include',
      '-I',work,'-I',src/'decider/include','-I',src/'move_base/include']

def run(*args, **kw):
    return subprocess.run(args, check=True, cwd=work, **kw)

obj = build/'gtest.o'
if not obj.exists():
    run(*cc, '-c',gt/'src/gtest-all.cc','-o',obj)
cc += ['-fprofile-instr-generate','-fcoverage-mapping']
runpy.run_path(str(here.parent/'ld/run.py'))['message_headers'](work/'ld_local_decision_output_msgs/msg')
def put(name, data):
    f = work/name
    f.parent.mkdir(parents=True,exist_ok=True)
    f.write_text(data,encoding='utf8')

put('glog/logging.h','#pragma once\n#include <iostream>\n#define LOG(x) if(false) std::cerr\n')
for name in ('geometry_msgs/msg/pose','geometry_msgs/msg/point','geometry_msgs/msg/pose_stamped',
             'sta_nav_msgs/msg/route_path','sta_nav_msgs/msg/curve'):
    put(name+'.hpp','#include "fields.hpp"\n')

fields = ['''#pragma once
#include <cstdint>
#include <string>
#include <memory>
#include <vector>
namespace builtin_interfaces::msg { struct Time {int32_t sec{}; uint32_t nanosec{};}; }
namespace std_msgs::msg { struct Header {builtin_interfaces::msg::Time stamp; std::string frame_id;}; }
namespace geometry_msgs::msg {
struct Point {double x{},y{},z{};};
struct Quaternion {double x{},y{},z{},w{1};};
struct Pose {Point position; Quaternion orientation;};
struct PoseStamped {std_msgs::msg::Header header; Pose pose;};
}
namespace nav_msgs::msg {
struct Path {std_msgs::msg::Header header; std::vector<geometry_msgs::msg::PoseStamped> poses;};
struct OccupancyGrid {
 using SharedPtr=std::shared_ptr<OccupancyGrid>;
 std_msgs::msg::Header header;
 struct {geometry_msgs::msg::Pose origin; uint32_t width{},height{}; float resolution{};} info;
 std::vector<int8_t> data;
};
}''']
generated=set()
def schema(name):
    if name in generated: return
    generated.add(name)
    pkg,key=name.split('/')
    lines=['namespace '+pkg+'::msg { struct '+key+' {using SharedPtr=std::shared_ptr<'+key+'>;']
    for raw in (src/pkg/'msg'/(key+'.msg')).read_text(encoding='utf8').splitlines():
        line=raw.split('#')[0].strip()
        if not line: continue
        token,field=line.split()
        base=token.removesuffix('[]')
        if base.startswith('sta_'): schema(base)
        t={'string':'std::string','float32':'float','float64':'double'}.get(base,base.replace('/','::msg::'))
        if re.fullmatch('u?int[0-9]+',t): t+='_t'
        if token.endswith('[]'): t='std::vector<'+t+'>'
        lines.append('static constexpr '+t+' '+field+';' if '=' in field else t+' '+field+'{};')
    fields.extend(lines+['};}'])
for k in ['sta_nav_msgs/RoutePath','ld_decider_msgs/PlanningResult','ld_decider_msgs/DeciderOutput']: schema(k)
put('fields.hpp','\n'.join(fields))
mb=src/'move_base/src/move_base.cpp'
lines=mb.read_text(encoding='utf8').splitlines()
parts={'methods':[(86,104),(681,687),(1398,1982),(3892,4329),(4398,4509)],'output':[(3160,3202)],
       'input':[(2938,2960)],'wait':[(2974,3057)],'consume':[(3059,3094)]}
cc += ['-I',src/'geo_lib/include','-D_USE_MATH_DEFINES','-include','algorithm']
header=(src/'move_base/include/move_base/move_base.h').read_text(encoding='utf8')
put('constants.inc','\n'.join(line for line in header.splitlines() if re.match(
    r'\s*constexpr \w+ (CURVE_TYPE_PRESET|PATH_RESOLUTION|YAW_CONTINUITY_TOLERANCE|MIN_CURVE_POINTS|MANUAL_MODE_GOAL_DISTANCE|WAYPOINT_MATCH_DIST_SQ)\b',line)))
for key,spans in parts.items():
    put(key+'.inc',''.join(f'#line {a} "{mb.as_posix()}"\n'+'\n'.join(lines[a-1:b])+'\n' for a,b in spans))
put('deciders.cpp',''.join('#include "'+p.as_posix()+'"\n' for p in sorted((src/'decider/src').glob('*.cpp'))))
binaries=[]
def check(name,*files):
    exe=work/(name+'.exe')
    run(*cc,*files,'-o',exe)
    binaries.append(exe)
    proc=subprocess.run([exe,'--gtest_output=json:'+name+'.json'],cwd=work,capture_output=True,
                        env=dict(os.environ,LLVM_PROFILE_FILE=name+'.profraw'))
    print(proc.stdout.decode('utf8',errors='replace'))
    if proc.returncode: print(proc.stderr); proc.check_returncode()
    if name=='scene': (work/'timeout.txt').write_bytes(re.search(rb'timeout_ms=(\d+)',proc.stdout)[1])
check('timing',src/'move_base/test/diagnostic_cycle_timing_test.cpp')
check('scene','deciders.cpp',src/'decider/test/test_scene_decider.cpp',here/'bridge.cpp',src/'geo_lib/src/geo_ulti.cpp',obj)
result = json.loads((work/'scene.json').read_bytes())
tests=[s['name']+'.'+t['name'] for s in result['testsuites'] for t in s['testsuite'] if t['result']=='COMPLETED']
assert len(tests)==result['tests'] and not result['failures']
run(bin_dir/'llvm-profdata.exe','merge','-sparse',*work.glob('*.profraw'),'-o','merged.profdata')
data=json.loads(run(bin_dir/'llvm-cov.exe','export','-summary-only',binaries[0],'-object',binaries[1],
                     '-instr-profile=merged.profdata',stdout=subprocess.PIPE).stdout)['data'][0]
files={}
for row in data['files']:
    path=Path(row['filename']).resolve()
    if path.name=='methods.inc': path=mb
    if src in path.parents and 'test' not in path.parts:
        files[path.relative_to(root).as_posix()]={k:{m:row['summary'][k][m] for m in ('covered','count')} for k in ('lines','functions','branches')}
totals={k:{m:sum(v[k][m] for v in files.values()) for m in ('covered','count')} for k in ('lines','functions','branches')}
print(totals)
for name,data in [('coverage',dict(files=files,totals=totals)),('results',dict(tests=tests,timing_exit=0,timeout_ms=int((work/"timeout.txt").read_text()),move_base_slices=parts,source_sha256=hashlib.sha256(mb.read_bytes()).hexdigest()))]:
    (here/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
(here/'observations.csv').write_bytes((work/'observations.csv').read_bytes())
