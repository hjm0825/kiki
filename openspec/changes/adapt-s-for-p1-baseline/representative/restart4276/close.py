"""原停派副本的独立关段。只读检查通过后才可追加一次收尾，不写原台账，不启动服务。"""
from pathlib import Path
import fcntl
import json
import os
import sys

from formal import digest, implementation, require
from formal_archive import ReadLedger
from probes import representative_run as ctl
from probes.formal_checkpoint import collect
from probes.isolated import protected
from representative import ROOT,EVIDENCE,read,check_source
from representative_guard import events, revision
from representative_budget import Capacity, history, new_copies
from release_store import digest_file
from representative_interruption import FIRST, SECOND, THIRD as inc
import representative_transition as transition

OUT=ROOT/'runs'/inc.SOURCE
STATE=OUT/inc.STATE
CHECKPOINT=ctl.checkpoint('R1-'+OUT.name)
PROOF=EVIDENCE/f'migration-R1-{OUT.name}.json'


def verify(path):
    require(path.is_file() and path.resolve(strict=True)==path and path.stat().st_nlink==1,'关段凭证身份错误')
    with path.open('rb') as fp:
        os.fsync(fp.fileno())
    fd=os.open(path.parent,os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def check_and_close(save):
    require(new_copies(ROOT)[-1]==OUT and not any(p.exists() or p.is_symlink() for p in
            (OUT/'next-stage.json',OUT/'summary.json',CHECKPOINT,PROOF)),'已有关段结果或非最新现场，请先核对')
    t=read(OUT/'dispatch')
    log=events(OUT)
    inc.verified(check_fix=True)
    require(protected()==read(OUT/'before.json')==read(OUT/'after.json') and not read(OUT/'after.json')['services']
            and t['revision']==revision(OUT/'S') and t['implementation']==implementation(OUT/'S')
            and t['checkpoint']==digest_file(ctl.checkpoint(t['tag'])),'现场、旧实现或前序断点变动')
    ctl.support(OUT/'S',t['support'])
    ctl.support()
    old=read(ctl.checkpoint(t['tag']))
    check_source(ROOT/'runs'/inc.PREVIOUS,old)
    budget=Capacity(ROOT,t,OUT)
    require(budget.last==inc.HEAD,'中断预算头已变化')
    with ReadLedger(STATE).transaction() as db:
        inc.stopped(db)
        db_count,attempts=db.execute("""SELECT count(*),sum(json_extract(result,'$.executed')) FROM attempts""").fetchone()
        require(t['lp_retry']==t['next']==inc.SLOT and t['pause_after']==1
                and db.execute('SELECT count(*) FROM formal_repairs').fetchone()[0]==66,
                '补测关联或独立发车异常')
        require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone()
                and db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4276,'原账本变动')
    used,recovery=ctl.account(OUT,t,history(budget.path,True),log,closing=True)
    ck=collect(OUT)
    check_source(OUT,ck)
    ctl.verify_replays(OUT,ck)
    starts={e['slot']:e['token'] for e in log if e['event']=='开始'}
    queue=ctl.schedule(OUT)
    inc.check_queue(t,queue,starts,len(ck['records']))
    prior=[v for v in ck['records'] if v['source']!=OUT.name]
    new=[v for v in ck['records'] if v['source']==OUT.name]
    require(prior==old['records'] and len(prior)==561 and not new and list(starts)==[4276]
            and ck['repair_links']==old['repair_links']+[dict(original=3945,retry=4276)]
            and ck['interruptions']==old['interruptions']+[inc.marker()]
            and db_count==565 and attempts==564
            and ctl.coverage(OUT)['selected']['executed']==queue['selected_executed']==221
            and used==inc.USED_NS and recovery['retry']==inc.RETRY,'新旧档案、排队或累计用时不符')
    dry=budget.check('收尾',used,inc.RETRY,save=False)
    require(dry['completed']==383 and not dry['stop'] and dry['interruption']['count']==3
            and dry['interruption']['bytes']==160043008
            and dry['allocated']['retest']>=budget.previous['allocated']['retest']+inc.SIZE
            and dry['allocated']['original']==budget.previous['allocated']['original']
            and dry['forecast']['by_category']['S09']['interrupted']==3
            and dry['forecast']['pending']==dict(retest=1,diagnostic=7)
            and t['lp_release']==FIRST.require_vehicle_release(old)
            and ck['interruptions']==[FIRST.marker(),SECOND.marker(),inc.marker()] and protected()==read(OUT/'before.json'),
            '容量、发车次数、补测队列或原库状态变化')
    print('关段预演通过',dict(complete=len(ck['records']),interrupted=len(ck['interruptions']),
          used_ns=used,bytes=dry['bytes'],remaining_bytes=dry['remaining_bytes'],next=inc.RETRY),flush=True)
    if save:
        budget.verify()
        env=dict(os.environ,PYTHONPATH=os.pathsep.join(ctl.IMPORTS),PYTHONDONTWRITEBYTECODE='1')
        ctl.seal(OUT,t,env)
        for f in [CHECKPOINT,OUT/'summary.json',OUT/'next-stage.json',budget.path,
                  *(EVIDENCE/f'position-{n}.json' for n in inc.ORDER[:-1])]:
            verify(f)
        check_closed(write=True)


def check_closed(*,write=False):
    closed=read(CHECKPOINT)
    check_source(OUT,closed)
    require(ctl.latest()==(OUT,'R1-'+OUT.name,inc.USED_NS) and closed['interruptions']==[FIRST.marker(),SECOND.marker(),inc.marker()]
            and len(closed['records'])==561 and closed['recovery']['interruption']==inc.PROOF
            and read(OUT/'next-stage.json')==ctl.schedule(OUT)
            and protected()==read(OUT/'after.json'),'跨段计量、现场或队列复核失败')
    proof=transition.describe(OUT,closed,ROOT)
    require(proof['changed']=={'tad_ros_runtime.py':['dca31d2b02f3a09f5313feaffbf209c926438e250d4ba707b236a6650bf122a4',
            '1b3285ad54fafb7d594ea9155ccc7dc7848d794053b388bac1b474d5b875d8da']}
            and proof['complete']==561 and proof['count']==564
            and len(proof['scenes'])==107 and proof['interruptions']==[FIRST.marker(),SECOND.marker(),inc.marker()]
            and proof['previous']==read(OUT/'dispatch')['implementation']
            and proof['old_environment']!=proof['new_environment'],'历史绑定、环境或计数变化')
    if write and not PROOF.exists():
        ctl.write(PROOF,proof)
    verify(PROOF)
    require(read(PROOF)==proof,'迁移凭证冲突')
    print('原停派已关闭，环境差异只有同帧守卫',digest(proof),closed['representative'],flush=True)


if __name__=='__main__':
    require(__debug__ and Path.cwd()==ROOT.parent and sys.argv[1:] in (['dry'],['close'],['verify']),'入口或参数错误')
    with (ROOT/'runs/Q28-R1.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1]=='verify':
            check_closed()
        else:
            check_and_close(sys.argv[1]=='close')
