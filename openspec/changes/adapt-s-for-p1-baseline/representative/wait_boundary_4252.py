"""仅核对 3682 组第 5 次诊断的末帧争议与独立补测。"""
from review_index import EVIDENCE, check, digest, read, sha, source_directory, unique
import wait_missing_4249 as first_wait
import wait_retry_4255 as previous


SOURCE = 's-q11-uuxh597u'
TOKEN = '4f525e028d1a4e5080ec3fc27d876468'
TICKET = '9a408574269434651c76cfbe41f1efba9a22e3a346279bd28cf44f7c14f6d5cb'
LOG = 'f527740338c3e64a3ee07dabf5b0aa543cc5e99f2780a388035dd2269043543d'
HEAD = 'fd780ae2e0dfccee6bb7fd408baffb0c039f83ec6a36c5d8c1c065815ff3e421'
ORDER = [4256,4250,4251,4252]
TOKENS = ['3e570b7b6f784b6cad4c4e6a25c8b3fb', '089907bff07b4eac8e453c504c69b8d3',
          'ff5d0ed2c74c4c10ab72e0d8271de716', TOKEN]
RESULTS = ['3cb22c1f719f78d0d7f31fcba7cd6db4cb0c4c3ddb8f42da8084540851d869ad',
           '898d50c3367dea1f4405c4c58c9fd249e4be4ee374da22388eeb57d0ecd83292',
           'e339ba931bfd120d9577dc1441e9fc19398776c35eef2fd69e5657f86e9e83ba']
ELAPSED = [249174999744,248852567919,249920359440,240740737651]
START_NS = 78315475778733
TERMINAL_NS = 7529934985639
LINKS = [dict(original=4249,retry=4255),dict(original=4255,retry=4256)]
RESULT = 'd6b8d3e6cff679605ac79fe1143f9dbabe138334a496537777c71c893739a855'
MANIFEST = '840d89f098b52278edd08e5fbbe7a2b4d5ea681e12bc35728888f1c5f92710c9'
READY = 'cd7aff01dd1ea05ba4e0270582468597cfa50bfaee986cdd8acdf7b08ddddc39'
RUNTIME = ['57b90dfdf13f321ced8484e9ec579edee88900b85ff74a1cc0ede1a8e45ac8a7',
           '5b6ca5323d10902fd69039b8b014a3fca04d8630bdad7c90dc3921d002a7bf25']
MIGRATION = 'b9445dfb36a1f66bf191447e8f08e046ba24c6d3e6a81e1b675ff34254bb399d'
PINS = dict(
    inputs='7689eb2887fd957ee25b552e75c6387101df8a7b89f42683e4d412c884f3e0ce',
    raw='2c72e8285100b3874a61395cbecc87293fba29ffd68e03f20d51979088ce30d9',
    supplement_ns=9452491518,
    seal='e1802c27e02b63dfeb573c252886546e9d6d41da9a604e731043dcf15aa18d0e',
    trace='3567fb6eb928918175bd840561c36c850ee465dc1e72770f176851e2227cec2e',
    safety='927a1c41867c94103fde00f6161a49cffe5341278b55b7d40f4d4307b5a80e48',
    position='66e68ee6d75ca45210646a10cdea358f3f19af355af57aa117db47765ac58716',
    repair='49e11112e2587584361f07d0d5ca237106c241adb82806cf327dfbafed241660')


def check_dispatch(ticket, logs, cars, reviewed):
    """本副本首车是 4255 的补测。后面三次才是诊断，两个第 5 次不可互换。"""
    starts = [e for e in logs if e['event']=='开始']
    budgets = [e for e in logs if e['event']=='派发预算']
    check(digest(ticket)==TICKET and ticket['out']==SOURCE and ticket['source']==previous.SOURCE
          and ticket['transition']==previous.MIGRATION and ticket['used_ns']==START_NS and digest(logs)==LOG
          and [(x['slot'],x['token']) for x in starts]==list(zip(ORDER,TOKENS))
          and [x['rep'] for x in starts]==[5,3,4,5] and all(x['cid']==first_wait.CID for x in starts)
          and [(x['slot'],x['completed']) for x in budgets]==list(zip(ORDER,range(340,344)))
          and budgets[-1]['head']==HEAD and not reviewed and not any(e['event']=='容量预测' for e in logs)
          and [x['event'] for x in logs[-6:]]==['派发预算','发车写盘检查','开始','回读','归档对账','异常']
          and logs[-2]['ns']==TERMINAL_NS and '附加等待日志与末帧时序不清' in logs[-1]['error'],
          '4252 原派发、迁移来源、末帧异常或日志不符')
    check([(c['slot'],c['token']) for c in cars]==list(zip(ORDER,TOKENS))
          and [c['kind'] for c in cars]==['retest']+['diagnostic']*3
          and [c['elapsed_ns'] for c in cars]==ELAPSED
          and all(c['platform']=='通过' and c['algorithm']=='失败' and c['frames']==3646 for c in cars[:-1])
          and cars[-1]['platform']==cars[-1]['algorithm']=='证据不足',
          '4252 车次顺序、用时、前三车或停派原判错配')


def check_queue(ticket, q):
    pending = ticket['pending_originals']
    check(ticket['stage_index']==q['stage_index']==2 and len(set(pending))==len(pending)==33
          and pending==ticket['available_originals']==q['pending_originals']==q['available_originals']
          and ticket['waiting_for_integration']==q['waiting_for_integration']==81
          and ticket['selected_executed']==q['selected_executed']==197
          and ticket['wait_retry']==ticket['next']==ticket['full_plan_next']==4256
          and ticket['queue']==[4256,*pending,*range(4250,4255)]
          and q['next']==q['full_plan_next']==4257 and not q['new_rechecks']
          and q['queue']==[4257,*pending,4253,4254],
          '4252 模拟恢复时补测优先级、剩余诊断或原始队列变化')


def check_successor(old, current, ticket, cars):
    rows = unique(old['records'],'slot')
    links = old['repair_links']
    expected = links+[dict(original=4252,retry=4257)]
    check(old['source']==current['previous']==ticket['source']==SOURCE and links[-2:]==LINKS
          and len(rows)==525 and max(rows)==4256 and not {4253,4254}.intersection(rows)
          and (rows[4255]['token'],rows[4255]['result_digest'])==(previous.TOKEN,previous.RESULT)
          and [rows[n]['result_digest'] for n in ORDER]==[*RESULTS,RESULT]
          and [rows[n]['token'] for n in ORDER]==TOKENS and rows[4252]['kind']=='diagnostic'
          and ticket['wait_retry']==ticket['next']==ticket['full_plan_next']==ticket['queue'][0]==4257
          and current['repair_links'][:len(expected)]==expected
          and ((cars and (cars[0]['slot'],cars[0]['kind'])==(4257,'retest'))
               or (not cars and current['records']==old['records'] and current['repair_links']==expected)),
          '4252 后续首车、关联补测、4255/4256 原判或未执行诊断不符')


def check_environment(d, ticket, old, proof):
    source = source_directory(SOURCE)
    previous_ticket = read(source/'prepare')
    held = [t for move in proof['scenes'].values() for t in move['records']]
    check(MIGRATION is not None and digest(proof)==ticket['transition']==MIGRATION
          and old['source']==ticket['source']==proof['source']==SOURCE and ticket['out']==d.name
          and digest(previous_ticket)==TICKET and ticket['stage_index']==2
          and proof==read(EVIDENCE/f'migration-R1-{SOURCE}.json')
          and proof['checkpoint']==digest(old) and proof['previous']==old['implementation']!=ticket['implementation']
          and proof['count']==len(old['records'])==len(held)==len(set(held))==525
          and set(held)=={r['token'] for r in old['records']} and proof['scenes'].keys()==old['bindings'].keys()
          and set(proof['changed'])=={'tad_ros_runtime.py'} and proof['old_environment']==previous_ticket['environments']
          !=proof['new_environment']==ticket['environments'] and all(m['before']!=m['after']
          and len(m['before'])==len(m['after'])==1
          and old['bindings'][cid]['seal']==m['seal'] for cid,m in proof['scenes'].items()),
          '4252 后继部署、场景或旧档迁移不符')
    paths = [folder/'S/adapter/tad_ros_runtime.py' for folder in (source,d)]
    check(all(p.resolve(strict=True)==p and p.is_file() for p in paths)
          and [sha(p.read_bytes()) for p in paths]==proof['changed']['tad_ros_runtime.py']==RUNTIME,
          '4252 后迁移实装文件与迁移凭证不符')


def check_budget(ticket, current, capture, summary, rows):
    """原始四次采集、一次补封，累计第 344 次，不应多出整十次预测。"""
    cars = capture['cars']
    p = current['recovery']
    used = START_NS + sum(ELAPSED) + PINS['supplement_ns']
    expected = [('副本前',previous.SOURCE,4256,340,START_NS)]
    expected.extend(('派发前',SOURCE,n,340+i,START_NS+sum(ELAPSED[:i])) for i,n in enumerate(ORDER))
    expected.append(('收尾',SOURCE,4257,344,used))
    check(digest(ticket)==TICKET and len(rows)==6 and len(cars)==4
          and [c['slot'] for c in cars]==ORDER and [c['elapsed_ns'] for c in cars[:-1]]==ELAPSED[:-1]
          and cars[-1]['initial_receipt_ns']==TERMINAL_NS and cars[-1]['token']==TOKEN
          and cars[-1]['initial_receipt_ns']-cars[-1]['start_ns']==p['active_ns']==ELAPSED[-1]
          and cars[-1]['supplement_ns']==p['supplement_ns']==PINS['supplement_ns']>0
          and cars[-1]['elapsed_ns']==p['active_ns']+p['supplement_ns'] and p['seal']==PINS['seal']
          and rows[0]['hash']==ticket['budget'] and rows[-2]['hash']==HEAD
          and rows[-1]['hash']==current['representative']['budget']
          and rows[-1]['data']['wall_ns']>cars[-1]['sealed_wall']*1e9
          and all(r['hash']==digest(r['data']) for r in rows)
          and all(b['data']['previous']==a['hash'] for a,b in zip(rows,rows[1:]))
          and [(q['point'],q['source'],q['slot'],q['completed'],q['used_ns']) for q in
               (v['data'] for v in rows)]==expected
          and summary=={k:v for k,v in rows[-1]['data'].items() if k not in ('version','limit','previous','wall_ns')}
          and current['representative']['used_ns']==capture['used_ns']==used,
          '4252 四次原计时、补封、预算次序或收尾不符')


def check_trace(trace):
    """末帧前已经写出的三行不在已读前缀中，不能当作末帧以后新增。"""
    w = trace['details']['waiting']
    expected = dict(calls=1421, logged=1422, errors=1800, cycles=1801, offset=5413222,
                    tail_bytes=9263, end_ms=182250, stamp=7475910686121, lines=5167,
                    last_native_line=56859, last_glog_line=36091, last_wait_wall_ns=1798261993239984000)
    unread = dict(read_rows=5164,unread_rows=3,cycles=1,waiting=1,first_glog_line=36089,last_glog_line=36091)
    check(all(type(w.get(k)) is int and w[k]==v for k,v in expected.items())
          and w['offset']==w['transfer']['offset']==w['transfer']['transferred']
          and digest(w['unread_before_end'])==digest(unread) and 'after_frame' not in w
          and digest(w['missing_callbacks'])==digest(dict(errors=1,waiting=1))
          and [(x['calls'],x['logged'],x['last']['line']) for x in w['groups']]==[(2,1,220),(1420,142,36091)]
          and [(w[k]['stamp_ms'],w[k]['frame_ms']) for k in ('first','last')]==[(2550,2600),(182150,182200)]
          and w['last_error']==[4,117316,7475830715682]
          and (w['last']['sequence'],w['last']['monotonic_ns'])==(117317,7475830734810)
          and trace['triggered'] is None and trace['business_metrics']=={} and not trace['drift']
          and trace['frames']['last']==w['end_ms'] and trace['count']==trace['sweep']['frames']==3646,
          '4252 已读前缀、未读控制周期、实收或旁证原判不符')
    lo,hi = w['wall_bounds_ns']
    last = w['last_wait_wall_ns']
    drain = w['drain']
    original = dict(ms=182250.,dispatch_ms=2250.,offset_before=5412358,offset_after=5413222,
                    sequence_before=117371,sequence_after=117379,start_ns=7475908421854,end_ns=7475910657703)
    check(w['clock_samples']>0 and [lo,hi]==[1798261993241516096,1798261993241530366]
          and last+1000<lo and w['last_wait_before_frame_ns']==[lo-last,hi-last]
          and w['last']['monotonic_ns'] + hi - w['stamp'] + 1000 < last
          and digest(drain)==digest(original) and drain['offset_after']==w['offset']
          and drain['start_ns']+hi-w['stamp']+1000 < last < drain['end_ns']+lo-w['stamp']-1000,
          '4252 分支与末帧时钟、最后实收或收尾边界错误')


def check_incident(car, proof, seal, begin, pause, stopped, boot):
    elapsed = seal['end_ns']-begin['ns']
    check(begin==seal['begin'] and begin['boot']==boot and begin['token']==TOKEN
          and pause['origin']=='本机服务异常'
          and car['start_ns']<car['read_ns']<car['sealed_ns']==TERMINAL_NS<pause['ns']
          <stopped['ns']<begin['ns']<seal['end_ns']
          and car['sealed_ns']-car['start_ns']==car['elapsed_ns']==proof['active_ns']==ELAPSED[-1]
          and elapsed==proof['supplement_ns']>0 and abs((seal['wall']-begin['wall'])*1e9-elapsed)<1e7
          and seal['head']==HEAD and seal['inputs']==proof['inputs'] and begin['raw']==proof['raw']
          and digest(seal)==proof['seal'], '4252 原计时、停派顺序、补封时长或来源不符')
    return elapsed


def check_replay(pos, trace, replay):
    mapping = replay['mapping']
    check(replay['proof']==digest(pos) and replay['token']==TOKEN
          and pos['review_frames']==trace['frames'] and mapping['last']==182250
          and pos['wait_frames']==dict(first_wait=2550,first_receive=2600,first_observation=34450,low=40200,
                                        second_wait=40350,stopped=41200,first_stopped_wait=41250,
                                        last_wait=182150,last_receive=182200,cut=182250)
          and all(mapping.get(prefix+k)==v for prefix,marks in
                  [('review.',trace['frames']),('wait.',pos['wait_frames'])] for k,v in marks.items())
          and all(type(t) is int and 0<=t<=182250 and t%50==0 for t in mapping.values())
          and set(map(str,mapping.values()))==replay['samples'].keys(),
          '4252 回放身份、末帧或同帧事件标签缺失')


def notice(run):
    pos = read(EVIDENCE/'position-4252.json')
    trace = read(EVIDENCE/'wait-count-4252.json')
    repair = read(EVIDENCE/'repair-4252.json')
    check(run['slot']==4252 and run['source']==SOURCE and run['first']==3682
          and run['token']==pos['original']==repair['original']==TOKEN
          and run['kind']=='diagnostic' and run['result']==pos['result_sha256']==RESULT
          and run['platform']==run['algorithm']=='证据不足' and 'frames' not in run
          and digest(pos)==PINS['position']==repair['original_digest'] and pos['kind']=='wait_unread_review'
          and digest(repair)==PINS['repair'] and repair['retry_slot']==4257
          and digest(trace)==pos['trace']==repair['trace']==PINS['trace'],
          '4252 旁证被误列为有效诊断或与补测错配')
    check_trace(trace)
    return ('[4252 诊断](../evidence/formal/position-4252.json)的末帧位于 182,250 毫秒。'
            '[两份日志](../evidence/formal/wait-count-4252.json)共核对 5,167 行相关记录。'
            '末帧已读 5,164 行，未读的 3 行同属末帧前的一个控制周期。'
            '最后一条等待分支日志的时间戳落在零超时收取区间，早于末帧结束约 1.532–1.546 毫秒。'
            '1,801 个控制周期、1,422 次等待分支分别对应 1,800 条实收错误码和 1,421 条实收等待回调。'
            '两项均少一条，原因未定。平台和算法均保留证据不足。'
            '[补测 4257](../evidence/formal/repair-4252.json)与原七次诊断分列。')


def inspect(d, ticket, logs, receipt, summary, cars, rows, reviewed):
    check_dispatch(ticket,logs,cars,reviewed)
    p = receipt['recovery']
    check(all(v is not None and p[k]==v for k,v in PINS.items()) and 'forecast_340' not in p
          and d.name==receipt['source']==p['source']==SOURCE and receipt['previous']==previous.SOURCE
          and p==summary['recovery'] and len(receipt['records'])==525 and receipt['repair_links'][-2:]==LINKS
          and receipt['last_event']=='异常' and summary['pause_request']==read(d/'pause-request.json')
          and [rows[n]['result_digest'] for n in ORDER]==[*RESULTS,RESULT]
          and [rows[n]['token'] for n in ORDER]==TOKENS,
          '4252 关闭记录、前车原判、来源或补测链不符')
    car = cars[-1]
    seal = read(d/'verified/seal-4252.json')
    elapsed = check_incident(car,p,seal,read(d/'verified/seal-start-4252.json'),summary['pause_request'],
                             logs[-1],ticket['boot']['id'])
    pos = read(EVIDENCE/'position-4252.json')
    repair = read(EVIDENCE/'repair-4252.json')
    trace = read(EVIDENCE/'wait-count-4252.json')
    safety = read(EVIDENCE/'safety-4252.json')
    entry = safety['entry']
    check(pos==read(d/'verified/position-4252.json') and pos['kind']=='wait_unread_review'
          and pos['slot']==p['slot']==entry['slot']==4252
          and car['token']==pos['original']==p['original']==repair['original']==safety['token']==TOKEN
          and pos['source']==entry['origin']==SOURCE and entry['campaign']['cid']==first_wait.CID
          and entry['campaign']['kind']=='diagnostic' and entry['campaign']['rep']==5
          and rows[4252]['manifest_sha256']==entry['manifest']==MANIFEST
          and rows[4252]['result_digest']==entry['result']==pos['result_sha256']==RESULT
          and rows[4252]['archive_digest']==entry['archive']==pos['archive_sha256']==seal['archive']
          and pos['algorithm']==pos['platform']=='证据不足'
          and not safety['algorithm_changed'] and not pos['control_rejections']
          and pos['seal']==p['seal'] and pos['raw']==p['raw']
          and digest(pos)==p['position']==repair['original_digest']
          and digest(trace)==p['trace']==pos['trace']==repair['trace']
          and digest(safety)==p['safety']==pos['safety']==repair['safety']
          and digest(repair)==p['repair'] and repair['retry_slot']==p['retry']==summary['next']==4257,
          '4252 诊断原判、封存、安全或补测绑定不符')
    check_trace(trace)
    check_replay(pos,trace,read(d/'verified/replay-4252.json'))
    check(car['frames']==pos['frame_count']==safety['frames']==3646 and safety['intervals']==3645
          and safety['minimum']==trace['sweep']['minimum'] and not safety['violations']
          and not safety['unresolved'] and not safety['rejected_in_motion_ms'],
          '4252 实际运动安全有违规、未决或凭证缺失')
    q = read(d/'next-stage.json')
    check(receipt['next_stage_digest']==digest(q) and summary['budget']['completed']==344
          and receipt['representative']['used_ns']==summary['budget']['used_ns']==START_NS+sum(ELAPSED)+elapsed,
          '4252 补测队列、预算或累计收尾用时错误')
    check_queue(ticket,q)
    car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=seal['end_ns'],sealed_wall=seal['wall'],
               supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)
