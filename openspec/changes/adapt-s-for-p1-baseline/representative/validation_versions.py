"""关段后复算 4265 后一至三张单车票的部署文件。只读，不替代迁移、逐车或时序审核。"""
import argparse
import json

import migration_review as migration
import review_index as r
import wait_retry_4265 as stop


def inspect(target):
    chain = []
    while target != stop.SOURCE:
        r.check(len(chain)<len(stop.VALIDATION), '4265 后最多核对三张单车票，来源链过长或成环')
        d = r.source_directory(target)
        ck = r.read(r.EVIDENCE/f'checkpoint-R1-{target}.json')
        t = r.read(d/'prepare')
        r.check(ck['source']==target==t['out'] and ck['previous']==t['source']
                and ck['representative']['ticket']==r.digest(t) and t==r.read(d/'dispatch')
                and ck['implementation']==t['implementation'] and ck['last_event']=='暂停'
                and ck['before_after_equal'] and not ck['services'] and not ck['pending_attempts'],
                f'{target} 关闭点、来源、派车或部署票据错配')
        chain.append((d,t,ck))
        target = ck['previous']
    r.check(chain, '须指定 4265 后已关闭的单车副本')
    chain.reverse()
    prior = r.source_directory(stop.SOURCE)
    before = migration.files(prior/'S',r.read(prior/'prepare'))
    expected = migration.files(r.RUNS.parent,chain[0][1])
    delta = migration.changes(before,expected,source=stop.SOURCE)
    r.check(delta['adapter/tad_ros_runtime.py']==stop.RUNTIME, '待部署适配器或 4265 原件不符')
    rows = []
    for i,(d,t,ck) in enumerate(chain):
        stop.validation_limit(t,i)
        slot,kind,rep = stop.VALIDATION[i]
        parent = r.EVIDENCE/f'checkpoint-R1-{prior.name}.json'
        added = [v for v in ck['records'] if v['source']==d.name]
        r.check(t['checkpoint']==r.sha(parent.read_bytes()) and len(ck['records'])==stop.PRIOR_RECORDS+i+1
                and [(v['slot'],v['kind']) for v in added]==[(slot,kind)]
                and [(v['slot'],v['rep'],v['cid'],v['token']) for v in ck['last_dispatch']]
                ==[(slot,rep,stop.CID,added[0]['token'])], f'{d.name} 前序、归档数量或单车身份不符')
        proof = d/migration.STATE/'representative-migration.json'
        if i==0:
            stop.check_environment(d,t,r.read(parent),r.read(proof))
        else:
            r.check(not proof.exists() and not proof.is_symlink(), f'{d.name} 不得重复迁移')
        actual = migration.files(d/'S',t)
        changed = sorted(k for k in expected.keys()|actual.keys() if expected.get(k)!=actual.get(k))
        r.check(not changed, f'{d.name} 实装文件变化 {changed}')
        rows.append(dict(source=d.name,slot=slot,token=added[0]['token'],files=r.digest(actual)))
        prior = d
    return dict(migration=stop.MIGRATION,adapter=stop.RUNTIME[1],files=len(expected),
                expected=r.digest(expected),copies=rows,signed_off=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target',help='最后一张已关闭的单车票副本名')
    print(json.dumps(inspect(parser.parse_args().target),ensure_ascii=False,indent=2))
