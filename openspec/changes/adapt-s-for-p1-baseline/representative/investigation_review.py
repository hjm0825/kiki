"""从同一关闭快照核对代表条件的缺证追查。保留原判、诊断、补测和独立安全复核。"""
import argparse
from collections import Counter
from html import escape
import json
import re

from category_review import retest_chains
from review_index import (EVIDENCE, HERE, KINDS, METRICS, check, digest, load_reports, read,
                          recording, registries, unique)

UNDECIDED = {'未触发', '待判定', '证据不足', '场景无效', '执行中断'}
EXTRA_RESULT = '追加实录已有触发，保留原判'
EXTRA_ONLY = '仅附加位置需要追查'

# 核验步骤只描述还应比对的证据。触发定义和应留证据逐字取自冻结条件。
VERIFY = {
    'S01': '对齐主车姿态、绕行进度与障碍增删回执，分别核验可见、转发、规划接收和制动。',
    'S02': '逐目标核对入界、投放条件、拒绝原因、接收与轨迹更新时刻，再查各车身部位净距。',
    'S03': '对照地图、路宽回执和车身扫掠，分开核实车头进入、车尾驶出、边界接触与停稳。',
    'S04': '按目标号对齐实测轨迹、感知序号、融合日志、规划决策及执行回执，检查冲突与清空区间。',
    'S05': '逐次核对申请、区域身份、许可时效、回显、停车点与后轴过线，另查行人和横向冲突。',
    'S06': '分开核验月台轮廓、实收测距、规划目标速度、实速、车身净距与停稳时段。',
    'S07': '核对区域生效回执、并排占用、行人横穿与感知换号，区分常规避碰和区域专项响应。',
    'S08': '逐段对照等待分支原文、回调序号、冻结时钟、计数重置及清障后的实际恢复。',
    'S09': '按故障类型核对输入、接收、失效及恢复的顺序，再查有效新规划、控制恢复与急停状态。',
    'Q20.7': '核实后轴越过指定横断线时主车所在车道，区别未满足投放前提、投放被拒和已投放但未确认接收。',
    'Q21.9': '逐帧核对车头与横穿线距离是否跨过阈值，再查横穿脚本、目标可见、P1 接收与停车回执。',
    'Q21.10': '对照两车进入顺序、相遇位置和脚本车退让条件。对向脚本车倒车不能证明主车具备倒车能力。',
    'Q21.15': '先查后轴是否越过指定纵向位置，再查漏检的起止、四路观测及恢复。未到投放点时不推定已漏检。',
    'Q21.16': '先查后轴是否经过指定位置，分开核实障碍投放、首次观测、停稳、清障指令与恢复运动。',
    'Q26.1': '分开核实障碍输入、局部绕行的授权及可行性、等待分支与回归轨迹，不能用等待次数推断 NAV 登记。',
    'Q26.2': '查找 NAV 确认局部不可通行且已停稳的独立起点，再核清障时差。仅有停稳时刻不足以确定起点。',
    'Q26.3': '核对 NAV 对分支阻塞的判断和重搜记录。等待消息不能单独证明已重搜。',
    'Q26.8': '区分仿真时钟和墙钟，核对暂停前后等待回调、分支原文与恢复推进时刻，不能只按消息条数计算等待时间。',
    'Q27.1': '核对本次定位切换请求、接收序号、停稳和切换成功回执。经过区域不能替代实收请求。',
    'Q27.2': '区分定位切换开始前的输入与切换中的异常注入，核实本次请求身份及异常返回。',
    'Q27.6': '依次查原进程离线、新进程身份、恢复后的新规划和控制接收，区分启动成功与实际恢复。',
    'Q27.9': '逐项核对恢复时仍缺少的前提、恢复指令和拒绝回执，检查车辆有无提前起步。',
}


def problem(result):
    return bool(result and (result['platform'] != '通过' or not result.get('triggered')
                            or result['algorithm'] in UNDECIDED))


def classify(plan, items):
    """按条件重算总览调查项。原先沿用的位置 103 仍属于原始三次。"""
    first = plan['first']
    condition = plan['condition']
    base = [r for r in items if r['kind'] == 'original']
    extra = [r for r in items if r['kind'] != 'original']
    check([r['slot'] for r in base] == list(range(first, first+3))
          and [r['rep'] for r in base] == [1, 2, 3], f'{first} 原始三次不完整')
    statuses = {r['result']['algorithm'] for r in base if r['result']}
    changed = len(statuses) > 1 and all(r['result'] for r in base)
    check(sorted(r['rep'] for r in extra if r['kind'] == 'diagnostic') ==
          (list(range(1, 8)) if changed else []), f'{first} 原始差异与诊断次数不符')
    affected = [r['slot'] for r in base if problem(r['result'])]
    if not affected:
        return None
    pending = [r['slot'] for r in items if not r['result']]
    if pending:
        state = '仍有待执行位置'
    elif extra:
        conclusive = any(r['result']['platform'] == '通过' and r['result'].get('triggered')
                         and r['result']['algorithm'] in ('通过', '失败') for r in extra)
        state = EXTRA_RESULT if conclusive else '追加后仍未核清'
    elif len(statuses) == 1 and statuses <= {'未触发', '证据不足'} and all(
            r['result']['platform'] == '通过' and not any(r['result'].get(k) for k in
            ('halt', 'drift', 'rejected', 'actual_failures')) for r in base):
        state = '三次均' + base[0]['result']['algorithm'] + '，待补测'
    else:
        state = '仍待追查'
    return dict(first=first, cid=plan['cid'], category=condition['category'], trigger=condition['trigger'],
                evidence=condition['evidence'], original=affected, pending=pending, state=state,
                retests=[r['slot'] for r in extra if r['kind'] == 'retest'],
                diagnostics=[r['slot'] for r in extra if r['kind'] == 'diagnostic'])


def key_frames(result, frames, slot):
    """同一帧可以有多个标签。逐个核对原始判定和报告事件，不补写缺失的判定时刻。"""
    labels = {}
    for ms, names, *_ in frames:
        check(type(ms) is int and 0 <= ms <= result['last_ms'] and ms % 50 == 0, f'{slot} 回放时刻越界')
        for name in names:
            check(name not in labels, f'{slot} 重复回放标签 {name}')
            labels[name] = ms
    review = (result.get('review') or {}).get('frames', {})
    check(labels.get('start') == 0 and labels.get('last') == result['last_ms']
          and labels.get('result') == result.get('ms')
          and all(labels.get('review.' + key) == t for key, t in review.items())
          and all(labels.get('metric.' + key) == m['ms'] for key, m in result.get('metrics', {}).items()
                  if m.get('ms') is not None), f'{slot} 原判、事件或指标与回放关键帧不符')
    return labels


def evidence(row, selected, version, ck, v, gaps, failed, safety):
    n, result = row['slot'], row['result']
    record = dict(slot=n, rep=row['rep'], kind=row['kind'], parent=row.get('retest_of'),
                  selected=n in selected, executed=bool(result))
    if not result:
        return record
    token = result['run_id']
    if n in (3943,3945,4276):
        from representative_interruption import SLOTS
        inc=SLOTS[n]
        inc.check_result(result)
        check((n if inc.PARENT is None else inc.PARENT) in selected and row['cid']==inc.CID
              and row['kind']==inc.KIND and row.get('retest_of')==inc.PARENT and token not in version['recordings']
              and n not in ck and n not in gaps and token not in safety and failed[n]['result']==result
              and failed[n]['cid']==inc.CID and inc.marker() in v['interruptions']
              and version['interruptions'][token]['interruption']==inc.PROOF,'中断原件、失败列表或回放位置错配')
        inc.verified()
        return dict(record,interruption=inc.marker(),algorithm='执行中断',platform='执行中断',
                    reason=result['reason'],halt=result['halt'],triggered=None,origin=inc.SOURCE)
    review = result.get('review') or {}
    entry = version['recordings'][token]
    check(entry['slot'] == n and entry['condition'] == row['cid'] == result['condition']
          and entry['kind'] == row['kind'] and entry['rep'] == row['rep']
          and entry['result_digest'] == digest(result) and entry['key_frames'] == review.get('frames', {})
          and entry['decision_ms'] == result.get('ms'), f'{n} 版本索引与专项原判不一致')
    info = recording(row, result, v, ck[n])
    status = result['algorithm']
    for table, expected in ((gaps, status == '证据不足'), (failed, status in {'失败', '场景无效', '执行中断'})):
        check((n in table) == expected and (not expected or
              (table[n]['result'] == result and table[n]['cid'] == row['cid'])), f'{n} 缺口或失败用例错配')
    follow = gaps[n]['verification'] if n in gaps else None
    if n in gaps:
        check(follow and follow.get('target') == '证据复查' and follow.get('requirement'),
              f'{n} 缺口缺少核验要求')
    audit = safety.get(token)
    check(bool(result.get('halt')) == bool(audit), f'{n} 停派与独立安全复核不符')
    if audit:
        check(audit['entry']['slot'] == n and audit['entry']['result'] == entry['result_digest']
              and (not audit['violations'] or status == '失败')
              and (not audit['unresolved'] or status != '通过'), f'{n} 独立安全复核与原件冲突')
    return dict(record, token=token, origin=info['origin'], links=info['links'],
                algorithm=status, platform=result['platform'], triggered=result.get('triggered'),
                reason=result['reason'], halt=result.get('halt'), drift=result.get('drift'),
                rejected=result.get('rejected'), issues=review.get('issues', []),
                notes=review.get('notes', []), event=info['brief'].get('event'), follow_up=follow,
                pending_metrics=sorted(k for k, x in result.get('verdicts', {}).items()
                                       if x in ('待判定', '证据不足')),
                actual_failures=result.get('actual_failures') or {},
                safety={k:audit[k] for k in ('violations', 'unresolved')} if audit else None,
                frames=key_frames(result, info['frames'], n))


def investigate(plan, waiting, v, ck, reports):
    """从冻结清单正向遍历，避免总览漏项时连同底稿一起漏掉。"""
    sections = reports['九类专项']
    overview = reports['基线总览']['representative']
    version = reports['基线版本']
    summary = v['representative']
    check(version['representative']['selection'] == digest(plan) and plan['batch'] == v['batch'],
          '选样摘要或批次不符')
    frozen = unique(plan['groups'], 'cid')
    chosen = {n for g in frozen.values() for n in g['slots']}
    access = overview['access']['positions']
    check(set(access['待接入']) == set(waiting) and set().union(*access.values()) == chosen
          and sum(map(len, access.values())) == len(chosen), '待接入或选样分区不符')
    groups = {}
    for cat, section in sections.items():
        for group in section['groups']:
            cid = digest(group['condition'])
            check(cid not in groups and group['condition']['category'] == cat, f'{cat} 条件重复或专项错位')
            groups[cid] = group
    rows = [r for s in sections.values() for g in s['groups'] for r in g['slots']]
    slots = unique(rows, 'slot')
    chains = retest_chains(rows, v)
    receipts = unique(ck['records'], 'slot')
    safety = unique(v['stopped_safety'], 'token')
    gaps = unique(reports['能力缺口'], 'slot')
    failed = unique(reports['失败用例'], 'slot')
    stable = {digest(g['condition']):g for g in reports['稳定性']}
    check(len(stable) == len(reports['稳定性']), '稳定性条件重复')
    actual = {r['slot'] for r in rows if (r['result'] or {}).get('executed')}
    stops={r['slot'] for r in ck.get('interruptions',[])}
    if stops:
        import representative_interruption as inc
        inc.check_list(ck,expected=True)
    check(actual & chosen == set(access['实跑']) and set(receipts) == actual-stops and stops<=actual
          and ck.get('interruptions',[])==v.get('interruptions',[])
          and set(r['result']['run_id'] for r in rows if r['slot'] in actual-stops) == set(v['records'])
          and len(v['records']) == len(actual)-len(stops), '关闭实录、运行号或代表位置不符')
    official, details, needs = [], [], []
    for cid, item in frozen.items():
        group = groups[cid]
        condition = group['condition']
        first = item['first']
        records = sorted(group['slots'], key=lambda r:r['slot'])
        check(condition == item['condition'] and set(item['slots']) == set(range(first, first+3)) & chosen
              and all(r['cid'] == cid and r['batch'] == v['batch'] and r['kind'] in KINDS and
                      (not r['result'] or r['result']['executed'] is True) for r in records),
              f'{first} 条件、批次或执行状态错配')
        if set(item['slots']) & set(waiting):
            check(set(item['slots']) == set(range(first, first+3)) <= set(waiting)
                  and len(records) == 3 and not any(r['result'] for r in records), f'{first} 待接入混入实录')
            continue
        report = classify(item, records)
        needs.extend(r['slot'] for r in records if r['slot'] in chosen
                     and (problem(r['result']) or (r['result'] or {}).get('drift')))
        extra = [r for r in records if r['kind'] != 'original']
        if extra:
            check(stable.get(cid) == group, f'{first} 稳定性报告未收录附加位置')
        for r in extra:
            if r['kind'] != 'retest' or slots[r['retest_of']]['result'].get('halt'):
                continue
            base = [b['result'] for b in records if b['kind'] == 'original']
            check(r['retest_of'] == first and r is extra[0] and all(u and u['platform'] == '通过'
                  and u['algorithm'] == base[0]['algorithm'] and u.get('triggered') is (u['algorithm'] == '证据不足')
                  and not any(u.get(k) for k in ('halt', 'drift', 'actual_failures', 'rejected')) for u in base),
                  f'{first} 普通补测未对齐原始三次')
        if report:
            official.append(report)
        elif not any(problem(r['result']) for r in extra):
            continue
        runs = [evidence(r, chosen, version, receipts, v, gaps, failed, safety) for r in records]
        related = [c for c in chains if slots[c['slots'][0]]['cid'] == cid]
        verify = VERIFY.get(condition['clause'], VERIFY[condition['category']])
        details.append(dict(first=first, cid=cid, condition=condition, selection=item['slots'],
                            investigation=report, state=report['state'] if report else EXTRA_ONLY,
                            chains=related, runs=runs, verify=verify))
    check(official == overview['investigations'] and len(official) == summary['investigations']
          and sorted(needs) == sorted(overview['needs_review'])
          and [x['first'] for x in official if x['state'].endswith('待补测')] == summary['awaiting_recheck'],
          '总览调查、原始缺证或待补测清单有遗漏')
    for cat, section in sections.items():
        check(section['representative']['investigations'] == [x for x in official if x['category'] == cat],
              f'{cat} 专项调查项与总览不符')
    return dict(conditions=len(frozen), selected=len(chosen), executed=len(chosen & actual),
                waiting=len(waiting), counts=dict(Counter(x['state'] for x in official)),
                investigations=len(official), supplementary=len(details)-len(official),
                awaiting_recheck=summary['awaiting_recheck'], groups=details)


def collect(path):
    v, ck, reports, links = load_reports(path)
    _, _, _, _, waiting = registries()
    result = investigate(read(HERE/'selection.json'), waiting, v, ck, reports)
    return dict(result, source=v['source'], ledger=v['ledger'], batch=v['batch'], snapshot=path.name,
                report_files=v['files'], links=links, signed_off=False)


def text(value):
    if isinstance(value, (list, tuple)):
        return '、'.join(text(v) for v in value)
    if isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return escape(str(value), quote=False).replace('|', '&#124;').replace('\n', ' ')


def reasons(run):
    notes = [run['reason'] or '原判未列原因']
    for key, title in [('halt', '停派'), ('issues', '复核记录'), ('notes', '备注'), ('event', '事件回执'),
                       ('actual_failures', '安全失败时刻')]:
        if run.get(key) and run[key] != run['reason']:
            notes.append(title + ' ' + text(run[key]))
    if run['drift']:
        notes.append('条件漂移')
    if run['rejected']:
        notes.append('干预被拒')
    if run['pending_metrics']:
        notes.append('待核指标 ' + text([METRICS.get(k, k) for k in run['pending_metrics']]))
    if run['safety'] is not None:
        q = run['safety']
        notes.append('停派安全复核 ' + (text(q) if q['violations'] or q['unresolved'] else '无违规或未决记录'))
    return '<br>'.join([text(notes[0]), *notes[1:]])


def moments(run):
    frames = run['frames']
    labels = ['判定 ' + str(frames['result']) if 'result' in frames else '无判定时刻']
    # 保留补充复核自己的标签，不以补证时间代替原始判定帧。
    events = [(t, key.removeprefix('review.')) for key, t in frames.items()
              if key not in ('start', 'last', 'result') and not key.startswith('metric.')]
    labels.extend(f'{text(key)} {ms}' for ms, key in sorted(events))
    labels.append('末帧 ' + str(frames['last']))
    return ' · '.join(labels)


def render(data):
    links = data['links']
    counts = data['counts']
    lines = ['# Q28-R1 代表条件缺证追查', '',
             f"关闭来源 `{data['source']}`，快照 `{data['snapshot']}`。待用户实机确认。", '',
             f"按冻结的 {data['conditions']} 组核查。新增原始选样 {data['selected']} 个，"
             f"实跑 {data['executed']} 个，待接入 {data['waiting']} 个。"
             '待接入和延期位置不列入调查。原始位置沿用历史实录时单独标明。', '',
             f"基线总览列出 {data['investigations']} 组调查，"
             f"另有 {data['supplementary']} 组仅附加位置需要追查。"
             f"普通补测待办 {len(data['awaiting_recheck'])} 组。"
             '平台补测通过只说明末次平台记录有效。触发、证据完整性和算法原判分列，附加记录不改写原判。', '',
             ' · '.join(f'[{k}]({links[k]})' for k in ('基线总览', '九类专项', '能力缺口', '稳定性',
                                                       '基线版本', '复算凭证', '关闭断点')), '',
             '| 总览追查状态 | 组数 | 组首位置 |', '|---|---:|---|']
    for state, size in sorted(counts.items()):
        firsts = [g['first'] for g in data['groups'] if g['state'] == state]
        lines.append(f'| {state} | {size} | {text(firsts)} |')
    lines += ['', '下表时刻均为仿真毫秒。回放链接对应关闭时验证的采样，原件链接指向录制清单。'
              '同帧只说明记录落在同一采样时刻，不能据此确认收发顺序或因果。'
              '没有判定时刻时，仅列已记录的事件和末帧。各指标的全部时刻见对应回放与 JSON。']
    for group in data['groups']:
        c = group['condition']
        report = group['investigation']
        runs = group['runs']
        lines += ['', f"## {c['category']} · {group['first']} · {text(c['name'])} · {group['state']}", '',
                  f"**规定触发**　{text(c['trigger'])}", '', f"**应留证据**　{text(c['evidence'])}", '']
        if report:
            lines += [f"**原始调查位置**　{text(report['original'])}", '']
        lines += ['**待核要点**　' + group['verify'], '']
        for point in sorted({r['follow_up']['requirement'] for r in runs if r.get('follow_up')}):
            lines += [text(point), '']
        for chain in group['chains']:
            path = ' → '.join(map(str, chain['slots']))
            state = '末次平台有效' if chain['resolved'] else '末次平台待核'
            lines += [f"补测关联 {path}，{state}，末次算法{chain['result']}。", '']
        lines += ['| 位置 | 记录 | 平台 / 触发 / 算法 | 原判原因与待核项 | 关键帧（ms） | 凭证 |',
                  '|---:|---|---|---|---|---|']
        for r in runs:
            kind = KINDS[r['kind']] + str(r['rep'])
            if r['kind'] == 'original' and not r['selected']:
                kind += '（沿用）'
            if r['parent'] is not None:
                kind += ' ← ' + str(r['parent'])
            if not r['executed']:
                lines.append(f"| {r['slot']} | {kind} | 待执行 | 关闭点暂无结果 | — | — |")
                continue
            if r.get('interruption'):
                stop=r['interruption']
                lines.append(f"| [{r['slot']}](review.html#slot={r['slot']}) | {kind} | 执行中断 / 未记录 / 执行中断 | "
                             f"{text(r['reason'])}。只保存 {stop['frames']:,} 帧，缺 {stop['missing_ms']:,} ms 末帧及完成凭证 | "
                             f"无完整回放 | [中断凭证](../evidence/formal/interruption-{r['slot']}.json) |")
                continue
            triggered = {True:'是', False:'否', None:'未记录'}[r['triggered']]
            refs = ' · '.join(f"[{label}]({r['links'][key]})" for label, key in
                              [('原件', '原始清单'), ('参数', '参数回读'), ('位置', '位置凭证'), ('回放', '回放时刻')])
            lines.append(f"| {r['slot']} | {kind} | {r['platform']} / {triggered} / {r['algorithm']} | "
                         f"{reasons(r)} | {moments(r)} | {refs} |")
    return '\n'.join(lines) + '\n'


def publish(result, folder, check_only):
    for suffix, content in [('md', render(result)), ('json', json.dumps(result, ensure_ascii=False,
                                                     allow_nan=False, indent=2) + '\n')]:
        target = folder / ('investigation-review.' + suffix)
        raw = content.encode('utf-8')
        if check_only:
            check(target.read_bytes() == raw, f'{target.name} 与关闭快照不一致')
        else:
            target.write_bytes(raw)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+', args.snapshot), '须指定 R1 快照目录名')
    result = collect(EVIDENCE / args.snapshot)
    publish(result, HERE, args.check)
    print(result['source'], result['counts'], '附加位置单列', result['supplementary'])
