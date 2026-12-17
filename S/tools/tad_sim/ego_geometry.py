"""Validate T100 geometry across the editor, saved SIM and the native reset."""
import math
from xml.etree import ElementTree as ET

# The native editor serializes six significant digits (e.g. length=2.58744).
TOLERANCE = 1e-5
DIMENSIONS = ('height', 'length', 'width')
AXES = ('x', 'y', 'z')


def expected(spec):
    shape = spec['dimensions']
    env = spec['envelope_m']
    center = dict(x=(env['front'] - env['rear']) / 2, y=(env['left'] - env['right']) / 2,
                  z=shape['height_m'] / 2)
    dims = {k: shape[k + '_m'] for k in DIMENSIONS}
    if (not all(math.isfinite(v) and v > 0 for v in dims.values())
            or not matches(dims['length'], env['front'] + env['rear'])
            or not matches(dims['width'], env['left'] + env['right'])):
        raise ValueError('T100 车型包络和尺寸不一致')
    return dict(boundingBoxCenter=center, dimensions=dims)


def matches(actual, value):
    try:
        return abs(float(actual) - value) <= TOLERANCE
    except (TypeError, ValueError):
        return False


def differences(actual, target):
    return [dict(field=f'{group}.{key}', actual=actual.get(group, {}).get(key), expected=value)
            for group, fields in target.items() for key, value in fields.items()
            if not matches(actual.get(group, {}).get(key), value)]


def require_equal(actual, target, origin):
    delta = differences(actual, target)
    if delta:
        raise ValueError(origin + ' 与 T100 车型不一致，' + '，'.join(
            f"{d['field']} 实际 {d['actual']}，期望 {d['expected']}" for d in delta))


def scene_geometry(doc, target, *, fix=False):
    infos = doc.findall('planner/egolist/egoinfo')
    if len(infos) != 1 or infos[0].find("ego[@name='T100']") is None:
        return dict(status='other', differences=[])
    info, = infos
    if any(len(info.findall(tag)) > 1 for tag in target):
        raise ValueError('T100 包围盒字段重复')
    current = {tag: dict(info.find(tag).attrib) for tag in target if info.find(tag) is not None}
    diff = differences(current, target)
    if not diff:
        return dict(status='valid', differences=[])
    if not current:
        status = 'absent'
    elif (not differences(current, {'boundingBoxCenter': target['boundingBoxCenter']})
          and all(matches(current.get('dimensions', {}).get(key), target['boundingBoxCenter'][axis])
                  for key, axis in zip(DIMENSIONS, AXES))):
        status = 'center_as_size'
    else:
        status = 'mismatch'
    if fix:
        if status == 'mismatch':
            require_equal(current, target, '场景')
        for index, (tag, fields) in enumerate(target.items(), 1):
            node = info.find(tag)
            if node is None:
                node = ET.Element(tag)
                info.insert(index, node)
            node.attrib.update({k: str(v) for k, v in fields.items()})
    return dict(status=status, differences=diff)


def validate_scene(doc, target):
    result = scene_geometry(doc, target)
    if result['status'] != 'valid':
        fields = '、'.join(d['field'] for d in result['differences'])
        raise ValueError('场景主车与 T100 车型不一致，请另存修正副本 ' + fields)


def sdk_geometry(measurements, spec):
    # Wire-compatible subset of v1.0.0 common/message/vehicle_geometry.proto.
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
    from google.protobuf.message import DecodeError
    if len(measurements) != 1:
        raise ValueError('SDK 必须返回一台主车的测量数据')
    schema = descriptor_pb2.FileDescriptorProto(name='t100_geometry.proto', syntax='proto3')
    scalar = schema.message_type.add(name='Scalar')
    for key, num in [('wheelbase', 5), ('length', 6), ('width', 7), ('height', 8)]:
        scalar.field.add(name=key, number=num, type=1)
    vector = schema.message_type.add(name='Vector')
    for num, key in enumerate(AXES, 1):
        vector.field.add(name=key, number=num, type=1)
    point = schema.message_type.add(name='Point')
    point.field.add(name='center', number=11, type=11, type_name='.Vector')
    car = schema.message_type.add(name='Car')
    car.field.add(name='reference', number=1, type=5)
    car.field.add(name='scalar', number=2, type=11, type_name='.Scalar')
    car.field.add(name='point', number=3, type=11, type_name='.Point')
    vehicles = schema.message_type.add(name='Vehicles')
    vehicles.field.add(name='front', number=1, type=11, type_name='.Car')
    vehicles.field.add(name='trailer', number=2, type=11, type_name='.Car', label=3)
    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    cls = message_factory.GetMessageClass(pool.FindMessageTypeByName(vehicles.name))
    try:
        data = cls.FromString(bytes.fromhex(measurements[0]['protobuf_hex']))
    except (ValueError, DecodeError) as error:
        raise ValueError('SDK 主车测量数据无法解析') from error
    if data.trailer or data.front.reference != 2:
        raise ValueError('SDK 主车须为单车头并使用后轴中心参考点')
    actual = dict(boundingBoxCenter={k: getattr(data.front.point.center, k) for k in AXES},
                  dimensions={k: getattr(data.front.scalar, k) for k in DIMENSIONS},
                  axle=dict(wheelbase=data.front.scalar.wheelbase))
    target = dict(expected(spec), axle=dict(wheelbase=spec['dimensions']['wheelbase_m']))
    require_equal(actual, target, 'SDK 主车测量')
    return actual
