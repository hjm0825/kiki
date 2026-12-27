"""Q28-R1 单机控制器。默认只读演练，显式选择最早仍可执行的一段才能启动服务。"""
import argparse
from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import UUID

PROBES = Path(__file__).resolve().parent
S = PROBES.parents[2]
IMPORTS = [str(p) for p in (S, S/'maps', PROBES.parent, PROBES)]
sys.path[:0] = IMPORTS

from formal import APPROVAL, BATCH, GIB, approved, digest, implementation, require, stage_files
from formal_archive import ReadLedger
from formal_gate import configure, check_stamp
from formal_transition import BOOT, MOUNT_PROOF, mount_receipt
from formal_delivery import counts
from formal_incident import check_history
from formal_pressure import coordinator, children
from formal_progress import report
from formal_stage import check_copy_space, restore
from isolated import protected, stage
from release_store import digest_file
from representative import CHANGE, EVIDENCE, ROOT, SOURCE, build, check_source, export, read
from representative_budget import Capacity, history, new_copies, reconcile_budget
from representative_guard import WATCHERS, allowed, events, pending, revision, time_limit, usage
from representative_guard import request_pause
import representative_stages as stages
import representative_transition as transition
import representative_motion_recovery as motion
import representative_lease_recovery as lease
import representative_ld_recovery as ld
import representative_wait_recovery as wait_case
import representative_renewal as renewal
import representative_interruption as interrupted

RECOVERY_CASES = {**{k:(c,c.RETRY,c.RECORDS) for k,c in interrupted.CASES.items()},
                  lease.SOURCE:(lease,4121,239),ld.SOURCE:(ld,4244,507)}
RECOVERY_CASES.update({name:(case,case.RETRY,case.RECORDS) for name,case in wait_case.CASES.items()})
RECOVERY_CASES.update({name:(case,case.retry,case.records) for name,case in renewal.CASES.items()})
RETRY_FIELDS = {**dict.fromkeys(interrupted.CASES,'lp_retry'),ld.SOURCE:'ld_retry',**dict.fromkeys(wait_case.CASES,'wait_retry')}

COMMANDS = ('run-first-stage', 'run-second-stage', 'run-third-stage')
WRITER = 'a023f1fa6a5d2b6d51252a06bd705ddcb26ee5cd528fc244dc10c75b0bfacd00'

SELECTION = 'd442235f96034ae8b36e0e21c54afc6abf95a7c96a24e9f6504bb0fbc716ae5b'
SUPPORT = {
    'native': '03d761b6d4e94092b4328fb5b10179bed25406d0cc6b11f75560eff302069cc8',
    'post': 'a06a792400a593829a0693d05fe30854d9029e77ec3d4b06fbaaae59d3bf813f',
    'verify': '029fed7487e9c985a763ebb203c5f66178efbd5840f8ba05152f36519ade0e69',
}
HELPERS = {
    'native_waits': '99b541e676f2328c8caca9d97a05bb7b3b45d124d6dc9021d4bb8bdd3997697e',
    'verify_next': 'cc655ba5ca2ea5d453bfd89e6ad1c2d5604f4ced4dc530caf0c6c936b69f4870',
    'post_audit': 'd9e1d2e61f2290f9ba3320ba6d658f4a4f8f6e8109fc095d1ede72d55006b218',
    'check_receipts': 'c7c784f6b02f1ed24e1d2edb92ab732e96d5c66ea6ddafebe708f8c8728e53b4',
}


def write(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)


def helper(name, source=SOURCE):
    path = source/'handoff'/(name+'.py')
    require(not path.is_symlink() and digest_file(path) == HELPERS[name], '交接脚本变化 '+name)
    return path


def checkpoint(tag):
    return EVIDENCE / f'checkpoint-{tag}.json'


def support(root=ROOT, expected=SUPPORT):
    files = {k:root/f'tools/tad_sim/probes/representative_{k}.py' for k in SUPPORT}
    require(files.keys()==expected.keys() and all(p.resolve(strict=True)==p and digest_file(p)==expected[k]
            for k,p in files.items()), '旁路复核文件变化')
    return files


def latest():
    # 拒绝回退到有新副本的旧来源。未封口或旁路采集均需查清后再续。
    source, tag, used = SOURCE, '103', 0
    copies = new_copies(ROOT)
    budget = history(ROOT/'runs/Q28-R1-budget.jsonl', bool(copies))
    closed = [v for v in budget if v['data']['point']=='收尾']
    require([v['data']['source'] for v in closed] == [p.name for p in copies], '跨段预算未关闭')
    for out, balance in zip(copies, closed):
        before = out/'before.json'
        ticket = read(out/'prepare')
        require(ticket['source'] == source.name and ticket['checkpoint'] == digest_file(checkpoint(tag))
                and ticket['used_ns'] == used and ticket['selection'] == SELECTION
                and ticket['out'] == out.name and ticket['revision'] == revision(out/'S')
                and any(t['hash']==ticket['budget'] and t['data']['point']=='副本前'
                        for t in budget), '断点链或版本错配')
        log = events(out)
        if ticket.get('budget_format')==2:
            support(out/'S',ticket['support'])
        if not (out/'dispatch').exists() and (out/'pause').exists():
            require(read(before) == read(out/'after.json') == read(source/'after.json')
                    and not any(e['event'] in ('开始', '异常', '回读', '归档对账') for e in log),
                    '预检退出记录异常')
            with ReadLedger(out/'S/runs/tad-sim').transaction() as current, \
                    ReadLedger(source/'S/runs/tad-sim').transaction() as previous:
                with motion.expected(previous,source) as expected:
                    for table in ('slots', 'attempts', 'formal_repairs', 'retests'):
                        sql = f'SELECT * FROM {table} ORDER BY rowid'
                        require(current.execute(sql).fetchall() == expected.execute(sql).fetchall(),
                                '未派车副本产生新记录')
            continue
        used, recovery = account(out, ticket, budget, log, closing=False)
        tag = 'R1-'+out.name
        receipt = read(checkpoint(tag))
        check_source(out, receipt)
        if out.name==INTERRUPTED:
            summary=read(out/'summary.json')
            check_interrupted_stage(receipt,summary,read(out/'next-stage.json'),recovery)
            stored={k:v for k,v in balance['data'].items() if k not in ('version','limit','previous','wall_ns')}
            require(summary['budget']==stored and stored['stop']==INTERRUPT_REASON
                    and stored['slot']==4213 and summary['pause_request']==read(out/'pause-request.json')
                    and 'recovery' not in summary and 'recovery' not in receipt
                    and all(digest(read(EVIDENCE/f'safety-{n}.json'))==value for n,value in INTERRUPT_SAFETY.items()),
                    '中断补封预算、停派原件或保护动作依据变化')
            recovery=None
        else:
            require('writer_interruption' not in receipt,'未核实的写盘监测中断')
        require(receipt.get('recovery')==recovery, '补封断点与独立旁证不符')
        if recovery:
            summary=read(out/'summary.json')
            stored={k:v for k,v in balance['data'].items() if k not in ('version','limit','previous','wall_ns')}
            require(summary['recovery']==recovery and summary['budget']==stored
                    and (summary['next'],len(receipt['records']))==
                        (RECOVERY_CASES[out.name][1:] if out.name in RECOVERY_CASES else (4110,225))
                    and digest(read(out/'next-stage.json'))==receipt['next_stage_digest'],
                    '补封摘要、预算或复测缺失')
        if out.name in interrupted.CASES:
            case=interrupted.CASES[out.name]
            require(summary['sealed']==len(case.ORDER)-1 and summary['interrupted']==1
                    and summary['reason']==case.REASON
                    and summary['pause_request']==read(out/'pause-request.json'),'中断收尾数量或原因变化')
            case.check_queue(ticket,read(out/'next-stage.json'),
                {v['slot']:v['token'] for v in log if v['event']=='开始'},len(receipt['records']))
        require(receipt['previous'] == source.name and receipt['representative'] ==
                dict(ticket=digest(ticket), used_ns=used, budget=balance['hash'])
                and balance['data']['used_ns'] == used
                and balance['data']['completed'] == len(receipt['records'])+len(receipt.get('interruptions',[]))-181, '断点累计用时或前序错配')
        source = out
    return source, tag, used


# 只接受 4213 发车前、首轮同盘复检尚未开始时的这一次监测中断。
# 不改变服务异常、心跳门限或任何活动票据的写盘复核逻辑。
INTERRUPTED = 's-q11-joloof6i'
INTERRUPT_HEAD = 'd0f1a424cd40eb3bfd7bc59878578c5a2c01b50cdc0bffd8fe20a3241cbc51cd'
INTERRUPT_QUEUE = 'baee728acc55494171f62e27c22c23ebb9d753ee086bae7c86446fd77105a033'
INTERRUPT_RECORDS = '9cd730382c4fdb099d21836482074d70fe35948be1585776e17bc14383985fd7'
INTERRUPT_REASON = '4213 首轮复检前监测心跳超时，未发车'
INTERRUPT_SAFETY = {
    3382: 'be7db806219fb1e0b778b908af91b604a9a2f4507f3b8da7f9b9edd651deef3e',
    4212: 'd87d77aba4bfdc4449e96ec6099cc6b35ccb43b484209d051a472d2b25bddec9',
}


def interrupted_review(out,ticket,log):
    from probes import representative_writer as writer
    require(out==ROOT/'runs'/INTERRUPTED and out.resolve(strict=True)==out
            and digest(ticket)=='aa55cca72722ee66a102fa3dc176e799463cf13a33f1c93d5983d46387e02347'
            and digest(log)=='c25d096b29247880451f00f6ff09b6594bf7100c4f37039f2cad92f05f95e38b'
            and digest_file(out/'progress.jsonl')=='8a4a3f6c4ad0701593fb5c5dd8f9b8cb600d02f633bf5dc954f853b04f97bcc6',
            '未单独核准的监测中断或原日志变化')
    starts={e['slot']:e['token'] for e in log if e['event']=='开始'}
    budget,held,error=log[-3:]
    job=held['job']
    pulse=read(out/'watch.json')
    pause=read(out/'pause-request.json')
    deploy=read(out/'deployment.json')
    proof=read(writer.answer_path(out,held['nonce']))
    require(ticket==read(out/'prepare')==read(out/'dispatch')==deploy['ticket']
            and ticket['out']==out.name and ticket['stage_index']==2
            and ticket['writer_review']=='2c9d41bc4309da4f96c5df7612449f2ce9748d32034aae9b6b4642dbb4ea09f4'
            and revision(out/'S')==ticket['revision'] and implementation(out/'S')==ticket['implementation']
            and read(out/'before.json')==read(out/'after.json')==read(out.parent/ticket['source']/'after.json')
            and not read(out/'after.json')['services'] and not (out/'stop-request.json').exists()
            and digest(deploy)==held['deployment'] and held['ticket']==pulse['ticket']==digest(ticket)
            and sorted(pulse['alive'])==sorted(WATCHERS) and pause['origin']=='本机服务异常'
            and held['ns']<pulse['ns']<pause['ns']<=error['ns'] and pause['ns']-pulse['ns']>=15*10**9,
            '关闭副本、票据或监测中断时刻不符')
    require(list(starts)==[3272,3273,3382,4211,3383,3384,4212,4219]
            and [e['slot'] for e in log if e['event']=='前车复核完成']==list(starts)
            and budget['event']=='派发预算' and budget['head']==held['budget']==INTERRUPT_HEAD
            and budget['completed']==held['completed']==276 and budget['slot']==job['slot']==4213
            and job['kind']=='diagnostic' and job['rep']==2 and held['event']==writer.HELD
            and digest(held)==proof['hold']=='302d0893ec0ee6f38ea1807fcf9df956f717bea2ce787ac73bee1478b0a91532'
            and held['prefix']==digest(log[:-2]) and writer.peak(held['probe'])==441.759
            and held['used_ns']==usage(log,ticket['used_ns'])==66849268723989
            and error['event']=='异常' and 'before_rounds' in error['error']
            and error['error'].endswith('RuntimeError: 监测中断，停止派车\n'),
            '4213 非复检前异常或末次待派条件不符')
    paths=['progress.jsonl','prepare','dispatch','before.json','after.json','watch.json','deployment.json',
           'pause-request.json','pause','S/runs/tad-sim/batches.sqlite','S/runs/tad-sim/prior-archives.json',
           'S/runs/tad-sim/incident-3382.json','S/runs/tad-sim/incident-4212.json',
           'audit.log','post.log','native.log','pressure.log']
    paths.extend(f"writer-{e['nonce']}.json" for e in log if e['event']==writer.HELD)
    for n,token in starts.items():
        paths.extend([f'pressure/{n}-{token}.json',f'native-waits/{n}-{token}.json',
                      f'verified/position-{n}.json',f'verified/replay-{n}.json',f'timing/{n}.ready',
                      f'timing/{n}.json',f'S/runs/tad-sim/runs/{token}/manifest.json'])
    require(len(paths)==76 and all((out/p).resolve(strict=True)==out/p for p in paths),
            '4213 中断原件或监测记录缺失')
    inputs=digest({p:digest_file(out/p) for p in paths})
    state=out/'S/runs/tad-sim'
    require(inputs=='f6ac657e6557ee691212fbe4a38808b11e22e1d61256a959d078372096791565'
            and all(not (state/('batches.sqlite'+ext)).exists() for ext in ('-journal','-wal')),
            '冻结原件或关闭台账变化')
    cold=read(CHANGE/'representative'/f'writer-{out.name}-recheck.json')
    require(digest(cold)=='a7ae144744993aecc0980b5ac544885045b3639f6eef1df897ce85fe91de4155'
            and cold['inputs']==inputs and cold['hold']==proof['hold']
            and all(writer.peak(v)<50 for v in cold['probes'][-2:]),'中断后的独立冷却记录变化')
    # 在关闭台账上重算停派时的逻辑视图。历史空回执不得变成新发车。
    scope=allowed(*approved(state)[:2],2)
    require(sorted(scope)==ticket['scope'] and writer.ledger_view(state,scope,job)==held['frozen'],
            '4213 未决队列或冻结绑定变化')
    with ReadLedger(state).transaction() as db:
        require(not db.execute('SELECT 1 FROM attempts WHERE slot=4213').fetchone()
                and [v['slot'] for v in pending(db,scope)]==list(range(4213,4219)),
                '4213 已尝试或诊断优先顺序改变')
    return dict(slot=4213,source=out.name,hold=proof['hold'],response=proof,inputs=inputs,log=digest(log),
                budget=INTERRUPT_HEAD,watch_ns=pulse['ns'],pause_ns=pause['ns'],error_ns=error['ns'],
                phase='首轮复检前',rounds=0,dispatched=False,cold=digest(cold),queue=INTERRUPT_QUEUE)


def check_interrupted_stage(receipt,summary,after,proof):
    require(receipt['last_event']=='异常' and digest(receipt['records'])==INTERRUPT_RECORDS
            and len(receipt['records'])==proof['response']['count']==457 and summary['sealed']==8
            and summary['reason']==INTERRUPT_REASON and summary['next']==4213
            and after['next']==after['full_plan_next']==4213 and digest(after)==INTERRUPT_QUEUE
            and after['queue'][-6:]==list(range(4213,4219)) and after['queue'][0]==3406
            and len(after['available_originals'])==60 and len(after['queue'])==66
            and receipt['writer_interruption']==summary['writer_interruption']==proof,
            '监测中断后已归档数量、待派队列或独立凭证不符')


def account(out,ticket,chain,log,*,closing):
    if out.name==INTERRUPTED:
        from probes import representative_writer as writer
        proof=interrupted_review(out,ticket,log)
        writer.pinned(out/'S',ticket)
        # 先验完整原日志，再按各自最后一条实际记录核对已完成复检和派发预算。
        writer.audit(ticket,log[:-2])
        verify_review_order(out,ticket,log,EVIDENCE)
        reconcile_budget(chain,ticket,log[:-1],closing=closing)
        if closing:
            prior=read(checkpoint(ticket['tag']))
            require(digest_file(checkpoint(ticket['tag']))==ticket['checkpoint']
                    and proof['response']==dict(hold=proof['hold'],**writer.archives(out,ticket,prior,log,EVIDENCE)),
                    '中断前 457 份录制与回执变化')
        return usage(log,ticket['used_ns']),proof
    if ticket.get('writer_review'):
        from probes import representative_writer
        representative_writer.pinned(out/'S',ticket)
        representative_writer.audit(ticket,log)
    else:
        require(not any(v['event'] in ('写盘超限待复核','写盘原地复核') or 'recheck' in v for v in log),
                '旧票据无原地复核权限')
    if out.name in RECOVERY_CASES:
        return RECOVERY_CASES[out.name][0].account(out,ticket,chain,log,closing=closing)
    if out.name==motion.SOURCE:
        require(ticket==motion.inputs(out) and log==events(out),'补封来源与日志不符')
        motion.verified()
        return motion.account(out,chain,closing=closing)
    require(log[-1]['event'] in ('暂停','本段结束') and not any(
            e['event'] in ('异常','停派') for e in log),'上轮异常待复核')
    reconcile_budget(chain,ticket,log,closing=closing)
    return usage(log,ticket['used_ns']),None


def schedule(source):
    """内存还原续采时的绑定，验证可调度集合。原 SQLite 始终以只读模式打开。"""
    state = source / 'S/runs/tad-sim'
    rows, candidates = approved(state)[:2]
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory = sqlite3.Row
        with ReadLedger(state).transaction() as original:
            original.backup(db)
        db.execute("""DELETE FROM formal_scenes WHERE NOT EXISTS(
            SELECT 1 FROM slots s WHERE s.cid=formal_scenes.cid AND json_extract(result,'$.executed')=1)""")
        if source.name==motion.SOURCE:
            motion.project(db)
        elif source.name in RECOVERY_CASES:
            RECOVERY_CASES[source.name][0].project(db)
        return stages.schedule(db, rows, candidates)


def rehearse(source):
    data = schedule(source)
    return data['next'], data['full_plan_next'], data['queue']


def coverage(source):
    with ReadLedger(source/'S/runs/tad-sim').transaction() as db:
        rows = ReadLedger._positions(db, BATCH)
    levels = {k: counts([r for r in rows if r['kind'] == k]) for k in ('original', 'diagnostic', 'retest')}
    plan = read(CHANGE/'representative/selection.json')
    selected = set(plan['positions']['首段待准入'] + plan['positions']['待接入'])
    levels['selected'] = counts([r for r in rows if r['slot'] in selected])
    levels['item_differences'] = {}
    for g in plan['groups']:
        first = g['first']
        records = [rows[n-1]['result'] for n in range(first, first+3)]
        if all(records):
            for n,v in enumerate(records,first):
                case=interrupted.matching(n,v.get('run_id'))
                if case:
                    case.check_result(v)
                else:
                    require('verdicts' in v,'非中断实录缺判定')
            keys = set().union(*(v.get('verdicts',{}) for v in records))
            diff = {k: [v['verdicts'].get(k) if 'verdicts' in v else '执行中断，未判定'
                        for v in records] for k in sorted(keys)}
            diff = {k: v for k, v in diff.items() if len(set(v)) > 1}
            if diff:
                levels['item_differences'][first] = diff
    return levels


def verify_replays(folder, ck):
    if ck.get('interruptions'):
        for case in interrupted.check_list(ck,expected=True):
            case.verified()
            path=folder/f'verified/replay-{case.SLOT}.json'
            require(not path.exists() and not path.is_symlink(),'不能伪造中断回放')
    for record in ck['records']:
        replay = read(folder/'verified'/f"replay-{record['slot']}.json")
        require(record['token'] == replay['token'] and digest(replay) == record['replay']
                and len(replay['samples']) == record['samples'], '旧档回放变化')


def prepare(launch=False):
    plan, deferred = build()
    root = CHANGE/'representative'
    require(digest(plan) == SELECTION and read(root/'selection.json') == plan
            and [json.loads(line) for line in (root/'deferred.jsonl').read_text().splitlines()] == deferred,
            '代表集或延期记录变化')
    for name in HELPERS:
        helper(name)
    support()
    source, tag, used = latest()
    ck = read(checkpoint(tag))
    check_source(source, ck)
    require(ck['admission'] == BOOT and digest(mount_receipt(ROOT.parent)) == MOUNT_PROOF, '来源或挂载变化')
    check_stamp(source/'S/runs/tad-sim', BOOT)
    verify_replays(source, ck)
    wanted = schedule(source)
    if source.name==INTERRUPTED:
        require(digest(wanted)==INTERRUPT_QUEUE and wanted==read(source/'next-stage.json')
                and wanted['next']==wanted['full_plan_next']==4213,'中断后新票的优先诊断队列已变化')
    if source.name==motion.SOURCE:
        require(wanted==read(source/'next-stage.json') and wanted['next']==4110, '补封复测队列变动')
        wanted['motion_retry']=4110
    if source.name in RECOVERY_CASES:
        target=RECOVERY_CASES[source.name][1]
        require(wanted==read(source/'next-stage.json') and wanted['next']==target,'指定补测队列变动')
        wanted[RETRY_FIELDS.get(source.name,'lease_retry')]=target
    # 原始调度结果逐字段核完后，才把前次独立放行摘要绑定到新票。
    if launch and ck.get('interruptions') and source.name!=interrupted.FIRST.SOURCE and wanted['next']:
        wanted['lp_release']=(interrupted.FIRST.require_vehicle_release(ck)
                              if source.name in interrupted.CASES else interrupted.require_vehicle_release(ck))
    version = implementation()
    migration = None
    preview_only = False
    if version != ck['implementation']:
        if source == SOURCE and not launch:
            # 103 为原始选样测试夹具。只准离线演练，不签发首段旧来源的迁移。
            preview_only = True
        else:
            migration = digest(transition.require_pinned(transition.describe(source, ck, ROOT)))
    else:
        require(implementation(source/'S') == version, '关闭副本的正式执行版本变化')
    if source == SOURCE:
        require(wanted['queue'] == plan['positions']['首段待准入'], '首段演练错配')
    if wanted['stage_index'] in (1,2) and not preview_only:
        from probes import representative_writer
        wanted['writer_review']=WRITER
        representative_writer.pinned(ROOT,wanted)
    ticket = dict(source=source.name, tag=tag, checkpoint=digest_file(checkpoint(tag)), used_ns=used,
                  approval=APPROVAL, revision=revision(), selection=SELECTION, budget_format=2, support=SUPPORT,
                  preview_only=preview_only, implementation=version, transition=migration,
                  environments=transition.environments(ROOT)[0], **wanted)
    if wanted['stage_index'] == 2:
        ticket['time_extension'] = read(root/'time-extension.json')
        time_limit(ticket)
    return ticket


def isolate(ticket):
    require(ticket['preview_only'] is False and ticket['next'] and ticket['implementation']==implementation()
            and ticket['environments']==transition.environments(ROOT)[0], '不得以演练、空队列或变化的部署发车')
    source = ROOT/'runs'/ticket['source']
    ck = read(checkpoint(ticket['tag']))
    if source.name in interrupted.CASES:
        case=interrupted.CASES[source.name]
        require(ticket.get('pause_after')==1 and ticket['next']==case.RETRY
                and ticket.get('lp_retry')==case.RETRY,'LP 中断首次补测必须独立单车关段')
        if case is not interrupted.FIRST:
            require(ticket.get('lp_release')==interrupted.FIRST.require_vehicle_release(ck),'前次单车凭证不符')
    elif ck.get('interruptions'):
        require(ticket.get('lp_release')==interrupted.require_vehicle_release(ck),'单车独立核验未通过')
    proof = None
    if ck['implementation'] != ticket['implementation']:
        proof = transition.require_pinned(transition.describe(source, ck, ROOT))
    require(ticket['transition']==(digest(proof) if proof else None), '切段来源变化')
    before = protected()
    require(not before['services'], '检测到在用服务')
    check_copy_space(ROOT/'runs', *(ROOT/k for k in ('tools', 'adapter', 'maps', 'vehicle',
        'vendor/tad-python-sdk-1.0.0', 'runs/tad-sim/modules/P1_Planning',
        'runs/tad-sim/modules/C1_Control', 'release.json')))
    budget = Capacity(ROOT, ticket)
    status = budget.check('副本前', ticket['used_ns'], ticket['next'])
    print('副本前预算', json.dumps(status, ensure_ascii=False), flush=True)
    require(not status['stop'], status['stop'] or '预算异常')
    ticket['budget'] = budget.last
    out = Path(tempfile.mkdtemp(dir=ROOT/'runs', prefix='s-q11-'))
    print('本次隔离副本', out, flush=True)
    write(out/'before.json', before)
    work = stage(out)
    state = work/'runs/tad-sim'
    stage_files(state, ROOT.parent)
    configure(state, ROOT.parent)
    restore(ROOT/'runs'/ticket['source'], state, before)
    if source.name==motion.SOURCE:
        from campaign import Ledger
        require(ticket['motion_retry']==ticket['next']==ticket['full_plan_next']==4110,
                '必须优先复测 652')
        with Ledger(state).transaction() as db:
            motion.project(db)
    elif source.name in RECOVERY_CASES:
        from campaign import Ledger
        case,target,_=RECOVERY_CASES[source.name]
        field=RETRY_FIELDS.get(source.name,'lease_retry')
        require(ticket.get(field)==ticket['next']==ticket['full_plan_next']==target
                and {'lease_retry','motion_retry',*RETRY_FIELDS.values()}.intersection(ticket)=={field},
                '必须优先执行指定停派复测')
        with Ledger(state).transaction() as db:
            case.project(db)
    if proof:
        write(state/transition.NAME, proof)
    check_copy_space(state)
    check_history(state, EVIDENCE, preflight=True)
    require(revision(work) == ticket['revision'] and implementation(work)==ticket['implementation']
            and transition.environments(work)[0]==ticket['environments'], '调度器或正式副本变化')
    support(work)
    if ticket.get('writer_review'):
        from probes import representative_writer
        representative_writer.pinned(work,ticket)
    (out/'handoff').mkdir()
    for name in HELPERS:
        (out/'handoff'/(name+'.py')).write_bytes(helper(name).read_bytes())
        helper(name, out)
    marker = '"$python" tools/tad_sim/control.py'
    launcher = (ROOT/'start.sh').read_text()
    require(launcher.count(marker) == 1, '启动脚本')
    entry = 'PYTHONPATH="$root/tools/tad_sim:$PYTHONPATH" "$python" tools/tad_sim/probes/representative_server.py'
    (work/'start.sh').write_text(launcher.replace(marker, entry))
    ticket['out'] = out.name
    write(out/'prepare', ticket)
    return out


def launch(out):
    env = dict(os.environ, HOME=str(out/'home'), XDG_RUNTIME_DIR=str(out/'runtime'),
               TMPDIR=str(out/'tmp'), ROS_LOG_DIR=str(out/'ros'), ROS_DOMAIN_ID='71',
               ROS_LOCALHOST_ONLY='1', PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONPATH', None)
    with (out/'desktop.log').open('xb') as stream:
        return subprocess.Popen(['ionice', '-c', '2', '-n', '1', 'bash', './S/start.sh', '--debug-port', '8791'],
                                cwd=out, env=env, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)


def observe(out, launcher, processes, env):
    state = out/'S/runs/tad-sim'
    found = []
    for child in children(launcher.pid):
        try:
            found.append(coordinator(child, state))
        except (OSError, ValueError):
            continue
    pid, = found
    py = [sys.executable, '-B']
    setup = state/'modules/P1_Planning/install/local_setup.bash'
    ros = ['bash', '-c', 'source /opt/ros/humble/setup.bash && source "$1" && shift && exec "$@"',
           'review', setup]
    scripts = support(out/'S')
    commands = dict(pressure=[*py, PROBES/'formal_pressure.py', out, '--coordinator', str(pid),'--finish-active'],
                    native=[*py, scripts['native'], out, str(pid)],
                    audit=['nice', '-n', '16', 'ionice', '-c', '3', *py, PROBES/'formal_audit.py',
                           out, out/'verified', '--follow'],
                    post=[*ros, *py, scripts['post'], out, EVIDENCE])
    for name, argv in commands.items():
        with (out/(name+'.log')).open('xb') as stream:
            processes[name] = subprocess.Popen(argv, env=env, stdout=stream,
                                               stderr=subprocess.STDOUT, start_new_session=True)


def approve(out, ticket, env):
    # 旧核验器仍核对原计划最早未执行位置。代表集的下一车另行按新绑定核对。
    source = ROOT/'runs'/ticket['source']
    ck = read(checkpoint(ticket['tag']))
    support()
    support(out/'S')
    if ticket.get('writer_review'):
        from probes import representative_writer
        require(ticket['writer_review']==WRITER,'原地复核程序未锁定')
        representative_writer.pinned(ROOT,ticket)
        representative_writer.pinned(out/'S',ticket)
    from probes.representative_verify import verify
    checks = verify(out, source, ck, ticket['full_plan_next'])
    if (checks['repair_from'] is None and ticket['stage_index']==0 and ticket['transition'] is None
            and not ticket['new_rechecks']):
        subprocess.run([sys.executable, '-B', helper('verify_next', out), out, source, EVIDENCE,
                        ticket['tag'], str(ticket['full_plan_next'])], env=env, check=True)
    verify_replays(out, ck)
    check_source(source, ck)
    require(digest_file(checkpoint(ticket['tag'])) == ticket['checkpoint'] and
            read(out/'prepare') == ticket and revision(out/'S') == revision() == ticket['revision'],
            '预检版本变化')
    state = out/'S/runs/tad-sim'
    rows, candidates = approved(state)[:2]
    scope = allowed(rows, candidates, ticket['stage_index'])
    with ReadLedger(state).transaction() as db:
        stages.compare(stages.schedule(db, rows, candidates), ticket)
        queue = pending(db, scope)
        full = pending(db, scope, bound_only=False)
        if ticket['new_rechecks']:
            from representative_recheck import requests
            require(not full and not queue and requests(db,scope)==ticket['new_rechecks']
                    and checks['repair_from'] is None,'整组未触发补测前有优先任务或依据错配')
        else:
            require([v['slot'] for v in full] == ticket['queue'] and
                    (queue or full)[0]['slot'] == ticket['next'], '续采位置不符')
    status = report(out)
    require(status['last_event'] == '预检通过' and status['disk'] == '正常'
            and not status['active'] and not status['pause'], '启动状态变化')
    write(out/'deployment.json', dict(ticket=ticket, verified=len(ck['records']), status=status, checks=checks))

def heartbeat(out, processes, ticket):
    alive = [k for k, p in processes.items() if p.poll() is None]
    if set(alive)!=set(WATCHERS) and (out/'dispatch').exists():
        last = events(out)[-1]
        if last['event'] in ('暂停','本段结束','异常'):
            return
    require(set(alive) == set(WATCHERS), '旁路监测退出')
    write(out/'watch.tmp', dict(alive=alive, ticket=digest(ticket), ns=time.monotonic_ns()))
    os.replace(out/'watch.tmp', out/'watch.json')


def stalled(out, start):
    path = out/'S/runs/tad-sim/runs'/start['token']
    manifest = path/'manifest.json'
    try:
        if not manifest.exists():
            stamp = start['wall']
        else:
            from evidence_blocks import diagnostics_active
            if read(manifest)['status'] == 'recording':
                target = path/'sdk.blocks'
            elif diagnostics_active(path):
                target = path/'diagnostics.blocks'
            else:
                return False
            stamp = max(manifest.stat().st_mtime, target.stat().st_mtime if target.exists() else 0)
        return time.time()-stamp >= 120
    except (FileNotFoundError, json.JSONDecodeError):
        return False


def release(out, ticket, processes, env):
    try:
        approve(out,ticket,env)
        heartbeat(out,processes,ticket)
    except (ValueError,subprocess.CalledProcessError,RuntimeError):
        if (out/'pause').exists() and not (out/'dispatch').exists():
            return False
        raise
    if (out/'pause').exists():
        return False
    write(out/'dispatch',ticket)
    return True


def supervise(out, ticket, launcher, processes, env):
    start = time.monotonic()
    count = len(read(checkpoint(ticket['tag']))['records'])
    released = False
    while launcher.poll() is None:
        log = events(out)
        if log and log[-1]['event'] in ('暂停', '本段结束', '异常'):
            return
        if not released:
            if (out/'pause').exists():
                return
            require(time.monotonic()-start < 3600, '预检或旧档复核超时')
            if log and log[-1]['event'] == '预检通过':
                if not processes:
                    observe(out, launcher, processes, env)
                require(all(p.poll() is None for p in processes.values()), '监测未就绪')
                if len(list((out/'verified').glob('replay-*.json'))) == count:
                    released = release(out,ticket,processes,env)
                    if not released:
                        return
        else:
            if log[-1]['event'] == '开始' and stalled(out, log[-1]):
                request_pause(out,'录制无进展')
                raise RuntimeError('录制无进展，保留当前车和写锁')
            if log[-1]['event']=='回读' and time.time()-log[-1]['wall']>=600:
                request_pause(out,'归档超时')
                raise RuntimeError('归档等待超过十分钟，保留当前车和写锁')
            if shutil.disk_usage(out).free < 51*GIB:
                request_pause(out,'控制器检测余量不足')
            heartbeat(out, processes, ticket)
        time.sleep(1)
    raise RuntimeError('本机服务提前退出')


def audit_stopped(pgid):
    # 监测器按独立会话启动。只检查其专属进程组，不给仿真进程发送退出信号。
    for _ in range(100):
        try:
            os.killpg(pgid,0)
        except ProcessLookupError:
            return True
        time.sleep(.1)
    return False


def close(out, launcher, processes):
    # 只在服务已报告停止派发后退出，绝不按超时杀死正在写盘的车。
    request_pause(out,'控制器收尾')
    while launcher.poll() is None:
        log = events(out)
        if log and log[-1]['event'] in ('暂停', '本段结束', '异常'):
            break
        if not (out/'dispatch').exists():
            break
        time.sleep(1)
    healthy = True
    for name,p in processes.items():
        try:
            healthy &= p.wait(timeout=420) == 0
        except subprocess.TimeoutExpired:
            healthy = False
            p.terminate()
            p.wait(timeout=30)
        if name=='audit':
            healthy &= audit_stopped(p.pid)
    if launcher.poll() is None:
        launcher.terminate()
        launcher.wait(timeout=60)
    from pilot_stage import check
    for _ in range(30):
        if not protected()['services']:
            break
        time.sleep(1)
    check(out)
    require(healthy, '监测或归档核验未完成')


def verify_review_order(out, ticket, log, evidence):
    """暂停时允许末车在停派后完成独立复核。后续准入检查前必须已核完上车。"""
    from probes.representative_post import receipt
    waiting = ready = None
    phase = None
    for entry in log:
        kind = entry['event']
        if kind in ('派发预算','发车写盘检查','写盘超限待复核','写盘原地复核','开始'):
            require(waiting is None, '前车尚未复核就准备派发')
        if kind=='开始':
            waiting = entry['slot'],entry['token']
            ready = None
            phase = '回读'
        if kind=='回读':
            require(phase==kind and waiting==(entry['slot'],entry['token']) and entry['audit']=='verified',
                    '前车回读身份或时序错误')
            phase = '归档对账'
        if kind=='归档对账':
            require(phase==kind and entry['result']['completed']==1, '前车归档时序错误')
            phase = '拒控留档' if entry['result']['warning'] else '等待前车复核'
        if kind in ('拒控留档','复核后复测'):
            require(phase==kind and waiting[0]==entry['slot'], '前车拒控复核时序错误')
            phase = '复核后复测' if kind=='拒控留档' else '等待前车复核'
        if kind=='等待前车复核':
            require(phase==kind and waiting==(entry['slot'],entry['token']) and not ready, '复核顺序错误')
            proof = read(out/'timing'/f"{entry['slot']}.ready")
            require(proof==receipt(out,evidence,ticket,*waiting), '前车就绪凭证与档案不符')
            ready = digest(proof)
            phase = '前车复核完成'
        if kind=='前车复核完成':
            require(phase==kind and waiting==(entry['slot'],entry['token']) and ready and entry['proof']==ready,
                    '复核完成记录错配')
            phase = waiting = ready = None
    require(waiting is None or ready and log[-1]['event']=='暂停', '未复核车次')


def seal(out, ticket, env):
    from formal_checkpoint import collect
    log = events(out)
    if not (out/'dispatch').exists():
        require(not any(e['event'] in ('异常', '开始') for e in log), '预检失败')
        Capacity(ROOT, ticket, out).check('收尾', ticket['used_ns'], ticket['next'], stop='准入前暂停')
        print('准入前已暂停，未派车，保留上次关闭断点。')
        return
    used,recovery=account(out,ticket,history(ROOT/'runs/Q28-R1-budget.jsonl',True),log,closing=True)
    interruption=None
    if out.name==INTERRUPTED:
        interruption,recovery=recovery,None
    if not recovery:
        verify_review_order(out,ticket,log,EVIDENCE)
    case=interrupted.CASES.get(out.name)
    prefix=case is not None
    subprocess.run([sys.executable, '-B', helper('check_receipts', out), EVIDENCE,
                    *([] if prefix else ['--full'])],env=env,check=True)
    if prefix:
        require([e['slot'] for e in log if e['event']=='前车复核完成']==list(case.ORDER[:-1])
                and all(digest_file(EVIDENCE/f'position-{n}.json')==digest_file(out/f'verified/position-{n}.json')
                        for n in case.ORDER[:-1]),'中断前的完整实录未全部验收')
    ck = collect(out)
    prior = read(checkpoint(ticket['tag']))
    starts = {e['slot']: e['token'] for e in log if e['event'] == '开始'}
    missing=ck.get('interruptions',[])
    require(missing==prior.get('interruptions',[])+([case.marker()] if prefix else [])
            and len(ck['records']) == len(prior['records']) + len(starts)-int(prefix)
            and starts == {r['slot']: r['token'] for r in ck['records']+missing if r['source'] == out.name},
            '新增封存与派车记录不符')
    for n, token in starts.items():
        for folder in ('pressure', 'native-waits'):
            rec = read(out/folder/f'{n}-{token}.json')
            require(rec['token'] == token and rec['slot'] == n and rec['samples'], '监测记录不全')
    incidents = {e['slot'] for e in log if e['event'] == '拒控留档'}
    if incidents:
        from formal_archive import Catalog
        from formal_safety import check_run
        state = out/'S/runs/tad-sim'
        catalog = Catalog(state, ROOT)
        rows, candidates, _, _ = approved(state)
        by_cid = {digest(r): r for r in rows}
        for n in sorted(incidents):
            token = starts[n]
            entry = catalog.entries[token]
            result = check_run(catalog.recorded_run(token), by_cid[entry['campaign']['cid']], candidates, entry)
            if out.name in RECOVERY_CASES and n==recovery['slot']:
                require(digest(result)==RECOVERY_CASES[out.name][0].SAFETY
                        and result==read(EVIDENCE/f'safety-{n}.json'),f'{n} 独立安全复算不符')
            else:
                if interruption:
                    require(digest(result)==INTERRUPT_SAFETY[n],f'{n} 中断前安全区间复算变化')
                write(EVIDENCE/f'safety-{n}.json', result)
            require(not result['violations'] and not result['unresolved'], '拒控安全证据待判')
    check_source(out, ck)
    after = schedule(out)
    summary = dict(source=out.name, reason=log[-1].get('reason'), coverage=coverage(out),
                   sealed=len(starts), used_seconds=used/1e9, next=after['next'],
                   stage_index=ticket['stage_index'], next_stage=after['stage_index'],
                   remaining_available=len(after['available_originals']),
                   waiting_for_integration=after['waiting_for_integration'], deferred=3363)
    if prefix:
        summary.update(sealed=len(starts)-1,interrupted=1)
    require(summary['coverage']['selected']['executed']==after['selected_executed'],
            '选样实跑与未执行清单不一致')
    if interruption:
        ck['writer_interruption']=summary['writer_interruption']=interruption
        summary['reason']=INTERRUPT_REASON
        summary['pause_request']=read(out/'pause-request.json')
        check_interrupted_stage(ck,summary,after,interruption)
    elif recovery and out.name in RETRY_FIELDS:
        case=RECOVERY_CASES[out.name][0]
        case.check_queue(ticket,after,starts,len(ck['records']))
        ck['recovery']=summary['recovery']=recovery
        ck['next_stage_digest']=digest(after)
        summary['reason']=('4238 LD 接收仿真钟与空目标源戳相差一步。保留原判，下一副本优先关联复测'
                           if case is ld else case.REASON)
        summary['pause_request']=read(out/'pause-request.json')
    elif recovery and out.name in renewal.CASES:
        case=renewal.CASES[out.name]
        require(len(ck['records'])==case.records and starts==case.STARTS
                and after['next']==after['full_plan_next']==after['queue'][0]==case.retry
                and after['stage_index']==(2 if case in (renewal.DOCK,renewal.DOCK_PERMIT) else 1)
                and len(after['pending_originals'])==case.pending
                and len(after['available_originals'])==case.available,'续租补封后待执行队列不符')
        if case is renewal.DOCK:
            require(after['queue']==[4227,*ticket['queue'][1:],*range(4220,4227)]
                    and ticket['stage_index']==2 and not after['new_rechecks'],
                    '3501 月台补测须独立于已有的七次诊断')
        if case is renewal.DOCK_PERMIT:
            require(ticket['stage_index']==2 and ticket.get('lease_retry')==4227
                    and list(starts)==[4227,*range(4220,4227),3517,3518]
                    and after['queue']==[4228,*ticket['queue'][3:-7]] and after['queue'][1]==3519
                    and not after['new_rechecks'],'3518 补测与上次独立诊断顺序不符')
        ck['recovery']=summary['recovery']=recovery
        ck['next_stage_digest']=digest(after)
        reason='两段同任务授权超时，首次恢复接收制动时停稳，第二段保持静止' if case.slot==2740 else '同任务授权超时，全制动至静止后恢复'
        if case is renewal.DOCK:
            reason='两段同任务授权超时，首次全制动至静止，第二段保持静止，均在接受制动后恢复驱动'
        if case is renewal.DOCK_PERMIT:
            reason='两段同任务授权超时，首次制动后恢复驱动，第二段恢复接收制动后一直静止。保留规划故障'
        summary['reason']=f'{case.slot} {reason}。保留原判，下一副本优先关联复测'
        summary['pause_request']=read(out/'pause-request.json')
    elif recovery and out.name==lease.SOURCE:
        require(len(ck['records'])==239 and starts=={4117:lease.PRIOR,973:lease.TOKEN}
                and after['next']==after['full_plan_next']==after['queue'][0]==4121
                and after['stage_index']==1 and len(after['pending_originals'])==101,
                '973 补封后待执行队列不符')
        ck['recovery']=summary['recovery']=recovery
        ck['next_stage_digest']=digest(after)
        summary['reason']='973 授权超时，静止末段未恢复。原判已保留，下一副本优先关联复测'
        summary['pause_request']=read(out/'pause-request.json')
    elif recovery:
        require(len(ck['records'])==225 and starts=={652:motion.TOKEN}
                and after['next']==after['full_plan_next']==after['queue'][0]==4110
                and after['stage_index']==1 and len(after['pending_originals'])==104,
                '652 补封后待执行队列不符')
        ck['recovery']=summary['recovery']=recovery
        ck['next_stage_digest']=digest(after)
        summary['reason']='652 运动审计异常，已保留原判并补封，下一副本优先关联复测'
    if log[-1]['event']=='暂停':
        cause=out/'pause-request.json'
        summary['pause_request']=read(cause) if cause.is_file() else dict(origin='外部暂停文件，来源未记录')
    budget = Capacity(ROOT, ticket, out)
    recovered_head=RECOVERY_CASES[out.name][0].HEAD if out.name in RECOVERY_CASES else motion.HEAD
    if out.name==wait_case.REPEAT.SOURCE:
        recovered_head=wait_case.REPEAT.CAPACITY_HEAD
    elif out.name==wait_case.TERMINAL.SOURCE:
        recovered_head=wait_case.TERMINAL.CAPACITY_HEAD
    tail=interruption['budget'] if interruption else recovered_head if recovery else log[-1]['budget']
    require(budget.last==tail,'收尾预算尾记录变化')
    write(out/'next-stage.json',after)
    summary['budget'] = budget.check('收尾', used, summary['next'], stop=summary['reason'])
    require(summary['budget']['completed']==len(ck['records'])+len(missing)-181, '预算和封存不符')
    ck['representative'] = dict(ticket=digest(ticket), used_ns=used, budget=budget.last)
    write(out/'summary.json', summary)
    write(checkpoint('R1-'+out.name), ck)
    print(json.dumps(summary, ensure_ascii=False))


def boot_clock():
    """跨开机只查先后次序，单车时长始终来自本次开机的单调时钟。"""
    boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    boot_wall, = [int(line.split()[1]) for line in Path('/proc/stat').read_text().splitlines()
                  if line.startswith('btime ')]
    require(str(UUID(boot_id)) == boot_id and 0 < boot_wall <= time.time(), '开机时钟来源不符')
    return dict(id=boot_id, wall=boot_wall)


def run(pause_after=None, stage=0):
    require(__debug__ and Path.cwd() == ROOT.parent and ROOT == S, '请在工程根目录启用完整校验')
    with (ROOT/'runs/Q28-R1.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ticket = prepare(launch=True)
        require(ticket['next'] and type(stage) is int and ticket['stage_index']==stage,
                '没有可派车位置或未选择当前段')
        ticket['boot'] = boot_clock()
        if pause_after is not None:
            require(pause_after > 0, '暂停次数须为正')
            ticket['pause_after'] = pause_after
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(IMPORTS), PYTHONDONTWRITEBYTECODE='1')
        env.pop('PYTHONOPTIMIZE', None)
        out = isolate(ticket)
        processes = {}
        def pause(signum,_):
            request_pause(out,signal.Signals(signum).name)
        old = {s: signal.signal(s, pause) for s in (signal.SIGINT, signal.SIGTERM)}
        launcher = launch(out)
        try:
            supervise(out, ticket, launcher, processes, env)
        except Exception as exc:
            request_pause(out,'控制器异常')
            log = events(out)
            stop = dict(error=str(exc), last=log[-1:] or [], source=out.name,
                        action='停止新派发，等待在途运行退出，不删除锁定档案')
            print(json.dumps(stop,ensure_ascii=False),file=sys.stderr,flush=True)
            write(out/'stop-request.json',stop)
            raise
        finally:
            close(out, launcher, processes)
            for s, handler in old.items():
                signal.signal(s, handler)
        seal(out, ticket, env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['preview', 'export', 'review-writer', *COMMANDS], nargs='?', default='preview')
    parser.add_argument('--hold', help='只能复核当前停派，格式为隔离副本名/本次停派随机号')
    parser.add_argument('--pause-after', type=int, help='本次完成指定次数归档后正常暂停，含追加运行')
    args = parser.parse_args()
    if args.action=='review-writer':
        import re
        from probes import representative_writer as writer
        require(__debug__ and Path.cwd()==ROOT.parent and ROOT==S and args.pause_after is None
                and re.fullmatch('s-q11-[a-z0-9_]{8}/[0-9a-f]{32}',args.hold or ''),
                '复核须在工程根目录指定完整的本次停派标识')
        name,nonce=args.hold.split('/')
        out=ROOT/'runs'/name
        require(out.resolve(strict=True)==out and new_copies(ROOT)[-1]==out,'不是当前唯一副本')
        writer.pinned(ROOT,dict(writer_review=WRITER))
        print(json.dumps(writer.operator(out,nonce,EVIDENCE,sys.modules[__name__]),ensure_ascii=False))
        return
    require(args.hold is None,'只能将 --hold 用于原地复核')
    if args.action in COMMANDS:
        run(args.pause_after, COMMANDS.index(args.action))
    elif args.action == 'export':
        print(export(CHANGE/'representative'))
    else:
        data = prepare()
        data['budget'] = Capacity(ROOT,data).check('预览', data['used_ns'], data['next'], save=False)
        limit = time_limit(data if data['next'] else read(ROOT/'runs'/data['source']/'prepare'))
        data.update(time_limit_ns=limit, remaining_seconds=max(0, limit-data['used_ns'])/1e9,
                    deferred=3363, mode='只读演练',
                    coverage=coverage(ROOT/'runs'/data['source']))
        print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
