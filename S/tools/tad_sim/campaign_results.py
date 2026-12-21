"""Q16.6、Q28.4。达标、变化和平台证据分别判定。"""
import math

SAFETY = ('collision','boundary','unauthorized','wrong_restart')
OUTCOMES = ('通过','失败','不支持','证据不足','待判定','未触发','场景无效','执行中断')


def number(value):
    return type(value) in (float,int) and math.isfinite(value)


def judge(item,rule):
    if not number(item.get('value')):
        return '证据不足'
    if (not number(rule.get('limit')) or rule.get('unit')!=item.get('unit')
            or rule.get('direction') not in ('lower','higher')):
        return '待判定'
    ok=item['value']<=rule['limit'] if rule['direction']=='lower' else item['value']>=rule['limit']
    return '通过' if ok else '失败'


def difference(left,right,rule):
    if (not number(left.get('value')) or not number(right.get('value'))
            or left.get('unit')!=right.get('unit') or left.get('method')!=right.get('method')):
        return dict(change='证据不足')
    delta=right['value']-left['value']
    direction,tolerance=rule.get('direction'),rule.get('tolerance')
    if (direction not in ('lower','higher') or not number(tolerance) or tolerance<0
            or rule.get('unit')!=left.get('unit')):
        change='待判定'
    elif abs(delta)<=tolerance or math.isclose(abs(delta),tolerance,abs_tol=1e-12):
        change='持平'
    elif (delta>0)==(direction=='higher'):
        change='改善'
    else:
        change='退化'
    return dict(delta=delta,change=change)


def assess(evidence,metrics,rules):
    result=dict(evidence,metrics=metrics,rule_version=rules.get('version'))
    platform=result.setdefault('platform','证据不足')
    required=rules.get('metrics',{})
    outcomes={k:judge(metrics.get(k,{}),v) for k,v in required.items()}
    result['verdicts']=outcomes
    def done(status,reason,frame=None):
        result.update(algorithm=status,reason=reason,ms=frame)
        return result
    if platform in ('场景无效','执行中断') or result.get('drift'):
        return done('场景无效' if result.get('drift') else platform,result.get('reason') or '条件漂移')
    for key in SAFETY:
        if (metrics.get(key,{}).get('value') or 0)>0 or key in result.get('actual_failures',{}):
            return done('失败',key,result.get('actual_failures',{}).get(key,metrics.get(key,{}).get('ms')))
    if result.get('unsupported') and result.get('owner') and result.get('basis'):
        return done('不支持',result['unsupported'])
    if result.get('triggered') is False:
        return done('未触发','规定事件未发生')
    if platform!='通过' or result.get('rejected') or not result.get('executed'):
        return done('证据不足',result.get('reason') or '输入、平台或干预回执不完整')
    if result.get('task_failed'):
        return done('失败',result.get('reason') or '任务失败',result.get('last_ms'))
    if result.get('outcome',{}).get('status')=='timeout':
        return done('待判定',result.get('reason') or '测试超时',result.get('last_ms'))
    for key,status in outcomes.items():
        if status=='失败':
            return done(status,key+' 未达标',metrics[key].get('ms'))
    if ('证据不足' in outcomes.values() or result.get('triggered') is not True
            or result.get('obligations') is not True):
        return done('证据不足','缺必需指标、事件或验收义务证据')
    if not rules.get('version') or not required or '待判定' in outcomes.values():
        return done('待判定','验收门限未确认')
    return done('通过','')


def pair(left,right,rules):
    a,b=left or {},right or {}
    why=''
    if any(r.get('algorithm')=='不支持' for r in (a,b)):
        why='组合不支持'
    elif any(r.get('drift') for r in (a,b)) or a.get('condition')!=b.get('condition') and a and b:
        why='条件不同'
    elif any(r.get('triggered') is False for r in (a,b)):
        why='场景未触发'
    elif any(r.get('rejected') for r in (a,b)):
        why='干预被拒'
    elif any(r.get('platform')!='通过' or r.get('triggered') is not True or not r.get('condition')
             or not r.get('metrics') or r.get('algorithm') in ('证据不足','执行中断','场景无效')
             for r in (a,b)):
        why='数据缺失'
    changes={}
    for k in set(a.get('metrics',{}))|set(b.get('metrics',{})):
        changes[k]=(dict(change='证据不足') if why else difference(
            a['metrics'].get(k,{}),b['metrics'].get(k,{}),rules.get('metrics',{}).get(k,{})))
    return dict(reason=why,changes=changes)
