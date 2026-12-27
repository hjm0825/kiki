"""冻结运行入口的同一步对照。只在本目录临时夹具执行，无 DDS、进程或正式发车。"""
import base64
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import patch
import zlib
from adapter import tad_ros_runtime as runtime
from adapter import recording
from formal import require
import representative_lp_dual as dual
import representative_lp_identity as identity
import representative_lp_restart as lp
import representative_lp_receipt as receipt
from rclpy.serialization import serialize_message

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
FROZEN=ROOT/'S/runs/s-q11-v66j_8rv/S'
PROBE=HERE.parent/'stopped3945/domain-95-20261227T143302+0800.json'
D=lp.read(PROBE)
T=1150
U,V=lp.OUTPUT
PREVIOUS=T-50


def fixture(folder,raw,events):
    rt=object.__new__(runtime.TadRosRuntime)
    r=lp.Restart()
    rt.root=folder/'S'
    rt.run_dir=rt.root/'runs/tad-sim/runs'/('a'*32)
    rt.run_dir.mkdir(parents=True)
    rt.domain=95
    rt.lp_restart=r
    rt.sim_ms=PREVIOUS
    def node(side):
        def endpoint(k):
            return [NS(node_name=name,node_namespace=ns,endpoint_gid=bytes.fromhex(gid),topic_type=typ)
                    for ns,name,gid,typ in raw[side][k]]
        return NS(context=NS(get_domain_id=lambda:95), get_publishers_info_by_topic=endpoint,
                  get_subscriptions_info_by_topic=endpoint, create_subscription=lambda cls,k,cb,*a,**kw:cb)
    rt.node=node('primary')
    rt.wire=recording.Wire(rt.node,runtime._CLOCK_ORIGIN_MS)
    rt.wire.sdk_ms=PREVIOUS
    r.sent=dict(scope=rt.run_dir.name,domain=95,old_pid=D['old_pid'],old_start=1,ms=50,before=D['before'])
    r.offline=dict(old_pid=D['old_pid'],old_start=1,ms=100,pidfd_exit=True,observer_domain=95,observer_init_ns=1)
    r.spawned=dict(domain=95,new_pid=D['new_pid'],new_start=10,ms=PREVIOUS)
    r.before=D['before']
    r.phase='starting'
    r.last=PREVIOUS
    r.stamps={'starting':PREVIOUS}
    r.child=NS(pid=D['new_pid'],poll=lambda:None)
    r.child_fd=1
    r.birth=10
    watcher=r.observer=object.__new__(dual.Observer)
    watcher.node=node('fresh')
    watcher.domain=95
    watcher.old=D['old_pid']
    watcher.executor=NS(spin_once=lambda **kwargs:None)
    watcher.last=watcher.attempt=watcher.identity=watcher.review=None
    r.readback=lambda ctx:events.append('unexpected_request')
    rt.representative=NS(switch=False,clause='Q27.6')
    rt.children=[]
    rt.wall_start=0.
    rt.lease=NS(stamp=0.,wall=0.,_only_wall_expired=lambda *a:False,confirming_renewal=False)
    rt.goal_handle=None
    rt.gate=NS(output=lambda **kw:NS(accepted=False, source_sequence=0,throttle=0.,brake=1.,steer=0.,reason='test'))
    rt.epoch=1
    rt.task=rt.run_dir.name+'/1'
    rt.frame=23
    rt.task_start_ms=0
    rt.processes_verified=True
    rt.history=[]
    rt.legacy=False
    rt.state=NS(x=190.,y=0.,yaw=0.,speed=0.)
    rt.pending_plans={}
    rt.compute_results={}
    rt.decisions=[]
    rt.tracker={}
    rt.perception_subscribers=[]
    rt.formal_logs=True
    for key in ('display_wire','owner','pilot_inputs','control_loss','weather','sensor','algorithm_failure',
                'outputs','plan','perception_sample','collision','arrived','failed'):
        setattr(rt,key,None)
    rt._advance=lambda *args:(0.,0.,0.)
    rt._send=rt._truth=rt._representative_inputs=rt._task_tick=rt._terminal_wait_checks=lambda *args:None
    rt._traffic=lambda *args:(None,[],[])
    return rt


def replay_offline(frame):
    checker=object.__new__(receipt.Audit)
    checker.last=PREVIOUS
    checker.phase='starting'
    checker.observations=[]
    checker.previous=checker.stop=checker.slow=None
    checker.reports={'starting':dict(ms=PREVIOUS)}
    checker.marks={}
    checker.trajectory={}
    checker.examples={}
    checker.task='test'
    view=dict(task='test',plan_valid=False,brake=1.,accepted=False,speed=0.)
    try:
        checker.step(dict(frame,sim_ms=T,sdk_ms=T),view,None)
    except ValueError as exc:
        require('待核实身份出现未验证规划输出' in str(exc),'意外的离线拒绝 '+str(exc))
        return False
    return True


def scenario(point,topics):
    events=[]
    raw=D['raw_changes'][1]['raw']
    with TemporaryDirectory(prefix='offline-wire-',dir=HERE) as directory:
        rt=fixture(Path(directory),raw,events)
        r=rt.lp_restart
        received={}
        for k,cls,callback in [(U,runtime.TrajectoryInfos,rt._on_plan),(V,runtime.PlanningResult,rt._on_compute)]:
            msg=cls()
            if k==U:
                msg.header.stamp=runtime._stamp(T+runtime._CLOCK_ORIGIN_MS)
            else:
                msg.compute_stamp=runtime._stamp(T+runtime._CLOCK_ORIGIN_MS)
                msg.result_stage=cls.CONTROL_STAGE
                msg.compute_result_valid=True
            received[k]=(rt.wire.subscribe(cls,k,callback,10),serialize_message(msg))
        delivered=[]
        phases=iter(['pre_spin','pre_drain','post_spin','post_drain'])
        def issue(stage):
            events.append(stage)
            if point==stage:
                for k in topics:
                    delivered.append(k)
                    fn,raw_bytes=received[k]
                    fn(raw_bytes)
        rt._spin=rt._drain_ready=lambda *a,**kw:issue(next(phases))
        sample=r.observer.sample
        def observe(*args):
            events.append('inspect')
            return sample(*args)
        r.observer.sample=observe
        drain=rt.wire.drain
        def finish():
            issue('at_drain')
            events.append('drain')
            return drain()
        rt.wire.drain=finish
        result=None
        reason=None
        with patch.object(lp,'born',return_value=10):
            try:
                result=rt.step(T,[])
            except ValueError as exc:
                reason=str(exc)
                require('LP 身份未核实期间收到规划输出' in reason,'意外的运行期异常 '+reason)
        report=rt.run_dir/'lp-rejection.json'
        require(not r.future and 'unexpected_request' not in events and delivered==list(topics),
                '夹具没有在预期位置送达或触发参数请求')
        record=lp.read(report) if report.exists() else None
        if record:
            require(record['ms']==T and not record['accepted'] and not record['requested']
                    and record['observations']['raw']==raw and record['reason']==reason
                    and r.refused and result is None,'拒绝原件不完整')
        if result is not None:
            require(result['lp_restart']['graph']['pending'] and not result['lp_restart']['graph']['joint']
                    and not record and not r.refused,'待核实阶段或拒绝状态异常')
        rows=result['wire'] if result is not None else rt.wire.rows
        require(set(rows)==set(topics) and all(len(rows[k])==1 and
                zlib.decompress(base64.b64decode(rows[k][0]['cdr_zlib']))==received[k][1] for k in topics),
                '夹具原始消息丢失或被替换')
        offline=replay_offline(result) if result is not None else None
        expect=point not in ('pre_spin','pre_drain') or not topics
        require((result is not None)==expect and bool(record)==(not expect) and
                (offline is None or offline==(not topics)),'冻结的运行期或离线行为发生变化')
        return dict(injection=point,topics=topics,events=events,returned_frame=result is not None,
                    live_rejection=bool(record),offline_accepts_step=offline,parameter_request=False,
                    callback_cache=bool(rt.pending_plans or rt.compute_results or rt.plan),
                    payloads_verified=len(rows),live_offline_disagreement=offline is False)


def inspect():
    modules=[runtime,recording,dual,identity,lp,receipt]
    files=[Path(m.__file__).resolve(strict=True) for m in modules]
    require(all(p.is_relative_to(FROZEN) for p in files),'只读复现须使用冻结版程序')
    cases=[scenario('none',())]
    for point in ('pre_spin','pre_drain','post_spin','post_drain','at_drain'):
        for topics in [(U,),(V,),(U,V)]:
            cases.append(scenario(point,topics))
    require(sum(x['live_offline_disagreement'] for x in cases)==9
            and sum(x['live_rejection'] for x in cases)==6,'时序对照数量不符')
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,simulated_callbacks=True,
                real_vehicle=False,incident_4276_cause=False,probe_sha256=hashlib.sha256(PROBE.read_bytes()).hexdigest(),
                deployment={str(p.relative_to(FROZEN)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
                cases=cases)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
