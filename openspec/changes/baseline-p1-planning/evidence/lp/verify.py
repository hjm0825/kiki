"""Offline LP/C1 baseline. No ROS, DDS, process launch or vehicle dynamics."""
import argparse
import builtins
import hashlib
import json
import math
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys
from types import ModuleType, SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
SRC = ROOT / "算法/P1/src"
LP = SRC / "local_path_planner"
C1 = ROOT / "算法/C1/src/c1_control"
CHECKS, SOURCES = [], {}


def source(path):
    content = path.read_bytes()
    SOURCES[path.relative_to(ROOT).as_posix()] = hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()
    return content.decode("utf8").replace("\r\n", "\n")


def check(name, condition, **values):
    CHECKS.append(dict(name=name, passed=bool(condition), **values))
    if not condition:
        print("FAIL", name, values, file=sys.stderr)


def stamp(ms):
    return NS(sec=ms // 1000, nanosec=(ms % 1000) * 1_000_000)


def pose(x, yaw=0, y=0):
    return NS(position=NS(x=x, y=y, z=0), orientation=NS(
        x=0, y=0, z=math.sin(yaw/2), w=math.cos(yaw/2)))


class Clock:
    ms = 1000

    @classmethod
    def now(cls):
        return NS(nanoseconds=cls.ms * 1_000_000, to_msg=lambda: stamp(cls.ms))

    @classmethod
    def monotonic(cls):
        return cls.ms / 1000


class Node:
    """Parameter lookup, clock and recording publishers only."""
    def __init__(self, name):
        self.params = {}
        self.sent_messages = {}

    def declare_parameter(self, key, default):
        self.params[key] = self.config.get(key, default)

    def get_parameter(self, key):
        return NS(value=self.params[key])

    def create_publisher(self, cls, name, qos):
        records = self.sent_messages[name] = []
        return NS(publish=records.append)

    def get_clock(self):
        return Clock

    def create_subscription(self, *args, **kwargs):
        pass

    create_timer = create_subscription


def load_tracker():
    # Execute the original two modules. Substitute imported infrastructure only.
    core = ModuleType("lp_evidence_core")
    sys.modules[core.__name__] = core
    path = C1 / "c1_control/tracker_core.py"
    exec(compile(source(path), str(path), "exec"), vars(core))
    Node.config = {k: float(v) for k, v in re.findall(
        r'^\s+(\w+):\s+([0-9.]+)', source(C1 / "config/control.yaml"), re.M)}
    phases = {k: int(v) for k, v in re.findall(
        r'uint8 (\w+)=(\d+)', source(SRC / "carla_sim_msgs/msg/TaskContext.msg"))}
    noop = lambda *args, **kwargs: None
    msg = lambda: NS(header=NS())
    ros = NS(Node=Node, SignalHandlerOptions=NS(), Clock=NS,
             ClockType=NS(STEADY_TIME=1), QoSProfile=NS,
             DurabilityPolicy=NS(TRANSIENT_LOCAL=1), ReliabilityPolicy=NS(BEST_EFFORT=1),
             ControlCommand=msg, ControlFeedback=msg, String=NS, TaskContext=NS(**phases),
             ControlLease=NS, VehicleGeometry=NS, TrajectoryInfos=NS, Odometry=NS, PlanningInput=NS)
    helpers = NS(DiagnosticSource=noop, capture_lease_receipt=noop, record_lease_receipt=noop,
                 remember_lease_context=noop, capture_lease_evaluation=noop, DeferredStopSignals=noop)

    def imports(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 1:
            return core if name == "tracker_core" else helpers
        if name.startswith("rclpy") or name.endswith(".msg"):
            return ros
        if name == "time":
            return Clock
        return builtins.__import__(name, globals, locals, fromlist, level)

    tracker = {"__name__": "lp_evidence_tracker",
               "__builtins__": dict(vars(builtins), __import__=imports)}
    path = C1 / "c1_control/tracker_node.py"
    exec(compile(source(path), str(path), "exec"), tracker)
    return tracker["TrackerNode"], phases


def c1_checks(samples):
    tracker, phases = load_tracker()

    def simulate(name, *, frame=None, x=0., y=0., yaw=0., speed=0., goal=2.,
                 ticks=1, phase="CONTROLLER_ACTIVE", command=0, direction=0,
                 destination=2, lease=True, traj_age=0, odom_age=0, v=0., stage=True):
        Clock.ms = 1000
        n = tracker()
        n.on_geometry(NS(wheelbase_m=3., max_steer_rad=.6, speed_kmh=[0., 10.], steer_fraction=[1., .8]))
        if frame:
            f = samples[frame]
            command, direction, destination, goal = f["task"], f["direction"], f["destination"], f["goal"]
            points = f["points"]
        else:
            points = [[0., v], [2., v], [4., v]]
        if phase:
            n.on_task_context(NS(scene_epoch=n.epoch, task_id=n.task,
                goal=NS(header=NS(frame_id="map"), pose=pose(goal)),
                control_allowed=phase=="CONTROLLER_ACTIVE", phase_code=phases[phase]))
        if stage:
            n.on_stage(NS(header=NS(stamp=stamp(Clock.ms)), user_task_type=NS(type=0),
                          has_curve=True, curve=NS(points=[pose(px).position for px,_ in points])))
        for k in range(ticks):
            Clock.ms = 1000 + k * 50
            if lease:
                n.on_lease(NS(header=NS(stamp=stamp(Clock.ms)), scene_epoch=n.epoch,
                              task_id=n.task, sequence=k+1, enabled=True, suspended=False))
            n.on_odom(NS(header=NS(stamp=stamp(Clock.ms-odom_age), frame_id="odom"),
                child_frame_id="base_link", pose=NS(pose=pose(x, yaw, y)), twist=NS(twist=NS(linear=NS(x=speed)))))
            n.on_traj(NS(header=NS(stamp=stamp(Clock.ms-traj_age), frame_id=f["frame"] if frame else "map"),
                task_type=NS(command=command), chassis_type=NS(type=f["chassis"] if frame else 0),
                run_direction_type=NS(type=direction), destination_info=NS(command=destination,position=pose(goal)),
                estop_command=NS(command=f["estop"] if frame else 0),
                trajectory=NS(points=[NS(pose=pose(px), longitudinal_velocity_mps=pv) for px,pv in points])))
            n.tick()
        history = n.sent_messages
        cmd = history["/sim/control_cmd"][-1]
        status = json.loads(history["/sim/tracker_status"][-1].data)
        feedback = [[m.feedback, m.header.stamp.sec*1000 + m.header.stamp.nanosec//1_000_000]
                    for m in history["/control_feedback"]]
        return dict(reason=status["reason"], target_mps=round(status["target_speed"], 7),
                    throttle=round(cmd.throttle,7), brake=round(cmd.brake,7), steer=round(cmd.steer,7),
                    feedback_code_ms=feedback)

    def test(name, reason, expected=None, **kw):
        result = simulate(name, **kw)
        passed = (result["reason"] == reason and result["feedback_code_ms"] == (expected or []))
        if reason == "tracking":
            passed &= result["throttle"] > 0 and result["brake"] == 0
        else:
            passed &= result["throttle"] == 0 and result["brake"] == 1
        check(name, passed, expected_reason=reason, expected_feedback=expected or [],
              input=kw, observed=result)

    test("C1.forward", "tracking", v=.5)
    test("C1.no_lease", "no_task_lease", lease=False, v=.5)
    test("C1.no_stage", "waiting_stage_trajectory", stage=False, v=.5)
    test("C1.stale_trajectory", "stale_trajectory", traj_age=501, v=.5)
    test("C1.stale_odometry", "stale_state", odom_age=501, v=.5)
    test("C1.forward_only", "unsupported trajectory frame/chassis/direction", direction=1)
    test("C1.cross_track", "cross-track error exceeds 0.5 m", y=.51, v=.5)
    test("C1.pause", "planner_stop", command=8, v=.5)
    test("C1.cancel_without_context", "canceled", [[9,2000]], command=9, phase=None, ticks=23)
    test("C1.cancel_with_active_context", "planner_stop", command=9, ticks=23)
    test("C1.stopping_context", "canceled", [[9,2000]], phase="STOPPING", lease=False, ticks=23)
    test("C1.arrival_950ms", "trajectory_stop", x=2., ticks=20)
    test("C1.arrival_once", "stage_arrived", [[2,2000]], x=2., ticks=24)
    test("C1.arrival_speed_high", "trajectory_stop", x=2., speed=.006, ticks=23)
    test("C1.arrival_14cm", "stage_arrived", [[2,2000]], x=1.86, ticks=23)
    test("C1.arrival_16cm", "trajectory_stop", x=1.84, ticks=23)
    test("C1.normal_parking_16cm", "stage_arrived", [[2,2000]], x=1.84, destination=1, ticks=23)
    test("C1.arrival_yaw_9deg", "destination_heading_outside_arrival_tolerance",
         x=2., yaw=math.radians(9), ticks=23)
    if samples:
        test("LP_C1.normal", "tracking", frame="normal")
        test("LP_C1.follow_zero_observed", "tracking", frame="follow_zero", x=2., speed=.3)
        test("LP_C1.blocked", "planner_stop", frame="blocked")
        test("LP_C1.timeout", "planner_stop", frame="timeout")
        test("LP_C1.stop", "planner_stop", frame="stop")
        test("LP_C1.pause", "planner_stop", frame="pause")
        test("LP_C1.cancel_active_context", "planner_stop", frame="cancel", ticks=23)
        test("LP_C1.cancel_stopping_context", "canceled", [[9,2000]], frame="cancel", phase="STOPPING", ticks=23)
        test("LP_C1.reverse", "unsupported trajectory frame/chassis/direction", frame="reverse")
        test("LP_C1.extension_arrival", "stage_arrived", [[2,2000]],
             frame="extension", x=samples["extension"]["goal"]+.12, ticks=23)


CPP_SEGMENTS = {"callbacks": [(8756,8777),(9308,9471),(10144,10201),(10733,11006),(11008,11032)],
                "state": [(393,410)], "task": [(8813,8831)], "apply": [(10590,10633)],
                "guard": [(10635,10643)], "report": [(9032,9066)], "finish": [(10662,10702)],
                "narrow_start": [(10258,10304)], "narrow_block": [(10365,10419)]}


def cpp_checks(tmp, compiler, coverage):
    tmp.mkdir(exist_ok=True, parents=True)

    def put(rel, content):
        p = tmp / rel
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_bytes(content.encode("utf8"))

    put("rclcpp/rclcpp.hpp", r"""
#pragma once
#include <iostream>
#include <sstream>
#include <string>
#include <cstdint>
#define RCL_ROS_TIME 0
namespace rclcpp {
struct Time {
    int64_t ns;
    Time(int sec=0,int nano=0,int type=0):ns(int64_t(sec)*1000000000+nano){}
    int get_clock_type() const{return 0;}
    int64_t nanoseconds() const{return ns;}
    double seconds() const{return ns/1e9;}
    Time operator-(Time other) const{Time result; result.ns=ns-other.ns; return result;}
};
struct Node{Time now() const {return Time(1,0,0);}};
}
""")
    put("sta_nav_msgs/msg/curve.hpp", r"""
#pragma once
#include <vector>
namespace sta_nav_msgs::msg {
struct Curve{
    struct Point{double x,y;};
    std::vector<Point> points;
    std::vector<double> curs,vels;
    struct {int direct=3;} limit;
};
}
""")
    put("glog/logging.h", "#pragma once\n#define LOG(level) std::cerr\n#define LOG_EVERY_N(level,n) std::cerr\n")
    constants = []
    for name in ("ChassisType","RunDirectionType","TaskType","DestinationInfo","EStopCommand",
                 "BehaviorDecisionMsg","UserTaskType","ControlFeedback","PlanningResult"):
        path, = SRC.glob("*/msg/"+name+".msg")
        pairs = re.findall(r"^\s*(?:uint8|int32)\s+(\w+)\s*=\s*(\d+)", source(path), re.M)
        constants.append("struct Codes"+name+" {enum {"+",".join(k+"="+v for k,v in pairs)+"};};")
    put("constants.inc", "\n".join(constants))
    for f in ("velocity_set.h","offset_transition.hpp"):
        put("local_path_planner/"+f, source(LP / "include/local_path_planner" / f))
    put("velocity_set.cpp",source(LP / "src/velocity_set.cpp"))
    put("fixture.cpp",source(HERE / "fixture.cpp"))
    header = source(LP / "include/local_path_planner/local_path_planner.h").splitlines(True)
    cpp = source(LP / "src/local_path_planner.cpp").splitlines(True)
    for key, spans in CPP_SEGMENTS.items():
        lines = header if key=="state" else cpp
        put(key+".inc", "\n".join("".join(lines[lo-1:hi]) for lo,hi in spans))

    def run(*args, env=None):
        result = subprocess.run(args, cwd=tmp, capture_output=True, env=env)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf8",errors="replace") or str(result.returncode))
        return result.stdout.decode("utf8")

    command = [str(compiler), "-std=c++17","-O0","-I.","velocity_set.cpp","fixture.cpp","-o","tests.exe"]
    if os.name == "nt":
        command.append("-static")
    if coverage:
        command += ["-fprofile-instr-generate","-fcoverage-mapping"]
    run(*command)
    raw = run(str(tmp/"tests.exe"), env={**os.environ,"LLVM_PROFILE_FILE":"lp.profraw"})
    samples = {}
    for line in raw.splitlines():
        item = json.loads(line)
        if "sample" in item:
            samples[item["sample"]] = item
        else:
            CHECKS.append(item)
    info = {"compiler":run(str(compiler),"--version").splitlines()[0], "segments": CPP_SEGMENTS}
    if coverage:
        ext = ".exe" if os.name=="nt" else ""
        run(str(compiler.with_name("llvm-profdata"+ext)), "merge", "-sparse", "lp.profraw", "-o", "lp.profdata")
        cov = json.loads(run(str(compiler.with_name("llvm-cov"+ext)), "export","-summary-only",
                             "tests.exe","-instr-profile=lp.profdata"))
        info["coverage"] = {Path(f["filename"]).name: {
            key: {col: f["summary"][key][col] for col in ["count","covered"]}
            for key in ["functions","lines","branches"]}
            for f in cov["data"][0]["files"] if f["summary"]["lines"]["count"] and Path(f["filename"]).name in
            {"velocity_set.cpp","offset_transition.hpp",*(k+".inc" for k in CPP_SEGMENTS)}}
    info["samples"] = {name: dict({k:v for k,v in f.items() if k!="points"},
                                length=len(f["points"]), first=f["points"][0], second=f["points"][1],
                                last=f["points"][-1]) for name,f in samples.items()}
    return info,samples


def main():
    source(HERE / "verify.py")
    cli=argparse.ArgumentParser()
    cli.add_argument("--build",type=Path, default=Path("D:/kiki-p1-tools/lp") if os.name=="nt" else Path("/tmp/kiki-p1-lp"))
    cli.add_argument("--compiler",type=Path)
    cli.add_argument("--skip-cpp",action="store_true")
    cli.add_argument("--no-coverage",action="store_true")
    cli.add_argument("--output",type=Path)
    args=cli.parse_args()
    info,samples=None,{}
    if not args.skip_cpp:
        compiler=args.compiler or Path(shutil.which("clang++") or "clang++")
        info,samples=cpp_checks(args.build.resolve(),compiler.resolve(),not args.no_coverage)
    hits={}
    def trace(frame,event,arg):
        name=frame.f_code.co_filename
        if name in filenames:
            if event=="line":
                hits.setdefault(Path(name).name,set()).add(frame.f_lineno)
            return trace
    filenames={str(C1/"c1_control"/name) for name in ("tracker_core.py","tracker_node.py")}
    sys.settrace(trace)
    try:
        c1_checks(samples)
    finally:
        sys.settrace(None)
    result={"scope":"offline LP code excerpts + C1 scripts, synthetic inputs, no ROS or simulator",
            "python":platform.python_version(), "c1_executed_lines":{k:sorted(v) for k,v in hits.items()},
            "cpp":info, "sha256_lf":SOURCES, "checks":CHECKS, "count":len(CHECKS),
            "failed":sum(not c["passed"] for c in CHECKS)}
    rendered=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
    if args.output:
        args.output.write_bytes((rendered+"\n").encode("utf8"))
        print("count",result["count"],"failed",result["failed"])
    else:
        print(rendered)
    return int(result["failed"]>0)


if __name__=="__main__":
    sys.exit(main())

