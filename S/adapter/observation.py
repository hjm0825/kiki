"""Simulation-clock captures. Keep delayed samples in their original pose and time."""
from dataclasses import dataclass
import math
import random

from .adapter_core import Pose2D
from .sensor_config import validate, fault
from .weather import degrade
from .visibility import View, world_point


@dataclass
class Sample:
    ms: int
    due: int
    expires: int
    pose: Pose2D
    objects: list
    polygons: list
    cloud: list
    grid: bytes
    event: str | None


class Sensor:
    def __init__(self, config):
        self.config = validate(config)
        self.view = View(config)
        self.weather = None
        self.range_ratio = 1.
        self.mode = config['mode']
        self.pending = []
        self.latest = None
        self.start = None
        self.index = -1
        self.override = None
        self.transitions = []
        self.flushed = []
        self.recovery = None

    def apply(self, ms, event, cmd):
        fault(cmd)
        action = cmd['action']
        if action == 'perturb':
            try:
                validate(dict(self.config, **cmd['values']))
            except ValueError as exc:
                return str(exc)
        if action == 'interrupt':
            self.flushed.extend(dict(ms=s.ms,reason=action) for s in self.pending)
            self.pending.clear()
            self.latest = None
            self.recovery = None
        if action == 'recover' or self.override and self.override['command']['action']=='interrupt' and action!='interrupt':
            self.recovery = ms
        self.override = None if action=='recover' else dict(event=event,command=cmd,
            effective_ms=ms,remaining=cmd.get('frames'))
        self.transitions.append(dict(event=event,action=action,effective_ms=ms,
                                     seed=cmd.get('values',{}).get('seed',self.config['seed'])))
        return ''

    def capture(self, ms, pose, traffic, cfg, log):
        ratio = self.weather['range_ratio'] if self.weather else 1.
        base = degrade(self.config,self.weather)
        cfg = degrade(cfg,self.weather)
        if ratio!=self.range_ratio:
            self.view = View(cfg)
            self.range_ratio = ratio
        missed, offsets = [], {}
        target = self.override['command'].get('target_id') if self.override else None
        def perturb(key):
            params = cfg if target is None or key==target else base
            if params['mode'] != 'simulated':
                return (0, 0)
            rng = random.Random(f"{params['seed']}/{ms}/{key}")
            if rng.random() < params['miss_rate']:
                missed.append(key)
                return None
            if params['noise_m']:
                offsets[str(key)] = [rng.gauss(0, params['noise_m']) for _ in range(2)]
                return offsets[str(key)]
            return (0, 0)

        simulated = cfg['mode'] == 'simulated'
        objects, polygons, cloud, grid = self.view.observe(pose, traffic, perturb if simulated else None)
        false = []
        if simulated:
            seed = self.config['seed'] if target is not None else cfg['seed']
            rng = random.Random(f"{seed}/{ms}/false")
            if rng.random() < cfg['false_rate']:
                # Reserved zero in the temporary vehicle namespace.
                sensor = Pose2D(*world_point(self.view.origin, pose), pose.yaw+math.radians(cfg['yaw_deg']))
                x, y = world_point((rng.uniform(-cfg['rear_m'], cfg['front_m']), 0.), sensor)
                fake = dict(id=3 << 30, kind='vehicle', x=x, y=y, yaw=sensor.yaw,
                            length=1., width=1., height=1., speed=0.)
                targets, pieces, points, _ = self.view.observe(pose, [fake])
                if targets:
                    import numpy as np
                    from .visibility import paint
                    data = np.frombuffer(grid, dtype=np.int8).copy().reshape(self.view.empty.shape)
                    for piece in pieces:
                        paint(data, self.view.grid, piece, 100)
                    grid = data.tobytes()
                    false.append(fake['id'])
                    objects.extend(targets)
                    polygons.extend(pieces)
                    cloud.extend(points)
        delay = cfg['delay_ms'] if simulated else 0
        sample = Sample(ms, ms+delay, ms+cfg['ttl_ms'], pose, objects, polygons, cloud, grid,
                        self.override['event'] if self.override else None)
        log['capture'] = dict(ms=ms, due_ms=sample.due, expires_ms=sample.expires, missed=missed,
                              offsets_m=offsets, false_ids=false, ids=[o['id'] for o in objects])
        if self.weather:
            log['capture']['weather'] = dict(self.weather,front_m=cfg['front_m'],
                                              combined_noise_m=cfg['noise_m'],combined_miss_rate=cfg['miss_rate'])
        self.pending.append(sample)

    def step(self, ms, state, traffic):
        if self.start is None:
            self.start = ms
        if self.override and self.override['remaining']==0:
            self.apply(ms, self.override['event'], dict(op='perception',ego='Ego_001',action='recover'))
        cfg = self.config
        if self.override and self.override['command']['action']=='perturb':
            defaults = {} if self.mode=='simulated' else dict(noise_m=0,miss_rate=0,false_rate=0,delay_ms=0)
            cfg = {**cfg,**defaults,**self.override['command']['values'],'mode':'simulated'}
        log = dict(mode=self.mode, seed=cfg['seed'], discarded=self.flushed, delivered_ms=None, capture=None,
                   transitions=self.transitions, override=dict(self.override) if self.override else None)
        self.transitions, self.flushed = [], []
        index = (ms-self.start)*cfg['hz']//1000
        interrupted = self.override and self.override['command']['action']=='interrupt'
        if index > self.index:
            self.index = index
            if not interrupted:
                self.capture(ms, Pose2D(state.x, state.y, state.yaw), traffic, cfg, log)
            if self.override and self.override['remaining'] is not None:
                self.override['remaining'] -= 1
        if interrupted:
            log['state'] = 'interrupted'
            return None, log
        delivery = None
        for sample in self.pending[:]:
            if sample.due > ms and ms <= sample.expires:
                continue
            self.pending.remove(sample)
            if ms > sample.expires or self.latest and sample.ms <= self.latest.ms:
                reason = 'expired' if ms > sample.expires else 'late'
                log['discarded'].append(dict(ms=sample.ms, reason=reason))
                continue
            if delivery:
                log['discarded'].append(dict(ms=delivery.ms, reason='superseded'))
            delivery = self.latest = sample
        if delivery:
            log.update(delivered_ms=ms, sample_ms=delivery.ms, expires_ms=delivery.expires,
                       sample_event=delivery.event,
                       pose=vars(delivery.pose), objects=delivery.objects, source='S',
                       state='observed' if delivery.objects else 'empty')
            if self.recovery is not None and delivery.ms >= self.recovery:
                log.update(recovery_ms=self.recovery, recovered_delivery_ms=ms)
                self.recovery = None
        else:
            log['state'] = ('expired' if (self.latest and ms > self.latest.expires or
                                          any(s['reason']=='expired' for s in log['discarded'])) else
                            'pending' if self.pending else 'between_samples')
        return delivery, log
