"""Q21.9、15、16 的事件文件往返。标线和预置位置只用于参考姿态。"""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from adapter.adapter_core import Pose2D
from business_elements import freeze,saved
from formal import PLAN,approved,digest,require
import formal_crossing as crossing
import formal_wall_gap as wall
import formal_narrow_block as block
from formal_native_inputs import frozen_car,verify_straight
from formal_s03 import initial
from formal_scene import BUNDLE,MAP,XODR,name
from map_scenes import scene_documents
from pilot import geometry,positions
from probes.formal_s03_archive_check import workspace,setup_modules,prepare,transfer
from probes.isolated import ROOT
from release_store import digest_file


def select(r,shape):
    if r['category']!='S03':
        return
    if crossing.matches(r) and r['params']['pedestrian'] is not None:
        return crossing.inputs(r,shape)
    if wall.matches(r) and r['cases']==['S03-12']:
        return wall.inputs(r)
    if block.matches(r):
        return block.reference(r,shape,Pose2D(200.,370.,0.))


def validate(store,site,scene,row,snapshot,binding):
    shape = frozen_car()['envelope_m']
    cfg = select(row,shape)
    require(cfg and cfg['draft'] and scene.name==name(row) and scene.map_path.name==site.name
            and digest_file(scene.map_path)==XODR and (site.bundle.identity,site.bundle.map_sha256,
            site.bundle.xodr_sha256)==(BUNDLE,MAP,XODR),'事件场景或地图不符')
    geometry(site,row)
    points = positions(row)
    docs = scene_documents(site,scene.name,points,scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs,strict=True):
        require(ET.tostring(ET.parse(path).getroot())==ET.tostring(doc.getroot()),'原生任务或交通变化')
    verify_straight(site,scene,row,points,snapshot,binding,walls=cfg['barriers'])
    initial(site,snapshot,shape)
    with store.transaction() as db:
        revision,bundle,draft = saved(db,scene.scene_id)
    require(revision==1 and bundle==BUNDLE and digest(draft)==digest(cfg['draft']),'事件、版本或地图错绑')
    current = freeze(store,scene.scene_id,site,[])
    require(current['business']['revision']==revision and not current['business']['base']
            and all(digest(snapshot[k])==digest(v) for k,v in current.items()),'封存事件不符')


def exercise(api,site,row,config,cfg):
    native,binding = prepare(api,row,config,positions(row),cfg['barriers'])
    response = api.scene_config(dict(action='save_elements',scene_id=native.scene_id,draft=cfg['draft'],
                                     revision=0,bundle=BUNDLE))
    require(not response['issues'] and digest(response['draft'])==digest(cfg['draft']),'编辑器事件草稿')
    snap = api._scene_snapshot(native,binding,None)
    require(all(snap.get(k)==v for k,v in config['simulation'].items() if k!='environment_sha256'),'模拟配置')
    validate(api.map_store,site,native,row,snap,binding)
    sealed = api.scenes.seal(native,snap,binding)
    pair = dict(scene_digest=sealed.digest,native_scene_digest=native.digest)

    def again(actual,binding,condition,*,site,scene):
        validate(api.map_store,site,scene,condition,actual,binding)

    return dict(**pair,business=snap['business_sha256'],**transfer(api,row,pair,snap,binding,again))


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
            cfg = select(row,shape)
            if cfg:
                records.append(dict(cid=digest(row),positions=[i*3+j for j in (1,2,3)],
                                    clause=row['clause'],**exercise(api,site,row,config,cfg)))
    counts = Counter(r['clause'] for r in records)
    require(counts=={'Q21.9':16,'Q21.15':10,'Q21.16':8},'事件覆盖')
    return dict(plan=PLAN,source=closed.name,records=records,counts=counts,formal_executed=0,
                scope='临时文件核对，横穿按零航向设线，阻塞取后轴正好到达标线的静态参考位置。无运行时注入。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
