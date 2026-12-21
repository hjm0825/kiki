"""仅用于 /tmp 新建试跑副本。沿用 Control 与原生调度，HTTP 不开放专项建批。"""
import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import time
import traceback
import uuid

from batch_runtime import freeze,run_one
from campaign import Ledger
from business_map import sha
from control import Control, DesktopServer, Handler
from pilot import (BUNDLE, CHECKS, INITIAL, REASONS, check_plan, digest, inputs, name,
                   observation, positions, require, selected, weather)
from pilot_yard import generate


def install(service,rows):
    model=generate()
    def maps(op,key,revision=0,**args):
        return service.map_config(dict(action=op,map_id='pilot_v1',request_id='pilot_'+key,
                                       revision=revision,**args))
    parts=[model.raw[n:n+40000] for n in range(0,len(model.raw),40000)]
    for i,part in enumerate(parts):
        maps('part','part'+str(i),upload='pilot',part=i,sha256=sha(part),data=base64.b64encode(part).decode())
    maps('import','import',name='Q28综合测试场',upload='pilot',count=len(parts),
         sha256=sha(model.raw),simulation=model.supplement)
    require(maps('publish','publish',1)['bundle_id']==BUNDLE,'发布地图')
    catalog=[]
    for row,why in zip(rows,REASONS,strict=True):
        i=maps('new_scene',row['id'],2,name=name(row),objects=positions(row))['scene_id']
        query=dict(scene_id=i,ego='Ego_001')
        config=service.scene_config(dict(query,action='read'))
        data=inputs(row)
        if config['revision']==1:
            service.scene_config(dict(query,action='save',request_id='pilot_ego_'+row['id'],revision=1,
                defaults_revision=config['defaults_revision'],barriers=data['barriers'],
                changes=dict(observation=observation(),weather=dict(weather.factory(),override_file=True))))
        if data['draft'] and not service.scene_config(dict(action='elements',scene_id=i))['revision']:
            saved=service.scene_config(dict(action='save_elements',scene_id=i,revision=0,bundle=BUNDLE,
                                            draft=data['draft']))
            require(not saved['issues'],str(saved['issues']))
        entry=dict(id=i,name=name(row),category=row['category'],zone=row['zone'],condition=row,
                   trigger='fixed' if row['category'] in ('S01','S02','S03','S04') else 'conditional',
                   frozen_cid=digest(row),bundle=BUNDLE,reason=why)
        catalog.append(freeze(service,entry,[INITIAL],pilot_row=row))
    return catalog


def restore(service,ledger,out):
    """仅从已结束的试跑快照恢复诊断缺步的场景，绝不重写原始位置。"""
    from history import read_run
    prior=[json.loads(line) for line in (out/'original-progress.jsonl').read_text().splitlines()]
    batch,=[e['batch'] for e in prior if e['event']=='已准入']
    plan=json.loads((out/'original-plan.json').read_bytes())
    check_plan(plan)
    require(ledger.read(digest(plan))==plan,'试跑台账与原始清单')
    jobs=ledger.positions(batch)
    require(len(jobs)==27 and all(j['kind']=='original' and j['result'] for j in jobs),'原始位置')
    targets=[]
    for job in jobs:
        result=job['result']
        if result['audit']=='verified':
            continue
        row=job['data']
        run=read_run(service.runs,result['run_id'])
        gaps=result.get('gaps')
        require(run.locked and run.status=='complete' and run.manifest['mode']=='pilot'
                and run.manifest['campaign']['slot']==job['slot'] and job['cid']==digest(row)
                and result['audit']=='missing' and gaps and all(g['channel']=='diagnostics' for g in gaps)
                and run.audit()['gaps']==gaps,'仅复测已核实的诊断缺步')
        scene=service.scenes.restore(run.manifest['snapshot']['scene_digest'])
        require(scene.name==row['name'] and scene.scene_id==row['id'] and scene.map_path.name==
                'site_'+BUNDLE+'.xodr','复测原生场景')
        userdata=service.scenes.userdata
        folder=userdata/'data/scenario/scene'
        with sqlite3.connect(userdata/'sys/scenario/simu_scene.sqlite') as db:
            for f in (scene.scenario_path,scene.traffic_path):
                with (folder/f.name).open('xb') as stream:
                    stream.write(f.read_bytes())
            db.execute("""INSERT INTO scenes(id,name,map,path,info,label,sets,content,type,traffictype)
                       VALUES(?,?,?,?,'','',',1,','','sim','')""",
                       (scene.scene_id,scene.name,scene.map_path.name,str(folder/scene.scenario_path.name)))
            db.execute("UPDATE scenesets SET content=rtrim(coalesce(content,','),',')||','||?||',' WHERE id=1",
                       (scene.scene_id,))
        require(freeze(service,row,[INITIAL],pilot_row=row['condition'])==row,'重开场景、参数与版本')
        targets.append(job['slot'])
    require(targets,'缺少需要复测的位置')
    ledger.create(digest(plan),batch,stage='pilot')
    return batch,plan,{slot:ledger.retest(slot) for slot in targets}


def drive(service,out):
    def log(event,**args):
        with (out/'progress.jsonl').open('a') as file:
            print(json.dumps(dict(event=event,wall=time.time(),**args),ensure_ascii=False),file=file)
    def execute(job):
        start=time.monotonic()
        free=shutil.disk_usage(out).free
        log('开始',slot=job['slot'],token=job['id'],free=free)
        result=run_one(service,job)
        log('结束',slot=job['slot'],token=job['id'],elapsed_s=time.monotonic()-start,
            platform=(result or {}).get('platform'),free=shutil.disk_usage(out).free)
        return result
    try:
        while not (out/'prepare').exists():
            time.sleep(.5)
        from urllib.request import urlopen
        for _ in range(120):
            try:
                with urlopen('http://127.0.0.1:9000/hadmaplist',timeout=3) as response:
                    if json.load(response).get('data'):
                        break
            except OSError:
                time.sleep(.5)
        else:
            raise RuntimeError('原生地图服务未就绪')
        rows=selected(service.state/'pilot-source.gz')
        ledger=Ledger(service.state)
        retests={}
        if (out/'original-plan.json').exists():
            # 在空编辑器库中登记已归档的地图，不重新发布地图版本。
            service.initialize_scenes({})
            batch,plan,retests=restore(service,ledger,out)
            log('新增复测',slots=retests)
        else:
            catalog=install(service,rows)
            options=dict(name='Q28九类试跑',by='id',selected=[r['id'] for r in catalog],
                         repeats=1,versions=[INITIAL])
            key=ledger.save(options,catalog)
            plan=ledger.read(key)
            check_plan(plan)
            log('已重开',key=key)
            batch='pilot-'+uuid.uuid4().hex
            ledger.create(key,batch,stage='pilot')
        (out/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
        log('已准入',batch=batch,checks=CHECKS)
        part=1
        while any(not j['result'] for j in ledger.positions(batch)):
            marker=out/('dispatch' if part==1 else f'dispatch-{part}')
            while not marker.exists():
                time.sleep(.5)
            limit=int(marker.read_text())
            if retests:
                require(limit==len(retests),'仅分派新增复测')
            ident=uuid.uuid4().hex if retests else batch if part==1 else f'{batch}-{part}'
            with service.lock:
                require(not service.active_token and not getattr(service,'dispatching',None),'调度占用')
                service.dispatching=(batch,ident)
            try:
                result=ledger.dispatch(batch,ident,execute,limit=limit,reserve=50*2**30,estimate=2**30)
                log('分派结束',result=result)
            finally:
                with service.lock:
                    service.dispatching=None
            part+=1
    except Exception:
        log('异常',error=traceback.format_exc())
        traceback.print_exc()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--state',type=Path,required=True)
    parser.add_argument('--data',type=Path,required=True)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[3]
    out=root.parent
    require(out.parent==Path('/tmp') and out.name.startswith('s-q28-') and
            args.state.resolve()==root/'runs/tad-sim' and os.environ.get('HOME')==str(out/'home')
            and os.environ.get('ROS_LOCALHOST_ONLY')=='1' and os.environ.get('ROS_DOMAIN_ID')=='71'
            and not (out/'progress.jsonl').exists(),'须新建隔离副本')
    with DesktopServer(('127.0.0.1',8786),Handler) as server:
        server.control=Control(root,args.state,args.data,'http://127.0.0.1:8302')
        threading.Thread(target=drive,args=(server.control,out),daemon=True).start()
        server.serve_forever()
