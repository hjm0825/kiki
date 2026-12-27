"""一次性从停派原件生成独立中断与修复依据。无采集、台账写入或伪造完整回放。"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys

from formal import digest,require
from release_store import digest_file
from representative import EVIDENCE, ROOT, read
from representative_guard import events

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'stopped3945'
SOURCE='s-q11-ociw3bey'
TOKEN='48cb581621e84bc8875648d9d2b3d8eb'
OUT=ROOT/'runs'/SOURCE
PATH=OUT/'S/runs/tad-sim/runs'/TOKEN
DUAL='dual-20261227T151115+0800.json'
WRITER='writer-20261227T151142+0800.json'


def generate():
    a=read(OLD/'audit.json')
    require(digest_file(OLD/'audit.json')=='f17c8527e33197f9717fbdba15d958f4587b3a7751eff35bfe1c4ff4168010dc'
            and a['source']==SOURCE and a['ledger']['pending_attempts']==0,'停派账本或凭证变化')
    for name,expected in a['hashes'].items():
        path=ROOT.parent/name
        if name=='S/runs/Q28-R1-budget.jsonl':
            with path.open('rb') as reader:
                actual=hashlib.sha256(reader.read(1198033)).hexdigest()
        else:
            actual=digest_file(path)
        require(actual==expected and path.resolve(strict=True)==path,'原始复核文件变化 '+name)
    terminal=read(OLD/'terminal.json')
    require(terminal['slot']==3945 and terminal['token']==TOKEN and
            terminal['incident_endpoint_identity'] is None and not terminal['online_receipt']
            and a['ledger']['prior_count']==560 and a['ledger']['pending_diagnostics']==list(range(4269,4276))
            and a['ledger']['verified']==dict(original=319,diagnostic=168,retest=74)
            and a['budget']['observed_starts']==382 and not a['budget']['reconciled']
            and a['budget']['interrupted_ns']==45569277928,'第二次中断来源、时序或队列不符')
    for name,sha in terminal['inputs'].items():
        f=(OLD/name if (OLD/name).is_file() else PATH/name)
        require(f.resolve(strict=True)==f and digest_file(f)==sha,'交叉核对材料变化')
    result=a['ledger']['interrupted']
    manifest=read(PATH/'manifest.json')
    require(manifest['status']=='interrupted' and not manifest['events_complete'] and
            manifest['request_id']==result['run_id']==TOKEN and manifest['recording']=='locked'
            and not (PATH/'formal-finished.json').exists() and not (PATH/'.zstd-v1').exists()
            and a['ledger']['interrupted_result']==digest(result) and result['audit']=='missing','原判变化')
    raw={}
    for p in PATH.rglob('*'):
        if p.is_symlink():
            item=dict(link=os.readlink(p))
        elif p.is_dir():
            continue
        else:
            item=dict(bytes=p.stat().st_size,sha256=digest_file(p))
        raw[str(p.relative_to(PATH))]=item
    require(len(raw)==41 and raw==a['raw_files'],'中断原件有变动')
    checks=read(HERE/WRITER)
    probe=read(HERE/DUAL)
    require(len(checks)==2 and all(v['free']>=51*2**30 and len(v['sync_ms'])==200 and
             min(v['sync_ms'])>=0 and max(v['sync_ms'])<50 and v['ok'] is True for v in checks),
            '同盘写入检查失败')
    require(probe['mode']=='dual' and probe['original']==TOKEN and probe['formal'] is False
            and probe['command_match'] and probe['checks']==137 and probe['pidfd_exit']
            and probe['within_15000_ms'] and 0<probe['readback_ms']<=15000 and probe['gap_ms']>=1000
            and all(digest_file(ROOT/f'tools/tad_sim/{k}.py')==v for k,v in probe['implementation_files'].items()),
            '隔离测试、时间或双观察实现变化')
    from representative_lp_identity import Identity,VERSION
    state=Identity(probe['before'])
    for i,g in enumerate(probe['observations']):
        require(g['version']==VERSION and g['ms']==1100+50*i,'隔离试验的采样时钟或版本变化')
        state.replay(g,probe['after'] if i==len(probe['observations'])-1 else None)
    require('188 passed' in (HERE/'identity-20261227T151111+0800.txt').read_text()
            and probe['after']==g['fresh'] and state.requested,'反例或独立回读未完成')
    log=events(OUT)
    monitors={k:digest_file(OUT/k/f'3945-{TOKEN}.json') for k in ('pressure','native-waits')}
    docs={str(f.relative_to(HERE.parent)):digest_file(f) for f in
          [OLD/name for name in ('audit.json','terminal.json','capture.json','vehicles.json','space.json',
             'domain-95-20261227T143302+0800.json','domain-96-20261227T143155+0800.json','boundary-tests.txt')]
          +[HERE/'probe.py',HERE/'test_identity.py',HERE/'identity-20261227T151111+0800.txt',HERE/DUAL,HERE/WRITER]}
    proof=dict(kind='lp_interrupted',source=SOURCE,slot=3945,original=TOKEN,dispatch=digest(read(OUT/'dispatch')),
        progress=digest(log),raw=digest(raw),manifest_sha256=digest_file(PATH/'manifest.json'),
        result_sha256=digest(result),write_queue=manifest['write_queue'],frame_count=manifest['frame_count'],
        prefix=a['committed_prefix'],gaps=result['gaps'],monitors=monitors,documents=docs,
        active_ns=log[-2]['ns']-log[-4]['ns'],head=a['budget']['dispatch_head'],events_complete=False)
    review=dict(original=TOKEN,original_digest=digest(proof),probes=checks,dual=docs['restart3945/'+DUAL],
                fix=probe['implementation_files'],retry_slot=4276)
    return {'interruption-3945.json':proof,'repair-3945.json':review}


def main():
    require(Path.cwd()==ROOT.parent and sys.argv[1:] in ([],['--write']),'仅在工程根目录生成或比对')
    with (ROOT/'runs/Q28-R1.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        papers=generate()
        for name,data in papers.items():
            path=EVIDENCE/name
            if path.exists():
                require(path.resolve()==path and read(path)==data,'证据冲突')
            elif '--write' in sys.argv:
                with path.open('x') as fp:
                    json.dump(data,fp,ensure_ascii=False,indent=2)
                    fp.write('\n')
                    fp.flush()
                    os.fsync(fp.fileno())
            print(name,digest(data),path.exists())
        if '--write' in sys.argv:
            fd=os.open(EVIDENCE,os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


if __name__=='__main__':
    main()
