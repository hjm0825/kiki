"""通过发行版 9000 场景服务保存、重开 T100，再由实际协调器重置。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from urllib.request import Request, urlopen

from editor_scenes import EditorScenes
from timing import wait_until


def post(action, body):
    request = Request('http://127.0.0.1:9000/' + action + '/v2',
                      data=json.dumps(body, ensure_ascii=False).encode(),
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=35) as response:
        return json.load(response)


def save(control, user):
    out = control.root.parent
    control.scenes = EditorScenes(user, control.state/'scene-snapshots')
    control.scenes.seed_examples()
    with sqlite3.connect(user / 'sys/scenario/simu_scene.sqlite') as db:
        original, = db.execute("SELECT id FROM scenes WHERE name='横车穿行'").fetchone()
    source = control.scenes._row(original)[1]
    before = source.read_bytes()
    world = post('openscene', dict(id=original))
    (out / 'open.json').write_text(json.dumps(world, ensure_ascii=False))
    assert 'sim' in world
    map_name = world['sim']['map']['file']
    world['infos'] = dict(type='sim')
    name = '尺寸异常样例'
    body = dict(id=-1, name=name, info='隔离试验', map=map_name, content=json.dumps(world, ensure_ascii=False))
    reply = post('savescene', body)
    (out / 'save.json').write_text(json.dumps(reply, ensure_ascii=False))
    assert int(reply['err']) == 0, reply
    bad = int(reply['id'])
    path = control.scenes._row(bad)[1]
    xml = path.read_bytes()
    diff = control.scene_geometry(dict(id=bad))
    assert diff['status'] == 'center_as_size', diff
    try:
        control.scene_geometry(dict(action='begin', id=bad, name=name))
    except ValueError as error:
        assert '原件' in str(error)
    else:
        raise AssertionError('原件没有受到保护')
    name = '尺寸修正副本'
    ticket = control.scene_geometry(dict(action='begin', id=-1, name=name))
    reloaded = post('openscene', dict(id=bad))
    reloaded['infos'] = dict(type='sim')
    body.update(name=name, content=json.dumps(reloaded, ensure_ascii=False))
    reply = post('savescene', body)
    assert int(reply['err']) == 0, reply
    new = int(reply['id'])
    fixed = control.scene_geometry(dict(action='finish', id=new, **ticket))
    assert fixed['corrected'] and new != bad
    assert post('openscene', dict(id=new))['sim']['planner']
    assert control.scene_geometry(dict(id=new))['status'] == 'valid'
    assert source.read_bytes() == before and path.read_bytes() == xml
    return new, dict(original=diff, saved=fixed, original_sha256=hashlib.sha256(xml).hexdigest(),
                     originals_unchanged=True)


def probe(control, app):
    out = control.root.parent
    user = control.state/'desktop/geometry'
    sysdir = user/'sys/scenario'
    shutil.copytree(app/'scenario', sysdir)
    for owner in ('sys', 'data'):
        name = owner + '/scenario/Catalogs'
        shutil.copytree(control.state/'native-profile'/name, user/name)
    for folder in ('hadmap', 'scene'):
        (user/'data/scenario'/folder).mkdir()
    city = 'hadmap/sim_map_downtown_001.xodr'
    shutil.copyfile(sysdir/city, user/'data/scenario'/city)
    service = app/'service'
    with (out / 'scenes.log').open('wb') as log:
        child = subprocess.Popen([service / 'txSimService', '--scenario_dir=' + str(sysdir),
                                  '--app_dir=' + str(user), '--service_dir=' + str(service / 'scenario_service')],
                                 env=dict(os.environ, LD_LIBRARY_PATH=str(service / 'simdeps')),
                                 stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                if child.poll() is not None:
                    raise RuntimeError('原生场景服务提前结束')
                try:
                    with urlopen('http://127.0.0.1:9000/hadmapdata?cmd=loadhadmap&mapname=sim_map_downtown_001.xodr',
                                 timeout=10):
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError('场景服务未就绪')
            ident, report = save(control, user)
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)
    token = control.prepare({'scene_id': ident, 'record': True})['token']
    job = control.sessions[token]
    control.start(dict(token=token))
    try:
        wait_until(control, job, 3000)
    finally:
        control.stop(dict(token=token))
    sdk = json.loads((control.runs/token/'sdk-execution.json').read_bytes())
    report.update(run_id=token, steps=sdk['steps'], measured=sdk['native_reset']['measured_geometry'])
    return report
