"""S04 临时封存副本。分别保留原生快照与加载前复核的真实拒绝，不派发。"""
from collections import Counter
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS

import yaml
from batch_runtime import override
from business_elements import InvalidDraft
from control import scene_task,traffic_inputs
from ego_config import INITIAL
from formal import PLAN,approved,digest,require
from formal_archive_inputs import restore
import formal_follow as follow
from formal_follow_freeze import candidate
from formal_follow_scene import native_site,positions,validate
from formal_native_inputs import frozen_car
from formal_scene import BUNDLE
from module_binding import check_prepared
from native_scene import loaded_inputs,materialize
from probes.formal_s03_archive_check import workspace,setup_modules,prepare,transfer
from probes.isolated import ROOT


def snapshot(api,site,scene,binding,row,shape):
    native_site(site,scene,row)
    require(not binding['barriers'] and binding['scene_id']==scene.scene_id and binding['ego']=='Ego_001',
            '前车绑定')
    task = scene_task(scene,site,yaml.safe_load(api.vehicle.read_text()),goal_wgs84=None)
    snap = dict(api.resources(site),**task,scene_digest=scene.digest,scene_name=scene.name,
                map_name=site.name,scene_id=scene.scene_id,barriers=[],**traffic_inputs(scene))
    snap.update(candidate(api.map_store,scene.scene_id,site,row,shape,native=snap['scene_objects']))
    proof = validate(api.map_store,site,scene,row,shape,snap,binding)
    require(proof['condition_sha256']==digest(row) and proof['independent_authorization']=='不适用','前车身份')
    return snap


def boundary(fn,issues,expected=None):
    try:
        actual = fn()
    except InvalidDraft as e:
        require(len(issues)==1 and issues==e.info['issues'],'非预期业务拒绝')
        return '冻结拒绝'
    require(not issues and actual==expected and digest(actual)==digest(expected),'原有结果与候选不一致')
    return '通过'


def exercise(api,site,row,config,shape):
    scene,binding = prepare(api,row,config,positions(row),[])
    i = scene.scene_id
    draft = follow.inputs(row)['draft']
    saved = api.scene_config(dict(action='save_elements',scene_id=i,draft=draft,revision=0,bundle=BUNDLE))
    require(saved['revision']==1 and digest(saved['draft'])==digest(draft),'草稿')
    snap = snapshot(api,site,scene,binding,row,shape)
    original = boundary(lambda:api._scene_snapshot(scene,binding,None),saved['issues'],snap)
    sealed = api.scenes.seal(scene,snap,binding)
    settings = api.scene_config(dict(scene_id=i,ego='Ego_001'))
    campaign = dict(versions=INITIAL,scene_id=i,revision=settings['revision'],defaults_revision=settings['defaults_revision'])
    again = api.scenes.capture(i,preview=True)
    second = override(api,campaign)
    require(second==binding and campaign['revision']==2 and snap['traffic_random_seed']==row['seed']
            and binding['observation']['seed']==row['sensor_seed'] and
            digest(snapshot(api,site,again,second,row,shape))==digest(snap),'重开后快照漂移')
    current = dict(snap,scene_digest=sealed.digest,native_scene_digest=scene.digest)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root/'copy'
        for item in (Path('sites')/BUNDLE,Path('scene-snapshots')/sealed.digest):
            shutil.copytree(api.state/item,target/item)
        restored,native = restore(target,current,binding)
        validate(api.map_store,restored,native,row,shape,current,binding)
        manifest = dict(snapshot=current,binding=binding,record=True,campaign=campaign)
        path = materialize(native,root/'load',manifest)
        require(manifest['weather_source']=='generated' and loaded_inputs(path)==manifest['loaded_inputs'],
                '加载文件漂移')
        prepared = boundary(lambda:check_prepared(api,NS(manifest=manifest,path=path,directory=root/'prepare')),
                            saved['issues'])
        require(prepared==original and loaded_inputs(path)==manifest['loaded_inputs'],'复核结果或文件内容变化')
    if original=='通过':
        def verify(actual,binding,condition,*,site,scene):
            return validate(api.map_store,site,scene,condition,shape,actual,binding)
        reference = transfer(api,row,dict(scene_digest=sealed.digest,native_scene_digest=scene.digest),
                             snap,binding,verify)
        require(reference==dict(checked=digest([binding,snap]),binding=digest(binding),
                                loaded=digest(manifest['loaded_inputs'])),'同一原生文件双路径摘要不一致')
    return dict(native=scene.digest,sealed=sealed.digest,binding=digest(binding),
                same_file_reference=original=='通过',snapshot_status=original,prepared_status=prepared,issues=saved['issues'],
                checked=digest([binding,snap]),business=snap['business_sha256'],loaded=digest(manifest['loaded_inputs']))


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    source = closed/'S/runs/tad-sim'
    rows,_,config,_ = approved(source)
    shape = frozen_car()['envelope_m']
    records = []
    with TemporaryDirectory() as folder:
        api,site = workspace(Path(folder),source,config)
        setup_modules(api,source)
        for i,row in enumerate(rows):
            if row['category']=='S04' and follow.matches(row):
                records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],
                                    **exercise(api,site,row,config,shape)))
    counts = Counter(v['prepared_status'] for v in records)
    require(counts=={'通过':25,'冻结拒绝':87},'跟车范围变化')
    return dict(plan=PLAN,source=closed.name,records=records,counts=counts,formal_executed=0,
                scope='独立候选快照与两处原有业务冻结核对。未更改冻结规则，未加载 SDK。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
