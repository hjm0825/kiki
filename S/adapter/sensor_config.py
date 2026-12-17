"""T100 planar observation contract. Real sensors have no provider in this release."""
from copy import deepcopy
import math
from pathlib import Path
from typing import Protocol

import yaml

from .adapter_core import GridSpec


class RealProvider(Protocol):
    def sample(self, ego: str, sim_ms: int, sensor_data: bytes) -> dict:
        """Return time-stamped observations without access to the world script."""
        ...


def factory():
    path = Path(__file__).resolve().parents[1] / 'vehicle/t100-observation.yaml'
    return yaml.safe_load(path.read_text())


def number(values, key, low, high, integer=False):
    v = values.get(key)
    if (type(v) not in ((int,) if integer else (float, int)) or
            not low <= v <= high or not math.isfinite(v)):
        raise ValueError(f'感知参数 {key} 需在 {low} 至 {high} 之间' + ('且为整数' if integer else ''))
    return v


def validate(cfg):
    if not isinstance(cfg, dict) or cfg.keys() != factory().keys():
        raise ValueError('感知配置字段不完整或多余')
    if cfg['mode'] == 'real':
        raise ValueError('真实感知接口预留，尚未接入模块')
    if cfg['mode'] not in ('ideal', 'truth', 'simulated') or type(cfg['occlusion']) is not bool:
        raise ValueError('感知模式或遮挡配置无效')
    for key in ('front_m', 'rear_m', 'left_m', 'right_m'):
        number(cfg, key, 0, 1000)
    if not (cfg['front_m'] + cfg['rear_m'] and cfg['left_m'] + cfg['right_m']):
        raise ValueError('感知范围为空')
    for key in ('x_m', 'y_m'):
        number(cfg, key, -100, 100)
    number(cfg, 'yaw_deg', -180, 180)
    number(cfg, 'blind_m', 0, 1000)
    number(cfg, 'fov_deg', .01, 360)
    number(cfg, 'hz', 1, 20, True)
    number(cfg, 'seed', 0, 2**32-1, True)
    number(cfg, 'noise_m', 0, 100)
    number(cfg, 'delay_ms', 0, 60000, True)
    number(cfg, 'ttl_ms', 1, 60000, True)
    for key in ('miss_rate', 'false_rate'):
        number(cfg, key, 0, 1)
    grid = cfg['grid']
    if not isinstance(grid, dict) or grid.keys() != vars(GridSpec()).keys():
        raise ValueError('栅格配置字段不符')
    number(grid, 'resolution', .001, 10)
    for key in ('width', 'height'):
        number(grid, key, 1, 4096, True)
    for key in ('origin_x', 'origin_y'):
        number(grid, key, -40960, 40960)
    GridSpec(**grid).validate()
    if grid['width'] * grid['height'] * (1 + min(cfg['delay_ms'],cfg['ttl_ms']) * cfg['hz']/1000) > 64000000:
        raise ValueError('延迟队列超过 6400 万格，请检查分辨率、频率与延迟')
    return deepcopy(cfg)

def fault(cmd):
    if cmd.get('ego') != 'Ego_001' or cmd.get('op') != 'perception':
        raise ValueError('感知干预仅支持当前主车 Ego_001')
    keys = {'op', 'ego', 'action'}
    action = cmd.get('action')
    if action in ('interrupt', 'perturb'):
        if 'frames' in cmd:
            keys.add('frames')
            number(cmd, 'frames', 1, 1000000, True)
        if action == 'perturb':
            values = cmd.get('values')
            if not isinstance(values, dict) or not values or values.keys() - {
                    'miss_rate','noise_m','false_rate','delay_ms','seed'}:
                raise ValueError('请指定有效的感知扰动参数')
            keys.add('values')
            validate(dict(factory(),**values))
            if 'target_id' in cmd:
                number(cmd, 'target_id', 0, 2**32-1, True)
                keys.add('target_id')
                if values.keys() - {'miss_rate','seed'} or 'miss_rate' not in values:
                    raise ValueError('指定对象时仅支持漏检')
    elif action != 'recover':
        raise ValueError('未知感知干预')
    if cmd.keys() != keys:
        raise ValueError('感知干预字段不符')
    return cmd
