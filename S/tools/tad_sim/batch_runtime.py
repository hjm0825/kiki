"""批量执行沿用原生场景、主车绑定、SDK 回执和锁定历史。"""
from module_binding import bind_config, digest
from history import read_run


def override(service, spec):
    i = spec['scene_id']
    selected = service.scene_config(dict(scene_id=i,ego='Ego_001',action='batch',
        revision=spec['revision'],defaults_revision=spec['defaults_revision'],
        changes={k:dict(version=v) for k,v in spec['versions'].items()}))
    return bind_config(service,i,spec['revision'],selected)


def freeze(service, row, versions, *, pilot_row=None, formal_row=None):
    i = row['id']
    config = service.scene_config(dict(scene_id=i,ego='Ego_001'))
    scene = service.scenes.capture(i,preview=True)
    spec = dict(scene_id=i,revision=config['revision'],defaults_revision=config['defaults_revision'])
    bindings = [override(service,dict(spec,versions=v)) for v in versions]
    if formal_row is not None:
        snapshot = service._scene_snapshot(scene,bindings[0],None,formal_row=formal_row)
    elif pilot_row is None:
        snapshot = service._scene_snapshot(scene, bindings[0], None)
    else:
        snapshot = service._scene_snapshot(scene, bindings[0], None, pilot_row=pilot_row)
    return dict(row, **spec, seed=snapshot['traffic_random_seed'],
                sensor_seed=bindings[0]['observation']['seed'],
                checked=[digest([b,snapshot]) for b in bindings])


def reference(job):
    return {k:job[k] for k in ('batch','cid','rep','side','kind','versions','slot')}


def run_one(service, job):
    token, row = job['id'], job['data']
    if job['stage']=='formal':
        from formal import approved,check_binding,require
        from formal_gate import check_stamp
        check_stamp(service.state,job['rules']['evidence'])
        row=job['formal_scene']
        check_binding(job['data'],row,approved(service.state)[1])
        require(job['cid']==digest(job['data']),'场景摘要')
    ref = dict(reference(job),scene_id=row['id'],revision=row['revision'],
               defaults_revision=row['defaults_revision'])
    if not job['recover']:
        binding = override(service,ref)
        if job['stage'] != 'batch' and any(not binding[r]['identity']['frozen'] or binding[r]['overrides']
                                           for r in ('planning','control')):
            raise ValueError('专项需要冻结版本和原始参数')
        body = dict(request_id=token, mode=job['stage'], scene_id=row['id'], campaign=ref,
                    record=True, recording='locked', checked_digest=row['checked'][job['side']],
                    version=binding['planning']['identity']['registration'],
                    control=binding['control']['identity']['registration'])
        if job['stage']=='pilot':
            body['pilot_row']=row['condition']
        if job['stage']=='formal':
            body['formal_row']=job['data']
        service.prepare(body,binding=binding,signature=digest(body))
        session = service.sessions[token]
        try:
            service.start(dict(token=token))
            if job['stage']=='formal' and job['data']['clause']=='Q26.8':
                from representative_freeze import watch
                watch(service,session)
            session.completed.wait()
            if job['stage']!='formal' and '调度恢复失败' in session.error:
                raise ValueError(session.error)
        finally:
            service.release(dict(token=token))
    from retention import active
    from evidence_blocks import diagnostics_active
    path = service.runs/token
    if active(path) or diagnostics_active(path):
        raise ValueError('上次运行仍在加载或写入')
    if not (service.runs/token/'manifest.json').exists():
        if job['stage']=='formal' and path.exists():
            reason='正式录制目录缺少清单，保留原件并暂停分派'
            return dict(run_id=token,executed=None,locked=False,platform='执行中断',algorithm='执行中断',
                        audit='missing',reason=reason,halt=reason)
        if job['recover']:
            return None
        raise ValueError('未产生锁定档案，请检查原生调度')
    run = read_run(service.runs,token)
    if (run.manifest.get('campaign') != ref or run.manifest.get('mode') != job['stage']
            or run.manifest.get('recording') != 'locked' or not run.locked):
        raise ValueError('批次身份或录制锁定不一致')
    if run.status == 'recording':
        raise ValueError('上次运行仍在写入')
    if job['stage']!='formal' and job['recover'] and run.manifest['status']=='recording':
        return None
    audit = run.audit()
    info = run.listing()
    result = dict(run_id=token, locked=True, executed=True, outcome=run.outcome,
                  reason=run.outcome.get('reason') or '', audit=audit['status'],
                  last_ms=info['last_ms'], frame_count=info['frame_count'])
    if set(info['sdk_members']) != {'planning','control'}:
        result.update(halt='缺少实际执行成员，暂停分派')
    if job['stage']=='formal' and (run.status!='complete' or audit['status']!='verified'):
        result['halt']='正式录制中断或证据缺失，暂停分派'
    if run.status != 'complete':
        if job['stage']=='formal':
            result.update(executed=True if info['frame_count'] else None,gaps=audit['gaps'])
        return dict(result,platform='执行中断',algorithm='执行中断')
    if job['stage']=='formal' and not result.get('halt'):
        from formal_writer import completion
        import sqlite3
        try:
            result['completion']=completion(run,None if job['recover'] else session)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,sqlite3.Error) as exc:
            reason='正式录制收尾未通过，暂停分派：'+str(exc)
            return dict(result,platform='执行中断',algorithm='执行中断',
                        halt=reason,reason=reason,gaps=audit['gaps'])
    if audit['gaps'] or result.get('halt'):
        return dict(result,platform='证据不足',algorithm='证据不足',gaps=audit['gaps'])
    from campaign_metrics import from_run
    from campaign_results import assess
    if (run.manifest.get('q18') and run.outcome.get('status')=='failed'
            and not run.outcome.get('algorithm_failure') and not run.outcome.get('collision')):
        return dict(result,platform='待判定',algorithm='待判定')
    metrics=from_run(run)
    if job['stage']=='formal':
        from formal_review import review
        return review(run,job['data'],result,metrics,job['rules'])
    if job['stage']=='pilot':
        # 完整档案只能证明写入成功。逐类回读后另存复核记录，不用固定世界或到达代替触发。
        return assess(dict(result,platform='待判定',condition=job['cid'],triggered=None,
                           reason='待逐组复核条件、回执与整车扫掠'),metrics,job['rules'])
    result.update(platform='通过',condition=job['cid'],task_failed=run.outcome.get('status')=='failed',
                  triggered=True if row.get('trigger','fixed')=='fixed' else None,
                  obligations=run.outcome.get('arrived') if job['stage']=='batch' else None)
    return assess(result,metrics,job['rules'])
