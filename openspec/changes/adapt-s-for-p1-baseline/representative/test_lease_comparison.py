"""纯内存小反例。仅 654 报文复核读取既有 13 帧摘录和相应的小型控制时效汇总。"""
from copy import deepcopy
from math import isclose

from lease_comparison import compare, intervals, window654
from review_index import HERE, read


def rejects(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError('反例未被拒绝')


def test_comparison():
    # 原判为停派，另有同组未触发、静止期拒控、静止期过期、漂移、误组及真正的对照。
    data = dict(source='test',rows=[])
    lease = dict(source='test',runs=[],frames=21,kinds={'original':7},
                 moving=[],braked=[1],stale_motion=[],investigate=[])
    for n in range(1,8):
        data['rows'].append(dict(slot=n,token=str(n),cid='b' if n==6 else 'a',first=6 if n==6 else 1,
                                 kind='原始',origin='test',platform='证据不足' if n==1 else '通过',
                                 status='未触发' if n==2 else '失败',drift=n==5,triggered=n!=2,count=3))
        r=data['rows'][-1]
        lease['runs'].append(dict(slot=n,token=str(n),kind='original',source='test',frames=3,
                                  platform=r['platform'],algorithm=r['status'],halt=n==1,
                                  spans=int(n in (1,3)),motion=[],
                                  stale=[dict(first=50,last=50,moving=False)] if n==4 else []))
    first=lease['runs'][0]
    first['motion']=[dict(before=dict(ms=0,speed=-.06,x=0,y=0),
                          denied=[dict(ms=50,speed=-.05,x=.002,y=0,control=dict(accepted=False))],
                          moving=[],braked=[dict(ms=50,travel_m=.002)])]
    case=compare(data,lease)[1]
    assert case['comparison']==[7] and case['untriggered']==[2]
    data['rows'][-1]['triggered']=None
    case=compare(data,lease)[1]
    assert not case['comparison'] and case['untriggered']==[2] and case['triggered']==2
    first['motion'][0]['denied'][0]['speed']=-.05001
    rejects(lambda:compare(data,lease))
    first['motion'][0]['denied'][0]['speed']=-.05
    lease['braked']=[]
    rejects(lambda:compare(data,lease))
    lease['braked']=[1]
    lease['runs'].append(first)
    rejects(lambda:compare(data,lease))


def test_654():
    packet=read(HERE/'control-654-68900-69500.json')
    lease=read(HERE/'lease-s-q11-anhsm4p0.json')
    run=next(q for q in lease['runs'] if q['slot']==654)
    row=dict(slot=654,origin=run['source'],cid=packet['condition'],token=run['token'])
    assert intervals(run)==([(69100,69200)],[(69100,69300)])
    report=window654(row,run,packet)
    assert isclose(report['denied_displacement_m'],.0023795504456813887)
    assert report['accepted']<report['driven']<report['delayed'][0][2]<report['faster']
    wrong=deepcopy(packet)
    wrong['requests']['1417']['tracker']['reason']='no_task_lease'
    rejects(lambda:window654(row,run,wrong))
    wrong=deepcopy(packet)
    wrong['requests']['1420']['command']['stamp_ms']+=50
    rejects(lambda:window654(row,run,wrong))
    wrong=deepcopy(run)
    wrong['motion'][0]['denied'][1]['task']='other/1'
    rejects(lambda:window654(row,wrong,packet))
