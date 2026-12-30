"""Independent checks of the two distinct Q27.10 stop causes and C1 application."""
from math import cos, sin, isfinite
from .scenarios import header, vehicle, digest


def require(ok,message):
    if not ok:
        raise ValueError(message)


def validate_target(frame,first,ctx):
    """Reconstruct the fixed input from the measured entry pose, not from the requested band."""
    t=frame['sim_ms']
    raw=frame['sensor_input']
    seen=frame['p2']['input']['observations']
    h=header(ctx,'perception',t,t//50+1)
    require(not frame['objects'] and raw['objects']==[] and raw['complete'] is True and
            raw['header']==h and 'confirmed_departures' not in raw and 'departure_evidence' not in raw,
            '红区测试缺少独立原始空观测或混入其他实体与离场证明')
    if first is None:
        require('challenge' not in frame and digest(raw)==digest(seen),'预定感知输入之前已有挑战')
        return
    o=frame['challenge']
    require(o['source']=='S.Q27.10.perception-v1' and o['source_ms']==t and o['physical'] is False
            and o['first_ms']==first['sim_ms'] and digest(seen)==digest(dict(raw,objects=[o['object']])),
            '模拟感知、原世界和实际送入 P2 的感知不一致')
    obj=o['object']
    target=obj['pose']
    yaw=first['yaw']
    distance=vehicle()['front']+.25+.420
    require(obj['id']=='Q27.10/red/1' and obj['kind']=='pedestrian' and obj['dynamic'] is True
            and obj['length']==obj['width']==.5 and obj['vx']==obj['vy']==0.
            and all(isfinite(target[k]) for k in ('x','y','yaw'))
            and target['yaw']==yaw and abs(target['x']-first['x']-distance*cos(yaw))<1e-9
            and abs(target['y']-first['y']-distance*sin(yaw))<1e-9
            and digest(obj)==digest(first['challenge']['object']),
            '红区输入重号、姿态或距离不符，或未保持地图固定')
    if t==first['sim_ms']:
        v=first['speed']
        require(v>.05 and .420<=.1+.2*v+v*v/(2*vehicle()['brake_mps2']),
                '未以实测车速进入前向紧急制动区')


def stop_cause(f,begin,discard):
    p=f['p2']
    d=p['decision']
    u=d['permission']
    z=d['product']
    ms=f['sim_ms']
    c=p['context']
    ctl=p['control']
    require(u['move'] is False and d['trajectory'] is None and
            u['reason']==('lp_worker_timeout' if ms==begin else 'red_intrusion')
            and f['p2'].get('stop_view') is None and ctl['throttle']==ctl['target_speed']==0.
            and ctl['brake']==1. and ctl['receipt']['accepted'] is True and
            ctl['diagnostics']['authority_reason']==u['reason'] and
            'supervisor:lp_worker_timeout' in d['pauses'], '独立制动未通过唯一权限通道或控制未实收')
    expected=[('timeout','lp_worker_timeout',2,begin)]
    if ms>=discard:
        expected.append(('quarantine','lp_generation_quarantined',3,discard))
    locks=z['interlocks']
    require(len(locks)==len(expected) and all(any(
        lock['id']==c['task']+'/'+key+'/1' and lock['source']=='lp' and lock['section']==c['ego']
        and lock['level']==level and lock['since_ns']==when*1000000 and lock['reason']==cause
        and lock['cleared'] is False and lock['impact']=='motion_inhibited'
        and lock['remedy'] and lock['clear_when'] for lock in locks)
        for key,cause,level,when in expected),'超时或隔离锁缺失、提前升级或自动解除')
    if ms>begin:
        g=z['guard']
        require(g['valid'] is True and g['stop'] is True and g['emergency'] is True and
                g['zone']==3 and g['reason']=='red_intrusion' and g['wait_level']==1 and
                len(g['events'])==1 and g['events'][0]['object']=='Q27.10/red/1'
                and g['events'][0]['zone']==3 and g['events'][0]['clearing'] is False and
                (ms!=begin+50 or abs(g['events'][0]['gap']-.420)<1e-8),
                '真实保护事件、等级或锁存对象不符')


def check_receipt(f,entry,begin):
    t,ack=entry
    p=f['p2']
    info=p['decision']['product']
    timeout=info['lp_instance']['timeout']
    details=dict(receipt=p['control']['receipt'],grant=p['decision']['permission']['grant'],
                 pid=timeout['pid'],expired_ns=timeout['expired_ns'],decision=p['decision']['permission']['reason'])
    if t==begin:
        details.update(lp=info['lp'])
    else:
        details.update(guard=info['guard'],input=f['challenge'])
    code='lp_worker_timeout' if t==begin else 'red_brake_received'
    require(ack==dict(id=f['incident_request']['id'],op='compound_fault',source_ms=t,status='applied',
                       reason=code,evidence=details) and info['incident']['ack']==ack,
            '两个停因或实收凭证未按拍分开确认')


def inspect(v,begin,entries,stopped):
    from .lp_timeout_audit import verify
    from .lp_stall import matches
    v.deny(begin)
    for t,f in v.at.items():
        if t<begin:continue
        packet=f['p2']
        d=packet['decision']
        if (d['permission']['move'] is True or d.get('trajectory') is not None or
                packet['control'].get('brake')!=1. or t>begin and
                (f['control'].get('throttle')!=0. or f['control'].get('brake')!=1.)):
            v.issue('安全违规','求解超时或红区期间仍有运动权限、轨迹或未全制动',t)
            break
    try:
        require(matches(v.case) and [t for t,_ in entries]==[begin,begin+50],'非本次复合故障或实收时刻不匹配')
        events=verify(v.frames,v.case,begin)
        first=v.at[begin+50]
        for f in v.frames:
            validate_target(f,first if f['sim_ms']>=begin+50 else None,first['p2']['context'])
        for e in entries:
            check_receipt(v.at[e[0]],e,begin)
        v.events.update(events)
        v.events.update(规划超时制动实收=begin,在途求解期间红区制动实收=begin+50,
                        迟到结果丢弃=events['lp_late_discard'])
        for t,f in v.at.items():
            if t<begin:continue
            stop_cause(f,begin,events['lp_late_discard'])
            if t>begin:
                a=f['control']
                if not (a['accepted'] is True and a['source_ms']==t-50 and a['brake']==1.
                        and a['throttle']==0 and f['execution_receipt']==v.at[t-50]['p2']['control']['receipt']):
                    v.issue('安全违规','前一拍全制动未实际施加或回执丢失',t)
                    return
        at=v.when(stopped,begin+50)
        if not (at and v.outcome['status']=='held' and v.outcome['measured_stop'] is True
                and v.frames[-1]['sim_ms']>=begin+1550 and all(stopped(f) for t,f in v.at.items() if t>=at)):
            v.issue('失败','撤权后未在同一任务下实测停稳并持续保持',begin+50)
    except (TypeError,KeyError,IndexError,ArithmeticError,ValueError) as exc:
        v.issue('缺证','求解期限、红区和实际停车的独立证据不完整 '+str(exc),begin)
