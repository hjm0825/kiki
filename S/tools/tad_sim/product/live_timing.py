"""Bounded desktop timing diagnostics, outside the driving and archive threads."""
from collections import deque
import json
import threading
from time import monotonic_ns

from P2.tools.viewer import BrowseHandler
from .live_window import clock


class LiveTiming:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = deque(maxlen=4096)
        self.total = 0

    def record(self, item):
        with self.lock:
            self.total += 1
            self.rows.append(item)

    def save(self, work):
        with self.lock:
            data = dict(clock='time.monotonic_ns', total=self.total,
                        dropped=self.total-len(self.rows), rows=list(self.rows))
        with (work/'live-service.json').open('x') as out:
            json.dump(data, out, allow_nan=False)


class LiveHandler(BrowseHandler):
    observation = None

    def do_GET(self):
        if self.path != '/api/p2/live':
            return super().do_GET()
        self.observation = dict(start_ns=monotonic_ns())
        try:
            super().do_GET()
        finally:
            self.observation['end_ns'] = monotonic_ns()
            self.server.live_timing.record(self.observation)
            self.observation = None

    def reply(self, code, obj):
        if self.observation is not None:
            packet = obj.get('packet') or {}
            self.observation.update(ready_ns=monotonic_ns(), code=code,
                run_id=(obj.get('run') or {}).get('run_id'), sim_ms=packet.get('sample_ms'),
                frame_ns=clock(packet), operator_window_ms=packet.get('operator_window_ms'))
        return super().reply(code, obj)

    def log_message(self, fmt, *args):
        if self.observation is None:
            return super().log_message(fmt, *args)
        self.observation['log_start_ns'] = monotonic_ns()
        try:
            return super().log_message(fmt, *args)
        finally:
            self.observation['log_end_ns'] = monotonic_ns()
