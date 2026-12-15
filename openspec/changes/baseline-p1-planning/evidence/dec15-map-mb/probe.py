"""ROS 2 Humble 对照。独立进程跑地图、GP、MB、LD，测试端代替 LP。"""
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import struct
import subprocess
import tempfile
import time
import yaml
import rclpy
from rclpy.action import ActionClient
from rosidl_runtime_py.convert import message_to_ordereddict
from tf2_ros import StaticTransformBroadcaster
from rosgraph_msgs.msg import Clock
from std_msgs.msg import Int16
from geometry_msgs.msg import Pose, PoseStamped, TransformStamped
from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import PointCloud2, PointField
from route_map_srvs.srv import GetRouteMap
from sta_nav_srvs.srv import GetRoutePath, GetTspPath
from sta_nav_msgs.msg import GeometryGraph
from communication_msgs.msg import GlobalPlannerFault
from module_diagnostics.msg import ModuleHealth
from move_base_msgs.action import MoveBase
from ld_decider_msgs.msg import PlanningInput, PlanningResult, DeciderOutput
from ld_local_decision_output_msgs.msg import (RoadWidthContextMsg, MapElementContextMsg,
    LocalDecisionFrameMsg, LocalSceneStatusMsg, LocalPlannerStatusMsg, ObstacleMapContextMsg)

root = Path(__file__).resolve().parents[5]
install = root / 'S/runs/tad-sim/modules/P1_Planning/install'
log = Path(tempfile.mkdtemp(prefix='mapmb-'))
os.environ['ROS_LOG_DIR'] = str(log)
graph = log / 'graph.json'
procs = []
received = defaultdict(list)
rows = []
print(log, flush=True)


def record(case, **data):
    row = dict(case=case, **data)
    rows.append(row)
    print(json.dumps(row, ensure_ascii=False), flush=True)


def run(package, executable, config=None, remaps=(), **params):
    binary = install / 'lib' / package / executable
    if package in ('move_base','local_path_planner') and 'OBS_BIN' in os.environ:
        binary = Path(os.environ['OBS_BIN']) / executable
    args = [str(binary), '--ros-args', '-r', '__node:='+executable]
    if package == 'local_decision':
        args.insert(1,'--glog_dir:='+str(log/'ld_'))
    if config:
        for path in (f'{package}/config/{config}.yaml', 'p1_planning/config/planning.yaml'):
            args.extend(['--params-file', str(install / 'share' / path)])
    for name, value in dict(use_sim_time=True, **params).items():
        args.extend(['-p', f'{name}:={value}'])
    for name, target in remaps:
        args.extend(['-r', f'{name}:={target}'])
    with (log / (package+'.log')).open('wb') as f:
        procs.append(subprocess.Popen(args, stdout=f, stderr=f, cwd=log))


def spin(seconds, done=lambda: False):
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            return False
        for p in procs:
            if p.poll() is not None:
                raise RuntimeError((p.args[0], p.returncode))
        rclpy.spin_once(n, timeout_sec=.01)
    return True


def wait(fut):
    assert spin(25, fut.done)
    return fut.result()


def listen(topic, kind):
    n.create_subscription(kind, topic, received[topic].append, 100)


def pose(x, y=0, yaw=0):
    p = Pose()
    p.position.x, p.position.y = float(x), float(y)
    p.orientation.z, p.orientation.w = math.sin(yaw/2), math.cos(yaw/2)
    return p


def fixture(direct=108, missing=False, area=False, lanes=0, turn=0, multiple=False,
            parallel=False, width=3.5, middle='B', arc=False):
    coords = [[0., 0.], [10., 0.], [10+10*math.cos(turn), 10*math.sin(turn)]]
    features = []

    def feature(kind, xy, **props):
        features.append(dict(geometry=dict(type=kind, coordinates=xy), properties=props))
    for name, p in zip('ABC', coords):
        feature('Point', p, id=name, name='park' if multiple and name != 'A' else
                middle if name == 'B' else name, yaw=0.)
    for i, eid in enumerate(['AB', 'BC'] + (['AB'] if parallel else [])):
        pts = coords[i % 2:i % 2+2]
        if arc and not i:
            pts = [pts[0], [5., .5], pts[1]]
        feature('MultiPoint' if len(pts) == 3 else 'LineString', pts,
                id=eid if i < 2 else 'AB2', name=eid if i < 2 else 'weight5',
                startid=eid[0], endid='X' if missing and not i else eid[1],
                direct=direct, chassistype=20, linetype='normal', maxspeed=1.5,
                minspeed=0, maxtheta=1, mintheta=-1, selftheta=.5, slowdis=2,
                followdis=.4, obsvalue=200, obstype=0, plantype=0, controltype=0,
                leftlanenum=lanes, rightlanenum=lanes, runtype=0, xytolerance=.2,
                thtolerance=.2, lanewidth=width)
    if area:
        feature('Polygon', [[[9,-1],[11,-1],[11,1],[9,1],[9,-1]]],
                id='zone', name='zone', type=2)
    return json.dumps(dict(features=features))


def tick():
    global stamp
    stamp = rclpy.time.Time(nanoseconds=time.monotonic_ns()-start+100_000_000_000).to_msg()
    clock.publish(Clock(clock=stamp))


def request(case, mode=10, start=None, goal=None, points=None):
    req = GetRoutePath.Request()
    req.plantype, req.start, req.goal = mode, start or pose(0), goal or pose(20)
    req.points = points or []
    answer = wait(gp.call_async(req)).routepath
    spin(.08)
    fault = received['/diagnostics/global_planner'][-1]
    record(case, mode=mode, frame=answer.header.frame_id, fault=fault.fault_code,
           edges=[[c.id, c.limit.direct, round(c.startnode.point.x, 6), round(c.endnode.point.x, 6)]
                  for c in answer.curves])


def cloud(x, age):
    msg = PointCloud2(height=1, width=1, point_step=12, row_step=12, is_dense=True)
    msg.header.frame_id = 'base_link'
    msg.header.stamp.sec = stamp.sec - age
    msg.fields = [PointField(name=k, offset=i*4, datatype=PointField.FLOAT32, count=1)
                  for i, k in enumerate('xyz')]
    msg.data = struct.pack('<fff', x, 0., 0.)
    points_pub.publish(msg)
    spin(.15)


def swap(case, data):
    if data is None:
        graph.unlink()
    else:
        temp = graph.with_suffix('.tmp')
        temp.write_text(data)
        temp.replace(graph)
    graphs = received['/json_route_map']
    before = len(graphs)
    assert spin(4, lambda: len(graphs) >= before+2)
    current = wait(maps.call_async(GetRouteMap.Request())).routemap
    after = len(graphs)
    assert spin(2, lambda: len(graphs) > after)
    digest = hashlib.sha256(json.dumps(message_to_ordereddict(current), sort_keys=True).encode()).hexdigest()
    assert current == graphs[-1]
    health = [h for h in received['/diagnostics/module_health'] if h.module_id == 'map_server'][-1]
    record(case, sha256=digest, topic_equals_service=True,
           counts=[len(current.nodes), len(current.edges), len(current.areas)],
           health=health.health, active=[i.code for i in health.issues if i.active],
           mb_loads=(log/'move_base.log').read_text(errors='replace').count('[move_base]: move_base:got route map'))
    request(case+'_10')


def map_gp():
    swap('initial', fixture())
    for i in range(5):
        tsp('all')
    swap('broken', '{')
    swap('repaired', fixture(area=True))
    for i in range(5):
        tsp('filtered')
    for case, data in [('deleted', None), ('recreated', fixture()), ('empty', ''),
                       ('missing_features', '{}'), ('missing_endpoint', fixture(missing=True)),
                       ('reverse', fixture(direct=104)), ('parallel', fixture(parallel=True)),
                       ('bezier', fixture(arc=True)), ('ordinary', fixture(multiple=True))]:
        swap(case, data)
        if case == 'reverse':
            request('reverse_facing_back', start=pose(0, yaw=math.pi))
    for i in range(6):
        request('multi_park', 12)
        spin(.5)
    request('same_node', goal=pose(0))
    request('off_start', start=pose(-.001))
    request('off_goal', goal=pose(20.001))
    for delta in [-.000001, 0., .000001]:
        request(f'snap_{.1+delta:.6f}', start=pose(.1+delta))
        request(f'yaw_{1+delta:.6f}', start=pose(0, yaw=1+delta))
    for delta in [-.000001, 0., .000001]:
        angle = 1.57+delta
        end = pose(10+10*math.cos(angle), 10*math.sin(angle))
        swap(f'turn_{angle:.6f}', fixture(turn=angle))
        request(f'turn_{angle:.6f}_end', goal=end)
        request(f'turn_{angle:.6f}_via', 40, goal=end, points=[pose(0), pose(10), end])
        request(f'turn_{angle:.6f}_first', 40, goal=end, points=[pose(0), end])


def tsp(case):
    req = GetTspPath.Request(points=[pose(0), pose(10), pose(20)], id=list('ABC'))
    answer = wait(tsps.call_async(req))
    record('tsp_'+case, ids=list(answer.id), coordinates=[p.position.x for p in answer.tsppath])


def boot(data=None, city=False, **options):
    global n, start, clock, maps, gp, points_pub, tsps, tf
    rclpy.init()
    n = rclpy.create_node('p1_map_mb_probe')
    start = time.monotonic_ns()
    clock = n.create_publisher(Clock, '/clock', 10)
    n.create_timer(.02, tick)
    tf = StaticTransformBroadcaster(n)
    points_pub = n.create_publisher(PointCloud2, '/segmented_cloud_pure', 1)
    listen('/diagnostics/global_planner', GlobalPlannerFault)
    listen('/diagnostics/module_health', ModuleHealth)
    if city:
        n.create_subscription(GeometryGraph, '/json_route_map',
            lambda msg: received['/json_route_map'].append(len(msg)), 1, raw=True)
    else:
        listen('/json_route_map', GeometryGraph)
    maps = n.create_client(GetRouteMap, '/callroutemap')
    gp = n.create_client(GetRoutePath, '/callroutepath')
    tsps = n.create_client(GetTspPath, '/calltsppath')
    graph.write_text(fixture() if data is None else data)
    vehicle = yaml.safe_load((root / 'S/vehicle/t100.yaml').read_text())
    dims, env = vehicle['dimensions'], vehicle['envelope_m']
    run('route_map_server', 'route_map_server', map_file=graph, map_name='business')
    run('route_planner', 'route_planner_node', 'route_planner_params',
        [('/planning/compute_route','/callroutepath'),('/planning/optimize_waypoints','/calltsppath'),
         ('/map/get_route_map','/callroutemap'),('/perception/obstacle_cloud','/segmented_cloud_pure')],
        **{'route_planner.glog_dir':log/'gp'})
    run('move_base', 'move_base', 'move_base_params', **options,
        **{'vehicle.wheel_base':dims['wheelbase_m'], 'vehicle.chassis_length':dims['length_m'],
        'vehicle.chassis_width':dims['width_m'], 'vehicle.rear_overhang':env['rear'],
        'vehicle.front_overhang':env['front']-dims['wheelbase_m']})
    assert spin(35 if city else 8, lambda: maps.service_is_ready() and gp.service_is_ready() and received['/json_route_map'])
    spin(.5)


def set_tf(x=0., y=0., delay=.3):
    trans = TransformStamped(child_frame_id='base_link')
    trans.header.frame_id = 'map'
    trans.transform.rotation.w = 1.
    trans.transform.translation.x = float(x)
    trans.transform.translation.y = float(y)
    tf.sendTransform(trans)
    spin(delay)


def replan():
    request('no_history', 11)
    request('new')
    cloud(5, 0)
    request('missing_tf', 11)
    set_tf()
    for x, age in [(5,60),(5,0),(15,0),(500,0)]:
        cloud(x,age)
        request(f'cloud_x{x}_age{age}', 11)
    request('next', start=pose(10))


def finish():
    for proc in reversed(procs):
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
    for proc in procs:
        try:
            proc.wait(3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    rclpy.shutdown()


if __name__ == '__main__':
    try:
        boot()
        replan()
        map_gp()
    finally:
        finish()
    (Path(__file__).parent / 'map-gp.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2)+'\n')
