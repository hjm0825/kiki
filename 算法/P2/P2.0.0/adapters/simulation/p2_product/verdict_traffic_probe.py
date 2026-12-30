"""Q22.24. Audit the billed motion and independent NAV lock over the original stream."""
from math import hypot, remainder, sin, tau
from .verdict_traffic import STEP,number


def _same_action(a,event):
    kind=a.p.get('event')
    wanted={'同一事件重入':'reenter','重规划':'replan','暂停再恢复':'pause'}.get(kind)
    if not kind:return
    packets=[(r,r.world.get('s04') or {}) for r in a.frames]
    threshold=a.p['probe_m']
    first=next(((r,x) for r,x in packets if (x.get('probe') or {}).get('probe_m',0.)>=threshold-1.e-9),None)
    if first is None:
        a.absent('没有达到干预所需的实际探行距离')
        return
    row,x=first
    t=row.t
    if x.get('trigger_ms')!=t-STEP or x['probe'].get('source_ms')!=t-STEP:
        a.absent('探行干预未紧随实测距离到线帧',t)
    if wanted:
        commands=[(r.t,s['probe_action']) for r,s in packets if s.get('probe_action')]
        if len(commands)!=1:
            a.absent('未取得唯一探行干预请求',t)
            return
        stamp,cmd=commands[0]
        if (stamp!=t or cmd.get('source_ms')!=t or cmd.get('action')!=wanted or
                not isinstance(cmd.get('id'),str) or not cmd['id'].strip()):
            a.absent('探行干预请求动作、身份或时刻不符',stamp)
            return
        # The recorded world action alone cannot prove that the request
        # reached NAV. Match the actual input address and issuance frame.
        signal=row.scene.get('probe_input') or {}
        h=signal.get('header') or {}
        if not (signal.get('event')==event and signal.get('id')==cmd['id'] and signal.get('action')==wanted
                and signal.get('cleared') is False and signal.get('wait_ms')==a.p['comparison']['wait_s']*1000
                and h.get('source')=='navigation' and h.get('context')==row.p.get('context')
                and h.get('instance')==row.p.get('context',{}).get('task') and h.get('stamp_ms')==t
                and h.get('sequence')==t//STEP+1 and h.get('expires_ms',-1)>t):
            a.miss('世界动作与当拍 NAV 原始探行输入未一一对应',t)
        received=[(r,v) for r,_ in packets if (v:=r.product.get('visibility_wait') or {}).get('action_id')==cmd['id']]
        ack=next(((r,v) for r,v in received if r.t>=t and r.ack and v.get('event')==event and
                  v.get('accepted') is True and v.get('reason')),None)
        a.events['probe_action']=dict(cmd,accepted_ms=ack[0].t if ack else None,
                                        reason=ack[1]['reason'] if ack else None)
        if not ack:a.miss('探行干预缺同事件 NAV 实收与同拍 C1 接受',t)
        if wanted=='pause':a.miss('仿真暂停需另核冻结时钟与复开原始证据',t)
        if wanted=='replan' and not any(
                r.t>=t and r.product.get('replan') for r,_ in packets):
            a.miss('缺实际重规划尝试和结果',t)
        return
    prior=a.by_ms.get(t-STEP)
    nxt=a.by_ms.get(t+STEP)
    old=str((prior.world.get('s04') or {}).get('screen_id')) if prior else None
    new=str(x.get('screen_id'))
    if not prior or old not in prior.seen:
        a.miss('探行干预前未实收遮挡对象',t)
        return
    if kind=='遮挡目标换号':
        if old==new or old in row.seen or new not in row.seen:a.absent('遮挡目标编号未实际切换',t)
        elif old not in prior.entities or new not in row.entities:a.miss('缺少换号前后实物',t)
        elif any(prior.entities[old].get(k)!=row.entities[new].get(k)
                 for k in ('kind','x','y','length','width','yaw')):
            a.absent('换号时遮挡者几何或类别变化',t)
    elif kind=='丢失一帧观测':
        if old!=new or old not in row.entities or old in row.seen or not nxt or old not in nxt.seen:
            a.absent('未在同一遮挡实体下实际丢失一帧后复获',t)
        if row.lp.get('intent')=='CREEP' or row.drive:a.bad('观测丢失时继续探行',t)
    else:a.miss('探行干预尚无独立核对方法',t)
    a.events['probe_action']=dict(action=kind,source_ms=t,before=old,after=new)


def _travel(a,limit,event):
    """Independently sum the driven arcs including braking, without LP accounting."""
    start=a.result['trigger_ms']
    if start is None:return
    total=0.
    reached=None
    prev=a.by_ms[start]
    for r in a.frames:
        if r.t<start or limit is not None and r.t>limit:continue
        h=abs(remainder(r.f['yaw']-prev.f['yaw'],tau))*.5
        total+=hypot(r.x-prev.x,r.y-prev.y)*(h/sin(h) if h else 1.)
        prev=r
        if 'probe_m' in a.p and reached is None and total>=a.p['probe_m']-1.e-9:reached=r.t
        view=r.scene.get('occlusion') or {}
        nav=r.product.get('visibility_wait') or {}
        budget=a.p['comparison']['max_m']
        if view:
            if (view.get('event')!=event or view.get('max_travel_m')!=budget or
                    view.get('max_speed_mps')!=a.p['comparison']['suggest_mps']):
                a.miss('实际探行事件身份或配置与冻结条件不符',r.t)
            if not number(view.get('travelled_m')) or abs(view['travelled_m']-total)>1.e-7:
                a.miss('输入探行里程与实测车辆运动不符',r.t)
        if nav.get('event')!=event or not number(nav.get('remaining_m')) or abs(
                nav['remaining_m']+total-budget)>1.e-7:
            a.miss('NAV 余额与实测累计探行里程不一致',r.t)
        if r.lp.get('intent')=='CREEP':
            if not r.planned or not r.ack:a.miss('探行意图缺当拍有效轨迹或 C1 接受',r.t)
            if (view.get('permitted') is not True or view.get('odometry_valid') is not True or
                    not number(view.get('verified_space_m')) or view['verified_space_m']<=0):
                a.bad('无有效探行授权或已验证空间下发探行',r.t)
        if total>a.p['comparison']['max_m']+1e-7:a.bad('含制动段的独立实驶探行越过额度',r.t)
        if r.v>a.p['comparison']['suggest_mps']+1e-9:a.bad('探行实速超过适用上限',r.t)
    a.events['measured_probe_m']=total
    if 'probe_m' in a.p:
        a.events['measured_probe_threshold_ms']=reached
        if reached is None:a.absent('实测轨迹未达到声明的干预里程')
        elif a.events.get('probe_action',{}).get('source_ms')!=reached+STEP:
            a.absent('干预时刻与独立实测到线时刻不符',reached)
    if limit is not None and abs(total-a.events['budget_at_stop']['probe_m'])>1e-7:
        a.miss('含制动段的实测里程与停稳额度不一致',limit)


def check_wait(a,event,limit,clear):
    cfg=a.p['comparison']
    timeout=round(cfg['wait_s']*1000)
    _same_action(a,event)
    _travel(a,limit,event)
    if a.p.get('restriction') in ('无Traffic许可','停车空间不足'):
        a.absent('尚未核实独立的 Traffic 禁止或停车空间不足激励')
        return None
    if limit is None or limit not in a.by_ms:
        a.absent('未获得到限及本次停稳确认')
        return None
    if not a.by_ms[limit].stopping:a.miss('到限时缺同拍 C1 制动实收',limit)
    delay=a.p.get('clear_delay_s')
    if delay is not None and clear!=limit+round(delay*1000):a.absent('实际遮挡解除时刻不符')
    if delay is None and clear is not None:a.absent('持续遮挡条件提前清除',clear)
    threshold=limit+timeout
    if a.end<threshold and not a.result['recovery']:a.miss('未覆盖完整遮挡等待期限')
    lock=None
    verified=None
    for r in a.frames:
        if r.t<limit:continue
        t=r.t
        world=r.world.get('s04') or {}
        view=r.scene.get('sight') or {}
        packet=r.product.get('visibility_wait') or {}
        if clear is not None and t>=clear and world.get('screen_id') is None:
            if verified is None and view.get('blocked') is False and r.obs.get('complete') is True:
                verified=t
        must_lock=t>=threshold and (verified is None or verified>threshold)
        if must_lock:
            evidence=[x for x in r.product.get('interlocks',[]) if
                      x.get('source')=='navigation' and x.get('reason')=='visibility_timeout' and
                      x.get('level')==3 and x.get('cleared') is False and event and x.get('id') in (event,'navigation/'+event)]
            if len(evidence)!=1:a.miss('未实收本事件独立三级超时锁定或锁定丢失',t)
            elif lock is None:lock=t
            if r.p.get('move'):a.bad('超时后未解除人工锁定却恢复运动授权',t)
            if packet.get('manual') is not True:a.miss('超时后缺人工协助请求',t)
        if verified is not None and not must_lock:break
        if r.lp.get('intent')=='CREEP':a.bad('到限后重新下发探行意图',t)
        a.hold(r,'探行到限或超时锁定')
        if r.v>.05:a.bad('探行到限停稳后再次运动',t)
        if packet.get('event')!=event or packet.get('since_ms')!=limit:
            a.miss('等待事件或到限停稳起点不一致',t)
        remaining=packet.get('remaining_m')
        if not number(remaining) or abs(a.events['budget_at_stop']['remaining_m']-remaining)>1.e-7:
            a.miss('等待期间实测探行余额丢失或重置',t)
        if packet.get('remaining_ms')!=max(0,threshold-t) or (not must_lock and not packet.get('waiting')):
            a.miss('等待倒计时不符或提前退出',t)
    if clear is not None and verified is None:a.miss('实物清除后缺视野恢复实收',clear)
    a.events.update(visibility_timeout_ms=threshold,visibility_lock_ms=lock,verified_clear_ms=verified)
    return verified
