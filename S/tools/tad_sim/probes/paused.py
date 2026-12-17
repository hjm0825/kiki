"""Native step receipts, frozen edits and independent P1 pause on one private city copy."""
import time
import math
import uuid

from timing import archived, wait_until
from production_world import events


def probe(control,temporary=False):
    control.scene_config(dict(ego='Ego_001',scene_id=2,defaults_revision=0,
                              action='create',revision=0,request_id='create'))
    token=uuid.uuid4().hex
    control.prepare_v2(dict(request_id=token,scene_id=2,revision=1,mode='manual'))
    job=control.sessions[token]
    req=dict(token=token)
    control.start(req)
    def packet():
        return control.latest(job)['packet']
    def send(key,**values):
        if job.phase=='paused' and 'at_ms' not in values:
            values['frozen_ms']=int(packet()['sample_ms'])
        return control.world_action(token,dict(request_id=key,scene_epoch=epoch,**values))
    try:
        wait_until(control,job,6000)
        f=packet()['frame']
        epoch=f['world']['epoch']
        task=f['navigation']['task']
        send('pause',navigation='pause',task=task)
        wait_until(control,job,9000)
        control.pause(req)
        start=int(packet()['sample_ms'])
        if temporary:
            ego=packet()['frame']
            c,s=math.cos(ego['yaw']),math.sin(ego['yaw'])
            def local(x,y):
                return [ego['x']+x*c-y*s,ego['y']+x*s+y*c]
            x,y=local(7,-1.4)
            person=dict(kind='pedestrian',op='add',id=1,x=x,y=y,yaw=ego['yaw']+math.pi/2,
                        length=.45,width=.55,height=1.7,speed=1.4,route=[local(7,2.8)])
            assert send('discard_walker',command=dict(person,id=2))['status']=='preview'
            send('undo_walker',undo='discard_walker')
            send('walk',command=person)
            send('overlap',command=dict(person,id=3))
            x,y=local(-8,0)
            send('drive',command=dict(kind='vehicle',op='add',id=1,x=x,y=y,yaw=ego['yaw'],
                                      length=3.,width=1.4,height=1.5,speed=1.,route=[local(-6.5,0)]))
        cmd=dict(events(control)[0]['command'],id=71)
        cmd['x']+=20
        assert send('discard',command=cmd)['status']=='preview'
        send('undo',undo='discard')
        send('keep',command=dict(cmd,id=72))
        send('occupied',command=dict(cmd,id=73))
        addition=dict(condition=dict(type='time',ms=start+550),actions={
            'silent':dict(command=dict(op='remove',id=71))})
        send('change',event_edit={'check_absence':addition})
        time.sleep(3)
        assert packet()['sample_ms']==start and not packet()['frame']['world']['entities']
        singles=[]
        for i in range(10):
            args=dict(steps=1,at_ms=start+50*i)
            result=send('single'+str(i),**args)
            assert result==send('single'+str(i),**args)
            singles.extend(result['samples'])
        batch=send('batch',duration_ms=500,at_ms=start+500)
        assert singles==list(range(start+50,start+501,50))
        assert batch['samples']==list(range(start+550,start+1001,50))
        time.sleep(.4)
        assert job.phase=='paused' and packet()['sample_ms']==start+1000
        try:
            send('late',event_edit={'check_absence':addition})
        except ValueError as exc:
            assert '已触发' in str(exc)
        else:
            raise AssertionError('允许修改已执行事件')
        control.resume(req)
        wait_until(control,job,start+1600)
        send('resume',navigation='continue',task=task)
        wait_until(control,job,start+3400)
    finally:
        control.stop(req)
    if job.error:
        raise RuntimeError(job.error)
    frames=archived(control.runs/token)
    assert list(frames)==list(range(0,len(frames)*50,50))
    first=frames[start+50]
    results=[e for f in frames.values() for e in f['world']['results']]
    actions=[e for e in results if 'kind' not in e['command']]
    assert [r['event'] for r in actions]==['keep','occupied','check_absence/1/silent']
    assert actions[-1]['error']=='待撤路障不存在' and actions[-1]['dispatch_ms']==start+550
    assert actions[0]['effective_ms']==start+50 and actions[1]['error']
    assert all([b['native_id'] for b in f['world']['entities'] if b['kind']=='static']==[72]
               for t,f in frames.items() if t>start)
    nav=[r for f in frames.values() for r in f['navigation']['commands']]
    assert [r['topic'] for r in nav]==['/ui/pause','/ui/continue']
    def row(t):
        f=frames[t]
        car,=[a for a in f['objects'] if a['kind']=='vehicle' and a['source']=='Traffic']
        return dict(t=t,speed=f['speed'],x=f['x'],y=f['y'],state=f['navigation']['latest']['run_state'],
                    car=[car['x'],car['y'],car['speed']],request=f['navigation']['requested']['op'],
                    gate=f['control']['reason'],accepted=f['control']['accepted'],wall_ns=f['monotonic_ns'],
                    lease=f['control']['lease_age'])
    samples=[row(t) for t in range(start-500,start+1550,50)]
    assert all(r['request']=='pause' and r['state']==2 and abs(r['speed'])<=.05 for r in samples)
    assert samples[11]['wall_ns']-samples[10]['wall_ns']>=3000000000
    assert not first['control']['accepted'] and first['control']['lease_age']['wall_only_expired']
    distances=[]
    for i in range(0,40,10):
        span=samples[i:i+11]
        def travelled(points):
            return sum(math.dist(a,b) for a,b in zip(points,points[1:]))
        ego_distance=travelled([(s['x'],s['y']) for s in span])
        car=travelled([s['car'][:2] for s in span])
        assert ego_distance<.001 and abs(car-.70)<.005
        distances.append(dict(start_ms=span[0]['t'],ego_m=ego_distance,script_m=car))
    extra={}
    if temporary:
        scripts=[e for e in results if 'kind' in e['command']]
        assert [e['event'] for e in scripts]==['walk','overlap','drive']
        assert scripts[1]['error'] and scripts[0]['effective_ms']==scripts[2]['effective_ms']==start+50
        path=[]
        first_rx={}
        for t,f in frames.items():
            items=[a for a in f['objects'] if 'script_id' in a]
            if t<=start:
                assert not items
                continue
            assert [a['id'] for a in items]==[(7<<29)+1,(3<<30)+1]
            assert all(a['source']=='S' and a['source_ms']==t and a['created_ms']==start+50 and 'route' not in a for a in items)
            for a in items:
                rx=f.get('perception_rx') or {}
                if any(o['id']==a['id'] for o in rx.get('objects',[])):
                    assert a['created_ms']<=rx['sdk_ms']<=t
                    first_rx.setdefault(a['kind'],dict(sample_ms=rx['sdk_ms'],read_ms=t))
            elapsed=(t-start-50)/1000
            assert [a['speed'] for a in items]==[1.4 if elapsed<3 else 0.,1. if elapsed<1.5 else 0.]
            for a,p in zip(items,[local(7,min(2.8,-1.4+elapsed*1.4)),local(min(-6.5,-8+elapsed),0)]):
                assert math.dist([a['x'],a['y']],p)<1e-7
            if t in (start+50,start+500,start+1000,start+1550,start+3100,start+3400):
                path.append(dict(t=t,entities=items,nav=row(t)))
                assert control.recorded_run(token).at(t)['frame']['objects']==f['objects']
        assert set(first_rx)=={'pedestrian','vehicle'}
        extra=dict(scripts=scripts,first_rx=first_rx,trajectory=path)
    else:
        assert row(start+3400)['state']==1 and row(start+3400)['speed']>.05
    return dict(token=token,scene=job.manifest['snapshot']['scene_digest'],steps=len(frames),freeze=start,
                singles=singles,batch=batch,actions=actions,commands=nav,samples=samples,
                distances=distances,end=row(start+3400),**extra)
