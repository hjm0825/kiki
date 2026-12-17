"""原生天气、仿真暂停与真实步进的隔离试验。"""
import json
from pathlib import Path
import sqlite3
import time
from xml.etree import ElementTree as ET

from world import rows


def weather_message():
    # v1.0.0 common/message/environment.proto 的字段子集。保留原始字节供复核。
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
    schema = descriptor_pb2.FileDescriptorProto(name='readback.proto', syntax='proto3')
    fog = schema.message_type.add(name='Fog')
    fog.field.add(name='visibility', number=1, type=1)
    rain = schema.message_type.add(name='Precipitation')
    rain.field.add(name='intensity', number=1, type=1)
    rain.field.add(name='type', number=2, type=5)
    env = schema.message_type.add(name='EnvironmentalConditions')
    env.field.add(name='precipitation', number=8, type=11, type_name='.Precipitation')
    env.field.add(name='fog', number=9, type=11, type_name='.Fog')
    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName(env.name))


def configure_weather(service, config, state):
    template = (service / 'local_service.config.in').read_text()
    native = next(c for c in json.loads(template.replace('@{InstallDirectory}', str(service)))['defaultLaunch']
                  if c['name'] == 'Enviroment')
    config['configs'].append(native)
    config['scheme']['schemes'][-1]['modules'].append(dict(name=native['name'], priority=50))
    directory = state / 'desktop/userdata/data/scenario/scene'
    scene = directory / '横车穿行.sim'
    xml = ET.parse(scene)
    ET.SubElement(xml.getroot(), 'environment').text = 'weather.xml'
    xml.write(scene, encoding='utf-8', xml_declaration=True)
    doc = ET.fromstring('<OpenSCENARIO><FileHeader revMajor="1" revMinor="0" '
                        'date="2026-12-17T10:00:00" author="S" /><Catalog /></OpenSCENARIO>')
    for i, (ms, visibility, kind, intensity) in enumerate([(0, 30000, 'dry', 0), (4000, 120, 'rain', .8)]):
        env = ET.SubElement(doc.find('Catalog'), 'Environment', name='Environment' + str(i))
        params = ET.SubElement(env, 'ParameterDeclarations')
        ET.SubElement(params, 'ParameterDeclaration', name='TimeStamp', parameterType='integer', value=str(ms))
        ET.SubElement(env, 'TimeOfDay', animation='false', dateTime=f'2023-03-20T14:30:0{4*i}.000')
        weather = ET.SubElement(env, 'Weather', cloudState='cloudy')
        ET.SubElement(weather, 'Sun', azimuth='10000', elevation='40', intensity='20')
        ET.SubElement(weather, 'Fog', visualRange=str(visibility))
        ET.SubElement(weather, 'Precipitation', intensity=str(intensity), precipitationType=kind)
        ET.SubElement(env, 'RoadCondition', frictionScaleFactor='1')
    ET.ElementTree(doc).write(directory / 'weather.xml', encoding='utf-8', xml_declaration=True)


def wait_until(control, job, ms):
    deadline = time.monotonic() + 90
    while not job.completed.wait(.05):
        if (control.latest(job).get('packet') or {}).get('sample_ms', -1) >= ms:
            return
        if time.monotonic() > deadline:
            break
    raise RuntimeError(job.error or f'未推进到 {ms} ms')


def archived(path):
    with sqlite3.connect(f'file:{path}/history.db?mode=ro', uri=True) as db:
        return {t: json.loads(raw) for t, raw in db.execute('SELECT t,data FROM frames ORDER BY t')}


def probe(control):
    out = control.root.parent
    request = dict(token=control.prepare({'scene_id': 2, 'record': True})['token'])
    token = request['token']
    job = control.sessions[token]
    control.start(request)
    try:
        wait_until(control, job, 5500)
        control.pause(request)
        pause = rows(out)
        start = time.monotonic()
        time.sleep(3)
        assert rows(out) == pause
        elapsed = time.monotonic() - start
        t = pause[-1]['ms']
        steps = []
        for _ in range(11):
            control.command('step', {}, timeout=10)
            steps.append(rows(out)[-1]['ms'])
        time.sleep(.3)
        assert len(rows(out)) == len(pause) + 11 and steps == list(range(t + 50, t + 551, 50))
        control.resume(request)
        wait_until(control, job, t + 2300)
    finally:
        control.stop(request)
    if job.error:
        raise RuntimeError(job.error)
    frames = archived(control.runs / token)
    native = rows(out)
    assert all(ms in frames for ms in [t, *steps])
    return dict(run_id=token, pause_at=t, frozen_wall=elapsed, steps=steps, end=native[-1]['ms'],
                weather=[{k: r.get(k) for k in ('ms', 'weather', 'payload')} for r in native
                         if r['ms'] in (0, 50, 4000, 5000, 5050, 6000)],
                controls=[dict(ms=ms, speed=frames[ms]['speed'], tracker=frames[ms]['tracker_reason'],
                               **frames[ms]['control']) for ms in (t, t+50, t+100, t+550, t+1800)])


def navigation(control):
    import os
    import subprocess
    out = control.root.parent
    command = ['bash', '-ec', """
        source /opt/ros/humble/setup.bash
        prefix="$PWD/runs/tad-sim/modules/P1_Planning/install"
        COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
        exec /usr/bin/python3 -B tools/tad_sim/probes/ros_readback.py "$@"
    """, 'readback']
    with (out / 'ros_readback.log').open('wb') as stream:
        subprocess.run(command + [str(out / 'self.json'), 'self'], timeout=20, check=True,
                       env=dict(os.environ, ROS_DOMAIN_ID='33'), stdout=stream, stderr=subprocess.STDOUT)
        token = control.prepare({'scene_id': 2, 'record': True})['token']
        job = control.sessions[token]
        control.start(dict(token=token))
        try:
            wait_until(control, job, 500)
            subprocess.run(command + [str(out / 'nav.json'), 'nav'], timeout=90, check=True,
                           stdout=stream, stderr=subprocess.STDOUT)
            wait_until(control, job, 14200)
        finally:
            control.stop(dict(token=token))
    if job.error:
        raise RuntimeError(job.error)
    run = control.runs / token
    frames = archived(run)
    params = json.loads((out / 'parameters.json').read_text())
    nav = json.loads((out / 'nav.json').read_text())
    return dict(run_id=token, self_only=json.loads((out / 'self.json').read_text()),
                parameters={k: len(v) for k, v in params.items()}, events=nav['events'],
                speed={int(t): f['speed'] for t, f in frames.items() if t >= 5500 and t % 500 == 0})
