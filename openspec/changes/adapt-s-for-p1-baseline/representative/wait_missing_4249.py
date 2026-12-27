"""4249 诊断。末帧前已读的控制与等待日志各缺一次回调，不适用末帧后日志核销。"""
from review_index import EVIDENCE, check, digest, read


SOURCE = 's-q11-ja4qo03i'
TOKEN = '1a226277811b41519c00a7a124cc0b36'
CID = '9fadd11956f5436aa21b7c61d1871ef320b9f22fab558c361983714771979a55'
LOG = '633e0198a3322ea1a9519fc8c133baf8a81aadafa4b368aef5b8e2e5e3398fb7'
TICKET = '0908fdabc463b9eac2234df911bbe9f340f2b41eb06394c839b0ddedc750c369'
HEAD = 'a455be08cb1fbd00504ee3f94ce0b3f9a359712c4b34f265d11a181bd7026e4f'
MANIFEST = '8d02d3bf6129fff9fbc270b3f818d0115ca6da026dd36784d0693aef7a321394'
# 与关闭点、原始补封收据和四项独立复算凭证分别比对。
PINS = dict(
    inputs='254a0b26552d5290f730943aa2e525589c70c6edb27153c9b48727c650890ab3',
    raw='a30df5b35528fb2ee71cdd5038066f6b027976c2e3448030ef168f24c675f998',
    supplement_ns=9727427036,
    seal='4b4625b38f4cb2823c6140320c7947e7a2a613596ce2942716c5a7b866ffaa25',
    trace='fff58ec182fdb31bb70a9d5545416dd735f6d942245617013fb02adc796183ca',
    safety='f1c2910722e5a5121d36bfed3fd4ae547d262ca83f910595e1fc0153709dfb8b',
    position='743094d6c5a668f80015ea2157cc1bbd488152c1615536c26c7960a7c1c40a9f',
    repair='84b33383af2093a08cd4ed4518e6d0d6435cba24d07ec31b7ce031d96ae1dc3a',
)


def check_waiting(w):
    expected = dict(calls=1423, logged=1424, errors=1800, cycles=1801, offset=5343787,
                    end_ms=182300, stamp=1778857293457)
    check(all(type(w.get(k)) is int and w[k] == v for k, v in expected.items())
          and digest(w.get('missing_callbacks')) == digest(dict(errors=1, waiting=1))
          and 'after_frame' not in w,
          '4249 末帧前日志、实收数或缺回调数变化，不能按末帧后追加处理')


def check_trace(trace):
    w = trace['details']['waiting']
    check_waiting(w)
    check(trace['triggered'] is None and not trace['business_metrics'] and not trace['drift']
          and trace['frames']['last'] == w['end_ms'] and trace['count'] == trace['sweep']['frames'] == 3647
          and w['transfer']['transferred'] == w['transfer']['offset'] == w['offset']
          and (w['lines'],w['last_native_line'],w['last_glog_line']) == (5169,56863,36095)
          and [(g['calls'],g['logged']) for g in w['groups']] == [(1424,143)],
          '4249 旁证不可补写为触发、未触发或有效判定，日志范围须与原件一致')
    lower, upper = w['wall_bounds_ns']
    last = w['last_wait_wall_ns']
    actual = w['last']['monotonic_ns']
    check(w['clock_samples'] > 0 and lower <= upper and w['last']['sequence'] == 117322
          and w['last_error'][1] < w['last']['sequence'] and w['last_error'][2] < actual == 1778781371435
          and actual + (upper-w['stamp']) + 1000 < last < lower - 1000
          and w['last_wait_before_frame_ns'] == [lower-last,upper-last],
          '4249 最后实收、最后等待日志与末帧边界不清')


def check_queue(ticket, q):
    originals = ticket['pending_originals']
    check(ticket['stage_index'] == q['stage_index'] == 2
          and ticket['next'] == ticket['full_plan_next'] == 4248
          and ticket['queue'] == [*originals, *range(4248, 4255)]
          and len(originals) == len(set(originals)) == 33 and originals[0] == 3703
          and originals == ticket['available_originals'] == q['available_originals'] == q['pending_originals']
          and q['next'] == q['full_plan_next'] == 4255
          and q['queue'] == [4255, *originals, *range(4250, 4255)] and not q['new_rechecks']
          and ticket['waiting_for_integration'] == q['waiting_for_integration'] == 81
          and ticket['selected_executed'] == q['selected_executed'] == 197,
          '4249 关联补测、未执行诊断或原始位置变化')


def check_replay(pos, trace, replay):
    times = replay['mapping']
    check(replay['proof'] == digest(pos) and replay['token'] == TOKEN and pos['wait_frames']
          and pos['review_frames'] == trace['frames']
          and all(times.get(prefix+k) == t for prefix, frames in
                  [('review.',trace['frames']),('wait.',pos['wait_frames'])] for k,t in frames.items())
          and all(type(t) is int and 0 <= t <= 182300 and t%50 == 0 for t in times.values())
          and times['last'] == 182300 and set(map(str,times.values())) == replay['samples'].keys(),
          '4249 回放身份、已读末帧或实收关键帧缺失')


def check_successor(old, current, ticket, cars):
    """4255 只能由新副本登记，复测前如有写盘停派则不得产生尝试。"""
    check(old['source'] == ticket['source'] == current['previous'] == SOURCE
          and ticket['wait_retry'] == ticket['next'] == ticket['full_plan_next'] == ticket['queue'][0] == 4255
          and current['repair_links'][:len(old['repair_links'])+1]
          == old['repair_links'] + [dict(original=4249, retry=4255)]
          and all(r['slot'] < 4255 for r in old['records'])
          and (not cars or (cars[0]['slot'], cars[0]['kind']) == (4255, 'retest')),
          '4249 后续副本未保留原链或未优先关联 4255')


def notice(run):
    """只为 4249 列出缺回调旁证，不在有效样本表中补值。"""
    pos = read(EVIDENCE/'position-4249.json')
    trace = read(EVIDENCE/'wait-count-4249.json')
    repair = read(EVIDENCE/'repair-4249.json')
    check(run['slot'] == 4249 and run['source'] == SOURCE and run['first'] == 3682
          and run['token'] == pos['original'] == repair['original'] == TOKEN
          and run['kind'] == 'diagnostic' and run['result'] == pos['result_sha256']
          and run['platform'] == run['algorithm'] == '证据不足' and 'frames' not in run
          and digest(pos) == PINS['position'] == repair['original_digest']
          and pos['kind'] == 'wait_missing_review' and digest(repair) == PINS['repair']
          and repair['retry_slot'] == 4255 and digest(trace) == pos['trace'] == repair['trace'] == PINS['trace'],
          '4249 旁证不符或被误列为有效诊断')
    check_trace(trace)
    return ('[4249 诊断](../evidence/formal/position-4249.json)在 182,300 毫秒的末帧前已经读完相关日志。'
            '[独立复核](../evidence/formal/wait-count-4249.json)核对了 1,801 个控制周期与 1,424 次等待分支。'
            '实收 1,800 条错误码和 1,423 条等待回调，各少一条。缺失原因未定，不归入末帧后追加。'
            '平台与算法均保留证据不足。[关联补测 4255](../evidence/formal/repair-4249.json)单列。')


def check_incident(car, proof, seal, begin, pause, stopped, boot):
    elapsed = seal['end_ns'] - begin['ns']
    check(begin == seal['begin'] and begin['boot'] == boot and begin['token'] == TOKEN
          and pause['origin'] == '本机服务异常'
          and car['start_ns'] < car['read_ns'] < car['sealed_ns'] < pause['ns']
          < stopped['ns'] < begin['ns'] < seal['end_ns']
          and car['sealed_ns'] - car['start_ns'] == car['elapsed_ns'] == proof['active_ns'] == 242571596583
          and elapsed == proof['supplement_ns'] and abs((seal['wall']-begin['wall'])*1e9-elapsed) < 1e7
          and seal['head'] == HEAD and seal['inputs'] == proof['inputs'] and begin['raw'] == proof['raw']
          and digest(seal) == proof['seal'], '4249 停派顺序、原件或独立补封耗时错误')
    return elapsed


def inspect(d, ticket, logs, receipt, summary, cars, rows, reviewed):
    proof = receipt['recovery']
    check(all(v is not None and proof[k] == v for k, v in PINS.items()),
          '4249 独立复核摘要尚未固定或发生变化')
    check(d.name == proof['source'] == SOURCE and digest(ticket) == TICKET and digest(logs) == LOG
          and proof == summary['recovery'] and len(receipt['records']) == 520
          and receipt['last_event'] == '异常' and summary['pause_request'] == read(d/'pause-request.json')
          and [r['slot'] for r in reviewed] == [4248] and not reviewed[0]['stop']
          and [(x['slot'], x['kind']) for x in cars] == [(4248, 'diagnostic'), (4249, 'diagnostic')]
          and [(e['slot'], e['rep'], e['cid']) for e in logs if e['event'] == '开始']
          == [(4248, 1, CID), (4249, 2, CID)]
          and [e['event'] for e in logs[-4:]] == ['开始', '回读', '归档对账', '异常']
          and '两份原始控制、错误与等待日志不符' in logs[-1]['error']
          and cars[0]['platform'] == '通过' and cars[0]['algorithm'] == '失败'
          and ticket['used_ns'] + cars[0]['elapsed_ns'] == 77807248195227,
          '4249 原始写盘复检、诊断顺序或停派现场变化')
    car = cars[-1]
    record = rows[4249]
    begin = read(d/'verified/seal-start-4249.json')
    seal = read(d/'verified/seal-4249.json')
    elapsed = check_incident(car, proof, seal, begin, summary['pause_request'], logs[-1], ticket['boot']['id'])
    pos = read(EVIDENCE/'position-4249.json')
    repair = read(EVIDENCE/'repair-4249.json')
    trace = read(EVIDENCE/'wait-count-4249.json')
    safety = read(EVIDENCE/'safety-4249.json')
    entry = safety['entry']
    check(pos == read(d/'verified/position-4249.json') and pos['kind'] == 'wait_missing_review'
          and pos['slot'] == proof['slot'] == entry['slot'] == 4249
          and car['token'] == pos['original'] == proof['original'] == repair['original'] == safety['token'] == TOKEN
          and pos['source'] == entry['origin'] == SOURCE and entry['campaign']['cid'] == CID
          and entry['campaign']['kind'] == 'diagnostic' and entry['campaign']['rep'] == 2
          and record['manifest_sha256'] == entry['manifest'] == MANIFEST
          and record['result_digest'] == entry['result'] == pos['result_sha256']
          and record['archive_digest'] == entry['archive'] == pos['archive_sha256'] == seal['archive']
          and car['algorithm'] == car['platform'] == pos['algorithm'] == pos['platform'] == '证据不足'
          and not safety['algorithm_changed'] and not pos['control_rejections']
          and pos['seal'] == proof['seal'] and pos['raw'] == proof['raw']
          and digest(pos) == proof['position'] == repair['original_digest']
          and digest(trace) == proof['trace'] == pos['trace'] == repair['trace']
          and digest(safety) == proof['safety'] == pos['safety'] == repair['safety']
          and digest(repair) == proof['repair'] and repair['retry_slot'] == proof['retry'] == summary['next'] == 4255,
          '4249 原判、补封、独立复核或补测关联错配')
    check_trace(trace)
    check_replay(pos, trace, read(d/'verified/replay-4249.json'))
    check(car['frames'] == pos['frame_count'] == safety['frames'] == 3647 and safety['intervals'] == 3646
          and safety['minimum'] == trace['sweep']['minimum'] and not safety['violations']
          and not safety['unresolved'] and not safety['rejected_in_motion_ms'],
          '4249 安全复核缺帧、未决、违规或运动中拒控')
    q = read(d/'next-stage.json')
    check(receipt['next_stage_digest'] == digest(q), '4249 复测队列摘要错误')
    check_queue(ticket, q)
    car.update(initial_receipt_ns=car['sealed_ns'], sealed_ns=seal['end_ns'], sealed_wall=seal['wall'],
               supplement_ns=elapsed, elapsed_ns=car['elapsed_ns']+elapsed)
