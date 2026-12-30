"""Linux monotonic one-shot timer receipts for the simulation SDK world step."""
import ctypes as c
import errno
import fcntl
import os
from pathlib import Path
import select
import sys
import threading
import time


BUDGET_NS=50_000_000
OUTER_BUDGET_NS=60_000_000_000
_NS=1_000_000_000
_TFD_TIMER_ABSTIME=1
_libc=c.CDLL(None,use_errno=True)


def clock_identity():
    """Read the actual process time namespace. Never assume equal offsets."""
    rows=[line.split() for line in Path('/proc/self/timens_offsets').read_text().splitlines()]
    [(kind,seconds,nanos)]=[entry for entry in rows if entry and entry[0]=='monotonic']
    return dict(kind='CLOCK_MONOTONIC',namespace=os.readlink('/proc/self/ns/time'),
                resolution_ns=round(time.clock_getres(time.CLOCK_MONOTONIC)*_NS),
                offset_ns=int(seconds)*_NS+int(nanos))


class _Timespec(c.Structure):
    _fields_=[('sec',c.c_long),('nsec',c.c_long)]

    def ns(self):
        if self.sec<0 or not 0<=self.nsec<_NS:
            raise _Invalid('invalid_kernel_time')
        return self.sec*_NS+self.nsec


class _Timer(c.Structure):
    _fields_=[('interval',_Timespec),('value',_Timespec)]


_libc.timerfd_create.argtypes=[c.c_int,c.c_int]
_libc.timerfd_settime.argtypes=[c.c_int,c.c_int,c.POINTER(_Timer),c.POINTER(_Timer)]
_libc.timerfd_gettime.argtypes=[c.c_int,c.POINTER(_Timer)]


class _Invalid(Exception):
    pass


def _call(function,*args):
    result=function(*args)
    if result<0:
        error=c.get_errno()
        raise OSError(error,os.strerror(error))
    return result


def _clock():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC)


def _set(fd,deadline_ns):
    spec=_Timer()
    spec.value.sec,spec.value.nsec=divmod(deadline_ns,_NS)
    previous=_Timer()
    _call(_libc.timerfd_settime,fd,_TFD_TIMER_ABSTIME if deadline_ns else 0,
          c.byref(spec),c.byref(previous))
    if previous.interval.ns():
        raise _Invalid('unexpected_periodic_timer')
    return previous.value.ns()


def _check(fd,idle):
    if not fcntl.fcntl(fd,fcntl.F_GETFL)&os.O_NONBLOCK:
        raise _Invalid('nonblocking_flag_lost')
    if not fcntl.fcntl(fd,fcntl.F_GETFD)&fcntl.FD_CLOEXEC:
        raise _Invalid('cloexec_flag_lost')
    if idle:
        state=_Timer()
        _call(_libc.timerfd_gettime,fd,c.byref(state))
        poll=select.poll()
        poll.register(fd,select.POLLIN)
        # A one-shot with an unread expiration also reports zero time left.
        if state.value.ns() or state.interval.ns() or poll.poll(0):
            raise _Invalid('timer_not_idle')


def _read(fd,row):
    row['read_before_ns']=_clock()
    row['read_status']='error'
    try:
        data=os.read(fd,8)
    except BlockingIOError as exc:
        if exc.errno!=errno.EAGAIN:
            raise
        row['read_status']='would_block'
    else:
        if len(data)!=8:
            row['read_status']='short_read'
            raise _Invalid('invalid_counter_read')
        row['read_status']='count'
        row['expirations']=int.from_bytes(data,sys.byteorder)
        if row['expirations']!=1:
            raise _Invalid('unexpected_expirations')
    finally:
        row['read_after_ns']=_clock()


def _resolve(row):
    # Clock bounds can only invalidate a receipt. A duration cannot supply one.
    stamps=[row[k] for k in ('arm_ns','arm_done_ns','read_before_ns','read_after_ns',
                             'disarm_before_ns','disarm_after_ns')]
    if stamps[0]<=0 or stamps!=sorted(stamps):
        raise _Invalid('clock_order')
    remaining=row['remaining_ns']
    deadline=row['deadline_ns']
    if row['read_status']=='count' and row['expirations']==1:
        if remaining!=0 or row['read_after_ns']<deadline:
            raise _Invalid('inconsistent_expiration')
        return True,'timerfd_expired'
    if row['read_status']!='would_block' or row['expirations'] is not None:
        raise _Invalid('unproven_read')
    if remaining==0:
        # Expiration between read and settime can be cleared by the disarm.
        raise _Invalid('expiry_race_unproven')
    if remaining<=0 or not row['disarm_before_ns']<=deadline-remaining<=row['disarm_after_ns']:
        raise _Invalid('inconsistent_remaining')
    return False,'disarmed_with_remaining'


class StepDeadline:
    """Reuse one private fd. Never retry a lost observation or synthesize a count."""
    def __init__(self,duration_ns=BUDGET_NS):
        if type(duration_ns) is not int:
            raise TypeError('step deadline must be integer nanoseconds')
        if duration_ns not in (BUDGET_NS,OUTER_BUDGET_NS):
            raise ValueError('unsupported step deadline')
        self._duration_ns=duration_ns
        self._lock=threading.Lock()
        self._fd=None
        self._active=None
        self._closed=False

    def _release(self):
        fd,self._fd=self._fd,None
        if fd is not None:
            os.close(fd)

    def _fail(self,row,phase,exc):
        row.update(timeout=None,reason=str(exc) if isinstance(exc,_Invalid) else phase+'_error')
        if isinstance(exc,OSError):
            row['errno']=exc.errno
        try:
            self._release()
        except OSError as close_error:
            row['close_errno']=close_error.errno

    def arm(self):
        with self._lock:
            if self._closed or self._active is not None:
                raise RuntimeError('step deadline closed or already active')
            self._active=row=dict(arm_ns=None,deadline_ns=None,arm_done_ns=None,
                                  read_before_ns=None,read_after_ns=None,read_status=None,
                                  disarm_before_ns=None,disarm_after_ns=None,
                                  remaining_ns=None,expirations=None,timeout=None,reason=None)
            try:
                row['arm_ns']=_clock()
                row['deadline_ns']=row['arm_ns']+self._duration_ns
                if self._fd is None:
                    self._fd=_call(_libc.timerfd_create,time.CLOCK_MONOTONIC,os.O_NONBLOCK|os.O_CLOEXEC)
                _check(self._fd,idle=True)
                previous=_set(self._fd,row['deadline_ns'])
                row['arm_done_ns']=_clock()
                if previous:
                    raise _Invalid('previous_deadline_active')
            except (OSError,_Invalid) as exc:
                self._fail(row,'arm',exc)

    @property
    def active_deadline_ns(self):
        # Reuse this same SDK timer. Never give a nested wait a fresh step.
        with self._lock:
            if self._closed or self._active is None or self._active['reason'] is not None:
                raise RuntimeError('no verified active SDK deadline')
            return self._active['deadline_ns']

    def finish(self):
        with self._lock:
            if self._active is None:
                raise RuntimeError('no active step deadline')
            row,self._active=self._active,None
            if row['reason'] is not None:
                return row
            phase='read'
            try:
                _check(self._fd,idle=False)
                _read(self._fd,row)
                phase='disarm'
                row['disarm_before_ns']=_clock()
                try:
                    # timerfd_settime returns the previous value in the same syscall.
                    row['remaining_ns']=_set(self._fd,0)
                finally:
                    row['disarm_after_ns']=_clock()
                phase='verify'
                _check(self._fd,idle=True)
                row['timeout'],row['reason']=_resolve(row)
            except (OSError,_Invalid) as exc:
                self._fail(row,phase,exc)
            return row

    def close(self):
        with self._lock:
            self._closed=True
            row,self._active=self._active,None
            if row is not None:
                self._fail(row,'close',_Invalid(row['reason'] or 'closed_while_active'))
                return row
            self._release()
