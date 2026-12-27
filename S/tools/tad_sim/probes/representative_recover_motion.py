"""652 专项离线补封。每步只新增缺少的凭证，原始采样、异常事件和台账均不改写。"""
import argparse
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import representative_run as controller
from formal import GIB, approved, digest, implementation, require
from formal_archive import Catalog, ReadLedger
from formal_writer import completion
from history import read_run
from isolated import protected
from recording_storage import STORE, _targets, _verify, seal
from release_store import digest_file
from representative import EVIDENCE, ROOT, read
from representative_budget import Capacity, LIMIT, history, measure
from representative_guard import BUDGET, events, revision
import representative_motion_recovery as fault

OUT=ROOT/'runs'/fault.SOURCE
STATE=OUT/'S/runs/tad-sim'
VERIFIED=OUT/'verified'
RECEIPT=VERIFIED/'seal-652.json'


def keep(path,value):
    if not path.exists():
        controller.write(path,value)
    require(path.resolve(strict=True)==path and digest(read(path))==digest(value),'专项凭证变化 '+path.name)


def originals(run):
    files,links=_targets(run.path)
    require(digest([{n:digest_file(file) for n,file in files.items()},links])==fault.RAW,
            '原始双流、原生日志或链接变化')


def archive(ticket,run,budget):
    originals(run)
    extra=measure(OUT,set())+2*sum(p.stat().st_size for p in _targets(run.path)[0].values())+GIB
    require(budget.last==fault.HEAD and budget.previous['completed']==43
            and budget.previous['bytes']+extra<LIMIT and shutil.disk_usage(OUT).free>51*GIB+extra
            and ticket['used_ns']+600*10**9<BUDGET,'补封前空间、用时或来源不足')
    start=VERIFIED/'seal-start-652.json'
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if not start.exists():
        require(not (run.path/STORE).exists(),'补封前存在未登记归档')
        keep(start,dict(ns=time.monotonic_ns(),wall=time.time(),boot=boot,token=fault.TOKEN,raw=fault.RAW))
    begin=read(start)
    require(begin['token']==fault.TOKEN and begin['raw']==fault.RAW and begin['boot']==boot
            and begin['ns']>events(OUT)[-1]['ns'],'补封起点与事故不符')
    if not RECEIPT.exists():
        storage=seal(run,51*GIB,keep_sources=True)
        info=_verify(run.path,run.path/STORE,True)
        originals(run)
        keep(RECEIPT,dict(begin=begin,end_ns=time.monotonic_ns(),wall=time.time(),storage=storage,
                          archive=digest(info),inputs=fault.INPUTS,head=budget.last))
    receipt=read(RECEIPT)
    require(receipt['begin']==begin and receipt['inputs']==fault.INPUTS and receipt['head']==fault.HEAD
            and receipt['archive']==digest(_verify(run.path,run.path/STORE,True))
            and begin['ns']<receipt['end_ns']<=time.monotonic_ns(),'补封时钟或索引变化')
    originals(run)
    print('原件保留，补封逐字节核对完成',receipt['archive'],receipt['storage'],
          (receipt['end_ns']-begin['ns'])/1e9,flush=True)


def recompute(recording):
    from representative_evidence import trace
    data=trace(recording,recording.manifest['formal'])
    require(digest(data)==fault.TRACE and data['count']==data['sweep']['frames']==3651
            and data['sweep']['intervals']==3650 and not data['sweep']['contacts']
            and not data['sweep']['unresolved'],'修复前后原件或复算结果变化')
    keep(EVIDENCE/'motion-652.json',data)
    print('逐帧复算',data['sweep'],flush=True)
    return data


def review(recording,result):
    from probes import formal_audit,representative_post
    from formal_stage import check_writer
    from formal_safety import check_run
    from retention import _usage
    receipt=read(RECEIPT)
    require(digest(receipt)==fault.SEAL,'补封凭证变化')
    data=recompute(recording)
    catalog=Catalog(STATE,ROOT)
    entry=catalog.entries[fault.TOKEN]
    rows,candidates=approved(STATE)[:2]
    row,=[v for v in rows if digest(v)==entry['campaign']['cid']]
    safety=check_run(recording,row,candidates,entry)
    require(safety['frames']==3651 and safety['intervals']==3650 and not safety['violations']
            and not safety['unresolved'] and not safety['rejected_in_motion_ms']
            and safety['minimum']==data['sweep']['minimum'],'独立扫掠或运动中拒控待核实')
    keep(EVIDENCE/'safety-652.json',safety)
    print('独立安全重建',digest(safety),flush=True)
    proof=dict(kind='motion_review',original=fault.TOKEN,source=fault.SOURCE,frame_count=3651,
               slot=652,platform=result['platform'],algorithm=result['algorithm'],control_rejections=[],
               wall_only=0,result_sha256=digest(result),archive_sha256=entry['archive'],
               archived_bytes=_usage(recording.path),write_queue=recording.manifest['write_queue'],
               motion_frames=fault.POINTS,review_frames=data['frames'],trace=digest(data),
               safety=digest(safety),seal=fault.SEAL,fixed=fault.FIXED,raw=fault.RAW,
               note='极小加速度下用相近速度相减反推时长产生消减误差。原件保留，原判证据不足，关联复测单列。')
    keep(VERIFIED/'position-652.json',proof)
    require(formal_audit.verify(OUT,VERIFIED)==225,'原生回放总数')
    require(formal_audit.replay(catalog,formal_audit.player(catalog),fault.TOKEN,proof)
            ==read(VERIFIED/'replay-652.json'),'原生回放与逐帧时间不符')
    if not (EVIDENCE/'log-receipt-652.json').exists():
        representative_post.audit(OUT,EVIDENCE,652,fault.TOKEN)
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(controller.IMPORTS),PYTHONDONTWRITEBYTECODE='1')
    subprocess.run([sys.executable,'-B',controller.helper('check_receipts',OUT),EVIDENCE,'--full'],
                   env=env,check=True,stdout=subprocess.DEVNULL)
    path=EVIDENCE/'repair-652.json'
    if not path.exists():
        probes=[]
        for _ in range(10):
            probes.append(check_writer(OUT,200))
            if len(probes)>=2 and all(p['ok'] for p in probes[-2:]):
                break
        require(len(probes)>=2 and all(p['ok'] for p in probes[-2:]),'写盘探测未连续合格')
        keep(path,dict(original=fault.TOKEN,original_digest=digest(proof),probes=probes,retry_slot=4110,
                       remedy='仅修正审计器的匀加速持续时间，保留速度和姿态阈值及原始判定。',
                       trace=fault.TRACE,safety=digest(safety),fixed=fault.FIXED))
    print('位置与复核凭证',digest(proof),digest(read(path)),flush=True)



def run(action):
    require(__debug__ and Path.cwd()==ROOT.parent,'须在工程根目录启用完整核验')
    with (ROOT/'runs/Q28-R1.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ticket=fault.inputs(OUT)
        require(protected()==read(OUT/'before.json') and revision(OUT/'S')==ticket['revision']
                and implementation(OUT/'S')==ticket['implementation']
                and digest_file(ROOT/fault.SWEEP)==fault.FIXED,'检测到在用服务、代码或受保护原库变化')
        controller.support(OUT/'S',ticket['support'])
        budget=Capacity(ROOT,ticket,OUT)
        with ReadLedger(STATE).transaction() as db:
            result=fault.stopped(db)
            require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                    and db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4109,'原台账有变动')
        recording=read_run(STATE/'runs',fault.TOKEN)
        require(completion(recording)==result['completion'] and recording.audit()['status']=='verified'
                and recording.manifest['campaign']['slot']==652 and recording.manifest['frame_count']==3651,
                '锁定记录身份、原始收尾或双流回读不符')
        archive(ticket,recording,budget)
        if action=='review':
            review(recording,result)
        if action=='close':
            fault.verified()
            require(not any(path.exists() for path in (OUT/'summary.json',OUT/'next-stage.json',
                    controller.checkpoint('R1-'+OUT.name))),'已有断点，禁止重签')
            require(protected()==read(OUT/'before.json'),'收尾前现场变化')
            used,_=fault.account(OUT,history(budget.path,True),closing=True)
            check=budget.check('收尾',used,4110,save=False)
            require(check['completed']==44 and not check['stop'],'补封后容量或实录计数异常')
            env=dict(os.environ,PYTHONPATH=os.pathsep.join(controller.IMPORTS),PYTHONDONTWRITEBYTECODE='1')
            controller.seal(OUT,ticket,env)
            source,tag,used=controller.latest()
            require(source==OUT and used==read(OUT/'summary.json')['budget']['used_ns'],'断点回读')
            print('补封收尾核对',tag,used,flush=True)
        require(fault.inputs(OUT)==ticket and protected()==read(OUT/'before.json'),'补封后原件或服务变化')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['archive','review','close'])
    run(parser.parse_args().action)
