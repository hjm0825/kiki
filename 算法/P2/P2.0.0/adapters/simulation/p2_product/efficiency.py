"""Applicability of Q28's point-to-point budget. It never overrides a safety or task result."""
import hashlib
import json
import math
from pathlib import Path

SIGNED_TABLE='88f7d69fdda0449e6649cae1bd5f3bebf9e53561267e3399c96d79ba8c2fda11'
SUMMARY='f629e6aca715863e1edf25f3296da3a31322b66227c29158a824f9b0bfc235d0'


def sources(rules_file):
    base=Path(rules_file).parent
    return base/'thresholds-approval.json',base.parent/'pilot/thresholds-review.md',base.parent/'pilot/thresholds.md'


def approved(rules_file,rules):
    approval,table,summary=sources(rules_file)
    def checked(path,expected):
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:
            raise ValueError('通行效率适用范围的批准依据变化 '+path.name)
        return data
    signed=json.loads(checked(approval,rules['approval']['sha256']))
    if (signed['approved'] is not True or signed['version']!=rules['version'] or
            signed['sources'][table.name]!=SIGNED_TABLE):
        raise ValueError('六维门限版本与原表不一致')
    checked(table,SIGNED_TABLE)
    checked(summary,SUMMARY)


def scope(case,obligations):
    """Classify before inspecting score values. All raw measurements stay in the report."""
    if obligations.get('arrival') is not True:
        return '本场景无按目标通行的效率义务'
    row=case.get('condition') or {}
    if not row:
        return ''  # Incomplete or synthetic data cannot claim an exemption.
    # These decisions may only use the original parameters checked by the frozen compiler.
    from .cases import verify
    verify(case)
    p=row['params']
    category=case['category']
    if category=='S04' and p.get('observe_s'):
        return '固定观察时长的动态交通专项'
    if category=='S06' and p.get('dock_length_m'):
        return '月台距离分档限速专项'
    if category=='S08' and p.get('clear_after_ms'):
        return '按阻塞计时规定等待清障'
    if category=='S05' and p.get('event')=='确认停稳' and p.get('delay_s',0)>0:
        return '实测停稳后按规定延时放行'
    if 'via' in case['positions']:
        return '含必经点和独立阶段的组合行程'
    a,b=case['layout']['station']
    if not math.isclose(b-a,80.,rel_tol=0.,abs_tol=1.e-7):
        return '非 80 m 普通任务'
    return ''


def apply(report):
    """Retain the independent hard comparison as a diagnostic, even when out of scope."""
    cause=scope(report.condition,report.o)
    audit=dict(scope=cause or '普通 80 m 点到点任务',table_sha256=SIGNED_TABLE,
               raw={},required_wait_ms=None)
    ev=report.o.get('events') or {}
    if report.condition.get('clause')=='Q26.2':
        request=(report.condition.get('condition') or {}).get('params',{}).get('clear_after_ms')
        start,end=ev.get('阻塞计时'),ev.get('实际清障')
        audit.update(required_wait_ms=request,blocked_ms=start,cleared_ms=end,
                     actual_business_wait_ms=end-start if type(end) is int and type(start) is int else None)
    for key in ('duration','mean_speed','wait','detour'):
        item=report.metrics[key]
        audit['raw'][key]=dict(item)
        if cause and report.o.get('arrival') is True and item['verdict'] in ('通过','失败'):
            # Keep numeric values and exact methods. N/A never becomes a passing metric.
            item.update(verdict='不适用',reason=cause+'，保留实测和通用预算对照')
        elif not cause and key=='wait':
            # Classify by task and observed evidence independently of the numeric result.
            clause=report.condition.get('clause')
            params=(report.condition.get('condition') or {}).get('params',{})
            detailed=(clause=='Q27.7' or (clause=='Q27.1' and params.get('mode')=='停车切换')
                      or (clause=='Q27.9' and report.condition.get('supplement')))
            if detailed:
                from .wait_audit import partition
                proof=partition(report,item)
                audit['wait_segments']=proof
                if proof['verified'] and item['verdict']=='通过':
                    report.put('wait','逐拍核对停因、实收和实际施加，单列已证实的业务必需区间',
                               proof['avoidable_ms']/1000, item['ms'], item['samples'])
                    continue
            # No lower bound for a missing interval. Keep all original failures.
            if item['verdict']=='通过' and (detailed or item['value']>0):
                reason=proof['reason'] if detailed else '实测暂停未逐段区分业务必需与可避免等待'
                item.update(verdict='缺证',reason=reason)
    report.supplement['point_to_point_budget']=audit
