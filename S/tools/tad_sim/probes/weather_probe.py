"""Verify envpb, LD isolation and restoration inside the disposable coordinator."""
import json
import math
import uuid

from adapter.weather import factory
from timing import archived, wait_until


def probe(control,ramp=False):
    args = dict(ego='Ego_001',scene_id=2,defaults_revision=0)
    control.scene_config(dict(args,action='create',revision=0,request_id='weather-new'))
    cfg = factory()
    cfg['effects']['algorithm'] = True
    rain = dict(rain_mmh=30.,visibility_m=120.,sun_lux=5000.)
    cfg['timeline'] = [dict(at_ms=4000,values=rain),dict(at_ms=6000,values=cfg['initial'])]
    if ramp:
        cfg['timeline'] = [dict(at_ms=4000,duration_ms=10000,values=rain),
                           dict(at_ms=44000,duration_ms=10000,values=cfg['initial'])]
    control.scene_config(dict(args,action='save',revision=1,request_id='weather-edit',changes=dict(weather=cfg)))
    token = uuid.uuid4().hex
    control.prepare_v2(dict(request_id=token,scene_id=2,revision=2,mode='manual'))
    job = control.sessions[token]
    req = dict(token=token)
    def members():
        with control.modules.connection() as db:
            return db.execute('SELECT modules FROM module_scheme WHERE id=99999').fetchone()[0]
    before = members()
    control.start(req)
    try:
        if ramp:
            wait_until(control,job,25000)
        wait_until(control,job,55000 if ramp else 7050)
        active = members()
    finally:
        control.stop(req)
    assert not job.error,job.error
    assert before==members()==active and 'Enviroment:50' in active.splitlines()
    run = control.recorded_run(token)
    frames = archived(run.path)
    rows = {int(t):f['weather'] for t,f in frames.items()}
    assert rows[0]['native']['quality']=='missing'
    for t,w in rows.items():
        if t:
            assert w['native']['quality']=='valid',(t,w)
            assert t-w['native']['source_ms'] in (50,51)
        assert w['perception'] is None and w['applied_motion'] is None
        msg = w['algorithm']['message']
        p = min(1,max(0,(t-4100)/10000),max(0,(54100-t)/10000)) if ramp else int(4100<=t<6100)
        assert msg['weather_type']==(0 if not t else 2 if p else 1),(t,w)
        assert msg['environment_valid']==bool(t)
        if t:
            for k,v in cfg['initial'].items():
                assert math.isclose(w['current']['values'][k],v+p*(rain[k]-v),abs_tol=1e-6),(t,w)
    report = json.loads((run.path/'module-readback.json').read_text())
    assert not report['differences']
    feedback = [v for w in rows.values() for v in w['algorithm']['feedback']]
    callbacks = [v for v in feedback if 'OnEnvironment' in v['line']]
    assert not any('valid=1, weather=0' in v['line'] for v in callbacks)
    received = [next(v for v in callbacks if key in v['line']) for key in
                ('weather=1, visibility=30000','weather=2, visibility=120')]
    received.append(next(v for v in callbacks if 'weather=1' in v['line'] and v['offset']>received[-1]['offset']))
    samples = (0,50,4100,4150,9100,14100,44100,49100,54100) if ramp else (0,50,4050,4100,6050,6100)
    return dict(token=token,steps=len(rows),snapshot=run.manifest['snapshot']['scene_digest'],
                floor_ms=[t for t,w in rows.items() if t and t-w['native']['source_ms']==51],
                adjustment=next(v for v in feedback if '[EnvAdjust]' in v['line']),
                callback_examples=received,callbacks=len(callbacks),checked=len(report['parameters']),
                restored=members(),active=active,
                samples={t:dict(weather=rows[t],speed=frames[t]['speed']) for t in samples})
