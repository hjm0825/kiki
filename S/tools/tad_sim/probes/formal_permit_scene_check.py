"""只创建临时场景文件和临时业务库，核对双入口与 13–15 号试跑配置。"""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from adapter.traffic_map import project
from business_elements import freeze,write
from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_native_inputs import frozen_car
from formal_permit_scene import draft,positions,validate
from formal_permits import disposition
from formal_scene import BUNDLE,name
from history import read_run
from map_scenes import scene_documents
from map_store import MapStore
from native_scene import scene_task,traffic_inputs
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def private(folder,site,row,config,scene_id):
    store = MapStore(folder)
    scene = SimpleNamespace(scene_id=scene_id,name=name(row),map_path=folder/site.name,
                            scenario_path=folder/'task.sim',traffic_path=folder/'traffic.xml')
    if not scene.map_path.exists():
        scene.map_path.write_bytes(site.bundle.xodr_path.read_bytes())
    docs = scene_documents(site,scene.name,positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        doc.write(path,encoding='utf-8')
    with store.transaction() as db:
        write(db,scene_id,0,BUNDLE,draft(row))
    data = freeze(store,scene_id,site,[])
    snapshot = dict(scene_task(scene,site,frozen_car()),**traffic_inputs(scene),scene_name=scene.name,
                    scene_id=scene_id,step_ms=config['step_ms'],bundle_id=site.bundle.identity,
                    map_sha256=site.bundle.map_sha256,xodr_sha256=site.bundle.xodr_sha256,
                    model_sha256=config['simulation']['model_sha256'],barriers=[],**data)
    binding = dict(config['modules'],**config['defaults_environment'],scene_id=scene_id,ego='Ego_001',barriers=[])
    return store,scene,snapshot,binding


def check(closed,folder):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    rows = approved(state)[0]
    site = SiteMap.load(state,BUNDLE)
    config = json.loads((folder/'preflight.json').read_bytes())
    previous = folder/'permit-check-21-flow.json'
    old = json.loads(previous.read_bytes())
    require(old['plan']==PLAN and old['bundle']==BUNDLE and old['formal_executed']==0,'旧许可报告')
    by_cid = {item['cid']:item for item in old['cases']}
    pilots = {item['cid']:item for item in old['pilot']}
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'原试跑复核')
    records = []
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        for i,row in enumerate(rows):
            if row['category']!='S05' or disposition(row)!='单次访问':
                continue
            store,scene,snap,binding = private(tmp,site,row,config,i+1)
            meta = validate(store,site,scene,row,snap,binding)
            cid = meta['condition_sha256']
            ref = by_cid[cid]
            business = snap['business']
            path,items = project(site.bundle.effective_path,tmp,business['elements'])
            require(items==old['projected'] and digest(json.loads(path.read_bytes()))==old['projection_sha256']
                    and digest(dict(elements=business['elements'],events=business['draft']['events']))==ref['program_sha256']
                    and ref['positions']==[3*i+j for j in (1,2,3)],'投影、事件或位置变化')
            slot = None
            if cid in pilots:
                entry = pilots.pop(cid)
                token = entry['token']
                root = ROOT.parent/PILOT/'runs'
                require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal'))
                        and digest(reviews[token])==entry['review_digest'],'试跑复核')
                run = read_run(root,token)
                require(run.locked and run.status=='complete' and entry['manifest']==digest_file(run.path/'manifest.json')
                        and run.manifest['pilot']['condition_sha256']==cid,'试跑身份')
                pilot = run.manifest['snapshot']
                for k in ('business','business_sha256','start_pose','goal_pose','goal_wgs84','ego_geometry'):
                    require(digest(snap[k])==digest(pilot[k]),'试跑差异 '+k)
                slot = entry['slot']
            records.append(dict(cid=cid,positions=ref['positions'],entry=ref['entry'],road=meta['roads'][0],
                                business=snap['business_sha256'],start=snap['start_pose'],goal=snap['goal_pose'],pilot=slot))
    require(not pilots and Counter(x['entry'] for x in records)=={'1':10,'2':10},'覆盖或试跑对应')
    return dict(plan=PLAN,records=records,source=closed.name,previous=digest_file(previous),formal_executed=0,
                scope='双入口原生文件、临时业务库和地图投影，不含节点启动、P1 收讫或放行验证。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
