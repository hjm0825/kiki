"""Per-reset P2 compute worker. No ROS or chassis command production here."""
import json
import math
import os
import select
import signal
import subprocess
import time
from pathlib import Path
from .scenarios import STEP, header, pose, vehicle
from . import deployment

# Internal deadline covers every worker exchange, including lost replies.
# Reserve 18 ms of the 50 ms world tick for control, the SDK and recording.
# C1's watchdog remains independent of this stricter planning cutoff.
PLAN_BUDGET_S = .032


def brake(reason):
    return dict(throttle=0.,brake=1.,steer=0.,target_speed=None,cte=None,reason=reason,receipt=None)


def check_reply(cmd, context, now, grant):
    receipt=cmd.get('receipt')
    if not receipt:
        return 'missing_control_receipt'
    h=receipt['header']
    if (h['context']!=context or h['instance']!=context['task'] or h['source']!='c1' or
            h['sequence']!=now//STEP+1 or h['stamp_ms']!=now or now>=h['expires_ms'] or
            h['version']!=1 or receipt['grant']!=grant):
        return 'control_identity_or_time'
    if receipt['accepted'] is not True:
        return 'control_rejected:'+str(cmd.get('reason'))
    if (not all(math.isfinite(cmd[k]) for k in ('throttle','brake','steer')) or
            not 0<=cmd['throttle']<=1 or not 0<=cmd['brake']<=1 or
            abs(cmd['steer'])>1 or (cmd['throttle'] and cmd['brake'])):
        return 'invalid_actuators'
    return ''


def event_records(ms,packet,decision,fault):
    """Do not turn an event withheld by the guard into an acknowledgement."""
    if decision.get('origin')=='independent_guard':
        for event in packet['events']:
            yield 'navigation_unprocessed',dict(event=event,reason=decision['permission']['reason'])
    else:
        for event,ack in zip(packet['events'],decision['event_results'],strict=True):
            yield 'navigation',dict(event=event,ack=ack)
    if fault and ms==fault.get('observed_ms',fault.get('at_ms')):
        yield 'fault',fault


def expected_fault(case,observed,reason):
    spec=case.get('fault')
    if not spec or not observed or any(observed.get(k)!=v for k,v in spec.items()):
        return False
    if spec['kind']=='stale_perception':
        return reason=='perception_invalid_or_expired' and 'observed' not in observed
    return (reason==observed.get('observed')==spec['kind']
            and observed.get('observed_ms')==spec['at_ms'])


class Planner:
    def __init__(self, executable, archive, context, case, start, *, installation=None):
        self.context=context
        self.case=case
        self.fault=None
        self.latch=''
        self.saved=None
        self.last_grant=0
        self.setup=None
        self.stream=b''
        graph=dict(case['graph'],map=context['map'],scene=context['scene'])
        self.goal=next(n['pose'] for n in graph['nodes'] if n['id']=='B')
        self.request=dict(version=1,op='start',now_ms=0,vehicle=vehicle(),graph=graph,
                          request=dict(header=header(context,'nav',0,1,300000),start='A',goal='B',
                                       measured_start=pose(*start),destination=self.goal))
        from .drive_channel import PROTOCOL, bound
        if bound(case):
            self.request['actor_drive']=PROTOCOL
        from .cases.wall_prediction import enabled as wall_prediction
        if wall_prediction(case):
            self.request['static_centres']=True
        # Offline geometry diagnostics explicitly lack a deployed control peer.
        self.installed=None
        self.controller_id=None
        if installation is not None:
            self.request['deployment']=installation
        self.speed_proof=None
        self.lp_node=None
        from .lp_stall import matches
        if (case['clause']=='Q27.6' and case['condition']['params']['module']=='LP') or matches(case):
            from .lp_process import Proof
            self.lp_node=Proof(case)
            self.request['private_lp']=dict(restart=self.lp_node.restart)
            if self.lp_node.timeout_trial:self.request['private_lp']['timeout_trial']=True
        if case.get('speed_exercise'):
            if not installation or self.lp_node:
                raise ValueError('速度插件工程任务缺少真实安装，或误混其他故障')
            self.request['private_lp']=dict(restart=False)
        with (Path(archive)/'native-planning.log').open('xb') as log:
            self.proc=subprocess.Popen([executable],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                       stderr=log,bufsize=0,env=dict(LANG='C.UTF-8',PATH='/usr/bin:/bin'))
        try:
            self.setup=self.exchange(self.request)
            if installation is not None:
                planner_id=deployment.instance(context['task'],self.proc.pid)
                self.installed=deployment.check_setup(installation,self.setup.get('deployment'),planner_id)
            if case.get('speed_exercise'):
                from .speed_exercise import Proof as SpeedProof, observed_worker
                item=self.setup['lp_instance']
                self.setup['lp_process_observed']=observed_worker(self.proc.pid,item)
                self.speed_proof=SpeedProof(case,self.installed,item)
            if self.setup.get('actor_drive')!=self.request.get('actor_drive'):
                raise ValueError('规划器与本次牵引状态专用输入不匹配')
            if self.setup.get('static_centres') is not self.request.get('static_centres'):
                raise ValueError('规划器与本次静态预测通道不匹配')
            if self.lp_node:self.lp_node.bind(self.proc.pid,self.setup['lp_instance'])
            if self.setup['permission']['context']!=context:
                raise ValueError('规划启动身份不一致')
            self.last_grant=self.setup['permission']['grant']
        except BaseException:
            self.close()
            raise

    def bind_controller(self,reset):
        token=self.context['task']
        control=deployment.registered(reset,token)
        if (self.installed is None or self.controller_id or reset['role']!='control'
                or deployment.instance(token,reset['pid'])!=control
                or reset['pid'] in (self.proc.pid,os.getpid())):
            raise ValueError('C1 进程、启动时钟或绑定无效')
        self.controller_id=control
        self.controller_pid=reset['pid']

    def exchange(self, data):
        packet=json.dumps(data,allow_nan=False,separators=(',',':')).encode()+b'\n'
        start=time.monotonic()
        self.last_io=dict(bytes_in=len(packet),input_ms=data['now_ms'])
        deadline=start+PLAN_BUDGET_S
        remaining=memoryview(packet)
        fd=self.proc.stdin.fileno()
        while remaining:
            if not select.select([],[fd],[],max(0,deadline-time.monotonic()))[1]:
                raise TimeoutError('planner_write')
            remaining=remaining[os.write(fd,remaining[:4096]):]
        self.last_io['write_us']=(time.monotonic()-start)*1e6
        while b'\n' not in self.stream:
            left=deadline-time.monotonic()
            if left<=0 or not select.select([self.proc.stdout],[],[],left)[0]:
                raise TimeoutError('planner_wait')
            chunk=os.read(self.proc.stdout.fileno(),65536)
            if not chunk:
                raise BrokenPipeError('planner_eof')
            self.stream+=chunk
            if len(self.stream)>4*1024**2:
                raise ValueError('规划回包过大')
        line,self.stream=self.stream.split(b'\n',1)
        raw=time.monotonic()
        self.last_io.update(bytes_out=len(line),through_read_us=(raw-start)*1e6)
        reply=json.loads(line)
        self.last_io.update(parse_us=(time.monotonic()-raw)*1e6,worker_us=reply.get('compute_us'))
        reply['transport_timing']=dict(self.last_io)
        if 'error' in reply:
            raise ValueError(reply['error'])
        if reply['version']!=1 or reply['now_ms']!=data['now_ms']:
            raise ValueError('规划时刻或协议错误')
        reply['roundtrip_us']=(time.monotonic()-start)*1e6
        if time.monotonic()>deadline:
            raise TimeoutError('planner_budget')
        return reply

    def revoke(self, reason):
        # A rejected or missing command must not leave a motion grant alive.
        # Never reuse planner output or retry the denied command.
        if not self.latch:
            self.last_grant+=1
            self.latch=reason

    def step(self, now, state, observations, receipt, scene, stationary_ms, commands=(), fault=None):
        seq=now//STEP+1
        c=self.context
        ego=dict(header=header(c,'vehicle',now,seq),pose=pose(state.x,state.y,state.yaw),
                 speed=state.speed,measured=True)
        events=[dict(header=header(c,e['source'],now,e.get('sequence',seq*32+index)),command=e['command'],cause=e['cause'])
                for index,e in enumerate(commands) if now==e['at_ms']]
        injection=None if self.latch else fault
        if injection and now==injection['at_ms']:
            self.fault=dict(injection,pid=self.proc.pid)
            if injection['kind']=='planner_timeout':
                # Suspend only our own isolated child. No command is reused after timeout.
                self.proc.send_signal(signal.SIGSTOP)
            elif injection['kind']=='stale_perception':
                if self.saved is None or self.saved['header']['expires_ms']>now:
                    raise ValueError('没有已过期的实采观测可用于本次故障注入')
                observations=self.saved
                self.fault['stamp_ms']=self.saved['header']['stamp_ms']
        elif injection and now==injection['at_ms']-150:
            self.saved=observations
        packet=dict(version=1,op='step',now_ms=now,ego=ego,observations=observations,events=events,
                    receipt=receipt,scene=scene,stationary_ms=stationary_ms)
        if self.installed and now:
            packet['controller_instance']=self.controller_id
        if not self.latch:
            start=time.monotonic()
            try:
                if injection and injection['kind']=='planner_exit' and now==injection['at_ms']:
                    # Include the real shutdown in the same wait budget as any
                    # other planner failure. A hung shutdown is not a proven exit.
                    self.proc.stdin.close()
                    try:
                        budget=max(0.,PLAN_BUDGET_S-(time.monotonic()-start))
                        self.fault['exit_code']=self.proc.wait(timeout=budget)
                    except subprocess.TimeoutExpired as error:
                        raise TimeoutError('planner_exit_wait') from error
                    if time.monotonic()-start>PLAN_BUDGET_S:
                        raise TimeoutError('planner_exit_wait')
                if self.proc.poll() is not None:
                    raise BrokenPipeError('module_exit')
                decision=self.exchange(packet)
                if self.installed:
                    if self.speed_proof:
                        from .speed_exercise import observed_worker
                        raw=decision['product']
                        raw['lp_process_observed']=observed_worker(self.proc.pid,raw['lp_instance'])
                    deployment.verify_step(packet,decision,self.installed,self.controller_id if now else None,
                                           self.speed_proof)
                if self.lp_node:self.lp_node.check(self.proc.pid,now,decision)
                p=decision['permission']
                if p['context']!=c:
                    change=decision.get('product',{}).get('reroute',{})
                    command=scene.get('reroute',{})
                    ticket=command.get('ticket',{})
                    route=decision.get('route',{})
                    if not (change.get('changed') is True and p['move'] is False and
                            p['reason']=='route_rebind' and p['phase']=='preparing' and
                            p['context']==dict(c,route=c['route']+1,segment=1)==ticket.get('context') and
                            ticket.get('from_route')==c['route'] and ticket.get('expires_ns',0)>now*1000000 and
                            ticket.get('digest')==decision['summary']['digest'] and
                            ticket.get('request')==decision['summary']['request_id'] and
                            command.get('op')=='authorize' and command.get('source_ms')==now and
                            command.get('recheck') is True and (change.get('ack') or {}).get('status')=='applied' and
                            p['grant']==self.last_grant+1 and receipt and receipt.get('stopped') is True and
                            state.speed==0. and not decision.get('trajectory') and
                            route.get('header',{}).get('context')==p['context'] and route.get('samples') and
                            route.get('goal')==self.goal):
                        raise ValueError('permission_context')
                    self.context=p['context'].copy()
                    self.setup=dict(self.setup,now_ms=now,route=route,summary=decision['summary'],
                                    permission=p,elapsed_us=decision['elapsed_us'])
                if (not isinstance(decision['event_results'],list) or
                        len(decision['event_results'])!=len(events) or
                        decision.get('origin')=='independent_guard'):
                    raise ValueError('planner_receipt_shape')
                self.last_grant=decision['permission']['grant']
                return packet,decision
            except (OSError,ValueError,TypeError,KeyError,OverflowError) as exc:
                reason=('planner_timeout' if isinstance(exc,TimeoutError) else
                        'planner_exit' if isinstance(exc,BrokenPipeError) else 'planner_invalid')
                self.revoke(reason)
                self.fault=dict(self.fault or {},observed_ms=now,observed=self.latch,
                                elapsed_us=(time.monotonic()-start)*1e6,detail=str(exc),
                                io=dict(self.last_io) if self.last_io.get('input_ms')==now else None)
                # Do not delay protective control to wait for a faulty worker.
                # Only this simulation's own child can be terminated here.
                if self.proc.poll() is None:
                    self.proc.kill()
        # Explicit protection at the execution boundary. Never claim this is NAV output.
        return packet,dict(permission=dict(context=c,phase='fault',move=False,grant=self.last_grant,
                                            reason=self.latch),origin='independent_guard',trajectory=None)

    def close(self):
        if self.proc.poll() is None:
            if not self.proc.stdin.closed:
                self.proc.stdin.close()
            if self.latch=='planner_timeout':
                self.proc.kill()
            try:
                self.proc.wait(timeout=1.)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=3.)
        self.proc.stdout.close()
