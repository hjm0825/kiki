"""Q28-R1 的报告分区。冻结分母、代表集和附加任务分别统计。"""
from collections import Counter
import json
from pathlib import Path

from formal import BATCH, digest, require
from representative import CHECKPOINT, VERSION, read

SELECTION = 'd442235f96034ae8b36e0e21c54afc6abf95a7c96a24e9f6504bb0fbc716ae5b'


def holder(state):
    """正式库和只读桌面均按显式票据选择。旧批次不借用后来生成的选样。"""
    if state.name!='tad-sim' or len(state.parents)<5:
        return
    out = state.parents[2]
    root = out.parents[1]
    if out.name.startswith('s-replay-') and (out/'viewer.json').is_file():
        name = read(out/'viewer.json')['folder']
        require(Path(name).name==name and name.startswith('s-q11-'), '只读来源不符')
        out = root/'runs'/name
    if not out.name.startswith('s-q11-'):
        return
    start = root/'runs/s-q11-dwv8dk5j'
    previous = out/'S/runs/tad-sim/prior-archives.json'
    ancestor = str(start/'S/runs/tad-sim') in (read(previous) if previous.is_file() else [])
    if not ancestor and not ((out/'prepare').is_file() and (out/'prepare').stat().st_size):
        return
    require(ancestor and (start/'after.json').is_file() and out.resolve(strict=True)==out and
            (out/'prepare').is_file() and read(out/'prepare')['selection']==SELECTION and
            read(out/'prepare')['out']==out.name,'选样身份不符')
    return out


def source(state):
    out=holder(state)
    if out:
        return out.parents[2]/'openspec/changes/adapt-s-for-p1-baseline/representative'


def deployment(state, bindings):
    """只读当前批次的派车凭证、登记和专项重开记录。历史报告不借用新代码的可用范围。"""
    folder=holder(state)
    ticket=read(folder/'prepare')
    result=dict(bound=bindings, blocked={}, detached=set(), current=None)
    if 'stage_index' not in ticket:
        return result
    require(ticket['out']==folder.name and ticket['preview_only'] is False,'不能以演练签发实测报告')
    result['blocked']={n:v for v in ticket['blocked'] for n in v['slots']}
    result['current']=ticket['stage_index']
    if (folder/'dispatch').is_file():
        proof=read(folder/'deployment.json')
        require(read(folder/'dispatch')==ticket==proof['ticket'],'重开与部署凭证变化')
        from representative_guard import events
        detached=[e['entry'] for e in events(folder) if e['event']=='专项重开']
        require(len(detached)==proof['checks']['detached'] and
                sorted(v['frozen_cid'] for v in detached)==(ticket['reopen'] if ticket['stage_index'] else []),
                '专项重开凭证不符')
        for item in detached:
            cid=item['frozen_cid']
            require(item['implementation']==ticket['implementation'] and
                    (cid not in bindings or digest(item)==bindings[cid]),'已绑定条件与原生重开不一致')
            result['detached'].add(cid)
    return result


def partition(directory, rows):
    plan = read(directory/'selection.json')
    deferred = [json.loads(s) for s in (directory/'deferred.jsonl').read_text().splitlines()]
    require(digest(plan)==SELECTION and plan['batch']==BATCH and plan['checkpoint']==CHECKPOINT
            and plan['version']==VERSION and digest(deferred)==plan['deferred_digest'],'选择或延期凭证变化')
    original = {r['slot']:r for r in rows if r['kind']=='original'}
    require(sorted(original)==list(range(1,4027)) and len(original)==sum(r['kind']=='original' for r in rows),
            '代表批次原始分母变化')
    frozen = plan['positions']
    require(sorted(sum(frozen.values(),[]))==sorted(original), '冻结分区重叠或遗漏')
    picked = {n:g for g in plan['groups'] for n in g['slots']}
    delays = {d['slot']:d for d in deferred}
    require(len(picked)==311 and len(delays)==len(deferred)==3363 and list(delays)==frozen['延期']
            and list(picked)==frozen['首段待准入']+frozen['待接入'], '代表、延期与原始位置不符')
    before = set(frozen['实跑'])
    gaps = set(frozen['缺口'])
    for n,r in original.items():
        result = r['result']
        require(r['batch']==BATCH and r['rep']==(n-1)%3+1 and digest(r['data'])==r['cid'], '原始编号或条件变化')
        if n in before or n in gaps:
            require(result and (result['executed'] is (n in before))
                    and (n not in gaps or result['algorithm']=='不支持' and result['proof']), '历史分区不符')
        elif n in delays:
            d = delays[n]
            require(result is None and d['cid']==r['cid'] and d['rep']==r['rep']
                    and d['params']==r['data']['params'], '延期位置已有结果或条件不一致')
        else:
            require(picked[n]['cid']==r['cid'] and picked[n]['condition']==r['data'] and
                    (result is None or result['executed'] and result['locked']), '代表位置与条件不符')
    return original, picked, delays, plan


def access(selected, deployment):
    """五个互斥状态。场景已绑定也不等于该位置有实测。"""
    buckets={k:[] for k in ('实跑','已绑定待跑','专项重开待绑定','待原生预检','待接入')}
    reasons={}
    for r in selected:
        n,cid=r['slot'],r['cid']
        if r['result']:
            require(cid in deployment['bound'] and n not in deployment['blocked'],'实跑缺少当前场景身份')
            level='实跑'
        elif n in deployment['blocked']:
            detail=deployment['blocked'][n]
            require(detail['category']==r['data']['category'] and n in range(detail['first'],detail['first']+3)
                    and detail['reasons'] and cid not in deployment['bound'],'待接入依据或场景绑定不符')
            level='待接入'
            reasons[str(n)]=detail['reasons']
        elif cid in deployment['bound']:
            level='已绑定待跑'
        elif cid in deployment['detached']:
            level='专项重开待绑定'
        elif deployment['current'] is None and r['data']['category'] not in ('S01','S02'):
            level='待接入'
            reasons[str(n)]=['本次部署仅限 S01、S02']
        else:
            level='待原生预检'
        buckets[level].append(n)
    return dict(positions=buckets, reasons=reasons, stage_index=deployment['current'])


def differences(group):
    original=sorted((v for v in group['slots'] if v['kind']=='original'),key=lambda v:v['rep'])
    if len(original)!=3 or not all((v['result'] or {}).get('executed') for v in original):
        return {}
    statuses=[]
    for r in original:
        if r['slot'] in (3943,3945):
            from representative_interruption import SLOTS
            SLOTS[r['slot']].check_result(r['result'])
            statuses.append(None)
        else:
            statuses.append(r['result']['verdicts'])
    keys=sorted(set().union(*(v for v in statuses if v is not None)))
    values={k:['执行中断，未判定' if v is None else v.get(k,'不适用') for v in statuses] for k in keys}
    return {k:v for k,v in values.items() if len(set(v))>1}


def summary(rows,picked,delays,context=None):
    from formal_reports import rollup
    selected = [r for r in rows if r['slot'] in picked]
    preserved = [r for r in rows if r['slot'] not in picked and r['slot'] not in delays]
    deferred = [delays[r['slot']] for r in rows if r['slot'] in delays]
    complete = [r for r in selected if r['result']]
    ready = [r for r in selected if not r['result'] and picked[r['slot']]['stage']=='首段待准入']
    unbound = [r for r in selected if not r['result'] and picked[r['slot']]['stage']=='待接入']
    require(len(rows)==len(preserved)+len(deferred)+len(complete)+len(ready)+len(unbound),
            '原始分区不守恒')
    result=dict(version=VERSION, historical=rollup(preserved), selected=rollup(selected),
                deferred=len(deferred), priority=Counter(d['priority'] for d in deferred),
                pending_first=[r['slot'] for r in ready],pending_later=[r['slot'] for r in unbound],
                needs_review=[r['slot'] for r in complete if r['result']['platform']!='通过'
                              or not r['result'].get('triggered') or r['result'].get('drift')
                              or r['result']['algorithm'] in ('证据不足','待判定','场景无效','执行中断')],
                selection_rate=100*len(complete)/len(selected) if selected else None)
    if context is not None:
        result['access']=access(selected,context)
    return result


def investigate(rows,groups):
    """只列实际发生的缺证。原始结论、七次诊断、停派修复和普通补测都不相互覆盖。"""
    by_cid={g['cid']:[] for g in groups}
    for item in rows:
        if item['cid'] in by_cid:
            by_cid[item['cid']].append(item)
    result=[]
    for g in groups:
        batch=sorted(by_cid[g['cid']],key=lambda x:x['slot'])
        primary=[v for v in batch if v['kind']=='original']
        if not primary:
            continue
        problems=[v for v in primary if v['result'] and (not v['result'].get('triggered')
                  or v['result']['platform']!='通过' or v['result']['algorithm'] in
                  ('证据不足','待判定','执行中断','场景无效','未触发'))]
        if not problems:
            continue
        extra=[v for v in batch if v['kind']!='original']
        missing=[v['slot'] for v in batch if not v['result']]
        status='仍待追查'
        if missing:
            status='仍有待执行位置'
        elif not extra and len(primary)==3 and len({v['result']['algorithm'] for v in primary})==1 and all(
                v['result']['algorithm'] in ('未触发','证据不足') and v['result']['platform']=='通过'
                and not any(v['result'].get(k) for k in ('halt','drift','rejected','actual_failures'))
                for v in primary):
            status=f"三次均{primary[0]['result']['algorithm']}，待补测"
        elif extra:
            valid=[v for v in extra if v['result']['platform']=='通过' and v['result'].get('triggered')
                   and v['result']['algorithm'] in ('失败','通过')]
            status='追加实录已有触发，保留原判' if valid else '追加后仍未核清'
        result.append(dict(first=g['first'],category=g['condition']['category'],cid=g['cid'],state=status,
                           trigger=g['condition']['trigger'],evidence=g['condition']['evidence'],
                           original=[v['slot'] for v in problems],pending=missing,
                           retests=[v['slot'] for v in extra if v['kind']=='retest'],
                           diagnostics=[v['slot'] for v in extra if v['kind']=='diagnostic']))
    return result


def static_receipts(items):
    records=[]
    for item in items:
        v=item['result']
        if not v or not v.get('executed') or item['data']['category'] not in ('S01','S02'):
            continue
        review=v.get('review') or {}
        objects=review.get('objects',{})
        for key,value in sorted(objects.items()):
            records.append(dict(slot=item['slot'],token=v['run_id'],triggered=v.get('triggered'),
                           target=key,visible_ms=value.get('visible'),forwarded_ms=value.get('forwarded'),
                           first_stop_ms=review.get('frames',{}).get('stopped'),
                           final_low_since_ms=review.get('final_low_since'),
                           clearance_lower_m=value.get('clearance_lower_m')))
    return records


def attach(directory, rows, reports, context=None):
    original,picked,delays,plan = partition(directory,rows)
    reports['基线总览']['representative']=summary(list(original.values()),picked,delays,context)
    follow=investigate(rows,plan['groups'])
    reports['基线总览']['representative']['investigations']=follow
    stable=[]
    for category, section in reports['九类专项'].items():
        items=[r for r in original.values() if r['data']['category']==category]
        section['representative']=summary(items,picked,delays,context)
        section['representative']['investigations']=[v for v in follow if v['category']==category]
        if category in ('S01','S02'):
            section['representative']['static_receipts']=static_receipts([v for v in items if v['slot'] in picked])
        for group in section['groups']:
            changes=differences(group)
            if changes:
                group['metric_differences']=changes
                group['tags']=sorted(set(group['tags'])|{'单项差异'})
            if changes or '不一致' in group['tags'] or any(s['kind']!='original' for s in group['slots']):
                stable.append(group)
    reports['稳定性']=stable
    reports['基线版本']['representative']=dict(version=VERSION,checkpoint=CHECKPOINT,
        selection=SELECTION,deferred_digest=plan['deferred_digest'],deferred_count=len(delays),
        groups=[{k:g[k] for k in ('first','slots','focus','reason','cid')} for g in plan['groups']],
        scope='代表性基线，延期位置无结果。通过率仍以全部原始位置为分母。')
