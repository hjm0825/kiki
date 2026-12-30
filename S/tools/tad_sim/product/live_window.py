"""Clock and provenance of committed, interactive S frames. No playback grants."""
from collections import deque
from copy import deepcopy
import threading
import time

from .contract import current, ensure, stamp


def clock(packet):
    frame = packet.get('frame') or {}
    source = (frame.get('resources') or {}).get('wall_ns')
    return source if type(source) is int and source > 0 else None


def binding(live):
    packet = live.get('packet') or {}
    frame = packet.get('frame') or {}
    p = frame.get('p2') or {}
    context = p.get('context') or {}
    world = frame.get('world') or {}
    state = (p.get('product') or {}).get('freeze') or {}
    tick = packet.get('sample_ms')
    run_id = (live.get('run') or {}).get('run_id')
    ensure(packet.get('status') == 'ok' and not packet.get('gaps') and stamp(tick)
           and tick == frame.get('sim_ms') == frame.get('sdk_ms') == world.get('ms')
           and run_id == world.get('token') == state.get('run_id') == context.get('task')
           and stamp(context.get('epoch')) and context['epoch'] == state.get('epoch') == world.get('epoch')
           and state.get('frozen') is False and stamp(state.get('source_ms'))
           and state['source_ms'] <= tick and stamp(state.get('revision')) and state['revision'] > 0,
           '操作画面缺帧或世界回读与当前任务不一致')
    return context, p['case_id'], state['revision']


class HumanViews:
    """Keep a bounded record of what the live endpoint actually offered.

    The SDK also checks every intervening sample against its own monotonic clock.
    Re-reading a delayed SQLite commit must never restart the source clock.
    """
    def __init__(self):
        self.lock = threading.Lock()
        self.views = deque(maxlen=11)

    def offer(self, live):
        packet = live.get('packet') or {}
        product = (((packet.get('frame') or {}).get('p2') or {}).get('product') or {})
        if not product.get('operator_actions') and not product.get('freeze'):
            return
        wall = clock(packet)
        age = time.monotonic_ns() - wall if wall else -1
        packet['operator_window_ms'] = 0
        if not 0 <= age < 500_000_000:
            return
        try:
            binding(live)
        except (KeyError, ValueError):
            return
        frame = packet['frame']
        # Retain no map, trajectory, image, or external command object.
        fields = ('operator_actions', 'freeze', 'fault', 'reroute')
        p = frame['p2']
        small = dict(sim_ms=frame['sim_ms'], sdk_ms=frame['sdk_ms'], resources=dict(wall_ns=wall),
                     world={k: frame['world'][k] for k in ('ms', 'token', 'epoch')},
                     p2=dict(context=p['context'], case_id=p['case_id'],
                             product={k: product.get(k) for k in fields}))
        view = dict(run=dict(status=live['run']['status'], run_id=live['run']['run_id']),
                    packet=dict(frame=small, sample_ms=packet['sample_ms'], status='ok'))
        with self.lock:
            self.views.append(deepcopy(view))
        packet['operator_window_ms'] = (500_000_000 - age) // 1_000_000

    def check(self, body, latest):
        with self.lock:
            seen = next((v for v in reversed(self.views)
                         if v['run']['run_id'] == body['run_id'] and
                         v['packet']['sample_ms'] == body['at_ms']), None)
        ensure(seen is not None, '操作时刻不属于已下发的实况画面')
        current(body, seen)
        current(body, latest)
        ensure(binding(seen) == binding(latest), '运行上下文、场景或世界版本已变化')
        source, last = clock(seen['packet']), clock(latest['packet'])
        now = time.monotonic_ns()
        ensure(source and last and now - 500_000_000 <= source <= last <= now,
               '操作画面来源超过 500 ms 或时钟异常，请等待下一帧')
