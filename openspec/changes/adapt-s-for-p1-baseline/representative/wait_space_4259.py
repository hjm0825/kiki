"""4259 已安全退出、尚未补封时的占用快照。只清点原件，不追加预算记录。"""
import argparse
from collections import Counter
from datetime import datetime
import fcntl
import json
import os
import stat

from review_index import check, digest, EVIDENCE, HERE, read, source_directory
from wait_stop_4259 import SOURCE, HEAD, SLOT, TOKEN, PREVIOUS, MANIFEST, FILES, bindings, DB
from wait_terminal_review import ZONE

LIMIT = 200*2**30


def split(raw, directory_bytes, old):
    check(set(raw)==set(old)=={'copies','monitoring','reports','original','diagnostic','retest'}
          and all(type(n) is int and n>=0 for n in [*old.values(),*raw.values()])
          and type(directory_bytes) is int and 0<directory_bytes<=raw['copies'], '分类计量有误')
    categories = dict(raw)
    categories['copies'] -= directory_bytes
    categories['diagnostic'] += directory_bytes
    check(sum(raw.values())==sum(categories.values()), '原件重复计量')
    return categories, {k:max(old[k],v) for k,v in categories.items()}


def reachable_size(root):
    """只累计目录和链接本身，不跟随符号链接。拒绝本车目录外的硬链接别名。"""
    links = {}
    counts = Counter()
    pending = [root]
    total = 0
    while pending:
        p = pending.pop()
        meta = p.lstat()
        key = meta.st_dev, meta.st_ino
        if stat.S_ISDIR(meta.st_mode):
            pending.extend(p.iterdir())
        else:
            counts[key] += 1
            links[key] = meta.st_nlink
            if counts[key]>1:
                continue
        total += meta.st_blocks*512
    check(counts==links, '原件与其他类别共用硬链接')
    return total


def observed(root, out, path):
    from representative_budget import (CLASSES, STATE, STORE, count_records, history, index, inventory,
                                       measure, new_copies, review_copies)
    journal=root/'runs/Q28-R1-budget.jsonl'
    chain=history(journal, True)
    top=chain[-1]['data']
    check(chain[-1]['hash']==HEAD and top['source']==SOURCE and top['slot']==SLOT
          and top['point']=='派发前' and top['completed']==359 and top['limit']==LIMIT
          and chain[-2]['hash']==read(out/'dispatch')['budget'] and chain[-2]['data']['point']=='副本前'
          and chain[-3]['data']['point']=='收尾' and chain[-3]['data']['source']==PREVIOUS,
          '副本与派发时预算不符')
    copies=new_copies(root)
    check(copies[-1]==out and not os.path.lexists(path/STORE) and path.resolve()==path, '非末次未补封现场')
    previous=source_directory(PREVIOUS)
    selected={n for g in read(HERE/'selection.json')['groups'] for n in g['slots']}
    old_records,_=count_records(previous,copies[:-1],selected)
    checkpoint=read(EVIDENCE/f'checkpoint-R1-{PREVIOUS}.json')
    names={p.name for p in copies[:-1]}
    prior={r['slot']:r for r in checkpoint['records'] if r['source'] in names}
    check(len(prior)==len(old_records)==359 and set(prior)=={r[2] for r in old_records}, '旧样本范围变化')
    for origin, token, slot, kind, _ in old_records:
        p=prior[slot]
        arch=index(origin/STATE/'runs'/token/STORE)
        check((p['source'],p['token'],p['kind'])==(origin.name,token,kind)
              and p['archive_digest']==digest(arch) and p['manifest_sha256']==arch['manifest'],
              f'{slot} 旧原件身份不符')
    base=(EVIDENCE/'checkpoint-103.json').stat().st_mtime_ns

    def changed(p):
        if p.name.startswith(('snapshot-R1-','checkpoint-R1-','migration-R1-')):
            return True
        if p.name.startswith(('position-','log-receipt-','safety-','repair-')):
            k=p.stem.rsplit('-',1)[-1]
            if k.isdecimal() and int(k) in set(prior)|{SLOT}:
                return True
        return p.lstat().st_mtime_ns>base

    viewers=review_copies(root,copies)
    reports=[journal,HERE,*filter(changed,EVIDENCE.iterdir())]
    # 本车无索引，整目录先在 copies 统计。先重新分类，再逐类别取历史高水位。
    raw,samples=inventory([*copies,*viewers],reports,old_records)
    check(set(CLASSES)==set(raw) and len(samples)==359, '本次未补封原件不能计作有索引的归档样本')
    D=reachable_size(path)
    check(D==measure(path,set()), '本车实际分配字节与独立清点不符')
    measured,capped=split(raw,D,top['allocated'])
    seen=set()
    size=sum(measure(p,seen) for p in (*copies,*viewers,*reports))
    check(size==sum(measured.values()), '目录并集与分类实占之和不符')
    check(history(journal,True)[-1]['hash']==HEAD and new_copies(root)==copies
          and review_copies(root,copies)==viewers, '清点期间预算或副本变化')
    return dict(head=HEAD,source=SOURCE,token=TOKEN,slot=SLOT,manifest=MANIFEST,
                prior_indexed=len(samples),copies=len(copies),viewers=len(viewers),limit=LIMIT,
                actual_union=size,raw_in_copies=raw,uncompressed_attempt_bytes=D,by_kind=measured,
                prior_high_water=top['allocated'],conservative_by_kind=capped,conservative_bytes=sum(capped.values()),
                remaining_bytes=LIMIT-sum(capped.values()),signed_off=False,allow_continue=False,
                scope='停派时点非正式清点。仅含此前 359 份已索引样本与未压缩的 4259 原件。未写预算链，不替代第 360 次容量核验。')


def sample():
    from representative import ROOT
    out=source_directory(SOURCE)
    path=out/'S/runs/tad-sim/runs'/TOKEN
    with (ROOT/'runs/Q28-R1.lock').open('rb') as gate,(path/'.writer').open('rb') as writer:
        for lock in (gate,writer):
            fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        check(read(out/'before.json')==read(out/'after.json') and not read(out/'after.json')['services']
              and not (out/'summary.json').exists() and digest(bindings(out,path,out/DB))==FILES, '停派状态变化')
        data=observed(ROOT,out,path)
        check(digest(bindings(out,path,out/DB))==FILES, '原件变化')
        data['as_of']=datetime.now(ZONE).isoformat(timespec='seconds')
        return data


def verify(data):
    """核当时快照的来源与算式。新报告和日志会改变磁盘用量，不伪称重新量到历史值。"""
    from representative_budget import history
    head,=[item for item in history(source_directory(SOURCE).parent/'Q28-R1-budget.jsonl',True) if item['hash']==HEAD]
    check(data['head']==HEAD and data['source']==SOURCE and data['manifest']==MANIFEST and data['token']==TOKEN
          and data['slot']==SLOT and not data['allow_continue'] and not data['signed_off']
          and data['prior_indexed']==359 and data['prior_high_water']==head['data']['allocated'],
          '容量快照的派发依据不符')
    a,b=split(data['raw_in_copies'],data['uncompressed_attempt_bytes'],data['prior_high_water'])
    check(data['by_kind']==a and data['conservative_by_kind']==b and sum(a.values())==data['actual_union']
          and sum(b.values())==data['conservative_bytes'] and data['limit']==LIMIT
          and LIMIT-sum(b.values())==data['remaining_bytes'], '容量快照算式错误')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    if args.check:
        obj=read(HERE/'stopped4259/space.json')
        verify(obj)
        print(obj['as_of'],obj['conservative_bytes'],obj['remaining_bytes'],digest(obj))
    else:
        obj=sample()
        verify(obj)
        print(json.dumps(obj,ensure_ascii=False,indent=2))
