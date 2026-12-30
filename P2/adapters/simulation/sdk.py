"""Isolated Tencent v1 SDK modules for one T100 + P2 MVP + frozen C1 core."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import time
from xml.etree import ElementTree as ET

from location_pb2 import Location
from traffic_pb2 import Traffic
from txsim_module import SimModule, SimModuleService

from adapter.weather import Weather, factory, read_native
from ego_geometry import sdk_geometry, validate_scene, expected
from history import _save
from live_session import LiveSession
from module import T100Module
from native_scene import grid_yaw, loaded_inputs
from release_store import digest_file
from site_map import SiteMap
from start_area import verify_reset
from first_cases import left_geometry
from P2.adapters.ros2.channel import ControllerClient, ControllerServer
from P2.adapters.control.corridor import Corridor, in_domain
from .deadline import StepDeadline, clock_identity
from .plant import World
from .runtime import Planner, brake, check_reply, event_records, expected_fault
from .scenarios import (PLANNER, CONTROLLER, STEP, SPEC, digest, context, scenario,
                        vehicle, xyz)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class Member(SimModule):
    def __init__(self,state):
        self.state=state
        self.role=os.environ['P2_ROLE']
        self.step_timer=None
        self.endpoint=None

    def reset(self,helper):
        self.close()
        path=Path(helper.scenario_file_path())
        data=self.data=json.loads(path.with_suffix('.t100.json').read_bytes())
        self.token=data['request_id']
        self.session=self.state/'sessions'/self.token
        require(path.resolve().is_relative_to(self.session.resolve()), '场景来自其他运行')
        require(data['loaded_inputs']==loaded_inputs(path),'运行副本变化')
        self.context=data['p2_context']
        self.case=data['condition']
        site=self.ring=SiteMap.load(self.state,data['snapshot']['bundle_id'],helper.map_file_path())
        require(scenario(site,self.case['case_id'])==self.case,'场景输入已变化')
        require(self.context==context(self.token,self.case,data['version']['build_sha256']),'运行身份失配')
        validate_scene(ET.parse(path),expected(SPEC))
        self.goal=next(n['pose'] for n in self.case['graph']['nodes'] if n['id']=='B')
        # One preflight envelope for the entire closed S input family. Do
        # not expose actor scripts, case identifiers or future actions to C1.
        require(in_domain(self.case['objects']), '脚本超过本阶段独立停车保护适用范围')
        self.corridor=Corridor.bind(self.case['graph'],self.case['sensor'],vehicle())
        self.first=None
        self.last=None
        self.ticks=0

    def record(self,role,identity):
        require(identity==self.data['binding'][role]['identity'],'SDK 注册身份失配')
        self.measurements=dict(token=self.token,role=role,pid=os.getpid(),
                               clock=clock_identity(),steps=[])
        self.step_timer=StepDeadline()
        _save(self.session/(role+'-reset.json'),
              dict(token=self.token,role=role,scheme_id=self.data['scheme_id'],pid=os.getpid(),
                   registration=self.role,identity=identity,manifest_digest=digest(self.data)),durable=True)

    def timestamp(self, helper):
        t=round(helper.timestamp())
        if self.last is not None:
            require(t==self.last+STEP,'SDK 丢步')
        else:
            self.first=t
        self.last=t
        self.ticks+=1
        return t

    def on_step(self,helper):
        # Both SDK callbacks get their own kernel timer. A callback which
        # raises is retained as incomplete even when the timer was disarmed.
        timer=self.step_timer
        records=self.measurements['steps']
        if len(records)>=3601:
            raise ValueError('超过 180 秒单次录制上界')
        completed=False
        timer.arm()
        try:
            self._step(helper)
            completed=True
        finally:
            result=timer.finish()
            records.append(dict(seq=len(records)+1,sdk_ms=self.last,
                                completed=completed,timer=result))

    def close(self):
        try:
            if self.endpoint:
                self.endpoint.close()
                self.endpoint=None
        finally:
            timer,self.step_timer=self.step_timer,None
            if timer is not None:
                timer.close()
                role=self.measurements['role']
                _save(self.session/(role+'-deadlines.json'),self.measurements,durable=True)

    def on_stop(self,helper):
        self.close()


class ControlSDK(Member):
    def on_init(self,helper):
        require(self.role==CONTROLLER,'控制注册错误')

    def on_reset(self,helper):
        self.reset(helper)
        self.endpoint=ControllerServer(self.context,vehicle(),self.goal,corridor=self.corridor)
        self.endpoint.start()
        self.record('control',self.endpoint.identity)

    def _step(self,helper):
        self.timestamp(helper)

    def close(self):
        if self.endpoint:
            _save(self.session/'control-stop.json',dict(pid=os.getpid(),steps=self.ticks,
                  ros_requests=self.endpoint.last_request,service_error=self.endpoint.error,
                  first_sdk_ms=self.first,last_sdk_ms=self.last),durable=True)
        super().close()


class PlanningSDK(Member):
    archive=planner=outcome=None

    def on_init(self,helper):
        require(self.role==PLANNER,'规划注册错误')
        helper.subscribe('TRAFFIC')
        helper.subscribe('ENVIRONMENTAL')
        helper.publish('LOCATION')
        helper.publish('TRAJECTORY')

    def on_reset(self,helper):
        self.reset(helper)
        location=Location.FromString(helper.ego_start_location())
        lon,lat=location.position.x,location.position.y
        start=(*self.ring.xy(lon,lat),grid_yaw(self.ring,lon,lat,location.rpy.z))
        end=helper.ego_destination()
        goal_xy=self.ring.xy(*end[:2])
        geometry=left_geometry(self.ring) if self.case['case_id']!='M02' else self.ring
        goal=geometry.road_pose(*goal_xy)
        _save(self.session/'native-pose.json',dict(start=start,goal_xy=goal_xy,
              goal_on_map=goal,goal_wgs84=list(end[:2]),start_wgs84=[lon,lat],
              start_yaw=location.rpy.z,goal_delta_m=math.dist(goal_xy,xyz(self.goal)[:2])))
        verify_reset(start,goal,self.data['snapshot'])
        require(math.dist(goal_xy,xyz(self.goal)[:2])<=.03,'终点实收超出 S 里程容差')
        measurements=[dict(id=i,protobuf_hex=raw.hex()) for i,raw in helper.vehicle_measurements()]
        self.reset_evidence=dict(measured_geometry=sdk_geometry(measurements,SPEC),
             start=list(start),goal_xy=goal_xy,goal=goal,goal_wgs84=list(end[:2]),
             start_wgs84=[lon,lat],start_yaw=location.rpy.z,vehicle_measurements=measurements,
             loaded_inputs=self.data['loaded_inputs'],map_file=helper.map_file_path())
        binary=Path(os.environ['P2_EXECUTABLE'])
        identity=self.data['binding']['planning']['identity']
        require(digest_file(binary)==identity['build_sha256'],'实际规划程序与登记摘要不一致')
        self.archive=LiveSession(self.state,self.data)
        self.outcome=None
        self.planner=Planner(binary,self.archive.path,self.context,self.case,start)
        setup=self.planner.setup
        _save(self.archive.path/'route.json',dict(request=self.planner.request,reply=setup),durable=True)
        route=setup.get('route',{})
        self.gp=dict(**setup['check'],edges=route.get('edges',[]),
                     route_rev=route.get('header',{}).get('context',{}).get('route'),
                     elapsed_us=setup['elapsed_us'])
        self.map=dict(id=self.ring.bundle.identity,edges=[e['id'] for e in self.case['graph']['edges']])
        require(self.data.get('weather_source')=='generated' and
                self.data['binding']['weather']==dict(factory(),override_file=True),'天气条件与冻结基线不一致')
        self.weather=Weather(self.data['binding']['weather'])
        self.speed_limit=min(e['speed_limit'] for e in self.case['graph']['edges'])
        self.unexpected_fault_ms=None
        self.control_failure=''
        self.brake_mode=None
        self.world=World(self.case,start)
        self.applied=brake('initial_idle')
        self.prev_accel=self.stop_since=self.applied_ms=self.receipt=self.cpu_prev=None
        self.endpoint=ControllerClient(self.context,corridor=self.corridor)
        # Resolve the control service as part of SDK reset. Never send a dummy
        # command, warm-up sample or skip a cycle in the measured drive.
        t0=time.monotonic_ns()
        ready=self.endpoint.wait_ready(10.)
        t1=time.monotonic_ns()
        _save(self.session/'service-ready.json',
              dict(token=self.token,pid=os.getpid(),path=self.endpoint.path,domain=self.endpoint.domain,
                   start_ns=t0,end_ns=t1,ready=ready,wire_version=3),durable=True)
        require(ready and self.endpoint.path.startswith('/p2/simulation/v3/'),'C1 服务尚未就绪或版本不符')
        self.record('planning',dict(identity,build_sha256=digest_file(binary)))

    def _step(self,helper):
        t=self.timestamp(helper)
        ms=t-self.first
        raw=helper.get_subscribed_message('TRAFFIC') or b''
        traffic=Traffic.FromString(raw)
        require(not (traffic.cars or traffic.staticObstacles or traffic.dynamicObstacles),
                '原生交通与锁定的空交通脚本不一致')
        frame,sample=self.world.step(ms,self.applied,[])
        frame['jerk']=None if self.prev_accel is None else (frame['acceleration']-self.prev_accel)*1000/STEP
        self.prev_accel=frame['acceleration']
        frame.update(sim_ms=ms,sdk_ms=t,task_start_ms=0,traffic_changes=[],
                     native_messages={'TRAFFIC':base64.b64encode(raw).decode()})
        weather=helper.get_subscribed_message('ENVIRONMENTAL') or b''
        frame['native_messages']['ENVIRONMENTAL']=base64.b64encode(weather).decode()
        frame['weather']=self.weather.step(t,read_native(t,weather))
        # These recorded weather conditions are not sent to the MVP planning API.
        frame['weather']['algorithm']['source']='P2_default'
        observed=self.world.observe(self.context,sample,ms)
        packet,decision=self.planner.step(ms,self.world.state,observed,self.receipt)
        p=decision['permission']
        traj=decision.get('trajectory')
        points=traj['points'] if traj else []
        frame.update(plan_valid=bool(points),plan_ms=ms if points else None,
                     plan_status='valid' if points else 'missing',plan_speed=frame['speed'] if points else None,
                     trajectory=[[pt['pose']['x'],pt['pose']['y']] for pt in points],
                     navigation=dict(task=self.token,commands=packet['events'],phase=p['phase']),
                     control=dict(source_ms=self.applied_ms,accepted=bool((self.applied.get('receipt') or {}).get('accepted')),
                                  **{k:self.applied[k] for k in ('throttle','steer','brake','reason')}))
        request=dict(now_ms=ms,ego=packet['ego'],permission=p,trajectory=traj)
        # The normal planning link can be stale or down. A separately
        # read raw sensor may prove a braking corridor. Never reinsert it
        # into the planner packet or authorize motion with this channel.
        witness=self.corridor.view(frame,observed,p) if self.corridor and not p['move'] else None
        if witness is not None:
            request['stop_view']=witness
        control=self.endpoint.step(request,timeout_s=.2)
        inhibit=check_reply(control,self.context,ms,p['grant'])
        if not p['move'] and (control['throttle']!=0 or control['brake']<=0):
            inhibit='motion_without_grant'
        if frame['collision'] or frame['road_margin']<0:
            inhibit='collision' if frame['collision'] else 'road_boundary'
        elif frame['clearance'] is not None and frame['clearance']<.1:
            inhibit='safety_clearance'
        elif frame['speed']>self.speed_limit+1e-9:
            inhibit='speed_limit'
        elif (frame['swept_road_lower_m']<0 or (frame['swept_clearance_lower_m'] is not None
                                               and frame['swept_clearance_lower_m']<.1)):
            inhibit='sweep_unproven'
        self.applied=brake(inhibit) if inhibit else control
        self.applied_ms=ms
        self.receipt=control.get('receipt')
        danger=inhibit in ('collision','road_boundary','safety_clearance','speed_limit',
                            'sweep_unproven','motion_without_grant')
        if inhibit and not danger and not self.control_failure:
            self.control_failure=inhibit
            self.planner.revoke(inhibit)
            self.archive.event(ms,0,'control_failure',dict(reason=inhibit,grant=p['grant']))
        failure=inhibit if danger else self.control_failure or self.failure(ms,p,control)
        arrived=not failure and p['phase']=='arrived' and decision.get('settled') is True
        frame.update(target_speed=control.get('target_speed') if traj else None,
                     tracker_reason=control['reason'],failed=failure,arrived=arrived)
        frame['p2']=dict(context=self.context,case_id=self.case['case_id'],gp=self.gp,map=self.map,
                         input=packet,decision=decision,control=control,fault=self.planner.fault,stop_view=witness,
                         protection=inhibit or self.planner.latch,
                         origin='S/TAD Sim SDK + T100 simulation',planner_pid=self.planner.proc.pid)
        stop=(control.get('diagnostics') or {}).get('stop')
        if stop and stop['mode']!=getattr(self,'brake_mode',None):
            self.archive.event(ms,0,'stop_mode',dict(**stop,grant=p['grant'],reason_code=p['reason']))
        self.brake_mode=stop['mode'] if stop else None
        for action,evidence in event_records(ms,packet,decision,self.planner.fault):
            self.archive.event(ms,0,action,evidence)
        for item in self.case['objects']:
            if item['at_ms']==ms:
                self.archive.event(ms,item['command']['id'],'scene',item)
        T100Module._publish(self,helper,t,frame,frame['objects'])
        wall,cpu=time.monotonic_ns(),time.process_time_ns()
        frame['resources']=dict(wall_ns=wall,cpu_ns=cpu,
            rss_mib=int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')/2**20)
        if self.cpu_prev:
            frame['resources']['cpu_pct']=100*(cpu-self.cpu_prev[1])/(wall-self.cpu_prev[0])
        self.cpu_prev=(wall,cpu)
        self.archive.append(frame)
        measured_stop=bool(not inhibit and self.receipt and self.receipt['accepted'] and self.receipt['stopped'])
        terminal=arrived or p['phase']=='cancelled'
        if p['phase']=='rejected':
            # A rejection is a decision, not by itself proof of zero motion.
            terminal |= measured_stop and ms>=1500
        if self.case['case_id']=='M05':
            if measured_stop and ms>5000 and traj and traj['behavior']=='stop':
                if self.stop_since is None:
                    self.stop_since=ms
                terminal |= ms-self.stop_since>=2000
            else:
                self.stop_since=None
        if p['phase']=='fault':
            terminal |= measured_stop
        # Observe the effect of actual braking after an unexpected failure.
        # The original verdict stays failed even after a confirmed stop. End
        # immediately on any safety violation, never infer a stop from a command.
        if failure and not danger and (self.control_failure or p['phase']=='fault') and not terminal:
            if self.unexpected_fault_ms is None:
                self.unexpected_fault_ms=ms
            if ms-self.unexpected_fault_ms<5000 and ms<self.case['timeout_ms']:
                return
        if terminal or failure:
            status='failed' if failure else 'arrived' if arrived else p['phase']
            if status=='running':
                status='observed_stop'
            self.outcome=dict(status=status,reason=failure or (traj['reason'] if status=='observed_stop' else p['reason']),
                              collision=frame['collision'],arrived=arrived,measured_stop=measured_stop)
            helper.stop_scenario(self.outcome['reason'] or status)

    def failure(self,ms,p,control):
        if ms>=self.case['timeout_ms']:
            return 'observation_timeout'
        if p['phase']=='fault' and not expected_fault(self.case,self.planner.fault,p['reason']):
            return p['reason'] or 'unexpected_fault'
        if p['phase']=='rejected' and self.case['case_id']!='M03':
            return p['reason']
        return ''

    def close(self):
        try:
            if self.archive:
                _save(self.archive.path/'sdk-execution.json',dict(sdk='v1.0.0',steps=self.ticks,
                    first_sdk_ms=self.first,last_sdk_ms=self.last,task_start_ms=0,
                    native_reset=self.reset_evidence),durable=True)
                if self.outcome:
                    self.archive.finish(self.outcome)
                else:
                    self.archive.interrupt('未收到完整场景终态')
        finally:
            self.archive=None
            if self.planner:
                self.planner.close()
                self.planner=None
            super().close()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--ip_addr_port',default='')
    args=parser.parse_args()
    role=os.environ['P2_ROLE']
    sdk={PLANNER:PlanningSDK,CONTROLLER:ControlSDK}[role](Path(os.environ['P2_STATE']))
    try:
        SimModuleService().serve('Ego_001-'+role,sdk,args.ip_addr_port)
    finally:
        sdk.close()


if __name__=='__main__':
    main()
