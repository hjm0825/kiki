"""只读准入依据。HTTP 请求不能提交通过结论、试跑结果或审定门限。"""
from collections import Counter
import hashlib
import json
import math

from ego_config import INITIAL
from module_binding import digest

CHECKS = ('地图与场景','主车配置','感知输入','算法交互','事件执行','数据录制','历史回放')
COUNTS = {f'S{i:02}': n for i,n in enumerate([90,121,390,457,68,47,53,48,68],1)}
DIMENSIONS = ('安全性','任务能力','决策合理性','通行效率','运动平顺性','系统性能')
# 只定义 Q28.5 的必审口径。此处没有门限值或波动默认值。
METRICS = {
    key:(DIMENSIONS[group],unit,'higher' if key in ('clearance','completion','recovery','mean_speed') else 'lower')
    for group,units in enumerate((
        {'次':'collision boundary unauthorized wrong_restart','m':'clearance'},
        {'%':'completion recovery','m':'arrival_error'},
        {'ms':'response','次':'invalid_stop switches wrong_decision'},
        {'s':'duration wait','m/s':'mean_speed','m':'detour'},
        {'m/s²':'accel lat_acc','m/s³':'jerk','1/m':'curvature_change','°':'steer_jitter'},
        {'ms':'planning.mean planning.p95 planning.p99 planning.max control.mean control.p95 control.p99 control.max',
         '%':'planning.timeout control.timeout cpu_pct','MiB':'rss_mib'}
    )) for unit,keys in units.items() for key in keys.split()
}


def valid_rule(rule):
    return (isinstance(rule,dict) and rule.get('direction') in ('higher','lower') and rule.get('unit')
            and all(type(rule.get(k)) in (int,float) and math.isfinite(rule[k])
                    for k in ('limit','tolerance')) and rule['tolerance'] >= 0 and rule['limit'] >= 0)


def rule_issues(items):
    if not isinstance(items,dict):
        return ['缺门限清单']
    issues=[]
    for key,spec in METRICS.items():
        item=items.get(key)
        if (not valid_rule(item) or tuple(item.get(k) for k in ('dimension','unit','direction'))!=spec
                or (spec[:2]==(DIMENSIONS[0],'次') and (item['limit'] or item['tolerance']))
                or (spec[1]=='%' and key!='cpu_pct' and item['limit']>100)):
            issues.append('门限、口径或波动缺失或无效·'+key)
    if items.keys()-METRICS.keys():
        issues.append('未登记的门限指标')
    return issues


def platform_issues(evidence, verify):
    issues = []
    for name in CHECKS:
        item = evidence.get('checks',{}).get(name,{})
        cases = item.get('cases',{})
        if (item.get('result') != '通过' or not cases or set(cases)-set('ABC')
                or (name=='事件执行' and 'C' not in cases)
                or (name!='事件执行' and set(cases)!=set('ABC'))
                or not all(verify(link,check=name,case=case) for case,link in cases.items())):
            issues.append('缺通过证据·'+name)
    return issues


def check(stage, plan, evidence, trials, verify):
    if stage not in ('pilot','formal'):
        raise ValueError('无效专项阶段')
    issues = platform_issues(evidence,verify)
    options = plan['options']
    if options['versions'] != [INITIAL]:
        issues.append('须固定 P1.0.0 和 C1.0.0')
    counts = Counter(r['category'] for r in plan['conditions'])
    if counts != (COUNTS if stage=='formal' else dict.fromkeys(COUNTS,3)):
        issues.append('专项条件分布不符')
    if stage=='formal':
        if options['repeats'] != 3:
            issues.append('正式计划须每组重复三次')
        allowed = {digest(r) for r in plan['conditions']}
        seen = set()
        for category in COUNTS:
            valid = set()
            for t in trials:
                r = t['result'] or {}
                if (t['data']['category'] == category and t['kind'] in ('original','retest')
                        and t['cid'] in allowed
                        and r.get('platform')=='通过' and r.get('locked') and r.get('run_id')
                        and r.get('run_id') not in seen and r.get('audit')=='verified'
                        and r.get('triggered') is True and verify(r.get('review'),cid=t['cid'],run_id=r['run_id'],triggered=True)):
                    seen.add(r['run_id'])
                    valid.add(t['cid'])
            if len(valid) != 3:
                issues.append(f'{category} 试跑缺有效记录（{len(valid)}/3）')
        rules = evidence.get('rules',{})
        if not rules.get('version') or not verify(rules.get('approval'),version=rules.get('version'),
                metrics_digest=digest(rules.get('metrics',{})),pilot=evidence.get('pilot'),approved=True):
            issues.append('缺门限版本或用户审定记录')
        issues.extend(rule_issues(rules.get('metrics')))
    if issues:
        raise ValueError('；'.join(issues))
    if stage=='pilot':
        return dict(evidence=digest(evidence['checks']))
    return dict(evidence['rules'],evidence=digest(evidence))


def clearance_evidence(trace, frames):
    # 即使归档完好、列出的四帧都存在，也不能据此确认清障。采用最后一轮有效停稳。
    if trace['case']!='C' or trace['missing'] or not trace.get('trigger_clock'):
        return False
    clock=trace['trigger_clock']
    t=trace['times']
    action=trace['clearance_event']['actions']['remove']
    stable=clock['confirmed_ms']
    sent=clock['trigger_ms']
    target=dict(op='remove',id=18)
    removed=[r for r in trace['actions'] if r['command']==target]
    return (clock['started_ms']==t['started'] and t['dispatch']<t['started']<=clock['low_ms']
            and clock['low_ms']+1000==stable==frames['stable']
            and stable+5000==sent==frames['sent']==t['trigger']==action['sent_ms']
            and len(removed)==1 and removed[0]['origin']=='event' and not removed[0]['error']
            and removed[0]['event']=='q18_clear/1/remove' and removed[0]['dispatch_ms']==sent
            and removed[0]['effective_ms']==t['removed']==frames['removed']==action['effective_ms']
            and action['command']==target and not action['error'] and action['status']=='done'
            and action['observation_source']=='sdk_world' and sent<=t['removed']<=action['observed_ms']
            and action['observed_ms']==frames['observed']<=t['empty_after_removal']
            and t['first_objects']<sent and t['first_grid']<sent and t['first_cloud']<sent
            and t['first_prediction']<sent)


def _read_evidence(state):
    folder = state/'campaign-evidence'
    path = folder/'admission.json'
    evidence = json.loads(path.read_bytes()) if path.is_file() else {}
    from history import read_run
    from retention import _writing
    cache = {}
    traces = {}

    def checked_run(token, mode):
        if (token,mode) not in cache:
            run = read_run(state/'runs',token)
            listing = run.listing()
            if (_writing(run) or run.manifest['mode']!=mode or run.status!='complete'
                    or run.manifest['recording']!='locked' or not run.locked
                    or listing['selected']!=INITIAL or set(listing['sdk_members'])!=set(INITIAL)
                    or any(run.manifest['binding'][k]['overrides'] for k in INITIAL)
                    or run.manifest['step_ms']!=50 or run.audit()['status']!='verified'):
                raise ValueError('档案没有完整锁定或执行身份不符')
            if mode=='platform_check':
                from first_cases import run_config
                from first_trace import trace
                if run_config(run.manifest)!=run.manifest.get('q18'):
                    raise ValueError('首测场景缺少真实路界核验')
                report=trace(run.path)
                if (report['missing'] or report['signal_outside_geometry_frames']
                        or report['decoded_sensor_frames']!=report['frame_count']):
                    raise ValueError('首测回读缺失或场景条件不一致')
                traces[token]=report
            cache[token,mode]=run
        return cache[token,mode]

    def verify(link, **expected):
        if not isinstance(link,dict) or not isinstance(link.get('file'),str):
            return False
        p = (folder/link['file']).resolve()
        if not p.is_relative_to(folder.resolve()) or not p.is_file():
            return False
        try:
            raw = p.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=link.get('sha256'):
                return False
            record = json.loads(raw)
            if any(record.get(k)!=v for k,v in expected.items()):
                return False
            if 'approved' in expected:
                return bool(record.get('user_confirmation') and record.get('reviewed_at'))
            if not record.get('basis') or not record.get('frames'):
                return False
            case=expected.get('case')
            run=checked_run(record['run_id'],'platform_check' if case else 'pilot')
            if case:
                if record.get('result')!='通过' or run.manifest['snapshot'].get('first_case')!=case:
                    return False
                if expected['check']=='事件执行':
                    if not clearance_evidence(traces[run.run_id],record['frames']):
                        return False
            with run.connect() as conn:
                return all(type(t) is int and conn.execute('SELECT 1 FROM frames WHERE t=?',(t,)).fetchone()
                           for t in record['frames'].values())
        except (KeyError,TypeError,AttributeError,OSError,ValueError):
            return False
    return evidence,verify,checked_run


def review_platform(state):
    """仅复核七项证据，选组前无需创建批次。分派时仍重新检查。"""
    evidence,verify,_ = _read_evidence(state)
    issues = platform_issues(evidence,verify)
    if issues:
        raise ValueError('；'.join(issues))
    return digest(evidence['checks'])


def admission(db, state, stage, plan):
    if stage=='formal':
        from formal import admit
        return admit(state,plan)
    evidence,verify,_ = _read_evidence(state)
    rules=check(stage,plan,evidence,[],verify)
    from pilot import check_plan,CHECKS
    check_plan(plan)
    if rules['evidence']!=CHECKS:
        raise ValueError('本轮试跑的七项准入依据不符')
    rules['plan']=digest(plan)
    return rules
