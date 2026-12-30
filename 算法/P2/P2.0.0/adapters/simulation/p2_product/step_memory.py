"""Bound cyclic collection pauses in a private S SDK process.

Reference counting and generational collection remain active. Full cyclic
scans also run at reset and shutdown. Never subtract collection time from
callback timings, service intervals or resource samples.
"""
import gc
import time


class MemoryWindow:
    def __init__(self):
        self.original=gc.get_threshold()
        self.events=[]
        self.begin=None
        self.active=False

    def _observe(self,phase,info):
        if phase=='start':
            self.begin=time.monotonic_ns()
        elif self.begin is not None:
            self.events.append(dict(generation=info['generation'],start_ns=self.begin,
                                    end_ns=time.monotonic_ns(),collected=info['collected'],
                                    uncollectable=info['uncollectable']))
            self.begin=None

    def start(self):
        if self.active or not gc.isenabled():
            raise RuntimeError('进程回收窗口重复或已关闭')
        gc.collect()
        gc.set_threshold(5500,40,20000)
        self.current=gc.get_threshold()
        gc.callbacks.append(self._observe)
        self.active=True

    def finish(self):
        if not self.active: return None
        self.active=False
        gc.callbacks.remove(self._observe)
        gc.set_threshold(*self.original)
        return dict(original=self.original,active=self.current,events=self.events,
                    reclaimed_after_steps=gc.collect())
