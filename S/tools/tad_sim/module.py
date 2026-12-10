"""Native TAD Sim SDK module for the project's T100 and scripted scenario."""

import argparse
import json
import math
import os
import time
from pathlib import Path

import yaml
from location_pb2 import Location
from traffic_pb2 import Traffic
from trajectory_pb2 import Trajectory
from txsim_module import SimModule, SimModuleService

from city_map import CityMap
from native_scene import VehicleCenters, grid_yaw, native_pose, traffic_objects, timed_inputs

from release_store import verify
from worker import PlanningWorker


class T100Module(SimModule):
    def __init__(self, root, state):
        self.root, self.state = Path(root), Path(state)
        self.worker = self.archive = None
        self.task_start = self.last_tick = self.outcome = None

    def on_init(self, helper):
        helper.subscribe('TRAFFIC')
        for topic in ('LOCATION', 'TRAJECTORY'):
            helper.publish(topic)

    def on_reset(self, helper):
        self.close()
        scenario = Path(helper.scenario_file_path())
        request = json.loads(scenario.with_suffix('.t100.json').read_text())
        manifest = request
        snapshot = manifest['snapshot']
        self.centers = VehicleCenters(scenario, snapshot['scene_objects'])
        release_id = json.loads((self.root/'release.json').read_bytes())['id']
        if snapshot.setdefault('simulation_release', release_id) != release_id:
            raise ValueError('发车快照和当前仿真迭代不一致')
        self.ring = CityMap.open(Path(helper.map_file_path()), self.state/'maps')
        if self.ring.bundle.identity != snapshot['bundle_id']:
            raise ValueError('场景加载的 TAD 地图与已配对路网不一致')
        location = Location.FromString(helper.ego_start_location())
        start_geo = location.position.x, location.position.y
        self.start = (*self.ring.xy(*start_geo), grid_yaw(self.ring,*start_geo,location.rpy.z))
        destination = helper.ego_destination()
        self.goal = self.ring.road_pose(*self.ring.xy(*destination[:2]))
        self.native_reset = dict(map_file=helper.map_file_path(),
                                 vehicle_measurements=[dict(id=i, protobuf_hex=raw.hex())
                                                       for i, raw in helper.vehicle_measurements()],
                                 start_wgs84=[location.position.x, location.position.y],
                                 start_yaw=location.rpy.z, start_grid_yaw=self.start[2],
                                 goal_wgs84=list(destination[:2]))
        if abs(math.remainder(self.start[2] - snapshot['start_pose'][2], math.tau)) > .002:
            raise ValueError('TAD Sim 主车初始朝向与起点通行方向不一致')
        for actual, key in ((self.start, 'start_pose'), (self.goal, 'goal_pose')):
            if math.dist(actual[:2], snapshot[key][:2]) > 0.03:
                raise ValueError(f'TAD Sim 回读的 {key} 与发车快照不同')
        sdk_path = helper.ego_path()
        self.native_reset['waypoints_wgs84'] = sdk_path
        if snapshot['waypoints']:
            waypoints = [self.ring.xy(*pt[:2]) for pt in sdk_path][1:-1]
            if len(waypoints) != len(snapshot['waypoints']) or any(
                    math.dist(actual, saved[:2]) > .03 for actual, saved in zip(waypoints, snapshot['waypoints'])):
                raise ValueError('TAD Sim 回读的途经点与发车快照不一致')
        self.previous_actors = {}
        self.step_ms = manifest['step_ms']
        self.timed_inputs = timed_inputs(snapshot, self.step_ms)
        self.ticks = 0
        self.first_tick = None
        self.task_start = self.last_tick = self.outcome = None
        self.name = os.environ['T100_MODULE_NAME']
        if verify(self.state/'modules',self.name) != manifest['version']:
            raise ValueError('协调器选中的规划模块与发车版本不一致')
        env = dict(os.environ, LD_LIBRARY_PATH=os.environ['T100_ROS_LIBRARY_PATH'])
        from history import RunArchive
        self.archive = RunArchive(self.state / 'runs', manifest)
        try:
            spec = self.root/'vehicle/t100.yaml'
            self.worker = PlanningWorker(env, dict(
                project_root=str(self.root), map_file=str(self.ring.bundle.effective_path),
                run_dir=str(self.archive.path), start_pose=self.start, goal_pose=self.goal,
                vehicle_spec=yaml.safe_load(spec.read_text()), scene_epoch=time.time_ns() // 1000,
                session_dir=str(self.state/'sessions'/manifest['request_id']), start_speed=snapshot['start_speed'],
                waypoints=snapshot['waypoints']))
        except BaseException:
            self.close()
            raise

    def _publish(self, helper, t, frame, actors):
        location = Location(t=t / 1000)
        location.position.x,location.position.y,yaw = native_pose(self.ring,frame['x'],frame['y'],frame['yaw'])
        location.rpy.z = frame['location_enu_yaw'] = yaw
        location.velocity.x = frame['speed'] * math.cos(yaw)
        location.velocity.y = frame['speed'] * math.sin(yaw)
        location.angular.z = frame['yaw_rate']
        location.acceleration.x = frame['acceleration'] * math.cos(yaw)
        location.acceleration.y = frame['acceleration'] * math.sin(yaw)
        trajectory = Trajectory()
        for point in frame['trajectory']:
            sample = trajectory.point.add()
            sample.x, sample.y = self.ring.wgs84(*point[:2])
        for topic, msg in (('LOCATION', location), ('TRAJECTORY', trajectory)):
            helper.publish_message(topic, msg.SerializeToString())

    def on_step(self, helper):
        t = round(helper.timestamp())
        if self.last_tick is not None and t - self.last_tick != self.step_ms:
            raise RuntimeError(f'SDK 步长不匹配 {self.last_tick} -> {t} ms')
        self.last_tick = t
        if self.first_tick is None:
            self.first_tick = t
        self.ticks += 1
        traffic = Traffic.FromString(helper.get_subscribed_message('TRAFFIC'))
        actors = traffic_objects(traffic,self.ring,self.centers)
        frame = self.worker.request(dict(sim_ms=t, traffic=actors))
        self._publish(helper, t, frame, actors)
        self.task_start = frame['task_start_ms']
        frame['sim_ms'] = t - self.first_tick
        frame['sdk_ms'] = t
        source_ms = frame['control']['source_ms']
        if source_ms is not None:
            frame['control']['sdk_source_ms'] = source_ms
            frame['control']['source_ms'] = source_ms - self.first_tick
        if frame['plan_ms'] is not None:
            frame['plan_ms'] -= self.first_tick
        frame['objects'] = actors
        current = {obj['id']: obj for obj in actors}
        changes = []
        for key, obj in current.items():
            previous = self.previous_actors.get(key)
            moving = abs(obj['speed']) > .01
            if previous is None:
                changes.append(dict(id=key, state='appeared', moving=moving))
            elif moving != (abs(previous['speed']) > .01):
                changes.append(dict(id=key, state='moving' if moving else 'stopped'))
        changes.extend(dict(id=key, state='disappeared') for key in self.previous_actors.keys() - current.keys())
        frame['traffic_changes'] = changes
        self.previous_actors = current
        for actor_id, event in self.timed_inputs.get(t, []):
            self.archive.event(frame['sim_ms'], actor_id, 'native_time_condition', event)
        self.archive.append(frame)
        if frame['arrived'] or frame['failed']:
            self.outcome = dict(arrived=frame['arrived'], collision=frame['collision'],
                                status='arrived' if frame['arrived'] else 'failed',
                                reason=frame['failed'])
            helper.stop_scenario(frame['failed'] or 'T100 已在终点停稳')

    def close(self):
        try:
            if self.archive:
                (self.archive.path / 'sdk-execution.json').write_text(json.dumps(dict(
                    sdk='v1.0.0', first_sdk_ms=self.first_tick, last_sdk_ms=self.last_tick,
                    steps=self.ticks, task_start_ms=self.task_start, start=self.start, goal=self.goal,
                    native_reset=self.native_reset)))
                if self.outcome:
                    self.archive.finish(self.outcome)
                else:
                    self.archive.interrupt('场景在任务完成前停止')
        finally:
            self.archive = None
            if self.worker:
                self.worker.close()
                self.worker = None

    def on_stop(self, helper):
        if self.archive:
            helper.set_feedback('T100运行', self.archive.run_id)
        self.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--ip_addr_port', default='')
    args = parser.parse_args()
    module = T100Module(os.environ['PLANNING_SIM_ROOT'], os.environ['T100_STATE'])
    try:
        SimModuleService().serve('Ego_001-'+os.environ['T100_MODULE_NAME'], module, args.ip_addr_port)
    finally:
        module.close()
