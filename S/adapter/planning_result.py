"""Read the fields used by the S trajectory join without building thousands of poses."""
import struct
from types import SimpleNamespace


FIELDS = dict(header='std_msgs/Header', result_stage='uint8', goal_reached='boolean',
              error_code='int32', plan_status='int32', plan_speed='double',
              local_path='nav_msgs/Path', vehicle_point_index='int32', obstacle_index='int32',
              obstacle_distance='double', is_bypass='boolean', compute_result_valid='boolean',
              compute_success='boolean', compute_stamp='builtin_interfaces/Time', compute_sequence='uint64')
MAP = b'\x04\x00\x00\x00map\x00'


def summary(raw, cls):
    """Only the pinned little-endian CDR1 layout. None requests full ROS decoding."""
    if (len(raw) < 180 or raw[:4] != b'\x00\x01\x00\x00'
            or tuple(cls.get_fields_and_field_types().items()) != tuple(FIELDS.items())):
        return None
    # CDR alignment starts after encapsulation. Both frame IDs must be "map".
    data = memoryview(raw)[4:]
    if data[8:16] != MAP or data[48:56] != MAP:
        return None
    count, = struct.unpack_from('<I', data, 56)
    # First PoseStamped starts at 60, with 4 bytes of padding before its
    # doubles. Each subsequent pose has a 16-byte header and seven doubles.
    tail = 64 + 72 * count
    if not count or len(data) != tail + 40 or data[68:76] != MAP:
        return None
    if any(data[i:i+8] != MAP for i in range(144, tail, 72)):
        return None
    sec, ns = struct.unpack_from('<iI', data)
    error, status = struct.unpack_from('<ii', data, 20)
    index, distance, valid, success, cs, cn = struct.unpack_from('<idx??xiI', data, tail + 4)
    return SimpleNamespace(
        header=SimpleNamespace(stamp=SimpleNamespace(sec=sec, nanosec=ns)),
        result_stage=data[16], error_code=error, plan_status=status,
        obstacle_index=index, obstacle_distance=distance, compute_result_valid=valid,
        compute_success=success, compute_stamp=SimpleNamespace(sec=cs, nanosec=cn))
