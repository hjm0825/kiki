from io import StringIO

import pytest
import yaml

from first_trace import T100
import formal_follow_trace as trace


def test_gap_needs_front_corner():
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    body = dict(x=165.,length=2.)
    state = dict(x=160.,y=400.,yaw=0.)
    assert trace.measured_gap(state,body,shape)==pytest.approx(4-shape['front'])
    assert trace.measured_gap(dict(state,yaw=.1),body,shape)<4-shape['front']
    with pytest.raises(ValueError):
        trace.measured_gap(dict(state,y=401.),body,shape)


LOG = '''[动态绕障] [最终融合] dynamic_called=0 seq=0 final_reason=dynamic_skipped_detected_narrow
[动态绕障] [目标输入异常] 目标ID=22 原因=投影失败 端点钳制=1；已跳过 序号=3
[动态绕障] [决策结果] code=nominal 序号=3
[动态绕障] [最终融合] dynamic_called=1 seq=3 raw_action=KEEP raw_reason=nominal final_reason=authoritative_dynamic:nominal
'''


def test_fusion_and_projection_are_separate(tmp_path,monkeypatch):
    monkeypatch.setattr(trace,'snapshots',lambda path:{3:dict(count=1)})
    monkeypatch.setattr(trace,'logs',lambda *_:[tmp_path/'example'])
    monkeypatch.setattr(trace,'open_log',lambda *_:StringIO(LOG))
    _,skips,counts = trace.dynamic_logs(tmp_path,'22')
    assert skips=={3:('投影失败','1')}
    assert counts['evaluated']=={"('KEEP', 'nominal', 'authoritative_dynamic:nominal')":1}
    assert counts['not_evaluated']=={'dynamic_skipped_detected_narrow':1}
    with pytest.raises(ValueError):
        trace.dynamic_logs(tmp_path,'23')
    monkeypatch.setattr(trace,'open_log',lambda *_:StringIO(LOG.replace('code=nominal','code=no_target')))
    with pytest.raises(ValueError):
        trace.dynamic_logs(tmp_path,'22')
