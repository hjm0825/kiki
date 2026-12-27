"""从项目入口执行离线回归，锁定运行版本、单车迁移和输出。拒绝并发及测试中变动。"""
import os
import fcntl
import time
import subprocess
from pathlib import Path
from datetime import datetime
from formal import require
from release_store import digest_file
from representative import EVIDENCE,CHANGE
from representative_transition import require_pinned
from representative_interruption import THIRD
from probes.isolated import protected
from restart4276.release import save
from formal import digest, implementation
from representative_guard import revision
from representative import ROOT, read
from probes import representative_run as ctl
import migration_review
def deployed():
    return migration_review.files(ROOT,dict(implementation=implementation(),revision=revision(),support=ctl.SUPPORT,writer_review=ctl.WRITER))


def reviewers():
    base=CHANGE/'representative'
    return {str(p.relative_to(base)):digest_file(p) for p in sorted(base.rglob('*.py'))}


def regression():
    require(Path.cwd()==ROOT.parent and __debug__ and os.environ['ROS_LOCALHOST_ONLY']=='1','工作区或本机隔离异常')
    out=ROOT/'runs'/THIRD.SOURCE
    ck=read(ctl.checkpoint('R1-'+out.name))
    require(not protected()['services'] and protected()==read(out/'after.json'),'回归前存在服务或现场变化')
    proof=require_pinned(read(EVIDENCE/f'migration-R1-{out.name}.json'))
    require(digest(ck)==proof['checkpoint'] and proof['complete']==561 and proof['count']==564,
            '回归迁移来源不符')
    base=migration_review.files(out/'S',read(out/'dispatch'))
    before=deployed()
    delta=migration_review.changes(base,before,source=out.name)
    cases=reviewers()
    guard=THIRD.verified(check_fix=True)
    require(guard['original']==THIRD.TOKEN,'补测依据变化')
    target=Path(__file__).resolve().parent/('regression-'+datetime.now().astimezone().strftime('%Y%m%dT%H%M%S%z'))
    target.mkdir()
    print(target,flush=True)
    command=['S/venv/bin/python','-B','-m','pytest','-q','--tb=short','-p','no:cacheprovider',
             'S/adapter','S/maps','S/tools/tad_sim',str((CHANGE/'representative').relative_to(Path.cwd()))]
    start=time.monotonic()
    log=target/'regression.txt'
    with log.open('xb') as fp:
        rc=subprocess.run(command,stdout=fp,stderr=subprocess.STDOUT).returncode
        fp.flush()
        os.fsync(fp.fileno())
    elapsed=time.monotonic()-start
    print(log.read_text()[-1200:],flush=True)
    same=before==deployed() and cases==reviewers() and protected()==read(out/'after.json')
    manifest=dict(command=command,elapsed_s=elapsed,returncode=rc,local_only=os.environ['ROS_LOCALHOST_ONLY'],
                  output_sha256=digest_file(log),deployment=digest(before),implementation=implementation(),
                  revision=revision(),unchanged=same,migration=digest(proof),changes=delta,verification_files=cases)
    save(target/'regression.json',manifest)
    print('部署',manifest['deployment'],'一致',same,'返回',rc,'秒',elapsed,flush=True)
    require(same and rc==0,'回归失败或运行环境变动，禁止派车')


if __name__=='__main__':
    with (ROOT/'runs/Q28-R1.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        regression()
