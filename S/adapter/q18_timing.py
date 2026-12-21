"""Q18 首测。所有时间均来自 SDK 仿真毫秒，暂停期间没有新步。"""
import math

START_SPEED_MPS = .05


def stop_receipt(manifest, frame):
    """仅在手动首测已提示总时限后，由停止请求方保存当时可见的帧号。"""
    if (manifest.get('mode')!='platform_check' or not manifest.get('q18')
            or manifest['q18'].get('batch') or manifest.get('recording')!='locked'
            or not frame or frame.get('arrived') or frame.get('failed')):
        return None
    timing=frame['q18']
    due=timing['timeouts'].get('total_ms')
    if (due is None or timing['batch'] or due>frame['sdk_ms']
            or due!=timing['dispatch_ms']+manifest['q18']['timing']['total_ms']):
        return None
    return dict(request_id=manifest['request_id'],requested_ms=frame['sdk_ms'],total_ms=due)


def settings(start_ms=10_000, total_ms=180_000):
    if any(type(t) is not int or t <= 0 or t % 50 for t in (start_ms, total_ms)) or total_ms < start_ms:
        raise ValueError('起步和任务时限须为正的 50 ms 倍数，且总时限不得短于起步时限')
    return dict(start_ms=start_ms, total_ms=total_ms)


def clearance_event(barrier, *, approach_m=25., speed_mps=.05, confirm_ms=1000, wait_ms=5000):
    trigger = dict(type='state', value=speed_mps, hold_ms=confirm_ms,
                   clearance=dict(barrier=barrier, approach_m=approach_m, wait_ms=wait_ms))
    validate_clearance(trigger)
    action = dict(command=dict(op='remove', id=barrier['id']))
    return dict(q18_clear=dict(condition=trigger, actions=dict(remove=action)))


def validate_clearance(c):
    from .editable_world import validate
    config = c['clearance']
    if (set(c) != {'type','value','hold_ms','clearance'} or c['type'] != 'state'
            or not isinstance(config, dict) or set(config) != {'approach_m','wait_ms','barrier'}):
        raise ValueError('清障需要主车停稳、接近距离和等待时间')
    add = validate(config['barrier'])
    if add['op'] != 'add' or 'kind' in add:
        raise ValueError('清障须指定初始路障')
    if (any(type(t) is not int or t <= 0 or t % 50 for t in (config['wait_ms'], c['hold_ms']))
            or any(type(v) not in (int,float) or not math.isfinite(v) or v <= 0
                   for v in (config['approach_m'], c['value']))):
        raise ValueError('清障阈值须为正数，时长须为正的 50 ms 倍数')


def clearance_tick(previous, ms, dispatch_ms, actors, c):
    """独立核对目标代次、纵向近端及横向范围。命中后保留原计时供回查。"""
    from .editable_world import object_id, POSE, SIZE
    cfg = c['clearance']
    source, ego = cfg['barrier'], actors['ego']
    obj = actors.get(object_id(source))
    valid = bool(obj and obj.get('source') == 'S' and obj.get('created_ms') == 0
                 and all(obj.get(k) == source[k] for k in POSE+SIZE))
    dx, dy = source['x'] - ego['x'], source['y'] - ego['y']
    cos, sin = math.cos(source['yaw']), math.sin(source['yaw'])
    forward = dx*cos + dy*sin - source['length']/2
    lateral = dy*cos - dx*sin
    near = valid and 0 <= forward <= cfg['approach_m'] and abs(lateral) <= source['width']/2
    prior = previous or {}
    if prior.get('trigger_ms') is not None:
        return dict(prior, target_valid=valid, near=near, forward_m=forward, lateral_m=lateral)
    started = prior.get('started_ms')
    if started is None and dispatch_ms is not None and ms > dispatch_ms and abs(ego['speed']) > START_SPEED_MPS:
        started = ms
    low = confirmed = trigger = None
    if started is not None and near and abs(ego['speed']) <= c['value']:
        low = prior.get('low_ms')
        if low is None:
            low = ms
        if ms - low >= c['hold_ms']:
            confirmed = low + c['hold_ms']
            if ms - confirmed >= cfg['wait_ms']:
                trigger = ms
    return dict(started_ms=started, target_valid=valid, near=near, forward_m=forward,
                lateral_m=lateral, low_ms=low, confirmed_ms=confirmed, trigger_ms=trigger)


class TaskClock:
    """按首次派发计时。任务重试、控制等待和停车清障均不重开时钟。"""

    def __init__(self, manifest):
        cfg = manifest['q18']
        self.limits = settings(**cfg['timing'])
        self.batch = manifest['mode'] == 'batch' or cfg.get('batch', False)
        if type(self.batch) is not bool or manifest['mode'] not in ('platform_check', 'manual', 'batch'):
            raise ValueError('首测运行模式不匹配')
        if self.batch and (manifest['recording'] != 'locked' or not manifest['record']):
            raise ValueError('首测批量运行须锁定录制')
        self.dispatch = self.started = self.last = None
        self.timeouts = {}
        self.total_notice = None
        self.goal_low = None
        self.nav_task = self.wait_until = None

    def waits(self, frame):
        nav = frame.get('navigation', {})
        if nav.get('task') != self.nav_task:
            self.nav_task, self.wait_until = nav.get('task'), None
        waits = []
        for check in nav.get('checks', ()):
            if check['kind'] == 'timed_wait':
                self.wait_until = check['read_ms'] + check['duration_ms']
        if self.wait_until is not None and frame['sdk_ms'] < self.wait_until:
            waits.append('停车点计时')
        if (nav.get('last_check') or {}).get('kind') == 'wait':
            waits.append('等待区域许可')
        clearance = frame.get('world', {}).get('clearances', {}).get('q18_clear', {})
        if clearance.get('confirmed_ms') is not None and clearance['trigger_ms'] is None:
            waits.append('停稳后等待清障')
        return waits

    def stopped(self, receipt, run_id, frame):
        """SDK 正常收到 stop 时核对最后一帧，超时不代表算法明确失败。"""
        due=self.timeouts.get('total_ms')
        if (not isinstance(receipt,dict) or set(receipt)!={'request_id','requested_ms','total_ms'}
                or any(type(receipt[k])!=int for k in ('requested_ms','total_ms'))
                or receipt['requested_ms']%50 or self.batch or due is None or not self.total_notice
                or self.last!=frame['sdk_ms']
                or frame['arrived'] or frame['failed'] or receipt.get('request_id')!=run_id
                or receipt.get('total_ms')!=due or not due<=receipt['requested_ms']<=self.last):
            return None
        return dict(status='timeout',arrived=False,collision=frame['collision'],
                    reason='任务总时限提示后手动停止',manual_stop=receipt,
                    algorithm_failure=frame.get('algorithm_failure'),
                    timeout=self.total_notice)

    def step(self, frame):
        ms, dispatch = frame['sdk_ms'], frame['task_start_ms']
        if self.last is not None and self.last + 50 != ms:
            raise ValueError('首测计时缺少连续仿真帧')
        self.last = ms
        if dispatch != self.dispatch:
            if self.dispatch is not None or dispatch != ms:
                raise ValueError('首测派发时刻与实测帧不符')
            self.dispatch = ms
        elapsed = ms - dispatch if dispatch is not None else None
        if elapsed and self.started is None and abs(frame['speed']) > START_SPEED_MPS:
            self.started = ms
        waits = self.waits(frame)
        notices = []
        if elapsed is not None and not (frame['arrived'] or frame['failed']):
            for kind, limit in self.limits.items():
                if kind == 'start_ms' and self.started is not None:
                    continue
                if elapsed >= limit and kind not in self.timeouts:
                    label = '起步等待超时' if kind == 'start_ms' else '任务总时限已到'
                    self.timeouts[kind] = ms
                    notices.append(dict(kind=kind, sdk_ms=ms, reason=label, batch=self.batch,
                                        business_wait=waits))
                    if kind=='total_ms':
                        self.total_notice=notices[-1]
        if frame['arrived'] and abs(frame['speed']) <= .05:
            if self.goal_low is None:
                self.goal_low = ms
        else:
            self.goal_low = None
        stable = self.goal_low + 1000 if self.goal_low is not None and ms-self.goal_low>=1000 else None
        frame['q18'] = dict(goal_low_ms=self.goal_low, goal_stable_ms=stable, dispatch_ms=dispatch, elapsed_ms=elapsed, started_ms=self.started,
                            business_wait=waits, timeouts=dict(self.timeouts), batch=self.batch,
                            algorithm_failure=frame.get('algorithm_failure'), notices=notices)
        if notices:
            frame['timeout'] = True
            if self.batch:
                return dict(status='timeout', arrived=False, collision=frame['collision'],
                            reason=notices[0]['reason'], timeout=notices[0])
