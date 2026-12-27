import base64
import struct
import zlib

import pytest

from probes.formal_chassis_check import RISK,scalar
from probes.formal_lp_risk_check import invoke,verify


@pytest.mark.parametrize('key,n',[(0,255),(1,1),(2,257),(2,65535)])
def test_padding(key,n):
    t = 16 if key==2 else 8
    raw = b'\x00\x01\x00\x00'+n.to_bytes(t//8,'little')+b'\xaa'*(4-t//8)
    rec = dict(type=f'std_msgs/msg/UInt{t}',source='S.tx',observed_sdk_ms=0,
               cdr_zlib=base64.b64encode(zlib.compress(raw)).decode())
    assert scalar(rec,0,RISK[key])==n
    with pytest.raises(ValueError):
        scalar(rec,50,RISK[key])


def test_outputs():
    assert invoke()['counts']=={'0':254*254,'1':511,'2':509}
    with pytest.raises(ValueError):
        verify(bytes(65536*5))
