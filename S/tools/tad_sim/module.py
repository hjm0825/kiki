"""Native TAD Sim SDK module for the project's T100 and scripted scenario."""

import argparse
import base64
import json
import math
import os
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import yaml
from location_pb2 import Location
from traffic_pb2 import Traffic
from trajectory_pb2 import Trajectory
from txsim_module import SimModule, SimModuleService

from city_map import CityMap
from ego_geometry import expected, require_equal, sdk_geometry, validate_scene
from native_scene import VehicleCenters, grid_yaw, native_pose, traffic_objects, timed_inputs

from module_binding import sdk_receipt
from module_parameters import tuning_allowed
from worker import PlanningWorker


class T100Module(SimModule):
    def __init__(self, root, state):
        self.root, self.state = Path(root), Path(state)
        self.worker = self.archive = None
        self.task_start = self.last_tick = self.outcome = None

    def on_init(self, helper):
        helper.subscribe('TRAFFIC')
        helper.subscribe('ENVIRONMENTAL')
        for topic in ('LOCATION', 'TRAJECTORY'):
            helper.publish(topic)

    def on_reset(self, helper):
        self.close()
        scenario = Path(helper.scenario_file_path())
        request = json.loads(scenario.with_suffix('.t100.json').read_text())
        manifest = request
        snapshot = manifest['snapshot']
        self.weather_source = manifest.get('weather_source')
        if self.weather_source:
            from adapter.weather import Weather
            self.weather_check = Weather(manifest['binding']['weather'])
        self.centers = VehicleCenters(scenario, snapshot['scene_objects'])
        release_id = json.loads((self.root/'release.json').read_bytes())['id']
        if snapshot.setdefault('simulation_release', release_id) != release_id:
            raise ValueError('发车快照和当前仿真迭代不一致')
        if snapshot.get('map_kind') == 'business':
            from site_map import SiteMap
            self.ring = SiteMap.load(self.state, snapshot['bundle_id'], helper.map_file_path())
            if any(snapshot.get(k) != v for k,v in self.ring.snapshot_fields.items()):
                raise ValueError('业务地图来源、坐标变换或转换记录与发车快照不符')
        else:
            self.ring = CityMap.open(Path(helper.map_file_path()), self.state/'maps')
        if self.ring.bundle.identity != snapshot['bundle_id']:
            raise ValueError('场景加载的 TAD 地图与已配对路网不一致')
        if snapshot.get('first_case') or 'q18' in manifest:
            from first_cases import sdk_site
            self.ring=sdk_site(self.ring,manifest)
        self.formal=manifest.get('formal')
        self.old_plan=None
        later=None
        if 'formal' in manifest or manifest.get('mode')=='formal':
            import formal,formal_scene
            formal_identity,row=formal.verify_run(self.state,manifest)
            formal.require(self.formal==formal_identity,'SDK 正式条件')
            from representative_cases import active_row
            later=active_row(manifest)
            self.ring=formal_scene.geometry(self.ring,row)
        self.pilot = manifest.get('pilot')
        if 'pilot' in manifest or manifest.get('mode')=='pilot':
            from pilot import verify_run, require, geometry
            expected_pilot,row=verify_run(self.state,manifest)
            require(self.pilot==expected_pilot,'SDK 试跑身份')
            self.ring=geometry(self.ring,row)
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
        vehicle = yaml.safe_load((self.root/'vehicle/t100.yaml').read_text())
        if snapshot.get('ego_geometry'):
            target = expected(vehicle)
            require_equal(snapshot['ego_geometry'], target, '场景快照')
            validate_scene(ET.parse(scenario), target)
        self.native_reset['measured_geometry'] = sdk_geometry(
            self.native_reset['vehicle_measurements'], vehicle)
        from start_area import verify_reset,assess,initial_barriers
        verify_reset(self.start,self.goal,snapshot)
        if 'native_scene_digest' in snapshot:
            from native_scene import loaded_inputs
            if loaded_inputs(scenario)!=manifest.get('loaded_inputs'):
                raise ValueError('SDK 加载副本与准备时的原生依赖不符')
        self.initial_contour=assess(self.ring,self.start,vehicle['envelope_m'],initial_barriers(snapshot))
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
        from adapter.q18_timing import TaskClock
        self.task_clock = TaskClock(manifest) if 'q18' in manifest else None
        sdk_receipt(self.state, manifest, self.name, 'planning')
        env = dict(os.environ, LD_LIBRARY_PATH=os.environ['T100_ROS_LIBRARY_PATH'])
        from live_session import LiveSession
        self.archive = LiveSession(self.state, manifest)
        try:
            from adapter.editable_world import Receiver
            from world_actions import Inbox,ScriptFeedback,TrafficSource
            epoch=time.time_ns()//1000
            session=self.state/'sessions'/manifest['request_id']
            self.inbox=Inbox(session,epoch)
            from rerun import dispatch
            self.replay_inputs=dispatch(manifest,epoch)
            self.replaying=bool(manifest.get('rerun'))
            self.scripts=ScriptFeedback()
            self.world=None
            world=None
            if 'barriers' in snapshot:
                if snapshot['barriers']!=manifest['binding'].get('barriers',[]):
                    raise ValueError('场景路障事件与固定修订不同')
                business=snapshot.get('business',{})
                program=dict(events=business.get('draft',{}).get('events',{}),elements=business.get('elements',{}))
                receiver=Receiver
                if later:
                    from representative_cases import world_program
                    program=world_program(snapshot,self.formal,later)
                    if later['category']=='S04':
                        from representative_s04_world import Receiver as receiver
                    elif 'formal_walls' in program:
                        from representative_walls import Receiver as receiver
                elif self.formal and self.formal.get('obstacle_trigger'):
                    program['formal_obstacle']=self.formal['obstacle_trigger']
                self.world=receiver(manifest['request_id'],epoch,program,vehicle['envelope_m'])
                if later and later['clause']=='Q27.9':
                    from representative_old_plan import Navigation
                    self.old_plan=Navigation(self.formal['condition_sha256'],manifest['request_id'],epoch)
                self.observations={}
                self.event_latest={}
                self.traffic_source=TrafficSource(snapshot['scene_objects'])
                self.planned={}
                for event in snapshot['barriers']:
                    self.planned.setdefault(event['at_ms'],[]).append(event)
                world=dict(events=snapshot['barriers'],declared=[o['id'] for o in snapshot['scene_objects']],
                           end_ms=self.traffic_source.end,program=program)
            self.worker = PlanningWorker(env, dict(
                project_root=str(self.root), map_file=str(self.ring.bundle.effective_path),
                run_dir=str(self.archive.path), start_pose=self.start, goal_pose=self.goal,
                vehicle_spec=vehicle, scene_epoch=epoch,world=world,pilot=bool(self.pilot),
                formal_logs=bool(self.formal),
                formal_cid=self.formal['condition_sha256'] if later else None,
                tuning_enabled=tuning_allowed(manifest) or self.replaying,
                recording=self.archive.archive is not None,
                session_dir=str(self.state/'sessions'/manifest['request_id']), start_speed=snapshot['start_speed'],
                waypoints=snapshot['waypoints'], binding=manifest.get('binding'),
                business_id=snapshot['bundle_id'] if snapshot.get('map_kind') == 'business' else None))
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
            payload = msg.SerializeToString()
            helper.publish_message(topic, payload)
            if 'native_messages' in frame:
                frame['native_messages'][topic] = base64.b64encode(payload).decode()

    def on_step(self, helper):
        t = round(helper.timestamp())
        if self.last_tick is not None and t - self.last_tick != self.step_ms:
            raise RuntimeError(f'SDK 步长不匹配 {self.last_tick} -> {t} ms')
        self.last_tick = t
        if self.first_tick is None:
            self.first_tick = t
        self.ticks += 1
        raw=helper.get_subscribed_message('TRAFFIC')
        traffic = Traffic.FromString(raw)
        actors = traffic_objects(traffic,self.ring,self.centers)
        if self.world:
            native=[*traffic.cars,*traffic.staticObstacles,*traffic.dynamicObstacles]
            actors=[dict(a,source='Traffic',source_ms=item.t) for a,item in zip(actors,native,strict=True)]
            self.traffic_source.check(t,actors)
        if t-self.first_tick<=self.step_ms:
            from start_area import check_actors
            check_actors(self.initial_contour,[a for a in actors if a.get('source_ms',0)==0])
        requests=self.inbox.poll() if self.world else []
        if self.replaying:
            if requests:
                raise ValueError('重跑中禁止混入临时干预')
            requests=self.replay_inputs.pop(t-self.first_tick,[])
        if self.formal and (actors or requests):
            raise ValueError('静态正式条件收到未声明交通或干预')
        if self.task_clock and (actors or requests):
            raise ValueError('首测收到未声明的原生交通或临时干预')
        withdrawn={r['undo'] for r in requests if 'undo' in r}
        if withdrawn-{r['event'] for r in requests if 'undo' not in r}:
            raise ValueError('待撤销操作已经执行或不存在')
        edits=[r for r in requests if 'undo' not in r and r['event'] not in withdrawn]
        manual=[r for r in edits if not r.keys() & {'navigation','event_edit','tune'}]
        tuning=[r for r in edits if 'tune' in r]
        patch={k:v for r in edits for k,v in r.get('event_edit',{}).items()}
        navigation=[r for r in edits if 'navigation' in r]
        native_weather = None
        environmental = None
        if self.weather_source:
            from adapter.weather import EPOCH, read_native
            environmental = helper.get_subscribed_message('ENVIRONMENTAL') or b''
            native_weather = read_native(t,environmental,
                                         EPOCH if self.weather_source=='generated' else None)
        frame = self.worker.request(dict(sim_ms=t, traffic=actors,manual=manual,navigation=navigation,patch=patch,
                                         tuning=tuning,native_weather=native_weather))
        if self.world:
            frame['manual_requests']=requests
            if [r['event'] for r in frame['tuning']['events'] if r['processed_ms']==t] != [r['event'] for r in tuning]:
                raise ValueError('调参回执与当前下发不一致')
            if self.old_plan is not None:
                self.old_plan.check(t,frame)
            elif [r['request'] for r in frame['navigation']['commands']]!=navigation:
                raise ValueError('导航回执与下发请求不一致')
            packet=frame.get('world')
            updates=[r for r in packet['results'] if r['command']['op']=='perception' and not r['error']]
            if updates:
                transition,=frame['observation']['transitions']
                update,=updates
                if (transition['event']!=update['event'] or transition['effective_ms']!=t or
                        transition['action']!=update['command']['action']):
                    raise ValueError('感知干预和传感器侧状态不一致')
            sent=[(origin,e['event'],e['at_ms'],e['command'])
                  for origin,events in [('scene',self.planned.get(t,())),('manual',manual)] for e in events if 'trigger' not in e]
            from types import SimpleNamespace
            state=SimpleNamespace(x=frame['x'],y=frame['y'],yaw=frame['yaw'],speed=frame['speed'])
            barriers=self.world.accept(t,packet,actors,sent,state,manual,patch,dispatch_ms=self.task_start)
            if self.weather_source:
                from adapter.weather import verify_step
                verify_step(self.weather_check,t,native_weather,packet['results'],frame['weather'])
            # Only after independent SDK readback. This is world state, not perception.
            for record in packet['events']:
                for key,action in record['actions'].items():
                    if action['effective_ms'] is not None:
                        uid=(record['event'],record['occurrence'],key)
                        source={'perception':'S_sensor_config','weather':'S_weather_config'}.get(
                            action['command']['op'],'sdk_world')
                        action.update(observed_ms=self.observations.setdefault(uid,t),observation_source=source)
                name=record['event']
                if record['occurrence']>=self.event_latest.get(name,{}).get('occurrence',0):
                    self.event_latest[name]=record
            if self.event_latest:
                packet['latest_events']=dict(self.event_latest)
            packet.update(traffic_received=bool(raw),traffic_time=traffic.time if raw else None,observed_ms=t)
            frame['script_feedback']=self.scripts.update(t,self.timed_inputs.get(t,()),actors)
            actors.extend(barriers)
        if self.archive.archive:
            frame['native_messages'] = dict(TRAFFIC=base64.b64encode(raw or b'').decode())
            if environmental is not None:
                frame['native_messages']['ENVIRONMENTAL'] = base64.b64encode(environmental).decode()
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
        if self.world:
            from adapter.editable_world import object_id
            for request in requests:
                self.archive.event(frame['sim_ms'],0,'manual_request',request)
            for result in frame['navigation']['commands']:
                self.archive.event(frame['sim_ms'],0,'navigation',result)
            for result in frame['tuning']['events']:
                self.archive.event(frame['sim_ms'],0,'tuning',result)
            for kind in ('sends','replies'):
                for result in frame['world']['permits'][kind]:
                    self.archive.event(frame['sim_ms'],0,'traffic_'+kind,result)
            for result in frame['world']['results']:
                cmd=result['command']
                if cmd['op'] in ('perception','weather'):
                    self.archive.event(frame['sim_ms'],0,cmd['op'],result)
                    continue
                self.archive.event(frame['sim_ms'],object_id(cmd),'script_actor' if 'kind' in cmd else 'barrier',result)
            for result in frame['script_feedback']:
                self.archive.event(frame['sim_ms'],result['actor'],result['kind'],result)
        if self.archive.archive and self.archive.archive.manifest.get('campaign'):
            now,cpu=time.monotonic(),time.process_time()
            previous=getattr(self,'resource_sample',None)
            self.resource_sample=(now,cpu)
            frame['resources']={}
            if previous and now>previous[0] and frame['sim_ms']>0:
                frame['resources']['cpu_pct']=100*(cpu-previous[1])/(now-previous[0])
            try:
                pages=int(Path('/proc/self/statm').read_text().split()[1])
                frame['resources']['rss_mib']=pages*os.sysconf('SC_PAGE_SIZE')/2**20
            except (OSError,ValueError,IndexError):
                pass
        timeout = self.task_clock.step(frame) if self.task_clock else None
        if self.formal and 's04' in self.formal:
            from representative_s04 import observation_end
            timeout=observation_end(self.formal,frame)
        elif (self.formal and not frame['failed'] and not frame['arrived'] and self.task_start is not None
                and t-self.task_start>=self.formal['observation_ms']):
            timeout=dict(arrived=False,collision=frame['collision'],status='timeout',reason='正式观察时限')
        if self.pilot and not frame['failed'] and not frame['arrived']:
            follow=self.pilot['condition_id'].startswith('S04-')
            elapsed=frame['sim_ms'] if follow else t-self.task_start if self.task_start is not None else 0
            if elapsed>=self.pilot['observation_ms']:
                timeout=dict(arrived=False,collision=frame['collision'],
                             status='observed' if follow else 'timeout',
                             reason='跟车观察期结束' if follow else '试跑观察时限')
        if self.task_clock:
            for notice in frame['q18']['notices']:
                self.archive.event(frame['sim_ms'],0,'task_timeout',notice)
        self.archive.append(frame)
        if timeout:
            self.outcome = timeout
            helper.stop_scenario(timeout['reason'])
        elif frame['failed'] or (frame['arrived'] and
                (not self.task_clock or frame['q18']['goal_stable_ms'] is not None)):
            self.outcome = dict(arrived=frame['arrived'], collision=frame['collision'],
                                status='arrived' if frame['arrived'] else 'failed',
                                reason=frame['failed'])
            if self.task_clock:
                self.outcome['algorithm_failure'] = frame.get('algorithm_failure')
            helper.stop_scenario(frame['failed'] or 'T100 已在终点停稳')

    def close(self):
        try:
            if self.archive:
                if self.last_tick is not None and self.world:
                    for remaining in self.replay_inputs.values():
                        for request in remaining:
                            self.archive.event(self.last_tick-self.first_tick,0,'manual_unprocessed',request)
                    for request in self.inbox.poll():
                        self.archive.event(self.last_tick-self.first_tick,0,'manual_unprocessed',request)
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
        try:
            if self.archive:
                helper.set_feedback('T100运行', self.archive.run_id)
                if (self.task_clock and not self.outcome and self.archive.packet
                        and self.ticks==self.archive.count
                        and self.last_tick==self.archive.packet['frame']['sdk_ms']):
                    try:
                        receipt=json.loads((self.archive.session/'q18-stop.json').read_bytes())
                    except (OSError,ValueError):
                        receipt=None
                    outcome=self.task_clock.stopped(receipt,self.archive.run_id,self.archive.packet['frame'])
                    if outcome:
                        self.archive.event(self.last_tick-self.first_tick,0,'manual_stop',receipt)
                        self.outcome=outcome
        finally:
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
