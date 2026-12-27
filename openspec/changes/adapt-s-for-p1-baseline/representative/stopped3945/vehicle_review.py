"""同时复核两个原始位置的绑定。仅对已封存的 3944 调用原生回放，不补制整段档案。"""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

from audit_incident import (BATCH, HERE, P, ROOT, SOURCE, STATE, TOKEN, ReadLedger,
                            audit_lease, blocks, digest, digest_file, lineage, lp, raw_inventory,
                            read, rejected, require)
from formal import approved
from formal_archive import validate,validate_binding
from formal_writer import completion
from history import read_run
from probes import formal_audit, formal_delivery
from probes.formal_safety import check_run
from recording_storage import _verify, STORE
from restart3943.vehicle import check_graph
import recovery_review


def partial(record):
    # 使用不改写共享内存的读法。锁定前缀不进入完整实录的回放目录。
    require(record['raw_files']==raw_inventory() and (P/'history.db-wal').stat().st_size==0
            and not (P/'history.db-journal').exists(), '中断原件变化')
    with closing(sqlite3.connect((P/'history.db').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        rows=[]
        for t,ref in db.execute('SELECT t,block FROM frames ORDER BY t'):
            parts,gaps=blocks.read(P,db,ref,t,{'motion','control','decision'})
            require(not gaps,'中断前缀控制通道有缺失')
            rows.append(blocks.unpack(parts))
    spans,stale=audit_lease.windows(rows,724)
    require(not stale and len(spans)==record['committed_prefix']['motion_denied_windows']==1
            and not spans[0]['moving'] and not spans[0]['braked'] and record['raw_files']==raw_inventory(),
            '拒控窗口、运动或中断原件变化')
    denied=spans[0]['denied']
    require([v['ms'] for v in denied]==[2250,2300,2350] and all(v['speed']==0 for v in denied),
            '静止拒控区间变化')
    tail=[]
    for r in rows[::-1]:
        if abs(r['speed'])>.05:
            break
        tail.append(r)
    require(tail and all(r['control']['accepted'] and r['control']['brake']>0 for r in tail)
            and 0<tail[0]['sim_ms']-tail[-1]['sim_ms']<1000,'停稳观察区间或制动不符')
    return dict(stationary_denied_ms=[v['ms'] for v in denied],moving_denied=[],instant_brake_denied=[],
                low_start_ms=tail[-1]['sim_ms'],last_ms=tail[0]['sim_ms'],low_observed_ms=50*(len(tail)-1),
                stop_confirmed=False,complete=False)


def inspect():
    inventory=read(HERE/'audit.json')
    capture=read(HERE/'capture.json')
    require(inventory['source']==SOURCE.name and not inventory['allow_continue']
            and capture['audit_sha256']==digest_file(HERE/'audit.json') and not capture['allow_continue'],
            '独立复核来源或状态不符')
    record,=inventory['ledger']['new']
    proof=read(SOURCE/'verified/position-3944.json')
    replay=read(SOURCE/'verified/replay-3944.json')
    token=record['proof']['token']
    require(token==proof['run_id']==replay['token']!=TOKEN and digest(replay)==record['proof']['replay'],
            '原始位置或回放摘要错配')
    run=read_run(STATE/'runs',token)
    with ReadLedger(STATE).transaction() as db:
        meta,=db.execute('SELECT config,rules FROM batches WHERE id=?',(BATCH,))
        rules=json.loads(meta['rules'])
        a,b=db.execute("""SELECT s.*,a.id,a.result attempt,c.data AS condition,
                    coalesce(h.data,f.data) entry,coalesce(h.seal,f.seal) seal FROM slots s
                    JOIN attempts a ON a.slot=s.slot AND a.id=json_extract(s.result,'$.run_id')
                    JOIN conditions c ON c.cid=s.cid AND c.config=?
                    JOIN formal_scenes f ON f.cid=s.cid AND f.batch=s.batch
                    LEFT JOIN formal_prior_bindings h ON h.token=a.id
                    WHERE s.batch=? AND s.slot IN (3944,3945) ORDER BY s.slot""",(meta['config'],BATCH))
        require(a['id']==token and b['id']==TOKEN and a['cid']==b['cid']==lp.CID
                and a['kind']==b['kind']=='original' and [a['rep'],b['rep']]==[2,3],
                '原始同组来源或序号变化')
        result=json.loads(a['result'])
        require(json.loads(b['result'])==inventory['ledger']['interrupted'],'中断判定变化')
        binding=validate_binding(db,b,read(P/'manifest.json'),rules)
        refusal=rejected('锁定状态、运行号或帧序',validate,db,b,read_run(STATE/'runs',TOKEN),rules)
        entry=validate(db,a,run,rules)
    require(entry==replay['entry'] and proof['result']==result and record['archive']==entry['archive']
            and entry['result']==record['original_result']==digest(result) and completion(run)==result['completion']
            and digest(_verify(run.path,run.path/STORE,False))==entry['archive'] and run.audit()['status']=='verified'
            and result['condition']==lp.CID and result['triggered'] and result['platform']=='通过'
            and result['algorithm']=='失败' and not result.get('halt') and not result.get('drift'),
            '3944 的原判、完成凭证或全量回读不符')
    plan,candidates,_,thresholds=approved(STATE)
    condition,=[v for v in plan if digest(v)==lp.CID]
    formal_delivery.verify_metrics(result,thresholds)
    def only_one(n):
        require(n==token and run.locked and run.status=='complete'
                and digest_file(run.path/'manifest.json')==entry['manifest'],'只能读 3944 的锁定实录')
        return run
    # 仅在内存中复算已存在的单车凭证，绝不构造未关段的整段目录。
    opened=SimpleNamespace(entries={token:entry},results={token:result},roots=lineage(STATE,ROOT/'S'),
                           recorded_run=only_one)
    require(formal_audit.replay(opened,formal_audit.player(opened),token,proof)==replay,
            '3944 桌面原生帧入口复算不匹配')
    graph=check_graph(run,result['review'])
    recovery=recovery_review.one(3943,run,result['review'],replay)
    safety=check_run(run,condition,candidates,entry)
    require(graph['observer']['digest']==recovery['evidence']['observer']['digest'],'独立图复核不一致')
    require(not safety['unresolved'] and not safety['rejected_in_motion_ms']
            and not safety['violations'] and not recovery['evidence']['confirmation']
            and not capture['cars'][0]['moving'] and not recovery['wrong'],'安全或运动核对出现未决项')
    failed={k:result['metrics'][k] for k,v in result['verdicts'].items() if v=='失败'}
    require(set(failed)=={'cpu_pct','jerk'} and result['verdicts']['wrong_restart']=='证据不足',
            '算法或错误恢复判定变化')
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,source=SOURCE.name,
                audit_sha256=digest_file(HERE/'audit.json'),capture_sha256=digest_file(HERE/'capture.json'),
                interrupted=dict(binding=binding,refusal=refusal,token=TOKEN,**partial(inventory)),
                complete=dict(entry=entry,token=token,finished=result['completion'],platform=result['platform'],
                  algorithm=result['algorithm'],frames=result['frame_count'],last_ms=result['last_ms'],
                  replay_sha256=digest(replay),native_sample_count=len(replay['samples']),failed=failed,
                  wrong_restart=result['verdicts']['wrong_restart'],graph=graph,
                  corroboration=recovery['evidence'],safety=safety))


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))
