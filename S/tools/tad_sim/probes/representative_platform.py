"""逐组选样离线核对正式入口。私有地图、编辑器、主车库和场景重开，不创建运行或派车凭据。"""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
from unittest.mock import patch

from batch_runtime import override
from formal import BATCH,INITIAL,approved,check_binding,digest,require
from formal_archive_inputs import restore
from formal_native_inputs import verify
from formal_precheck import inspect
import formal_scene
from module_binding import check_prepared
from native_scene import materialize,loaded_inputs
from probes.formal_s03_archive_check import workspace,setup_modules
from probes.formal_server import publish,prepare_row
from release_store import digest_file
from representative import SOURCE
from representative_cases import active_row,world_program
from representative_stages import inventory


def install_local_map(root,state,sites):
    """离线不连接编辑器的 9000 端口。正式预检仍须由原生地图服务实际导入。"""
    for site in sites:
        original=site.bundle.xodr_path
        dest=state/'desktop/userdata/data/scenario/hadmap'/site.name
        if not dest.is_file():
            dest.write_bytes(original.read_bytes())
        require(digest_file(dest)==digest_file(original),'同名场地冲突')


def sample(api,scene,entry,row,config):
    i=entry['id']
    ref=dict(batch=BATCH,cid=digest(row),versions=INITIAL,scene_id=i,revision=entry['revision'],
             defaults_revision=entry['defaults_revision'])
    binding=override(api,ref)
    snap=api._scene_snapshot(scene,binding,None,formal_row=row)
    require([digest([binding,snap])]==entry['checked'] and all(
            snap.get(k)==v for k,v in config['simulation'].items() if k!='environment_sha256'),
            '实际场景、T100、固定绑定或引擎漂移')
    sealed=api.scenes.seal(scene,snap,binding)
    actual=json.loads(json.dumps(dict(snap,scene_digest=sealed.digest,native_scene_digest=scene.digest),
                                  allow_nan=False))
    site,fresh=restore(api.state,actual,binding)
    formal_scene.native_site(site,fresh,row)
    verify(fresh,site,actual)
    info=formal_scene.validate(actual,binding,row)
    m=dict(mode='formal',binding=binding,snapshot=actual,record=True,recording='locked',formal=info,
           campaign=ref)
    require(active_row(m)==row,'登记后未识别条件')
    program=world_program(actual,info,row)
    with TemporaryDirectory() as scratch:
        root=Path(scratch)
        path=materialize(fresh,root/'load',m)
        require(m['weather_source']=='generated' and loaded_inputs(path)==m['loaded_inputs'],'实际加载文件变化')
        check_prepared(api,SimpleNamespace(manifest=m,path=path,directory=root/'prepare'))
    return dict(checked=entry['checked'][0],native=scene.digest,snapshot=sealed.digest,world=digest(program),
                loaded=digest(m['loaded_inputs']),configuration=digest(binding))


def check(source=SOURCE/'S/runs/tad-sim',selected=()):
    rows,candidates,config,_=approved(source)
    scopes,blocked=inventory(rows,candidates)
    chosen=[g for part in scopes[1:] for g in part.values() if not selected or g['first'] in selected]
    require(chosen and (not selected or {g['first'] for g in chosen}==set(selected)),'缺少候选或选到阻断组')
    precheck=inspect(source)
    files=source/'precheck.json'
    require(files.is_file() and precheck==json.loads(files.read_bytes()),'旧预检清单不兼容')
    with TemporaryDirectory() as scratch,patch('control.install_replay_maps',install_local_map):
        api,_=workspace(Path(scratch),source,config)
        api.lock=threading.RLock()
        api.active_token=None
        setup_modules(api,source)
        maps={}
        receipts=[]
        for g in chosen:
            row=g['condition']
            bundle=formal_scene.hashes(row)[0]
            require(not formal_scene.eligible(row,candidates)
                    and formal_scene.representative_eligible(row,candidates),'旧入口放行或代表组未接入')
            if bundle not in maps:
                maps[bundle]=publish(api,row)
            entry=prepare_row(api,None,maps[bundle],row)
            check_binding(row,entry,candidates)
            capture=api.scenes.capture(entry['id'])
            artifact=sample(api,capture,entry,row,config)
            require(entry==prepare_row(api,None,maps[bundle],row),'同一场地的两次重开不一致')
            receipts.append(dict(first=g['first'],category=row['category'],cid=digest(row),
                                 entry=digest(entry),bundle=bundle,**artifact))
        require(not (api.state/'batches.sqlite').exists() and not (api.state/'runs').exists(),'离线检查不得写运行')
    counts=Counter(v['category'] for v in receipts)
    return dict(scope='临时编辑器和已安装模块的只读核对。未调用原生地图服务，未派车，不作为实测结论。',
                precheck=precheck['record_digest'],groups=counts,maps=len(maps),
                blocked=sorted(blocked.values(),key=lambda v:v['first']),records=receipts)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=SOURCE/'S/runs/tad-sim')
    parser.add_argument('--only',type=int,nargs='+',default=[])
    args=parser.parse_args()
    print(json.dumps(check(args.source,args.only),ensure_ascii=False,indent=2,allow_nan=False))
