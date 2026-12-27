"""由同一关闭快照复算九类的分母、选中位置、附加记录和差异。"""
import argparse
from collections import Counter,defaultdict

from review_index import CATEGORIES, EVIDENCE, HERE, METRICS, build, check, read, unique
from stability_summary import addendum


def link(n):
    return f'[{n}](review.html#slot={n})'


def group_by(data):
    selected=read(HERE/'selection.json')['groups']
    planned={n:g['cid'] for g in selected for n in g['slots']}
    rows=unique(data['rows'],'slot')
    check(len(planned)==311 and {n:x['cid'] for n,x in rows.items() if 'selection' in x}==planned,
          '原始选样与报告位置不一致')
    groups=defaultdict(list)
    for entry in rows.values():
        groups[entry['cid']].append(entry)
    check(groups.keys()==data['conditions'].keys(),'专项条件缺失')
    for cid,items in groups.items():
        base=[v for v in items if v['kind']=='原始']
        check(len(base)==3 and [x['rep'] for x in base]==[1,2,3]
              and all(x['slot']==x['first']+x['rep']-1<=4026 for x in base),
              f'{cid} 原始位置、重复号或组首差异')
        for v in items:
            if v['kind']=='补测':
                check(v['parent']<v['slot'] and rows[v['parent']]['cid']==cid,'补测条件不符')
        records=[x for x in items if 'token' in x]
        check(len(records)==len({v['token'] for v in records}) and all(v['count']>0 and
              v['frames'][0][0]==0 and v['frames'][-1][0]==(v['count']-1)*50 for v in records),
              f'{cid} 实录重复或起止帧不符')
        diagnoses=[v for v in items if v['kind']=='诊断']
        different=all(v['status']!='待采集' for v in base) and len({v['status'] for v in base})>1
        check(sorted(v['rep'] for v in diagnoses)==(list(range(1,8)) if different else []),
              f'{cid} 七次追加诊断与原始判定不符')
    return groups


def retest_chains(slots,verified):
    """逐边还原停派和普通补测。若补测又被门控，沿原始关联一直追到末次结果。"""
    rows=unique(slots,'slot')
    halted={n for n,r in rows.items() if (r['result'] or {}).get('halt')}
    children={}
    ordinary=defaultdict(set)
    for n,row in rows.items():
        if row['kind']!='retest':
            check('retest_of' not in row,'非补测位置夹带补测来源')
            continue
        parent=row.get('retest_of')
        check(parent in rows and parent<n and parent not in children and rows[parent]['result'] and
              all(row[k]==rows[parent][k] for k in ('cid','side','batch')),f'{n} 补测关系重复、逆序或跨条件')
        children[parent]=n
        if parent not in halted:
            reason=rows[parent]['result']['algorithm']
            check(reason in ('未触发','证据不足') and rows[parent]['kind']=='original',
                  f'{n} 缺少原始未触发或缺证依据')
            ordinary[reason].add(n)
    review=verified['representative']
    check(len(halted.intersection(children))==verified['links']
          and ordinary['未触发']==set(review['untriggered_rechecks'])
          and ordinary['证据不足']==set(review['insufficient_rechecks']),'停派关联数或普通补测与复算凭证不符')
    chains=[]
    unresolved=[]
    for first in sorted((halted|children.keys())-set(children.values())):
        chain=[first]
        while chain[-1] in children:
            chain.append(children[chain[-1]])
        end=rows[chain[-1]]['result']
        resolved=bool(end and end['platform']=='通过' and not end.get('halt')
                      and end.get('locked') and end.get('audit')=='verified' and end.get('storage'))
        if chain[-1] in halted:
            unresolved.append(chain[-1])
        elif not resolved and len(chain)>1 and chain[-2] in halted:
            unresolved.append(chain[-2])
        chains.append(dict(slots=chain,start=rows[first]['kind'],resolved=resolved,
                           result=end['algorithm'] if end else '待采集'))
    check(sorted(unresolved)==verified['unresolved_stops'] and
          sum(len(v['slots'])-1 for v in chains)==len(children),'平台待复测位置或连续补测关系不符')
    return chains


def supplemental(sections,verified):
    rows=[r for section in sections.values() for group in section['groups'] for r in group['slots']]
    chains=retest_chains(rows,verified)
    pending=[v for v in chains if not v['resolved']]
    diagn=sorted(r['slot'] for r in rows if r['kind']=='diagnostic' and not (r['result'] or {}).get('executed'))
    followup=verified['representative']['awaiting_recheck']
    def labels(nums):
        return '、'.join(map(link,nums))
    def line(v):
        return ' → '.join(map(link,v['slots']))
    affected=[v for v in chains if len(v['slots'])>2 or not v['resolved']]
    notes=['','## 补测进度','',
           f"共 {len(chains)} 个位置需要补测，末次平台通过 {len(chains)-len(pending)} 个，尚待确认 {len(pending)} 个。"
           '按首次需要补测的位置计数。连续补测和待确认记录逐次列出，单次关联见下方各组。平台通过不代表算法通过。','',
           f"- 已登记待采集的诊断位置为 {labels(diagn)}。" if diagn else '- 没有已登记待采集的诊断位置。',
           f"- 等待普通补测的组首为 {labels(followup)}。" if followup else '- 没有待安排的普通补测。']
    if affected:
        notes+=['','| 起点类型 | 停派或缺证位置 → 独立补测 | 末次平台 | 末次算法 |','|---|---|---|---|']
        for v in affected:
            kind={'original':'原始','diagnostic':'诊断'}[v['start']]
            end='通过' if v['resolved'] else '待复测'
            notes.append(f"| {kind} | {line(v)} | {end} | {v['result']} |")
    return notes


def render(data,verified,sections):
    groups=group_by(data)
    by_category=defaultdict(list)
    for cid,v in groups.items():
        by_category[data['conditions'][cid]['category']].extend(v)
    summary=Counter()
    extras=Counter()
    counts=[]
    for key,name in CATEGORIES.items():
        rows=by_category[key]
        base=[v for v in rows if v['kind']=='原始']
        recorded=[v for v in base if 'token' in v or 'interruption' in v]
        states=Counter(v['status'] for v in base if 'token' not in v and 'interruption' not in v)
        check(set(states)<={'不支持','延期','待接入','待采集'} and len(base)==len(recorded)+sum(states.values()),
              key+' 未执行依据不足')
        selected=[v for v in base if 'selection' in v]
        ran=sum('token' in v or 'interruption' in v for v in selected)
        check(ran+states['待采集']+states['待接入']==len(selected),key+' 新增选样分区')
        section=sections[key]['coverage']
        actual=section['original']
        check(len(base)==actual['planned'] and len(recorded)==actual['executed']
              and sum(t['platform']=='通过' and not t.get('drift') for t in recorded)==actual['valid']
              and sum(t.get('triggered') is True for t in recorded)==actual['triggered']
              and sum(t['status']=='通过' for t in recorded)==actual['passed'],key+' 有效、触发或通过数不符')
        plus=Counter(v['kind'] for v in rows if v['kind']!='原始' and ('token' in v or 'interruption' in v))
        check(plus['诊断']==section['diagnostic']['executed'] and plus['补测']==section['retest']['executed'],
              key+' 附加录制数')
        extras.update(plus)
        summary.update(dict(planned=len(base),selected=len(selected),ran=ran,executed=len(recorded),
                         valid=actual['valid'],triggered=actual['triggered'],passed=actual['passed'],**states))
        counts.append(f"| {key} {name} | {len(base)} | {ran}/{len(selected)} | {len(recorded)} | "
                      f"{actual['valid']} | {actual['triggered']} | {actual['passed']} | {states['不支持']} | "
                      f"{states['延期']} | {states['待接入']} | {states['待采集']} | {plus['诊断']} | {plus['补测']} |")
    s=summary
    check((s['planned'],s['selected'],s['不支持'],s['延期'],s['待接入'])==(4026,311,252,3363,81)
          and s['executed']==100+s['ran'] and s['executed']+sum(extras.values())==len(verified['records'])+len(verified.get('interruptions',[])),
          '总量或原始与附加分类不符')
    counts.append(f"| **合计** | 4026 | {s['ran']}/311 | {s['executed']} | {s['valid']} | {s['triggered']} | "
                  f"{s['passed']} | 252 | 3363 | 81 | {s['待采集']} | {extras['诊断']} | {extras['补测']} |")
    snapshot='../evidence/formal/'+data['snapshot']
    text=['# P1 代表性基线逐类对账','',
          f"关闭副本 `{data['source']}`，对应[六份报告]({snapshot}/reports/)和[复算凭证]({snapshot}/verification.json)。"
          "在[逐位置索引](review.html)检索组首和运行号。用户实机确认待完成。",'',
          f"全量原始通过率为 **{s['passed']} / 4,026（{100*s['passed']/4026:.2f}%）**。"
          f"新增选样已实跑 {s['ran']} / 311。原始实跑含断点 103 前保留的 100 次。"
          "有效、触发、通过均列原始位置。诊断和补测分别列已封存数量，不替换原始结果。",'',
          '| 专项 | 计划 | 新增实跑/选样 | 原始实跑 | 有效 | 触发 | 通过 | 不支持 | 延期 | 待接入 | 待采集 | 诊断 | 补测 |',
          '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',*counts,'',
          '[未接入依据](waiting-review.md)与[延期明细](deferred.jsonl)分别保留。定向样本不能推断未测区间的通过率。'
          '[失败与平台时序复核](failure-review.md)分别列出正式判定、各项超限、缺证和发生长等待时的控制状态。','',
          '## 原始三次和追加诊断','',
          '组首链接打开三次原始结果。诊断列按独立编号统计。单项指标差异与总判定分开核对。','',
          '| 专项 | 组首 | 原始三次 | 诊断实录 | 单项差异 |','|---|---|---|---|---|']
    exceptions=[r for r in data['rows'] if 'lease_review' in r and not r['lease_review']['halt']]
    if exceptions:
        index=text.index('## 原始三次和追加诊断')
        note=['## 控制时效复核','',
              '表中有效数沿用关闭凭证。以下位置另有运动期间的控制时效异常。受影响时段不能用来判断 P1 自主停车或恢复。同条件对照保持原始、诊断或补测身份，不重复计数。','',
              '| 位置 | 拒控区间或 C1 状态过期（ms） | 未见这两类异常的同条件对照 |',
              '|---|---|---|']
        for r in exceptions:
            review=r['lease_review']
            intervals=[f"拒控 {s['start']}–{s['end']}" for s in review['spans']]
            intervals.extend(f"状态过期 {s['first']}–{s['last']}" for s in review['stale'])
            refs='、'.join(map(link,review['comparison'])) or '待追查'
            note.append(f"| {link(r['slot'])} | {'，'.join(intervals)} | {refs} |")
        if any(r['slot']==654 for r in exceptions):
            from lease_comparison import render as compare_controls
            note.extend(['',compare_controls(data,read(HERE/f"lease-{data['source']}.json"),
                                               read(HERE/'control-654-68900-69500.json')).rstrip()])
        text[index:index]=note+['']
    divergences=0
    for category in CATEGORIES:
        for g in sections[category]['groups']:
            orig=sorted((v for v in g['slots'] if v['kind']=='original'),key=lambda v:v['slot'])
            if not all(v['result'] and v['result']['executed'] for v in orig):
                continue
            changes=g.get('metric_differences',{})
            first=orig[0]['slot']
            diag=[v for v in g['slots'] if v['kind']=='diagnostic']
            if diag:
                divergences+=1
            if not (changes or diag):
                continue
            results='、'.join(link(v['slot'])+' '+v['result']['algorithm'] for v in orig)
            slots='、'.join(link(v['slot']) for v in diag if v['result'] and v['result']['executed']) or '无'
            diff='、'.join(METRICS[k] for k in sorted(changes)) or '无'
            text.append(f'| {category} | {link(first)} | {results} | {slots} | {diff} |')
    check(divergences==verified['diagnostic_groups'],'诊断组数不一致')
    if verified.get('interruptions'):
        from representative_interruption import SLOTS
        text.extend(['','### 局部规划重启的中断记录',''])
        for stop in verified['interruptions']:
            case=SLOTS[stop['slot']]
            label='原始' if case.KIND=='original' else '补测'
            text.append(f"- [{case.SLOT}](review.html#slot={case.SLOT}) 计一次{label}实跑，保留 {case.FRAMES} 帧中断前缀。"
                        f"不计有效、触发、通过或完整回放。[关联补测 {case.RETRY}](review.html#slot={case.RETRY}) 另计。")
    text.extend(addendum(groups,sections,snapshot))
    text.extend(supplemental(sections,verified))
    text.extend(['','## 未触发、缺证与补测','',
                 '按原组列出仍需说明的结果。已完成的补测保留独立判定。原始失败及安全指标由[失败用例]('+snapshot+
                 '/reports/失败用例.json)逐条定位。','',
                 '| 专项 | 条款 | 组首 | 原始三次 | 关联补测 |','|---|---|---|---|---|'])
    for cid,group in sorted(groups.items(),key=lambda e:e[1][0]['slot']):
        base=[v for v in group if v['kind']=='原始']
        extra=[v for v in group if v['kind']=='补测']
        if not extra and not any(v['status'] in ('未触发','证据不足','场景无效','执行中断') for v in base):
            continue
        cond=data['conditions'][cid]
        def label(v):
            return link(v['slot'])+' '+v['status']
        orig='、'.join(map(label,base))
        retest='、'.join(label(v)+'（关联 '+str(v['parent'])+'）' for v in extra) or '无'
        text.append(f"| {cond['category']} | {cond['clause']} | {link(base[0]['slot'])} | {orig} | {retest} |")
    text+=['','[实机复核指南](review-guide.md) · [采集与预算复核](acquisition-audit.json) · [阶段交接](progress.md)','']
    return '\n'.join(text)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    path=EVIDENCE/args.snapshot
    check(path.parent==EVIDENCE and path.name.startswith('snapshot-R1-'),'关闭快照目录名')
    data=build(path)
    verified=read(path/'verification.json')
    sections=read(path/'reports/九类专项.json')['data']
    body=render(data,verified,sections)
    target=HERE/'category-review.md'
    if args.check:
        check(target.read_text()==body,'逐类对账与当前快照不符')
    else:
        target.write_text(body)
    print(data['snapshot'],data['source'],next(x for x in body.splitlines() if '**合计**' in x))


if __name__=='__main__':
    main()
