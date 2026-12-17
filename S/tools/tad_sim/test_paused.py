from copy import deepcopy
import threading
import uuid

import pytest

from control import Control, Session
from world_actions import Inbox


def fixture(tmp_path):
    ctl=Control.__new__(Control)
    ctl.lock=threading.RLock()
    token=ctl.active_token=uuid.uuid4().hex
    job=Session(token,tmp_path,phase='paused',binding={'test':True})
    ctl.sessions={token:job}
    f=dict(sdk_ms=100,world=dict(epoch=9,token=token,ms=100),navigation=dict(task='task',active=True))
    latest=dict(packet=dict(frame=f,sample_ms=100),status='recording',count=3)
    ctl.latest=lambda j:deepcopy(latest)
    def command(name,body,timeout):
        assert name=='step' and not body and job.phase=='stepping'
        f['sdk_ms']+=50
        f['world']['ms']+=50
        latest['packet']['sample_ms']+=50
        latest['count']+=1
    ctl.command=command
    def send(key,**kw):
        if job.phase=='paused' and 'at_ms' not in kw:
            kw.setdefault('frozen_ms',latest['packet']['sample_ms'])
        return ctl.world_action(token,dict(request_id=key,scene_epoch=9,**kw))
    return ctl,job,send


def test_ten_steps_retries_and_conflicts(tmp_path):
    ctl,job,send=fixture(tmp_path)
    for duration in (0,1,-50,60,True,50.):
        with pytest.raises(ValueError):
            send('bad',at_ms=100,duration_ms=duration)
    result=send('batch',duration_ms=500,at_ms=100)
    assert result['samples']==list(range(150,601,50)) and job.phase=='paused'
    assert send('batch',duration_ms=500,at_ms=100)==result
    with pytest.raises(ValueError):
        send('batch',steps=1,at_ms=600)
    with pytest.raises(ValueError):
        send('old',steps=1,at_ms=100)
    assert send('next',steps=1,at_ms=600)['samples']==[650]
    ctl.resume(dict(token=job.token))
    with pytest.raises(ValueError):
        send('running',at_ms=650,steps=1)


def test_missing_sdk_progress_never_repeats_command(tmp_path):
    ctl,job,send=fixture(tmp_path)
    calls=[]
    ctl.command=lambda *a,**kw:calls.append(a)
    for name in ('forward','forward','new'):
        with pytest.raises(ValueError,match='回读不一致'):
            send(name,steps=1,at_ms=100)
    with pytest.raises(ValueError):
        ctl.resume(dict(token=job.token))
    assert len(calls)==1 and job.phase=='paused'


def test_undo_scope_and_task_guard(tmp_path):
    ctl,job,send=fixture(tmp_path)
    with pytest.raises(ValueError):
        send('stale',navigation='pause',task='old')
    send('pause',navigation='pause',task='task')
    assert send('undo',undo='pause')['status']=='withdrawn'
    with pytest.raises(ValueError):
        send('again',undo='pause')
    assert not job.previews
    send('keep',navigation='pause',task='task')
    q=Inbox(tmp_path,9)
    assert [e['event'] for e in q.poll()]==['pause','undo','keep'] and q.poll()==[]
    send('step',steps=1,at_ms=100)
    with pytest.raises(ValueError,match='冻结帧'):
        send('stale_edit',frozen_ms=100,navigation='pause',task='task')
    with pytest.raises(ValueError):
        send('late',undo='keep')
    assert not job.previews
    ctl.resume(dict(token=job.token))
    job.phase='running'  # Coordinator has acknowledged the resume.
    with pytest.raises(ValueError,match='冻结帧'):
        send('late_edit',frozen_ms=150,navigation='pause',task='task')


def test_pause_completion_cannot_race_immediate_step(tmp_path):
    from unittest.mock import Mock
    ctl,job,send=fixture(tmp_path)
    job.phase='loading'
    job.binding={}
    ctl.diagnostics_for=lambda j:Mock()
    ctl.modules=Mock()
    real_step=ctl.command
    resuming,paused,stepping=threading.Event(),threading.Event(),threading.Event()
    observed=[]
    def command(name,body,timeout=None):
        if name=='resume':
            resuming.set()
            assert paused.wait(3)
        if name=='pause':
            paused.set()
        if name=='step':
            stepping.set()
            assert not job.completed.wait(.05)
            real_step(name,body,timeout)
    ctl.command=command
    signal=job.resume_ended.set
    def notify():
        signal()
        # A waiter cannot enter stepping until the driver has examined its phase.
        observed.append(stepping.wait(.1))
    job.resume_ended.set=notify
    driver=threading.Thread(target=ctl._drive,args=(job,),daemon=True)
    driver.start()
    assert resuming.wait(2)
    job.binding={'test':True}
    ctl.pause(dict(token=job.token))
    assert send('single',at_ms=100,steps=1)['samples']==[150]
    assert observed==[False] and job.phase=='paused' and ctl.active_token==job.token
    job.cancelled=True
    job.resumed.set()
    driver.join(3)
    assert job.completed.is_set()


def test_update_preserves_other_timers_and_rejects_fired():
    from adapter.editable_world import Owner,Receiver
    from types import SimpleNamespace
    def event(t):
        return dict(condition=dict(type='time',ms=t,hold_ms=100),
                    actions=dict(remove=dict(command=dict(op='remove',id=12))))
    src=dict(events={'change':event(0),'keep':event(0)},elements={})
    ego=SimpleNamespace(x=0,y=0,yaw=0,speed=0)
    owner=Owner('t',9,dict(front=1,rear=1,left=1,right=1),[],[],program=src)
    sink=Receiver('t',9,src)
    def step(t,patch=None):
        f=owner.step(t,ego,[],[],patch=patch)
        sink.accept(t,f,[],[],ego,patch=patch)
        return [r['event'] for r in f['events']]
    assert not step(0)
    assert not step(50,{'change':event(100),'new':event(50)})
    assert step(100)==['keep']
    assert step(150)==['new']
    assert step(200)==['change']
    assert src['events']['change']['condition']['ms']==0
    with pytest.raises(ValueError,match='触发'):
        step(250,{'change':event(300)})
