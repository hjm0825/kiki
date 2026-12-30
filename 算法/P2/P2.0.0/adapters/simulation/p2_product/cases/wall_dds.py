"""Subscription to the isolated S03 prediction process. No world or trigger access."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic_ns, sleep
import zlib

from ..scenarios import S, STEP, digest
from ..deployment import instance
from . import wall_array as array
from .wall_prediction import enabled


def source(case, context):
    if not enabled(case):
        return None
    import s03_dds
    array.check(Path(s03_dds.__file__).resolve()==S/'tools/tad_sim/s03_dds.py'
                and s03_dds.domain()==156, '发布来源或域不是本次 S 运行')
    return Channel(case, context)


def remaining(deadline_ns):
    available = deadline_ns-monotonic_ns()
    array.check(available>0,'当前 SDK 计时窗口已结束')
    return available/1e9


class Channel:
    def __init__(self, case, context):
        import s03_dds
        self.transport = s03_dds
        self.case, self.context = case, dict(context)
        self.token = context['task']
        self.done = 0
        self.pending = []
        self.child = self.node = self.executor = self.ros = self.sock = None
        self.closed = False
        self.start = monotonic_ns()
        try:
            self._open()
        except BaseException:
            self._release()
            raise

    def _open(self):
        from perception_fuse_msgs.msg import DetectedObjectArray
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from rclpy.qos import QoSProfile
        transport = self.transport
        domain = transport.domain()
        array.check(transport.interfaces()==array.SCHEMA_SHA256, '生成接口与原始七份定义不一致')
        self.ros = Context()
        self.ros.init(args=[], domain_id=domain, initialize_logging=False)
        self.node = Node('p2_observed_'+self.token, context=self.ros, use_global_arguments=False,
                         enable_rosout=False, start_parameter_services=False)
        self.executor = SingleThreadedExecutor(context=self.ros)
        self.executor.add_node(self.node)
        self.subscription = self.node.create_subscription(
            DetectedObjectArray, array.TOPIC, self._taken, QoSProfile(depth=2), raw=True)
        self.sock, remote = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        # Neither the scenario path nor the SDK state path is part of this protocol.
        env = {key:os.environ[key] for key in (
            'PATH','LANG','HOME','TMPDIR','ROS_LOG_DIR','ROS_DOMAIN_ID','ROS_LOCALHOST_ONLY',
            'LD_LIBRARY_PATH','PYTHONPATH','P2_CONTROL_PREFIX') if key in os.environ}
        env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',PYTHONDONTWRITEBYTECODE='1')
        with remote:
            self.child = subprocess.Popen(
                [sys.executable,'-B','-u',transport.__file__,str(remote.fileno())],
                env=env, stdin=subprocess.DEVNULL, pass_fds=(remote.fileno(),),
                cwd=Path(transport.__file__).parent)
        self.sock.settimeout(10.)
        transport.send(self.sock,dict(token=self.token,run_sha256=array.run_hash(self.case,self.context),
                                     schema_sha256=array.SCHEMA_SHA256))
        self.binding = transport.receive(self.sock)
        self.fingerprint = array.inspect_binding(self.binding,self.case,self.context,domain=domain)
        graph = None
        deadline = monotonic_ns()+2_000_000_000
        while monotonic_ns()<deadline:
            graph = transport.graph(self.node,self.token,assembling=True)
            if graph is not None:
                break
            sleep(.01)
        array.check(graph==self.binding['graph'] and
                    os.readlink('/proc/self/ns/time')==self.binding['clock'], '发现结果或时钟空间不一致')
        self._peers()
        self.ready = monotonic_ns()

    def _peers(self):
        array.check(self.child.poll() is None and
                    self.transport.graph(self.node,self.token)==self.binding['graph'],'发布进程退出或端点改变')
        for role, pid in (('publisher',self.child.pid),('subscriber',os.getpid())):
            expected = self.binding[role]
            array.check(expected['pid']==pid and
                        instance(self.token,pid)==f"{self.token}/{pid}/{expected['start_ticks']}",
                        '发布或接收进程已改变')

    def _taken(self, payload):
        stamp = monotonic_ns()
        array.check(not self.pending and type(payload) is bytes and 0<len(payload)<=array.LIMIT,
                    '重复或非法 DDS 原始载荷')
        self.pending.append((stamp,payload))

    def publish(self, ms, sample, delivery, deadline_ns):
        """Return the DDS bytes. Fail before planning on any missing or stale receipt."""
        submitted = monotonic_ns()
        array.check(not self.closed and type(ms) is int and ms==self.done*STEP
                    and sample is not None and sample.ms==sample.due==ms<sample.expires
                    and sample.expires==ms+self.case['sensor']['ttl_ms'] and sample.expires>=ms+100
                    and delivery.get('source')=='S' and delivery.get('sample_ms')==ms
                    and delivery.get('delivered_ms')==ms and delivery.get('expires_ms')==sample.expires
                    and delivery.get('sample_event')==sample.event and delivery.get('objects')==sample.objects
                    and delivery.get('state')==('observed' if sample.objects else 'empty')
                    and (delivery.get('capture') or {}).get('ids')==[o['id'] for o in sample.objects]
                    and len(sample.objects)<=2 and len({o['id'] for o in sample.objects})==len(sample.objects),
                    '缺少本次、同拍且有效的可见采样')
        fields = ('id','kind','x','y','yaw','length','width','height','speed')
        array.check(all(set(o)==set(fields) for o in sample.objects),'可见输入包含额外字段')
        objects = [{k:o[k] for k in fields} for o in sample.objects]
        self._peers()
        self.sock.settimeout(remaining(deadline_ns))
        self.transport.send(self.sock,dict(binding_sha256=self.fingerprint,sequence=self.done+1,
                                           sample_ms=ms,expires_ms=sample.expires,objects=objects))
        self.sock.settimeout(remaining(deadline_ns))
        proof = self.transport.receive(self.sock)
        array.check(proof['sequence']==self.done+1 and proof['binding_sha256']==self.fingerprint
                    and proof['sample_ms']==ms and proof['expires_ms']==sample.expires,
                    '未取得同拍发布回执')
        while not self.pending:
            self.executor.spin_once(timeout_sec=remaining(deadline_ns))
        self.executor.spin_once(timeout_sec=0.)
        received, raw = self.pending.pop()
        array.check(len(raw)==proof['bytes'] and sha256(raw).hexdigest()==proof['cdr_sha256'],
                    'DDS 原件与源端已发布字节不同')
        self._peers()
        wire = dict(format=array.FORMAT, binding=self.binding, submitted_ns=submitted,
                    received_ns=received, proof=proof, event=sample.event,
                    payload=b64encode(zlib.compress(raw,1)).decode('ascii'),
                    encode_ns=proof['encoded_ns']-proof['started_ns'])
        remaining(deadline_ns)
        self.done += 1
        return wire

    def close(self):
        array.check(not self.closed,'预测对端已关闭')
        try:
            self._peers()
            self.executor.spin_once(timeout_sec=0.)
            array.check(not self.pending,'结束时有额外数组')
            self.sock.settimeout(3.)
            self.transport.send(self.sock,dict(stop=self.done,binding_sha256=self.fingerprint))
            receipt = self.transport.receive(self.sock)
            array.check(set(receipt)=={'stopped','binding_sha256','stopped_ns'}
                        and receipt['stopped']==self.done and receipt['binding_sha256']==self.fingerprint,
                        '发布计数或 Stop 回执不完整')
            status = self.child.wait(timeout=3.)
            array.check(status==0, '发布进程未正常退出')
            return dict(binding=self.binding,start_ns=self.start,ready_ns=self.ready,
                        stop=receipt,exit_code=status,exited_ns=monotonic_ns())
        finally:
            self._release()

    def _release(self):
        self.closed = True
        try:
            if self.sock is not None:
                self.sock.close()
            if self.child is not None and self.child.poll() is None:
                # Only the child created for this reset, never a discovered PID.
                try:
                    self.child.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    self.child.terminate()
                    try:
                        self.child.wait(timeout=1.)
                    except subprocess.TimeoutExpired:
                        self.child.kill()
                        self.child.wait(timeout=2.)
        finally:
            if self.executor is not None:
                self.executor.shutdown()
            if self.node is not None:
                self.node.destroy_node()
            if self.ros is not None and self.ros.ok():
                self.ros.shutdown()
