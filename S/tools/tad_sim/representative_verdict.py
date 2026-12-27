"""Q28-R1 后段验收。保留六维原值，安全事件、实测门限、场景义务分开存账。"""
from campaign_results import SAFETY,assess
from formal import require,digest


def applicability(row,data):
    category,clause=row['category'],row['clause']
    skip=dict(duration='非普通自由通行 80 米任务',mean_speed='非普通自由通行 80 米任务',
              wait='未独立识别可避免等待',detour='无已闭合自由绕行段',
              switches='无可确认的同区绕障换侧',wrong_restart='无须停车的故障恢复事件',
              recovery='无规定恢复事件',unauthorized='无独立区域或禁借分界',
              completion='须按场景核对可行性及通行义务')
    if category=='S04':
        skip['completion']='定时观察，另核动态交互义务'
    if category in ('S03','S04','S06'):
        skip['clearance']='窄通道、动态交互和月台按专项净距核对'
    elif not data.get('has_obstacles'):
        skip['clearance']='未设置通用静障净距检查对象'
    if not data['arrived']:
        skip['arrival_error']='未到达'
    if clause in ('Q21.9','Q21.16') and ('s03_clear' in data['frames'] or 'crossed' in data['frames']):
        skip.pop('recovery')
    if clause in ('Q22.10','Q22.11','Q22.12','Q23.1','Q23.5','Q23.6','Q24.6',
                  'Q26.2','Q27.4','Q27.5','Q27.6'):
        skip.pop('recovery',None)
    if category=='S09':
        skip.pop('wrong_restart')
    if category=='S08':
        skip.pop('unauthorized')
    if category=='S05' or clause in ('Q22.12','Q24.7') or 'no_borrow' in data['sweep']['minimum']:
        skip.pop('unauthorized')
    if data.get('require_arrival'):
        skip.pop('completion')
    if data.get('ordinary_free_route'):
        for k in ('mean_speed','duration'):
            skip.pop(k)
    if data.get('closed_avoidance'):
        skip.pop('switches')
        if data.get('ordinary_free_route'):
            skip.pop('detour')
    return skip


def evaluate(row,result,metrics,rules,data):
    from representative_evidence import mode
    require(len(metrics)==33 and metrics.keys()==rules['metrics'].keys() and
            data['mode']==mode(row),'六维门限或世界模式不符')
    marks=data['frames']
    last=marks['last']
    scan=data['sweep']
    require(result['last_ms']==last==50*(scan['frames']-1) and data['count']==scan['frames']
            and result['outcome']['arrived']==data['arrived'] and result.get('executed') is True
            and all(type(t) is int and 0<=t<=last and t%50==0 for t in marks.values()),
            '实测时间、任务状态或扫掠帧数')
    excluded=applicability(row,data)
    values={k:dict(v) for k,v in metrics.items()}

    def record(k,value,t,method,n=None):
        raw=metrics[k]
        require(method and (t is None and value is None or type(t) is int and 0<=t<=last and t%50==0),
                '复核指标没有真实来源帧')
        v=values[k]
        v.update(value=value,ms=t,raw_value=raw['value'],raw_ms=raw['ms'],raw_method=raw['method'],
                 method=method,samples=scan['frames'] if n is None else n)
        if value is None:
            v['reason']=method
        else:
            v.pop('reason',None)
        if k in SAFETY:
            v['frames']=[] if not value else [t]

    if data['arrived']:
        record('arrival_error',data['goal_error_m'],last,'到达后轴至场景目标欧氏距离',1)
    uncertain={u['key'] for u in scan['unresolved']}
    data['unresolved_sweep']=scan['unresolved']
    contacts=scan['contacts']
    def vehicle(k):
        return k.startswith(('object_','wall_')) or k=='sdk_collision'
    hits=[v['ms'] for k,v in contacts.items() if vehicle(k)]
    if 'collision' in marks:
        hits.append(marks['collision'])
    raw=metrics['collision']
    if raw['value']:
        hits.append(raw['ms'])
    require(not result['outcome']['collision'] or hits,'SDK 锁存碰撞没有来源帧')
    if hits:
        record('collision',max(1,raw['value'] or 0),min(hits),'实测或连续扫掠接触，按首次计')
        record('clearance',0.,min(hits),'整车与真值实体接触')
    elif any(vehicle(k) for k in uncertain):
        record('collision',None,None,'连续扫掠存在未决区间')

    for key,name,what in (('boundary','boundary','物理路界'),('no_borrow','unauthorized','禁借分界')):
        if key=='no_borrow' and key not in scan['minimum']:
            require(key not in contacts and key not in uncertain,'无分界却报告越线')
            continue
        require(key in scan['minimum'],'缺少整车路界扫掠')
        if key in contacts:
            record(name,1,contacts[key]['ms'],what+'整车越线，按首次计')
        elif key not in uncertain and scan['minimum'][key]['lower_m']>=0:
            record(name,0,last,what+'整车连续扫掠未越线')
        else:
            record(name,None,None,what+'扫掠有未决区间')
    # 实录中的独立业务安全事件不能被几何检查的零值或另一停因覆盖。
    for k,finding in data.get('business_metrics',{}).items():
        require(k in ('unauthorized','wrong_restart','recovery','wrong_decision','invalid_stop','response')
                and k not in excluded and finding['samples']>0,'未声明或无样本的业务指标')
        current=values[k]
        if k in SAFETY and current['value'] and (not finding['value'] or current['ms']<=finding['ms']):
            continue
        if k=='unauthorized' and 'no_borrow' in scan['minimum'] and current['value'] is None and not finding['value']:
            continue
        record(k,finding['value'],finding['ms'],finding['method'],finding['samples'])
    for k in SAFETY:
        raw=metrics[k]
        if raw['value'] and (not values[k]['value'] or raw['ms']<values[k]['ms']):
            values[k]=dict(raw)
        if values[k]['value']:
            excluded.pop(k,None)
    failures={k:values[k]['ms'] for k in SAFETY if values[k]['value']}
    require(all(type(t) is int and t%50==0 and 0<=t<=last for t in failures.values()),'安全失败未关联原帧')
    if 'boundary' in failures:
        data['boundary']=[failures['boundary']]
    compare=dict(values)
    active={k:v for k,v in rules['metrics'].items() if k not in excluded}
    acc=values['accel']['value']
    if acc is not None and 3.<acc<=3.+1e-12 and active['accel']['limit']==3.:
        compare['accel']=dict(values['accel'],value=3.)
        data['accel_roundoff_mps2']=acc-3.
    issues=data['issues']
    drift=data['drift']
    triggered=data['triggered']
    require(type(drift) is bool and type(triggered) is bool,'实测触发或条件漂移标志')
    platform='场景无效' if drift else '通过'
    reason='、'.join(issues) or result.get('reason','')
    mandatory=data.get('obligations') is True and data['observed'] and not issues and not uncertain
    failed=result['outcome']['status']=='failed' or data.get('task_failed') is True
    facts=dict(result,platform=platform,triggered=triggered,condition=digest(row),review=data,drift=drift,
               actual_failures=failures,task_failed=failed,reason=reason,
               not_applicable=excluded,obligations=mandatory)
    if drift or uncertain or data.get('platform_gap'):
        if not drift:
            facts.update(platform='证据不足')
        facts['halt']=reason or '安全区间或平台回执未决'
    if not data['observed']:
        facts['input_unconfirmed']=True
    answer=assess(facts,compare,dict(rules,metrics=active))
    if failures:
        key=min(failures,key=failures.get)
        answer.update(algorithm='失败',reason=key,ms=failures[key])
    elif (answer['platform']=='通过' and triggered and answer['algorithm']=='待判定'
          and result['outcome']['status']=='timeout'):
        for k,status in answer['verdicts'].items():
            if status=='失败' and values[k]['ms'] is not None:
                answer.update(algorithm='失败',reason=k+' 未达标',ms=values[k]['ms'])
                break
    if answer['algorithm']=='失败' and answer['reason'].startswith(('planning.','control.')):
        answer['reason']+='（协调器实测，含调度及录制开销）'
    answer['metrics']=values
    data['pending_metrics']=[k for k,v in answer['verdicts'].items() if v in ('待判定','证据不足')]
    return answer
