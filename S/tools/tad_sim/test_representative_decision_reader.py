"""只读原始 CDR，不创建节点。运行需加载当前冻结的 P1 消息包。"""
import base64
import struct
import zlib
from unittest.mock import Mock

import pytest


def types():
    pytest.importorskip('rclpy')
    return pytest.importorskip('ld_local_decision_output_msgs.msg')


def sample(n,length):
    m=types()
    value=m.LocalDecisionFrameMsg()
    value.header.frame_id='map-路'+('z'*length)
    value.header.timestamp=1001.25
    value.header.seq=543
    value.environment_context.failure_reason='末尾非空'
    value.global_path_summary.task_id='s03'
    value.local_route_context.local_reference_points=[m.PathPointMsg()]*3
    value.map_element_context.speed_limits=[m.SpeedLimitElementMsg(speed_limit=2.5)]
    grid=value.obstacle_map_context
    grid.occupancy_grid=[-1,0,100]+[0]*length
    grid.occupied_cells=[m.ObstacleMapCellMsg(col=i,row=i+1,x=float(i),y=-float(i),
                         has_world_position=True,occupied=i%2==0,dynamic=i%3==0) for i in range(n)]
    grid.occupied_regions=[m.ObstacleMapRegionMsg(region_id='尾部')]
    value.scene_recognition.secondary_scenes=[1,3,7]
    value.scene_recognition.narrow_passage_info.static_intrusion_ids=['','障碍']
    value.behavior_decision.decision_reason='yield'
    value.behavior_decision.target_speed=.75
    value.behavior_decision.decision_sequence=64
    value.obstacle_decision_list.decisions=[m.ObstacleDecisionMsg(obstacle_id='obj')]
    return value


def wire_bytes(msg):
    """本机 Python 序列化合成 LD 会在有效 CDR 之后多返回 16 字节。只对测试夹具校验后分离。"""
    from rclpy.serialization import serialize_message,deserialize_message
    from adapter.recording import decision_fields
    raw=serialize_message(msg)
    if len(msg.obstacle_map_context.occupied_cells)>1 and decision_fields(raw,type(msg)) is None:
        exact=raw[:-16]
        assert deserialize_message(exact,type(msg))==deserialize_message(raw,type(msg))==msg
        assert decision_fields(exact,type(msg)) is not None
        return exact
    return raw


@pytest.mark.parametrize('n',[0,1,2,31,2400])
@pytest.mark.parametrize('length',[0,2,5])
def test_projection_and_archive(n,length):
    msg=sample(n,length)
    from adapter.recording import Wire,decision_fields
    from adapter.decision_view import decision
    from rclpy.serialization import serialize_message,deserialize_message
    raw=wire_bytes(msg)
    cls=type(msg)
    full=deserialize_message(raw,cls)
    subset=decision_fields(raw,cls)
    if n>1:
        names=set(cls.get_fields_and_field_types())-{'obstacle_map_context'}
        assert set(vars(subset))==names
        assert all(getattr(subset,k)==getattr(full,k) for k in names)
    else:
        assert subset is None
    topic='/local_decision/local_decision_frame'
    for active in (False,True):
        call=Mock()
        node=Mock()
        recorder=Wire(node,1000000,decision_projection=active)
        recorder.subscribe(cls,topic,call,10)
        receive=node.create_subscription.call_args.args[2]
        receive(raw)
        projected,=call.call_args.args
        assert isinstance(projected,cls)==(not active or n<2)
        assert decision(projected,1000000)==decision(full,1000000)
        item,=recorder.drain()['wire'][topic]
        assert item['source']=='S.rx' and item['sdk_ms']==1250
        assert zlib.decompress(base64.b64decode(item['cdr_zlib']))==raw


def test_layout_gaps_and_bad_bool_request_full_decode(monkeypatch):
    msg=sample(8,0)
    from adapter import recording as reader
    from rclpy.serialization import serialize_message
    cls=type(msg)
    positions=set()
    for length in range(8):
        raw=wire_bytes(sample(8,length))
        start,first,end=reader._cell_range(memoryview(raw)[4:],reader._layout(cls))
        positions.add(start%8)
        assert end-first==7*48
        for offset in (19,3,2,1):
            damaged=bytearray(raw)
            damaged[4+end-offset]=3
            assert reader.decision_fields(bytes(damaged),cls) is None
        for malformed in (raw[:-11],raw[:-1],raw+b'\0',b'\0\0\0\0'+raw[4:],
                          raw[:4+start]+struct.pack('<I',0xffffffff)+raw[8+start:]):
            assert reader.decision_fields(malformed,cls) is None
    assert positions=={0,4}
    assert reader.decision_fields(raw,object) is None
    reader._layout.cache_clear()
    with monkeypatch.context() as mp:
        mp.setattr(reader,'_LD_LAYOUT','unknown')
        assert reader.decision_fields(raw,cls) is None
    reader._layout.cache_clear()
    assert reader.decision_fields(raw,cls) is not None


@pytest.mark.parametrize('length',[0,1,2,3,7])
def test_offline_all_columns_and_both_alignments(length):
    value=sample(53,length)
    from rclpy.serialization import serialize_message,deserialize_message
    from representative_s03_cdr import unpack,FRAME,GRID,NAMES
    for raw,kind in ((wire_bytes(value),FRAME),(serialize_message(value.obstacle_map_context),GRID)):
        original=deserialize_message(raw,type(value) if kind==FRAME else type(value.obstacle_map_context))
        full=unpack(raw,kind)
        if kind==FRAME:
            assert all(getattr(original,k)==getattr(full,k) for k in original.get_fields_and_field_types()
                       if k!='obstacle_map_context')
            original,full=original.obstacle_map_context,full.obstacle_map_context
        assert all(getattr(original,k)==getattr(full,k) for k in original.get_fields_and_field_types()
                   if k!='occupied_cells')
        assert full.occupied_cells.dtype.names==NAMES and not full.occupied_cells.flags.writeable
        assert full.occupied_cells.tolist()==[tuple(getattr(c,k) for k in NAMES) for c in original.occupied_cells]
