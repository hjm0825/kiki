"""只读核对 4259 停派资料与补封后保留的原件。相符返回 1，核对失败返回 2，均不放行。"""
import argparse
from collections import Counter
import fcntl
import json
import os

import read_stopped
from review_index import HERE, check, digest, read, sha, source_directory
import wait_stop_4259 as stop
from wait_stop_4259 import SOURCE, SLOT, TOKEN, MANIFEST


HISTORY='704c0369f54b41b21aa1a6b5d34b1ae7efce48c5ee0525f9e515b2b700de8c85'
CONFIRMED='e89be50b0b402fa774c320052271d7650aa31eedfea1bce79a31727f91f575e5'
PRESERVED='3684d2d96a0ffee741e8770c6149248df65fd528d7c835a9b22f1e6f8613295d'
REPORT='2f36ccb3055f4f6f57962a88ca7226cca268e692e2b7539f379e679ac5829938'
SEAL='e5138c543160f9c4c712e6b60ec08fe852c100c1c34b2156fa34213b46b2e494'
EXTRA_NS=9345290359
SCOPE=dict(allow_continue=False,signed_off=False,diagnostic_only=True,unresolved=True,
           scope='仅核对停派旁证、保留原件、补封索引及历史隔离试验。未重放或解压归档，未核准派发。')


def checked(path,expected):
    check(path.resolve(strict=True)==path and path.is_file(),f'资料路径异常 {path.name}')
    data=path.read_bytes()
    check(sha(data)==expected,f'资料字节变化 {path.name}')
    return data


def historical():
    # 两套回归各以当时固定的清单为准。旧报告中的“未补封”只描述停派时点。
    past=json.loads(checked(HERE/'timing-regression-4259.json',HISTORY))
    folder=HERE/'terminal4259'
    new=json.loads(checked(folder/'confirmed/regression.json',CONFIRMED))
    for base,files,n in ((HERE,past['sha256'],39),(folder,new['sha256'],17),(HERE,new['waiting_indices'],3)):
        check(len(files)==n,'历史资料清单数量变化')
        for name,value in files.items():
            checked(base/name,value)
    for group,n in (('regression',3444),('focused',97)):
        item=past[group]
        output=checked(HERE/item['output'],item['output_sha256'])
        check(item['passed']==n and f'{n} passed in '.encode() in output,'停派回归原输出不符')
    doc=read(HERE/'wait-stop-4259.json')
    first=read(HERE/'wait-stopped-4259.json')
    check(digest(doc)==REPORT==past['stop_report_digest'] and digest(first)==doc['stopped_sha256']==stop.STOPPED
          and (doc['source'],doc['slot'],doc['token'],doc['manifest'])==(SOURCE,SLOT,TOKEN,MANIFEST)
          and all(r['allow_continue'] is False and r['signed_off'] is False and r['unresolved'] is True
                  for r in (first,doc)) and doc['observed_prefix']['full_window_passed'] is False
          and doc['observed_prefix']['missing_cycle']==1822 and doc['missing']['wait_call_before_end'] is None,
          '停派身份、原判或末周期未知事实变化')
    text=checked(folder/'confirmed/preservation.txt',PRESERVED).decode()
    check('97 passed in ' in text and REPORT in text and digest(read(HERE/'stopped4259/audit-4259.json')) in text
          and digest(read(HERE/'stopped4259/space.json')) in text and new['passed']==3499
          and new['live']==0 and new['allow_continue'] is new['signed_off'] is False,
          '补封前复验或离线测试记录不符')
    from terminal4259.review_isolation import performance, windows
    from terminal4259.perf_observer import sources
    iso=read(folder/'confirmed/isolation.json')
    versions={'4259':sources('4259')[2],'candidate':new['runtime']}
    records=folder/'confirmed/records'
    perf=performance(read(records/'performance.json'),versions)
    groups=[windows(read(records/f'window-{i}.json'),versions) for i in (1,2)]
    check(iso['versions']==versions and iso['synthetic'] is True and iso['allow_continue'] is iso['signed_off'] is False
          and digest(iso['performance'])==digest(perf) and digest(groups)==digest(iso['windows'])
          and iso['outcomes']==[Counter(x['result'] for x in group) for group in groups],
          '隔离试验原始样本与汇总不符')
    return doc,first


def verify_ledger(rows,attempts,status):
    (_,kind,rep,cid,raw),=[r for r in rows if r[0]==SLOT]
    check((kind,rep,cid)==('diagnostic',2,stop.CID)
          and [a for a in attempts if a[0]==TOKEN or a[1]==SLOT]==[(TOKEN,SLOT,raw)]
          and len(attempts)==status['attempt_rows']==542,'诊断登记或尝试不唯一')
    result=json.loads(raw)
    check(digest(result)==status['result']==stop.RESULT and result['audit']=='verified'
          and result['locked'] is result['executed'] is True and result['run_id']==TOKEN
          and result['platform']==result['algorithm']=='证据不足' and result.get('triggered') is None
          and '两份原始控制、错误与等待日志不符' in result['halt'],'锁定身份或缺证原判不符')
    counts=Counter(k for _,k,_,_,v in rows if v and json.loads(v)['executed'])
    check(counts==status['actual_records']==dict(original=306,diagnostic=163,retest=72)
          and sum(counts.values())==status['executed_locked']==541,'原库实录次数不符')


def timing(ticket,log,seal,start,pause,status):
    from representative_wait_recovery import TERMINAL as fault
    check(digest(ticket)==fault.TICKET and digest(log)==fault.LOG and digest(seal)==SEAL==fault.SEAL
          and seal['begin']==start and seal['head']==status['budget_head']==stop.HEAD
          and log[-6]['event']=='派发预算' and log[-6]['head']==stop.HEAD and log[-6]['completed']==359
          and log[-4]['ns']==status['actual_started_ns'] and log[-2]['ns']==status['posted_ns']
          and log[-1]['wall']<start['wall']<seal['wall'],'原票、进度、补封起点或预算来源不符')
    extra=fault.elapsed(log,seal,pause,ticket['boot'])
    check(extra==EXTRA_NS and status['receipt_ns']==fault.ACTIVE_NS==250556683692
          and ticket['used_ns']==status['prior_used_ns']==82813997307830
          and ticket['used_ns']+fault.ACTIVE_NS==status['spent_including_attempt_ns'],'补封或原用时不符')
    return dict(prior_ns=ticket['used_ns'],active_ns=fault.ACTIVE_NS,supplement_ns=extra,
                including_seal_ns=ticket['used_ns']+fault.ACTIVE_NS+extra)


def archive(path,bound,seal):
    from recording_storage import STORE, index, _archive_file
    from retention import _usage
    folder=path/STORE
    info=index(folder)
    check(digest(info)==seal['archive'] and info['manifest']==MANIFEST and info['run']==TOKEN
          and set(info['files'])==set(bound['raw']) and info['links']==bound['links']
          and sum((path/n).stat().st_size for n in info['files'])==info['source_bytes']==seal['storage']['source_bytes']
          and _usage(folder)==seal['storage']['stored_bytes'],'归档索引、链接或容量不符')
    for name,chunks in info['files'].items():
        packed=_archive_file(folder,name)
        check(packed.is_file() and packed.stat().st_size==sum(c[1] for c in chunks)
              and (path/name).stat().st_size==sum(c[2] for c in chunks),f'归档成员长度异常 {name}')


def snapshot(out,path,bound):
    from recording_storage import STORE, _targets
    import evidence_blocks, retention
    check(not any(os.path.lexists(str(db)+suffix) for db in (out/stop.DB,path/'history.db')
                  for suffix in ('-journal','-wal','-shm')) and not os.path.lexists(path/(STORE+'.pending'))
          and not retention.active(path) and not evidence_blocks.diagnostics_active(path),
          '原件仍在写入或存在未结束事务')
    raw,links=_targets(path)
    check(links==bound['links'] and set(raw)==set(bound['raw']),'原始流或链接集合变化')
    files=[out/name for name in bound['files']]+list(raw.values())
    files.extend([path/'.writer',path/STORE/'index.json',out/'verified/seal-start-4259.json',
                  out/'verified/seal-4259.json'])
    check(all(p.resolve(strict=True)==p and p.is_file() for p in files),'原件或补封位置异常')
    return [(p,s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
            for p in sorted(files) for s in [p.stat()]]


def verify():
    from history import RecordedRun
    from representative_guard import events
    doc,first=historical()
    out=source_directory(SOURCE)
    path=out/'S/runs/tad-sim/runs'/TOKEN
    status=doc['status']
    before=snapshot(out,path,doc['bindings'])
    with (path/'.writer').open('rb') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        check(before==snapshot(out,path,doc['bindings']),'加锁时原件变化')
        anchors,incident=read_stopped.preflight(out,SLOT,TOKEN)
        check(incident==first['incident'],'预检、票据或进度不符')
        seal=read(out/'verified/seal-4259.json')
        elapsed=timing(read(out/'prepare'),events(out),seal,read(out/'verified/seal-start-4259.json'),
                       read(out/'pause-request.json'),status)
        bound=stop.bindings(out,path,out/stop.DB)
        counts={name:len(v) for name,v in bound.items()}
        check(counts==dict(files=28,raw=18,links=5) and bound==doc['bindings']
              and digest(bound)==doc['bindings_sha256']==stop.FILES and digest(bound['files'])==seal['inputs']
              and digest([bound['raw'],bound['links']])==seal['begin']['raw']
              and sha((path/'manifest.json').read_bytes())==MANIFEST,'文件、原始流、链接或清单摘要不符')
        run=RecordedRun(path)
        read_stopped.identity(run,SLOT,TOKEN,MANIFEST,read(path/'formal-finished.json'),
                              read(path/'sdk-execution.json'),anchors[1])
        verify_ledger(*stop.ledger_rows(out/stop.DB),status)
        archive(path,bound,seal)
        check(before==snapshot(out,path,bound),'复核期间原件变化')
    return dict(**SCOPE,source=SOURCE,slot=SLOT,token=TOKEN,manifest=MANIFEST,stop_report=REPORT,
                seal=SEAL,history_files=39,bindings=counts,regression=[3444,3499],focused=97,
                platform=status['platform'],algorithm=status['algorithm'],triggered=status['triggered'],
                missing_cycle=1822,elapsed=elapsed)


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        result=verify()
    except read_stopped.FAILURES as exc:
        print(json.dumps(dict(**SCOPE,blocked=str(exc),error=type(exc).__name__),ensure_ascii=False))
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    return 1


if __name__=='__main__':
    raise SystemExit(main())
