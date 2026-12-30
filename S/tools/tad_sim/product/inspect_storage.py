"""Short, private storage check before the edited-controller native smoke run.

This check is separate from the assessment and never writes a measured frame.
The two durable streams each sync a block and a database commit. File writes
below exercise sync latency, without predicting future disk pressure.
"""
import os
from tempfile import TemporaryFile
import time

from .contract import ensure


STEP_NS = 50_000_000
HZ = 1_000_000_000 // STEP_NS


def observe(sample, *, maximum=HZ*10):
    costs = []
    streak = 0
    for _ in range(maximum):
        ns = sample()
        ensure(type(ns) is int and ns > 0, '无法取得同步写入耗时')
        costs.append(ns)
        streak = streak + 1 if ns < STEP_NS else 0
        if streak == HZ:
            break
    return dict(step_ns=STEP_NS, syncs_per_tick=4, sample_ns=costs, ready=streak==HZ,
                consecutive=streak, required=HZ, scope='preflight-only')


def check_storage(work, captures):
    """Use only a private temporary file on the same filesystem as the recording."""
    ensure(work.name.startswith('p2-workbench-') and work.resolve(strict=True)==work
           and work.stat().st_uid==os.geteuid() and not work.stat().st_mode & 0o077
           and work.stat().st_dev==captures.stat().st_dev,'不能核对本机录制文件系统')
    with TemporaryFile(dir=work) as scratch:
        fd = scratch.fileno()
        block = os.urandom(16384)
        def sample():
            start = time.monotonic_ns()
            for _ in range(4):
                ensure(os.write(fd,block)==len(block), '同步写入检查不完整')
                os.fsync(fd)
            elapsed = time.monotonic_ns()-start
            # Do not issue storage probes faster than the actual SDK cadence.
            if elapsed < STEP_NS:
                time.sleep((STEP_NS-elapsed)/1e9)
            return elapsed
        return observe(sample)
