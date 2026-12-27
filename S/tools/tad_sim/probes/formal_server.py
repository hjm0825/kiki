"""正式档案按条件追加，按段预检。控制文件仅限隔离副本，HTTP 不接收批准结论。"""
import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import threading
import time
import traceback
import uuid
from urllib.request import urlopen

from adapter import weather
from batch_runtime import freeze,run_one
from business_map import sha
from campaign import Ledger
from control import Control,DesktopServer,Handler
from first_cases import observation
from formal import (APPROVAL,BATCH,GIB,INITIAL,approved,digest,options,register,require)
import formal_scene as scene
import formal_stop
from formal_precheck import inspect
from formal import implementation


def publish(service,row):
    if row['category'] in ('S01','S02'):
        lane=row['params']['lane_m']
        stop=formal_stop.matches(row)
        model=formal_stop.model() if stop else scene.model(lane)
        map_id='formal_v1' if lane==3 else 'formal_w'+str(round(lane*20))
        prefix='q11' if lane==3 else 'q11_w'+str(round(lane*20))
        if stop:
            map_id,prefix='formal_stop','q11_stop'
        title='Q28静障禁借' if stop else 'Q28正式综合测试场' if lane==3 else 'Q28道路'+str(lane*2)+'m'
    else:
        from representative_cases import map_source
        map_id,prefix,title,model=map_source(row)
    def maps(op,key,revision=0,**kwargs):
        return service.map_config(dict(action=op,map_id=map_id,request_id=prefix+'_'+key,
                                       revision=revision,**kwargs))
    parts=[model.raw[i:i+40000] for i in range(0,len(model.raw),40000)]
    for i,part in enumerate(parts):
        maps('part','part'+str(i),upload=prefix,part=i,sha256=sha(part),data=base64.b64encode(part).decode())
    maps('import','import',name=title,upload=prefix,count=len(parts),
         sha256=sha(model.raw),simulation=model.supplement)
    require(maps('publish','publish',1)['bundle_id']==scene.hashes(row)[0],'正式综合场')
    return maps


def restore_scenes(service,rows):
    """编辑器启动会重新扫描并排序文件。待新库就绪后再恢复已登记的正式场景。"""
    from contextlib import closing
    from xml.etree import ElementTree as ET
    import sqlite3
    chain=service.state/'prior-archives.json'
    if not chain.exists():
        return
    src=Path(json.loads(chain.read_bytes())[0])/'desktop/userdata'
    directory=service.scenes.userdata/'data/scenario/scene'
    table='sys/scenario/simu_scene.sqlite'
    from representative_cases import selected
    names={scene.name(r):scene.hashes(r)[0] for r in rows if
           scene.implemented(r) or formal_stop.matches(r) or
           (r['category'] not in ('S01','S02') and digest(r) in selected() and scene.representative_eligible(r,()))}
    with closing(sqlite3.connect((src/table).as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        records=db.execute("SELECT id,name,map,type FROM scenes WHERE name LIKE '正式S%' ORDER BY id").fetchall()
    with closing(sqlite3.connect(service.scenes.userdata/table)) as db,db:
        for i,name,road,kind in records:
            require(name in names and road=='site_'+names[name]+'.xodr' and kind=='sim','待恢复场景')
            sim=src/'data/scenario/scene'/(name+'.sim')
            traffic=ET.parse(sim).getroot().findtext('traffic')
            require(traffic and Path(traffic).name==traffic and traffic.endswith('_traffic.xml'),'交通文件')
            for original in (sim,sim.with_name(traffic)):
                require(not original.is_symlink(),'源场景链接')
                with (directory/original.name).open('xb') as stream:
                    stream.write(original.read_bytes())
            db.execute("""INSERT INTO scenes(id,name,map,path,info,label,sets,content,type,traffictype)
                        VALUES(?,?,?,?,?,'',',1,','','sim','')""",
                       (i,name,road,str(directory/sim.name),name))
            db.execute("UPDATE scenesets SET content=rtrim(coalesce(content,','),',')||','||?||',' WHERE id=1",(i,))


def prepare_row(service,ledger,maps,row):
    name=scene.name(row)
    i=maps('new_scene',row['id'],2,name=name,objects=scene.positions(row))['scene_id']
    query=dict(scene_id=i,ego='Ego_001')
    config=service.scene_config(dict(query,action='read'))
    data=scene.inputs(row)
    if config['revision']==1:
        service.scene_config(dict(query,action='save',request_id='q11_ego_'+row['id'],revision=1,
            defaults_revision=config['defaults_revision'],barriers=data['barriers'],
            changes=dict(observation=observation(),weather=dict(weather.factory(),override_file=True))))
    if row['category'] not in ('S01','S02'):
        from representative_cases import save_business
        save_business(service,i,row)
    entry=dict(id=i,name=name,category=row['category'],zone=row['zone'],scope=APPROVAL,
               frozen_cid=digest(row),bundle=scene.hashes(row)[0],implementation=implementation())
    frozen=freeze(service,entry,[INITIAL],formal_row=row)
    require(frozen==freeze(service,entry,[INITIAL],formal_row=row),'场景重开不稳定')
    if ledger is not None:
        register(ledger,BATCH,row,frozen)
    return frozen


def drive(service,out):
    def log(event,**info):
        with (out/'progress.jsonl').open('a') as f:
            print(json.dumps(dict(event=event,wall=time.time(),free=shutil.disk_usage(out).free,
                                  **info),ensure_ascii=False),file=f,flush=True)
    last_job=None
    def execute(job):
        nonlocal last_job
        last_job=job
        log('开始',slot=job['slot'],cid=job['cid'],token=job['id'],rep=job['rep'],recover=job['recover'])
        result=run_one(service,job)
        log('回读',slot=job['slot'],token=job['id'],platform=(result or {}).get('platform'),
            algorithm=(result or {}).get('algorithm'),audit=(result or {}).get('audit'))
        return result
    def capacity():
        if shutil.disk_usage(out).free<51*GIB:
            (out/'pause').touch()
        if (out/'pause').exists():
            log('暂停',reason='暂停标记或空间不足。恢复前先核对磁盘')
            while (out/'pause').exists() or shutil.disk_usage(out).free<51*GIB:
                time.sleep(3)
            log('恢复核验')
    def watch():
        while True:
            time.sleep(30)
            free=shutil.disk_usage(out).free
            log('磁盘预警' if free<80*GIB else '磁盘')
            if free<51*GIB:
                (out/'pause').touch()
            # fsync 不返回时保留写锁，不允许超时后继续发车。
            if last_job and not (out/'pause').exists():
                path=service.runs/last_job['id']
                try:
                    m=json.loads((path/'manifest.json').read_bytes())
                    from evidence_blocks import diagnostics_active
                    if m['status']=='recording':
                        target=path/'sdk.blocks'
                    elif diagnostics_active(path):
                        target=path/'diagnostics.blocks'
                    else:
                        continue
                    updated=target.stat().st_mtime if target.exists() else 0
                    idle=time.time()-max(updated,(path/'manifest.json').stat().st_mtime)
                    if idle>=120:
                        (out/'pause').touch()
                        log('录制无进展',token=path.name,idle=idle,stream=target.stem)
                except (OSError,ValueError,KeyError):
                    pass
    try:
        from formal_gate import review
        ledger=Ledger(service.state)
        rows,candidates,config,rules=approved(service.state)
        log('复核准入',scope=APPROVAL,planned=4026)
        proof=review(service.state)
        log('准入来源已核对',evidence=proof['evidence'],pilot=proof['pilot'])
        while not (out/'prepare').exists():
            time.sleep(.5)
        for _ in range(120):
            try:
                with urlopen('http://127.0.0.1:9000/hadmaplist',timeout=3) as response:
                    if json.load(response).get('data'):
                        break
            except OSError:
                pass
            time.sleep(.5)
        else:
            raise RuntimeError('原生地图服务未就绪')
        service.initialize_scenes({})
        from formal_review import review as audit
        restore_scenes(service,rows)
        checked=inspect(service.state)
        (service.state/'precheck.json').write_text(json.dumps(checked,ensure_ascii=False))
        log('逐项预检',counts=checked['counts'],digest=checked['record_digest'])
        maps={scene.hashes(rows[0])[0]:publish(service,rows[0])}
        def reopen(row,bind=True):
            bundle=scene.hashes(row)[0]
            if bundle not in maps:
                maps[bundle]=publish(service,row)
            return prepare_row(service,ledger if bind else None,maps[bundle],row)
        key=ledger.save(options(),rows)
        from formal_transition import resume_monitor
        monitor = resume_monitor(ledger, proof)
        if monitor:
            log('断点监视复核', **monitor)
        ledger.create(key,BATCH,stage='formal')
        require(ledger.progress(BATCH)['planned']==4026,'计划总数')
        ready=[r for r in rows if scene.eligible(r,candidates)]
        require(ready and ready[0]==rows[0],'首组')
        threading.Thread(target=watch,daemon=True).start()
        # 已执行过的场景可能跨段，未逐项复核前不恢复任何历史调度。
        with ledger.transaction() as db:
            past={r[0] for r in db.execute('SELECT cid FROM formal_scenes WHERE batch=?',(BATCH,))}
        require(past<={digest(r) for r in ready},'历史条件不在实现范围')
        for row in ready:
            capacity()
            if digest(row) in past:
                log('原场景重开',entry=reopen(row))
            elif formal_stop.matches(row):
                log('禁借场地重开',entry=reopen(row,False))
            elif row['clause']=='Q19.4' and row['params']['road_m']!=6:
                # 提前核对原生场地，不赋予后续段发车资格。
                log('缩窄场地重开',entry=reopen(row,False))
        # 先单独验证首组的三次真实闭环和封存，再扩为每段十组。
        for start in [0,*range(1,len(ready),10)]:
            segment=ready[start:start+(10 if start else 1)]
            capacity()
            for r in segment:
                frozen=reopen(r)
                log('重开核验',entry=frozen)
            log('预检通过',batch=BATCH,plan=key,scope=APPROVAL,first=segment[0]['id'],
                count=len(segment),version=rules['version'],positions=3*len(segment))
            if not start:
                while not (out/'dispatch').exists():
                    time.sleep(.5)
                require((out/'dispatch').read_text().strip()==APPROVAL,'派发版本')
            while True:
                capacity()
                free=shutil.disk_usage(out).free
                if free<80*GIB:
                    log('磁盘预警')
                from formal_stage import check_writer
                while True:
                    capacity()
                    probe=check_writer(service.state,200)
                    log('发车写盘检查',ok=probe['ok'],frames=len(probe['sync_ms']),max_ms=max(probe['sync_ms']))
                    if probe['ok']:
                        break
                    time.sleep(5)
                capacity()
                last_job=None
                ident=uuid.uuid4().hex
                with service.lock:
                    require(not service.active_token and not getattr(service,'dispatching',None),'调度占用')
                    service.dispatching=(BATCH,ident)
                try:
                    # 一次一车，归档后再检查磁盘及暂停标志，每十组重新预检。
                    result=ledger.dispatch(BATCH,ident,execute,limit=1,reserve=50*GIB,estimate=GIB)
                finally:
                    with service.lock:
                        service.dispatching=None
                log('归档对账',result=result,progress=ledger.progress(BATCH))
                if result['warning']:
                    if '归档暂停' not in result['warning'] and '剩余空间' not in result['warning']:
                        if last_job and result['completed']:
                            from formal_incident import recover_if_known
                            retry=recover_if_known(service.state,ledger,last_job,log)
                            if retry:
                                log('复核后复测',slot=last_job['slot'],retry=retry)
                                continue
                        log('停派',reason=result['warning'])
                        return
                    (out/'pause').touch()
                    continue
                if not result['completed']:
                    break
        log('本段结束',progress=ledger.progress(BATCH))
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
    require(out.name.startswith('s-q11-') and args.state.resolve()==root/'runs/tad-sim'
            and os.environ.get('HOME')==str(out/'home') and os.environ.get('ROS_DOMAIN_ID')=='71'
            and os.environ.get('ROS_LOCALHOST_ONLY')=='1' and not (out/'progress.jsonl').exists(),
            '须新建隔离副本')
    with DesktopServer(('127.0.0.1',8786),Handler) as server:
        server.control=Control(root,args.state,args.data,'http://127.0.0.1:8302')
        threading.Thread(target=drive,args=(server.control,out),daemon=True).start()
        server.serve_forever()
