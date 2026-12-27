"""Q28-R1 发车前同步写的单次原地复核。没有调度、启动或清除暂停的入口。"""
import json
import math
import os
from pathlib import Path
import re
import time
import uuid

from formal import APPROVAL, BATCH, approved, bound, digest, implementation, require
from formal_archive import Catalog, ReadLedger
from formal_gate import check_stamp
from formal_precheck import inspect
from formal_transition import BOOT, MOUNT_PROOF, mount_receipt
from release_store import digest_file
from representative import read
from representative_guard import allowed, events, pending, permit, revision, usage
from representative_transition import environments

HELD = '写盘超限待复核'
REVIEW = '写盘原地复核'
PROBE = '发车写盘检查'
TIMEOUT = 900
PROGRAM = 'tools/tad_sim/probes/representative_writer.py'
TABLES = ('batches','configs','conditions','slots','attempts','dispatches','formal_repairs',
          'retests','formal_scenes','formal_mount','formal_prior_bindings')


def peak(sample):
    values = sample['sync_ms']
    require(isinstance(values,list) and len(values)==200 and all(
        type(v) in (int,float) and math.isfinite(v) and v>=0 for v in values)
        and sample['ok'] is (max(values)<50), '写盘样本数、延迟或判定错误')
    return max(values)


def pinned(root, ticket):
    path = root/PROGRAM
    require(path.resolve(strict=True)==path and path.is_file() and
            digest_file(path)==ticket['writer_review'], '原地复核程序与派车票据不符')


def identity(row):
    return {k:row[k] for k in ('batch','cid','slot','kind','side','rep')}


def preceding_budget(log,i):
    k=i-1
    if k>=0 and log[k]['event']=='磁盘预警':
        require(k>0 and log[k-1]['ns']<log[k]['ns']<log[i]['ns'],'磁盘预警顺序错误')
        k-=1
    require(k>=0 and log[k]['event']=='派发预算' and log[k]['ns']<log[i]['ns'],'缺失本车预算')
    return log[k]


def ledger_view(state, scope, job):
    # 103 之前的关闭链保留过一行无 reply 的历史调度，不能据此重发。
    # 当前副本不得新增、删除或改写这种历史行，所有实际尝试仍须提交完毕。
    sql = 'SELECT * FROM dispatches WHERE reply IS NULL ORDER BY id'
    with ReadLedger(Path(read(state/'prior-archives.json')[0])).transaction() as prior:
        past = prior.execute(sql).fetchall()
    with ReadLedger(state).transaction() as db:
        require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                and db.execute(sql).fetchall()==past
                and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone()
                and db.execute("SELECT count(*) FROM slots WHERE kind='original'").fetchone()[0]==4026,
                '写盘复核有未决任务、台账损坏或分母变化')
        queue = pending(db,scope)
        require(queue and identity(queue[0])==job and job['batch']==BATCH and job['side']==0,
                '停派后车次、补测优先级或条件变化')
        # 活动 WAL 不能只比较主文件。逐表核对同一只读事务中的逻辑内容。
        seals = {name:digest([list(row) for row in db.execute('SELECT * FROM '+name+' ORDER BY rowid')])
                 for name in TABLES}
        return dict(tables=digest(seals), binding=digest(bound(db,BATCH,job['cid'])),
                    queue=digest([identity(v) for v in queue]))


def archives(out, ticket, prior, log, evidence):
    """重新定位所有实录。历史比对原关闭凭证，本副本比对逐车独立回读。"""
    from probes.representative_post import receipt
    catalog = Catalog(out/'S/runs/tad-sim',out.parents[1])
    saved = {r['slot']:r for r in prior['records']}
    starts = {e['slot']:e['token'] for e in log if e['event']=='开始'}
    ready = {e['slot']:e['proof'] for e in log if e['event']=='前车复核完成'}
    require(len(starts)==sum(e['event']=='开始' for e in log) and starts.keys()==ready.keys()
            and not starts.keys() & saved.keys() and len(saved)==len(prior['records'])
            and len(catalog.entries)==len(saved)+len(starts)
            and {v['slot'] for v in catalog.entries.values()}==saved.keys()|starts.keys(),
            '活动副本封存、前车复核或历史数量异常')
    for token,item in catalog.entries.items():
        n = item['slot']
        replay = read(out/'verified'/f'replay-{n}.json')
        require(replay['entry']==item and replay['token']==token and replay['samples']
                and set(map(int,replay['samples']))==set(replay['mapping'].values()), '锁定档与回放不符')
        if n in saved:
            r = saved[n]
            require((token,item['origin'],item['manifest'],item['result'],item['archive'],digest(replay))==
                    (r['token'],r['source'],r['manifest_sha256'],r['result_digest'],r['archive_digest'],r['replay']),
                    '历史清单、录制、结果或回放变化')
        else:
            proof = receipt(out,evidence,ticket,n,token)
            require(starts[n]==token and item['origin']==out.name and
                    read(out/'timing'/f'{n}.ready')==proof and digest(proof)==ready[n],
                    '本段逐车回执与档案不一致')
    missing=list(catalog.interruptions.values())
    require(missing==prior.get('interruptions',[]),'跨段中断清单变化')
    return dict(count=len(catalog.entries)+len(missing), records=digest(catalog.entries),
                **(dict(interruptions=missing) if missing else {}))


def review(out, ticket, held, evidence):
    """控制器和服务各自重读同一批台账、锁定原件及回放。"""
    root = out.parents[1]
    state = out/'S/runs/tad-sim'
    log = events(out)
    require(log[-1]==held and held['event']==HELD and held['prefix']==digest(log[:-1])
            and held['ticket']==digest(ticket) and ticket['out']==out.name and not ticket['preview_only']
            and ticket['approval']==APPROVAL and ticket['stage_index'] in (1,2)
            and held['used_ns']==usage(log,ticket['used_ns']) and peak(held['probe'])>=50
            and Path('/proc/sys/kernel/random/boot_id').read_text().strip()==ticket['boot']['id']
            and not any((out/k).exists() for k in ('after.json','pause','summary.json','stop-request.json')),
            '非本次可复核写盘停派')
    budget = preceding_budget(log,len(log)-1)
    require(budget['event']=='派发预算' and budget['head']==held['budget']
            and budget['slot']==held['job']['slot'] and budget['completed']==held['completed'],
            '停派预算或位置错配')
    require(not permit(out,ticket,held['used_ns']), '人工暂停、心跳或预算不允许复核')
    from probes.isolated import fingerprint
    from probes.representative_run import verify_review_order
    from representative_budget import history,reconcile_budget
    verify_review_order(out,ticket,log,evidence)
    reconcile_budget(history(root/'runs/Q28-R1-budget.jsonl',True),ticket,log,closing=True)
    deploy = read(out/'deployment.json')
    require(read(out/'prepare')==read(out/'dispatch')==deploy['ticket']==ticket
            and digest(deploy)==held['deployment'] and ticket['checkpoint']==digest_file(
                evidence/f"checkpoint-{ticket['tag']}.json"), '启动、准入或关闭凭证变化')
    prior = read(evidence/f"checkpoint-{ticket['tag']}.json")
    source = root/'runs'/ticket['source']
    require(prior['source']==source.name and not prior['pending_attempts'] and not prior['services']
            and read(out/'before.json')==read(source/'after.json')==read(source/'before.json')
            and deploy['verified']==len(prior['records']) and len(prior['sha256'])==6
            and all(digest_file(source/k)==value for k,value in prior['sha256'].items()),
            '上轮原件或准入历史变化')
    require(all(fingerprint(root/k)==v for k,v in read(out/'before.json')['files'].items()),
            '原库保护指纹变化')
    for base in (root,out/'S'):
        pinned(base,ticket)
        require(revision(base)==ticket['revision'] and implementation(base)==ticket['implementation']
                and environments(base)[0]==ticket['environments'] and all(
                    digest_file(base/f'tools/tad_sim/probes/representative_{k}.py')==value
                    for k,value in ticket['support'].items()), '部署、监测或执行版本变化')
    scope = allowed(*approved(state)[:2],ticket['stage_index'])
    require(sorted(scope)==ticket['scope'] and ledger_view(state,scope,held['job'])==held['frozen'],
            '台账、绑定或接入范围变化')
    data = archives(out,ticket,prior,log,evidence)
    require(data['count']==held['completed']+181, '跨段封存数量与预算不一致')
    return dict(hold=digest(held), **data)


def answer_path(out, nonce):
    require(re.fullmatch('[0-9a-f]{32}',nonce), '复核标识格式错误')
    return out/f'writer-{nonce}.json'


def publish(path, result):
    tmp = path.with_suffix('.tmp')
    with tmp.open('x') as stream:
        json.dump(result,stream,ensure_ascii=False,allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(tmp,path)
    tmp.unlink()


def operator(out, nonce, evidence, controller):
    """仅显式命令逐次发起。一次性回执不能代替服务端复核。"""
    held = events(out)[-1]
    path = answer_path(out,nonce)
    require(held['event']==HELD and nonce==held['nonce'] and not path.exists()
            and 0 <= time.monotonic_ns()-held['ns'] < TIMEOUT*10**9, '停派已结束、超时或编号不符')
    ticket = read(out/'prepare')
    try:
        require(ticket['boot']==controller.boot_clock()
                and ticket['writer_review']==controller.WRITER and
                controller.protected()['files']==read(out/'before.json')['files'], '开机、原库或控制器版本变化')
        result = review(out,ticket,held,evidence)
        require(events(out)[-1]==held and not permit(out,ticket,held['used_ns']), '复核中发生暂停')
    except BaseException:
        publish(path,dict(hold=digest(held),rejected=True))
        raise
    publish(path,result)
    return result


def admission(out, ticket, held, scope, reopen, capacity, first):
    """复核真实准入及当前绑定。不再初始化台账、签发补测、增加预算行或修改旧场景。"""
    state = out/'S/runs/tad-sim'
    job = held['job']
    check_stamp(state,BOOT)
    require(digest(mount_receipt(out.parents[2]))==MOUNT_PROOF and
            inspect(state)==read(state/'precheck.json') and
            read(out/'prepare')==read(out/'dispatch')==read(out/'deployment.json')['ticket']==ticket
            and digest(read(out/'deployment.json'))==held['deployment'], '原地准入、挂载或部署变化')
    entry = reopen(scope[job['cid']]['condition'],False)
    matches = [e['entry'] for e in events(out) if e['event'] in ('原场景重开','专项重开')
               and e['entry']['frozen_cid']==job['cid']]
    require(matches==[entry] and digest(entry)==held['frozen']['binding']
            and ledger_view(state,scope,job)==held['frozen'],'当前场景未按原条件重开或台账变化')
    capacity.verify()
    reserve = capacity.check('派发前',held['used_ns'],job['slot'],first=first,save=False)
    require(capacity.last==held['budget'] and reserve['completed']==held['completed']
            and reserve['used_ns']==held['used_ns'] and reserve['slot']==job['slot'],
            '预算或累计计数变化')
    return reserve


class Stop(Exception):
    """等待中出现暂停、预算保护或同盘写失败。"""


def recover(service, out, log, ticket, job, scope, reopen, gate, used, completed,
            first, probe, scheduling, settle, writer):
    """原检查已超限。每次停派单独受理，不循环、不分配车次，任一失败均返回上层关闭。"""
    capacity = log.capacity
    require(peak(probe)>=50 and service.state==out/'S/runs/tad-sim', '不是原地写盘停派')
    nonce = uuid.uuid4().hex
    reply = answer_path(out,nonce)
    require(not reply.exists() and not reply.is_symlink(), '复核文件预置')
    selected = identity(job)
    frozen = ledger_view(service.state,scope,selected)
    log(HELD, nonce=nonce, ticket=digest(ticket), deployment=digest(read(out/'deployment.json')),
        prefix=digest(events(out)), budget=capacity.last, used_ns=used, completed=completed,
        job=selected, frozen=frozen, probe=probe, scheduling=scheduling)
    held = events(out)[-1]
    proof = dict(nonce=nonce, hold=digest(held), rounds=[])
    reserve = None

    def check():
        reason = gate()
        if reason:
            raise Stop(reason)
        with service.lock:
            require(not service.active_token and not getattr(service,'dispatching',None)
                    and service.authorized is None, '停派中出现活动任务')

    def wait_quiet():
        stop, timing = settle(check,None,first_car=True)
        if stop:
            raise Stop(stop)
        check()
        return timing

    def unchanged():
        check()
        require(events(out)[-1]==held and reply.resolve(strict=True)==reply and read(reply)==response
                and read(out/'prepare')==read(out/'dispatch')==ticket
                and digest(read(out/'deployment.json'))==held['deployment']
                and ledger_view(service.state,scope,selected)==frozen, '复核后台账、票据或事件变化')
        check()

    try:
        check()
        while not reply.exists():
            if time.monotonic_ns()-held['ns']>=TIMEOUT*10**9:
                raise Stop('写盘复核等待超时')
            time.sleep(1)
            check()
        require(reply.resolve(strict=True)==reply and reply.is_file()
                and 0<=time.monotonic_ns()-held['ns']<TIMEOUT*10**9, '复核文件路径异常或超时')
        response = read(reply)
        require(response.get('hold')==proof['hold'] and 'rejected' not in response
                and response==review(out,ticket,held,capacity.evidence), '逐车复核未通过')
        proof.update(response=response, checked_ns=time.monotonic_ns())
        proof['before_rounds'] = wait_quiet()
        for _ in range(2):
            check()
            sample = writer(service.state,200)
            proof['rounds'].append(dict(ns=time.monotonic_ns(),probe=sample))
            if peak(sample)>=50:
                raise Stop('同盘复检超限')
        check()
        reserve = admission(out,ticket,held,scope,reopen,capacity,first)
        if reserve['stop']:
            raise Stop(reserve['stop'])
        proof.update(admitted_ns=time.monotonic_ns(),reserve=reserve)
        timing = wait_quiet()
        unchanged()
        proof['final_ns'] = time.monotonic_ns()
        last = writer(service.state,200)
        proof['final'] = last
        maximum = peak(last)
        if last['ok']:
            unchanged()
    except Stop as exc:
        log(REVIEW,**proof,stop=str(exc))
        return str(exc),None
    except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        log(REVIEW,**proof,stop='写盘原地复核未通过',error=str(exc))
        return '写盘原地复核未通过',None
    log(REVIEW,**proof,stop=None)
    log(PROBE,ok=last['ok'],frames=200,max_ms=maximum,scheduling=timing,recheck=nonce,probe=last)
    return (None if last['ok'] else '写盘延迟超限'),reserve


def audit(ticket, log):
    """逐次核对原停派、人工复核、两轮实测、再准入及最终发车时序。"""
    used = set()
    for i,event in enumerate(log):
        if event['event']==REVIEW or 'recheck' in event:
            require(i>0 and log[i-1]['event']==(HELD if event['event']==REVIEW else REVIEW),
                    '无停派依据的原地复核')
        if event['event']!=HELD:
            continue
        nonce = event['nonce']
        job = event['job']
        budget = preceding_budget(log,i)
        require(ticket.get('writer_review') and re.fullmatch('[0-9a-f]{32}',nonce) and nonce not in used
                and i>0 and i+1<len(log) and job['cid'] in ticket['scope'] and job['batch']==BATCH
                and job['side']==0 and event['ticket']==digest(ticket) and event['prefix']==digest(log[:i])
                and budget['head']==event['budget']
                and budget['slot']==job['slot'] and event['completed']==budget['completed']
                and event['used_ns']==usage(log[:i],ticket['used_ns']) and peak(event['probe'])>=50,
                '原地复核跨批、重放或停派前缀变化')
        used.add(nonce)
        result = log[i+1]
        require(result['event']==REVIEW and result['nonce']==nonce and result['hold']==digest(event)
                and result['ns']>event['ns'] and len(result['rounds'])<=2, '复核结果顺序或身份错误')
        if result['stop']:
            require(i+3==len(log) and log[-1]['event']=='暂停' and log[-1]['reason']==result['stop'],
                    '复核失败后继续派发')
            if result['stop']=='同盘复检超限':
                probes=[peak(v['probe']) for v in result['rounds']]
                require(probes and probes[-1]>=50 and all(v<50 for v in probes[:-1]), '同盘复检失败依据')
            continue
        response = result['response']
        before = result['reserve']
        if 'lp_retry' in ticket or event['completed']>=379:
            from representative_interruption import ALL
            require(response.get('interruptions')==[case.marker() for case in ALL if event['completed']>=case.COUNT],'写盘复核遗漏独立中断')
        require(len(result['rounds'])==2 and response['hold']==digest(event)
                and response['count']==event['completed']+181 and response['records']
                and before['slot']==job['slot'] and before['used_ns']==event['used_ns']
                and before['source']==ticket['out'] and before['completed']==event['completed']
                and not before['stop'] and i+3<len(log), '缺逐次复核、两轮同盘写或重新准入')
        a,b = result['rounds']
        final,after = log[i+2:i+4]
        require(event['ns']<result['checked_ns']<a['ns']<b['ns']<result['admitted_ns']<
                result['final_ns']<result['ns']<final['ns']<after['ns'] and result['final']==final['probe']
                and max(peak(a['probe']),peak(b['probe']))<50 and final['event']==PROBE
                and final['recheck']==nonce and final['frames']==200
                and peak(final['probe'])==final['max_ms'] and final['ok'] is final['probe']['ok'],
                '同盘双检、准入或最终检查缺失或越序')
        require((after['event']=='暂停' and i+4==len(log)) or
                (final['ok'] and after['event'] in ('开始','启动前取消') and after['slot']==job['slot']
                 and (after['event']!='开始' or (after['cid'],after['rep'])==(job['cid'],job['rep']))),
                '复核后检查失败或未派发同一车')
