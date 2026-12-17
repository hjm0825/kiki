"""Exercise native resets, visibility and the archived wire samples outside the campaign."""
import uuid
from timing import archived, wait_until


def probe(control, objects, site):
    def create(name):
        body = dict(action='new_scene', name=name, map_id='yard', revision=2, objects=objects,
                    request_id=uuid.uuid4().hex)
        # version_probe already installed the export. No GUI map server in this namespace.
        with control.egos.transaction():
            pass
        result = control.map_store.request(body, create_ego=control.egos.create_attached)
        assert control.map_store.request(body, create_ego=control.egos.create_attached) == result
        return dict(scene_id=result['scene_id'], ego='Ego_001')
    args = create('感知')
    profile = control.module_config({})['config']['observation']
    control.module_config(dict(action='save', revision=0, request_id='default',
                               changes=dict(observation=dict(profile,front_m=30))))
    assert control.scene_config(args)['config']['observation'] == profile
    assert control.scene_config(create('新主车'))['config']['observation']['front_m'] == 30
    def event(t, op, k, x, y, **kw):
        return dict(event=f'action{t}_{k}', at_ms=t, command=dict(op=op,id=k,x=x,y=y,yaw=0.,**kw))
    events = [event(50,'add',1,50.,0.,length=2.,width=2.,height=2.),
              event(300,'move',1,35.95,0.),event(500,'move',1,16.,0.),
              event(600,'add',2,22.,0.,length=.5,width=.5,height=1.7),
              event(900,'move',2,22.,4.)]
    control.scene_config(dict(args,action='save',revision=1,defaults_revision=1,request_id='save',
                              changes={},barriers=events))
    token = uuid.uuid4().hex
    control.prepare_v2(dict(mode='manual',request_id=token,scene_id=args['scene_id'],revision=2))
    job = control.sessions[token]
    control.start(dict(token=token))
    try:
        wait_until(control,job,4100)
    finally:
        control.stop(dict(token=token))
    if job.error:
        raise RuntimeError(job.error)
    run = control.recorded_run(token)
    assert run.manifest['binding']['observation'] == profile
    frames = archived(run.path)
    a,b = (1<<30)+1,(1<<30)+2
    evidence = {}
    for t, frame in frames.items():
        item = frame['observation']
        assert item['sample_ms'] == item['delivered_ms'] == t
        assert len(item['cdr_zlib']) == 3
        ids = [o['id'] for o in item['objects']]
        assert ids == ([] if t < 300 else [a] if t < 900 else [a,b]),(t,ids)
        if t in (50,250,300,500,600,850,900):
            evidence[int(t)] = dict(ids=ids,truth=[o['id'] for o in frame['objects']],
                clearance=frame['clearance'],cloud=item['cloud_points'],occupied=item['occupied'],
                unknown=item['unknown'],sdk_ms=item['sample_ms'],s_rx=frame['perception_rx'])
    assert evidence[50]['clearance'] > 37 and not evidence[50]['occupied'] and not evidence[50]['cloud']
    assert evidence[300]['occupied'] == 40 and evidence[300]['cloud']
    assert evidence[500]['occupied'] == 1600
    assert evidence[600]['unknown'] and len(evidence[600]['truth']) == 2
    return dict(token=token, snapshot=run.manifest['snapshot']['scene_digest'],
                profile=profile, steps=len(frames), samples=evidence)
