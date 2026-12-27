"""正式批次只在全新目录启动。中断后先退出核对，再从原台账追加恢复。"""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
from isolated import ROOT, protected, stage
import formal
import formal_gate


def check_copy_space(target,*sources):
    """复制期间也保留 50 GiB 余量及下一车 1 GiB。共享链接不计入副本。"""
    from retention import _usage
    size=sum(_usage(p) if p.is_dir() else p.stat().st_size for p in sources)
    formal.require(shutil.disk_usage(target).free>=51*formal.GIB+size,'隔离副本或续跑空间不足')


def restore(source,state,before):
    """只复制未决尝试和元数据，已封存的录制在来源目录保留原件。"""
    import re
    from campaign import Ledger
    from formal import require
    source=source.resolve(strict=True)
    require(source.parent==ROOT/'runs' and re.fullmatch(r's-q11-[a-z0-9_]{8}',source.name)
            and json.loads((source/'before.json').read_bytes())==before
            and json.loads((source/'after.json').read_bytes())==before,'续跑目录未退出或原库已变化')
    src=source/'S/runs/tad-sim'
    check_copy_space(state,src/'batches.sqlite',src/'ego-config.sqlite')
    for key in ('batches.sqlite','ego-config.sqlite'):
        require(not any((src/(key+s)).exists() for s in ('-wal','-journal')),'未关闭台账')
        shutil.copyfile(src/key,state/key)
    ledger=Ledger(state)
    with ledger.transaction() as db:
        meta=db.execute("SELECT * FROM batches").fetchall()
        require(len(meta)==1 and meta[0]['stage']=='formal' and meta[0]['id']==formal.BATCH,'原正式批次')
        formal.check_plan(state,ledger._read(db,meta[0]['config']))
        import gzip
        from formal_precheck import ledger_positions
        slots=json.loads(gzip.decompress((state/'formal-source.gz').read_bytes()))['slots']
        ledger_positions(db,slots,formal.BATCH)
        require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','损坏的台账')
        # 未产生档案的初始化中断保留尝试、原绑定及来源，重试使用新编号。
        from ego_config import encode
        for job in db.execute('''SELECT a.id,s.cid,f.data FROM attempts a JOIN slots s ON s.slot=a.slot
                JOIN formal_scenes f ON f.cid=s.cid AND f.batch=s.batch WHERE a.result IS NULL''').fetchall():
            require(re.fullmatch('[a-f0-9]{32}',job['id']),'中断运行号')
            if not (src/'runs'/job['id']).exists():
                failed=dict(algorithm='执行中断',platform='执行中断',run_id=job['id'],executed=False,
                            reason='退出后确认初始化中断，未产生录制',source=source.name,
                            prior_binding=json.loads(job['data']))
                db.execute('UPDATE attempts SET result=? WHERE id=?',(encode(failed),job['id']))
        # 未实际发车的场景重做预检。已产生录制的绑定不得覆盖。
        db.execute("""DELETE FROM formal_scenes WHERE NOT EXISTS(
            SELECT 1 FROM slots s JOIN attempts a ON a.slot=s.slot WHERE s.cid=formal_scenes.cid
            AND (a.result IS NULL OR json_extract(a.result,'$.executed') IS NOT 0))""")
        pending=[row[0] for row in db.execute("SELECT id FROM attempts WHERE result IS NULL")]
    copies=[src/key for key in ('maps','sites','map-workspace','scene-snapshots') if (src/key).is_dir()]
    for token in pending:
        require(re.fullmatch('[a-f0-9]{32}',token),'未决编号')
        if (src/'runs'/token).is_dir():
            copies.append(src/'runs'/token)
    check_copy_space(state,*copies)
    for path in copies:
        check_copy_space(state,path)
        shutil.copytree(path,state/path.relative_to(src),symlinks=True)
    lineage=src/'prior-archives.json'
    parents=json.loads(lineage.read_bytes()) if lineage.is_file() else []
    (state/'prior-archives.json').write_text(json.dumps([str(src),*parents]))


def check_writer(state,frames=40):
    """同一文件系统测量同步写延迟。慢时等待恢复，不弱化逐帧持久化或控制时限。"""
    import time
    free=shutil.disk_usage(state).free
    formal.require(free>=51*formal.GIB,'单次录制空间不足')
    values=[]
    payload=os.urandom(128*1024)
    with tempfile.TemporaryFile(dir=state) as probe:
        for i in range(frames):
            start=time.monotonic()
            probe.write(payload)
            probe.flush()
            os.fsync(probe.fileno())
            values.append(round((time.monotonic()-start)*1000,3))
            time.sleep(.05)
    return dict(free=free,sync_ms=values,ok=max(values)<50)


def review_interruption(state,source,evidence):
    """仅接受与停派的原始编号和锁定实录对应的复核材料。"""
    from campaign import Ledger
    from formal import require,digest
    import time
    data=json.loads(evidence.read_bytes())
    # 多段异步拒控仅接受在已退出的来源目录上独立解码的完整凭证。
    if data.get('kind')=='lease_review':
        from formal_lease import link
        return link(Ledger(state),source.resolve(strict=True),data,check_writer)
    from formal_transition import INCIDENT
    transition=data.get('kind')=='q18_cache' and digest(data)==INCIDENT
    require(data['source']==source.resolve().name and data['control_rejections']
            and (transition or data['wall_only']>0),'来源或拒控证据')
    ledger=Ledger(state)
    with ledger.transaction() as db:
        item=db.execute('SELECT * FROM slots WHERE slot=? AND batch=?',(data['slot'],formal.BATCH)).fetchone()
    result=json.loads(item['result'])
    require(result['audit']=='verified' and result['locked'] and result['run_id']==data['original']
            and digest(result)==data['result_sha256'] and result['halt'],'停派原始结果')
    from formal_incident import evidence as reproduce
    actual=reproduce(source.resolve()/'S/runs/tad-sim',data['slot'])
    require(actual==data,'原始归档与拒控复算不符')
    require(transition or 'write_queue' not in actual,'异步录制事故须单独核查，不能沿用同步阻塞依据')
    if transition:
        from formal_transition import migrate
        proof=migrate(ledger,source,actual)
    checks=[]
    for _ in range(5):
        checks.append(check_writer(state,200))
        if checks[-1]['ok']:
            break
        time.sleep(5)
    require(checks[-1]['ok'],'同步写入延迟持续过高，保持停派')
    basis=dict(original_digest=digest(data),original=result['run_id'],probes=checks,
               remedy='复查拒控和原档。用户批准有界异步录制，SDK 与诊断分别排队逐块同步提交，排空回读后计数，保留控制时限')
    if transition:
        basis.update(transition=proof,remedy='七项首测与试跑重验并逐字节核对原件。续租确认有两帧拒控，保留原判和双时钟，冷却后单独复测。')
    retry=ledger.repair_formal(data['slot'],data['original'],json.dumps(basis,ensure_ascii=False))
    require(not transition or retry==4046,'补测位置')
    (state/'repair.json').write_text(json.dumps(dict(basis,retry_slot=retry),ensure_ascii=False,indent=2))


def create(resume=None,repair=None):
    before=protected()
    formal.require(not before['services'],'已有仿真服务')
    check_copy_space(ROOT/'runs',*(ROOT/name for name in (
        'tools','adapter','maps','vehicle','vendor/tad-python-sdk-1.0.0',
        'runs/tad-sim/modules/P1_Planning','runs/tad-sim/modules/C1_Control','release.json')))
    folder=Path(tempfile.mkdtemp(dir=ROOT/'runs',prefix='s-q11-'))
    print(folder,flush=True)
    (folder/'before.json').write_text(json.dumps(before,ensure_ascii=False))
    work=stage(folder)
    state=work/'runs/tad-sim'
    formal.stage_files(state,ROOT.parent)
    formal_gate.configure(state,ROOT.parent)
    if resume:
        restore(resume,state,before)
    check_copy_space(state)
    if resume:
        from formal_incident import check_history
        check_history(state,ROOT.parent/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal')
    if repair:
        formal.require(resume,'修复后须从已核验的同一批次恢复')
        review_interruption(state,resume,repair)
    marker='"$python" tools/tad_sim/control.py'
    launcher=(ROOT/'start.sh').read_text()
    formal.require(launcher.count(marker)==1,'启动脚本')
    server='PYTHONPATH="$root/tools/tad_sim:$PYTHONPATH" "$python" tools/tad_sim/probes/formal_server.py'
    (work/'start.sh').write_text(launcher.replace(marker,server))
    (work/'start.sh').chmod(0o755)
    os.chdir(folder)
    os.environ.pop('PYTHONPATH',None)
    os.environ.update(HOME=str(folder/'home'),XDG_RUNTIME_DIR=str(folder/'runtime'),
                      TMPDIR=str(folder/'tmp'),ROS_LOG_DIR=str(folder/'ros'),ROS_DOMAIN_ID='71',
                      ROS_LOCALHOST_ONLY='1',PYTHONDONTWRITEBYTECODE='1')
    with (folder/'desktop.log').open('xb') as f:
        os.dup2(f.fileno(),1)
        os.dup2(f.fileno(),2)
    argv=['./S/start.sh','--debug-port','8791']
    if repair:
        os.execvp('ionice',['ionice','-c','2','-n','1',*argv])
    os.execv(argv[0],argv)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',type=Path)
    parser.add_argument('--resume',type=Path)
    parser.add_argument('--repair',type=Path)
    args=parser.parse_args()
    if args.check:
        from pilot_stage import check
        check(args.check)
    else:
        create(args.resume,args.repair)
