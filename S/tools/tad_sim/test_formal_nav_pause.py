import pytest
from probes.formal_nav_pause_check import SessionProbe,compile_callbacks,receive,scenario
from world_actions import Inbox


def test_full(tmp_path):
    out = scenario(tmp_path)
    assert len(out['trace'])==8
    assert '正式采集' in out['rejected']['formal']
    assert '编号' in out['rejected']['go']
    assert [v['topic'] for v in out['trace'] if v['sent_ms'] is not None]==['/ui/pause','/ui/continue']*2


@pytest.mark.parametrize('change',['epoch','active','task'])
def test_change_before_delivery(tmp_path,change):
    s = SessionProbe(tmp_path)
    s.send('one','pause')
    if change=='epoch':
        s.node.epoch += 1
    if change=='task':
        s.node.task = 'new'
    assert s.step(change!='active')[0]['error']
    assert s.step()==[] and s.signals==[]


def test_same_request(tmp_path):
    s = SessionProbe(tmp_path)
    reply = s.send('same','pause')
    assert s.send('same','pause')==reply
    assert len(s.step())==1 and not s.step()
    s.send('new','pause')
    assert '相同' in s.step()[0]['error']
    assert len(s.signals)==1
    # 同一读者游标在内存中；另一个读者的起点需单独核对。
    assert [v['event'] for v in Inbox(tmp_path,9).poll()]==['same','new']


def test_stacked(tmp_path):
    exe = compile_callbacks(tmp_path)
    p,c = scenario(tmp_path)['signals'][:2]
    b = ('b',p[1])
    assert receive(exe,[p,b,c,b])==['011','111','101','000']
    assert receive(exe,[p,c,p,c])==['011','000','011','000']
    assert receive(exe,[b,p,b,c])==['101','111','011','000']
