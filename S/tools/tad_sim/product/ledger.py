"""Join the assessment and playback index without changing recorded evidence."""

from collections import Counter

from .conditions import status
from .contract import stamp, token

BINDINGS = ('run_id', 'case_id', 'repeat', 'slot', 'condition_hash')


def record(entry):
    """Annotate a copy. A changed experiment may still be replayed."""
    snapshot = entry['snapshot']
    meta = snapshot['p2_product']
    issue = status(meta)
    if not issue and meta.get('controller_version') != 'C1.0.0':
        issue = '控制器版本与冻结条件不符'
    if not issue and (not meta.get('ego') or entry.get('ego') != meta['ego']):
        issue = '主车身份缺证或不符'
    if not issue and (not snapshot.get('bundle_id') or
                      meta.get('bundle_id', snapshot['bundle_id']) != snapshot['bundle_id']):
        issue = '业务地图版本缺证或不符'
    return dict(entry, condition_issue=issue, engineering=meta.get('acceptance') is not True)


def interruption(catalog, row):
    """Identify a stopped dispatch separately from its unchanged assessment verdict.

    Absence of manifest.json alone proves neither an interruption nor its cause.
    """
    if (row.get('complete') is not False or not token(row.get('run_id')) or
            row.get('scope_issue') or row.get('verdict') != '无完整录制' or
            getattr(catalog, 'freeze', {}).get('acceptance') is not True):
        return row
    try:
        return dispatch_gap(catalog, row)
    except (AttributeError, KeyError, TypeError, ValueError, OSError, IndexError):
        return row


def dispatch_gap(catalog, row):
    import hashlib
    import json
    from .archive import identity
    from .contract import ensure

    root = catalog.state
    key = row['run_id']
    session = root/'sessions'/key
    paths = {}
    for name in ('freeze.json','dispatch.jsonl','active.json','assessment.json','progress.log',
                 'interval.json','control-stop.json','control-reset.json','dispatch-deadlines.json'):
        parent = session if name.startswith(('interval.', 'control-', 'dispatch-')) else root
        paths[name] = parent/name
    ensure(all(p.resolve(strict=True)==p for p in paths.values()), '派发证据目录被替换')
    before = {k:identity(p) for k,p in paths.items()}
    blobs = {k:p.read_bytes() for k,p in paths.items()}
    digest = {k:hashlib.sha256(v).hexdigest() for k,v in blobs.items()}
    def read(name):
        return json.loads(blobs[name])
    ensure('token' in read('active.json') and read('active.json')['token'] is None and
           not (root/'runs'/key/'manifest.json').exists(), '不能将活动或已有清单的运行标作启动中断')
    report = read('assessment.json')
    ensure(report['campaign']==root.name and report['acceptance'] is True and
           report['freeze_sha256']==catalog.header_hash==digest['freeze.json'] and
           report['dispatch_sha256']==digest['dispatch.jsonl'] and
           report['source']['planning']==catalog.freeze['versions']['planning'] and
           report['source']['control']==catalog.freeze['versions']['control'], '批次或派发未匹配')
    dispatch = [json.loads(x) for x in blobs['dispatch.jsonl'].splitlines()]
    request = dispatch[-1]
    ensure(request==dict(slot=row['slot'],cid=row['condition_hash'],repeat=row['repeat'],
                         case_id=row['case_id'],run_id=key) and
           dispatch.count(request)==1, '非最后一次有效派发')
    original, = [r for r in report['runs'] if r['run_id']==key]
    ensure(original['complete'] is False and original['passed'] is False and
           original['verdict']=='缺证' and original['focus_ms'] is None and
           original['candidate']==catalog.freeze['versions']['planning']['build_sha256'] and
           all(original[k]==request[k] for k in request), '中断与原评估不符')
    interval, = [r for r in report['host']['intervals'] if r['run_id']==key]
    window = read('interval.json')
    ensure(window['end_ns']>=window['start_ns'] and
           all(window[k]==interval[k] for k in ('start_ns','end_ns')), '运行区间未匹配')
    reset,stop,deadline=read('control-reset.json'),read('control-stop.json'),read('dispatch-deadlines.json')
    ensure(reset['token']==deadline['token']==key and reset['pid']==stop['pid'] and
           stop['steps']==stop['ros_requests']==0 and stop['first_sdk_ms'] is None and
           stop['last_sdk_ms'] is None and deadline['steps']==[], '不能证明启动阶段中断')
    log = blobs['progress.log'].decode().splitlines()
    starts = [s for s in log if s.startswith('START ')]
    ensure(starts==['START '+repr(d) for d in dispatch], '进度日志与派发次序不符')
    tail = log[log.index(starts[-1])+1:]
    ensure(not any(s.startswith('END ') for s in tail) and
           tail[-1].startswith('OSError: 正式录制写入失败') and
           tail[-1].endswith('协调器结束时缺少 SDK 录制清单'), '无法确认 SDK 清单缺失')
    error, = [s for s in tail if s.startswith('ValueError: TAD Sim run 调度失败')]
    ensure(before=={k:identity(p) for k,p in paths.items()}, '派发证据在核验时改变')
    proof=dict(run_id=key,slot=row['slot'],status='interrupted',stage='startup',
               source='progress.log',error=error,writer=tail[-1],control_steps=stop['steps'],
               original=original,sha256=digest)
    return dict(row,verdict=original['verdict'],status='录制中断',interruption=proof,
                reason='派发后启动中断，缺少 SDK 录制清单。'+original['reason']+' · '+error)


def scoped_rows(catalog, *, report=False):
    """Preserve the frozen layer. Supplementary inputs can share a Q28 slot and CID."""
    freeze = getattr(catalog, 'freeze', {}) or {}
    cases = {c['slot']:c for c in freeze.get('cases', ())}
    for item, raw in catalog.rows():
        meta = raw['snapshot']['p2_product'] if raw else {}
        case = cases.get(item['slot'])
        layer = case.get('layer') if case else meta.get('layer')
        extra = case.get('supplement') if case else None
        row = dict(item, layer=layer, supplement=extra)
        if case and (case['case_id'] != item['case_id'] or case['cid'] != item['condition_hash'] or
                     case['rep'] != item['repeat'] or raw and meta.get('layer') != layer or
                     layer not in ('核心','能力缺口','扩展','新增') or
                     (layer == '新增') != bool(extra) or freeze.get('supplement') != extra):
            row['scope_issue'] = '冻结范围、条件或新增专项版本不符'
        if (report and raw and row.get('complete') and row.get('evidence',{}).get('archive')
                and 'rejections' not in row):
            from .archive import refusal_proof
            row = refusal_proof(catalog.get(row['run_id']), row)
        # The native player paints its first frame from the playlist. The later
        # marker scan is asynchronous and cannot supply launch identity in time.
        if raw:
            raw = dict(raw)
            raw.pop('restart_review', None)
            raw.pop('drive_review', None)
            raw.pop('queue_review', None)
            raw.pop('sequence_review', None)
            raw.pop('follow_review', None)
            if getattr(catalog, 'diagnostics', False) is True:
                from .restart_review import eligible as restart
                if restart(case,row):
                    raw['restart_review']=True
                    row['evidence']['review']['case_sha256']=case['case_sha256']
                from .drive_review import eligible as drive
                if drive(case,row):
                    raw['drive_review']=True
                    row['evidence']['review']['case_sha256']=case['case_sha256']
                from .queue_review import eligible as queue
                if queue(case,row):
                    raw['queue_review']=True
                    row['evidence']['review']['case_sha256']=case['case_sha256']
                from .sequence_review import eligible as sequence
                if sequence(case,row):
                    raw['sequence_review']=True
                    row['evidence']['review']['case_sha256']=case['case_sha256']
                from .follow_review import eligible
                if eligible(case, row):
                    raw['follow_review'] = True
                    row['evidence']['review']['case_sha256'] = case['case_sha256']
            raw.pop('speed_profile', None)
            raw.pop('speed_review', None)
            if case and 'speed_exercise' in case and not row.get('scope_issue'):
                from p2_product.speed_exercise import enabled
                exercise = enabled(case, freeze.get('acceptance'), freeze.get('interactive'), len(cases))
                raw['speed_profile'] = exercise['profile']
                if (getattr(catalog, 'diagnostics', False) is True and row.get('recomputed') is True
                        and row.get('complete') is True and row.get('passed') is False
                        and row.get('evidence', {}).get('review', {}).get('case_sha256') == case['case_sha256']):
                    raw['speed_review'] = True
        yield interruption(catalog, row) if report and not raw else row, raw


def assessment(items):
    """Do not turn a missing, repeated or mismatched record into a success."""
    items = list(items)
    count = Counter(r.get('run_id') for r, _ in items if token(r.get('run_id')))
    result = []
    for item, raw in items:
        row = dict(item)
        row.setdefault('at_ms', row.get('focus_ms'))
        identity = row.get('run_id')
        if raw:
            entry = record(raw)
            meta = entry['snapshot']['p2_product']
            row.update(condition_issue=entry['condition_issue'], engineering=entry['engineering'])
        issue = row.get('scope_issue')
        if row.get('complete') is True:
            if not token(identity) or not raw:
                issue = '缺少可核验的运行号或目录'
            elif count[identity] != 1:
                issue = '报告中运行编号重复'
            elif entry.get('status') != 'complete' or meta.get('complete') is not True:
                issue = '录制目录未确认完整'
            else:
                for k in BINDINGS:
                    value = entry.get(k) if k == 'run_id' else meta.get(k)
                    if value is None or type(value) is not type(row.get(k)) or value != row[k]:
                        issue = '报告与录制字段不符 · '+k
                        break
        if issue:
            row['original'] = item
            row.update(complete=False, reason=issue, verdict='缺证')
        elif row.get('condition_issue'):
            row['original'] = item
            row.update(verdict='不可比 · '+str(item.get('verdict') or '未判定'),
                       reason=row['condition_issue']+' · '+(item.get('reason') or '详见原始记录'))
        result.append(row)
    return result


def playlist(items):
    """Resolve both doors from one catalog snapshot. Never publish a stale focus."""
    pairs = list(items)
    for row, (_, raw) in zip(assessment(pairs), pairs):
        if not raw:
            continue
        entry = record(raw)
        entry.pop('report_focus', None)
        entry.pop('review_result', None)
        at = row.get('at_ms')
        first, last = entry.get('first_ms'), entry.get('last_ms')
        if (row.get('complete') is True and not row.get('condition_issue') and stamp(at) and at % 50 == 0
                and all(type(t) in (int, float) and t == t // 1 and 0 <= t < 2**53 for t in (first, last))
                and first <= at <= last and (at - first) % 50 == 0):
            entry['report_focus'] = {k: row[k] for k in (*BINDINGS, 'at_ms')}
            if (entry.get('engineering') is True and row.get('recomputed') is True and row.get('passed') is False
                    and row.get('evidence',{}).get('review',{}).get('mode') == 'engineering-only'
                    and not row.get('receipt_issue') and row.get('verdict') in (
                        '工程实录 · 缺证', '工程实录 · 失败', '工程实录 · 安全违规', '工程实录 · 未触发', '工程实录 · 符合')):
                entry['review_result'] = dict(entry['report_focus'], verdict=row['verdict'], passed=False)
            if ('report_result' not in entry and row.get('passed') is False and
                    row.get('evidence',{}).get('archive') and not row.get('engineering')):
                entry['report_result'] = {k:row.get(k) for k in
                    ('run_id','slot','safety','verdict','reason','passed','at_ms')}
        else:
            entry.pop('report_result', None)
        yield entry
