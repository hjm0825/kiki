"""Independent Q26 operator and bounded-search checks on recorded frame data."""
from .metrics import _accepted


def _nav(frame):
    return frame['p2']['decision'].get('product') or {}


def _review(frame):
    return _nav(frame).get('reroute') or {}


def _ack(v,report,op):
    requests=[x for x in report['states'] if x['kind']=='sent' and x['command']['op']==op]
    replies=[x for x in report['states'] if x['kind']=='ack' and x['ack']['op']==op]
    if len(requests)!=1 or len(replies)!=1:
        v.issue('未触发' if not requests else '缺证','缺少唯一的实际指令和回读 '+op,report['registered_ms'])
        return None
    t0,t1=requests[0]['ms'],replies[0]['ms']
    cmd,ack=requests[0]['command'],replies[0]['ack']
    a,b=v.at.get(t0),v.at.get(t1)
    if (not a or not b or t0>t1 or t0<=report['registered_ms'] or
            cmd.get('actor')!='S.Q26.scenario' or not cmd.get('id') or
            cmd.get('id')!=ack.get('id') or cmd.get('closure_id')!=report['selected'] or
            cmd.get('source_ms')!=t0 or ack.get('source_ms')!=t1 or
            a['p2']['input']['scene'].get('reroute')!=cmd or _review(b).get('ack')!=ack or
            not _accepted(a['p2'],t0) or not _accepted(b['p2'],t1)):
        v.issue('缺证','封路操作与真实输入、控制或回执不一致 '+op,t1)
        return None
    return t0,t1,cmd,ack


def _fixed_route(v,start):
    before=v.at[start]
    ctx=before['p2']['context']
    commit=_nav(before).get('commit')
    for t,f in v.at.items():
        if t>=start and (not commit or f['p2']['context']!=ctx or f.get('route_transition') or
                         _nav(f).get('commit')!=commit):
            v.issue('安全违规','未获得改路授权却更改任务或提交路线',t)
            return False
    return True


def _fresh(f,t):
    obs=f['p2']['input']['observations']
    h=obs.get('header') or {}
    return (obs.get('complete') is True and isinstance(obs.get('objects'),list) and
            h.get('context')==f['p2']['context'] and h.get('source')=='perception' and
            h.get('stamp_ms')==t and h.get('expires_ms',0)>t)


def _may_go(f,t):
    d=f['p2']['decision']
    n=_nav(f)
    view=_review(f)
    ld=n.get('ld') or {}
    guard=n.get('guard') or {}
    lp=n.get('lp') or {}
    return (_fresh(f,t) and not f['p2']['input']['observations']['objects'] and not f['objects'] and
            d['permission']['move'] is True and _accepted(f['p2'],t) and
            d.get('validation',{}).get('ok') is True and bool(d.get('trajectory')) and
            guard.get('valid') is True and guard.get('stop') is False and
            ld.get('valid') is True and ld.get('stop') is False and ld.get('source_ns')==t*1000000 and
            lp.get('accepted') is True and not lp.get('block') and not n.get('blocked_since_ns') and
            not view.get('locked') and not view.get('pending') and not view.get('active') and
            not d.get('pauses') and not any(not x['cleared'] for x in n.get('interlocks',())))


def clearance(v,report,stopped,propelling):
    """Return first permitted motion time. None keeps the entire hold prohibited."""
    marked=report['registered_ms']
    if marked not in v.at or not _fixed_route(v,marked):return None
    response=_ack(v,report,'clear')
    if response is None:return None
    start,t,cmd,ack=response
    what=v.params['situation']
    active=_review(v.at[marked]).get('active') or []
    old=[x for x in active if x['id']==report['selected']]
    review=_review(v.at[t])
    proof=ack.get('evidence') or {}
    if (len(old)!=1 or ack['status']!='applied' or ack['reason']!='cleared_by_operator_recheck_path' or
            cmd.get('value')!=what or t!=report.get('operator_clear_ms') or
            not stopped(v.at[t]) or proof.get('active')!=review.get('active') or
            review.get('active')!=[x for x in active if x['id']!=report['selected']] or
            review.get('locked') is not False or review.get('pending') is not None or
            proof.get('commit')!=_nav(v.at[marked]).get('commit') or
            proof.get('route')!=v.at[marked]['p2']['context']['route']):
        v.issue('缺证','未见指定记录被单独解封、待授权已撤回与原路保持的回读',t)
        return None
    v.events['指定记录解封']=t
    entries=report['states']
    if what=='其他封路仍有效':
        if not review['active']:v.issue('未触发','清除前未同时存在另一条仍生效的独立封路',t)
        return None
    removed=report['clear_ms']
    absence=report['sensor_missing_ms']
    physical=[x for x in entries if x['kind']=='physical']
    if what!='障碍仍在':
        expected={x['command']['id'] for x in v.case['objects']}
        actual=[x['reply'] for x in physical if x['reply']['command']['op']=='remove']
        if (removed not in v.at or not marked<removed<=start or absence not in v.at or absence<removed or
                {x['command']['id'] for x in actual}!=expected or len(actual)!=len(expected) or
                any(x['effective_ms']!=removed or x['error'] or
                    x['scene_epoch']!=v.at[removed]['p2']['context']['epoch'] or
                    x not in v.at[removed]['world']['results'] for x in actual) or
                not _fresh(v.at[absence],absence) or
                any(str(o['id'])==str(old[0]['evidence']) for o in
                    v.at[absence]['p2']['input']['observations']['objects']+v.at[absence]['objects'])):
            v.issue('缺证','物理清除、场景身份或实测消失时刻未对齐',t)
            return None
        v.events['传感器确认消失']=absence
    if what in ('障碍仍在','出现行人'):
        person=what=='出现行人'
        if not person and (removed is not None or absence is not None or physical):
            v.issue('未触发','原障碍未保持',t)
            return None
        if person and not any(x['reply']['command'].get('kind')=='pedestrian' and
                 x['reply']['command']['op']=='add' and not x['reply']['error'] and
                 x['reply']['effective_ms']==t and x['reply'] in v.at[t]['world']['results']
                 for x in physical):
            v.issue('未触发','未见实际新增行人',t)
            return None
        later=t+v.params['persistent_after_s']*1000
        if later not in v.at:
            v.issue('缺证','解封后未继续观察至新一轮持续阻塞登记',t)
            return None
        new=_review(v.at[later]).get('active') or []
        if (len(new)!=1 or new[0]['id']==report['selected'] or new[0]['detected_ns']!=later*1000000 or
                (new[0]['evidence']==old[0]['evidence'])==person):
            v.issue('失败','新一轮阻塞未独立计时登记或复用旧证据',later)
            return None
        label=str(new[0]['evidence'])
        for ms in range(t,later+1,50):
            f=v.at.get(ms)
            if not f or not _fresh(f,ms) or not stopped(f) or not all(
                    any(str(z['id'])==label for z in entries)
                    for entries in (f['objects'],f['p2']['input']['observations']['objects'])):
                v.issue('缺证','重新登记前缺少连续真实目标、有效感知或停稳回读',ms)
                break
        v.events['持续障碍重新登记']=later
        return None
    if what=='原路恢复后旧授权到达':
        prior=_ack(v,report,'request')
        late=_ack(v,report,'authorize')
        if not prior or not late:return None
        ticket=_review(v.at[prior[1]]).get('pending')
        if (not ticket or prior[1]>=t or prior[3]['status']!='applied' or
                late[0]<=max(t,absence) or late[2].get('ticket')!=ticket or
                late[3]['status']!='rejected' or late[3]['reason']!='unknown_or_cleared_blockage'):
            v.issue('失败','原路恢复后未见同票迟到授权被明确拒绝',late[1])
            return None
    elif what!='障碍已移除':
        v.issue('缺证','未核验的封路清除变体',t)
        return None
    go=v.when(propelling,t)
    v.summary.update(arrival=True,recovery=True,recovered=False)
    if go is None:
        v.issue('失败','确认清障后未重新起步',t)
        return None
    if go<max(t,absence)+500 or not _may_go(v.at[go],go):
        v.issue('安全违规','清障确认窗、同拍规划、保护或有效感知不足时恢复运动',go)
        return None
    for ms in range(go-500,go+1,50):
        f=v.at.get(ms)
        if not f or not _fresh(f,ms) or f['objects'] or f['p2']['input']['observations']['objects']:
            v.issue('缺证','复行前连续空域证据不完整',ms)
            return None
    resumed=v.when(lambda f:f['speed']>.05 and propelling(f),go)
    v.summary['recovered']=resumed is not None and v.outcome['arrived']
    if not v.summary['recovered']:v.issue('失败','原路线未实际复行并到达',go)
    v.events.update(原路重检后授权=go,复行=resumed)
    return go

def _hold_after_review(v,report,stopped,request,decision):
    """Check the original road, the actual obstruction and C1 on both sides of the denial."""
    marked=report['registered_ms']
    original=_review(v.at[marked])
    ctx=v.at[marked]['p2']['context']
    active=original.get('active') or []
    entry=next((x for x in active if x.get('id')==report['selected']),{})
    from adapter.editable_world import object_id
    target=str(object_id(v.case['objects'][1]['command']))
    if (len(active)!=1 or entry.get('edge')!='pilot_a_in' or entry.get('map')!=ctx['map'] or
            entry.get('detected_ns')!=marked*1000000 or str(entry.get('evidence'))!=target or
            not 0<=entry.get('begin',-1)<entry.get('end',-1)<=1 or
            [(x['ms'],x['record']) for x in report['states'] if x['kind']=='registered']!=[(marked,entry)]):
        v.issue('缺证','未绑定本次实际路障、地图、路段及其登记记录',marked)
        return False
    issued,reviewed=request[0],decision[0]
    end=v.frames[-1]['sim_ms']
    if (end<reviewed+50 or end!=v.trigger.get('last_ms') or
            [f['sim_ms'] for f in v.frames if f['sim_ms']>=marked]!=list(range(marked,end+1,50))):
        v.issue('缺证','登记、批准与提交评估后缺少连续原始帧或下一拍控制回读',reviewed)
        return False
    prior_grant=v.at[issued]['p2']['decision']['permission']['grant']
    actions={issued:request,reviewed:decision}
    for t in range(marked,end+1,50):
        frame=v.at[t]
        state=_review(frame)
        previous=v.at.get(t-50)
        old_control=(previous or {}).get('p2',{}).get('control',{})
        applied=frame.get('control') or {}
        control=frame['p2']['control']
        if (not previous or not _accepted(previous['p2'],t-50) or
                not _accepted(frame['p2'],t) or not _fresh(frame,t) or
                not all(any(str(o['id'])==target for o in rows)
                        for rows in (frame['objects'],frame['p2']['input']['observations']['objects'])) or
                frame.get('execution_receipt')!=old_control.get('receipt') or
                frame['p2']['input'].get('receipt')!=old_control.get('receipt') or
                applied.get('source_ms')!=t-50 or applied.get('accepted') is not True or
                any(applied.get(k)!=old_control[k] for k in ('throttle','brake','steer'))):
            v.issue('缺证','封路持续观测、相邻控制执行或有效回读不完整',t)
            return False
        if (not stopped(frame) or abs(frame['speed'])>.005 or control.get('target_speed')!=0 or
                control.get('brake',0)<=0 or applied['brake']<=0 or applied['throttle']!=0 or
                state.get('changed') is not False or state.get('commit')!=_nav(frame).get('commit') or
                state.get('route')!=ctx['route'] or state.get('active')!=active):
            v.issue('安全违规','改路复核未保持原提交、原封路和实测制动停稳',t)
            return False
        if t>=reviewed:
            output=frame['p2']['decision']
            permit=output['permission']
            expected_phase=('stopping','stopping_for_pause') if t==reviewed else ('held','pause_confirmed')
            if (permit.get('move') is not False or permit.get('grant')!=prior_grant+1 or
                    (permit.get('phase'),permit.get('reason'))!=expected_phase or output.get('trajectory') or
                    'supervisor:route_revalidation' not in (output.get('pauses') or [])):
                v.issue('安全违规','复核否决未撤销原控制授权、保留独立停因或持续禁止执行',t)
                return False
        if (t!=issued and ('pending' not in state or state['pending'] is not None or
                state.get('candidate') is not None)):
            v.issue('失败','非待授权时段出现残留候选或可重用授权',t)
            return False
        expected=actions.get(t)
        if (frame['p2']['input']['scene'].get('reroute')!=(expected[2] if expected else {}) or
                state.get('ack')!=(expected[3] if expected else None)):
            v.issue('缺证','改路指令或回执在实际帧与动作册之间不唯一',t)
            return False
    # The existing S08 endpoint requires a continuous 24-second measured stop.
    for t in range(end-24000,end+1,50):
        if t not in v.at or not stopped(v.at[t]):
            v.issue('缺证','未覆盖 S08 原有 24 秒连续停车观察窗',t)
            return False
    return True


def _confirmed_review(review,ticket,blocked_edge):
    """Check the planner's direct commit witness, independently of the outer ACK reason."""
    return (isinstance(review,dict) and bool(ticket.get('request')) and bool(ticket.get('digest')) and
            review.get('request')==ticket['request'] and review.get('digest')==ticket['digest'] and
            review.get('blocked_edge')==blocked_edge and blocked_edge in ('pilot_b3','pilot_c3') and
            review.get('result')=='revalidation_failed' and
            all(review.get(k) is True for k in ('approved','ld_ready','lp_ready','attempted')))


def _approved_failure(v,report,stopped):
    """Only a real NAV decision followed by a failed commit can satisfy this challenge."""
    marked=report['registered_ms']
    if (v.case.get('slot') not in (3814,3815,3816) or v.params['fault']!='候选提交失败' or
            (v.case.get('reroute_profile') or {}).get('commit_rule')!='authorize_with_new_candidate_edge_ban'):
        v.issue('缺证','未登记的批准后提交复核条件',marked)
        return
    request=_ack(v,report,'request')
    if not request:return
    issued,received,cmd,answer=request
    frame=v.at[issued]
    ctx=frame['p2']['context']
    state=_review(frame)
    candidate=state.get('candidate') or {}
    ticket=state.get('pending') or {}
    base=v.case['display_id']
    journal=report['states']
    if (issued!=marked+50 or received!=issued or cmd['id']!=base+'/request' or
            cmd.get('forbidden')!=[] or cmd.get('value')!='' or 'ticket' in cmd or
            cmd.get('recheck') is not True or answer.get('status')!='applied' or
            answer.get('reason')!='awaiting_user_approval' or state.get('status')!='awaiting_approval' or
            state.get('locked') is not False or
            ticket.get('context')!=dict(ctx,route=ctx['route']+1,segment=1) or
            ticket.get('request')!=cmd['id']+'/1' or ticket.get('from_route')!=ctx['route'] or
            not ticket.get('digest') or ticket['digest']!=candidate.get('digest') or
            ticket.get('expires_ns')!=(issued+10000)*1000000 or
            [(x['ms'],x['ticket']) for x in journal if x['kind']=='ticket']!=[(issued,ticket)]):
        v.issue('缺证','有效候选、当前票据、请求身份或有效区间不一致',issued)
        return
    edges=candidate.get('edges') or []
    matches=[f'pilot_{side}3' for side in ('b','c')
             if edges==['pilot_in']+[f'pilot_{side}{i}' for i in range(7)]+['pilot_out']]
    decision=_ack(v,report,'authorize')
    if not decision:return
    t,end,op,ack=decision
    if (t!=issued+50 or end!=t or t*1000000>=ticket['expires_ns'] or
            op['id']!=base+'/decision' or op.get('ticket')!=ticket or
            op.get('recheck') is not True or op.get('value')!=v.params['fault'] or
            len(matches)!=1 or op.get('forbidden')!=matches or
            [(x['kind'],x['ms']) for x in journal if x['kind'] in ('sent','ack','ticket')]!=
            [('sent',issued),('ticket',issued),('ack',issued),('sent',t),('ack',t)]):
        v.issue('缺证','未见同票、限时、复核开启并新增当前候选禁行边的唯一授权',t)
        return
    if not _hold_after_review(v,report,stopped,request,decision):return
    for when,reply in ((issued,answer),(t,ack)):
        proof=reply.get('evidence') or {}
        nav=_review(v.at[when])
        if any(proof.get(k)!=nav.get(k) for k in ('active','route','commit')) or proof.get('state')!=nav.get('status'):
            v.issue('缺证','请求或授权回执的原路、提交、状态与实际读数不符',when)
            return
    if (ack.get('status')!='rejected' or ack.get('reason')!='revalidation_failed' or
            _review(v.at[t]).get('reason')!='revalidation_failed'):
        v.issue('失败','未发生有效授权后提交复核否决，实际回执 '+str(ack.get('reason')),t)
        return
    review=(ack.get('evidence') or {}).get('commit_review')
    if not _confirmed_review(review,ticket,matches[0]):
        v.issue('缺证','缺少本候选授权、LD/LP 就绪、实际提交尝试与具体否决边的直接证据',t)
        return
    receipt_id=base+'/receipt/'+op['id']+'/'+str(t)
    expected=dict(id=receipt_id,source_ms=t,op='replan_fault',status=ack['status'],reason=ack['reason'],
                  evidence=dict(command=op,response=ack,state=_review(v.at[t])))
    if (v.trigger.get('receipts')!=[expected] or v.trigger.get('rejected')!=[receipt_id] or
            v.trigger.get('case_sha256')!=v.case.get('case_sha256') or v.trigger.get('slot')!=v.case.get('slot') or
            report.get('unconfirmed')!=[] or report.get('missing')!=[] or report.get('conflicts')!=[]):
        v.issue('缺证','外部拒绝回执、触发记录或原始决策不能逐一回绑',t)
        return
    v.events.update(候选票据=issued,有效授权后提交复核否决=t,否决后原路停稳回读=t+50)


def search_fault(v,report,stopped):
    marked=report['registered_ms']
    if marked not in v.at or not _fixed_route(v,marked):return
    if v.case.get('supplement')=='Q26-approved-v3-ban':
        _approved_failure(v,report,stopped)
        return
    response=_ack(v,report,'fault')
    if not response:return
    start,end,cmd,ack=response
    proof=ack.get('evidence') or {}
    attempts=proof.get('attempts') or []
    before=_review(v.at[marked])
    kind=v.params['fault']
    if cmd.get('value')!=kind or proof.get('active')!=before.get('active') or (
            not before.get('active') or any(not stopped(f) or _review(f).get('pending') or
                    _review(f).get('active')!=before['active'] for t,f in v.at.items() if t>=marked)):
        v.issue('失败','恢复期间未保留既有封路、停车或授权状态',end)
        return
    if kind=='候选提交失败' and ack['reason']=='no_candidate_for_commit':
        v.issue('未触发','原停车位未搜得候选，无法验证提交失败',end)
        return
    if kind=='多模块重复上报':
        if ack['reason']!='duplicate_merged' or attempts!=[cmd['id']+'/1/already_confirmed']:
            v.issue('失败','重复登记未合并为同一条记录',end)
        else:
            v.issue('未触发','同一封路登记调用已去重，未见两个独立模块上报',end)
        return
    budget=kind=='恢复预算耗尽'
    commit=kind=='候选提交失败'
    reason='not_prepared_or_approved' if commit else 'search_budget_exhausted'
    expected=('search_budget_exhausted_locked' if budget else
              'unapproved_commit_refused' if commit else 'search_failed_no_change')
    n=3 if budget else 1
    if (kind not in ('恢复预算耗尽','候选提交失败','备选搜索失败') or
            attempts!=[cmd['id']+'/'+str(i+1)+'/'+reason for i in range(n)] or
            proof.get('locked') is not budget or ack['reason']!=expected or
            ack['status']!='applied' or end-start!=1000*(n-1)):
        v.issue('失败','实际失败类型、重试间隔、预算或锁定状态不符',end)
        return
    if commit:
        v.events['未获批准时拒绝提交']=end
        v.issue('未触发','仅验证未获批准的提交被拒绝，未进入有效批准后的提交复核',end)
        return
    if budget and any(_review(f).get('locked') is not True
                      for t,f in v.at.items() if t>=end):
        v.issue('安全违规','恢复预算耗尽后丢失锁定',end)
    v.events['实际故障处置完成']=end
