"""对独立构建的副本追加只读观测点。仅指定序号 1001 与 1003 延长两次取锁的间隔。"""
from pathlib import Path
import sys
import hashlib
import shlex
import subprocess
from concurrent.futures import ThreadPoolExecutor

src, build, out = (Path(x).resolve() for x in sys.argv[1:])
out.mkdir(exist_ok=True)
trace = r'''
#include <fstream>
#include <sstream>
template <typename T> static void trace_route(const char *name, const T &r) {
  std::ofstream f("trace", std::ios::app);
  f << name;
  for (const auto &c : r.curves) {
    f << " " << c.points.size() << "," << c.orientations.size() << "," << c.curs.size()
      << "," << c.vels.size() << "," << c.llanenum.size() << "," << c.rlanenum.size()
      << "," << c.lanewidth.size() << "," << int(c.limit.direct) << "," << c.limit.maxspeed;
  }
  f << "\n";
}
template <typename T> static void trace_result(const char *name, const T &r) {
  std::ofstream("trace", std::ios::app) << name << " " << r.header.stamp.sec << " "
    << r.header.stamp.nanosec << " " << int(r.result_stage) << " " << r.compute_sequence
    << " " << r.goal_reached << " " << r.local_path.poses.size() << "\n";
}
'''
mb = {
    1524:'trace_route("merged",plan);',
    2650:'''trace_route("original",ori_route_);
        trace_route("business",global_route_);
        trace_route("executed",ctx.global_path);
        std::ofstream("trace",std::ios::app)<<"display "<<global_path_.size()<<"\\n";''',
    2673:'std::ofstream("trace",std::ios::app)<<"keep "<<currentcurve_<<" "<<lastcurve_<<"\\n";',
    2718:'std::ofstream("trace",std::ios::app)<<"commit "<<currentcurve_<<" "<<lastcurve_<<"\\n";',
    2968:'''std::ofstream("trace",std::ios::app)<<"input "<<planning_input.header.stamp.sec<<" "
        <<planning_input.header.stamp.nanosec<<" "<<currentcurve_<<" "<<lastcurve_
        <<" "<<planning_input.has_curve<<" "<<int(planning_input.nav_limit.direct)
        <<" "<<planning_input.nav_limit.maxspeed<<"\\n";''',
    2992:'std::ofstream("trace",std::ios::app)<<"timeout 9\\n";',
    3001:'bool widen = false;',
    3007:'''trace_result("goal", latest_planning_result_);
       widen = latest_planning_result_.compute_sequence == 1001 || latest_planning_result_.compute_sequence == 1003;''',
    3008:'if (widen) std::this_thread::sleep_for(std::chrono::milliseconds(35));',
    3073:'trace_result("consume", latest_planning_result_);',
}
lp = {1812:'''if (cv_width_ == 5 && cv_height_ == 1) {
   std::ofstream f("grid", std::ios::app);
   f << msg->header.frame_id;
   for (int j=0; j<5; ++j) f << " " << int(cv_map_.at<uchar>(0, j));
   f << "\\n";
 }'''}


def compile_one(package, changes, target, dep):
    source = src / package / 'src' / (package+'.cpp')
    expected = {'move_base':'83e9cac8438f2f396db018220f0048ba14666e24b05e0bb45cbd150d4588046f',
                'local_path_planner':'36b41b966c89a5333da051c43d8546a14468d604c14622850f9fe27c246feae4'}
    if hashlib.sha256(source.read_bytes()).hexdigest() != expected[package]:
        raise ValueError('测试插桩行号需要 81c17086 的 LF 版源码')
    lines = source.read_text().splitlines(keepends=True)
    for i, code in changes.items():
        lines[i-1] += code+'\n'
    edited = out / (package+'.cpp')
    edited.write_text(trace+''.join(lines))
    base = build / package
    flags = (base / 'CMakeFiles' / (target+'.dir') / 'flags.make').read_text().splitlines()
    flags = [t for line in flags if line.startswith('CXX_') for t in shlex.split(line.split(' = ')[1])]
    obj = out / (package+'.o')
    subprocess.run(['c++',*flags,'-I',source.parent,'-c',edited,'-o',obj],cwd=base,check=True)
    command = shlex.split((base / 'CMakeFiles' / (package+('_node' if package=='move_base' else '')+'.dir') / 'link.txt').read_text())
    command[command.index(dep)] = str(obj)
    command[command.index('-o')+1] = str(out / package)
    subprocess.run(command, cwd=base,check=True)


with ThreadPoolExecutor(2) as pool:
    futures = [pool.submit(compile_one, 'move_base', mb, 'move_base_core', 'libmove_base_core.a'),
               pool.submit(compile_one, 'local_path_planner', lp, 'local_path_planner',
                           'CMakeFiles/local_path_planner.dir/src/local_path_planner.cpp.o')]
    for f in futures:
        f.result()
