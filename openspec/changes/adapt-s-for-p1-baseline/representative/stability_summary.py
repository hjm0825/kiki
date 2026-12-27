"""对逐类对账已核对的组生成原三次判定小计。输入沿用 category_review.render。"""
from collections import Counter


def _check(ok, msg):
    if not ok:
        raise ValueError(msg)


def aggregate(groups, sections):
    """只以独立执行的三次原始位置分组。不得用补测覆盖原判。"""
    totals=Counter()
    leaders={}
    for category,section in sections.items():
        for g in section['groups']:
            base=sorted((r for r in g['slots'] if r['kind']=='original'),key=lambda r:r['slot'])
            _check(len(base)==3,'原始三次不完整')
            first=base[0]['slot']
            cid=base[0]['cid']
            indexed={r['slot']:r for r in groups[cid] if r['kind']=='原始'}
            _check(first not in leaders and sorted(indexed)==[r['slot'] for r in base]
                   ==list(range(first,first+3)),f'{first} 原始位置或组首不一致')
            chosen=any('selection' in r for r in indexed.values())
            actual=[r for r in base if (r['result'] or {}).get('executed') is True]
            _check({r['slot'] for r in actual}=={n for n,r in indexed.items() if 'token' in r or 'interruption' in r}
                   and all(indexed[r['slot']]['status']==r['result']['algorithm'] for r in actual),
                   f'{first} 原始状态与索引不一致')
            totals['全量']+=1
            if len(actual)<3:
                states={r['status'] for r in indexed.values()}
                state=next(iter(states)) if not actual and len(states)==1 else '原始未齐'
                _check(state in ('待接入','延期','不支持','待采集','原始未齐'),f'{first} 缺记录却列入原始实跑')
                totals[state]+=1
                leaders[first]=(category,state)
                continue
            values=[r['result'] for r in actual]
            statuses={r['algorithm'] for r in values}
            mixed=len(statuses)>1
            state='总判定不同' if mixed else '三次均'+values[0]['algorithm']
            totals['三次齐全']+=1
            totals[state]+=1
            totals['含本轮选样' if chosen else '沿用历史']+=1
            if not chosen and mixed:
                totals['历史判定不同']+=1
            extras=[r for r in g['slots'] if r['kind']!='original']
            diag=[r for r in extras if r['kind']=='diagnostic']
            _check(sorted(r['rep'] for r in diag)==(list(range(1,8)) if mixed else []),
                   f'{first} 七次诊断与原始总判定不一致')
            totals['已实跑诊断']+=sum((r['result'] or {}).get('executed') is True for r in diag)
            # 同组可同时有单项差异、七次诊断和普通或关联补测。每组仅归入首个适用分区。
            if mixed:
                reason='原始结果不一致'
            elif g.get('metric_differences'):
                reason='同判有单项差异'
            elif extras:
                reason='同判仅有补测'
            else:
                reason='同判且无单项差异及补测'
            totals[reason]+=1
            leaders[first]=(category,state)
    _check(totals['全量']==len(groups)==len(leaders),'总组数与专项不一致')
    return totals,leaders


def addendum(groups,sections,snapshot):
    totals,leaders=aggregate(groups,sections)
    n=totals['三次齐全']
    mixed=totals['总判定不同']
    differences=totals['同判有单项差异']
    extra=totals['同判仅有补测']
    pending=totals['原始未齐']+totals['待采集']
    result=['','## 原始三次判定小计','',
            f"原始 {totals['全量']:,} 组中，{n} 组有三次独立执行记录，"
            f"其中 {totals['含本轮选样']} 组含本轮选样（103 与续跑的 104、105 同组），"
            f"{totals['沿用历史']} 组全部沿用历史。"
            f"另有不支持 {totals['不支持']} 组、待接入 {totals['待接入']} 组、"
            f"延期 {totals['延期']:,} 组、尚未集齐 {pending} 组。"
            '下表每组只计一次，按组首打开原始三次。补测和诊断不改原始判定。','',
            '| 原始总判定 | 组数 | 组首 |','|---|---:|---|']
    labels=Counter(state for _,state in leaders.values() if state.startswith('三次均') or state=='总判定不同')
    _check(sum(labels.values())==n,'三次判定分组不守恒')
    for state,count in sorted(labels.items()):
        links=[]
        for cat in sections:
            starts=[i for i in sorted(leaders) if leaders[i]==(cat,state)]
            if starts:
                links.append(cat+' '+'、'.join(f'[{i}](review.html#slot={i})' for i in starts))
        result.append(f"| {state} | {count} | {'<br>'.join(links)} |")
    result.extend(['',f"按三次齐全的组核对[稳定性报告]({snapshot}/reports/稳定性.json)。"
                   f"三次总判定不同的 {mixed} 组（含纯历史 {totals['历史判定不同']} 组）"
                   f"应各追加七次，已实跑诊断 {totals['已实跑诊断']}/{7*mixed} 次。"
                   f"总判定相同的组中，{differences} 组单项判定有差异，"
                   f"{extra} 组无单项差异且另有补测。三类去重后共 {mixed+differences+extra} 组。"
                   f"其余 {n-mixed-differences-extra} 组总判定及单项判定均一致且没有追加位置。"
                   '判定相同不说明指标值相同，也不能将三次均未触发计为通过。'])
    return result
