"""Exercise the actual ROS map and route services across junction 30 in an isolated domain."""
import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

import rclpy
from sta_nav_srvs.srv import GetRoutePath
from route_map_srvs.srv import GetRouteMap


START = (27826.762770372858, 26818.676932370152, -2.9454351321984644)
ROUTES = {
    'turn': ((27800.17668560795, 26785.193407921714, -1.36474798465), '7440'),
    'straight': ((27770.457691644282, 26807.28470220757, -2.9406285709), '7439'),
    'unreachable': ((29688.476917427342, 25153.06178885265, -3.086812398224672), None),
}


def stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def verify(prefix, graph, logs):
    result = {}
    with ExitStack() as stack:
        for package, exe, args in [
            ('route_map_server', 'route_map_server', ['-p', 'map_file:=' + str(graph), '-p', 'continuously_pub_map:=false']),
            ('route_planner', 'route_planner_node', [
                '--params-file', str(prefix/'share/route_planner/config/route_planner_params.yaml'),
                '-p', 'route_planner.glog_dir:=' + str(logs), '-r', '/map/get_route_map:=/callroutemap',
                '-r', '/planning/compute_route:=/callroutepath']),
        ]:
            log = stack.enter_context((logs/(package + '.log')).open('w'))
            proc = subprocess.Popen([prefix/'lib'/package/exe, '--ros-args', *args],
                                    env=dict(os.environ, ROS_LOG_DIR=str(logs)), stdout=log, stderr=subprocess.STDOUT)
            stack.callback(stop, proc)
        rclpy.init()
        stack.callback(rclpy.shutdown)
        node = rclpy.create_node('junction_30_route_check')
        stack.callback(node.destroy_node)
        client = node.create_client(GetRoutePath, '/callroutepath')
        if not client.wait_for_service(timeout_sec=30):
            raise RuntimeError(f'规划服务未就绪，日志位于 {logs}')
        map_client = node.create_client(GetRouteMap, '/callroutemap')
        if not map_client.wait_for_service(timeout_sec=90):
            raise RuntimeError(f'地图服务未就绪，日志位于 {logs}')
        for name, (goal, connector) in ROUTES.items():
            request = GetRoutePath.Request()
            request.plantype = 10
            for pose, (x,y,yaw) in ((request.start, START), (request.goal, goal)):
                pose.position.x, pose.position.y = x,y
                pose.orientation.z, pose.orientation.w = math.sin(yaw/2), math.cos(yaw/2)
            future = client.call_async(request)
            rclpy.spin_until_future_complete(node, future, timeout_sec=90)
            if not future.done():
                raise RuntimeError(f'{name} 规划超时，日志位于 {logs}')
            ids = [curve.id for curve in future.result().routepath.curves]
            if connector is None:
                if ids:
                    raise AssertionError(f'{name} 到隔离车道 6149 返回了路径: {ids}, {logs}')
                planner_log = (logs/'route_planner.log').read_text()
                if not any(code in planner_log for code in ('GP5002', 'GP5003', 'GP6002')):
                    raise AssertionError(f'{name} 没有明确的路网不连通诊断，日志位于 {logs}')
            elif not any(i.startswith(f'30/{connector}/') for i in ids):
                raise AssertionError(f'{name} 未经过预期的路口连接 {connector}: {ids}, {logs}')
            result[name] = ids
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('install', type=Path, help='V1 规划和地图服务的 ROS 合并安装目录')
    parser.add_argument('effective_map', type=Path)
    args = parser.parse_args()
    if not os.environ.get('ROS_DOMAIN_ID') or os.environ.get('ROS_LOCALHOST_ONLY') != '1':
        parser.error('请在独立的 ROS_DOMAIN_ID 下设置 ROS_LOCALHOST_ONLY=1')
    log_dir = Path(tempfile.mkdtemp(prefix='city-route-check-'))
    print(log_dir, flush=True)
    print(json.dumps(verify(args.install.resolve(), args.effective_map.resolve(), log_dir), ensure_ascii=False))
