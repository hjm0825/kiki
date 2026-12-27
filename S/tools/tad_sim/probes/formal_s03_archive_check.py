"""临时编辑器索引和正式候选封存。没有运行令牌，不加载服务或触及派发库。"""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory

from types import SimpleNamespace
from batch_runtime import override,freeze
from ego_config import EgoConfig,INITIAL
from module_binding import check_prepared
from module_parameters import parameters
from native_scene import materialize,loaded_inputs
from control import Control
from editor_scenes import EditorScenes
from first_trace import T100
from formal import PLAN,approved,digest,require
from formal_archive_inputs import restore
from formal_native_inputs import frozen_car
import formal_s03 as narrow
from formal_scene import BUNDLE,name
from map_scenes import persist
from map_store import MapStore
from pilot_yard import generate
from probes.isolated import ROOT
from site_map import SiteMap


def workspace(folder,source,config):
    user = folder/'desktop/userdata'
    index = user/'sys/scenario/simu_scene.sqlite'
    index.parent.mkdir(parents=True)
    with closing(sqlite3.connect(index)) as db,db:
        db.execute('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,info,label,sets,content,type,traffictype)')
        db.execute('CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content)')
        db.execute("INSERT INTO scenesets VALUES(1,',')")
    root = user/'data/scenario'
    (root/'scene').mkdir(parents=True)
    (root/'hadmap').mkdir()
    site = SiteMap.publish(folder,generate())
    require(site.bundle.identity==BUNDLE,'地图版本')
    shutil.copyfile(site.bundle.xodr_path,root/'hadmap'/site.name)
    catalogs = Path('native-profile/data/scenario/Catalogs')
    shutil.copytree(source/catalogs,folder/catalogs)
    api = Control.__new__(Control)
    api.vehicle,api.root,api.state,api.city = T100,ROOT,folder,object()
    api.engine_hashes = config['simulation']['native_engines']
    api.scenes = EditorScenes(user,folder/'scene-snapshots')
    api.map_store = MapStore(folder)
    return api,site


def setup_modules(api,source):
    entries = {v:parameters(source/'modules',T100,v) for v in INITIAL.values()}
    api.parameter_set = entries.__getitem__
    api.egos = EgoConfig(api.state/'ego-config.sqlite',api.parameter_set,api.scenes._row,None)
    with api.egos.transaction():
        pass


def prepare(api,row,config,points,barriers):
    with api.map_store.transaction(editor=True) as db:
        entry = persist(api.map_store,db,'formal_v1',dict(revision=2,bundle_id=BUNDLE),
                        name(row),points)
        if hasattr(api,'egos'):
            api.egos.create_attached(db,entry['scene_id'])
    i = entry['scene_id']
    binding = dict(config['modules'],**config['defaults_environment'],ego='Ego_001',revision=2,
                   scene_id=i,barriers=barriers)
    if hasattr(api,'egos'):
        request = dict(scene_id=i,ego='Ego_001')
        current = api.scene_config(dict(request,action='read'))
        api.scene_config(dict(request,action='save',request_id='q11_ego_'+row['id'],revision=1,
                              defaults_revision=current['defaults_revision'],barriers=binding['barriers'],
                              changes=config['defaults_environment']))
        binding = override(api,dict(scene_id=i,versions=INITIAL,revision=2,
                                    defaults_revision=current['defaults_revision']))
        for key,original in config['modules'].items():
            member = binding[key]
            require(member['rules'] and all(digest(member[k])==digest(v) for k,v in original.items()),
                    '实际绑定与原始配置不符')
    preview = api.scenes.capture(i,preview=True)
    native = api.scenes.capture(i)
    require(native.digest==preview.digest,'预览与原生场景不同')
    return native,binding


def archive(api,site,row,config):
    native,binding = prepare(api,row,config,narrow.positions(row),narrow.inputs(row)['barriers'])
    snap = api._scene_snapshot(native,binding,None)
    require(all(snap.get(k)==v for k,v in config['simulation'].items() if k!='environment_sha256'),
            '模拟配置漂移')
    narrow.initial(site,snap,frozen_car()['envelope_m'])
    info = narrow.validate(snap,binding,row,site=site,scene=native)
    sealed = api.scenes.seal(native,snap,binding)
    return dict(scene_digest=sealed.digest,native_scene_digest=native.digest),snap,binding,info


def transfer(api,row,pair,snap,binding,validate=narrow.validate):
    frozen = freeze(api,dict(id=snap['scene_id']),[INITIAL])
    require(frozen['checked']==[digest([binding,snap])] and frozen['revision']==2
            and frozen['seed']==row['seed'] and frozen['sensor_seed']==row['sensor_seed'],'冻结摘要')
    campaign = dict(versions=INITIAL,**{k:frozen[k] for k in ('scene_id','revision','defaults_revision')})
    actual = json.loads(json.dumps(dict(snap,**pair),allow_nan=False))
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root/'copy'
        for resource in (Path('sites')/BUNDLE,Path('scene-snapshots')/pair['scene_digest']):
            shutil.copytree(api.state/resource,target/resource)
        site,scene = restore(target,actual,binding)
        validate(actual,binding,row,site=site,scene=scene)
        m = dict(snapshot=actual,binding=binding,record=True,campaign=campaign)
        path = materialize(scene,root/'load',m)
        require(m['weather_source']=='generated' and loaded_inputs(path)==m['loaded_inputs'],
                '气象或加载文件变化')
        check_prepared(api,SimpleNamespace(manifest=m,path=path,directory=root/'prepare'))
        require(loaded_inputs(path)==m['loaded_inputs'],'准备后加载文件变化')
    return dict(checked=frozen['checked'][0],binding=digest(binding),loaded=digest(m['loaded_inputs']))


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    source = closed/'S/runs/tad-sim'
    rows,_,config,_ = approved(source)
    records = []
    with TemporaryDirectory() as folder:
        api,site = workspace(Path(folder),source,config)
        setup_modules(api,source)
        for i,row in enumerate(rows):
            if not narrow.matches(row):
                continue
            pair,snap,binding,info = archive(api,site,row,config)
            actual = json.loads(json.dumps(dict(snap,**pair),allow_nan=False))
            opened,scene = restore(api.state,actual,binding)
            require(narrow.validate(actual,binding,row,site=opened,scene=scene)==info,'重开条件不符')
            repeat = api._scene_snapshot(scene,binding,None)
            repeat['scene_digest'] = pair['native_scene_digest']
            require(digest(repeat)==digest(snap) and api.scenes.reseal(scene,json.loads(json.dumps(repeat)),binding).digest==
                    pair['scene_digest'],'二次冻结漂移')
            records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],**pair,
                                **transfer(api,row,pair,snap,binding)))
    require(len(records)==143,'固定通道范围')
    return dict(source=closed.name,plan=PLAN,formal_executed=0,records=records,
                scope='临时编辑器索引，绑定用随包参数集，引擎摘要取自预检。通用冻结、独立条件校验、隔离复制和加载文件复核，无调度或引擎启动。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
