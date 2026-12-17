"""A/B check through the real S SDK, without replacing the SDK entry or Traffic."""
import hashlib
import math
import uuid
from xml.etree import ElementTree as ET

from mixed import commands
from timing import archived,wait_until
from native_scene import grid_yaw


def events(control):
    result=[]
    for ms,action in commands(control).items():
        cmd=dict(op=action['op'],id=77)
        if 'object' in action:
            obj=action['object']
            x,y=control.city.xy(obj['x'],obj['y'])
            cmd.update(x=x,y=y,yaw=grid_yaw(control.city,obj['x'],obj['y'],obj['heading']))
            if action['op']=='add':
                cmd.update(length=obj['length'],width=obj['width'],height=obj['height'])
        result.append(dict(event=f'b{ms}',at_ms=ms,command=cmd))
    return result


def run(control,revision,with_barriers):
    token=uuid.uuid4().hex
    control.prepare_v2(dict(request_id=token,scene_id=2,revision=revision,mode='manual'))
    job=control.sessions[token]
    control.start(dict(token=token))
    try:
        if with_barriers:
            wait_until(control,job,3800)
            cmd=dict(events(control)[0]['command'],id=78)
            cmd['x']+=20
            epoch=control.latest(job)['packet']['frame']['world']['epoch']
            body=dict(request_id='test_add',command=cmd,scene_epoch=epoch)
            first=control.world_action(token,body)
            assert control.world_action(token,body)==first
            wait_until(control,job,4400)
            live=control.latest(job)['packet']['frame']['world']['entities']
            created=next(b['created_ms'] for b in live if b['native_id']==78)
            control.world_action(token,dict(request_id='test_remove',command=dict(op='remove',id=78),
                                            scene_epoch=epoch,target_created_ms=created))
        wait_until(control,job,14000)
    finally:
        control.stop(dict(token=token))
    if job.error:
        raise RuntimeError(job.error)
    path=control.runs/token
    frames=archived(path)
    trace=[]
    contacts=[]
    feedback=[]
    for ms,frame in frames.items():
        world=frame['world']
        assert ms==world['ms']==world['observed_ms'] and world['token']==token
        assert not frame['collision']
        assert world['entities']==[a for a in frame['objects'] if a['source']=='S']
        if 0<ms<=14000:
            car,=[a for a in frame['objects'] if a['kind']=='vehicle']
            trace.append([car[k] for k in ('native_lon','native_lat','native_yaw','speed')])
        if world['script_contacts']:
            contacts.append(ms)
        feedback.extend(frame['script_feedback'])
    feedback=[{**e} for e in feedback]
    assert len(trace)==280
    assert any(f['kind']=='script_stop' and f['observed_ms'] is not None for f in feedback)
    recording=control.recorded_run(token)
    actions=[e['params'] for e in recording.events if e['action']=='barrier']
    result=dict(token=token,scene=job.manifest['snapshot']['scene_digest'],steps=len(frames),feedback=feedback,
                actions=actions,ego_collision=False,contact_frames=len(contacts))
    if with_barriers:
        # The old object is in force through the movement ending at 12.50 s.
        assert contacts==list(range(9950,12501,50))
        assert not frames[12500]['world']['entities'] and not frames[12550]['world']['script_contacts']
        assert all(frames[ms]['world']['script_contacts'][0]['speed']==1.4 for ms in contacts)
        result.update(first=contacts[0],last=contacts[-1],pair=frames[contacts[0]]['world']['script_contacts'])
        assert [e['event'] for e in actions if e['error']]==['b3000']
        assert frames[2950]['world']['entities']==frames[3000]['world']['entities']
        for ms in (2000,3000,5000,contacts[0],12500,12550):
            actual=recording.at(ms)['frame']
            assert actual['world']==frames[ms]['world'] and actual['objects']==frames[ms]['objects']
            assert any(o['id']==(1<<30)+77 for o in actual['objects'])==(ms<12500)
        assert all(not f['world']['entities'] for ms,f in frames.items() if ms>=12500)
        rx=frames[12500]['perception_rx']
        assert rx and rx['sdk_ms']==12500 and not any(o['id']==(1<<30)+77 for o in rx['objects'])
        result['object_readback_cleared_ms']=rx['sdk_ms']
        history=path/'history.db'
        before=hashlib.sha256(history.read_bytes()).hexdigest()
        converted=control.scene_config(dict(action='convert_barriers',ego='Ego_001',scene_id=2,run_id=token,
                                            events=['test_add','test_remove']))['barriers']
        assert len(converted)==2
        copy=control.scene_config(dict(action='copy',ego='Ego_001',scene_id=1,revision=0,
                                     defaults_revision=0,source_id=2,source_revision=revision,
                                     request_id='copy',barriers=events(control)+converted))
        assert len(copy['config']['barriers'])==6
        assert before==hashlib.sha256(history.read_bytes()).hexdigest()
        result.update(converted=converted,unchanged=before)
    else:
        assert not contacts and not actions
    return result,trace


def probe(control):
    # The two sessions share this otherwise identical private script including a final stop.
    traffic=control.state/'desktop/userdata/data/scenario/scene/横车穿行_traffic.xml'
    doc=ET.parse(traffic)
    doc.find('vehicles/vehicle').set('eventId','1,2')
    event=doc.find('scene_event/event')
    ET.SubElement(doc.find('scene_event'),'event',dict(event.attrib,id='2',name='横车脚本停车',
        condition1='trigger_time:13.0,equation_op:gte',action=event.get('action').replace('value:1.4','value:0.0')))
    doc.write(traffic,encoding='utf-8',xml_declaration=True)
    scene=dict(ego='Ego_001',scene_id=2,defaults_revision=0)
    control.scene_config(dict(scene,action='create',revision=0,request_id='create'))
    base,a=run(control,1,False)
    control.scene_config(dict(scene,action='save',changes={},revision=1,request_id='save',barriers=events(control)))
    mixed,b=run(control,2,True)
    assert base['scene']==mixed['scene']
    delta=[max(abs(x[i]-y[i]) for x,y in zip(a,b)) for i in range(4)]
    assert all(math.isfinite(v) and v<1e-9 for v in delta)
    return dict(base=base,mixed=mixed,compared=len(a),max_delta_lon_lat_yaw_speed=delta)
