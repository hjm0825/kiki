"""窄通道与动态交互的专项要求。动作生效、平台证据、算法收到以及验收义务分列。"""
from math import isclose

from formal import digest, require


def after(stop,release,marks):
    return any(s['confirmed']>=stop and s['confirmed']<=release and s.get('resume',0)>release
               for s in marks)


def narrow(n,data,triggered):
    m=data['marks']
    signals=data['signals']
    obs=data['receipts']
    transmission=obs['counts']['forwarded'] and obs['counts']['grid']
    verified=obs['linked_ms']
    target=obs.get('required_id')
    if n in (1516,1555,1558,1561,1564,1576,1762,1786,1789):
        start=m.get('trigger')
        finish=min(m.get(k,float('inf')) for k in ('actor_out','crossed','s03_clear','passed'))
        if n==1762:
            linked=start is not None and any(t<start for t in verified.get(target,())) and any(
                t>=start+1000 for t in verified.get(target,()))
        else:
            linked=start is not None and any(start<=t<=finish for t in verified.get(target,()))
    else:
        linked=bool(obs['visible']) and all(verified.get(k) for k in obs['visible'])
    # 有观测却全程没有任何转发需要区分转发缺失与目标未出现。
    platform=[]
    missing=[]
    if obs['visible'] and not transmission:
        platform.append('完整可见窗缺少对象或栅格转发证据')
    if not linked:
        missing.append('同一目标缺可见、转发和决策快照关联')
    gates=data['gates']
    entered='entry' in gates
    passed=entered and 'rear_out' in gates and gates['entry']['ms']<gates['rear_out']['ms']
    checks=dict(confirmed_inputs=linked,drive='moving' in m)
    through=n not in (1561,1576,1786)
    if through:
        checks.update(whole_vehicle_exit=passed,arrival='arrived' in m)
    if n in (652,973,1066,1246,1426,1429,1699,1732,1762):
        checks.update(entry_identified=any(signals.get(k,{}).get('ms',float('inf'))<=m.get('entry',-1)
                                           for k in ('ld_entry','lp_entry')),
                      safe_path='lp_centerline' in signals or 'lp_entry_ready' in signals)
    if n==1696:
        checks.update(single_wall_no_false_gate=not any(k in signals for k in ('ld_entry_ready','lp_entry_ready')))
    if n==973:
        section=data['long_passage']
        times=section['no_end_in_view_ms']
        checks.update(hidden_section_observed=bool(times) and section['both_visible_ms']==times,
                      endpoints_clipped=bool(times) and not section['exposed'],
                      both_walls_tracked=bool(times) and section['both_linked_ms']==times)
        if section['exposed']:
            platform.append('两端均在视域外时观测仍含墙体真端面')
        if not checks['both_walls_tracked']:
            missing.append('两端均在视域外时未核实两墙连续跟踪')
    if n in (1426,1429):
        checks.update(transition='transition_front' in gates and 'transition_rear' in gates)
    if n in (1066,1246):
        checks.update(walls_visible=len(obs['visible'])>=(4 if n==1246 else 2))
    if n==1516:
        checks.update(observed_cross='crossing_visible' in m,cleared='crossed' in m,
                      yielded_then_resumed='crossed' in m and after(m.get('trigger',-1),m['crossed'],data['stops']))
    if n==1555:
        checks.update(wait_at_entrance='actor_out' in m and m.get('entry',-1)>m['actor_out']
                      and after(max(m.get('trigger',float('inf')),m.get('actor_visible_before_entry',float('inf'))),
                                m['actor_out'],data['stops']),
                      passage_after_yield='moving_after_actor_out' in m)
    if n==1558:
        checks.update(meeting='actor_visible' in m and 'passed' in m)
    if n==1561:
        checks.update(hold=any(s['confirmed']>=m.get('both_in',float('inf')) and 'resume' not in s
                               for s in data['stops']),blockage_report=False)
        missing.append('缺少可与本次会车关联的阻塞报告回执')
    if n==1564:
        checks.update(wait_for_opposing_exit='actor_out' in m and 'moving_after_actor_out' in m
                      and after(m.get('trigger',-1),m['actor_out'],data['stops']))
    if n==1576:
        checks.update(meeting_passed=passed and 'side_by_side' in m and
                      m['side_by_side']<m.get('passed',-1))
        if not checks['meeting_passed'] and any(s['confirmed']>=m.get('both_in',float('inf'))
                                               and 'resume' not in s for s in data['stops']):
            missing.append('相遇后停车保持，未核实并行通过与整车驶出')
    if n==1762 and 'trigger' in m:
        t=m['trigger']
        recovered=data['missed_ms']==list(range(t,t+1000,50)) and not any(
                       '漏检或恢复不完整' in x for x in data['gaps'])
        checks.update(wall_restored=recovered)
        triggered=triggered and recovered
        if not recovered and data['timeline']['last']>=t+1000:
            platform.append('实录未达到规定单侧 20 帧漏检并恢复')
    elif data['missed_ms']:
        platform.append('非漏检条件出现目标缺失')
    if n in (1786,1789):
        checks.update(block_received='block_visible' in m,
                      stopped=any(s['confirmed']>=m.get('trigger',float('inf')) for s in data['stops']))
        if n==1786:
            checks['continued_hold']=any(s['confirmed']>=m.get('trigger',float('inf')) and 'resume' not in s
                                         for s in data['stops'])
        else:
            checks['restart_after_clear']='s03_clear' in m and after(m.get('trigger',-1),m['s03_clear'],data['stops'])
    if not all(checks.values()):
        missing.append('尚未核实全部通行、停车或恢复义务')
    return dict(checks=checks,triggered=triggered,platform_issues=platform,issues=missing,
                observed=linked,obligations=bool(triggered and all(checks.values()) and not platform))


def traffic(row,n,data,interaction,triggered):
    """由实测对象与回执复核事件。不把脚本声明、目标初始存在或发送等同于完成交互。"""
    cls=row['clause']
    params=row['params']
    ld=data['ld']
    first=interaction['leader']
    platform=[]
    issues=[]
    moves=interaction['actual_travel_m']>0
    signs=[c['sign'] for c in interaction['changes']]
    stops=interaction['stops']
    end=data['last_ms']
    linked=first in ld['first_forward'] and first in ld['first_matched_ld']
    checks=dict(lead_received=linked,actual_plan=interaction['stats']['target']['n']>0,
                actual_motion='started_ms' in data)
    if first in data['first_visible_ms'] and first not in ld['first_forward']:
        platform.append('可见主目标没有转发回执')
    if not linked:
        issues.append('未见主目标同编号的转发与 P1 输入日志')
    if cls=='Q22.2':
        lead=interaction['stats']['lead']
        triggered=moves and lead['minimum']==lead['maximum']==params['front_mps']
    elif cls in ('Q22.3','Q22.4','Q22.5','Q22.6'):
        sequence={'Q22.3':[-1],'Q22.4':[-1],'Q22.5':[1],'Q22.6':[1,-1]*3}
        triggered=triggered and moves and signs==sequence[cls]
        checks['speed_response']=bool(signs) and all(s['first_same_direction_ms'] is not None
                                                     for s in interaction['changes'])
    elif cls=='Q22.7':
        triggered=triggered and moves
        checks['bend_observed']=data.get('curve_stage')=='弯后'
        checks['both_through']=all(item['samples'] and item['follow_intervals']>0
            for phases in interaction['phases'].values() for item in phases.values())
    elif cls=='Q22.9':
        triggered=triggered and len(stops)==1 and 'resume' not in stops[0]
        checks['stopped_with_leader']=bool(stops and 'ego_confirmed' in stops[0] and 'ego_resume' not in stops[0])
    elif cls in ('Q22.10','Q22.11','Q22.12','Q22.13'):
        count=params.get('cycles_count',1)
        triggered=triggered and len(stops)==count and all('resume' in s for s in stops)
        checks['all_cycles']=triggered and all('ego_confirmed' in s and s.get('ego_resume',-1)>=s['resume']
                                                for s in stops)
        if cls=='Q22.12':
            # 允许在许可前移至停车点。实际过点前须核实本次访问的有效命令与回显。
            visits=data.get('visits',{})
            visit=visits.get('visits',{}).get('A.1',{})
            sends=visits.get('sends',[])
            permit=sends[0] if len(sends)==1 else {}
            seq=permit.get('seq')
            before=bool(seq and permit.get('valid') and permit.get('visit')=='A.1'
                        and visit.get('permit_before')==seq and seq in visit.get('echo_before',())
                        and visit.get('cross') is not None and permit['ms']<visit['cross'])
            checks.update(permission_echo=before,permission_used=bool(before and any(
                          v['allowed'] is not None for v in data.get('queue_logs',()))),
                          continued_after_echo=interaction.get('moving_after_echo') is not None)
            if not checks['permission_used']:
                issues.append('未核实本次访问的有效许可、过点前回显与停车点放行日志')
    elif cls=='Q22.14':
        require(n==2269 and params['borrow'] is False and params['preserve_vehicle_id']
                and params['world_failure'],'未接入故障车权限')
        triggered=bool(triggered and moves and interaction['vehicle_preserved'] and len(stops)==1
                       and 'resume' not in stops[0] and stops[0]['stop']<end)
        checks.update(held_behind=bool(stops and 'ego_confirmed' in stops[0] and
                      'ego_resume' not in stops[0] and interaction['final_gap']>0),
                      no_borrow=interaction['first_out'] is None,blockage_report=False)
        issues.append('场景保留故障车原编号，P1 输入没有独立故障字段，阻塞报告须另核')
    elif cls=='Q22.22':
        shifted=interaction['first_shift'] is not None
        changes=ld['follow_transitions']
        start=interaction['first_shift']
        direction=1 if params['side']=='左' else -1
        if 'out_back_m' in params:
            complete=shifted and isclose(interaction['final_y'],3.*direction,abs_tol=1e-7)
            checks['adjacent_did_not_cross']=not interaction['entered_lane']
            checks['no_false_follow']=all(c['target']!=first for c in changes)
            checks['no_false_stop']=not data['stops']
        elif 'at_m' in params:
            complete=shifted and isclose(interaction['final_y'],params['shift_m']*direction,abs_tol=1e-7)
            others={str(v) for v in data['truth']}-{first}
            checks['lead_handover']=bool(complete and interaction['first_out'] is not None and len(others)==1
                and others<=ld['first_matched_ld'].keys() and others<=ld['first_forward'].keys()
                and changes and changes[-1]['target'] in others and changes[-1]['ms']>=start
                and changes[-1]['last_ms']>max(changes[-1]['ms'],interaction['first_out'])
                and changes[-1]['calls']>=2
                and any(a['target']==first and a['ms']<start and a['calls']>=2 for a in changes[:-1]))
        else:
            require('trigger_gap_m' in params and len(data['truth'])==1,'切入参数或车辆数量')
            complete=bool(shifted and interaction['entered_lane'] and interaction['first_overlap'] is not None
                          and isclose(interaction['final_y'],0.,abs_tol=1e-7))
            checks['cut_in_response']=bool(complete and (interaction['first_brake'] is not None or
                    any(c['target']==first and c['ms']>=start for c in changes)))
        triggered=triggered and complete
    elif cls=='Q22.23':
        conflict=interaction['first_conflict']
        clear=interaction['first_free']
        triggered=triggered and conflict is not None and moves
        checks['waited_for_clearance']=clear is not None and interaction['first_ego_cross'] is not None and (
              interaction['first_ego_cross']>clear and interaction['crossing_occupied'] is None
              and interaction.get('first_rear_clear') is not None)
        release=data.get('stop_release',{})
        events=release.get('events',[])
        if events or data['stops']:
            start=data.get('trigger_ms')
            cross=interaction['first_ego_cross']
            released=[e for e in events if e['phase']=='release' and e['matched'] and e.get('held_by')
                      and e['held_by']['target']==first and e['held_by']['in_source']
                      and start is not None and clear is not None and start<=e['held_by']['source_ms']<=clear]
            actual=[s for s in data['stops'] if start is not None and clear is not None
                    and s['confirmed_ms']>=start and s['low_ms']<=clear]
            checks['stop_release_verified']=bool(release.get('verified') and released and cross is not None
                and all(clear<=e['source_ms']<=e['receipt']['ms']<cross for e in released)
                and all(released[-1]['receipt']['ms']<=s.get('resume_ms',-1)<=cross for s in actual))
            if not checks['stop_release_verified']:
                issues.append('缺少可与横穿目标、实际清空和恢复匹配的连续有效决策')
        elif not release.get('counts',{}).get('valid') or release.get('gaps'):
            checks['valid_decisions']=False
        if n==3004 and triggered:
            at=next((r['ms'] for r in data['milestones'] if 'stopped_ms' in r['events']),None)
            start=None if at is None else at+params['drop_after_stop_s']*1000
            length=round(params['drop_s']*1000)
            expected=list(range(start,start+length,50)) if start is not None else []
            drop=data.get('drop',{})
            applied=bool(expected and drop.get('active_ms')==expected and drop.get('released_ms')==[start+length])
            complete=applied and data['missed_ms']==expected and not drop['absent_ms']
            checks['drop_then_restore']=complete and data.get('recovered_after_drop')==start+length
            checks['no_false_release']=not any(e['phase']=='release' and e['matched']
                                                 and e['source_ms'] in expected for e in events)
            triggered=triggered and checks['drop_then_restore']
            if not triggered and start is not None and end>=start+length:
                if not applied or sorted(data['missed_ms']+drop['absent_ms'])!=expected:
                    platform.append('横穿规定的 10 帧漏检干预或下一帧撤销与实录不符')
                else:
                    issues.append('干预按期生效并撤销，目标实际可见性不足以核实连续漏检与恢复')
    else:
        raise ValueError('动态义务未接入 '+cls)
    if n!=3004 and data['missed_ms']:
        platform.append('非漏检动态交通出现漏检干预')
    if cls in ('Q22.2','Q22.3','Q22.4','Q22.5','Q22.6','Q22.7'):
        checks['confirmed_follow']=interaction['first_follow_ms'] is not None
        checks['no_unexplained_stop']=not data['stops']
        checks['follow_at_end']=interaction['retained']
        if interaction['retained']:
            issues.append('已分段记录同目标跟随、接近速度及净距波动，稳定性须按实测复核')
    if not all(checks.values()):
        issues.append('动态目标、规划、实际响应或通行义务尚未证实')
    return dict(triggered=triggered,checks=checks,platform_issues=platform,issues=issues,
                observed=linked,obligations=bool(triggered and all(checks.values()) and not platform))
