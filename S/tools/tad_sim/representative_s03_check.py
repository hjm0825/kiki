"""只读 103 关闭来源。在临时编辑器构造、封存、隔离重开 S03 候选。禁止派发。"""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from batch_runtime import freeze, override
from formal import INITIAL, PLAN, approved, digest, require
from formal_archive_inputs import restore
from map_scenes import persist
from module_binding import check_prepared
from native_scene import loaded_inputs, materialize
from probes.formal_s03_archive_check import workspace, setup_modules
from representative import CHANGE, SOURCE, EVIDENCE, CHECKPOINT, check_source, read
from release_store import digest_file
import representative_s03 as s03
from site_map import SiteMap


def sources():
    receipt = EVIDENCE/'checkpoint-103.json'
    require(digest_file(receipt) == CHECKPOINT, '103 关闭凭证变更')
    check_source(SOURCE, read(receipt))
    source = SOURCE/'S/runs/tad-sim'
    rows,candidates,config,_ = approved(source)
    selection = read(CHANGE/'representative/selection.json')
    selected = s03.conditions()
    entries = [item for item in selection['groups'] if item['condition']['category'] == 'S03']
    require(selection['version'] == 'Q28-R1' and selection['checkpoint'] == CHECKPOINT
            and selection['plan'] == PLAN and [e['first'] for e in entries] == list(selected),
            'S03 选样或位置 103 绑定')
    for item in entries:
        n = item['first']
        row = selected[n]
        require(item['slots'] == [n,n+1,n+2] and item['condition'] == row == rows[(n-1)//3]
                and item['cid'] == digest(row) and item['cid'] not in candidates
                and item['focus'] == row['cases'][0], '代表条件、位置或授权归属')
    return source, config, selected


def prepare(api, site, row, config):
    bundle = site.bundle.identity
    s03.geometry(site,row)
    pieces = s03.inputs(row)
    with api.map_store.transaction(editor=True) as db:
        entry = persist(api.map_store,db,'s03_'+bundle[:12],dict(revision=2,bundle_id=bundle),
                        s03.name(row),s03.positions(row))
        i = entry['scene_id']
        api.egos.create_attached(db,i)
    query = dict(scene_id=i,ego='Ego_001')
    current = api.scene_config(dict(query,action='read'))
    spec = dict(scene_id=i,versions=INITIAL,revision=2,defaults_revision=current['defaults_revision'])
    api.scene_config(dict(query,action='save',request_id='s03_'+row['id'],revision=1,
                          defaults_revision=spec['defaults_revision'],barriers=pieces['barriers'],
                          changes=config['defaults_environment']))
    binding = override(api,spec)
    for role,original in config['modules'].items():
        member = binding[role]
        require(member['rules'] and all(digest(member[k]) == digest(v) for k,v in original.items()),
                '模块原始配置和规则')
    native = api.scenes.capture(i)
    require(api.scenes.capture(i,preview=True).digest == native.digest, '场景预览与实际不符')
    snap = api._scene_snapshot(native,binding,None)
    require(all(snap.get(k) == v for k,v in config['simulation'].items() if k != 'environment_sha256'),
            '模拟配置漂移')
    checked = freeze(api,dict(id=i),[INITIAL])
    require(checked == freeze(api,dict(id=i),[INITIAL]) and checked['checked'] == [digest([binding,snap])]
            and checked['seed'] == row['seed'] and checked['sensor_seed'] == row['sensor_seed'], '通用冻结不稳定')
    # 对有解析墙的四组，将资产加入独立候选快照，不能将通用冻结视为已包含这些墙面。
    if 's03_walls' in pieces:
        snap = dict(snap,s03_walls=pieces['s03_walls'])
    info = s03.validate(snap,binding,row,site=site,scene=native)
    return native, snap, binding, spec, info, checked['checked'][0]


def reopen(api, site, row, config):
    native,snap,binding,campaign,info,checked = prepare(api,site,row,config)
    sealed = api.scenes.seal(native,snap,binding)
    actual = json.loads(json.dumps(dict(snap,scene_digest=sealed.digest,native_scene_digest=native.digest),
                                   allow_nan=False))
    with TemporaryDirectory() as folder:
        root = Path(folder)
        target = root/'copy'
        for resource in (Path('sites')/site.bundle.identity,Path('scene-snapshots')/sealed.digest):
            shutil.copytree(api.state/resource,target/resource)
        opened,scene = restore(target,actual,binding)
        require(s03.validate(actual,binding,row,site=opened,scene=scene) == info, '隔离重开后场景漂移')
        m = dict(snapshot=actual,binding=binding,record=True,campaign=campaign)
        path = materialize(scene,root/'load',m)
        require(m['weather_source']=='generated' and loaded_inputs(path)==m['loaded_inputs'],
                '气象或加载文件变化')
        check_prepared(api,SimpleNamespace(manifest=m,path=path,directory=root/'prepare'))
        require(loaded_inputs(path) == m['loaded_inputs'], '准备后加载文件变化')
        record = dict(scene_digest=sealed.digest,native_scene_digest=native.digest,
                      generic_checked=checked,candidate_checked=digest([binding,snap]),
                      binding=digest(binding),loaded=digest(m['loaded_inputs']))
    require((record['generic_checked'] == record['candidate_checked']) == ('s03_walls' not in info),
            '解析墙与通用冻结范围不一致')
    return record,info


def run():
    source,config,selected = sources()
    records = []
    with TemporaryDirectory() as folder:
        api,site = workspace(Path(folder),source,config)
        setup_modules(api,source)
        sites = {site.bundle.identity:site}
        for n,row in selected.items():
            bundle = s03.hashes(row)[0]
            if bundle not in sites:
                variant = SiteMap.publish(api.state,s03.model(row))
                require(variant.bundle.identity == bundle, '弯道地图版本')
                shutil.copyfile(variant.bundle.xodr_path,api.scenes.userdata/'data/scenario/hadmap'/variant.name)
                sites[bundle] = variant
            site = sites[bundle]
            archive,info = reopen(api,site,row,config)
            roads = s03.geo.inspect_roads(row,site,ET.parse(site.bundle.xodr_path))
            records.append(dict(positions=[n,n+1,n+2],clause=row['clause'],cid=digest(row),
                                case=row['cases'][0],params=row['params'],maps=s03.hashes(row),
                                positions_m=s03.positions(row),native_arc_segments=roads,archive=archive,
                                inputs=s03.inputs(row),condition=info))
    require(len(records)==18 and len({item['cid'] for item in records})==18
            and len({n for item in records for n in item['positions']})==54, '代表场景或位置数量')
    check_source(SOURCE,read(EVIDENCE/'checkpoint-103.json'))
    return dict(phase='Q28-R1',source=SOURCE.name,plan=PLAN,checkpoint=CHECKPOINT,
                formal_executed=0,groups=len(records),positions=3*len(records),
                scope='临时目录完成原生文件生成、封存、隔离重开及加载文件检查。四组解析墙为候选快照增量，仍需实机接入。不签发、不记正式位置。',
                records=records)


if __name__ == '__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2,allow_nan=False))
