"""Read the loaded rear axle and reject a changed pose before SDK dispatch."""
import json
import math
import shutil
import uuid
from xml.etree import ElementTree as ET

from roads_probe import fixture
from site_map import SiteMap
from straight import scene_copy
from timing import archived


def probe(control):
    site=SiteMap.publish(control.state,fixture())
    folder=control.state/'desktop/userdata/data/scenario'
    shutil.copyfile(site.bundle.xodr_path,folder/'hadmap'/site.name)
    wanted=[10.,1.5,math.pi]
    scene_copy(control,site,site.name,start_pose=wanted)
    control.scene_config(dict(scene_id=3,ego='Ego_001',action='create',request_id='new',revision=0,defaults_revision=0))

    def prepare():
        token=uuid.uuid4().hex
        control.prepare_v2(dict(mode='manual',request_id=token,scene_id=3,revision=1))
        return control.sessions[token]

    job=prepare()
    saved=job.manifest['snapshot']['start_pose']
    control.start(dict(token=job.token))
    if not job.completed.wait(60):
        control.stop(dict(token=job.token))
        raise RuntimeError('任务未在隔离试验时限内结束')
    if job.error:
        raise RuntimeError(job.error)
    run=control.runs/job.token
    first=archived(run)[0.]
    actual=[first[k] for k in ('x','y','yaw')]
    for pose in (saved,actual):
        assert math.dist(pose[:2],wanted[:2])<.001 and abs(math.remainder(pose[2]-wanted[2],math.tau))<.002
    sdk=json.loads((run/'sdk-execution.json').read_bytes())
    outcome=json.loads((run/'manifest.json').read_bytes())['outcome']
    assert sdk['task_start_ms'] is not None and not outcome['collision']
    negative=prepare()
    # Fault in the isolated native copy only. Preserve the scene library and prepared pose.
    doc=ET.parse(negative.path)
    for angle in doc.findall('.//theta'):
        angle.text=str(float(angle.text)+.01)
    doc.write(negative.path,encoding='utf-8',xml_declaration=True)
    control.start(dict(token=negative.token))
    if not negative.completed.wait(60):
        control.stop(dict(token=negative.token))
        raise RuntimeError('未拦截初始位姿漂移')
    assert '初始朝向与保存位姿不一致' in negative.error
    assert not (control.runs/negative.token/'sdk-execution.json').exists()
    return dict(run=job.token,wanted=wanted,saved=saved,actual=actual,
                steps=sdk['steps'],task_start_ms=sdk['task_start_ms'],outcome=outcome,
                negative=negative.token,error=negative.error)
