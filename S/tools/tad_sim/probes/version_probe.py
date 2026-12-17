"""Compare a real pinned recording to an upgraded native business scene."""
import base64
import hashlib
import shutil
import sqlite3
import uuid

from editing import fixture
from native_scene import scene_task
from site_map import SiteMap
from timing import wait_until
import yaml


def probe(control,events=False,permits=False,observation=False):
    # isolated.seed deliberately creates a minimal native index. Add the fields used by the desktop.
    with sqlite3.connect(control.scenes.userdata/'sys/scenario/simu_scene.sqlite') as db:
        for field in ('map','info','label','sets','content','traffictype'):
            db.execute('ALTER TABLE scenes ADD COLUMN '+field+' TEXT')
        db.execute('CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content)')
        db.execute("INSERT INTO scenesets VALUES(1,',1,2,')")
    store=control.map_store

    def call(action,n,**args):
        return store.request(dict(action=action,map_id='yard',request_id=uuid.uuid4().hex,revision=n,**args))

    def publish(revision):
        row=call('publish',revision)
        site=SiteMap.load(control.state,row['bundle_id'])
        folder=control.scenes.userdata/'data/scenario/hadmap'
        shutil.copyfile(site.bundle.xodr_path,folder/site.name)
        return site

    src=fixture()
    call('part',0,part=0,data=base64.b64encode(src.raw).decode(),upload='sample',sha256=src.source_sha256)
    call('import',0,count=1,upload='sample',sha256=src.source_sha256,name='版本核对')
    original=publish(1)
    objects=dict(start=dict(kind='start',pose=[10,0,0]),goal=dict(kind='goal',pose=[30,0,0]))
    if observation:
        from observation_probe import probe as observe
        return observe(control,objects,original,observation)
    if permits:
        objects['goal']['pose'][0]=37
    a,b=[call('new_scene',2,name=k,objects=objects) for k in ('甲','乙')]
    key=a['scene_id']
    if permits:
        from permit_probe import draft
        result=control.scene_config(dict(scene_id=key,action='save_elements',revision=0,bundle=original.bundle.identity,
                                         draft=draft()))
        assert not result['issues'],result['issues']
    if events:
        program={
            'place':dict(condition=dict(type='state',value=.05,hold_ms=500),actions={
                'put':dict(command=dict(op='add',id=73,x=50.,y=0.,yaw=0.,width=1.,length=1.,height=1.)),
                'shift':dict(command=dict(op='move',id=73,x=51.,y=0.,yaw=0.),wait=['put'],delay_ms=350)}),
            'clear':dict(condition=dict(type='complete',event='place'),delay_ms=200,
                         actions={'remove':dict(command=dict(op='remove',id=73))})}
        result=control.scene_config(dict(scene_id=key,action='save_elements',revision=0,bundle=original.bundle.identity,
                                        draft=dict(events=program)))
        assert not result['issues'],result['issues']
    control.scene_config(dict(scene_id=key,ego='Ego_001',action='create',request_id='new',revision=0,defaults_revision=0))
    token=uuid.uuid4().hex
    control.prepare_v2(dict(mode='manual',request_id=token,scene_id=key,revision=1))
    job=control.sessions[token]
    first=job.manifest['snapshot']['scene_digest']
    second=control.prepare_v2(dict(mode='manual',recording='off',request_id=uuid.uuid4().hex,
                                   scene_id=key,revision=1))
    assert second['snapshot_digest']==first
    control.release(dict(token=second['token']))
    control.start(dict(token=token))
    try:
        if permits:
            from permit_probe import drive
            drive(control,job,permits)
        else:
            wait_until(control,job,4000)
    finally:
        control.stop(dict(token=token))
    if job.error:
        raise RuntimeError(job.error)
    run=control.recorded_run(token)
    snapshot=run.manifest['snapshot']
    assert snapshot['bundle_id']==original.bundle.identity
    history=run.path/'history.db'
    if permits:
        from permit_probe import report
        return report(run.path,first)
    if events:
        from timing import archived
        frames=archived(run.path)
        traces=[r for frame in frames.values() for r in frame['world']['events']]
        final={r['event']:r for r in traces}
        timing=[(e['event'],e['effective_ms']) for frame in frames.values() for e in frame['world']['results']]
        assert timing==[('place/1/put',500),('place/1/shift',850),('clear/1/remove',1050)],timing
        assert frames[500]['world']['entities'][0]['x']==50 and frames[850]['world']['entities'][0]['x']==51
        assert not frames[1050]['world']['entities']
        for record in final.values():
            for action in record['actions'].values():
                assert action['observed_ms']==action['effective_ms'] and action['observation_source']=='sdk_world'
        return dict(token=token,snapshot=first,events=final,timing=timing,steps=len(frames))
    before=hashlib.sha256(history.read_bytes()).hexdigest()
    edits=[dict(op='move_node',id=i,point=[p[0],p[1]+3]) for i,p in src.nodes.items()]
    edits.append(dict(op='edit',id='road',properties=dict(lanewidth=2.5)))
    call('edit',2,changes=edits)
    current=publish(3)
    result=call('upgrade',4,scenes=[dict(scene_id=key,revision=1)])
    assert result['applied']
    references=call('references',4)['scenes']
    assert [s['map_revision'] for s in references]==[4,2]
    assert control.scenes.capture(b['scene_id']).map_path.name==original.name
    upgraded=control.scenes.capture(key)
    assert upgraded.map_path.name==current.name
    task=scene_task(upgraded,current,yaml.safe_load(control.vehicle.read_bytes()))
    old=control.scenes.restore(snapshot['scene_digest'])
    assert old.map_path.name==original.name
    sample=control.recorded_run(token).at(3000)
    view=control.replay_map(snapshot['bundle_id']).frame(sample)
    assert view['map']==original.name and sample['sample_ms']==3000
    def width(bundle):
        road=next(r for r in control.config(bundle)['roads'] if r['id']=='road')
        return road['width']
    widths=[width(snapshot['bundle_id']),width(current.bundle.identity)]
    assert widths==[4.,2.5]
    assert abs(task['start_pose'][1]-snapshot['start_pose'][1]-3)<1e-6
    assert before==hashlib.sha256(history.read_bytes()).hexdigest()
    assert old.configuration['binding']==run.manifest['binding']
    assert old.configuration['snapshot']['scene_digest']==snapshot['native_scene_digest']
    return dict(token=token,sealed=first,reopened=second['snapshot_digest'],native=snapshot['native_scene_digest'],
                old=original.name,new=current.name,widths=widths,old_pose=snapshot['start_pose'],
                new_pose=task['start_pose'],replay_ms=sample['sample_ms'],replay_map=view['map'],history_sha256=before,
                references={s['name']:s['map_revision'] for s in references})
