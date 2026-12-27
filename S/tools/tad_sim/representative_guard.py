"""对已审定计划再加一层只减不增的派车约束。离线演练与隔离服务共用。"""
import json
import shutil
import time

from formal import APPROVAL, BATCH, GIB, digest, require
from representative import ROOT, read
from release_store import digest_file

HOUR_NS = 3600 * 10**9
BUDGET = 24 * HOUR_NS
# 只针对 2026-12-26 确认的 Q28-R1 第三段。早期票据、其他阶段仍按原时限。
TIME_APPROVAL = 'e161d46e223f0812edd39587fd980296ed7a5e23c729b74c20fe75db78cca208'
WATCHERS = ('pressure', 'native', 'audit', 'post')
SCRIPTS = ('representative.py', 'representative_guard.py', 'representative_budget.py', 'probes/representative_server.py',
           'probes/representative_run.py', 'probes/formal_audit.py', 'probes/formal_pressure.py')


def revision(root=ROOT):
    return digest({k: digest_file(root / 'tools/tad_sim' / k) for k in SCRIPTS})


def request_pause(out, origin):
    """停派标记优先，保留首次请求的时间和入口。外部创建的标记不补签。"""
    try:
        (out/'pause').touch(exist_ok=False)
    except FileExistsError:
        return
    with (out/'pause-request.json').open('x') as f:
        json.dump(dict(origin=origin,ns=time.monotonic_ns(),wall=time.time()),f,ensure_ascii=False)


def allowed(rows, candidates, stage=0):
    from representative_stages import available
    return available(rows, candidates, stage)


def verify_slot(row, scope, originals, link=None):
    cid, n, rep = row['cid'], row['slot'], row['rep']
    require(cid in scope and row['batch'] == BATCH and row['side'] == 0, '未选或未接入')
    group = scope[cid]
    first = group['first']
    if row['kind'] == 'original':
        require(n in group['slots'] and rep == n-first+1, '原始位置或重复号错配')
    elif row['kind'] == 'diagnostic':
        require(n > 4026 and 1 <= rep <= 7 and len(originals) == 3
                and all(v and v['executed'] for v in originals)
                and len({v['algorithm'] for v in originals}) > 1, '无诊断依据')
    else:
        require(row['kind'] == 'retest' and n > 4026 and link and link['cid'] == cid
                and rep >= 1 and link['side'] == 0 and link['result']
                and json.loads(link['result']).get('halt'), '无关联复测依据')


def pending(db, scope, *, bound_only=True):
    require(not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(), '有未决尝试')
    bound = {t[0] for t in db.execute('SELECT cid FROM formal_scenes WHERE batch=?', (BATCH,))}
    todo = []
    for row in db.execute('SELECT * FROM slots WHERE result IS NULL ORDER BY slot'):
        if row['cid'] not in bound:
            if bound_only or row['cid'] not in scope:
                continue
        originals, link = [], None
        if row['kind'] == 'diagnostic':
            originals = [json.loads(v[0] or 'null') for v in db.execute(
                "SELECT result FROM slots WHERE cid=? AND kind='original' ORDER BY rep", (row['cid'],))]
        if row['kind'] == 'retest':
            link = db.execute("""SELECT s.* FROM formal_repairs f JOIN slots s ON f.original=s.slot
                JOIN retests t ON t.slot=f.retry AND t.original=f.original WHERE f.retry=?""", (row['slot'],)).fetchone()
            if link is None:
                from representative_recheck import check_link
                require(row['batch']==BATCH and row['side']==0,'补测批次不符')
                check_link(db,row['slot'],scope)
                todo.append(dict(row))
                continue
        verify_slot(row, scope, originals, link)
        todo.append(dict(row))
    # 和 Ledger._next 使用同一停派链。普通补测按位置排，不可挡在修复目标之前。
    from campaign import Ledger
    target = Ledger._repair_target(db,BATCH)
    if target is not None:
        require(any(r['slot']==target and r['cid'] in bound for r in todo),'停派复测未绑定或不在本段')
        todo.sort(key=lambda r: (r['slot'] != target,r['slot']))
    return todo


def verify_job(job, expected):
    require(not job['recover'] and job['stage'] == 'formal' and job['recording'] == 'locked'
            and job['rules']['scope'] == APPROVAL and digest(job['data']) == job['cid']
            and all(job[k] == expected[k] for k in ('slot', 'batch', 'cid', 'kind', 'side', 'rep')),
            '派车与核准位置不符')


def time_limit(ticket=None):
    """新票据携带完整授权。锁定申请当时的选样、已接入条件和未接入清单。"""
    if ticket is None or 'time_extension' not in ticket:
        return BUDGET
    grant = ticket['time_extension']
    require(digest(grant) == TIME_APPROVAL and grant['batch'] == BATCH
            and ticket.get('approval') == APPROVAL and ticket.get('preview_only') is False
            and type(ticket.get('stage_index')) is int and ticket['stage_index'] == grant['stage_index']
            and ticket.get('selection') == grant['selection']
            and digest(ticket.get('scope')) == grant['scope_digest']
            and digest(ticket.get('blocked')) == grant['blocked_digest']
            and type(ticket.get('used_ns')) is int and ticket['used_ns'] >= grant['anchor']['used_ns'],
            '追加采集时限的授权、选样范围或累计用时不符')
    return grant['total_hours'] * HOUR_NS


def time_stop(used, ticket=None):
    require(type(used) is int and used >= 0, '预算记录')
    limit = time_limit(ticket)
    if used >= limit:
        return f'累计采集已到 {limit // HOUR_NS} 小时'


def reason(used, paused, free, healthy, *, ticket=None):
    stop = time_stop(used, ticket)
    if not healthy:
        raise RuntimeError('监测中断，停止派车')
    if paused:
        return '收到暂停'
    if stop:
        return stop
    if free < 51*GIB:
        return '空间不足'


def permit(out, ticket, used):
    require(read(out / 'dispatch') == ticket, '派发凭证变化')
    if (out / 'pause').exists():
        return '收到暂停'
    pulse = read(out / 'watch.json')
    ok = (pulse['ticket'] == digest(ticket) and 0 <= time.monotonic_ns()-pulse['ns'] < 15*10**9
          and sorted(pulse['alive']) == sorted(WATCHERS))
    return reason(used, (out / 'pause').exists(), shutil.disk_usage(out).free, ok, ticket=ticket)


def events(out):
    path = out / 'progress.jsonl'
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True) if line.endswith(b'\n')]


def usage(log, previous):
    # 只累计从开始到封存对账的单调时钟，暂停和重新预检不扣时。
    active = None
    total = previous
    incident = sealed = receipt = None
    for entry in log:
        if entry['event'] == '开始':
            require(active is None and incident is None, '重复起车或异常未复核')
            active = entry
        if entry['event'] == '归档对账':
            require(active is not None and entry['ns'] > active['ns'] and
                    entry['result']['completed'] == 1, '未完整归档')
            if entry['result']['warning']:
                require('运动中拒控或任务错配' in entry['result']['warning'], '未完整归档')
                incident = active['slot']
                receipt = entry['ns']
            total += entry['ns'] - active['ns']
            active = None
        if entry['event'] == '拒控留档':
            require(incident == entry['slot'] and sealed is None and receipt is not None
                    and entry['ns'] > receipt, '拒控位置错配')
            total += entry['ns'] - receipt
            sealed = incident
        if entry['event'] == '复核后复测':
            require(incident is not None and sealed == incident == entry['slot']
                    and entry['retry'] > 4107, '未复核的拒控')
            incident = sealed = receipt = None
    require(active is None and incident is None, '未完成的运行')
    return total
