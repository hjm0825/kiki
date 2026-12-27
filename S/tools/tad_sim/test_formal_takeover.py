import base64
import struct
import zlib
import pytest
from probes.formal_chassis_check import read
from probes.formal_lp_takeover_check import invoke


def record(mode=1,offset=0):
    raw = b'\x00\x01\x00\x00'+struct.pack('<IIIB',0,offset,1,mode)
    return dict(type='std_msgs/msg/UInt8MultiArray',source='S.tx',observed_sdk_ms=50,
                cdr_zlib=base64.b64encode(zlib.compress(raw)).decode())


def test_alternate():
    assert read(record(),50)==1 and read(record(0),50)==0


@pytest.mark.parametrize('bad',[dict(source='S.rx'),dict(observed_sdk_ms=0),dict(type='UInt8'),record(offset=1)])
def test_wrong_mode(bad):
    with pytest.raises(ValueError):
        read({**record(),**bad},50)


def test_recovery():
    data = invoke(dict(cte=.4,yaw=.785,speed=.05,steer_deg=0.,stable_cycles=5))
    assert data['interrupted'][4]['stable']==0 and data['moved'][-1]['near']==150
    assert data['between_points'][0]['cte']>.4 and data['steering'][-1]['held'] is False
    assert data['extension'][0]['cte']==pytest.approx(2.55)
