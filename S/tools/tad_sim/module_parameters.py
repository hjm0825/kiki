"""Release-bound ROS parameter contracts. Never execute imported launch code in the editor."""
from copy import deepcopy
import json
import math
import re

import yaml

from release_store import resolve_version

FILES = (
    'route_planner/config/route_planner_params.yaml',
    'move_base/config/move_base_params.yaml',
    'local_path_planner/config/vehicle.yaml',
    'local_path_planner/config/gridmap_generator.yaml',
    'local_path_planner/config/lidar.yaml',
    'local_path_planner/config/control.yaml',
    'local_decision/config/local_decision.yaml',
    'p1_planning/config/planning.yaml',
)
# These are declared in code and absent from the packaged YAML. Only for the
# exact P1 fingerprint. Environment and ROS QoS values are checked separately.
P1_CODE = {
    'route_map_server': {'last_map_path': '/opt/leador/maps/last_map.txt', 'map_root': '/opt/leador/maps'},
    'move_base': {'vehicle.max_steer': 0.528},
    'local_path_planner': {'trailer.trailer_width': 0.8},
    'local_decision_node': {'dynamic_decision.visualization.test_label': '',
                            'narrow_passage.trusted_road_boundary_ids': []},
    'route_planner_node': {'route_planner_node.file_path': '',
                           **{f'route_planner_node.ruler{i}': '' for i in range(1, 6)}},
}
C1_CODE = dict(lookahead_base=1.0, lookahead_time=0.8, lookahead_max=2.5, speed_kp=0.55,
               speed_ki=0.25, throttle_limit=0.45, steer_rate=1.0)


def number(label, unit, meaning, **limits):
    return dict(label=label, unit=unit, meaning=meaning, limits=limits, effect='next_start')


C1_RULES = {
    'lookahead_base': number('基础前视距离', 'm', '零速前视距离，不能超过最大前视距离', gt=0),
    'lookahead_time': number('速度前视时间', 's', '车速绝对值乘以该时间得到附加前视距离', gt=0),
    'lookahead_max': number('最大前视距离', 'm', '限制基础距离与速度附加距离之和', gt=0),
    'speed_kp': number('速度比例增益', 's/m', '速度误差的比例系数', gt=0),
    'speed_ki': number('速度积分增益', '1/m', '速度误差积分的系数', gt=0),
    'throttle_limit': number('油门上限', '1', '归一化油门指令最大值', gt=0, le=1),
    'steer_rate': number('转向变化率', '1/s', '每秒允许的归一化转向变化量', gt=0),
}
GP_RULES = {
    'route_planner.d_line': number('动态规划保持距离', 'm', '保持原线路的距离', ge=0),
    'route_planner.update_edge_dis': number('路段更新距离', 'm', '触发路段更新的距离', gt=0),
    'route_planner.angle': number('起步航向角阈值', 'rad', '起步时允许的航向角偏差', ge=0, le=math.pi),
    'route_planner.turn_angle_threshold': number('转弯角阈值', 'rad', '判定转弯的角度阈值', ge=0, le=math.pi),
    'route_planner.curve_factor': number('曲线系数', '1', '全局规划的曲线系数', ge=0),
    'route_planner_node.d_plan_speed': number('动态规划速度', 'm/s', '动态规划的参考速度', gt=0),
}


def flattened(data, prefix=''):
    for k, v in data.items():
        if isinstance(v, dict):
            yield from flattened(v, prefix+k+'.')
        else:
            yield prefix+k, v


def launch_geometry(spec):
    dims, envelope = spec['dimensions'], spec['envelope_m']
    base = dims['wheelbase_m']
    common = {'vehicle.wheel_base': base, 'vehicle.chassis_length': dims['length_m'],
              'vehicle.chassis_width': dims['width_m']}
    return {
        'move_base': {**common, 'vehicle.rear_overhang': envelope['rear'],
                      'vehicle.front_overhang': envelope['front'] - base},
        'local_path_planner': {**common, 'vehicle.vehicle_length': dims['length_m'],
                               'vehicle.vehicle_width': dims['width_m'], 'vehicle.base_link2back': envelope['rear'],
                               'control.max_steering': math.radians(spec['equivalent_front_steer_limit_deg'])},
    }


class Parameters:
    def __init__(self, identity):
        self.identity = identity
        self.values, self.sources, self.rules, self.unused = {}, {}, {}, {}

    def load(self, node, values, source):
        for name, value in flattened(values):
            key = node+'/'+name
            self.sources.setdefault(key, []).append(dict(source=source, value=value))
            self.values[key] = value

    def load_frozen(self, share, vehicle):
        planning = self.identity['role'] == 'planning'
        code = P1_CODE if planning else {'c1_control': C1_CODE}
        for node, values in code.items():
            self.load(node, values, 'code')
        for path in FILES if planning else ['c1_control/config/control.yaml']:
            for node, doc in yaml.safe_load((share/path).read_text()).items():
                self.load(node.lstrip('/'), doc['ros__parameters'], path)
        if planning:
            self.load('route_map_server', dict(continuously_pub_map=True, map_name='business',
                                               use_sim_time=True), 'launch')
            self.load('local_decision_node', dict(use_sim_time=True), 'launch')
            for node, values in launch_geometry(yaml.safe_load(vehicle.read_text())).items():
                self.load(node, values, 'launch/vehicle_spec')
            for name in ('vehicle.chassis_length', 'vehicle.chassis_width', 'vehicle.trailer_width'):
                key = 'local_path_planner/'+name
                self.unused[key] = self.sources.pop(key)
                del self.values[key]
            # The glog directory comes from this run, never from a saved scene.
            del self.values['route_planner_node/route_planner.glog_dir']
            self.rules = {'route_planner_node/'+name: rule for name, rule in GP_RULES.items()}
        else:
            self.load('c1_control', dict(use_sim_time=True), 'launch')
            self.rules = {'c1_control/'+name: rule for name, rule in C1_RULES.items()}

    def load_declared(self, share):
        package = share/self.identity['launch_package']
        declared = json.loads((package/'release.json').read_text()).get('parameters')
        if not isinstance(declared, dict) or not declared:
            raise ValueError('该版本未声明有效启动参数，无法核对运行配置')
        for key, spec in declared.items():
            if not re.fullmatch(r'[A-Za-z_]\w*/[A-Za-z_]\w*(?:\.\w+)*', key) or not isinstance(spec, dict):
                raise ValueError(f'无效的节点或参数 {key}')
            node, name = key.split('/')
            if not isinstance(spec.get('value'), (bool, int, float, str, list)):
                raise ValueError(f'{key} 缺少有效默认值')
            self.load(node, {name: spec['value']}, 'release.json')
            if 'rule' in spec:
                rule = spec['rule']
                if (not isinstance(rule, dict) or not isinstance(rule.get('limits'), dict)
                        or rule['limits'].keys() - {'ge', 'gt', 'le', 'lt'}
                        or not all(type(v) in (int, float) and math.isfinite(v) for v in rule['limits'].values())
                        or not all(isinstance(rule.get(k), str) and rule[k].strip() for k in ('label','unit','meaning'))
                        or rule.get('effect') not in ('next_start', 'immediate', 'conditional')
                        or rule['effect'] == 'conditional' and not rule.get('condition')):
                    raise ValueError(f'{key} 的参数声明不完整')
                self.rules[key] = rule

    def describe(self):
        return dict(identity=self.identity, values=self.values, rules=self.rules,
                    sources=self.sources, unused=self.unused)

    def validate(self, values):
        extra = self.values.keys() ^ values.keys()
        if extra:
            raise ValueError('缺失或未知参数 '+', '.join(sorted(extra)))
        result = deepcopy(values)
        for key, value in values.items():
            default = self.values[key]
            if type(default) is float and type(value) is int:
                try:
                    value = result[key] = float(value)
                except OverflowError as exc:
                    raise ValueError(f'{key} 超出浮点范围') from exc
            if type(default) is not type(value) or type(value) is float and not math.isfinite(value):
                raise ValueError(f'{key} 类型错误或不是有限值')
            if key not in self.rules:
                if json.dumps(value) != json.dumps(default):
                    raise ValueError(f'{key} 只读，未声明可调范围')
                continue
            if type(value) not in (float, int, bool, str):
                raise ValueError(f'{key} 不支持此参数类型')
            for op, bound in self.rules[key]['limits'].items():
                if type(value) not in (float, int) or not {'ge': value >= bound, 'gt': value > bound,
                                                           'lt': value < bound, 'le': value <= bound}[op]:
                    raise ValueError(f'{key} 超出允许范围 {op} {bound}')
        if self.identity['version'] == 'C1.0.0' and result['c1_control/lookahead_base'] > result['c1_control/lookahead_max']:
            raise ValueError('基础前视距离 lookahead_base 超过最大前视距离 lookahead_max')
        return result

    def compare(self, source):
        if source.identity['role'] != self.identity['role']:
            raise ValueError('只能比较同一类别的算法')
        a, b = source.values, self.values
        common = sorted(a.keys() & b.keys())
        compatible = [k for k in common if k in self.rules and k in source.rules
                      and type(a[k]) is type(b[k]) and all(self.rules[k][f] == source.rules[k][f]
                      for f in ('unit', 'meaning', 'limits'))]
        return dict(added=sorted(b.keys()-a.keys()), removed=sorted(a.keys()-b.keys()),
                    changed=[k for k in common if type(a[k]) is not type(b[k]) or a[k] != b[k]
                             or self.rules.get(k) != source.rules.get(k)],
                    incompatible=[k for k in common if k not in compatible], compatible=compatible)

    def inherit(self, source, values, keys):
        allowed = self.compare(source)['compatible']
        if not isinstance(keys, list) or any(k not in allowed for k in keys):
            raise ValueError('所选参数不可继承')
        original = source.validate(values)
        return {k: original[k] for k in keys}


def parameters(store, vehicle, version):
    entry = Parameters(resolve_version(store, version))
    share = store/entry.identity['registration']/'install/share'
    if entry.identity['frozen']:
        entry.load_frozen(share, vehicle)
    else:
        entry.load_declared(share)
    entry.validate(entry.values)
    return entry


def tuning_allowed(manifest):
    return (manifest.get('mode') == 'manual' and not manifest.get('baseline_id')
            and not manifest.get('batch_id') and not manifest.get('baseline'))


def tuning_target(binding, change, current=None):
    if (not isinstance(change, dict) or set(change) != {'role','version','key','value'}
            or change['role'] not in ('planning','control') or not isinstance(change['key'], str)):
        raise ValueError('请指定模块、版本、参数名和目标值')
    role, key = change['role'], change['key']
    member = binding[role]
    if member['identity']['version'] != change['version']:
        raise ValueError('调参版本与本次发车不一致')
    entry = Parameters(member['identity'])
    entry.values = member['values']
    entry.rules = member['rules']
    if key not in entry.rules:
        raise ValueError('参数只读或未声明')
    values = {**entry.values, **(current or {}), key: change['value']}
    return entry.rules[key], entry.validate(values)[key]
