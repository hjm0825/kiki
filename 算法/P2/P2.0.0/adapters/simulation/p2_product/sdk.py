"""Isolated Tencent v1 SDK modules for one T100 + P2.0.0 + frozen C1 core."""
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
from .cases import reset_geometry, verify
from .evidence import product_frame
from adapters.ros2.channel import ControllerClient, ControllerServer
from adapters.control.corridor import Corridor, in_domain
from .deadline import StepDeadline, clock_identity
from .plant import World
from .runtime import Planner, brake, check_reply, event_records, expected_fault
from . import deployment
from .scenarios import (PLANNER, CONTROLLER, STEP, SPEC, digest, context,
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
        self.memory=None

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
        verify(self.case)
        require(site.bundle.identity==self.case['bundle_id'] and
                site.bundle.xodr_sha256==self.case['xodr_sha256'],'场地或道路内容变化')
        from . import edited
        self.edited=edited.tracker_config(self.case.get('module_profile'))
        if self.edited is not None:
            from .receipt_audit import C1_DIGEST
            freeze=json.loads((self.state/'freeze.json').read_bytes())
            edited.check_archive(self.case,freeze,C1_DIGEST)
            from .editor_origin import verify as verify_origin
            verify_origin(freeze,self.state.name,self.token,data)
            require(data['snapshot']['p2_product']['acceptance'] is False and
                    all(freeze['versions'][k]==data['binding'][k]['identity'] for k in ('planning','control')),
                    '已保存的工程配置与 SDK Reset 不符')
        else:
            require('engineering_edit' not in data['binding']['control']['identity'] and
                    'module_receipt' not in data,'缺少本次主车配置')
        from .speed_exercise import enabled
        experiment=enabled(self.case,data['snapshot']['p2_product']['acceptance'],
                           (self.state/'interactive').exists(),1)
        if experiment:
            batch=json.loads((self.state/'freeze.json').read_bytes())
            require(batch['acceptance'] is False and not batch.get('interactive') and
                    batch['cases']==[self.case] and batch['supplement']==experiment['profile'],
                    '速度试验不是冻结的独立工程任务')
        expected_deployment=deployment.selection(data['binding']['planning']['identity'],
                                                 data['binding']['control']['identity'],experiment)
        require(data['deployment']==expected_deployment and
                self.context==context(self.token,self.case,digest(expected_deployment)),'运行身份失配')
        validate_scene(ET.parse(path),expected(SPEC))
        self.goal=next(n['pose'] for n in self.case['graph']['nodes'] if n['id']=='B')
        # One preflight envelope for the entire closed S input family. Do
        # not expose actor scripts, case identifiers or future actions to C1.
        from .lp_stall import matches
        self.lp_stall=matches(self.case)
        self.corridor=None
        if ((self.case['category'] in ('S01','S02') or
                (self.case['category']=='S09' and not self.case['objects'])) and
                not self.case['program'].get('events') and not self.case['program'].get('p2_world') and
                not self.lp_stall and not self.case.get('challenge_profile') and in_domain(self.case['objects'])):
            self.corridor=Corridor.bind(self.case['graph'],self.case['sensor'],vehicle())
        self.first=None
        self.last=None
        self.ticks=0

    def record(self,role,identity):
        require(identity==self.data['binding'][role]['identity'],'SDK 注册身份失配')
        self.measurements=dict(token=self.token,role=role,pid=os.getpid(),
                               clock=clock_identity(),steps=[])
        from .step_memory import MemoryWindow
        self.step_timer=StepDeadline()
        self.memory=MemoryWindow()
        self.memory.start()
        _save(self.session/(role+'-reset.json'),
              dict(token=self.token,role=role,scheme_id=self.data['scheme_id'],pid=os.getpid(),
                   runtime_instance=deployment.instance(self.token,os.getpid()),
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
                if self.memory:
                    self.measurements['memory_window']=self.memory.finish()
                    self.memory=None
                _save(self.session/(role+'-deadlines.json'),self.measurements,durable=True)

    def on_stop(self,helper):
        self.close()


class ControlSDK(Member):
    def on_init(self,helper):
        require(self.role==CONTROLLER,'控制注册错误')

    def on_reset(self,helper):
        self.reset(helper)
        from .waypoint import via_pose
        self.endpoint=ControllerServer(self.context,vehicle(),self.goal,corridor=self.corridor,
                                       via=via_pose(self.case),edited=self.edited)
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
    archive=planner=outcome=wall_source=None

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
        geometry=reset_geometry(self.ring,self.case)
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
        self.archive_writes=[]
        self.archive=LiveSession(self.state,self.data)
        self.outcome=None
        self.planner=Planner(binary,self.archive.path,self.context,self.case,start,
                             installation=self.data['deployment'])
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
        self.observed_refusal=None
        self.control_failure=''
        self.brake_mode=None
        from .sequence_follow import preload
        preload(self.case)
        if self.case['clause']=='Q22.15':
            from .restart_window import bound
            require(bound(self.case),'前车起步观察未绑定原始位置、条件或重复号')
        if self.case['clause'] in ('Q22.12','Q22.13'):
            from .queue_window import bind, selected
            if selected(self.case):
                bind(self.case,self.context)
        self.world=World(self.case,start,self.token,self.context['epoch'])
        from .cases.wall_dds import source as wall_source
        self.wall_source=wall_source(self.case,self.context)
        self.previous_decision=None
        self.business=None
        if self.case['clause'] in ('Q23.1','Q23.4','Q23.8','Q24.6'):
            from .cases.business_bridge import BusinessBridge
            self.business=BusinessBridge(self.case,self.context)
        from .scheduler import enabled, Participant
        self.pause_gate=Participant(self.session,self.token,self.case) if enabled(self.case) else None
        self.mapper=self.bridge=None
        self.incidents=None
        if self.case['category']=='S09':
            from .incident_io import IncidentIO
            self.incidents=IncidentIO(self.case,self.context)
        self.speed_driver=None
        if self.case.get('speed_exercise'):
            from .speed_exercise import Driver
            require(self.corridor is not None,'速度插件实测需要已验证的直道停车走廊')
            self.speed_driver=Driver()
        self.commands=None
        self.operator=None
        self.engineering_actors=None
        if (self.state/'interactive').exists():
            from .interactive import Commands
            require(self.data['snapshot']['p2_product']['acceptance'] is False and
                    json.loads((self.state/'freeze.json').read_bytes()).get('interactive') is True,
                    '正式采集禁止接收交互操作')
            self.commands=Commands(self.state,self.token)
            from .operator_input import Operator
            self.operator=Operator(self.case,self.token)
            from .engineering_actors import EngineeringActors, enabled as actor_editing
            if actor_editing(self.case):
                self.engineering_actors=EngineeringActors(self.world.trigger,self.token,
                    self.context['epoch'],SPEC['envelope_m'])
                self.world.trigger=self.engineering_actors
        require(not self.case.get('operator_actions') or self.operator is not None,'没有工程操作通道')
        if self.case['category'] in ('S01','S02','S03','S04','S05','S06','S07','S08','S09'):
            from .scene_io import ObservationMapper, PermitBridge
            self.mapper=ObservationMapper()
            self.bridge=PermitBridge()
        self.applied=brake('initial_idle')
        self.prev_accel=self.stop_since=self.applied_ms=self.receipt=self.cpu_prev=None
        self.stationary_ms=None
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
        # Service creation can precede the atomic Reset record. Do not send a
        # warm-up command or enter Step without a verified, live C1 instance.
        source=self.session/'control-reset.json'
        until=t0+10_000_000_000
        while not source.exists() and time.monotonic_ns()<until:
            time.sleep(.01)
        reset=json.loads(source.read_bytes())
        require(reset['identity']==self.data['binding']['control']['identity']
                and reset['registration']==CONTROLLER and reset['manifest_digest']==digest(self.data)
                and reset['scheme_id']==self.data['scheme_id'],'C1 重置身份与运行输入不符')
        self.planner.bind_controller(reset)
        self.record('planning',dict(identity,build_sha256=digest_file(binary)))

    def _probe_permission(self,ms):
        # NAV grant provenance only. The LD/LP and final inspector must
        # independently check the fresh visibility, travel and braking budget.
        decision=self.previous_decision or {}
        grant=decision.get('permission',{})
        receipt=self.receipt or {}
        header=receipt.get('header',{})
        fresh=(grant.get('context')==header.get('context')==self.context and
               grant.get('grant')==receipt.get('grant') and header.get('source')=='c1' and
               header.get('stamp_ms')==ms-STEP and header.get('expires_ms',-1)>ms and
               header.get('instance')==self.token and self.applied_ms==ms-STEP)
        if not fresh:
            return None
        return dict(source='NAV/C1:'+str(grant['grant']),source_ms=ms,
                    phase=grant.get('phase'),stopped=(receipt.get('accepted') is True and receipt.get('stopped') is True),
                    permitted=(grant.get('move') is True and grant.get('phase')=='running' and
                               receipt.get('accepted') is True and not self.planner.latch))

    def _step(self,helper):
        t=self.timestamp(helper)
        ms=t-self.first
        raw=helper.get_subscribed_message('TRAFFIC') or b''
        traffic=Traffic.FromString(raw)
        require(not (traffic.cars or traffic.staticObstacles or traffic.dynamicObstacles),
                '原生交通与锁定的空交通脚本不一致')
        kwargs={'dispatch_ms':0,'channels':{'perception':self.world.sensor.apply}}
        if self.case['clause']=='Q22.24':
            kwargs['channels']['probe']=self._probe_permission
        if self.bridge:
            kwargs.update(publish=self.bridge.publish,replies=self.bridge.replies(ms))
        frame,sample=self.world.step(ms,self.applied,[],**kwargs)
        if self.wall_source is not None:
            frame['s03_prediction']=self.wall_source.publish(
                ms,sample,frame['observation'],self.step_timer.active_deadline_ns)
        frame['jerk']=None if self.prev_accel is None else (frame['acceleration']-self.prev_accel)*1000/STEP
        self.prev_accel=frame['acceleration']
        frame.update(sim_ms=ms,sdk_ms=t,task_start_ms=0,traffic_changes=[],
                     native_messages={'TRAFFIC':base64.b64encode(raw).decode()})
        weather=helper.get_subscribed_message('ENVIRONMENTAL') or b''
        frame['native_messages']['ENVIRONMENTAL']=base64.b64encode(weather).decode()
        frame['weather']=self.weather.step(t,read_native(t,weather))
        observed=self.world.observe(self.context,sample,ms)
        frame['execution_receipt']=self.receipt
        frame['sensor_input']=observed
        if self.incidents:
            observed=dict(observed)
        from .scene_io import sensor_input
        observed=sensor_input(self.mapper,self.case,ms,observed,frame,sample,
                              self.previous_decision,self.world.trigger,self.context)
        scene={}
        if self.bridge:
            from .scene_io import build_scene
            scene=build_scene(self.case,self.context,ms,observed,frame,frame['world'],self.previous_decision)
        drive=getattr(self.world.trigger,'drive',None)
        if drive is not None:
            drive.deliver(ms,frame,observed,scene)
        if self.wall_source is not None:
            from .cases.wall_prediction import dispatch as wall_dispatch
            wall_dispatch(scene,self.case,self.context,ms,frame,sample,observed)
        if self.case['clause']=='Q22.24':
            from .probe_io import bind as bind_probe
            bind_probe(scene,frame,self.case,self.context,ms)
        if self.business:
            self.business.prepare(ms,frame,scene)
        frame['weather']['algorithm']['source']='P2_input' if scene.get('weather') else 'not_consumed'
        # The C1 measurement report is paired with its own receipt. The gated
        # actuator can hold an older brake command or time out independently.
        stationary=self.stationary_ms
        if self.case['category']=='S08':
            scene['reroute']=self.world.trigger.reroute(ms,self.context,observed,frame)
            if self.pause_gate:
                scene['reroute']=self.pause_gate.step(ms,frame,scene['reroute'])
        commands=self.commands.take(ms) if self.commands else ()
        if self.speed_driver:
            require(not commands and not self.commands,'速度插件专项与人工输入不能混用')
            commands=self.speed_driver.events(ms,self.previous_decision,self.receipt,stationary,frame['speed'])
        if self.pause_gate:
            commands=[*commands,*self.pause_gate.events(ms,frame,self.receipt,self.previous_decision)]
        if self.incidents:
            commands=[*commands,*self.incidents.before(ms,frame,self.world.trigger,observed,scene,self.previous_decision)]
        if self.operator:
            self.operator.stage(self.commands,ms,self.context,frame,self.world.trigger,scene,stationary)
        if self.lp_stall:frame['lp_clock']=dict(planning_ns=time.monotonic_ns())
        packet,decision=self.planner.step(ms,self.world.state,observed,self.receipt,scene,stationary,commands)
        if self.lp_stall:frame['lp_clock']['planned_ns']=time.monotonic_ns()
        self.previous_decision=decision
        if self.case['category']=='S08':
            self.world.trigger.observe_reroute(ms,self.context,observed,frame,decision)
        if self.bridge:
            for receipt in self.bridge.observe(ms,frame['world'],scene,decision):
                self.world.trigger.feed(ms,receipt)
        p=decision['permission']
        traj=decision.get('trajectory')
        points=traj['points'] if traj else []
        frame.update(plan_valid=bool(points),plan_ms=ms if points else None,
                     plan_status='valid' if points else 'missing',plan_speed=frame['speed'] if points else None,
                     trajectory=[[pt['pose']['x'],pt['pose']['y']] for pt in points],
                     navigation=dict(task=self.token,commands=packet['events'],phase=p['phase']),
                     control=dict(source_ms=self.applied_ms,accepted=bool((self.applied.get('receipt') or {}).get('accepted')),
                                  **{k:self.applied[k] for k in ('throttle','steer','brake','reason')}))
        control_ego=packet['ego']
        if p['context']!=self.context:
            require(p['context']==self.planner.context and p['reason']=='route_rebind','非授权的路线变化')
            old=self.context
            self.context=self.planner.context
            control_ego=dict(control_ego,header=dict(control_ego['header'],context=self.context))
            frame['route_transition']=dict(source=old,target=self.context,ego=control_ego)
            self.gp=dict(ok=True,reason='approved',edges=decision['route']['edges'],
                         route_rev=self.context['route'],elapsed_us=decision['elapsed_us'])
            self.archive.event(ms,0,'route_committed',dict(source=old,target=self.context,
                                summary=decision['summary']))
        request=dict(now_ms=ms,ego=control_ego,permission=p,trajectory=traj)
        # The normal planning link can be stale or down. A separately
        # read raw sensor may prove a braking corridor. Never reinsert it
        # into the planner packet or authorize motion with this channel.
        witness=self.corridor.view(frame,observed,p) if self.corridor and not p['move'] else None
        if witness is not None:
            request['stop_view']=witness
        if self.lp_stall:frame['lp_clock']['request_ns']=time.monotonic_ns()
        control=self.endpoint.step(request,timeout_s=.2)
        if self.lp_stall:frame['lp_clock']['received_ns']=time.monotonic_ns()
        inhibit=check_reply(control,self.context,ms,p['grant'])
        if not inhibit:
            try:
                peer=(control.get('diagnostics') or {}).get('controller_pid')
                if (peer!=self.planner.controller_pid or
                        deployment.instance(self.token,peer)!=self.planner.controller_id):
                    inhibit='control_instance_mismatch'
            except (OSError,ValueError,IndexError,TypeError):
                inhibit='control_instance_unavailable'
        if not p['move'] and (control['throttle']!=0 or control['brake']<=0):
            inhibit='motion_without_grant'
        if frame['collision'] or frame['road_margin']<0 or frame['road_contact'] is not None:
            inhibit='collision' if frame['collision'] else 'road_boundary'
        elif frame['clearance'] is not None and frame['clearance']<.1:
            inhibit='safety_clearance'
        elif frame['speed']>self.speed_limit+1e-9:
            inhibit='speed_limit'
        elif (frame['sweep_unknown'] or frame['swept_road_lower_m']<0 or (frame['swept_clearance_lower_m'] is not None
                                               and frame['swept_clearance_lower_m']<.1)):
            inhibit='sweep_unproven'
        self.applied=brake(inhibit) if inhibit else control
        self.applied_ms=ms
        if self.incidents and self.incidents.delivery and not inhibit:
            self.applied,self.applied_ms=self.incidents.delivery.deliver(ms,frame,control)
        self.receipt=control.get('receipt')
        self.stationary_ms=(control.get('diagnostics') or {}).get('stationary_ms')
        danger=inhibit in ('collision','road_boundary','safety_clearance','speed_limit',
                            'sweep_unproven','motion_without_grant')
        if inhibit and not danger and not self.control_failure:
            self.control_failure=inhibit
            self.planner.revoke(inhibit)
            self.archive.event(ms,0,'control_failure',dict(reason=inhibit,grant=p['grant']))
        if self.pause_gate:
            self.pause_gate.observe(ms,frame,decision,control)
        if self.incidents:
            self.incidents.after(ms,frame,self.world.trigger,observed,decision,control)
        if self.business:
            for record in self.business.observe(ms,frame,scene,decision,control):
                self.world.trigger.feed(ms,record)
        from .observation import complete_hold, observed_refusal
        if self.observed_refusal is None:
            self.observed_refusal=observed_refusal(self.case,frame,decision,control)
        if self.observed_refusal:
            frame['observed_refusal']=self.observed_refusal
        full_window=bool(not inhibit and not self.control_failure and
                         (self.case['clause'] not in ('Q22.9','Q22.14','Q22.15') or (not self.planner.fault and not self.planner.latch)) and
                         complete_hold(self.case,ms,frame,decision,control,
                                        event_starts=getattr(self.world.trigger,'seen',None)))
        if full_window:frame['stationary_window_ms']=ms
        from .traffic_window import complete_follow
        follow_window=bool(not full_window and not inhibit and not self.control_failure and
                           not self.planner.fault and not self.planner.latch and
                           complete_follow(self.case,ms,frame,decision,control,
                               event_starts=getattr(self.world.trigger,'seen',None)))
        failure=inhibit if danger else self.control_failure or (
            '' if full_window or follow_window else self.failure(ms,p,control))
        arrived=not failure and p['phase']=='arrived' and decision.get('settled') is True
        frame.update(target_speed=control.get('target_speed') if traj else None,
                     tracker_reason=control['reason'],failed=failure,arrived=arrived)
        frame['p2']=dict(context=self.context,case_id=self.case['case_id'],gp=self.gp,map=self.map,
                         input=packet,decision=decision,control=control,fault=self.planner.fault,stop_view=witness,
                         protection=inhibit or self.planner.latch,
                         origin='S/TAD Sim SDK + T100 simulation',planner_pid=self.planner.proc.pid)
        frame['p2']['product']=product_frame(ms,frame,decision,packet,control,self.planner.setup)
        if self.commands:
            self.operator.expose(frame,decision,control)
            if self.engineering_actors:
                self.engineering_actors.observe(frame)
            ui=self.commands.observe(ms,decision,control,inhibit)
            frame['p2']['product']['ui_receipts']=ui
            if self.commands.current:
                frame['p2']['product']['ui_request']=self.commands.current
            for ack in ui:
                self.archive.event(ms,0,'operator_reply',ack)
        stop=(control.get('diagnostics') or {}).get('stop')
        if stop and stop['mode']!=getattr(self,'brake_mode',None):
            self.archive.event(ms,0,'stop_mode',dict(**stop,grant=p['grant'],reason_code=p['reason']))
        self.brake_mode=stop['mode'] if stop else None
        for action,evidence in event_records(ms,packet,decision,self.planner.fault):
            self.archive.event(ms,0,action,evidence)
        for item in frame['world']['results']:
            self.archive.event(ms,item.get('command',{}).get('id',0),'world',item)
        T100Module._publish(self,helper,t,frame,frame['objects'])
        wall,cpu=time.monotonic_ns(),time.process_time_ns()
        frame['resources']=dict(wall_ns=wall,cpu_ns=cpu,
            rss_mib=int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')/2**20)
        if self.cpu_prev:
            frame['resources']['cpu_pct']=100*(cpu-self.cpu_prev[1])/(wall-self.cpu_prev[0])
        self.cpu_prev=(wall,cpu)
        if self.operator:
            self.operator.remember(frame)
        # Read only the producer's cumulative wait counters. Keep both
        # snapshots inside the SDK deadline and write the trace at stop.
        stats=self.archive.archive.writer.stats if self.archive.ordered_display else None
        waits=stats['blocked'] if stats is not None else None
        waited=stats['blocked_us'] if stats is not None else None
        before=time.monotonic_ns()
        self.archive.append(frame)
        after=time.monotonic_ns()
        self.archive_writes.append(dict(sdk_ms=ms,before_ns=before,after_ns=after,
            blocked_before=waits,blocked_us_before=waited,
            blocked_after=stats['blocked'] if stats is not None else None,
            blocked_us_after=stats['blocked_us'] if stats is not None else None))
        measured_stop=bool(not inhibit and self.receipt and self.receipt['accepted'] and self.receipt['stopped'])
        terminal=arrived or p['phase']=='cancelled' or full_window or follow_window
        if p['phase']=='rejected':
            # A rejection is a decision, not by itself proof of zero motion.
            terminal |= measured_stop and ms>=1500
        if self.case['category'] in ('S01','S02','S03','S08'):
            rejected_hold=(self.case['category']=='S08' and p['phase']=='held' and not p['move']
                and 'supervisor:route_revalidation' in decision.get('pauses',[]) and
                not traj and bool((decision.get('product',{}).get('reroute') or {}).get('active')))
            if measured_stop and ms>5000 and (rejected_hold or (traj and traj['behavior']=='stop')):
                if self.stop_since is None:
                    self.stop_since=ms
                hold_ms=24000 if self.case['category']=='S08' else 12000
                terminal |= (ms-self.stop_since>=hold_ms and (rejected_hold or traj['reason']!='goal_hold') and
                             not self.world.trigger.report()['untriggered'])
            else:
                self.stop_since=None
        if p['phase']=='fault':
            # Record a deliberately delayed response after timeout. The
            # terminal planner stays revoked and cannot act on that reply.
            due=bool(self.incidents and self.incidents.location.enabled and
                     self.incidents.location.held)
            terminal |= measured_stop and not due
        if self.incidents and measured_stop and not p['move'] and self.incidents.last_reply:
            end=self.incidents.last_reply
            if end['reason'] in ('guard_still_held','source_restored_locked','lost_until_manual',
                                 'customer_held','emergency_reset_required','cause_active_or_unknown',
                                 'resume_declined_no_trajectory_proof','independent_emergency_latched',
                                 'lp_restarted_held','lp_offline_held','red_brake_received'):
                wait=30000 if self.operator and self.operator.actions else 1500
                terminal |= ms-end['source_ms']>=wait
            if self.operator and 'reset' in self.operator.actions and end['reason']=='emergency_locked':
                terminal |= ms-end['source_ms']>=30000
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
                status='observed_follow' if follow_window else 'observed_stop'
            reason='follow_window_complete' if status=='observed_follow' else (
                traj['reason'] if status=='observed_stop' else p['reason'])
            self.outcome=dict(status=status,reason=failure or reason,
                              collision=frame['collision'],arrived=arrived,measured_stop=measured_stop)
            helper.stop_scenario(self.outcome['reason'] or status)

    def failure(self,ms,p,control):
        if ms>=self.case['timeout_ms']:
            return 'observation_timeout'
        if p['phase']=='fault' and not expected_fault(self.case,self.planner.fault,p['reason']):
            if (self.observed_refusal and self.observed_refusal['grant']==p['grant'] and
                self.observed_refusal['reason']==p['reason'] and control['brake']>0 and
                control['throttle']==0 and (control.get('receipt') or {}).get('accepted') is True):
                return ''
            if self.incidents and self.incidents.anticipated(p['reason']):
                return ''
            return p['reason'] or 'unexpected_fault'
        if p['phase']=='rejected':
            return p['reason']
        return ''

    def close(self):
        try:
            extra={}
            if self.wall_source is not None:
                source,self.wall_source=self.wall_source,None
                try:
                    extra['wall_dds']=source.close()
                except Exception:
                    if self.archive:
                        self.archive.interrupt('原始预测发布或结束回执不完整')
                    raise
            if self.archive:
                _save(self.archive.path/'sdk-execution.json',dict(sdk='v1.0.0',steps=self.ticks,
                    first_sdk_ms=self.first,last_sdk_ms=self.last,task_start_ms=0,
                    native_reset=self.reset_evidence,**extra),durable=True)
                if getattr(self,'world',None) is not None:
                    _save(self.archive.path/'trigger.json',self.world.trigger.report(),durable=True)
                if getattr(self,'bridge',None) is not None:
                    _save(self.archive.path/'permits.json',self.bridge.report(),durable=True)
                if self.outcome:
                    self.archive.finish(self.outcome)
                else:
                    self.archive.interrupt('未收到完整场景终态')
                _save(self.session/'planning-archive-writes.json',
                      dict(token=self.token,clock='monotonic_ns',steps=self.archive_writes),durable=True)
        finally:
            self.archive=None
            if getattr(self,'engineering_actors',None):
                self.engineering_actors.close()
                self.engineering_actors=None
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
