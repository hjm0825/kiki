"""4238 诊断的 LD 接收钟冲突。只接受这一份原件，复测永远另行入账。"""
import json

from formal import BATCH, digest, require
from release_store import digest_file
from representative import ROOT, EVIDENCE, read
from representative_guard import events, usage

SOURCE = 's-q11-70ywb3rd'
PREVIOUS = 's-q11-lx78f4s3'
TOKEN = '5693045051604a4e99ed861b2089cffb'
CID = 'fb5140323495d68840e64a76efdcd74114bb2a2e30b1df83e4627b928c1aa398'
RESULT = 'e542e58b697ae1596c0781d770c1cbeabe04d840a6096854b68db396f5a4feb5'
TICKET = 'ccb210476936b011677e34c169a5c7b45b77f980ce350eb9364b3b859355de5c'
LOG = 'ecb528adf7fc504fbe8193e5beacd7876f2164dab59e5f52aab2c71fec2f88de'
INPUTS = '09bc2a04945511537725ca8e3bd789e57b7bc91f97851471c181cce85334c209'
RAW = '705941ca68d09ef91476d768873e268a540f1a6b60165447010b94dc94f44474'
HEAD = '6a458a01e4d1a69c0fdede84d8756072a5ce4059c9e1c6199513f0fa1bfc8441'
ORDER = (4228,3519,*range(4229,4236),3661,3662,3663,3676,3677,3678,4243,4236,4237,4238)
BEFORE_NS = 75339901658198
ACTIVE_NS = 125989388515
POINTS = dict(prior=71900, inferred=72150, sample=72200, packet=72250, following=72500,
              stale_plan=87500, drive=89150, terminal_lp=103200)
SEAL = '807c1df14ecd1fc68f7d17d11ed1b17814ce1d4efe49271b5e8d2c1db875d633'
TRACE = '94bbc4e9d3cc580c5804f3bed9f49ce615739ea1896f5c02ebd45f1ee3b9454e'
SAFETY = '0319defd7bca79954f01c1c822a248f21edfb4474190cec66378d809da7ce881'
POSITION = '07dcf6e738c68241bf7b2b654933d013b66a75d0e402b4f2efe9c430c5f6abdb'
READY = '9a86736905405b8cc22ad2beba1d0c94c8cbe848b97dedaafa5a587f031ab2e6'
REPAIR = '9789df6ff625ceeaf3cc64ed8a22b16415843391402b9a2eb59fbd3626e0bb6a'


def inputs(out):
    from probes.representative_post import receipt
    require(out==ROOT/'runs'/SOURCE,'LD 停派来源不符')
    ticket,log=read(out/'prepare'),events(out)
    starts=[(e['slot'],e['token']) for e in log if e['event']=='开始']
    holds=[e for e in log if e['event']=='写盘超限待复核']
    require(digest(ticket)==TICKET==read(out/'watch.json')['ticket'] and ticket==read(out/'dispatch')
            and ticket['source']==PREVIOUS and ticket['out']==SOURCE and ticket['stage_index']==2
            and digest(log)==LOG and tuple(n for n,_ in starts)==ORDER and starts[-1]==(4238,TOKEN)
            and len(holds)==4,'LD 停派票据、顺序或复核次数错配')
    paths=['progress.jsonl','prepare','dispatch','before.json','after.json','watch.json',
           'deployment.json','pause-request.json','pause','S/runs/tad-sim/batches.sqlite',
           'audit.log','post.log','native.log','pressure.log']
    paths.extend(f"writer-{h['nonce']}.json" for h in holds)
    paths.extend(f'S/runs/tad-sim/runs/{TOKEN}/{name}' for name in (
        'history.db','formal-finished.json','module-readback.json','map-readback.json','sdk-execution.json'))
    for n,token in starts:
        paths.extend([f'pressure/{n}-{token}.json',f'native-waits/{n}-{token}.json',
                      f'S/runs/tad-sim/runs/{token}/manifest.json'])
        if n!=4238:
            paths.extend([f'verified/position-{n}.json',f'verified/replay-{n}.json',
                          f'timing/{n}.ready',f'timing/{n}.json'])
            require(receipt(out,EVIDENCE,ticket,n,token)==read(out/f'timing/{n}.ready'),'前车凭证不符')
    require(len(paths)==len(set(paths))==152 and all((out/p).resolve(strict=True)==out/p for p in paths)
            and digest({p:digest_file(out/p) for p in paths})==INPUTS
            and read(out/'before.json')==read(out/'after.json')==read(out.parent/PREVIOUS/'after.json')
            and not read(out/'after.json')['services'],'LD 停派原件或关闭状态变化')
    return ticket


def slots(db,*,projected):
    rows=db.execute("""SELECT slot,kind,rep,side,result IS NULL FROM slots
                       WHERE batch=? AND cid=? ORDER BY slot""",(BATCH,CID))
    group=[(3675+i,'original',i,0,False) for i in range(1,4)]
    group.extend((4235+i,'diagnostic',i,0,i>3) for i in range(1,8))
    group.append((4243,'retest',1,0,False))
    expected=[(3678,4243,3678,4243)]
    if projected:
        group.append((4244,'retest',2,0,True))
        expected.append((4238,4244,4238,4244))
    links=db.execute("""SELECT r.original,r.slot,f.original,f.retry FROM retests r
                        JOIN slots s ON s.slot=r.slot LEFT JOIN formal_repairs f ON f.retry=r.slot
                        WHERE s.cid=? ORDER BY r.slot""",(CID,))
    require(list(map(tuple,rows))==group and list(map(tuple,links))==expected,
            'S07 原始、七次诊断或两次补测混用')


def stopped(db):
    slots(db,projected=False)
    row,=db.execute("""SELECT s.result,a.id,a.result attempt FROM slots s JOIN attempts a ON s.slot=a.slot
                      WHERE s.batch=? AND s.cid=? AND s.slot=4238""",(BATCH,CID))
    result=json.loads(row['result'])
    require(row['result']==row['attempt'] and row['id']==result['run_id']==TOKEN
            and digest(result)==RESULT and result['audit']=='verified' and result['locked']
            and result['executed'] and result['platform']==result['algorithm']=='证据不足'
            and result['halt'].rstrip().endswith('LD 输入时钟或顺序')
            and result['frame_count']==2086 and result['last_ms']==104250
            and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),
            'LD 停派原判、运行号或台账变化')
    return result


def verify_review(review,proof):
    require(digest(proof)==POSITION and digest(dict(review,retry_slot=4244))==REPAIR
            and 'retry_slot' not in review and proof['source']==SOURCE and proof['original']==TOKEN
            and proof['slot']==4238 and proof['kind']=='ld_clock_review' and proof['result_sha256']==RESULT
            and proof['safety']==review['safety']==SAFETY and proof['trace']==review['trace']==TRACE
            and proof['clock_frames']==POINTS and not proof['control_rejections']
            and review['original_digest']==POSITION,'4238 时钟复核或补测依据不符')


def verified():
    from probes.formal_delivery import verify_probes
    from probes.representative_post import receipt
    from recording_storage import _targets
    out=ROOT/'runs'/SOURCE
    ticket=inputs(out)
    files,links=_targets(out/'S/runs/tad-sim/runs'/TOKEN)
    require(digest([{n:digest_file(file) for n,file in files.items()},links])==RAW,'4238 未压缩原件或链接变化')
    proofs={EVIDENCE/'ld-clock-4238.json':TRACE,EVIDENCE/'safety-4238.json':SAFETY,
            EVIDENCE/'repair-4238.json':REPAIR,EVIDENCE/'position-4238.json':POSITION,
            out/'verified/position-4238.json':POSITION,out/'verified/seal-4238.json':SEAL,
            out/'timing/4238.ready':READY}
    require(all(p.resolve(strict=True)==p and digest(read(p))==v for p,v in proofs.items())
            and read(out/'timing/4238.ready')==receipt(out,EVIDENCE,ticket,4238,TOKEN),
            '4238 补封、独立复核、时序、日志或原生回放变化')
    review=read(EVIDENCE/'repair-4238.json')
    require(review.pop('retry_slot')==4244,'4238 补测编号不符')
    verify_probes(review,read(EVIDENCE/'position-4238.json'))
    return review


def elapsed(log,receipt,pause,boot):
    start,end,audit,stop=log[-4:]
    begin=receipt['begin']
    require([v['event'] for v in log[-4:]]==['开始','回读','归档对账','异常']
            and start['slot']==end['slot']==4238 and start['token']==end['token']==TOKEN
            and end['audit']=='verified' and audit['result']['completed']==1
            and 'LD 输入时钟或顺序' in audit['result']['warning'] and 'LD 输入时钟或顺序' in stop['error']
            and start['ns']<end['ns']<audit['ns']<pause['ns']<stop['ns']<begin['ns']<receipt['end_ns']
            and begin['boot']==boot['id'] and begin['token']==TOKEN and begin['raw']==RAW
            and receipt['head']==HEAD and receipt['inputs']==INPUTS,'4238 停派和补封顺序不符')
    extra=receipt['end_ns']-begin['ns']
    require(audit['ns']-start['ns']==ACTIVE_NS and abs((receipt['wall']-begin['wall'])*1e9-extra)<1e7,
            '4238 采集或补封实际用时不符')
    return extra


def account(out,ticket,chain,log,*,closing):
    from representative_budget import reconcile_budget
    from probes.representative_run import verify_review_order
    require(out==ROOT/'runs'/SOURCE and digest(ticket)==TICKET and digest(log)==LOG,'4238 停派来源错配')
    verified()
    supplement=read(out/'verified/seal-4238.json')
    reconcile_budget(chain,ticket,log,closing=closing,supplement=supplement)
    verify_review_order(out,ticket,log[:-4],EVIDENCE)
    require(usage(log[:-4],ticket['used_ns'])==BEFORE_NS
            and supplement['begin']==read(out/'verified/seal-start-4238.json'),'4238 前车或补封用时错配')
    extra=elapsed(log,supplement,read(out/'pause-request.json'),ticket['boot'])
    return BEFORE_NS+ACTIVE_NS+extra,dict(source=SOURCE,slot=4238,original=TOKEN,retry=4244,
        active_ns=ACTIVE_NS,supplement_ns=extra,seal=SEAL,raw=RAW,inputs=INPUTS,position=POSITION,
        trace=TRACE,safety=SAFETY,repair=REPAIR)


def project(db):
    from campaign import Ledger
    from ego_config import encode
    from representative_motion_recovery import check_destination
    check_destination(db,SOURCE)
    stopped(db)
    review=verified()
    target=Ledger._repair_formal(db,4238,TOKEN,encode(review))
    slots(db,projected=True)
    require(target==4244==Ledger._repair_target(db,BATCH),'4238 补测未获唯一优先位置')


def check_queue(ticket,after,starts,count):
    require(count==507 and tuple(starts)==ORDER and starts[4238]==TOKEN
            and ticket.get('lease_retry')==4228 and ticket['stage_index']==after['stage_index']==2
            and after['next']==after['full_plan_next']==4244 and not after['new_rechecks']
            and after['queue']==[4244,*ticket['queue'][8:],4239,4240,4241,4242]
            and after['queue'][1]==3682 and len(after['pending_originals'])==len(after['available_originals'])==36,
            '4238 独立补测、剩余诊断或第三段队列不符')
