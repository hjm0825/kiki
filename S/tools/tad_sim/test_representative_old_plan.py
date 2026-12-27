"""原生恢复、缓存、实际控制及车体运动须独立成立。"""
from pathlib import Path
from types import SimpleNamespace as Item

import pytest

from adapter.traffic_permits import wire
from representative_old_plan import Audit,CID,Navigation,Script
import representative_old_plan as old
import representative_permit_proof


def test_navigation_only_after_real_motion_crossing_and_full_hold():
    with pytest.raises(ValueError):
        Script('wrong')
    s=Script(CID)
    ops=[]
    for t in range(0,2400,50):
        pose=Item(x=189. if not t else 190.,speed=.5 if t<=50 or t==600 else 0.)
        event=s.step(t,pose)
        if event['op']:
            ops.append((event['op'],t))
    assert ops==[('pause',50),('continue',1650)]
    assert event['low']==650
    assert not Script(CID).step(50,pose)['op']


def test_exact_stage_and_native_replies(monkeypatch):
    monkeypatch.setattr(representative_permit_proof,'take',lambda f,k:f['wire'].get(k,[]))
    a=Audit()
    script=Script(CID)
    last=None
    for t in range(0,1200,50):
        p=Item(x=190.,speed=.1 if t==0 else 0.)
        program=script.step(t,p)
        op=program['op']
        requests=[]
        sent={}
        if op:
            req=dict(navigation=op,task='unit/1',scene_epoch=4)
            last=dict(task='unit/1',op=op,sent_ms=t)
            topic='/ui/'+op
            requests.append(dict(request=req,sent_ms=t,error=None,topic=topic,raw=wire(0,t)))
            sig=Item(header=Item(frame_id='map'),point=Item(x=0.,y=0.,z=0.))
            sent[topic]=[(dict(sdk_ms=t),sig)]
        nav=dict(task='unit/1',requested=last,commands=requests)
        f=dict(sim_ms=t,x=p.x,speed=p.speed,world=dict(token='unit',epoch=4),navigation=nav,wire=sent)
        a.operations(f,program,dict(ms=t))
    assert a.marks['plan.pause']==0 and a.marks['plan.continue']==1050
    nav['commands']=[requests]
    with pytest.raises(ValueError):
        a.operations(f,program,dict(ms=t))


@pytest.mark.parametrize('new,prior,held,triggered',[
    (950,950,True,True),(1050,950,False,True),(1000,950,False,True),
    (450,450,False,False),(950,1000,True,False)])
def test_cache_is_not_proof_of_command_adoption(monkeypatch,new,prior,held,triggered):
    a=Audit()
    monkeypatch.setattr(old,'callbacks',lambda _:dict(pause=dict(line=5,state='pause'),
                                                    **{'continue':dict(line=6,state='continue')}))
    a.marks={'plan.continue':1000,'plan.resume_motion':1100}
    a.plans={n:[dict(stamp=n,seen=n,moving=True,estop=0,command=0)] for n in {new,prior}}
    a.states={2:dict(stamp=950,received=prior,sequence=2,seen=950),
              3:dict(stamp=1050,received=1050,consumed=new,seen=1100,sequence=3,reason='tracking')}
    a.drives=[dict(t=1100,sequence=3,throttle=.1,brake=0.,speed=.1,source=1050)]
    valid,proof,marks,_=a.finish(None)
    assert valid==triggered
    assert bool(proof['held'])==held and ('plan.old_motion' in marks)==held
    if held:
        other=Audit()
        other.marks={'plan.continue':1000,'plan.resume_motion':1100}
        other.plans,other.drives,other.states=a.plans,a.drives,a.states
        monkeypatch.setattr(old,'callbacks',lambda _:{})
        ok,data,marks,_=other.finish(None)
        assert not ok and not data['ordered_callbacks'] and 'plan.old_motion' not in marks
        assert 'plan.unconfirmed_motion' in marks


def test_no_assumed_navigation_operator_and_no_external_publisher():
    runtime=Item(task='test/1',epoch=1,run_dir=Path('test'),representative=Item(cid=CID),
                 _navigation=lambda v,a:(v,a))
    req,live=old.request(runtime,'pause',True)
    assert live and req==[dict(scene_epoch=1,task='test/1',navigation='pause')]
    with pytest.raises(ValueError):
        old.request(runtime,'unlock',True)
    runtime.task='other/1'
    with pytest.raises(ValueError):
        old.request(runtime,'continue',True)


def nav_frame(t,reject=False):
    op={0:'pause',1050:'continue'}.get(t)
    last='pause' if t<1050 else 'continue'
    sent=None if reject else dict(task='unit/1',op=last,sent_ms=0 if last=='pause' else 1050)
    nav=dict(task='unit/1',requested=sent,commands=[])
    if op:
        request=dict(navigation=op,task='unit/1',scene_epoch=4)
        if reject:
            error='导航请求目标已失效' if t==0 else '本任务没有可解除的导航暂停请求'
            nav['commands'].append(dict(request=request,sent_ms=None,error=error))
        else:
            nav['commands'].append(dict(request=request,sent_ms=t,error=None,topic='/ui/'+op,raw=wire(0,t)))
    program=dict(op=op,pause=0,low=50 if t else None,attempt=1050 if t>=1050 else None)
    return dict(world=dict(token='unit',epoch=4,ms=t),navigation=nav,x=190.,speed=0. if t else .1,
                representative_business=dict(ms=t,cid=CID,old_plan=program))


@pytest.mark.parametrize('reject',[False,True])
def test_reconstruct_scheduled_receipts_even_when_not_sent(reject):
    check=Navigation(CID,'unit',4)
    for t in range(0,1200,50):
        check.check(t,nav_frame(t,reject))
    assert check.last==(None if reject else dict(task='unit/1',op='continue',sent_ms=1050))
    with pytest.raises(ValueError):
        check.check(1150,nav_frame(1150,reject))


@pytest.mark.parametrize('bad',('cid','token','epoch','time','crossing','extra','missing','sent','wire',
                                'task','request','generation','order','latched','error','stop'))
def test_reject_wrong_navigation_or_trigger(bad):
    check=Navigation(CID,'unit',4)
    t=1050 if bad=='stop' else 0
    for before in range(0,t,50):
        check.check(before,nav_frame(before))
    f=nav_frame(t)
    nav=f['navigation']
    reply,=nav['commands']
    if bad=='cid': f['representative_business']['cid']='other'
    if bad=='token': f['world']['token']='other'
    if bad=='epoch': f['world']['epoch']+=1
    if bad=='time': f['representative_business']['ms']+=50
    if bad=='crossing': f['x']=189.99
    if bad=='extra': nav['commands'].append(reply)
    if bad=='missing': nav['commands']=[]
    if bad=='sent': reply['sent_ms']+=50
    if bad=='wire': reply['raw']=wire(1,t)
    if bad=='task': nav['task']='unit/2'
    if bad=='request': reply['request']['task']='unit/2'
    if bad=='generation': reply['request']['scene_epoch']=3
    if bad=='order': reply['request']['navigation']='continue'
    if bad=='latched': nav['requested']=None
    if bad=='error': reply.update(sent_ms=None,error='相同导航操作已下发')
    if bad=='stop': f['speed']=.051
    with pytest.raises(ValueError):
        check.check(t,f)


def test_sdk_keeps_script_distinct_from_manual_input(monkeypatch):
    root=Path(old.__file__).resolve()
    vendor=next((d/'vendor/tad-python-sdk-1.0.0' for d in root.parents
                 if (d/'vendor/tad-python-sdk-1.0.0/txsim_module.py').is_file()),None)
    if vendor:
        monkeypatch.syspath_prepend(str(vendor))
    pytest.importorskip('txsim_module')
    from module import T100Module
    log=[]

    def worker(packet):
        assert packet['navigation']==packet['manual']==[]
        f=nav_frame(packet['sim_ms'])
        f['world'].update(events=[],results=[],permits=dict(sends=[],replies=[]))
        return dict(f,task_start_ms=0,y=0.,yaw=0.,tuning=dict(events=[]),control=dict(source_ms=None),
                    plan_ms=None,failed=False,arrived=False)

    def simulate(check,inputs):
        m=T100Module('.','.')
        m.old_plan=check
        m.formal=dict(observation_ms=2000)
        m.step_ms=50
        m.ticks=0
        m.pilot=m.first_tick=m.weather_source=m.task_clock=m.centers=m.ring=None
        m.replaying=False
        m.world=Item(accept=lambda *a,**k:[])
        m.inbox=Item(poll=lambda:inputs)
        m.worker=Item(request=worker)
        m.archive=Item(archive=None,append=lambda frame:None,event=lambda *args:log.append(args))
        m.traffic_source=Item(check=lambda *args:None)
        m.scripts=Item(update=lambda *args:[])
        m._publish=lambda *args:None
        m.initial_contour=[]
        m.planned,m.event_latest,m.timed_inputs,m.previous_actors={},{},{},{}
        for t in range(0,1150,50):
            m.on_step(Item(timestamp=lambda:t,get_subscribed_message=lambda topic:b''))

    simulate(Navigation(CID,'unit',4),[])
    assert [(ms,event,r['request']['navigation']) for ms,_,event,r in log]==[
        (0,'navigation','pause'),(1050,'navigation','continue')]
    with pytest.raises(ValueError,match='导航回执与下发请求不一致'):
        simulate(None,[])
    with pytest.raises(ValueError,match='未声明交通或干预'):
        simulate(Navigation(CID,'unit',4),[dict(navigation='pause')])
