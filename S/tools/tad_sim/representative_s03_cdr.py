"""窄通道离线复核。完整读取占用格，以只读结构数组保存九个字段，原始 CDR 不变。"""
import base64
import zlib
from types import SimpleNamespace

import numpy as np

GRID='ld_local_decision_output_msgs/msg/ObstacleMapContextMsg'
FRAME='ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg'
# 第一格交给 ROS 解码。其余每格从对齐的两个 int32 开始，含 4 字节和 7 字节的内部对齐。
NAMES=('row','col','x','y','has_world_position','occupancy_probability','occupied','unknown','dynamic')
FORMATS=('<i4','<i4','<f8','<f8','?','<f8','?','?','?')
CELL=np.dtype(dict(names=NAMES,formats=FORMATS,offsets=[0,4,12,20,28,36,44,45,46],itemsize=47))
PACKED=np.dtype(list(zip(NAMES,FORMATS)))


def _replace(msg,name,field):
    return SimpleNamespace(**{k:field if k==name else getattr(msg,k) for k in msg.get_fields_and_field_types()})


def unpack(raw,kind):
    """解析全部消息。布局不符或小数组沿用 ROS 完整解码。仅本地读取，不发布。"""
    import struct
    from adapter.recording import _LD,_layout,_cell_range
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
    cls=get_message(kind)
    if kind not in (FRAME,GRID) or raw[:4]!=b'\x00\x01\x00\x00':
        return deserialize_message(raw,cls)
    try:
        schema=_layout(get_message(_LD))
        if not schema:
            return deserialize_message(raw,cls)
        if kind==GRID:
            root=schema[_LD]['obstacle_map_context']
            if get_message(root) is not cls:
                return deserialize_message(raw,cls)
            schema={**schema,_LD:schema[root]}
        start,first,end=_cell_range(memoryview(raw)[4:],schema)
        count,=struct.unpack_from('<I',raw,4+start)
        # 第一格可有两种对齐。保留该格和完整前后字段，尾部偏移始终是 48 的整数倍。
        compact=raw[:4+start]+struct.pack('<I',1)+raw[8+start:4+first]+raw[4+end:]
        msg=deserialize_message(compact,cls)
        grid=msg.obstacle_map_context if kind==FRAME else msg
        head,=grid.occupied_cells
        # 下一个 int32 位于首格末个布尔值之后的 4 字节边界上。
        remaining=np.ndarray((count-1,),dtype=CELL,buffer=raw,offset=4+first+1,strides=(48,))
        cells=np.empty(count,dtype=PACKED)
        cells[0]=tuple(getattr(head,k) for k in NAMES)
        cells[1:]=remaining
        cells.flags.writeable=False
        grid=_replace(grid,'occupied_cells',cells)
        return _replace(msg,'obstacle_map_context',grid) if kind==FRAME else grid
    except (AttributeError,ImportError,IndexError,KeyError,RuntimeError,ValueError,struct.error):
        return deserialize_message(raw,cls)


def decode(record):
    if record['type'] not in (FRAME,GRID):
        from pilot_readback import decode as original
        return original(record)
    return unpack(zlib.decompress(base64.b64decode(record['cdr_zlib'],validate=True)),record['type'])
