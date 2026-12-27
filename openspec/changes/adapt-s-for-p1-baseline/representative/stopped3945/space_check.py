"""3945 停派时点独立容量清点。只读，使用正式计量函数，不写预算、不开票。"""
from datetime import datetime
import json
import shutil
import representative_interruption as inc

from audit_incident import (BUDGET, CHECKPOINT, EVIDENCE, HEAD, HERE, P, REP, ROOT, SOURCE,
                            TOKEN, digest_file, events, history, measure, new_copies, read, require)
from representative_budget import inventory, review_copies


def inspect():
    audit = read(HERE/'audit.json')
    last = history(BUDGET,True)[-1]
    require(last['hash']==HEAD==audit['budget']['dispatch_head'] and last['data']['slot']==3945
            and not audit['allow_continue'],'派发头或停派记录已改变')
    copies = new_copies(ROOT/'S')
    viewers = review_copies(ROOT/'S',copies)
    sources = {d.name:d for d in copies}
    prior = [(sources[r['source']],r['token'],r['slot'],r['kind']) for r in read(CHECKPOINT)['records']
             if r['source'] in sources]
    extra = [(SOURCE,r['proof']['token'],r['proof']['slot'],'original') for r in audit['ledger']['new']]
    prior.append((sources[inc.SOURCE],inc.TOKEN,inc.SLOT,'original'))
    records = [(d,token,n,kind,read(d/'S/runs/tad-sim/runs'/token/'manifest.json')['formal']['condition_id'][:3])
               for d,token,n,kind in prior+extra]
    starts = [(d,e['token'],e['slot']) for d in copies for e in events(d) if e['event']=='开始']
    require(len(records)==last['data']['completed']==381 and len(starts)==382
            and len(set(starts))==382 and starts[-1]==(SOURCE,TOKEN,3945)
            and set(starts[:-1])=={v[:3] for v in records},'已索引样本与派发历史不同')
    measured = {r[2] for r in records}|{3945}
    base = (EVIDENCE/'checkpoint-103.json').stat().st_mtime_ns
    def included(path):
        if path.name.startswith(('snapshot-R1-','checkpoint-R1-','migration-R1-')):
            return True
        if path.name.startswith(('position-','log-receipt-','safety-','repair-')):
            suffix = path.stem.rsplit('-',1)[-1]
            if suffix.isdecimal() and int(suffix) in measured:
                return True
        return path.lstat().st_mtime_ns>base
    reports = [BUDGET,REP,*filter(included,EVIDENCE.iterdir())]
    raw,samples = inventory([*copies,*viewers],reports,records)
    # 未索引的中断目录已在副本总量中。显式单列，禁止重复扣量或腾出旧额度。
    size = measure(P,set())
    require(len(samples)==381 and [e['slot'] for e in samples if e.get('interrupted')]==[3943]
            and size==audit['budget']['prefix_directory_allocated_bytes']
            and all(p.is_symlink() or not p.is_file() or p.stat().st_nlink==1 for p in P.rglob('*')),
            '中断实录字节、硬链接或样本变化')
    actual = dict(raw,copies=raw['copies']-size,original=raw['original']+size)
    old = last['data']['allocated']
    high = {k:max(v,old.get(k,0)) for k,v in actual.items()}
    require(sum(actual.values())==sum(raw.values()) and history(BUDGET,True)[-1]==last,
            '独立容量复核期间预算变化')
    return dict(diagnostic_only=True,signed_off=False,allow_continue=False,source=SOURCE.name,slot=3945,
                token=TOKEN,head=HEAD,as_of=datetime.now().astimezone().isoformat(timespec='seconds'),
                indexed_since_103=len(records)-1,observed_starts=len(starts),interrupted_original_bytes={'3943':57376768,'3945':size},copies=len(copies),viewers=len(viewers),
                audit_sha256=digest_file(HERE/'audit.json'),actual=actual,actual_bytes=sum(actual.values()),
                prior_high_water=old,conservative=high,conservative_bytes=sum(high.values()),
                limit=last['data']['limit'],remaining_bytes=last['data']['limit']-sum(high.values()),
                free_bytes=shutil.disk_usage(ROOT).free)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
