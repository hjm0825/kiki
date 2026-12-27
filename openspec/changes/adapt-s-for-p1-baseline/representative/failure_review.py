"""分开核对签发原因、适用指标、平台长等待与保护动作。只读同一关闭快照。"""
import argparse
from collections import Counter, defaultdict
import math

from review_index import (CATEGORIES, EVIDENCE, HERE, KINDS, METRICS, check, digest, href,
                          load_reports, read, source_directory, unique)


def link(n):
    return f'[{n}](review.html#slot={n})'


def metric_check(u, rules, n):
    raw = u['metrics']
    results = u['verdicts']
    excluded = u.get('not_applicable', {})
    check(raw.keys() == rules.keys() and results.keys() == rules.keys()-excluded.keys()
          and excluded.keys() <= rules.keys(), f'{n} 适用指标不全')
    correction = (u.get('review') or {}).get('accel_roundoff_mps2')
    failed = {}
    for key, verdict in results.items():
        m, rule = raw[key], rules[key]
        value, bound, lower = m['value'], rule['limit'], rule['direction'] == 'lower'
        check(rule['direction'] in ('lower', 'higher') and rule['unit'] == m['unit']
              and rule['dimension'] == m['dimension'], f'{n} {key} 量纲或方向不符')
        if key == 'accel' and correction is not None:
            check(bound == 3 and value is not None and 3 < value <= 3+1e-12 and
                  correction == value-3, f'{n} 加速度舍入依据')
            value = bound
        if value is None:
            expected = '证据不足'
        else:
            check(type(value) in (float, int) and math.isfinite(value), f'{n} {key} 非有限测量值')
            ok = value <= bound if lower else value >= bound
            expected = '通过' if ok else '失败'
        check(verdict == expected, f'{n} {key} 指标判定复算不符')
        if expected == '失败':
            t = m['ms']
            check(type(t) in (int, float) and 0 <= t <= u['last_ms'] and t % 50 == 0,
                  f'{n} {key} 无实测时刻')
            failed[key] = (value, n, int(t))
    return failed


def long_steps(rec, result):
    n = rec['slot']
    p = source_directory(rec['source']) / 'timing' / f'{n}.json'
    t = read(p)
    check((t['origin'], t['token'], t['manifest'], t['slot']) ==
          (rec['source'], rec['token'], rec['manifest_sha256'], n) and
          t['samples'] == result['frame_count'] and t['platform'] == result['platform'],
          f'{n} 时序与录制不符')
    peak = t['peaks']['total']
    slow = [v for v in t['trace'] if v['total_ms'] > 500]
    check(len(slow) == peak['above_500_ms'] and (not slow or
          max(v['total_ms'] for v in slow) == peak['max_ms']), f'{n} 协调器峰值遗漏')
    for v in slow:
        x = v['at_ms']
        check(0 <= x < result['last_ms'] and x % 50 == 0, f'{n} 协调器帧序')
        after = v['following']
        movement = max(abs(v['current']['speed']), abs(after['speed'])) > .05
        status = '接收' if after['accepted'] else ('运动中拒控' if movement else '低速或停稳时拒控')
        mod = max(v['modules'], key=v['modules'].get)
        waits = '、'.join(sorted({w[1] for w in v['waits']})) or '采样未见'
        yield (f"| {link(n)} {KINDS[rec['kind']]} | [{x}]({href(p)}) | {v['total_ms']} | "
               f"{mod} {v['modules'][mod]} | {v['current']['speed']:.3f} → {after['speed']:.3f} | "
               f"{status} | {waits} |")


def render(snapshot):
    verified, ck, reports, links = load_reports(snapshot)
    rules = reports['基线版本']['rules']['metrics']
    check(rules.keys() == METRICS.keys(), '指标集合不一致')
    initial = unique(read(EVIDENCE/'checkpoint-103.json')['records'], 'slot')
    recs = unique(ck['records'], 'slot')
    check(initial.keys() <= recs.keys() and all(all(initial[n][k] == recs[n][k]
          for k in ('token', 'source', 'kind', 'archive_digest', 'result_digest')) for n in initial),
          '103 断点来源变化')
    failures = unique(reports['失败用例'], 'slot')
    by_metric, reasons, safety, slow = defaultdict(list), defaultdict(list), [], []
    valid, missing, tally = Counter(), Counter(), Counter()
    rows, reasons_table, metrics_table = [], [], []
    for cat, title in CATEGORIES.items():
        c = Counter()
        section = reports['九类专项'][cat]
        for g in section['groups']:
            for row in g['slots']:
                n, u = row['slot'], row['result']
                if not u or not u['executed']:
                    continue
                if n in (3943,3945,4276):
                    from representative_interruption import SLOTS,check_list
                    inc=SLOTS[n]
                    inc.check_result(u)
                    check(inc in check_list(ck,expected=True),'失败清单中断原件缺失')
                    item=failures.pop(n)
                    check(row['cid']==inc.CID and item['result']==u and cat=='S09'
                          and n not in recs and item['kind']==row['kind']==inc.KIND and row['rep']==inc.repetition
                          and inc.TOKEN not in verified['records'],'中断来源混淆')
                    tally[inc.KIND]+=1
                    tally['interrupted']+=1
                    continue
                rec = recs.pop(n)
                check(u['run_id'] == rec['token'] and row['kind'] == rec['kind']
                      and digest(u) == rec['result_digest'] and u['audit'] == 'verified' and u['locked'],
                      f'{n} 封存来源错配')
                flags = metric_check(u, rules, n)
                tally['checked'] += len(u['verdicts'])
                tally['excluded'] += len(u.get('not_applicable', {}))
                if n not in initial:
                    slow.extend(long_steps(rec, u))
                if u['algorithm'] in ('失败', '场景无效', '执行中断'):
                    item = failures.pop(n)
                    check(item['result'] == u and item['kind'] == row['kind'], f'{n} 失败清单')
                    tally[row['kind']] += 1
                safety_hits = set(u.get('actual_failures') or {}) | (
                    {'collision', 'boundary', 'wrong_restart', 'unauthorized'} & flags.keys())
                if safety_hits:
                    safety.append(f"{link(n)} {KINDS[row['kind']]} " +
                                  '、'.join(METRICS[k] for k in sorted(safety_hits)))
                if (row['kind'] != 'original' or u['platform'] != '通过'
                        or u.get('drift') or u.get('triggered') is not True):
                    continue
                c['triggered'] += 1
                if u['algorithm'] == '失败':
                    reasons[u['reason']].append(n)
                    c['failed'] += 1
                c['task'] += u.get('task_failed') is True
                c['obligations'] += u.get('obligations') is True
                c['safety'] += bool(safety_hits)
                for key, state in u['verdicts'].items():
                    if state in ('通过', '失败'):
                        valid[key] += 1
                    else:
                        missing[key] += 1
                for key, item in flags.items():
                    by_metric[key].append(item)
                    c[key] += 1
        if c['triggered']:
            rows.append(f"| {cat} {title} | {c['triggered']} | {c['failed']} | {c['task']} | "
                        f"{c['obligations']} | {c['safety']} | {c['cpu_pct']} | {c['jerk']} | {c['planning.p95']} |")
        tally.update(c)
    check(tally['interrupted']==len(ck.get('interruptions',[])),'中断计数不符')
    check(not recs and not failures and tally['checked']+tally['excluded'] == len(rules)*len(ck['records']),
          '漏算或重复核算')
    for reason, slots in sorted(reasons.items(), key=lambda kv: (-len(kv[1]), min(kv[1]))):
        sample = '、'.join(link(n) for n in sorted(slots)[:3])
        label = reason.replace('|', r'\|').replace('\n', ' ')
        reasons_table.append(f'| {label} | {len(slots)} | {sample} |')
    for k in sorted(rules, key=lambda k: (-len(by_metric[k]), k)):
        r, hits = rules[k], by_metric[k]
        lower = r['direction'] == 'lower'
        cond = ('≤' if lower else '≥') + str(r['limit'])
        worst = '—'
        if hits:
            value, n, ms = (max if lower else min)(hits, key=lambda p: p[0])
            worst = f'{value:.8g} · {link(n)} / {ms}'
        metrics_table.append(f"| {METRICS[k]} | {cond} {r['unit']} | {valid[k]} | "
                             f"{len(hits)} | {missing[k]} | {worst} |")
    check(sum(map(len, reasons.values())) == tally['failed'], '主因数量与失败数量不同')
    return '\n'.join([
        '# P1 失败与平台时序复核', '',
        f"关闭副本 `{verified['source']}`。对应[失败用例]({links['失败用例']})与[基线版本]({links['基线版本']})。"
        f"共核对 {len(ck['records'])} 份锁定录制的 {tally['checked']:,} 个适用指标，"
        f"另有 {tally['excluded']:,} 项按场景不适用。失败用例清单含原始 {tally['original']} 次、"
        f"诊断 {tally['diagnostic']} 次、补测 {tally['retest']} 次。", '',
        *[f"{'原始' if case.KIND=='original' else '补测'}失败清单含 [{case.SLOT} 执行中断](review.html#slot={case.SLOT})。锁定前缀止于 {case.LAST:,} 毫秒，"
          f"缺少 {case.LAST+50:,} 毫秒末帧，未给出指标或回放判定。关联补测 [{case.RETRY}](review.html#slot={case.RETRY}) 独立保留。"
          for case in (check_list(ck,expected=True) if tally['interrupted'] else [])], '',
        '## 有效且触发的原始样本', '',
        f"以下三表只统计平台通过、无条件漂移且触发的 {tally['triggered']} 个原始位置。"
        '同一位置可同时有任务失败、性能超限等多项问题。场景义务有完整回执也不表示六维达标。'
        '未测位置和全量分母见[逐类对账](category-review.md)。', '',
        '| 专项 | 样本 | 总判失败 | 任务失败 | 义务已证实 | 安全事件 | CPU 超限 | 加加速度超限 | 规划 P95 超限 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|', *rows, '',
        '### 正式判定首要原因', '',
        '每个总判失败的位置只计一次。首要原因按正式判定顺序确定，未必最早发生。', '',
        '| 报告原文 | 位置数 | 示例 |', '|---|---:|---|', *reasons_table, '',
        '### 按指标复算', '',
        '可判数为通过与失败之和，缺证只含适用但无有效数值的项。方向和门限来自冻结版本。'
        '极值只在未达标项中选取，链接打开位置，时间为仿真毫秒。', '',
        'CPU 和常驻内存只测规划 SDK 进程。CPU 百分比取相邻采样的进程 CPU 时间增量与单调时钟间隔之比乘以 100，'
        '100% 对应一个逻辑核。首帧没有前一采样。峰值可以超过 100%，不能据此推算整机占用或 P1 内部计算量。', '',
        '规划与控制按每次实跑分别计算。将协调器记录的模块单步耗时升序排列，'
        'P95 取第 ⌈0.95×N⌉ 位，P99 取第 ⌈0.99×N⌉ 位。N 为该模块实际调度次数。末步保留实际执行耗时，'
        '排除结束反馈。末步未调度控制时，控制少一个样本。规划耗时包含墙钟同步、调度和录制开销。'
        '门限判断保留原值，版本比较的波动容差不用于放宽门限。', '',
        '| 指标 | 达标要求 | 可判 | 未达标 | 缺证 | 最不利值 · 位置 / 时刻 |', '|---|---|---:|---:|---:|---|',
        *metrics_table, '',
        '## 全部实录的安全事件', '',
        '按正式记录逐项查找碰撞、越界、违规通行和错误恢复，含附加运行及平台证据不足的记录。'
        '未检出事件并不能排除未测条件或缺证区间的风险。', '',
        '，'.join(safety) or '未检出上述已记录的安全事件。', '',
        '## 代表集新增实录的长等待', '',
        f"位置 103 关闭后，新增 {len(ck['records'])-len(initial)} 份录制中，协调器有 {len(slow)} 个常规步耗时超过 500 ms。"
        '这里统计有下一帧可核对的常规步，结束包单列。模块超时率需要逐周期明确标志，'
        '缺标志时保留缺证，不能从长等待次数、耗时分位数或任务观察时限推算。'
        '下表列对应模块和下一帧控制，速度单位为 m/s，时刻与耗时单位为 ms。'
        '运动判断检查相邻帧任一车速绝对值是否大于 0.05 m/s。等待采样与长时步骤可重合，不能据此确定因果。'
        '控制保护区间及同条件对照见[逐类对账](category-review.md)。', '',
        '| 位置 | 仿真时刻 | 总耗时 | 最耗时模块及耗时 | 相邻帧速度 | 下帧控制 | 同期等待采样 |',
        '|---|---:|---:|---|---|---|---|', *slow, ''
    ])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    path = EVIDENCE/args.snapshot
    check(path.parent == EVIDENCE and path.name.startswith('snapshot-R1-'), '快照位置')
    body = render(path)
    target = HERE/'failure-review.md'
    if args.check:
        check(body == target.read_text(), '失败复核与关闭库不符')
    else:
        target.write_text(body)
    print(body.splitlines()[2])
