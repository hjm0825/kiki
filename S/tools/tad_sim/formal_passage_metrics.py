"""按 Q28 适用条件列出门洞的实测和缺证。只做单项复算，不签发结果。"""
from campaign_results import judge
from formal import require


def compare(trace,raw,rules):
    require(len(raw)==33 and raw.keys()==rules['metrics'].keys(),'六维指标不完整')
    sweep = trace['sweep']
    final = trace['passage']['final']
    require(final['ms']==50*(sweep['frames']-1),'末帧与扫掠不合')
    measured = {k:dict(v) for k,v in raw.items()}
    def put(k,value,ms,method):
        item = measured[k]
        item.update(raw_value=item['value'],value=value,ms=ms,method=method)
        if value is None:
            item['reason'] = method
        else:
            item.pop('reason',None)

    contacts = [v['ms'] for k,v in sweep['violations'].items() if k.startswith('object_') or k=='sdk_collision']
    uncertain = {x['kind'] for x in sweep['unresolved']}
    if contacts:
        put('collision',max(1,raw['collision']['value'] or 0),min(contacts),'实测或整车扫掠接触，至少一次')
    elif any(k.startswith('object_') for k in uncertain):
        put('collision',None,None,'扫掠未决')
    boundary = sweep['violations'].get('boundary')
    if boundary:
        put('boundary',1,boundary['ms'],'实际路界至少越界一次')
    elif 'boundary' not in uncertain and sweep['minimum']['boundary']['lower_m']>=0:
        put('boundary',0,final['ms'],'整车扫掠均在实际路界内')
    else:
        put('boundary',None,None,'扫掠未决')
    if trace['arrived']:
        put('arrival_error',trace['goal_error_m'],final['ms'],'到达后轴到目标直线距离')
        measured['arrival_error']['samples'] = 1
    skip = dict(recovery='无故障恢复事件',wrong_restart='无故障恢复事件',unauthorized='无区域放行',
                switches='无指定借道换侧',detour='无闭合绕行段',clearance='窄通道按专项实测净距',
                completion='待核可行性与通行义务',duration='通行边界观察',mean_speed='通行边界观察',
                wait='未独立识别可避免等待')
    if not trace['arrived']:
        skip['arrival_error'] = '未到达'
    findings = {}
    for k,item in measured.items():
        if k in skip:
            continue
        ref = rules['metrics'][k]
        if k=='accel' and item['value'] is not None and 3<item['value']<=3+1e-12 and ref['limit']==3:
            item = dict(item,value=3)
        findings[k] = judge(item,ref)
    return dict(values=measured,verdicts=findings,excluded=skip,
                failures={k:measured[k]['ms'] for k,s in findings.items() if s=='失败'},
                missing=[k for k,s in findings.items() if s=='证据不足'])


def peak(run,metric):
    """独立核对加加速度峰值前后原始帧，保留请求与实际运动的区分。"""
    t = metric['ms']
    require(type(t) is int and t>=50 and t%50==0,'加加速度时刻')
    samples = []
    for ms in (t-50,t):
        frame = run.at(ms,observed=True)
        require(frame['status']=='ok' and frame['sample_ms']==ms and not frame['gaps'],'峰值帧缺证')
        f = frame['frame']
        command = f['control']
        tracker = f['outputs'].get('tracker') or {}
        samples.append(dict(ms=ms,speed=f['speed'],acceleration=f['acceleration'],accepted=command['accepted'],
                            sequence=command['sequence'],reason=command['reason'],
                            tracking=tracker.get('reason') if tracker.get('sequence')==command['sequence'] else None))
    require(abs(abs(samples[1]['acceleration']-samples[0]['acceleration'])*20-metric['value'])<=1e-10,
            '加加速度与原始相邻帧不符')
    return samples
