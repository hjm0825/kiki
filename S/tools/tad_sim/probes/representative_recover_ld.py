"""离线补封 4238。先核对原件和停服状态，再独立复核与封账。"""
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
from representative_guard import BUDGET, events, revision, usage
import representative_ld_recovery as fault

OUT=ROOT/'runs'/fault.SOURCE
STATE=OUT/'S/runs/tad-sim'
VERIFIED=OUT/'verified'
RECEIPT=VERIFIED/'seal-4238.json'


def originals(recording):
    files,links=_targets(recording.path)
    require(digest([{n:digest_file(file) for n,file in files.items()},links])==fault.RAW,
            '4238 原始双流、原生日志或链接变化')
    return sum(file.stat().st_size for file in files.values())


def archive(recording,budget,ticket):
    size=originals(recording)
    extra=measure(OUT,set())+2*size+GIB
    log=events(OUT)
    require(budget.last==fault.HEAD and budget.previous['completed']==325
            and usage(log[:-4],ticket['used_ns'])==fault.BEFORE_NS==budget.previous['used_ns']
            and log[-2]['ns']-log[-4]['ns']==fault.ACTIVE_NS
            and budget.previous['bytes']+extra<LIMIT and shutil.disk_usage(OUT).free>51*GIB+extra
            and fault.BEFORE_NS+fault.ACTIVE_NS+600*10**9<BUDGET,'补封前空间、用时或来源不足')
    controller.verify_review_order(OUT,ticket,log[:-4],EVIDENCE)
    start=VERIFIED/'seal-start-4238.json'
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


def offline_clock(recording,row):
    """严格校验原始序列。冲突报文单列，永远不补时戳、不用于通过判定。"""
    from first_wire import VIS,OBJECTS,LD,visual
    from pilot_readback import decode
    from probes.formal_ld_check import reconcile
    from representative_business_trace import Audit
    from representative_evidence import Controls,configuration,sweep_times
    from representative_s04_replay import Decisions

    setup=configuration(recording,row)
    review=Audit(recording,row,setup,Controls(recording.run_id,setup['epoch']))
    bad=[]
    window=[]
    wire=[]
    forwarded=occupied=0

    class Diagnostic(Decisions):
        def step(self,frame,sources):
            t=frame['sdk_ms']
            if t!=72250:
                return super().step(frame,sources)
            # 本帧只允许一个 VIS 消息。仅把同帧的其他通道送入正常核验。
            rec,=frame['wire'][VIS]
            require(digest(rec)=='649bb1026fe0f3ee126b092e544baba5b9cb77c0d5e0fdc54f4aac803499c3b6'
                    and rec['sequence']==45429 and rec['observed_sdk_ms']==72200
                    and rec['clock_origin_ms']==1000,'冲突标记身份错配')
            marks=[a for a in decode(rec).markers if a.action==0]
            mark,=[a for a in marks if a.ns=='dynamic_decision/status']
            sample=visual(mark,rec['clock_origin_ms'])
            log=self.logs[690]
            require(sample==dict(seq=690,objects=0,sample_ms=72200,snapshot_ms=72200,received_ms=72150)
                    and sources[72200]==[] and log['received']==1 and log['age_s']==.05
                    and log['count']==log['predictions']==0 and log['line']==29968
                    and not any(a.ns.startswith('dynamic_decision/target/') for a in marks),
                    '冲突样本并非同一条无目标输入')
            try:
                reconcile(sample,[],log,sources[72200],t)
            except ValueError as e:
                require(str(e)=='正式采集核验失败 · LD 输入时钟或顺序','时钟冲突复现失败')
                bad.append(dict(frame_ms=t,observed_ms=rec['observed_sdk_ms'],sequence=45429,
                                sample=sample,status=mark.text,log=log,wire_sha256=digest(rec),error=str(e)))
            else:
                raise ValueError('原始顺序检查未拒绝冲突输入')
            super().step(dict(frame,wire={k:v for k,v in frame['wire'].items() if k!=VIS}),sources)

    review.ld=ld=Diagnostic(recording)
    for frame in recording.frames(review.channels()|{'wire:/clock'}):
        t=frame['sdk_ms']
        review.step(frame)
        for rec in frame['wire'].get(OBJECTS,[]):
            forwarded+=1
            occupied+=int(bool(decode(rec).obstacles))
        if 72150<=t<=72300:
            c=frame['control']
            require(frame['navigation']['task']==fault.TOKEN+'/1' and c['accepted']
                    and not review.sources[t] and frame['clearance']>26,'冲突前后源帧或授权错配')
            window.append(dict(ms=t,sequence=c['sequence'],speed=frame['speed'],x=frame['x'],
                               clearance=frame['clearance'],brake=c['brake'],task=frame['navigation']['task']))
            for topic in ('/clock',OBJECTS,LD,VIS):
                for rec in frame['wire'].get(topic,[]):
                    if rec['observed_sdk_ms']==72200:
                        wire.append(dict(topic=topic,sequence=rec['sequence'],at_ms=t,
                                         monotonic_ns=rec['monotonic_ns'],payload=digest(rec['cdr_zlib'])))
    wire.sort(key=lambda v:v['monotonic_ns'])
    require([v['sequence'] for v in wire]==[45415,45426,45427,45429]
            and len(set(v['monotonic_ns'] for v in wire))==4
            and [v['sequence'] for v in window]==[1433,1434,1435,1436]
            and len(bad)==1 and len(ld.logs)==989 and len(ld.rows)==382 and 690 not in ld.rows
            and sum(bool(v['ids']) for v in ld.rows.values())==66
            and all(v['status']=='已核对' for v in ld.rows.values())
            and (forwarded,occupied)==(2072,352),'转发、控制、节点日志或标记不符')
    trace=review.result(recording)
    sweep_times(trace['frames'],trace['sweep'])
    trace['frames'].update(start=0,dispatch=setup['dispatch_ms'],last=104250)
    require(len(review.sources)==2086 and not review.gaps and not review.collision
            and review.last['arrived']==recording.outcome['arrived'] is True
            and trace['sweep']['frames']==2086 and not trace['sweep']['contacts']
            and not trace['sweep']['unresolved'],'时钟异常旁证缺帧或存在未解决接触')
    return dict(slot=4238,token=fault.TOKEN,raw=fault.RAW,original_result=fault.RESULT,
                strict_matches=len(ld.rows),with_ids=66,forwarded=forwarded,with_objects=occupied,
                rejected=bad,source_window=window,monitor_order=wire,trace=trace,
                note='LD 接收时刻由节点仿真钟和接收年龄推回，与源戳相差一步。转发链不能证明 LD 回调先后。'
                     '丢弃该标记的派生结果仅作旁证，不计入有效判定。')


def recompute(recording):
    from formal_safety import check_run
    catalog=Catalog(STATE,ROOT)
    entry=catalog.entries[fault.TOKEN]
    rows,candidates=approved(STATE)[:2]
    row,=[v for v in rows if digest(v)==entry['campaign']['cid']==fault.CID]
    require(entry['result']==fault.RESULT and row['category']=='S07','条件或诊断身份不符')
    data=offline_clock(recording,row)
    safety=check_run(recording,row,candidates,entry)
    require(safety['frames']==2086 and safety['intervals']==2085 and not safety['violations']
            and not safety['unresolved'] and not safety['rejected_in_motion_ms']
            and safety['minimum']==data['trace']['sweep']['minimum'],'独立扫掠或运动中拒控待核实')
    return catalog,data,safety


def review(recording,result):
    from probes import formal_audit,representative_post
    from retention import _usage
    require(digest(read(RECEIPT))==fault.SEAL,'4238 补封凭证变化')
    catalog,data,safety=recompute(recording)
    require(digest(data)==fault.TRACE and digest(safety)==fault.SAFETY,'4238 原件、复算或安全核对变化')
    keep(EVIDENCE/'ld-clock-4238.json',data)
    keep(EVIDENCE/'safety-4238.json',safety)
    entry=catalog.entries[fault.TOKEN]
    proof=dict(kind='ld_clock_review',original=fault.TOKEN,source=fault.SOURCE,frame_count=2086,
               slot=4238,platform=result['platform'],algorithm=result['algorithm'],control_rejections=[],
               wall_only=0,result_sha256=digest(result),archive_sha256=entry['archive'],
               archived_bytes=_usage(recording.path),write_queue=recording.manifest['write_queue'],
               clock_frames=fault.POINTS,review_frames=data['trace']['frames'],trace=fault.TRACE,
               safety=fault.SAFETY,seal=fault.SEAL,raw=fault.RAW,note=data['note'])
    keep(VERIFIED/'position-4238.json',proof)
    keep(EVIDENCE/'position-4238.json',proof)
    require(formal_audit.verify(OUT,VERIFIED)==507,'原生回放总数')
    require(formal_audit.replay(catalog,formal_audit.player(catalog),fault.TOKEN,proof)
            ==read(VERIFIED/'replay-4238.json'),'原生回放与逐帧时间不符')
    log=EVIDENCE/'log-receipt-4238.json'
    if not log.exists():
        representative_post.audit(OUT,EVIDENCE,4238,fault.TOKEN)
    if not (OUT/'timing/4238.ready').exists():
        representative_post.complete(OUT,EVIDENCE,4238,fault.TOKEN)
    ready=representative_post.receipt(OUT,EVIDENCE,read(OUT/'dispatch'),4238,fault.TOKEN)
    require(ready==read(OUT/'timing/4238.ready'),'补封后回执不符')
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(controller.IMPORTS),PYTHONDONTWRITEBYTECODE='1')
    subprocess.run([sys.executable,'-B',controller.helper('check_receipts',OUT),EVIDENCE,'--full'],
                   env=env,check=True,stdout=subprocess.DEVNULL)
    print('独立凭证',digest(proof),digest(ready),ready,flush=True)


def recheck():
    from formal_stage import check_writer
    from probes.representative_post import receipt
    path=EVIDENCE/'repair-4238.json'
    ready=receipt(OUT,EVIDENCE,read(OUT/'prepare'),4238,fault.TOKEN)
    require(not path.exists() and digest(ready)==fault.READY and ready==read(OUT/'timing/4238.ready')
            and digest(read(RECEIPT))==fault.SEAL and digest(read(EVIDENCE/'safety-4238.json'))==fault.SAFETY
            and digest(read(EVIDENCE/'ld-clock-4238.json'))==fault.TRACE
            and digest(read(EVIDENCE/'position-4238.json'))==fault.POSITION,'缺独立复算或已有补测凭证')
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
        keep(EVIDENCE/('writer-4238-'+digest(probes)[:12]+'.json'),probes)
        raise ValueError('同盘复核仍超限')
    require(protected()==read(OUT/'before.json'),'复检期间现场变化')
    keep(path,dict(original=fault.TOKEN,original_digest=fault.POSITION,retry_slot=4244,
                   trace=fault.TRACE,safety=fault.SAFETY,probes=probes,
                   remedy='对 4238 补齐跳过的归档和独立核验。空帧 690 接收仿真钟比源戳早 50 毫秒，'
                          '原判与冲突记录保留，未证明回调顺序根因。新副本独立重启各模块，'
                          '按原时钟规则对同一条件补测一次。另有四次诊断，不重复生成。'))
    print('关联凭证',digest(read(path)),flush=True)


def close(ticket,budget):
    from formal_checkpoint import collect
    from formal_safety import check_run
    log=events(OUT)
    starts={e['slot']:e['token'] for e in log if e['event']=='开始'}
    used,recovery=controller.account(OUT,ticket,history(budget.path,True),log,closing=True)
    require(used==75470788880863 and recovery['retry']==4244,'4238 补封累计用时不符')
    ck=collect(OUT)
    controller.check_source(OUT,ck)
    controller.verify_replays(OUT,ck)
    fault.check_queue(ticket,controller.schedule(OUT),starts,len(ck['records']))
    catalog=Catalog(STATE,ROOT)
    entry=catalog.entries[starts[3678]]
    rows,candidates=approved(STATE)[:2]
    row,=[v for v in rows if digest(v)==entry['campaign']['cid']==fault.CID]
    safety=check_run(catalog.recorded_run(starts[3678]),row,candidates,entry)
    require(not safety['violations'] and not safety['unresolved'] and not (EVIDENCE/'safety-3678.json').exists()
            and [e['slot'] for e in log if e['event']=='拒控留档']==[3678]
            and not ck['pending_attempts'],'3678 拒控复核、台账或凭证异常')
    check=budget.check('收尾',used,4244,save=False)
    require(check['completed']==326 and not check['stop'] and protected()==read(OUT/'before.json'),
            '补封后容量、实录次数或现场异常')
    print('独立封账预演通过',used,check['bytes'],digest(safety),flush=True)
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(controller.IMPORTS),PYTHONDONTWRITEBYTECODE='1')
    controller.seal(OUT,ticket,env)
    source,tag,total=controller.latest()
    require(source==OUT and total==used and safety==read(EVIDENCE/'safety-3678.json'),'断点与复核不符')
    print('4238 补封后已关闭并核实',tag,used,flush=True)


def run(action):
    require(__debug__ and Path.cwd()==ROOT.parent,'须在工程根目录启用完整核验')
    with (ROOT/'runs/Q28-R1.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ticket=fault.inputs(OUT)
        require(protected()==read(OUT/'before.json') and revision(OUT/'S')==ticket['revision']
                and implementation(OUT/'S')==ticket['implementation'] and controller.new_copies(ROOT)[-1]==OUT
                and not any(p.exists() for p in (OUT/'summary.json',OUT/'next-stage.json',
                    controller.checkpoint('R1-'+OUT.name))),'停服、版本、最新现场或断点状态不符')
        controller.support(OUT/'S',ticket['support'])
        budget=Capacity(ROOT,ticket,OUT)
        with ReadLedger(STATE).transaction() as db:
            result=fault.stopped(db)
            require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                    and db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4243,'原台账有变动')
        recording=read_run(STATE/'runs',fault.TOKEN)
        require(completion(recording)==result['completion'] and recording.audit()['status']=='verified'
                and recording.manifest['campaign']['slot']==4238 and recording.manifest['frame_count']==2086,
                '锁定记录身份、原始收尾或双流回读不符')
        archive(recording,budget,ticket)
        if action=='review':
            review(recording,result)
        if action=='recheck':
            recheck()
        if action=='close':
            close(ticket,budget)
        require(fault.inputs(OUT)==ticket and protected()==read(OUT/'before.json'),'补封后原件或服务变化')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['archive','review','recheck','close'])
    run(parser.parse_args().action)
