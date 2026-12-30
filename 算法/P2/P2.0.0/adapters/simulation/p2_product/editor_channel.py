"""Single-use editor handoff before the engineering world protocol takes over stdin."""
from contextlib import contextmanager
import hashlib
import json
import os
import select
import socket
import stat
import struct
import time
import uuid

from .edited import digest, require
from .editor_origin import MAX_SOURCE, challenge, encoded, receipt, token, validate

_PACKET = 16384
_TIMEOUT = 20.


def _local(peer):
    require(peer.getsockopt(socket.SOL_SOCKET, socket.SO_DOMAIN) == socket.AF_UNIX and
            peer.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_SEQPACKET and
            not peer.getsockname() and not peer.getpeername(), '需要工作台的本次本机专用连接')


def require_parent():
    """Check the launching process before unshare changes the PID namespace."""
    require(stat.S_ISSOCK(os.fstat(0).st_mode), '工程参数只接受工作台的一次性发车请求')
    with socket.fromfd(0, socket.AF_UNIX, socket.SOCK_SEQPACKET) as peer:
        _local(peer)
        credentials = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('iII'))
        pid, uid, _ = struct.unpack('iII', credentials)
        require(pid == os.getppid() and uid == os.geteuid(), '工作台连接并非来自本次直接启动者')


class _Exchange:
    def __init__(self, peer, timeout):
        self.peer = peer
        self.end = time.monotonic() + timeout

    def remaining(self):
        left = self.end - time.monotonic()
        require(left > 0, '工作台来源交接超时')
        self.peer.settimeout(left)

    def send(self, data):
        self.remaining()
        require(0 < len(data) <= _PACKET and self.peer.send(data) == len(data), '交接原件发送不完整')

    def read(self):
        self.remaining()
        data = self.peer.recv(_PACKET+1)
        require(0 < len(data) <= _PACKET, '工作台来源连接中断或帧超长')
        return data

    def obj(self):
        raw = self.read()
        obj = json.loads(raw)
        require(type(obj) is dict and encoded(obj) == raw, '交接字段重复或编码有误')
        return obj

    def empty(self):
        self.remaining()
        require(not select.select([self.peer], [], [], 0)[0], '交接重复、连接中断或混入其他操作')


@contextmanager
def _exchange(peer, timeout):
    _local(peer)
    previous = peer.gettimeout()
    try:
        yield _Exchange(peer, timeout)
    except TimeoutError as exc:
        raise ValueError('工作台来源交接超时') from exc
    finally:
        # socket.fromfd duplicates a file description shared with world_control.
        peer.settimeout(previous)


def grant(peer, campaign, expected, request_id, source, *, timeout=_TIMEOUT):
    """Desktop end. Only called once for a consumed, rechecked Start request."""
    require(token(request_id) and type(source) is dict and
            set(source) == {'ref','config','scene_b64','record'}, '未取得本次私库原件')
    with _exchange(peer, timeout) as wire:
        ask = wire.obj()
        require(ask == challenge(campaign, ask['run_id'], expected['module_profile'],
                                 expected['case_sha256']), '非本次场景、配置或工程批次的交接请求')
        wire.empty()
        original = dict(source, request_id=request_id, challenge=ask)
        raw = encoded(original)
        require(len(raw) <= MAX_SOURCE, '工作台来源原件超长')
        proof = receipt(original)
        wire.send(encoded(dict(length=len(raw), sha256=proof['origin_sha256'])))
        for offset in range(0, len(raw), _PACKET):
            wire.send(raw[offset:offset+_PACKET])
        require(wire.obj() == dict(checked=digest(proof)), '工程运行未确认本次来源原件')
        wire.empty()
        wire.send(encoded(dict(commit=digest(proof))))
        return proof


def acquire(peer, campaign, case, versions, *, timeout=_TIMEOUT):
    """Runner end. A new run ID is the challenge, never supplied by a CLI argument."""
    with _exchange(peer, timeout) as wire:
        ask = challenge(campaign, uuid.uuid4().hex, case['module_profile'], case['case_sha256'])
        wire.empty()
        wire.send(encoded(ask))
        head = wire.obj()
        require(set(head) == {'length','sha256'} and type(head['length']) is int and
                0 < head['length'] <= MAX_SOURCE, '交接原件大小无效')
        raw = bytearray()
        while len(raw) < head['length']:
            part = wire.read()
            require(len(part) == min(_PACKET, head['length']-len(raw)), '交接原件残缺或超长')
            raw.extend(part)
        require(hashlib.sha256(raw).hexdigest() == head['sha256'], '交接原件摘要错误')
        origin = json.loads(raw)
        require(encoded(origin) == raw, '来源原件不是规范编码')
        proof = validate(origin, ask, case, versions)
        wire.empty()
        wire.send(encoded(dict(checked=digest(proof))))
        require(wire.obj() == dict(commit=digest(proof)), '缺少本次工作台发车确认')
        wire.empty()
        return origin, proof


def receive(campaign, case, versions):
    require(stat.S_ISSOCK(os.fstat(0).st_mode), '录制不能复用历史工作台来源')
    with socket.fromfd(0, socket.AF_UNIX, socket.SOCK_SEQPACKET) as peer:
        return acquire(peer, campaign, case, versions)
