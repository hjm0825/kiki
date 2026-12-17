"""Compare a frozen C1 parameter before, during and after an explicit scene save."""
import json
import sqlite3
import uuid

from timing import archived, wait_until


def probe(control):
    scene = dict(ego='Ego_001', scene_id=2)
    original = control.scene_config(dict(scene, action='create', defaults_revision=0, revision=0, request_id='create'))
    key = 'c1_control/lookahead_base'
    change = dict(role='control', version='C1.0.0', key=key, value=.6)
    report = []
    for rev in (1, 2):
        token = uuid.uuid4().hex
        control.prepare_v2(dict(request_id=token, scene_id=2, revision=rev, mode='manual'))
        job, target = control.sessions[token], dict(token=token)
        control.start(target)
        try:
            wait_until(control, job, 5000)
            control.pause(target)
            packet = control.latest(job)['packet']
            t, frame = int(packet['sample_ms']), packet['frame']
            assert frame['tuning'] == dict(ready=True, latest=[], events=[])
            epoch = frame['world']['epoch']

            def send(name, **args):
                if 'steps' not in args:
                    args['frozen_ms'] = int(control.latest(job)['packet']['sample_ms'])
                return control.world_action(token, dict(request_id=name, scene_epoch=epoch, **args))

            if rev == 1:
                send('discard', tune=dict(change, value=.7))
                send('undo', undo='discard')
                preview = send('apply', tune=change)
                assert preview['status']=='preview' and send('apply', tune=change)==preview
                assert control.scene_config(scene) == original
                send('step', steps=1, at_ms=t)
                row, = control.latest(job)['packet']['frame']['tuning']['latest']
                assert row['before']==.5 and row['after']==.6 and row['status']=='next_start'
                assert row['effective_ms'] is row['receipt'] is row['sent_ms'] is None
                assert control.scene_config(scene) == original
                options = dict(save_tuning='apply', revision=rev, defaults_revision=0)
                saved = send('save', **options)
                assert saved['revision']==2 and saved == send('save', **options)
                assert job.binding['control']['values'][key] == .5
                with sqlite3.connect(control.egos.path) as db:
                    assert [json.loads(v) for v, in db.execute('SELECT receipt FROM tuning_saves')] == [saved]
                send('after_save', steps=2, at_ms=t+50)
                send('not_sent', tune=dict(change, value=.8))
                send('withdraw', undo='not_sent')
                send('left_pending', tune=dict(change, value=.9))
        finally:
            control.stop(target)
        if job.error:
            raise RuntimeError(job.error)
        path = control.runs/token
        actual = json.loads((path/'module-readback.json').read_bytes())
        assert not actual['differences'] and actual['parameters'][key] == (.5 if rev==1 else .6)
        frames = archived(path)
        events = [e for f in frames.values() for e in f['tuning']['events']]
        assert events == ([row] if rev==1 else [])
        archive = control.recorded_run(token)
        assert [e['params'] for e in archive.events if e['action']=='tuning'] == events
        unprocessed = [e['params']['event'] for e in archive.events if e['action']=='manual_unprocessed']
        assert unprocessed == (['not_sent','withdraw','left_pending'] if rev==1 else [])
        assert archive.manifest['binding']['control']['values'][key] == actual['parameters'][key]
        report.append(dict(token=token, revision=rev, frames=len(frames), verified_ms=actual['sdk_ms'],
                           value=actual['parameters'][key], events=events, unprocessed=unprocessed))
    assert control.parameter_set(change['version']).values[key] == .5
    return dict(runs=report, save=saved)
