"""离线补封指定的 S08 停派记录。先核对原件和停服状态，再独立复核与封账。"""
import argparse
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from formal import GIB, approved, digest, implementation, require
from formal_archive import Catalog, ReadLedger
from formal_writer import completion
from history import read_run
from isolated import protected
from probes import representative_run as controller
from probes.representative_recover_motion import keep
from recording_storage import STORE, _targets, _verify, seal
from release_store import digest_file
from representative import EVIDENCE, ROOT, read
from representative_budget import Capacity, LIMIT, history, measure
from representative_guard import events, revision, time_limit, usage
from representative_wait_recovery import BY_SLOT



def originals(recording):
    files,links=_targets(recording.path)
    require(digest([{n:digest_file(file) for n,file in files.items()},links])==fault.RAW,
            f'{fault.SLOT} 原始双流、原生日志或链接变化')
    return sum(file.stat().st_size for file in files.values())


def archive(recording,budget,ticket):
    size=originals(recording)
    extra=measure(OUT,set())+2*size+GIB
    log=events(OUT)
    if fault.SLOT==4255:
        from representative_capacity_recovery import verified_dispatch
        dispatch=verified_dispatch(budget,ticket,fault)
    elif fault.SLOT==4259:
        from representative_capacity_recovery import verified_dispatch_360
        dispatch=verified_dispatch_360(budget,ticket,fault)
    else:
        require(budget.last==fault.HEAD,'补封前派发预算错配')
        dispatch=budget.previous
    require(dispatch['completed']==fault.RECORDS-182
            and usage(log[:-4],ticket['used_ns'])==fault.BEFORE_NS==dispatch['used_ns']
            and log[-2]['ns']-log[-4]['ns']==fault.ACTIVE_NS
            and budget.previous['bytes']+extra<LIMIT and shutil.disk_usage(OUT).free>51*GIB+extra
            and fault.BEFORE_NS+fault.ACTIVE_NS+600*10**9<time_limit(ticket),'补封前空间、用时或来源不足')
    controller.verify_review_order(OUT,ticket,log[:-4],EVIDENCE)
    start=VERIFIED/f'seal-start-{fault.SLOT}.json'
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if not start.exists():
        require(not (recording.path/STORE).exists() and not RECEIPT.exists(),'补封前存在未登记归档')
        keep(start,dict(ns=time.monotonic_ns(),wall=time.time(),boot=boot,token=fault.TOKEN,raw=fault.RAW))
    begin=read(start)
    require(begin['token']==fault.TOKEN and begin['raw']==fault.RAW and begin['boot']==boot
            and log[-1]['ns']<begin['ns']<=time.monotonic_ns(),'补封起点与事故不符')
    if not RECEIPT.exists():
        storage=seal(recording,51*GIB,keep_sources=True)
        info=_verify(recording.path,recording.path/STORE,True)
        require(originals(recording)==storage['source_bytes']==size,'归档前后原件不符')
        keep(RECEIPT,dict(begin=begin,end_ns=time.monotonic_ns(),wall=time.time(),storage=storage,
                          archive=digest(info),inputs=fault.INPUTS,head=budget.last))
    receipt=read(RECEIPT)
    require(receipt['begin']==begin and receipt['inputs']==fault.INPUTS and receipt['head']==fault.HEAD
            and receipt['archive']==digest(_verify(recording.path,recording.path/STORE,True))
            and begin['ns']<receipt['end_ns']<=time.monotonic_ns(),'补封时钟或索引变化')
    originals(recording)
    print('保留并逐字节核对原件',digest(receipt),receipt['storage'],
          receipt['end_ns']-begin['ns'],flush=True)


def recompute(recording):
    from formal_safety import check_run
    from representative_evidence import trace
    catalog=Catalog(STATE,ROOT)
    entry=catalog.entries[fault.TOKEN]
    rows,candidates=approved(STATE)[:2]
    row,=[v for v in rows if digest(v)==entry['campaign']['cid']==fault.CID]
    require(entry['result']==fault.RESULT and row['category']=='S08','条件或原始身份不符')
    if fault.SLOT in (4249,4255,4252,3801,4265,4259):
        from probes.representative_wait_missing import stopped_trace
        data=stopped_trace(recording,fault)
    else:
        data=trace(recording,recording.manifest['formal'])
    wait=data['details']['waiting']
    groups=wait['groups']
    require(digest(data)==fault.TRACE,'复算与锁定旁证不一致')
    fault.verify_counts(data,wait,groups)
    safety=check_run(recording,row,candidates,entry)
    require(safety['frames']==fault.FRAMES and safety['intervals']==fault.FRAMES-1 and not safety['violations']
            and not safety['unresolved'] and not safety['rejected_in_motion_ms']
            and safety['minimum']==data['sweep']['minimum'],'独立扫掠或运动中拒控待核实')
    return catalog,data,safety


def review(recording,result):
    from probes import formal_audit,representative_post
    from retention import _usage
    require(digest(read(RECEIPT))==fault.SEAL,f'{fault.SLOT} 补封凭证变化')
    catalog,data,safety=recompute(recording)
    require(digest(data)==fault.TRACE and digest(safety)==fault.SAFETY,f'{fault.SLOT} 原件、复算或安全核对变化')
    keep(EVIDENCE/f'wait-count-{fault.SLOT}.json',data)
    keep(EVIDENCE/f'safety-{fault.SLOT}.json',safety)
    entry=catalog.entries[fault.TOKEN]
    proof=dict(kind=fault.KIND,original=fault.TOKEN,source=fault.SOURCE,frame_count=fault.FRAMES,
               slot=fault.SLOT,platform=result['platform'],algorithm=result['algorithm'],control_rejections=[],
               wall_only=0,result_sha256=digest(result),archive_sha256=entry['archive'],
               archived_bytes=_usage(recording.path),write_queue=recording.manifest['write_queue'],
               wait_frames=fault.POINTS,review_frames=data['frames'],trace=fault.TRACE,
               safety=fault.SAFETY,seal=fault.SEAL,raw=fault.RAW,note=fault.NOTE)
    keep(VERIFIED/f'position-{fault.SLOT}.json',proof)
    keep(EVIDENCE/f'position-{fault.SLOT}.json',proof)
    require(formal_audit.verify(OUT,VERIFIED)==fault.RECORDS,'原生回放总数')
    require(formal_audit.replay(catalog,formal_audit.player(catalog),fault.TOKEN,proof)
            ==read(VERIFIED/f'replay-{fault.SLOT}.json'),'原生回放与逐帧时间不符')
    log=EVIDENCE/f'log-receipt-{fault.SLOT}.json'
    if not log.exists():
        representative_post.audit(OUT,EVIDENCE,fault.SLOT,fault.TOKEN)
    if not (OUT/f'timing/{fault.SLOT}.ready').exists():
        representative_post.complete(OUT,EVIDENCE,fault.SLOT,fault.TOKEN)
    ready=representative_post.receipt(OUT,EVIDENCE,read(OUT/'dispatch'),fault.SLOT,fault.TOKEN)
    require(ready==read(OUT/f'timing/{fault.SLOT}.ready'),'补封后回执不符')
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(controller.IMPORTS),PYTHONDONTWRITEBYTECODE='1')
    subprocess.run([sys.executable,'-B',controller.helper('check_receipts',OUT),EVIDENCE,'--full'],
                   env=env,check=True,stdout=subprocess.DEVNULL)
    print('独立凭证',digest(proof),digest(ready),ready,flush=True)


def recheck():
    from formal_stage import check_writer
    from probes.representative_post import receipt
    path=EVIDENCE/f'repair-{fault.SLOT}.json'
    ready=receipt(OUT,EVIDENCE,read(OUT/'prepare'),fault.SLOT,fault.TOKEN)
    require(not path.exists() and digest(ready)==fault.READY and ready==read(OUT/f'timing/{fault.SLOT}.ready')
            and digest(read(RECEIPT))==fault.SEAL and digest(read(EVIDENCE/f'safety-{fault.SLOT}.json'))==fault.SAFETY
            and digest(read(EVIDENCE/f'wait-count-{fault.SLOT}.json'))==fault.TRACE
            and digest(read(EVIDENCE/f'position-{fault.SLOT}.json'))==fault.POSITION,'缺独立复算或已有补测凭证')
    probes=[]
    for _ in range(5):
        time.sleep(5)
        p=check_writer(OUT.parent,200)
        require(len(p['sync_ms'])==200 and p['ok'] is (max(p['sync_ms'])<50) and p['free']>=51*GIB,
                '同盘复检测量或余量不符')
        probes.append(p)
        print('同盘复检',len(p['sync_ms']),max(p['sync_ms']),p['ok'],flush=True)
        if len(probes)>=2 and all(q['ok'] for q in probes[-2:]):
            break
    if not all(q['ok'] for q in probes[-2:]):
        keep(EVIDENCE/(f'writer-{fault.SLOT}-'+digest(probes)[:12]+'.json'),probes)
        raise ValueError('同盘复核仍超限')
    require(protected()==read(OUT/'before.json'),'复检期间现场变化')
    keep(path,dict(original=fault.TOKEN,original_digest=fault.POSITION,retry_slot=fault.RETRY,
                   trace=fault.TRACE,safety=fault.SAFETY,probes=probes,
                   remedy=fault.REMEDY))
    print('关联凭证',digest(read(path)),flush=True)


def close(ticket,budget):
    from formal_checkpoint import collect
    log=events(OUT)
    starts={e['slot']:e['token'] for e in log if e['event']=='开始'}
    used,recovery=controller.account(OUT,ticket,history(budget.path,True),log,closing=True)
    require(used==fault.BEFORE_NS+fault.ACTIVE_NS+fault.EXTRA_NS and recovery['retry']==fault.RETRY,
            f'{fault.SLOT} 补封累计用时不符')
    ck=collect(OUT)
    controller.check_source(OUT,ck)
    controller.verify_replays(OUT,ck)
    fault.check_queue(ticket,controller.schedule(OUT),starts,len(ck['records']))
    prior_safety=None
    if fault.SLOT==4246:
        from formal_safety import check_run
        catalog=Catalog(STATE,ROOT)
        entry=catalog.entries[starts[4245]]
        rows,candidates=approved(STATE)[:2]
        row,=[v for v in rows if digest(v)==entry['campaign']['cid']==fault.CID]
        prior_safety=check_run(catalog.recorded_run(starts[4245]),row,candidates,entry)
        require(not prior_safety['violations'] and not prior_safety['unresolved']
                and prior_safety['rejected_in_motion_ms']==[20400,20450,20500,20550]
                and [e['slot'] for e in log if e['event']=='拒控留档']==[4245]
                and not (EVIDENCE/'safety-4245.json').exists(),'4245 运动中拒控复核不符')
    check=budget.check('收尾',used,fault.RETRY,save=False)
    require(check['completed']==fault.RECORDS-181 and not check['stop'] and not ck['pending_attempts']
            and protected()==read(OUT/'before.json'),'补封后容量、实录次数或现场异常')
    print('独立封账预演通过',used,check['bytes'],flush=True)
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(controller.IMPORTS),PYTHONDONTWRITEBYTECODE='1')
    controller.seal(OUT,ticket,env)
    source,tag,total=controller.latest()
    require(source==OUT and total==used and (not prior_safety or prior_safety==read(EVIDENCE/'safety-4245.json')),
            '断点与复核不符')
    print(f'{fault.SLOT} 补封后已关闭并核实',tag,used,flush=True)


def run(action):
    require(__debug__ and Path.cwd()==ROOT.parent,'须在工程根目录启用完整核验')
    require(action!='capacity' or fault.SLOT in (4255,4259),'独立补算只适用第 340、360 次')
    with (ROOT/'runs/Q28-R1.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ticket=fault.inputs(OUT)
        require(protected()==read(OUT/'before.json') and revision(OUT/'S')==ticket['revision']
                and implementation(OUT/'S')==ticket['implementation'] and controller.new_copies(ROOT)[-1]==OUT
                and not any(p.exists() for p in (OUT/'summary.json',OUT/'next-stage.json',
                    controller.checkpoint('R1-'+OUT.name))),'停服、版本、最新现场或断点状态不符')
        controller.support(OUT/'S',ticket['support'])
        if fault.SLOT==4259:
            require(fault.TRACE and fault.POINTS and ticket['pause_after']==1
                    and ticket['boot']==controller.boot_clock() and 'wait_retry' not in ticket
                    and ticket['next']==ticket['full_plan_next']==4259
                    and (action=='archive' or fault.SEAL and fault.EXTRA_NS>0
                         and digest(read(RECEIPT))==fault.SEAL),
                    '4259 仅按同一次停派、已核缺口与实测补封分步处理')
        budget=Capacity(ROOT,ticket,OUT)
        with ReadLedger(STATE).transaction() as db:
            result=fault.stopped(db)
            require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                    and db.execute('SELECT max(slot) FROM slots').fetchone()[0]==fault.RETRY-1,'原台账有变动')
        recording=read_run(STATE/'runs',fault.TOKEN)
        require(completion(recording)==result['completion'] and recording.audit()['status']=='verified'
                and recording.manifest['campaign']['slot']==fault.SLOT and recording.manifest['frame_count']==fault.FRAMES,
                '锁定记录身份、原始收尾或双流回读不符')
        archive(recording,budget,ticket)
        if action=='inspect':
            _,data,safety=recompute(recording)
            print('复算',digest(data),digest(safety),safety['minimum'],flush=True)
        if action=='review':
            review(recording,result)
        if action=='recheck':
            recheck()
        if action=='capacity':
            if fault.SLOT==4259:
                from representative_capacity_recovery import recover_360
                print('第 360 次容量与累计计时复核',*recover_360(budget,ticket,fault),flush=True)
            else:
                from representative_capacity_recovery import recover_340
                print('第 340 次容量与累计计时复核',*recover_340(budget,ticket,fault),flush=True)
        if action=='close':
            close(ticket,budget)
        require(fault.inputs(OUT)==ticket and protected()==read(OUT/'before.json'),'补封后原件或服务变化')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['archive','inspect','review','recheck','capacity','close'])
    parser.add_argument('--slot',type=int,choices=tuple(BY_SLOT),default=3682)
    args=parser.parse_args()
    fault=BY_SLOT[args.slot]
    OUT=ROOT/'runs'/fault.SOURCE
    STATE=OUT/'S/runs/tad-sim'
    VERIFIED=OUT/'verified'
    RECEIPT=VERIFIED/f'seal-{fault.SLOT}.json'
    run(args.action)
