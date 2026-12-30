"""End-of-observation handling, never a verdict or a substitute for a receipt."""


def observed_refusal(case,frame,decision,control):
    """Accept a negative *observation* only with the native stimulus and decision.

    This is latched on the exact source tick. The business judge and safety
    checks still require independent reconstruction and subsequent standstill.
    """
    q=case['clause']
    p=case['condition']['params']
    proof=frame.get('business_response') or {}
    expected=None
    if q=='Q23.4':
        expected={'无匹配点':'no_stop_point:A',
                  '多个候选无法唯一匹配':'ambiguous_stop_point:A'}.get(p.get('stop_match'))
        op='traffic_stop_match'
    elif q=='Q24.6':
        fault=p.get('distance_fault')
        key={'初始缺测':'dock_source_missing:', '运行中断流':'dock_source_missing:',
             '数据过期':'dock_edge_invalid:', '异常负值':'dock_source_invalid:'}.get(fault)
        if key and proof.get('reason','').startswith(key):
            expected=proof['reason']
        op='dock_fault'
    else:return None
    permission=decision['permission']
    receipt=control.get('receipt') or {}
    ld=decision.get('product',{}).get('ld') or {}
    ms=frame['sim_ms']
    if (expected and permission['reason']==expected and permission['phase']=='fault'
            and not permission['move'] and not decision.get('trajectory')
            and proof.get('op')==op and proof.get('status')=='rejected' and proof.get('reason')==expected
            and proof.get('source_ms')==ms and ld.get('valid') is False and ld.get('reason')==expected
            and ld.get('source_ns')==ms*1000000 and receipt.get('accepted') is True
            and receipt.get('grant')==permission['grant'] and receipt['header']['stamp_ms']==ms
            and receipt['header']['context']==permission['context']
            and control['brake']>0 and control['throttle']==0):
        return dict(source_ms=ms,reason=expected,op=op,grant=permission['grant'])
    return None


def complete_hold(case,ms,f,decision,control,*,event_starts=None):
    """Only explicit stationary endpoints use the whole frozen observation window."""
    if ms!=case['timeout_ms']:return False
    p=case['condition']['params']
    q=case['clause']
    perm=decision['permission']
    product=decision.get('product') or {}
    r=control.get('receipt') or {}
    if not (f['speed']==0 and control['brake']>0 and control['throttle']==0 and
            r.get('accepted') is True and r.get('stopped') is True and
            r['grant']==perm['grant'] and r['header']['stamp_ms']==ms and
            r['header']['context']==perm['context'] and not f['collision']):return False
    locks=product.get('interlocks',[])
    stopped=not perm['move'] and perm['phase']=='held' and not decision.get('trajectory')
    if q=='Q22.15':
        from .restart_window import endpoint
        return endpoint(case, ms, f, decision, control, event_starts, stationary=True)
    if q=='Q22.14':
        from .drive_window import endpoint
        return endpoint(case, ms, f, decision, control, event_starts, stationary=True)
    if q=='Q22.9':
        from .sequence_follow import endpoint
        return endpoint(case, ms, f, decision, control, event_starts, stationary=True)
    if q=='Q22.24':
        v=product.get('visibility_wait') or {}
        delay=p.get('clear_delay_s')
        return (stopped and v.get('manual') is True and v.get('waiting') is True
                and (delay is None or delay>=p['comparison']['wait_s'])
                and v['since_ms']+p['comparison']['wait_s']*1000<=ms and
                any(k['id']==v['event'] and k['level']==3 and k['reason']=='visibility_timeout'
                    and k['cleared'] is False for k in locks))
    if q=='Q25.7' and p.get('fault')=='持续断流':
        outage=product.get('outage') or {}
        return (stopped and outage.get('locked') is True and outage['restored_ms'] is None and
                not outage['released'] and outage['level']==3)
    traj=decision.get('trajectory') or {}
    if not (perm['phase']=='running' and traj.get('behavior')=='stop' and
            traj.get('reason') and traj['reason']!='goal_hold'):return False
    if q.startswith('Q23.'):
        from .verdict_traffic import obligations
        if obligations(case)['arrival']:return False
        return any(v['inside'] and not v['granted'] and not v['complete']
                   for v in (product.get('ld') or {}).get('visits',[]))
    return False
