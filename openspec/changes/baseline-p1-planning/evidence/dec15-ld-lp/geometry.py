"""按 planning.launch.py 的 T100 字段生成最后一层 ROS 参数。"""
import math
from pathlib import Path
import yaml

spec = yaml.safe_load((Path(__file__).resolve().parents[5] / 'S/vehicle/t100.yaml').read_text())
dims = spec['dimensions']
print(yaml.safe_dump({'/local_path_planner': {'ros__parameters': {
    'vehicle.wheel_base': dims['wheelbase_m'],
    'vehicle.chassis_length': dims['length_m'],
    'vehicle.chassis_width': dims['width_m'],
    'vehicle.vehicle_width': dims['width_m'],
    'vehicle.vehicle_length': dims['length_m'],
    'control.max_steering': math.radians(spec['equivalent_front_steer_limit_deg']),
    'vehicle.base_link2back': spec['envelope_m']['rear'],
}}}))
