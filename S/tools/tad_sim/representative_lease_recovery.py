"""只对 973 已独立复核的停派建立一次关联复测。原车未恢复、原判与暂停均保留。"""
import json
from formal import BATCH,digest,require
from release_store import digest_file
from representative import CHANGE,EVIDENCE,ROOT,read
from representative_guard import events,usage

SOURCE='s-q11-yo2qfkhd'
PREVIOUS='s-q11-_q94r3tn'
TOKEN='1a74edfd239b47b1bd15d5f4daa177ac'
PRIOR='e7b9f8362d44469e8e8792009202dfcf'
INPUTS='62b0f91f8ecffcb12d36830c6e4903d31d21c413d1957432c0fde8459a353d6f'
TICKET='410200dfd39f2578c2d00ea50a95d4ac2f0bb8a50b48d6d7df747794dfdaf641'
LOG='31d21cb43da3c0694259ffc6f0340c8c732f43037eae7003f5096d129af3c85a'
HEAD='da05dd531395ae0198a967eef3096efe17449f107ab31ad12cba83822de6cdd4'
RESULT='0f6bd1680399ae26e4bcd295f4bdd22fdc2f7f0f894012ab30a364eef1414029'
POSITION='fdd0bd14525ced20d6b2ed928c7edf335ebaeccab03314d53f71a42c33138bf0'
SAFETY='9ac916e54fc26080a86beeb7af919a2ff10633cd1586fa109549d681e4c72bd9'
LEASE='0bc855bac96a389035537dd576690577eb58693df07424f90f44f7574f8b0d3d'
REPAIR='5540b96ddfa69ffc3d84c3956f5c2e4ff54277486123b5bb8026dee1c8048b3a'
READER='c5a654bfbf65850e67edaa7519be2fb565bc62bb6d6511c526bca71bc325fa19'
RUNTIME='35026dfb653c4537052bbbb07ae2434889d035ad1f55cff1a45ac16c47d24b72'
TEST='327e0c64607c5b4254c5d5afec2caf044a01ff3b347a382a8abf55ce7004a707'


def inputs(out):
    from probes.representative_post import receipt
    paths=['progress.jsonl','prepare','dispatch','before.json','after.json','watch.json',
           'deployment.json','pause-request.json','pause','S/runs/tad-sim/batches.sqlite',
           'S/runs/tad-sim/incident-973.json','audit.log','post.log','native.log','pressure.log']
    ticket=read(out/'prepare')
    for n,token in ((4117,PRIOR),(973,TOKEN)):
        paths.extend([f'pressure/{n}-{token}.json',f'native-waits/{n}-{token}.json',
                      f'verified/position-{n}.json',f'verified/replay-{n}.json',f'timing/{n}.ready',
                      f'timing/{n}.json',f'S/runs/tad-sim/runs/{token}/manifest.json'])
        require(receipt(out,EVIDENCE,ticket,n,token)==read(out/f'timing/{n}.ready'),'复核回执不符')
    require(out==ROOT/'runs'/SOURCE and all((out/p).resolve(strict=True)==out/p for p in paths)
            and digest({p:digest_file(out/p) for p in paths})==INPUTS
            and digest(events(out))==LOG and digest(ticket)==TICKET
            and read(out/'before.json')==read(out/'after.json')==read(out.parent/PREVIOUS/'after.json')
            and not read(out/'after.json')['services'] and ticket['next']==4117
            and ticket['source']==PREVIOUS and ticket['out']==SOURCE
            and ticket==read(out/'dispatch') and read(out/'watch.json')['ticket']==TICKET,
            '973 原始停派、关闭、台账或监测不符')
    return ticket


def stopped(db):
    row,=db.execute("""SELECT s.result,a.id,a.result attempt FROM slots s JOIN attempts a ON a.slot=s.slot
                       WHERE s.batch=? AND s.slot=973 AND s.kind='original'""",(BATCH,))
    value=json.loads(row['result'])
    require(row['result']==row['attempt'] and row['id']==value['run_id']==TOKEN and digest(value)==RESULT
            and value['audit']=='verified' and value['locked'] and value['executed'] and value['frame_count']==3645
            and value['platform']==value['algorithm']=='证据不足'
            and value['halt'].rstrip().endswith('运动中拒控或任务错配')
            and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'973 原判或台账变动')
    return value


def verify_review(review,proof):
    require(digest(proof)==POSITION and proof['renewal_only'] is False and
            digest(dict(review,retry_slot=4121))==REPAIR and 'retry_slot' not in review and
            review['original_digest']==POSITION and digest(review['lease_review'])==LEASE,
            '973 原始拒控、补测或探测凭证变化')
    observed=review['lease_review']['review']
    tail=observed['intervals'][-1]
    require(observed['frames']==3645 and observed['rejected_in_motion']==12
            and observed['terminal_recovered'] is False and len(observed['intervals'])==174
            and tail['after'] is None and (tail['first'],tail['last'])==(179350,182200)
            and len(tail['frames'])==58 and all(f['speed']==0 for f in tail['frames']),
            '973 末段不能视作已恢复')


def verified():
    from probes.formal_delivery import verify_probes
    out=ROOT/'runs'/SOURCE
    inputs(out)
    proof=read(out/'verified/position-973.json')
    files={EVIDENCE/'lease-review-973.json':LEASE,EVIDENCE/'repair-973.json':REPAIR,
           EVIDENCE/'safety-973.json':SAFETY,
           CHANGE/'representative'/f'decision-projection-973-{READER[:12]}.json':TEST}
    require(all(p.resolve(strict=True)==p and digest(read(p))==d for p,d in files.items()),
            '973 独立复核或回调对照变化')
    basis=read(EVIDENCE/'repair-973.json')
    require(basis.pop('retry_slot')==4121,'973 复测编号错误')
    verify_review(basis,proof)
    verify_probes(basis,proof)
    return basis


def account(out,ticket,chain,log,*,closing):
    from representative_budget import reconcile_budget
    from probes.representative_run import verify_review_order
    require(inputs(out)==ticket and log==events(out),'973 停派输入错配')
    verified()
    reconcile_budget(chain,ticket,log,closing=closing)
    verify_review_order(out,ticket,log[:-6],EVIDENCE)
    start,reply,archive,hold,pending,failure=log[-6:]
    require([e['event'] for e in log[-6:]]==
            ['开始','回读','归档对账','拒控留档','异步录制拒控待复核','异常'] and
            start['slot']==reply['slot']==hold['slot']==pending['slot']==973 and
            start['token']==reply['token']==TOKEN and reply['audit']=='verified' and
            archive['result']['completed']==1 and '运动中拒控或任务错配' in archive['result']['warning'] and
            hold['digest']==POSITION and '运动中拒控或任务错配' in failure['error']
            and all(a['ns']<b['ns'] for a,b in zip(log[-6:],log[-5:])), '973 停派顺序')
    previous=usage(log[:-6],ticket['used_ns'])
    active=hold['ns']-start['ns']
    require(previous-ticket['used_ns']==288070675811 and active==1035828287597
            and previous+active==13846489308189,'973 实际采集时间')
    return previous+active,dict(source=SOURCE,slot=973,original=TOKEN,retry=4121,
            active_ns=active,incident_ns=hold['ns']-archive['ns'],inputs=INPUTS,
            position=POSITION,lease=LEASE,safety=SAFETY,repair=REPAIR,terminal_recovered=False)


def project(db):
    from campaign import Ledger
    from ego_config import encode
    from representative_motion_recovery import check_destination
    check_destination(db,SOURCE)
    require(digest_file(ROOT/'adapter/recording.py')==READER and
            digest_file(ROOT/'adapter/tad_ros_runtime.py')==RUNTIME,'973 回调修复变化')
    stopped(db)
    review=verified()
    require(db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4120,'973 补测位置已占用')
    target=Ledger._repair_formal(db,973,TOKEN,encode(review))
    require(target==4121==Ledger._repair_target(db,BATCH),'973 补测未获唯一优先位置')
