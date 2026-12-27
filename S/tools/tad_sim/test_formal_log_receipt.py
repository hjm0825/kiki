"""逐帧对照原始完整行。测试记录不进入正式批次。"""
import pytest

from probes.formal_log_receipt import check


def parse(runtime):
    # 用单行记录验证独立复核的边界。真实规划日志另由 TadRosRuntime 解码。
    offset=runtime.traffic_log.tell()
    found=[]
    for line in runtime.traffic_log:
        found.append(dict(offset=offset,read_ms=runtime.sim_ms,line=line.decode().strip()))
        offset+=len(line)
    return found


def frames():
    for i,pos in enumerate([0,2,2,4]):
        r=dict(requests=i+1,pipe_requests=i+1,read_requests=0,method='sendfile',max_us=i*8,transferred=[1,2,3,6][i],
               offset=pos,fallback_errno=None)
        item=dict(line='a' if i==1 else 'b',offset=pos-2,read_ms=i*50)
        yield dict(sim_ms=i*50,planning_log_read=r,outputs=dict(applied_task='car/1'),
                   navigation=dict(task='car/1',checks=[item] if i%2 else [],last_check=None))


def test_traffic_tail_does_not_get_assigned_to_final_frame():
    result=check(frames(),b'a\nb\nc\n',parse)
    assert result['unassigned_bytes']==2 and result['decoded']==2
    assert result['longest_at_ms']==150 and result['first_read_ms'] is None
    assert result['final']['offset']==4 and result['final']['transferred']==6


@pytest.mark.parametrize('key,val',[('offset',1),('offset',7),('transferred',2),('method','bad'),
                                 ('requests',3),('max_us',0),('read_requests',2),('fallback_errno',5)])
def test_tampered_receipt(key,val):
    rows=list(frames())
    rows[-1]['planning_log_read'][key]=val
    with pytest.raises(ValueError):
        check(rows,b'a\nb\nc\n',parse)


def test_reject_missing_and_reassigned_lines():
    rows=list(frames())
    rows[1]['navigation']['checks'][0]['read_ms']+=50
    with pytest.raises(ValueError):
        check(rows,b'a\nb\nc\n',parse)
    with pytest.raises(ValueError):
        check(frames(),b'a\nd\n',parse)


def test_fallback_is_sticky():
    rows=list(frames())
    rows[2]['planning_log_read'].update(method='read',fallback_errno=22,pipe_requests=2,read_requests=1)
    with pytest.raises(ValueError):
        check(rows,b'a\nb\n',parse)
    rows[3]['planning_log_read'].update(method='read',fallback_errno=22,pipe_requests=2,read_requests=2)
    assert check(rows,b'a\nb\n',parse)['first_read_ms']==100
