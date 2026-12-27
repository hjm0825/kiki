"""从末次关闭点的原判和已验源回放复核 16 个安全单项缺证位置。只读。"""
from collections import Counter
from pathlib import Path
import sys

from review_index import EVIDENCE, HERE, RUNS, check, digest, read, sha

SOURCE = 's-q11-hqhb4u4e'
SNAPSHOT = EVIDENCE / 'snapshot-R1-4283'
PIN = '9c2f11cae5b7cd0b8eb1eb3e105b65717ff5ebc0b3836c2828cdba7f8229508a'
RECHECKS = {3703: 4280, 3715: 4281, 3823: 4282, 3850: 4283}


def times(first, n, result, replay):
    marks = result['review']['frames']

    def frame(key):
        t = marks[key]
        check(type(t) is int and 0 <= t <= result['last_ms'] and t % 50 == 0
              and replay['mapping']['review.' + key] == t and str(t) in replay['samples'],
              f'{n} {key} 实录时刻与回放索引不同')
        return t

    stop = frame('stopped')
    check(stop == frame('stop.0.confirmed') == result['review']['details']['stops'][0]['confirmed']
          and stop == frame('stop.0.low') + 1000, f'{n} 首次实测停稳不符')
    if first in (3703, 3715):
        wait = frame('wait_callback')
        check(wait < stop, f'{n} 等待回调与停稳时间顺序变化')
        if first == 3703:
            clear = frame('remove')
            resume = frame('resumed_after_remove')
            check(stop + 10000 == clear == frame('empty_after_remove') < resume,
                  f'{n} 清障、空观测交付或恢复运动时序错位')
            return wait, stop, clear, resume
        return wait, stop
    enter, leave = frame('locate.enter'), frame('locate.exit')
    s = result['review']['details']['switch']
    check(enter < leave < frame('stop.0.low') and s['zone_frames'] > 0
          and s['requests'] == s['quality_samples'] == 0 and s['readback']['need_locate_stop'] is False
          and not {'locate.request_seen', 'locate.request', 'locate.input', 'locate.restart'}.intersection(marks),
          f'{n} 入区、请求、模拟切换输入或停稳条件变化')
    return enter, leave, stop, stop - leave


def collect():
    path = SNAPSHOT / 'verification.json'
    check(sha(path.read_bytes()) == PIN, '正式快照已变化')
    v, close = read(path), read(EVIDENCE / f'checkpoint-R1-{SOURCE}.json')
    critical = read(HERE / 'critical-review.json')
    check(critical['source'] == v['source'] == close['source'] == SOURCE
          and critical['ledger'] == v['ledger'] == close['sha256']['S/runs/tad-sim/batches.sqlite']
          and critical['signed_off'] is v['signed_off'] is False, '关闭来源或签认状态变化')
    records = {q['slot']: q for q in close['records']}
    groups = [g for g in critical['groups'] if g['conflicts']]
    check([g['first'] for g in groups] == list(RECHECKS) and len(records) == len(v['records']) == 584,
          '优先核查组或关闭库数量不同')
    result = {}
    for g in groups:
        first = g['first']
        slots = [first, first + 1, first + 2, RECHECKS[first]]
        check(g['conflicts'] == slots == [r['slot'] for r in g['rows']], f'{first} 缺证位置变化')
        key, other = ('unauthorized', 'wrong_restart') if first < 3800 else ('wrong_restart', 'unauthorized')
        for row in g['rows']:
            n, token = row['slot'], row['token']
            receipt = read(EVIDENCE / f'position-{n}.json')
            replay = read(RUNS / SOURCE / f'verified/replay-{n}.json')
            raw, active, rec, entry = receipt['result'], receipt['campaign'], records[n], v['records'][token]
            check(active['cid'] == g['cid'] and active['batch'] == v['batch']
                  and active['kind'] == rec['kind'] == row['kind'] == ('retest' if n == slots[-1] else 'original')
                  and active['slot'] == entry['position'] == n and entry['source'] == rec['source'] == receipt['root']
                  and receipt['run_id'] == token == rec['token'] == replay['token']
                  and entry['recording'] == rec['manifest_sha256']
                  and digest(raw) == receipt['result_sha256'] == rec['result_digest']
                  and digest(replay) == entry['replay'] == rec['replay'], f'{n} 原件或复核来源错配')
            metric = raw['verdicts']
            check(row['algorithm'] == replay['algorithm'] == raw['algorithm'] == '未触发'
                  and row['platform'] == raw['platform'] == '通过' and raw['triggered'] is False
                  and raw['actual_failures'] == {} and raw['review']['unresolved_sweep'] == []
                  and metric['collision'] == metric['boundary'] == '通过' and other in raw['not_applicable']
                  and metric[key] == row['safety']['metrics'][key] == '证据不足', f'{n} 原判或安全单项变化')
            obs = row['observation']
            if first == 3703:
                check(obs['nav_start_verified'] is False, f'{n} NAV 确认状态变化')
            if first == 3715:
                check(obs['alternative']['authorized'] is None and obs['replan_lines'] == []
                      and all(a['front_to_fork_m'] > 0 and a['authorized_change'] is None
                              for a in obs['alternative']['actual_entry'])
                      and obs['alternative']['actual_entry'], f'{n} 替代路线或授权依据变化')
            result[n] = first, key, times(first, n, raw, replay)
    check(Counter(k for _, k, _ in result.values()) == {'unauthorized': 8, 'wrong_restart': 8},
          '优先核查位置数量不符')
    return result


def tables():
    rows = collect()
    for first, label in [(3703, '等待回调 | 停稳 | 清障及空观测 | 恢复运动'),
                         (3715, '等待回调 | 首次停稳'),
                         (3823, '入区 | 出区 | 首次停稳 | 停稳距出区'),
                         (3850, '入区 | 出区 | 首次停稳 | 停稳距出区')]:
        header = f'| 位置 | 身份 | {label} | 原判 | 回放索引 |'
        lines = [header, '|---|---|' + '---:|' * (1 + label.count('|')) + '---|---|']
        for n, (group, _, values) in rows.items():
            if first != group:
                continue
            title = '段末复查' if n == RECHECKS[first] else f'原始 #{n - first + 1}'
            fields = ' | '.join(f'{t / 1000:.3f}' for t in values)
            lines.append(f'| [{n}](../review.html#slot={n}) | {title} | {fields} | '
                         f'[原件](../../evidence/formal/position-{n}.json) | '
                         f'[帧表](../../../../../S/runs/{SOURCE}/verified/replay-{n}.json) |')
        yield '\n'.join(lines)


if __name__ == '__main__':
    data = list(tables())
    if sys.argv[1:] == ['--check']:
        doc = Path(__file__).with_name('priorities.md').read_text()
        check(all(doc.count(t) == 1 for t in data) and doc.count('[原件]') == 16,
              '优先核查页与原始时刻表不同')
        print('16 项原判、缺证类型和关键时刻均与锁定原件及回放索引一致')
    else:
        check(len(sys.argv) == 1, '只接受 --check 或无参数')
        print('\n\n'.join(data))
