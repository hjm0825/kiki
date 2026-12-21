"""本机批量控制。客户端只能提交日常配置，专项由准入流程产生。"""
import json
import threading
import shutil

from batch_runtime import freeze,run_one
from campaign import Ledger,preview
from campaign_reports import reports,export
from view_zones import request as zones


def catalog(service):
    rows=[]
    with service.map_store.transaction(editor=True) as db:
        for i,name,label,kind in db.execute("SELECT id,name,label,type FROM editor.scenes WHERE lower(type)='sim' ORDER BY id"):
            zone='全景'
            if db.execute("SELECT 1 FROM view_members WHERE scene=?", (i,)).fetchone():
                model=zones(service.map_store,db,dict(scene_id=i))
                zone=next((z['name'] for z in model['zones'] if z['id']==model['assigned']),zone)
            rows.append(dict(id=i,name=name,category=label or '未分类',zone=zone))
    return rows


def request(service,body):
    db=Ledger(service.state)
    op=body['action']
    if op=='list':
        with db.transaction() as conn:
            configs=[dict(key=x[0],options=json.loads(x[1])) for x in conn.execute(
                'SELECT id,data FROM configs ORDER BY rowid DESC')]
            batches=[dict(batch=x[0],name=json.loads(x[1])['name'],stage=x[2]) for x in conn.execute(
                'SELECT b.id,c.data,b.stage FROM batches b JOIN configs c ON b.config=c.id ORDER BY b.rowid DESC')]
        return dict(configs=configs,batches=batches,scenes=catalog(service),
                    versions=service.module_config(dict(action='list'))['versions'],
                    free=shutil.disk_usage(service.state).free)
    if op in ('preview','save'):
        opts=body['options']
        if set(opts)!={'name','by','selected','repeats','versions'}:
            raise ValueError('只接受批次名称、范围、次数及版本')
        plan=preview(opts,catalog(service))
        reply=dict(planned=plan['planned'],pairs=plan['pairs'])
        if op=='save':
            rows=[]
            for row in plan['conditions']:
                try:
                    rows.append(freeze(service,row,opts['versions']))
                except (ValueError,KeyError,OSError) as exc:
                    raise ValueError(row['name']+' · '+str(exc)) from exc
            reply['config']=db.save(opts,rows)
        return reply
    batch=body['batch']
    if op=='progress':
        return db.progress(batch)
    if op=='report':
        return reports(db,batch)
    if op=='export':
        return export(db,batch)
    if op in ('start','resume'):
        if body.keys()-{'action','config','batch','request_id','limit','reserve','estimate'}:
            raise ValueError('禁止覆盖执行条件和录制策略')
        if op=='start':
            if any('frozen_cid' in r or 'source_sha256' in r for r in db.read(body['config'])['conditions']):
                raise ValueError('专项条件不可复用为日常批次')
            db.create(body['config'],batch)
        else:
            with db.transaction() as conn:
                current=conn.execute('SELECT stage FROM batches WHERE id=?',(batch,)).fetchone()
                if current and current['stage']!='batch':
                    raise ValueError('专项仅允许从相应准入流程续跑')
        params={k:body[k] for k in ('limit','reserve','estimate')}
        if any(type(n)!=int or n<=0 for n in params.values()):
            raise ValueError('请填写分批次数、预留空间和单次估算')
        ident=body['request_id']
        def drive():
            try:
                db.dispatch(batch,ident,lambda job:run_one(service,job),**params)
            except Exception as exc:
                with db.transaction() as conn:
                    conn.execute('UPDATE batches SET warning=? WHERE id=?',(str(exc),batch))
            finally:
                with service.lock:
                    service.dispatching=None
        with service.lock:
            if getattr(service,'dispatching',None) and service.dispatching!=(batch,ident):
                raise ValueError('已有批次在运行')
            if not getattr(service,'dispatching',None):
                if service.active_token:
                    raise ValueError('请先结束当前运行')
                db.progress(batch)
                service.dispatching=(batch,ident)
                threading.Thread(target=drive,daemon=True).start()
        return dict(batch=batch)
    raise ValueError('未知批次操作')
