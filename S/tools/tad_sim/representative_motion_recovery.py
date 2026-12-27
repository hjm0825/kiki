"""只接纳 652 号原始停派的独立旁证。未经复核的其它异常一律停止。"""
import json
from formal import BATCH, digest, require
from release_store import digest_file
from representative import EVIDENCE, ROOT, read

SOURCE = 's-q11-odu3az9p'
PREVIOUS = 's-q11-25oooyww'
TOKEN = '0abf5df26c4e49cb830e89375ebd07e4'
RESULT = '560ff003b05a06661cbd80738036af10536fde269646f09ba009102c07712f77'
INPUTS = '25673e744287b8e7a1133ed6f5fc04fb667f7fd76edf36b2bf95492e5533b288'
RAW = '57d6a9f17257918a7fac5362b7e96d1719a03af592a0fd5da1feb165dc1f8892'
HEAD = 'c71ecd14e31bfa94d1d391a650fccbc11b0876a594d89ec17e3728bccaaebc4a'
SWEEP = 'tools/tad_sim/representative_s03_sweep.py'
FIXED = 'faa78ff41818e1e2bc8e9f697cbdc2c9887706aa8f6458edf3d41636c14462c7'
TRACE = 'a681704a7d70024b866afe0ae10437140935d5d735aad9e599d8526a0e4e9262'
SEAL = '05920042b9d32457fbe581c91ba7120a2f515a0d1236e70c45a11965ed407377'
POSITION = 'ddd66c5d8fdc99f2e43d3e1da170f349aae038f0bec4b60cc1a7cb2e221d0e86'
REPAIR = 'ceeb1ab14623fb05236a59d6fc4a02e2e35efe5cf6903167abbb40037bccf650'
SAFETY = 'a595311580aefe6e7e8953bfb04680d982f82e5c22dbb771ced6bf822fd754d8'
POINTS = dict(before=110650, first=110700, following=110750, largest=131300)


def inputs(out):
    paths=['progress.jsonl','prepare','dispatch','before.json','after.json','watch.json',
           'deployment.json','pause-request.json','S/runs/tad-sim/batches.sqlite',
           f'pressure/652-{TOKEN}.json',f'native-waits/652-{TOKEN}.json',
           'audit.log','post.log','native.log','pressure.log']
    require(out==ROOT/'runs'/SOURCE and all((out/p).resolve(strict=True)==out/p for p in paths)
            and digest({p:digest_file(out/p) for p in paths})==INPUTS,'652 原始异常或台账变化')
    ticket=read(out/'prepare')
    require(read(out/'before.json')==read(out/'after.json')==read(out.parent/PREVIOUS/'after.json')
            and not read(out/'after.json')['services'] and (out/'pause').is_file()
            and ticket['next']==652 and ticket['source']==PREVIOUS and ticket['out']==SOURCE
            and ticket==read(out/'dispatch') and read(out/'watch.json')['ticket']==digest(ticket),
            '652 关闭状态或派车凭证异常')
    return ticket


def stopped(db):
    item,=db.execute("""SELECT s.result,a.id,a.result attempt FROM slots s JOIN attempts a ON a.slot=s.slot
                     WHERE s.batch=? AND s.slot=652 AND s.kind='original'""",(BATCH,))
    result=json.loads(item['result'])
    require(item['result']==item['attempt'] and item['id']==result['run_id']==TOKEN
            and digest(result)==RESULT and result['audit']=='verified' and result['locked']
            and result['platform']==result['algorithm']=='证据不足' and result['executed']
            and '控制与实测速度不符' in result['halt'] and result['frame_count']==3651
            and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),
            '652 原判或台账变化')
    return result



def account(out,chain,*,closing):
    """单车起止来自原日志，单独核入实际补封时间，暂停时长不占采集预算。"""
    from representative_budget import reconcile_budget
    from representative_guard import events
    ticket=inputs(out)
    log=events(out)
    receipt=read(out/'verified/seal-652.json')
    reconcile_budget(chain,ticket,log,closing=closing,supplement=receipt)
    start,end,audit,stop=log[-4:]
    begin=receipt['begin']
    require([v['event'] for v in log[-4:]]==['开始','回读','归档对账','异常']
            and start['slot']==end['slot']==652 and start['token']==end['token']==TOKEN
            and audit['result']['completed']==1 and '控制与实测速度不符' in audit['result']['warning']
            and start['ns']<end['ns']<audit['ns']<stop['ns']<begin['ns']<receipt['end_ns']
            and begin==read(out/'verified/seal-start-652.json') and begin['token']==TOKEN
            and receipt['head']==HEAD and receipt['inputs']==INPUTS and begin['raw']==RAW,
            '原始停派和补封顺序不符')
    active=audit['ns']-start['ns']
    extra=receipt['end_ns']-begin['ns']
    require(abs((receipt['wall']-begin['wall'])*1e9-extra)<1e7,'补封时钟不一致')
    return ticket['used_ns']+active+extra,dict(source=SOURCE,slot=652,original=TOKEN,retry=4110,
        active_ns=active,supplement_ns=extra,seal=SEAL,raw=RAW,inputs=INPUTS,trace=TRACE)


def verify_review(review,proof):
    require(digest(proof)==POSITION and digest(dict(review,retry_slot=4110))==REPAIR
            and 'retry_slot' not in review and proof['source']==SOURCE and proof['original']==TOKEN
            and proof['slot']==652 and proof['result_sha256']==RESULT and proof['raw']==RAW
            and proof['safety']==review['safety']==SAFETY and proof['trace']==review['trace']==TRACE
            and proof['fixed']==review['fixed']==FIXED and not proof['control_rejections']
            and review['original_digest']==POSITION,'652 运动审计补测依据不符')


def verified():
    from probes.formal_delivery import verify_probes
    out=ROOT/'runs'/SOURCE
    inputs(out)
    files={EVIDENCE/'motion-652.json':TRACE,EVIDENCE/'position-652.json':POSITION,
           EVIDENCE/'repair-652.json':REPAIR,EVIDENCE/'safety-652.json':SAFETY,
           out/'verified/position-652.json':POSITION,out/'verified/seal-652.json':SEAL,
           out/'verified/replay-652.json':'88bce19220dc51fadcae8f1a8c539666c9332a10aa1f4c6d7009f1fa245641fd',
           out/'timing/652.json':'84f3ac3e01e3a60e0e8a242c7354e67e575912a9b1725fb037f991ec3677ad73',
           EVIDENCE/'log-receipt-652.json':'5c39269642f58ddef659eea4d12e1fd4f38b94cfd8fa2dd85e18c3663a4e057c'}
    require(all(p.resolve(strict=True)==p and digest(read(p))==v for p,v in files.items()),
            '652 复算、回放、安全、时序、日志或关联凭证变化')
    review=read(EVIDENCE/'repair-652.json')
    require(review.pop('retry_slot')==4110,'复测编号不符')
    verify_probes(review,read(EVIDENCE/'position-652.json'))
    return review


def check_destination(db,source):
    """仅对内存演练库或新隔离库追加复测，不写关闭的来源。"""
    from representative_budget import STATE
    path=db.execute("PRAGMA database_list").fetchone()[2]
    if path:
        from pathlib import Path
        state=Path(path).parent
        old=ROOT/'runs'/source/STATE
        require(state!=old and state.parents[2].parent==ROOT/'runs'
                and state==state.parents[2]/STATE and not (state.parents[2]/'dispatch').exists()
                and not (state.parents[2]/'after.json').exists()
                and read(state/'prior-archives.json')[0]==str(old)
                and Path(path).stat().st_nlink==1,'只允许在未派发的新隔离库关联复测')


def project(db):
    from campaign import Ledger
    from ego_config import encode
    check_destination(db,SOURCE)
    require(digest_file(ROOT/SWEEP)==FIXED,'复测前运动审计实现变化')
    stopped(db)
    review=verified()
    target=Ledger._repair_formal(db,652,TOKEN,encode(review))
    require(target==4110==Ledger._repair_target(db,BATCH),'关联复测未获得唯一优先位置')


def expected(prior,source):
    """逐表比对时，除指定的一条复测及两条关联外，仍要求全部原始行保持一致。"""
    import sqlite3
    import representative_lease_recovery as lease
    import representative_ld_recovery as ld
    import representative_wait_recovery as wait
    import representative_renewal as renewal
    from contextlib import closing, nullcontext
    import representative_interruption as interrupted
    projectors={**{k:c.project for k,c in interrupted.CASES.items()},SOURCE:project,lease.SOURCE:lease.project,ld.SOURCE:ld.project}
    projectors.update({name:case.project for name,case in wait.CASES.items()})
    projectors.update({name:case.project for name,case in renewal.CASES.items()})
    if source.name not in projectors:
        return nullcontext(prior)
    db=sqlite3.connect(':memory:')
    db.row_factory=sqlite3.Row
    try:
        prior.backup(db)
        db.execute('PRAGMA foreign_keys=ON')
        projectors[source.name](db)
    except Exception:
        db.close()
        raise
    return closing(db)
