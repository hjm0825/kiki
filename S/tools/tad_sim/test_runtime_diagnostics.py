"""Regression checks for the coordinator's setup/step schemas and log rollover."""
from runtime_diagnostics import LogTail, RuntimeDiagnostics


def test_native_setup_step_and_pause(tmp_path):
    telemetry = RuntimeDiagnostics(tmp_path,'http://127.0.0.1:8302',dict(
        request_id='fixture', version={'id':'P1_Planning'}, control={'id':'C1_Control'}))
    # The v1.0.0 setup reply uses prefixed names and zero values before the first step.
    telemetry._apply(dict(initStatus=[dict(name='Traffic',state=3)]))
    telemetry._apply(dict(stepMessage=dict(timestamp=0,msgInfo=[]),
                          moduleStatus=[dict(name='Ego_001-P1_Planning',ec=0,elapsedTime=0)]))
    assert telemetry.snapshot()['modules'][0]['step_ms'] is None
    topics=[dict(topic=k,size=n) for k,n in [('LOCATION',91),('TRAJECTORY',0),('TRAFFIC',476)]]
    telemetry._apply(dict(stepMessage=dict(timestamp=50,msgInfo=topics),
        moduleStatus=[dict(name=k,elapsedTime=n,ec=0,fps=0)
                      for k,n in [('P1_Planning',19),('C1_Control',1),('Traffic',1)]]))
    telemetry._apply(dict(stepMessage=dict(timestamp=0,msgInfo=[])))
    data=telemetry.snapshot()
    assert [(r['step_ms'],r['fps']) for r in data['modules']]==[(19,53),(1,1000),(1,1000)]
    assert all(r['connected'] and r['initialized'] for r in data['modules'])
    assert data['messages']==[dict(timestamp=50,**t) for t in topics]


def test_logs_start_at_run_boundary_and_follow_truncation(tmp_path):
    file=tmp_path/'Traffic.log'
    file.write_text('old run\n')
    stream=LogTail(file,existing=True)
    with file.open('a') as f:
        f.write('new run\npartial')
    assert stream.read()==['new run']
    with file.open('a') as f:
        f.write(' line\n')
    assert stream.read()==['partial line']
    file.write_text('replacement logfile with longer contents\n')
    assert stream.read()==['replacement logfile with longer contents']
    assert 'old run' not in stream.lines


def test_raw_msg_content_and_unknown_topic():
    import struct
    from runtime_diagnostics import decode_raw, topic_types
    location = topic_types()['LOCATION']()
    location.position.x, location.position.y = -30.56, 51.17
    payload = location.SerializeToString()
    packet = bytearray(struct.pack('<QI', 200, 3))
    for group, topic, data in [(b'Ego_001', b'LOCATION', payload),
                               (b'Ego_001', b'TRAJECTORY', b''), (b'', b'OTHER', b'abc')]:
        for member in (group, topic, data):
            packet.extend(struct.pack('<I',len(member))+member)
    items = decode_raw(bytes(packet))
    assert items == [
        dict(timestamp=200, group='Ego_001', topic='LOCATION', size=len(payload),
             content={'position':{'x':-30.56,'y':51.17}}),
        dict(timestamp=200, group='Ego_001', topic='TRAJECTORY', size=0, content={}),
        dict(timestamp=200, group='', topic='OTHER', size=3),
    ]
