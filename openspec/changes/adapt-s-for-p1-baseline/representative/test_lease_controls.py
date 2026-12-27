"""拒控后恢复以当时已发送的授权和实际命令为准。跟踪状态允许滞后一帧并独立记录缺项。"""
import pytest

from lease_controls import summarize


def inputs():
    controls=[
        dict(ms=t,ns=t+9,accepted=accepted,sequence=seq,speed=0,x=t/500,y=0,summary='no_task_lease',
             throttle=throttle,brake=brake,steer=0)
        for t,accepted,seq,throttle,brake in [(0,True,1,.1,0),(50,False,0,0,1),
                                               (100,True,3,0,1),(150,True,4,.1,0)]]
    commands={f['sequence']:dict(ns=f['ns']-1,**{k:f[k] for k in ('throttle','brake','steer')})
              for f in controls if f['accepted']}
    states={1:dict(at=0,reason='tracking'),4:dict(at=200,reason='tracking')}
    grants=[dict(monotonic_ns=t,enabled=True,sequence=i+1) for i,t in enumerate((2,102,160))]
    spans=[dict(before=dict(ms=0,sequence=1),after=dict(ms=100,sequence=3),frames=[dict(ms=50)])]
    return controls,states,commands,grants,spans


def test_only_earlier_grants_count():
    r=summarize(*inputs())
    assert r['accepted']==3 and r['missing']==[dict(ms=100,sequence=3,positive=False)]
    a,=r['intervals']
    assert a['first_drive']['grant']==2
    assert a['first_drive']['status']==dict(at=200,reason='tracking')
    assert a['steps'][-1]['status'] is None


@pytest.mark.parametrize('bad',['command','order','gate','throttle','brake','grant','sequence','span','expiry'])
def test_invalid_recovery_inputs(bad):
    steps,states,commands,grants,spans=inputs()
    if bad=='command':del commands[4]
    if bad=='order':commands[4]['ns']=170
    if bad=='gate':grants[1]['enabled']=False
    if bad=='throttle':steps[3]['throttle']=0
    if bad=='brake':steps[1]['brake']=0
    if bad=='grant':grants[0]['monotonic_ns']=200
    if bad=='sequence':spans[0]['after']['sequence']=1
    if bad=='span':spans[0]['frames']=[]
    if bad=='expiry':steps[-1]['ns']+=501000000
    with pytest.raises(ValueError):
        summarize(steps,states,commands,grants,spans)
