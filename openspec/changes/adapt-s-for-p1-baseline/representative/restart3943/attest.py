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
OLD=HERE.parent/'stopped3943'
SOURCE='s-q11-_0him4ke'
TOKEN='b1ce8fcbe04d4344a180e614390b39f0'
OUT=ROOT/'runs'/SOURCE
PATH=OUT/'S/runs/tad-sim/runs'/TOKEN
DUAL='dual-20261227T131233+0800.json'
WRITER='writer-20261227T131458+0800.json'


def generate():
    a=read(OLD/'audit.json')
    require(digest_file(OLD/'audit.json')=='e03cf20f1a09ffd1ce2c43fa23db9488daf0148473d3b8980a4a869af318607e'
            and a['source']==SOURCE and a['ledger']['pending_attempts']==0,'停派账本或凭证变化')
    for name,expected in a['hashes'].items():
        path=ROOT.parent/name
        if name=='S/runs/Q28-R1-budget.jsonl':
            with path.open('rb') as reader:
                actual=hashlib.sha256(reader.read(1180461)).hexdigest()
        else:
            actual=digest_file(path)
        require(actual==expected and path.resolve(strict=True)==path,'原始复核文件变化 '+name)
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
    log=events(OUT)
    monitors={k:digest_file(OUT/k/f'3943-{TOKEN}.json') for k in ('pressure','native-waits')}
    docs={str(f.relative_to(HERE.parent)):digest_file(f) for f in
          [OLD/name for name in ('audit.json','lp-prefix.json','capture.json','recovery.json','space.json')]
          +[HERE/'probe.py',HERE/DUAL,HERE/WRITER]}
    proof=dict(kind='lp_interrupted',source=SOURCE,slot=3943,original=TOKEN,dispatch=digest(read(OUT/'dispatch')),
        progress=digest(log),raw=digest(raw),manifest_sha256=digest_file(PATH/'manifest.json'),
        result_sha256=digest(result),write_queue=manifest['write_queue'],frame_count=manifest['frame_count'],
        prefix=a['committed_prefix'],gaps=result['gaps'],monitors=monitors,documents=docs,
        active_ns=log[-2]['ns']-log[-4]['ns'],head=a['budget']['dispatch_head'],events_complete=False)
    review=dict(original=TOKEN,original_digest=digest(proof),probes=checks,dual=docs['restart3943/'+DUAL],
                fix=probe['implementation_files'],retry_slot=4268)
    return {'interruption-3943.json':proof,'repair-3943.json':review}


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
