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
    def __init__(self, executable, archive, context, case, start):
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
        with (Path(archive)/'native-planning.log').open('xb') as log:
            self.proc=subprocess.Popen([executable],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                       stderr=log,bufsize=0,env=dict(LANG='C.UTF-8',PATH='/usr/bin:/bin'))
        try:
            self.setup=self.exchange(self.request)
            if self.setup['permission']['context']!=context:
                raise ValueError('规划启动身份不一致')
            self.last_grant=self.setup['permission']['grant']
        except BaseException:
            self.close()
            raise

    def exchange(self, data):
        packet=json.dumps(data,allow_nan=False,separators=(',',':')).encode()+b'\n'
        start=time.monotonic()
        deadline=start+PLAN_BUDGET_S
        remaining=memoryview(packet)
        fd=self.proc.stdin.fileno()
        while remaining:
            if not select.select([],[fd],[],max(0,deadline-time.monotonic()))[1]:
                raise TimeoutError('planner_write')
            remaining=remaining[os.write(fd,remaining[:4096]):]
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
        reply=json.loads(line)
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

    def step(self, now, state, observations, receipt):
        seq=now//STEP+1
        c=self.context
        ego=dict(header=header(c,'vehicle',now,seq),pose=pose(state.x,state.y,state.yaw),
                 speed=state.speed,measured=True)
        events=[dict(header=header(c,e['source'],now,index+1),command=e['command'],cause=e['cause'])
                for index,e in enumerate(self.case['commands']) if now==e['at_ms']]
        injection=None if self.latch else self.case['fault']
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
        packet=dict(version=1,op='step',now_ms=now,ego=ego,observations=observations,events=events,receipt=receipt)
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
                if decision['permission']['context']!=c:
                    raise ValueError('permission_context')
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
                                elapsed_us=(time.monotonic()-start)*1e6,detail=str(exc))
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
