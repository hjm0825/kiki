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
OLD=HERE.parent/'stopped4276'
SOURCE='s-q11-v66j_8rv'
TOKEN='1203a2c8e4204101a8d750908cf80d2e'
OUT=ROOT/'runs'/SOURCE
PATH=OUT/'S/runs/tad-sim/runs'/TOKEN
DUAL='dual-93-20261227T163908+0800.json'
EXTRA='dual-92-20261227T164000+0800.json'
WRITER='writer-20261227T164021+0800.json'
IDENTITY='identity-20261227T163856+0800.txt'


def generate():
    a=read(OLD/'audit.json')
    require(digest_file(OLD/'audit.json')=='8779e1a8234a244662103dc6ec2149da6ce84641805e67792127f0332521f463'
            and a['source']==SOURCE and a['ledger']['pending_attempts']==0,'停派账本或凭证变化')
    for name,expected in a['hashes'].items():
        path=ROOT.parent/name
        if name=='S/runs/Q28-R1-budget.jsonl':
            with path.open('rb') as reader:
                actual=hashlib.sha256(reader.read(1205290)).hexdigest()
        else:
            actual=digest_file(path)
        require(actual==expected and path.resolve(strict=True)==path,'原始复核文件变化 '+name)
    index=read(OLD/'evidence-index.json')
    require(digest_file(OLD/'evidence-index.json')=='eb053e972a3dc6faebd7622d5f6fdd5b68d8133c3c3b91511ddb2138c0699f77'
            and index['kind']=='retest' and index['slot']==4276 and index['retest_of']==3945
            and index['prior_interruptions']==[3943,3945] and not index['next_retest_issued']
            and len(index['artifacts'])==24 and len(index['prior_and_input_files'])==14,'停派材料索引异常')
    for name,item in {**index['prior_and_input_files'],**index['artifacts']}.items():
        p=ROOT.parent/name
        require(p.resolve(strict=True)==p and p.stat().st_size==item['bytes']
                and digest_file(p)==item['sha256'],'交叉核对材料变化 '+name)
    terminal=read(OLD/'rejection.json')
    episode=read(PATH/'lp-rejection.json')
    raw_pair=episode['observations']['raw']
    require(terminal['slot']==4276 and terminal['token']==TOKEN and terminal['identity']['no_fresh_output']
            and not episode['accepted'] and not episode['requested'] and episode['ms']==38150
            and episode['version']=='lp-dual-v2' and 'baseline' not in episode['process']['sent']
            and a['ledger']['prior_count']==561 and not a['ledger']['new']
            and a['ledger']['pending_diagnostics']==list(range(4269,4276))
            and a['ledger']['verified']==dict(original=319,diagnostic=168,retest=74)
            and a['ledger']['repairs']==dict(links=66,unresolved_stops=[4276])
            and a['ledger']['binding']['kind']=='retest' and a['ledger']['binding']['rep']==2
            and a['budget']['observed_starts']==383 and not a['budget']['reconciled']
            and a['budget']['interrupted_ns']==46197772166 and a['budget']['prefix_directory_allocated_bytes']==52936704,
            '第三次中断来源、时序或队列不符')
    from representative_lp_restart import INPUT,OUTPUT
    from representative_lp_identity import UNKNOWN
    unknown={r[2] for r in raw_pair['fresh'][INPUT] if tuple(r[:2])==UNKNOWN}
    require(len(unknown)==2 and {r[1] for r in raw_pair['primary'][INPUT] if r[2] in unknown}
            =={'c1_control','local_decision_node'} and not any(raw_pair['fresh'][k] for k in OUTPUT)
            and not episode.get('rejected_outputs'),'共享输入等待原件变化')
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
    require(len(checks)==2 and all(v['free']>=51*2**30 and len(v['sync_ms'])==200 and
             min(v['sync_ms'])>=0 and max(v['sync_ms'])<50 and v['ok'] is True for v in checks),
            '同盘写入检查失败')
    from representative_lp_identity import Identity,SHARED_VERSION
    from recovery_sources import dual_observations
    for file,domain in [(DUAL,93),(EXTRA,92)]:
        probe=read(HERE/file)
        require(probe['domain']==domain and probe['mode']=='dual' and probe['original']==TOKEN and probe['formal'] is False
                and probe['command_match'] and probe['checks']==137 and probe['pidfd_exit']
                and probe['old_return']==-15 and probe['new_return']==0
                and probe['within_15000_ms'] and 0<probe['readback_ms']<=15000 and probe['gap_ms']>=1000
                and all(digest_file(ROOT/f'tools/tad_sim/{k}.py')==v for k,v in probe['implementation_files'].items()),
                '隔离测试、时间或双观察实现变化')
        state=Identity(probe['before'],probe['baseline'])
        graphs=[(g['ms'],g) for g in probe['observations']]
        for i,(t,g) in enumerate(graphs):
            require(g['version']==SHARED_VERSION and t==1100+50*i,'隔离试验的采样时钟或版本变化')
            state.replay(g,probe['after'] if i==len(graphs)-1 else None)
        require(dual_observations([dict(ms=t,process=dict(graph=g),lp_outputs=[]) for t,g in graphs],
                probe['events'],dict(count=len(graphs),digest=digest(graphs)),formal_run=True)==probe['review']
                and probe['review']['elapsed_ms']==probe['relative_step_ms']<=15000 and len(state.peers)==3 and
                probe['after']==g['fresh'] and state.requested,'独立双路回读未完成')
    for key in ('named_foreign','lost_subscriber'):
        try:state.observe(probe[key]['raw'])
        except ValueError as exc:require(str(exc)==probe[key]['reason'],'拒绝依据改变')
        else:raise ValueError('没有拒绝真实异名或丢失订阅者')
    require('356 passed' in (HERE/IDENTITY).read_text(),'身份和时序反例未通过')
    log=events(OUT)
    monitors={k:digest_file(OUT/k/f'4276-{TOKEN}.json') for k in ('pressure','native-waits')}
    docs={str(f.relative_to(HERE.parent)):digest_file(f) for f in
          [ROOT.parent/name for name in index['artifacts']]+[OLD/'evidence-index.json']+
          [HERE/name for name in ('probe.py','participants.py','test_shared.py','test_frame_guard.py',
                                 IDENTITY,DUAL,EXTRA,WRITER)]}
    require(len(docs)==33 and (log[-2]['ns']-log[-4]['ns'])==46197772166,'计量或材料数量不符')
    proof=dict(kind='lp_interrupted',source=SOURCE,slot=4276,original=TOKEN,slot_kind='retest',rep=2,retest_of=3945,dispatch=digest(read(OUT/'dispatch')),
        progress=digest(log),raw=digest(raw),manifest_sha256=digest_file(PATH/'manifest.json'),
        result_sha256=digest(result),write_queue=manifest['write_queue'],frame_count=manifest['frame_count'],
        prefix=a['committed_prefix'],gaps=result['gaps'],monitors=monitors,documents=docs,
        active_ns=log[-2]['ns']-log[-4]['ns'],head=a['budget']['dispatch_head'],events_complete=False)
    review=dict(original=TOKEN,original_digest=digest(proof),probes=checks,dual=docs['restart4276/'+DUAL],
                participants=docs['restart4276/'+EXTRA],runtime_sha256=digest_file(ROOT/'adapter/tad_ros_runtime.py'),
                fix=probe['implementation_files'],predecessor=3945,retry_slot=4277)
    return {'interruption-4276.json':proof,'repair-4276.json':review}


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
