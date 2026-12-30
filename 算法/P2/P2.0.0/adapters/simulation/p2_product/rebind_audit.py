"""Offline verification of one NAV transaction, independent of the live gate."""
import json


def _same(a,b):
    def wire(data):
        return json.dumps(data,sort_keys=True,allow_nan=False,separators=(',',':'))
    return wire(a)==wire(b)


def _held(f,identity):
    p=f['p2']
    u=p['decision']['permission']
    cmd=p['control']
    receipt=cmd.get('receipt') or {}
    h=receipt.get('header') or {}
    t=f['sim_ms']
    return (f['speed']==0. and _same(p['context'],identity) and _same(u['context'],identity)
        and cmd['throttle']==0. and cmd['brake']>0 and cmd['target_speed']==0.
        and receipt.get('stopped') is True and receipt.get('at_goal') is False
        and receipt.get('accepted') is True and _same(receipt['grant'],u['grant'])
        and _same(h['context'],identity) and h['instance']==identity['task']
        and h['source']=='c1' and h['version']==1 and h['stamp_ms']==t
        and h['sequence']==t//50+1 and h['expires_ms']>t)


def verify(previous,f,context,case):
    """Return the new identity only on a proved, fully held transition."""
    p=f['p2']
    d=p['decision']
    current=d['permission']
    update=(d.get('product') or {}).get('reroute') or {}
    if ('route_transition' not in f and current.get('reason')!='route_rebind' and
            not update.get('changed') and _same(context,p['context'])):
        return None
    if case.get('category')!='S08' or previous is None:
        raise ValueError('非改路场景或首帧切换路线')
    old=previous['p2']
    permit=old['decision']['permission']
    proposed=old['decision']['product']['reroute']
    packet=p['input']
    command=packet['scene']['reroute']
    ticket=command['ticket']
    response=update['ack']
    summary=d['summary']
    route=d['route']
    ego=packet['ego']
    before=ego['header']
    ms=f['sim_ms']
    target=dict(context,route=context['route']+1,segment=1)
    transfer=f['route_transition']
    rebased=dict(ego,header=dict(before,context=target))
    proof=response['evidence']
    actor='S.Q26.scenario'
    if case.get('operator_actions'):
        from .operator_input import PROFILE,check_action
        request=p['product']['ui_request']
        if not (case.get('supplement')==PROFILE and request['action']=='reroute_accept' and
                request['run_id']==context['task'] and request['ego']==context['ego'] and
                check_action(request['action'],request['payload']) and
                request['payload']==dict(candidate_id=ticket['digest'],revision=target['route']) and
                command['id']==case['display_id']+'/operator/'+request['request_id'] and
                type(request['at_ms']) is int and 0<=ms-request['at_ms']<=500):
            raise ValueError('人工换路缺少本次有效操作身份')
        actor='S.operator'
    goal=next((n['pose'] for n in case['graph']['nodes'] if n['id']=='B'),None)
    if not (previous['sim_ms']+50==ms and permit['move'] is True and permit['phase']=='running'
            and _held(previous,context) and _held(f,target) and _same(packet['receipt'],old['control']['receipt'])
            and _same(before['context'],context) and before['source']=='vehicle'
            and before['stamp_ms']==ms and before['sequence']==ms//50+1 and before['expires_ms']>ms
            and before['instance']==context['task'] and before['version']==1 and ego['measured'] is True
            and ego['speed']==0. and _same(transfer,dict(source=context,target=target,ego=rebased))):
        raise ValueError('路线交接实测、原回执或新上下文不完整')
    if not (current['phase']=='preparing' and current['reason']=='route_rebind' and current['move'] is False
            and current['grant']==permit['grant']+1 and d['trajectory'] is None
            and p['control']['brake']==1. and p['control']['steer']==0.
            and command['op']==response['op']=='authorize' and command['id']==response['id']
            and command['source_ms']==response['source_ms']==ms and command['recheck'] is True
            and command['actor']==actor and response['status']=='applied'
            and response['reason']=='new_route_waiting_for_control' and update['changed'] is True
            and proof['commit']==update['commit']==proposed['commit']+1
            and proof['route']==update['route']==target['route'] and not update.get('pending')
            and not update.get('locked') and not proposed.get('locked')
            and any(k['id']==command['closure_id'] for k in proposed['active'])):
        raise ValueError('改路未取得同拍授权、撤权停驻或唯一提交证明')
    if not (_same(ticket,proposed['pending']) and proposed.get('candidate') and
            ticket['from_route']==context['route'] and _same(ticket['context'],target)
            and ticket['expires_ns']>ms*1000000 and ticket['request']==summary['request_id']
            and ticket['digest']==summary['digest']==proposed['candidate']['digest']
            and _same(route['header']['context'],target) and route['samples'] and goal and route['goal']==goal):
        raise ValueError('授权票据、候选摘要、实交路线或目标不匹配')
    return target
