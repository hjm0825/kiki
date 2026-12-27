"""为同任务墙钟拒控生成可复查的独立凭证。不得将其改判为有效运行。"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from formal import BATCH, APPROVAL, GIB, digest, require
from history import read_run
from recording_storage import seal, _verify, STORE, index as _index
from retention import _usage


CACHE_TOKEN='d1a3d9b8738540a29f8d711acd4ab9c3'
CACHE_HALT='正式实录复核未通过 · 正式采集前置核验失败 · 准入原件已变化'


def rejected(run,*,cache=False):
    writes=run.manifest['frame_write_us']
    bad=[]
    count=0
    for i,f in enumerate(run.frames()):
        count+=1
        require(f['sim_ms']==i*50,'拒控录制帧序')
        if abs(f['speed'])<=.05:
            continue
        require(f['outputs']['applied_task']==run.run_id+'/1','实际任务号不符')
        command=f['control']
        if command['accepted']:
            continue
        lease=command['lease_age']
        require(command['reason']=='control_not_allowed' and
                (command['brake'],command['throttle'],command['steer'])==(1,0,0) and
                (lease['wall_only_expired'] or lease['confirming_renewal']),'拒控原因不明')
        bad.append(dict(ms=i*50,speed=f['speed'],applied_task=f['outputs']['applied_task'],
                        command=command,writes_ms={str(j*50):writes[j]/1000 for j in range(max(0,i-3),i+1)}))
    if cache:
        require(run.run_id==CACHE_TOKEN and count==len(writes)==run.manifest['frame_count']==3647
                and [item['ms'] for item in bad]==[15750,15800]
                and all(x['command']['lease_age']['confirming_renewal'] and
                        not x['command']['lease_age']['wall_only_expired'] for x in bad),
                '共享索引事故帧数或运动中拒控')
        return bad
    require(count==len(writes)==run.manifest['frame_count'] and bad and
            ('write_queue' in run.manifest or any(x['command']['lease_age']['wall_only_expired'] for x in bad)),
            '没有完整的墙钟过期证据')
    return bad


def evidence(state,slot,*,archive=False):
    with closing(sqlite3.connect((state/'batches.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute("""SELECT s.*,a.id,f.seal FROM slots s
            JOIN attempts a ON a.slot=s.slot AND a.result=s.result
            JOIN formal_scenes f ON f.batch=s.batch AND f.cid=s.cid
            WHERE s.batch=? AND s.slot=? AND a.id=json_extract(s.result,'$.run_id')""",
            (BATCH,slot)).fetchone()
    require(row,'未提交停派位置')
    r=json.loads(row['result'])
    cache=slot==4039 and row['id']==CACHE_TOKEN and r['reason']==r['halt']==CACHE_HALT
    require(r.get('halt') and r['audit']=='verified' and r['locked'] and r['executed'] and
            r['algorithm']==r['platform']=='证据不足' and (cache or '运动中拒控或任务错配' in r['reason']),'停派原判')
    run=read_run(state/'runs',row['id'])
    m=run.manifest
    require(run.status=='complete' and run.locked and m['mode']=='formal' and
            m['recording']=='locked' and m['request_id']==row['id'] and
            all(m['campaign'][k]==row[k] for k in ('batch','slot','cid','side','kind','rep')) and
            m['formal']['scope']==APPROVAL and m['formal']['scene_binding']==row['seal']
            and run.audit()['status']=='verified' and m['frame_count']==r['frame_count'],'异常档案身份或完整性')
    bad=rejected(run,cache=cache)
    if cache:
        from formal_writer import completion
        require('write_queue' in m and completion(run)==r['completion'],'准入中断双流凭证')
    if archive:
        seal(run,50*GIB)
    info=_verify(run.path,run.path/STORE,False)
    result=dict(original=run.run_id,source=state.parents[2].name,frame_count=m['frame_count'],
                slot=slot,platform=r['platform'],algorithm=r['algorithm'],control_rejections=bad,
                wall_only=sum(bool(x['command']['lease_age']['wall_only_expired']) for x in bad),
                result_sha256=digest(r),archive_sha256=digest(info),archived_bytes=_usage(run.path),
                note=('首次运动拒控前写入超过墙钟时限，实际任务相同。原位置证据不足，复测单列。'
                      if single_outage(bad) else
                      '同任务多次拒控或进入续租确认，存在墙钟过期。原判保留，逐项复核后方可复测。'))
    if 'write_queue' in m:
        from formal_writer import completion
        require(completion(run)==r['completion'],'异常录制缺少双流凭证')
        result.update(write_queue=m['write_queue'],note='异步录制发生拒控。后台处理时长不代表 SDK 阻塞，须另查原因。')
    if cache:
        result.update(kind='q18_cache',halt=CACHE_HALT,admission=m['formal']['admission'],
                      note='首测共享索引时间戳变化，另有同任务续租确认拒控两帧。排队未阻塞，不能推定原因。原判保留，复测单列。')
    elif 'write_queue' in m:
        result['renewal_only']=renewal_only(run,bad,r)
        if result['renewal_only']:
            result['note']='同任务墙钟过期或续租确认保护，前后已恢复控制回执，不推定写盘原因。保留原判，复测单列。'
    return result


def renewal_only(run,bad,outcome):
    # LeaseGate 只在墙钟过期而仿真时钟仍有效且授权连续时进入续租确认。
    # 不能用异步写入时长反推控制超时。须有同一任务恢复控制的原始记录。
    if (not bad or len(bad)>12 or outcome.get('gaps') or not outcome['halt'].rstrip().endswith('运动中拒控或任务错配')
            or outcome.get('reason')!=outcome['halt'] or outcome['outcome']['collision']):
        return False
    intervals=[]
    for item in bad:
        c=item['command']
        lease=c['lease_age']
        t=item['ms']
        if (item['applied_task']!=run.run_id+'/1' or c['reason']!='control_not_allowed'
                or c['accepted'] or (c['brake'],c['throttle'],c['steer'])!=(1,0,0)
                or not 0<=lease['sim_ms']<=500 or not 0<=lease['wall_ms']
                or lease['wall_only_expired']!=(lease['wall_ms']>500)
                or not (lease['confirming_renewal'] or lease['wall_only_expired'])):
            return False
        if intervals and t==intervals[-1][1]+50:
            intervals[-1][1]=t
        else:
            intervals.append([t,t])
    if len(intervals)>3:
        return False
    for start,end in intervals:
        sequence=[]
        for t in (start-50,end+50):
            if not 0<=t<=run.manifest['last_ms']:
                return False
            sample=run.at(t,observed=True)
            f=sample['frame']
            c=f['control']
            if (sample['status']!='ok' or sample['gaps'] or sample['sample_ms']!=t
                    or f['outputs']['applied_task']!=run.run_id+'/1' or not c['accepted']
                    or c['reason']!='accepted' or not isinstance(c['sequence'],int)):
                return False
            sequence.append(c['sequence'])
        if sequence[1]<=sequence[0]:
            return False
    return True


def _history_archive(job):
    token,(src,manifest,index,has_completion,expected)=job
    run=read_run(src/'runs',token)
    info=_verify(run.path,run.path/STORE,False)
    require(run.run_id==token and run.locked and run.status=='complete'
            and digest(run.manifest)==manifest and digest(info)==index
            and run.audit()['status']=='verified','历史异常或复测档案与台账不符')
    if has_completion or 'write_queue' in run.manifest:
        from formal_writer import completion
        require(completion(run)==expected,'历史双流凭证不一致')
    return token,index


def check_history(state,folder,*,preflight=False):
    """恢复前重读已关联停派的原档和复测档，核对的是当时所属的运行目录。"""
    roots=[Path(k) for k in json.loads((state/'prior-archives.json').read_bytes())]
    with closing(sqlite3.connect((state/'batches.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        links=db.execute("""SELECT f.original,f.retry,f.review,s.result original_result,r.result retry_result
                            FROM formal_repairs f JOIN slots s ON s.slot=f.original JOIN slots r ON r.slot=f.retry
                            WHERE s.batch=?""",(BATCH,)).fetchall()
        from formal_transition import admission_matches
        active=json.loads(db.execute('SELECT rules FROM batches WHERE id=?',(BATCH,)).fetchone()[0])['evidence']
        jobs={}
        for row in links:
            basis=json.loads(row['review'])
            for label,slot in [('original_result',row['original']),('retry_result',row['retry'])]:
                if row[label] is None:
                    require(label=='retry_result','停派原始结果缺失')
                    continue
                result=json.loads(row[label])
                token=result['run_id']
                from representative_interruption import SLOTS
                if slot in SLOTS:
                    interrupted=SLOTS[slot]
                    from formal_archive import locate
                    root=state.parents[4]
                    parent=SLOTS.get(row['original'])
                    require(token==interrupted.TOKEN and parent is not None and row['retry']==parent.RETRY
                            and basis==parent.verified(root),'中断修复历史关联不符')
                    if label=='retry_result':
                        require(interrupted.PARENT==parent.SLOT and interrupted.KIND=='retest',
                                '中断补测不能改换原始关联')
                        interrupted.verified(root)
                    else:
                        require(interrupted is parent,'中断原件与来源不符')
                    interrupted.stopped(db)
                    m=interrupted.raw(locate(roots,token),root)
                    prior,=db.execute("""SELECT coalesce(h.seal,f.seal) seal FROM formal_scenes f
                              LEFT JOIN formal_prior_bindings h ON h.token=? WHERE f.cid=? AND f.batch=?""",
                              (token,interrupted.CID,BATCH))
                    require(all(m['campaign'][k]==v for k,v in dict(batch=BATCH,cid=interrupted.CID,
                            slot=slot,kind=interrupted.KIND,side=0,rep=interrupted.repetition).items())
                            and m['formal']['scene_binding']==prior['seal'] and
                            admission_matches(db,token,active,m['formal']['admission']),'中断历史绑定变化')
                    continue
                src=next((p for p in roots if (p/'runs'/token/STORE).is_dir()),None)
                require(src is not None,'历史复测档案缺失')
                if token not in jobs:
                    run=read_run(src/'runs',token)
                    m=run.manifest
                    record=db.execute("""SELECT s.*,a.result attempt,coalesce(h.seal,f.seal) seal FROM slots s
                        JOIN attempts a ON s.slot=a.slot JOIN formal_scenes f ON f.batch=s.batch AND f.cid=s.cid
                        LEFT JOIN formal_prior_bindings h ON a.id=h.token WHERE s.slot=? AND a.id=?""",
                        (slot,token)).fetchone()
                    require(record and record['attempt']==row[label] and m['request_id']==token
                            and m['mode']=='formal' and m['formal']['scene_binding']==record['seal']
                            and admission_matches(db,token,active,m['formal']['admission'])
                            and run.locked and run.status=='complete'
                            and all(record[k]==m['campaign'][k] for k in ('slot','batch','cid','kind','rep','side')),
                            '历史异常或复测档案与台账不符')
                    jobs[token]=(src,digest(m),digest(_index(run.path/STORE)),
                                 'completion' in result,result.get('completion'))
                if label=='original_result':
                    path=src/f'incident-{slot}.json'
                    if not path.exists():
                        path=folder/f'position-{slot}.json'
                    proof=json.loads(path.read_bytes())
                    require(proof['source']==src.parents[2].name and proof['slot']==slot and
                            basis['original']==proof['original']==token and basis['original_digest']==digest(proof)
                            and proof['result_sha256']==digest(result) and basis['probes'][-1]['ok']
                            and proof['archive_sha256']==digest(_index(src/'runs'/token/STORE)),
                            '历史复核凭证或归档摘要不符')
    if preflight:
        from representative_history import checked_map
        out=state.parents[2]
        require(not any((out/key).exists() for key in ('prepare','dispatch','progress.jsonl')),
                '只允许在全新副本启动服务前并行核对复测史')
        for src in {args[0] for args in jobs.values()}:
            prior=src.parents[2]
            require(prior!=out and (prior/'after.json').is_file()
                    and json.loads((prior/'before.json').read_bytes())==json.loads((prior/'after.json').read_bytes()),
                    '复测史须来自已关闭的原件')
        proofs=checked_map(_history_archive,jobs.items())
    else:
        proofs=list(map(_history_archive,jobs.items()))
    require(proofs==[(token,args[2]) for token,args in jobs.items()],'历史异常或复测档案复核不完整')


def single_outage(bad):
    """仅自动处理一次连续的、由同步写入长尾引起的墙钟过期及紧接的续租。"""
    if not bad:
        return False
    renewing=False
    for i,item in enumerate(bad):
        cmd=item['command']
        lease=cmd['lease_age']
        if (item['ms']!=bad[0]['ms']+50*i or cmd['reason']!='control_not_allowed' or cmd['accepted']
                or (cmd.get('brake'),cmd.get('throttle'),cmd.get('steer'))!=(1,0,0)):
            return False
        if lease['wall_only_expired']:
            if renewing or lease['wall_ms']<=500 or lease['sim_ms']>500:
                return False
        elif lease['confirming_renewal'] and i:
            renewing=True
        else:
            return False
    return bad[0]['writes_ms'].get(str(bad[0]['ms']-50),0)>500


def recover_if_known(state,ledger,job,log):
    """只对逐帧重现的同任务写入超时作有限复测。其它平台问题继续停派。"""
    from formal_stage import check_writer
    import time
    slot=job['slot']
    with ledger.transaction() as db:
        row=db.execute("SELECT result FROM slots WHERE slot=? AND batch=?",(slot,BATCH)).fetchone()
        outcome=json.loads(row[0]) if row and row[0] else {}
        if (not outcome.get('halt') or outcome.get('run_id')!=job['id']
                or '运动中拒控或任务错配' not in outcome.get('reason','')):
            return
        depth=0
        parent=slot
        while True:
            link=db.execute('SELECT original FROM formal_repairs WHERE retry=?',(parent,)).fetchone()
            if not link:
                break
            require(link[0]<parent,'复测链编号不递增')
            depth+=1
            parent=link[0]
    data=evidence(state,slot,archive=True)
    with (state/f'incident-{slot}.json').open('x') as out:
        json.dump(data,out,ensure_ascii=False,indent=2)
    log('拒控留档',slot=slot,digest=digest(data),root=parent,depth=depth)
    # 异步写耗时属于后台线程，不能据此认定 SDK 被同步阻塞。
    asynchronous='write_queue' in data
    if asynchronous:
        if not data.get('renewal_only') or depth>=2:
            log('异步录制拒控待复核',slot=slot)
            return
    elif depth>=2 or not single_outage(data['control_rejections']):
        return
    # 短探测不能保证全程时延。先冷却，再要求连续两轮通过，复测仍复核全部帧。
    checks=[]
    for _ in range(5):
        time.sleep(5)
        checks.append(check_writer(state,200) if asynchronous else check_writer(state))
        if len(checks)>=2 and checks[-2]['ok'] and checks[-1]['ok']:
            basis=dict(original_digest=digest(data),original=job['id'],probes=checks,
                       remedy=('核实同任务续租保护及控制恢复，冷却和双轮探测后单列复测，未推定写盘原因'
                               if asynchronous else '隔离写入冷却与双轮同步复查，未修改双时钟保护和录制'))
            return ledger.repair_formal(slot,job['id'],json.dumps(basis,ensure_ascii=False))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('slot',type=int)
    parser.add_argument('--seal',action='store_true')
    args=parser.parse_args()
    print(json.dumps(evidence(args.folder.resolve()/'S/runs/tad-sim',args.slot,archive=args.seal),
                     ensure_ascii=False,indent=2))
