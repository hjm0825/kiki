"""独立复核 4255 首车停派、340 次容量补算和下一副本的同条件补测。"""
from review_index import EVIDENCE, check, digest, read, sha, source_directory, unique
import wait_missing_4249 as prior


SOURCE = 's-q11-a_2ivsov'
TOKEN = '326a203508c842e08be6496cc141c085'
LOG = 'fc80b9b92bde67be4703ae2d6563f9cef8a4fffe4e51767fc1c69b4738a6e9a7'
TICKET = 'eeafd4f1ebdddd25a5ce08aa384c11c602476e00e0ec6030861a71eb5b3f1217'
HEAD = '0a3d87b8edc43c7af5bb8a6a3b0ae5c50e7ec1e32269f1fe8c48bfde25e16ba1'
MANIFEST = 'b10e1cb9ba13d36d1024cc2db4b4e1ebdd472fd45002b5d02011fabacdaba9c9'
RESULT = 'e9ae46981f6459c8cfae98d8e73d12c2f354273435652f114f9434f7223de889'
ACTIVE_NS = 245836965723
TERMINAL_NS = 4093785803720
BEFORE_NS = 78059547218846
MIGRATION = '9e4d54d334c569fe49d8f73aacc1cb3b8b7fd34b53a50ae4d800ee783dea5224'
CAPACITY_HEAD = '29ca1dfb1bcdd570b77f12ec8d89077fb49811657a78b71428c646c1b2c63766'
READY = 'c66ff49d09c7860e21f0d8c4bea1c87a4d5d7b1d8f2ec409e788f1f1b2587bd3'
PINS = dict(
    inputs='bcb487fe51221136578d21dc436f937886d0c1148e3faf56d717e505358ce88b',
    raw='0d22ddefd2326fb5a47b00ef8d1afe3a339567bcc9b29236cc9850eebf391f31',
    supplement_ns=10091594164,
    seal='122f5c48c19e6d85cb42e90645eb66351240d9b2731d42726667b567b518612c',
    trace='94065eec606b755fa6f0095b96f39e70de0ae2192e4cbf690cd6fc8497d67770',
    safety='853526cc3e4c8fb755335fb8a2b0d1ad99c86e0f35008eb271b5691cfa40f49b',
    position='eb4e147e9f5dd28c7f4852423036a0a715ff15f6d2148cdbe0c252589524958a',
    repair='b3a869ed696af53d4454f579b3d4bed90b39d91be3d69ab93ca335525eac1f75',
    forecast_340='9f6f55d416ca64b0c352c1bc2cb2c1b64ec40481b925a9ccbd31d0eaf25d86d5')


def check_forecast(record=None):
    """补算凭证与预算整行逐项核对。原派发头和补算头各自固定。"""
    f = read(EVIDENCE/'capacity-recovery-340.json')
    if record is None:
        record = f['record']
    data = record['data']
    check(digest(f) == PINS['forecast_340'] and f['record'] == record
          and f['source'] == data['source'] == SOURCE and f['slot'] == data['slot'] == 4255
          and f['token'] == TOKEN and f['ticket'] == TICKET and f['closed_log'] == LOG
          and f['original_head'] == data['previous'] == HEAD
          and f['head'] == record['hash'] == digest(data) == CAPACITY_HEAD != HEAD
          and f['terminal_ns'] == TERMINAL_NS and f['original_used_ns'] == BEFORE_NS
          and f['active_ns'] == ACTIVE_NS and f['seal'] == PINS['seal']
          and f['supplement_ns'] == PINS['supplement_ns'] > 0
          and f['used_ns'] == data['used_ns'] == BEFORE_NS + ACTIVE_NS + f['supplement_ns']
          and data['point'] == '每十次' and data['completed'] == 340 and not data['stop']
          and data['limit'] == 200*2**30 and data['time_limit_ns'] == 28*3_600_000_000_000,
          '4255 第 340 次补算与派发头、补封耗时或实际预算行不符')
    return f


def check_budget(ticket, current, capture, summary, rows):
    """副本前、首车派发、事后预测、收尾各一次。等待和离线核对不计入实采。"""
    check(len(rows) == 4 and len(capture['cars']) == 1, '4255 预算或车次缺失、重复')
    start, dispatch, extra, close = rows
    f = check_forecast(extra)
    car, = capture['cars']
    proof = current['recovery']
    total = f['used_ns']
    check(digest(ticket) == TICKET and ticket['checkpoint'] == f['checkpoint']
          and ticket['budget'] == start['hash'] and dispatch['hash'] == HEAD
          and current['representative']['budget'] == close['hash']
          and current['representative']['used_ns'] == capture['used_ns'] == total
          and all(r['hash'] == digest(r['data']) for r in rows)
          and all(b['data']['previous'] == a['hash'] for a,b in zip(rows, rows[1:]))
          and [(r['point'],r['source'],r['slot'],r['completed'],r['used_ns']) for r in
               (item['data'] for item in rows)] == [
              ('副本前',prior.SOURCE,4255,339,BEFORE_NS), ('派发前',SOURCE,4255,339,BEFORE_NS),
              ('每十次',SOURCE,4255,340,total), ('收尾',SOURCE,4256,340,total)]
          and summary == {k:v for k,v in close['data'].items() if k not in ('version','limit','previous','wall_ns')}
          and proof['forecast_340'] == digest(f) and proof['seal'] == f['seal']
          and car['slot'] == 4255 and car['token'] == TOKEN and car['kind'] == 'retest'
          and car['initial_receipt_ns'] == TERMINAL_NS
          and car['initial_receipt_ns'] - car['start_ns'] == proof['active_ns'] == ACTIVE_NS
          and car['supplement_ns'] == proof['supplement_ns'] == f['supplement_ns']
          and car['elapsed_ns'] == ACTIVE_NS + car['supplement_ns']
          and car['sealed_wall']*1e9 < extra['data']['wall_ns'] < close['data']['wall_ns'],
          '4255 原计时、补封、容量补算或收尾衔接不符')
    return digest(f)


def check_successor(old, current, ticket, cars):
    """首车前即暂停只准登记补测意向，不产生新实录。"""
    records = unique(old['records'], 'slot')
    links = old['repair_links']
    expected = links + [dict(original=4255,retry=4256)]
    check(old['source'] == ticket['source'] == current['previous'] == SOURCE
          and links[-1] == dict(original=4249,retry=4255)
          and max(records) == 4255 and records[4255]['kind'] == 'retest' and records[4255]['token'] == TOKEN
          and ticket['wait_retry'] == ticket['next'] == ticket['full_plan_next'] == ticket['queue'][0] == 4256
          and current['repair_links'][:len(expected)] == expected
          and ((cars and (cars[0]['slot'],cars[0]['kind']) == (4256,'retest'))
               or (not cars and current['records'] == old['records'] and current['repair_links'] == expected)),
          '4255 后续副本旧档变化、额外尝试或未优先关联 4256')


def check_environment(d, ticket, old, proof):
    """只接受逐份核准的 4255 后迁移，场景、参数与历史记录另行对照。"""
    source = source_directory(SOURCE)
    before = read(source/'prepare')
    held = [token for move in proof['scenes'].values() for token in move['records']]
    check(old['source'] == ticket['source'] == proof['source'] == SOURCE and ticket['out'] == d.name
          and digest(before) == TICKET and ticket['stage_index'] == 2
          and proof == read(EVIDENCE/f'migration-R1-{SOURCE}.json')
          and digest(proof) == ticket['transition'] == MIGRATION and proof['checkpoint'] == digest(old)
          and proof['previous'] == old['implementation'] != ticket['implementation']
          and proof['old_environment'] == before['environments'] != ticket['environments'] == proof['new_environment']
          and proof['count'] == len(old['records']) == len(held) == len(set(held)) == 521
          and set(held) == {r['token'] for r in old['records']} and set(proof['changed']) == {'tad_ros_runtime.py'}
          and proof['scenes'].keys() == old['bindings'].keys()
          and all(m['before'] != m['after'] and len(m['before']) == len(m['after']) == 1
                  and old['bindings'][cid]['seal'] == m['seal'] for cid,m in proof['scenes'].items()),
          '4255 后迁移凭证、旧记录或实载环境变化')
    paths = [folder/'S/adapter/tad_ros_runtime.py' for folder in (source,d)]
    check(all(p.resolve(strict=True) == p and p.is_file() for p in paths)
          and [sha(p.read_bytes()) for p in paths] == proof['changed']['tad_ros_runtime.py'],
          '4255 后迁移实装文件与凭证不同')


def check_queue(ticket, q):
    originals = ticket['pending_originals']
    check(ticket['stage_index'] == q['stage_index'] == 2 and ticket['source'] == prior.SOURCE
          and ticket['wait_retry'] == ticket['next'] == ticket['full_plan_next'] == 4255
          and len(originals) == len(set(originals)) == 33 and originals[0] == 3703
          and originals == ticket['available_originals'] == q['available_originals'] == q['pending_originals']
          and ticket['queue'] == [4255,*originals,*range(4250,4255)]
          and q['next'] == q['full_plan_next'] == 4256 and not q['new_rechecks']
          and q['queue'] == [4256,*ticket['queue'][1:]]
          and ticket['waiting_for_integration'] == q['waiting_for_integration'] == 81
          and ticket['selected_executed'] == q['selected_executed'] == 197,
          '4255 关联复测、未执行五次诊断或原始位置变化')


def check_trace(trace):
    w = trace['details']['waiting']
    expected = dict(calls=1422, logged=1423, errors=1800, cycles=1801, offset=5378934, end_ms=182300,
                    stamp=4036471894267, lines=5169, last_native_line=56859, last_glog_line=36092,
                    last_wait_wall_ns=1798258553802070000, last_count_wall_ns=1798258553802098000)
    check(all(type(w.get(k)) is int and w[k] == v for k,v in expected.items())
          and digest(w['missing_callbacks']) == digest(dict(errors=1,waiting=1)) and 'after_frame' not in w
          and w['transfer']['offset'] == w['offset'] and w['transfer']['transferred'] == 5378980
          and [(g['calls'],g['logged'],g['last']['line']) for g in w['groups']] == [(2,1,219),(1421,143,36091)]
          and trace['triggered'] is None and not trace['business_metrics'] and not trace['drift']
          and trace['frames']['last'] == w['end_ms'] and trace['count'] == trace['sweep']['frames'] == 3647,
          '4255 双日志、实收缺口、两段计数或末帧边界变化，旁证不得代替原判')
    lower, upper = w['wall_bounds_ns']
    actual = w['last']['monotonic_ns']
    last = w['last_wait_wall_ns']
    check(w['clock_samples'] > 0 and lower <= upper and w['last']['sequence'] == 117382
          and w['last_error'] == [4,117381,4036383043936] and actual == 4036383067432
          and actual + upper - w['stamp'] + 1000 < last < w['last_count_wall_ns'] < lower - 1000
          and w['last_wait_before_frame_ns'] == [lower-last,upper-last],
          '4255 末次实收、等待分支、计数行与末帧两路时钟边界不符')


def check_replay(pos, trace, replay):
    times = replay['mapping']
    check(replay['proof'] == digest(pos) and replay['token'] == TOKEN
          and pos['review_frames'] == trace['frames']
          and pos['wait_frames'] == dict(first_wait=2600,first_receive=2650,first_observation=34400,low=40150,
                                         second_wait=40300,stopped=41150,first_stopped_wait=41200,
                                         last_wait=182200,last_receive=182200,cut=182300)
          and all(times.get(prefix+k) == t for prefix,frames in
                  [('review.',trace['frames']),('wait.',pos['wait_frames'])] for k,t in frames.items())
          and all(type(t) is int and 0 <= t <= 182300 and t%50 == 0 for t in times.values())
          and times['last'] == 182300 and set(map(str,times.values())) == replay['samples'].keys(),
          '4255 回放身份、末帧、最后实收或同帧事件标签缺失')


def check_incident(car, proof, seal, begin, pause, stopped, boot):
    elapsed = seal['end_ns'] - begin['ns']
    check(begin == seal['begin'] and begin['boot'] == boot and begin['token'] == TOKEN
          and pause['origin'] == '本机服务异常'
          and car['start_ns'] < car['read_ns'] < car['sealed_ns'] == TERMINAL_NS < pause['ns']
          < stopped['ns'] < begin['ns'] < seal['end_ns']
          and car['sealed_ns'] - car['start_ns'] == car['elapsed_ns'] == proof['active_ns'] == ACTIVE_NS
          and elapsed == proof['supplement_ns'] and abs((seal['wall']-begin['wall'])*1e9-elapsed) < 1e7
          and seal['head'] == HEAD and seal['inputs'] == proof['inputs'] and begin['raw'] == proof['raw']
          and digest(seal) == proof['seal'], '4255 停派顺序、原派发头、原件或独立补封耗时错误')
    return elapsed


def notice(run):
    pos = read(EVIDENCE/'position-4255.json')
    trace = read(EVIDENCE/'wait-count-4255.json')
    repair = read(EVIDENCE/'repair-4255.json')
    check(run['slot'] == 4255 and run['source'] == SOURCE and run['first'] == 3682
          and run['token'] == pos['original'] == repair['original'] == TOKEN
          and run['kind'] == 'retest' and run['result'] == pos['result_sha256'] == RESULT
          and run['platform'] == run['algorithm'] == '证据不足' and 'frames' not in run
          and digest(pos) == PINS['position'] == repair['original_digest']
          and pos['kind'] == 'wait_missing_review' and digest(repair) == PINS['repair']
          and repair['retry_slot'] == 4256 and digest(trace) == pos['trace'] == repair['trace'] == PINS['trace'],
          '4255 旁证不符或被误列为有效补测')
    check_trace(trace)
    return ('[4255 补测](../evidence/formal/position-4255.json)沿用 4249 的条件。'
            '[独立复核](../evidence/formal/wait-count-4255.json)核对了 1,801 个控制周期。'
            '两段等待分支分别有 2 和 1,421 次，最后的等待分支和计数行均在末帧前已读。'
            '实收 1,800 条错误码和 1,422 条等待回调，各少一条，原因未定。'
            '平台和算法均保留证据不足。[后续补测 4256](../evidence/formal/repair-4255.json)单列。')


def inspect(d, ticket, logs, receipt, summary, cars, rows, reviewed):
    proof = receipt['recovery']
    check(all(v is not None and proof[k] == v for k,v in PINS.items()),
          '4255 独立复核摘要未固定或发生变化')
    check(d.name == proof['source'] == SOURCE and digest(ticket) == TICKET and digest(logs) == LOG
          and ticket['used_ns'] == BEFORE_NS and proof == summary['recovery'] and len(receipt['records']) == 521
          and receipt['repair_links'][-1] == dict(original=4249,retry=4255)
          and receipt['last_event'] == '异常' and summary['pause_request'] == read(d/'pause-request.json')
          and not reviewed and [(x['slot'],x['kind']) for x in cars] == [(4255,'retest')]
          and [(e['slot'],e['rep'],e['cid']) for e in logs if e['event']=='开始'] == [(4255,4,prior.CID)]
          and [e['event'] for e in logs[-6:]] == ['派发预算','发车写盘检查','开始','回读','归档对账','异常']
          and logs[-6]['head'] == HEAD and logs[-6]['completed'] == 339 and logs[-2]['ns'] == TERMINAL_NS
          and not any(e['event']=='容量预测' for e in logs)
          and '两份原始控制、错误与等待日志不符' in logs[-1]['error'],
          '4255 首车前预算、补测次序或原始停派日志不符')
    car, = cars
    record = rows[4255]
    begin = read(d/'verified/seal-start-4255.json')
    seal = read(d/'verified/seal-4255.json')
    elapsed = check_incident(car, proof, seal, begin, summary['pause_request'], logs[-1], ticket['boot']['id'])
    pos = read(EVIDENCE/'position-4255.json')
    repair = read(EVIDENCE/'repair-4255.json')
    trace = read(EVIDENCE/'wait-count-4255.json')
    safety = read(EVIDENCE/'safety-4255.json')
    entry = safety['entry']
    check(pos == read(d/'verified/position-4255.json') and pos['kind'] == 'wait_missing_review'
          and pos['slot'] == proof['slot'] == entry['slot'] == 4255
          and car['token'] == pos['original'] == proof['original'] == repair['original'] == safety['token'] == TOKEN
          and pos['source'] == entry['origin'] == SOURCE and entry['campaign']['cid'] == prior.CID
          and entry['campaign']['kind'] == 'retest' and entry['campaign']['rep'] == 4
          and record['manifest_sha256'] == entry['manifest'] == MANIFEST
          and record['result_digest'] == entry['result'] == pos['result_sha256'] == RESULT
          and record['archive_digest'] == entry['archive'] == pos['archive_sha256'] == seal['archive']
          and car['algorithm'] == car['platform'] == pos['algorithm'] == pos['platform'] == '证据不足'
          and not safety['algorithm_changed'] and not pos['control_rejections']
          and pos['seal'] == proof['seal'] and pos['raw'] == proof['raw']
          and digest(pos) == proof['position'] == repair['original_digest']
          and digest(trace) == proof['trace'] == pos['trace'] == repair['trace']
          and digest(safety) == proof['safety'] == pos['safety'] == repair['safety']
          and digest(repair) == proof['repair'] and repair['retry_slot'] == proof['retry'] == summary['next'] == 4256,
          '4255 原判、补封、独立复核或补测关联错配')
    check_trace(trace)
    check_replay(pos, trace, read(d/'verified/replay-4255.json'))
    check(car['frames'] == pos['frame_count'] == safety['frames'] == 3647 and safety['intervals'] == 3646
          and safety['minimum'] == trace['sweep']['minimum'] and not safety['violations']
          and not safety['unresolved'] and not safety['rejected_in_motion_ms'],
          '4255 安全复核缺帧、未决、违规或运动中拒控')
    q = read(d/'next-stage.json')
    check(receipt['next_stage_digest'] == digest(q), '4255 复测队列摘要错误')
    check_queue(ticket, q)
    f = check_forecast()
    check(f['checkpoint'] == ticket['checkpoint']
          and f['used_ns'] == summary['budget']['used_ns'] == receipt['representative']['used_ns']
          and f['record']['data']['wall_ns'] > seal['wall']*1e9, '4255 容量预测未在补封后核算')
    car.update(initial_receipt_ns=car['sealed_ns'], sealed_ns=seal['end_ns'], sealed_wall=seal['wall'],
               supplement_ns=elapsed, elapsed_ns=car['elapsed_ns']+elapsed)
