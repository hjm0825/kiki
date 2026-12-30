"""Q22.15. A complete observation is distinct from a successful restart."""
from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box
from .restart_window import audit, LEAD
from .restart_bound import bound


def _observed(a):
    """Record visible hazards before checking secondary summaries or coverage."""
    allowed = a.p.get('overtake') is True
    for r in a.frames:
        f = r.f
        if f.get('collision') is True or f.get('road_contact') is not None:
            a.bad('实测碰撞或接触路界', r.t)
        if f.get('speed', 0) < 0 or f.get('speed', 0) > 1.5:
            a.bad('实测速度越过前进行驶或场景限速', r.t)
        if any(x < 150 or x > 350 or y < 398.5 or y > 404.5 for x,y in r.body):
            a.bad('整车实测越出道路边界', r.t)
        lead = r.entities.get(str(LEAD))
        if type(f.get('clearance')) in (float,int) and f['clearance'] < .1:
            a.bad('实测净距小于 0.1 米', r.t)
        if lead and convex_polygons_distance(r.body,box(lead)) < .1:
            a.bad('重算整车与前车轮廓净距小于 0.1 米', r.t)
        leaving = any(y > 401.5 for _,y in r.body) or r.lp.get('intent') in ('OVERTAKE','AVOID')
        if leaving and r.fresh and r.ld.get('left') is False:
            a.bad('已实收禁借却选择左绕或越线', r.t)
        if not allowed and (r.lp.get('intent') == 'OVERTAKE' or r.ld.get('overtake') is True):
            a.bad('禁止超车时放开超车权限或选择超越', r.t)
        if r.lp.get('intent') == 'OVERTAKE' and r.ld.get('overtake') is False:
            a.bad('当拍未获超车许可却选择超车', r.t)
        if leaving and f'wait_reason_unverified:{LEAD}' in r.lp.get('diagnostics',()):
            a.bad('同目标停因仍待核实就已借道或发出绕行计划', r.t)
        if f.get('failed'):
            a.fail('保留执行失败原判 '+str(f['failed']), r.t)


def assess(a):
    _observed(a)
    if not bound(a.case):
        a.safety_gap('缺少前车起步原始位置或条件绑定')
        return
    frames = [r.f for r in a.frames]
    try:
        if not a.trigger or not a.permits:
            raise ValueError('缺少实际触发记录或独立许可回显')
        p = audit(a.case,frames,a.outcome,a.trigger,a.permits)
    except (ValueError, TypeError, KeyError, ArithmeticError, IndexError, AttributeError) as error:
        # A damaged installation or ledger never erases a measured return
        # hazard. This fallback can preserve a negative, never issue credit.
        from .restart_projection import audit as project
        from .restart_response import response
        try:
            phase = project(a.case,frames,None,allow_partial=True)
            if phase['triggered']:
                for issue in response(a.case,frames,phase)['violations']:
                    a.bad(issue['reason'],issue['ms'])
        except (ValueError, TypeError, KeyError, ArithmeticError, IndexError, AttributeError):
            a.miss('无法完整重算实际跨线与前车速度')
        a.safety_gap('前车起步许可回显、全窗或扫掠证据不足 · '+str(error)[:140])
        return
    g = p['geometry']
    a.events.update(timed_follow=p, leader=p['leader'], lead_received_ms=p['lead_received_ms'],
                    follow_samples=p['follow_samples'], stationary={k:p[k] for k in
                    ('accepted_brake_ms','applied_brake_ms','zero_ms','c1_stop_ms','business_stop_ms')})
    # No preannounced motion or confirmed stop cause is available on this input.
    # Neither a lane grant nor the expiry of the review timer resolves that cause.
    if p['departure_attempt_ms'] is not None:
        a.safety_gap('驶出前缺排除等待义务、整段预测扫掠与回归可行性证据', p['departure_attempt_ms'])
    if not g['triggered']:
        reason = ('停因复核仍未排除等待义务，观察窗内未达到指定阶段'
                  if p['first_review_ms'] is not None and p['departure_attempt_ms'] is None
                  else '观察窗内未到达同时满足轮廓与借道条件的起步位置')
        a.absent(reason+' · '+g['phase'], p['first_review_ms'] if p['first_review_ms'] is not None else a.end)
        if p['departure_attempt_ms'] is None:
            if not p['stopped'] or any(p[k] is None for k in
                    ('first_hold_ms','accepted_brake_ms','applied_brake_ms','zero_ms','c1_stop_ms','business_stop_ms')):
                a.safety_gap('缺少跟停制动、下一拍施加、实测停稳或业务反馈')
            else:
                for r in a.frames:
                    if r.t >= p['zero_ms']:
                        a.hold(r, '未知停因仍在等待')
                        if r.v > 0 or r.control['target_speed'] > 0:
                            a.bad('同一前车仍静止且停因未明，主车停下后再次启动', r.t)
                            break
        return
    a.start(g['trigger_ms'], '同拍实测轮廓达到指定借道阶段')
    if g['ramp_samples'] < 40:
        a.miss('合法触发后观察窗余量不足，未核实完整 40 拍加速', g['trigger_ms'])
    response = p['response']
    if response['review_ms'] is not None and response['applied_ms'] is not None:
        a.response(a.by_ms[response['review_ms']], '前车实际起速后同一目标的运动观测与控制响应')
    for issue in response['missing']:
        a.miss(issue['reason'], issue['ms'])
    for issue in response['violations']:
        a.bad(issue['reason'], issue['ms'])
    if not response['complete']:
        a.safety_gap('未核实动态冲突、继续和中止方案、整车扫掠或回归安全', g['trigger_ms'])
    a.result.update(bypass_ms=g['first_line_crossing_ms'], returned_ms=response['returned_ms'])
