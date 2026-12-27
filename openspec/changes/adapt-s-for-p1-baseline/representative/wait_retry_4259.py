"""核对 4259 末周期缺证、事后容量补算及同版连续三张单车票。只读已关闭的凭证。"""
from review_index import EVIDENCE, HERE, check, digest, read, sha, source_directory, unique
import wait_retry_4265 as previous


SLOT = 4259
NEXT = 4267
SOURCE = 's-q11-qiys2knz'
PREVIOUS = 's-q11-os3mos4a'
TOKEN = '94ab04fef38145e18659bfbb55c91a6c'
CID = previous.CID
KIND = 'wait_terminal_gap_review'
WARNING = '两份原始控制、错误与等待日志不符'
FRAMES = 3646
PRIOR_RECORDS = 541
BEFORE_NS = 82813997307830
ACTIVE_NS = 250556683692
TERMINAL_NS = 21589586141429
TICKET = '7c3d6c383627a2e46224a54101bdf7a98befb4ebaf9725f84a203ed39d3e592b'
LOG = '7f9c30554e0d3bffe3d7e7cc54f2efca0891cb040f8352e2cc162381f631119c'
HEAD = '07f9783d0894c35f460db72ac3a2439425880eeb5ef585eb00f4c67d02dc0618'
RESULT = 'd95044572f480a5775f1db26a3672c7480ad994eba7c911845df3c9a665767d7'
MANIFEST = '5a13b4454c4a51887f98c1f34cfbfbd9ee74cf13826fc19343606a1cf4746531'
STOPPED = '2f36ccb3055f4f6f57962a88ca7226cca268e692e2b7539f379e679ac5829938'
INDEPENDENT = '5e246da08076097a7d91366c72384cfab41d5b81e750a4b6a3e12333a8a7b636'
READY = '8152ae1341de5f7f2be63f08d8d968b44c8a5ab1db15bf3f45c125e8244eb825'
CAPACITY_HEAD = '95da924bcf1ed6350469e0506382c6ba9c24843f0e9f090162770539ec898402'
MIGRATION = '9951a2c096acab9b1eb556e00dbb5589866977017dd5ba3fbd458dd51eb0d127'
POINTS = dict(first_observation=34050,low=39800,first_wait=39950,first_receive=39950,stopped=40800,
              freeze_request=40800,freeze_frozen=40850,freeze_resumed=40900,first_stopped_wait=40850,
              control_accepted=41100,last_wait=182150,last_receive=182200,cut=182250)
PINS = dict(
    inputs='652e541a848240609882d09f088198c403bb9d27d0e5dd7bac8112bac6f9e5fd',
    raw='9558769f686640f904c35d6f5d371ea0388bc9e24f204c201bba343556d1045f',
    supplement_ns=9345290359,
    seal='e5138c543160f9c4c712e6b60ec08fe852c100c1c34b2156fa34213b46b2e494',
    trace='72dd1af423cd044c22cac797500f13fd5cf9c3144296fab6be74d3ea7a1d5276',
    safety='57725eb3234b9f539d1ab95d80cc926ec2d9433c8196bbc54325a95b45710050',
    position='7ee603b03743e4c1fa2cfed82be6e8014a484eb93a697075978fa7f44cb81a4f',
    repair='786c5f98e147652e41e1eb35dc080108acb4418708542cfd6368e2b581eaccd2',
    forecast_360='ae75232bbfb7572604ad11b211276fcb36917771b77894545bba6e57967fb936')
CLOSED_NS = BEFORE_NS+ACTIVE_NS+PINS['supplement_ns']
RUNTIME = [previous.RUNTIME[1], 'dca31d2b02f3a09f5313feaffbf209c926438e250d4ba707b236a6650bf122a4']
RECORDING = ['c5a654bfbf65850e67edaa7519be2fb565bc62bb6d6511c526bca71bc325fa19',
             'f7c904e5311a2e9c079941dd3fbeeea2968207b19d044031bb8a51ad4badf5fd']
LINKS = previous.LINKS + [dict(original=4265,retry=4266)]
LINK = dict(original=SLOT,retry=NEXT)
PENDING = previous.PENDING
DIAGNOSTICS = list(range(4260,4265))
VALIDATION = [(NEXT,'retest',3),(4260,'diagnostic',3),(4261,'diagnostic',4)]
# 本票关段后独立复核。只约束后继票，不要求当前车预先拥有报告。
REVIEW_PINS = {
    4267: 'a548cb73011d1c2787529f6096dd475b0b22caac8cf654178a24f77836e4e7d8',
    4260: 'ccd24e25c0ef22d697a3eae003aee9dee24fac08d9c8b934468b835917eb03d8',
    4261: '182580e20fff22c0e432d784daf1d17affacd936063122b44ed31517af8cbca0',
}
STAGE_NOTE = (
    '第 360 次实采为[诊断 4259](../evidence/formal/position-4259.json)。'
    '[原始核对](wait-stop-4259.json)和[独立复算](stopped4259/audit-4259.json)均显示，'
    '两份日志在原读界内一致，末个控制周期缺少错误码和等待两条实收。错误码发布调用和等待分支入口'
    '早于末帧，等待发布时刻和缺失原因未确定。平台与算法均保留证据不足。'
    '[事后容量补算](../evidence/formal/capacity-recovery-360.json)只计原实采和补封耗时。'
    '[同条件补测 4267](../evidence/formal/repair-4259.json)在此关闭点尚未发车，未替代原诊断。')


def check_history(rows):
    """两张旧版正常票和本次异常票的身份单独固定，沿用此前全部核对。"""
    expected = {
        4266: ('s-q11-nhbconvi','retest','fb4f9762fa264a2d8ca3894b1e58ab9a',
               '2f639fe289a2f4a173f8c249462b673f6943f80f4c4a60264e08789af9e9db3e'),
        4258: (PREVIOUS,'diagnostic','69347929bd5d4a4c9c0efb3bd0ac90ba',
               '54df61d54b4cb86294f62a0d6309466e4517056adf1740ae3b9bfbb512e874ec'),
        SLOT: (SOURCE,'diagnostic',TOKEN,RESULT),
    }
    check(len(rows)==PRIOR_RECORDS and set(expected)<=rows.keys()
          and all(tuple(rows[n][k] for k in ('source','kind','token','result_digest'))==v
                  for n,v in expected.items()) and rows[SLOT]['manifest_sha256']==MANIFEST,
          '4259 及前两张单车票原判、来源或位置不符')
    previous.check_history({n:r for n,r in rows.items() if n not in expected})


def check_forecast(record=None):
    """只认补封后以本车原派发头追加的第 360 次容量预测。"""
    proof = read(EVIDENCE/'capacity-recovery-360.json')
    item = proof['record'] if record is None else record
    v = item['data']
    check(digest(proof)==PINS['forecast_360'] and proof['record']==item
          and proof['original_head']==v['previous']==HEAD and proof['head']==item['hash']==digest(v)==CAPACITY_HEAD
          and proof['token']==TOKEN and proof['ticket']==TICKET and proof['closed_log']==LOG
          and proof['terminal_ns']==TERMINAL_NS and proof['original_used_ns']==BEFORE_NS
          and proof['active_ns']==ACTIVE_NS and proof['supplement_ns']==PINS['supplement_ns']>0
          and proof['seal']==PINS['seal'] and proof['used_ns']==v['used_ns']==CLOSED_NS
          and v['point']=='每十次' and proof['source']==v['source']==SOURCE
          and proof['slot']==v['slot']==SLOT and v['completed']==360 and not v['stop']
          and v['limit']==200*2**30 and v['time_limit_ns']==28*3_600_000_000_000,
          '4259 补封计时、第 360 次补算来源、派发头或追加行不符')
    forecast = v['forecast']
    categories = forecast['by_category']
    check(tuple(forecast['reference'][k] for k in ('original','diagnostic','retest','long_samples'))==(306,163,72,396)
          and 'S08' in categories and sum(q['archived'] for q in categories.values())==360
          and sum(q['remaining'] for q in categories.values())==forecast['remaining']==105
          and sum(v['allocated'].values())==v['bytes']==v['limit']-v['remaining_bytes']
          and v['shortage_bytes']==v['disk_shortage_bytes']==0
          and v['required_bytes']==forecast['peak_increment']>=2**30,
          '4259 事后容量补算的原始、诊断、补测计数或空间不符')
    return proof


def _budget(ticket, current, capture, summary, rows, expected):
    check(len(rows)==len(expected) and rows[0]['hash']==ticket['budget']
          and rows[-1]['hash']==current['representative']['budget']
          and all(r['hash']==digest(r['data']) and r['data']['limit']==200*2**30
                  and r['data']['time_limit_ns']==28*3_600_000_000_000
                  and r['data']['time_approval']==digest(ticket['time_extension']) for r in rows)
          and all(b['data']['previous']==a['hash'] for a,b in zip(rows,rows[1:]))
          and [(q['point'],q['source'],q['slot'],q['completed'],q['used_ns']) for q in
               (r['data'] for r in rows)]==expected
          and summary=={k:v for k,v in rows[-1]['data'].items() if k not in ('version','limit','previous','wall_ns')}
          and current['representative']['used_ns']==capture['used_ns']==expected[-1][-1],
          '4259 或后续单车票预算顺序、累计时间、容量上限或收尾不符')


def check_budget(ticket, current, capture, summary, rows):
    check(len(rows)==4 and len(capture['cars'])==1 and current['source']==SOURCE
          and digest(ticket)==TICKET and ticket['used_ns']==BEFORE_NS and rows[1]['hash']==HEAD,
          '4259 缺少副本前、派发、事后预测或收尾预算')
    proof = check_forecast(rows[2])
    p = current['recovery']
    car, = capture['cars']
    before,after = [r['data']['forecast']['by_category'] for r in rows[1:3]]
    check(before.keys()==after.keys() and all(v['remaining']==before[k]['remaining']
          and v['archived']==before[k]['archived']+(k=='S08') for k,v in after.items()),
          '4259 事后补算只准新增本次 S08 诊断')
    check(proof['checkpoint']==ticket['checkpoint'] and digest(proof)==p['forecast_360']
          and p['seal']==proof['seal'] and p['source']==SOURCE and p['slot']==SLOT
          and p['original']==car['token']==TOKEN and car['kind']=='diagnostic' and car['slot']==SLOT
          and car['initial_receipt_ns']==TERMINAL_NS and TERMINAL_NS-car['start_ns']==p['active_ns']==ACTIVE_NS
          and car['supplement_ns']==p['supplement_ns']==proof['supplement_ns']
          and car['elapsed_ns']==ACTIVE_NS+p['supplement_ns']
          and car['sealed_wall']*1e9<rows[2]['data']['wall_ns']<rows[3]['data']['wall_ns'],
          '4259 原实采、补封、容量补算或收尾时序不符')
    _budget(ticket,current,capture,summary,rows,[
        ('副本前',PREVIOUS,SLOT,359,BEFORE_NS),('派发前',SOURCE,SLOT,359,BEFORE_NS),
        ('每十次',SOURCE,SLOT,360,CLOSED_NS),('收尾',SOURCE,NEXT,360,CLOSED_NS)])
    return digest(proof)


def check_dispatch(ticket, logs, cars, reviewed):
    previous.validation_limit(ticket,2)
    check(ticket['source']==PREVIOUS and ticket['out']==SOURCE and digest(ticket)==TICKET
          and ticket['used_ns']==BEFORE_NS and digest(logs)==LOG and not reviewed
          and [(c['slot'],c['kind'],c['token']) for c in cars]==[(SLOT,'diagnostic',TOKEN)]
          and cars[0]['algorithm']==cars[0]['platform']=='证据不足'
          and [e['event'] for e in logs[-6:]]==['派发预算','发车写盘检查','开始','回读','归档对账','异常']
          and [(e['slot'],e['completed'],e['head']) for e in logs if e['event']=='派发预算']==[(SLOT,359,HEAD)]
          and [(e['slot'],e['token'],e['rep'],e['cid']) for e in logs if e['event']=='开始']==[(SLOT,TOKEN,2,CID)]
          and logs[-2]['ns']==TERMINAL_NS and logs[-4]['ns']==TERMINAL_NS-ACTIVE_NS
          and not any(e['event'] in ('容量预测','复核后复测') for e in logs)
          and WARNING in logs[-1]['error'] and WARNING in logs[-2]['result']['warning'],
          '4259 原日志、异常、单车票、派发顺序或缺证原判变化')


def check_incident(car, proof, seal, begin, pause, stopped, boot):
    elapsed = seal['end_ns']-begin['ns']
    check(seal['begin']==begin and begin['boot']==boot and begin['token']==TOKEN
          and pause['origin']=='本机服务异常'
          and car['start_ns']<car['read_ns']<car['sealed_ns']==TERMINAL_NS<pause['ns']
          <stopped['ns']<begin['ns']<seal['end_ns'] and stopped['wall']<begin['wall']<seal['wall']
          and TERMINAL_NS-car['start_ns']==car['elapsed_ns']==proof['active_ns']==ACTIVE_NS
          and elapsed==proof['supplement_ns']==PINS['supplement_ns']>0
          and abs((seal['wall']-begin['wall'])*1e9-elapsed)<10**7
          and seal['head']==HEAD and seal['inputs']==proof['inputs']==PINS['inputs']
          and begin['raw']==proof['raw']==PINS['raw'] and digest(seal)==proof['seal']==PINS['seal'],
          '4259 原实采、停派、补封、原件或时钟不符')
    return elapsed


def _original():
    """独立复查报告形成于补封前，保留当时的文件、时钟与实收缺口。"""
    report = read(HERE/'wait-stop-4259.json')
    stopped = read(HERE/'wait-stopped-4259.json')
    audit = read(HERE/'stopped4259/audit-4259.json')
    files = report['bindings']
    missing = report['missing']
    check(digest(report)==STOPPED and digest(stopped)==report['stopped_sha256'] and digest(audit)==INDEPENDENT
          and report['source']==audit['source']==SOURCE and report['slot']==audit['slot']==SLOT
          and report['token']==audit['token']==TOKEN and report['manifest']==audit['manifest_sha256']==MANIFEST
          and report['status']['result']==RESULT and audit['ticket']==stopped['incident']['ticket']==TICKET
          and stopped['incident']['progress']==LOG and len(files['files'])==28
          and digest(files['files'])==PINS['inputs'] and digest([files['raw'],files['links']])==PINS['raw']
          and report['partition']['equal'] and report['partition']['after_empty']
          and report['observed_prefix']['full_window_passed'] is audit['admissible'] is False
          and missing['error_call_before_end'] is True and missing['wait_call_before_end'] is None
          and missing['received_time_known'] is False and missing['attribution'] is None,
          '4259 已留存原件、原判或独立双日志结论变化')
    return report,stopped,audit


def check_trace(trace):
    report,stopped,audit = _original()
    prefix = report['observed_prefix']
    gap = report['missing']
    w = trace['details']['waiting']
    expected = dict(errors=1821,cycles=1822,logged=1445,calls=1444,missing_cycle=1822,
                    stamp=21529074326627,end_ms=182250,offset=5479016,tail_bytes=6748,lines=5234,
                    last_native_line=57526,last_glog_line=36518,clock_samples=4550,
                    last_wait_wall_ns=1798276046399935000)
    order = {k:prefix['order'][k] for k in ('error_first','same_frame','min_ns','max_ns')}
    order['monitor_since_ms'] = {'/nav_error_code':0.,'/obstime_count':0.}
    check(all(type(w.get(k)) is int and w[k]==v for k,v in expected.items())
          and digest(w['order'])==digest(order) and w['source_sha256']==prefix['source_sha256']
          and w['sequence_sha256']=='b6ad033bb3f1a70e618012d287b3996a5d6de07d9fa933ff980720d8a113e808'
          and w['errors_sha256']=='afd66217da28449f5a4b03e58ad1a55516d0879db5d21da73c17804bd27e502b'
          and w['cycles']==w['missing_cycle']==prefix['missing_cycle']==w['errors']+1
          and w['logged']==w['calls']+1 and w['wait_call_before_end'] is None
          and digest(w['missing_callbacks'])==digest(dict(errors=1,waiting=1))
          and not {'after_frame','after_end','unread_before_end','drain'}.intersection(w)
          and w['groups']==stopped['groups'] and w['transfer']==stopped['transfer']
          and w['log_hashes']==dict(native=audit['raw_sha256'],glog=audit['glog_sha256'])
          and w['tail_sha256']==audit['tail_sha256'] and w['last_error']==[4,118023,21529011588672]
          and [(w[k]['stamp_ms'],w[k]['frame_ms'],w[k]['sequence'],w[k]['monotonic_ns'])
               for k in ('first','last')]==[(39950,39950,24798,21384681777520),(182150,182200,118024,21529011856063)]
          and trace['triggered'] is None and trace['business_metrics']=={} and not trace['drift']
          and trace['frames']['last']==w['end_ms'] and trace['count']==trace['sweep']['frames']==FRAMES,
          '4259 实收前缀、末轮缺口、原判或日志读界变化')
    lo,hi = w['wall_bounds_ns']
    last = w['last_wait_wall_ns']
    check(w['wall_bounds_ns']==stopped['end_wall_bounds_ns']
          and w['dispatch_wall_bounds_ns']==stopped['dispatch_wall_bounds_ns']
          and w['conservative_bounds_ns']==gap['conservative_bounds_ns']==audit['envelope_ns']
          and w['last']['monotonic_ns']+hi-w['stamp']+1000<last==gap['lines'][-1][2]
          and last+1000<w['conservative_bounds_ns'][0]<=lo<=hi<=w['conservative_bounds_ns'][1]
          and w['last_wait_before_frame_ns']==[lo-last,hi-last],
          '4259 末次实收、等待入口或开始及末帧时钟不符')
    pause = trace['details']['clock_pause']
    claim = pause['receipt']
    begin,end = claim['begin_ns'],claim['end_ns']
    controls,held = pause['controls'],pause['at_hold']
    check(claim['token']==TOKEN and claim['cid']==CID and claim['status']=='resumed'
          and claim['resume']==dict(token=TOKEN,phase='running')
          and claim['request']['due']==claim['frozen']['due']==claim['request']['ms']==40800
          and claim['frozen']['ms']==40850 and claim['request']['speed']==claim['frozen']['speed']==0
          and end-begin==pause['elapsed_ns']==stopped['pause']['elapsed_ns'] and pause['simulation_advance_ms']==0
          and claim['request']['stamp']<=claim['request_ns']<=begin
          and claim['frozen']['stamp']==controls[0]['stamp']<=begin<end<=controls[1]['stamp']
          and [v['ms'] for v in controls]==list(range(40850,41851,50))
          and all(v['speed']==0 and v['brake']==1 for v in controls)
          and all(v['accepted'] is False and v['reason']=='control_not_allowed' and v['sequence']==0
                  and v['age']['wall_only_expired'] is (i<2) and v['age']['confirming_renewal'] is (i>=2)
                  for i,v in enumerate(controls[1:5]))
          and all(v['accepted'] is True and v['reason']=='accepted' for v in [controls[0],*controls[5:]])
          and controls[0]['sequence']==807 and controls[5]['sequence']==858
          and not pause['received_during_hold'] and len(held)==22
          and all(v['stamp_ms']==40850 and end<=v['monotonic_ns'] for v in held)
          and all(a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns'] for a,b in zip(held,held[1:])),
          '4259 冻结期间实收、恢复后同戳回调或拒控续期不符')


def check_replay(pos, trace, replay):
    times = replay['mapping']
    check(POINTS is not None and replay['proof']==digest(pos) and replay['token']==TOKEN
          and pos['review_frames']==trace['frames'] and digest(pos['wait_frames'])==digest(POINTS)
          and times['last']==POINTS['cut']==(FRAMES-1)*50 and POINTS['control_accepted']==41100
          and replay['samples'][str(POINTS['control_accepted'])]['speed']==0
          and all(times.get(prefix+k)==v for prefix,marks in
                  [('review.',trace['frames']),('wait.',pos['wait_frames'])] for k,v in marks.items())
          and all(type(t) is int and 0<=t<=POINTS['cut'] and t%50==0 for t in times.values())
          and set(map(str,times.values()))==replay['samples'].keys(),
          '4259 回放身份、末帧或同帧事件标签缺失')


def inspect(d, ticket, logs, receipt, summary, cars, rows, reviewed):
    check_dispatch(ticket,logs,cars,reviewed)
    history = unique(receipt['records'],'slot')
    check_history(history)
    p = receipt['recovery']
    check(rows=={SLOT:history[SLOT]} and all(v is not None and p[k]==v for k,v in PINS.items())
          and {k for k in p if k.startswith('forecast_')}=={'forecast_360'}
          and d.name==receipt['source']==p['source']==SOURCE and receipt['previous']==PREVIOUS
          and p==summary['recovery'] and len(receipt['bindings'])==102 and receipt['repair_links'][-len(LINKS):]==LINKS
          and receipt['last_event']=='异常' and summary['pause_request']==read(d/'pause-request.json'),
          '4259 补封、关闭记录、原始来源或历史关联不符')
    car, = cars
    seal = read(d/'verified/seal-4259.json')
    elapsed = check_incident(car,p,seal,read(d/'verified/seal-start-4259.json'),summary['pause_request'],
                             logs[-1],ticket['boot']['id'])
    pos,repair,trace,safety = [read(EVIDENCE/f'{k}-4259.json') for k in ('position','repair','wait-count','safety')]
    entry = safety['entry']
    job = entry['campaign']
    check(pos==read(d/'verified/position-4259.json') and pos['kind']==KIND
          and pos['slot']==p['slot']==entry['slot']==job['slot']==SLOT and job['cid']==CID
          and job['kind']=='diagnostic' and job['rep']==2 and job['side']==0
          and pos['original']==p['original']==repair['original']==safety['token']==TOKEN
          and pos['source']==entry['origin']==SOURCE and entry['manifest']==MANIFEST
          and entry['result']==pos['result_sha256']==RESULT
          and rows[SLOT]['archive_digest']==entry['archive']==pos['archive_sha256']==seal['archive']
          and pos['algorithm']==pos['platform']=='证据不足' and not pos['control_rejections']
          and not safety['algorithm_changed'] and pos['seal']==p['seal'] and pos['raw']==p['raw']
          and digest(pos)==p['position']==repair['original_digest']
          and digest(trace)==p['trace']==pos['trace']==repair['trace']
          and digest(safety)==p['safety']==pos['safety']==repair['safety']
          and digest(repair)==p['repair'] and repair['retry_slot']==p['retry']==summary['next']==NEXT,
          '4259 缺证原判、补封、安全或下一补测投影错位')
    check_trace(trace)
    replay = read(d/'verified/replay-4259.json')
    check(replay['entry']==entry and rows[SLOT]['replay']==digest(replay)
          and car['frames']==pos['frame_count']==safety['frames']==FRAMES and safety['intervals']==FRAMES-1
          and safety['minimum']==trace['sweep']['minimum'] and not safety['violations']
          and not safety['unresolved'] and not safety['rejected_in_motion_ms'],
          '4259 回放、运动安全或未决区间不符')
    check_replay(pos,trace,replay)
    q = read(d/'next-stage.json')
    check(receipt['next_stage_digest']==digest(q) and summary['budget']['completed']==360
          and receipt['representative']['used_ns']==summary['budget']['used_ns']==CLOSED_NS
          and digest(check_forecast())==p['forecast_360'],'4259 后队列、补算或累计时长不符')
    check_queue(ticket,q)
    car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=seal['end_ns'],sealed_wall=seal['wall'],
               supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)


def pending_after(count):
    """保留未绑定 S09 在全队列内的顺序。已绑定的 Q26.8 仍优先。"""
    check(type(count) is int and 0<=count<=len(VALIDATION),'4259 后单车复核数量无效')
    if not count:
        return NEXT,[NEXT,*PENDING,*DIAGNOSTICS]
    return DIAGNOSTICS[count-1],[*PENDING,*DIAGNOSTICS[count-1:]]


def _schedule(q, count):
    first,queue = pending_after(count)
    check(q['stage_index']==2 and q['next']==q['full_plan_next']==first and q['queue']==queue
          and q['pending_originals']==q['available_originals']==PENDING
          and q['selected_executed']==206 and q['waiting_for_integration']==81
          and q['new_rechecks']==[] and len(q['reopen'])==len(set(q['reopen']))==8,
          '4259 后优先补测、剩余诊断、S09 原始位置或待接入范围错误')


def check_queue(ticket, q):
    previous.validation_limit(ticket,2)
    _schedule(q,0)
    check(ticket['source']==PREVIOUS and ticket['out']==SOURCE
          and all(q[k]==ticket[k] for k in ('blocked','scope','reopen')),
          '4259 关闭点范围、绑定或前序来源变化')


def validation_limit(ticket, offset=0):
    check(type(offset) is int and 0<=offset<len(VALIDATION) and MIGRATION is not None and CLOSED_NS is not None,
          '4259 补封、迁移未获确认或超过三次单车范围')
    limit = ticket.get('pause_after')
    check(type(limit) is int and limit==1 and ticket.get('preview_only') is False,
          '4259 后须逐票一车并各自关闭')
    _schedule(ticket,offset)
    fields = {'motion_retry','lease_retry','ld_retry','wait_retry'}.intersection(ticket)
    if ticket['source']==SOURCE:
        check(offset==0 and ticket['transition']==MIGRATION and fields=={'wait_retry'}
              and ticket['wait_retry']==NEXT and ticket['used_ns']==CLOSED_NS,
              '4259 首副本迁移、补测登记或补封累计用时错配')
    else:
        # 首个副本可以在发车写盘检查处暂停。此时关联已登记、实耗与实跑数均未增加。
        check(not fields and ticket['transition'] is None
              and (ticket['used_ns']>CLOSED_NS if offset else ticket['used_ns']==CLOSED_NS),
              '4259 同版续票重复登记、重复迁移或累计用时不符')
    return limit


def check_environment(d, ticket, old, proof):
    validation_limit(ticket)
    origin = source_directory(SOURCE)
    prior = read(origin/'prepare')
    q = read(origin/'next-stage.json')
    check_queue(prior,q)
    held = [t for m in proof['scenes'].values() for t in m['records']]
    changed = {'tad_ros_runtime.py':RUNTIME,'recording.py':RECORDING}
    check(ticket['source']==old['source']==proof['source']==SOURCE and ticket['out']==d.name
          and old['next_stage_digest']==digest(q) and all(ticket.get(k)==v for k,v in q.items())
          and old['representative']['ticket']==digest(prior)==TICKET and old['representative']['used_ns']==CLOSED_NS
          and proof==read(EVIDENCE/f'migration-R1-{SOURCE}.json') and digest(proof)==MIGRATION
          and proof['checkpoint']==digest(old) and proof['previous']==old['implementation']!=ticket['implementation']
          and proof['count']==len(old['records'])==len(held)==len(set(held))==PRIOR_RECORDS
          and set(held)=={r['token'] for r in old['records']} and len(proof['scenes'])==102
          and proof['scenes'].keys()==old['bindings'].keys() and proof['changed']==changed
          and proof['old_environment']==prior['environments']!=proof['new_environment']==ticket['environments']
          and all(m['before']!=m['after'] and len(m['before'])==len(m['after'])==1 and m['records']
                  and old['bindings'][cid]['seal']==m['seal'] for cid,m in proof['scenes'].items()),
          '4259 迁移、旧档、两项环境变更或 102 组绑定不符')
    for name,hashes in changed.items():
        paths = [folder/'S/adapter'/name for folder in (origin,d)]
        check(all(p.is_file() and p.resolve()==p for p in paths)
              and [sha(p.read_bytes()) for p in paths]==hashes,f'4259 迁移前后实装文件不符 {name}')


def check_prior_reviews(rows, count, implementation):
    """只在审计后继票时核对已完成的单车。归档和就绪凭证本身不能代替独立报告。"""
    sources = set()
    for i,(slot,kind,rep) in enumerate(VALIDATION[:count]):
        row = rows[slot]
        name = source_directory(row['source']).name
        path = HERE/f'wait-listener-{slot}-{name}.json'
        check(REVIEW_PINS[slot] is not None and path.is_file() and path.resolve()==path,
              f'{slot} 缺独立逐车报告或未经固定，不能核准后续票')
        report = read(path)
        check(digest(report)==REVIEW_PINS[slot] and name not in sources and report['source']==name
              and report['slot']==slot and report['token']==row['token'] and report['implementation']==implementation
              and report['signed_off'] is False and report['concerns']==[],
              f'{slot} 独立报告、实装版本、运行号或未决项不符')
        sources.add(name)
        v,facts,terminal = report['validation'],report['wait'],report['terminal']
        check(v['basis']==SOURCE and v['offset']==i and v['limit']==1 and v['archived']==[slot]
              and v['origin']=='指定归档次数' and v['unstarted'] is None and v['next']==pending_after(i+1)[0]
              and v['outcomes']==[{k:facts[k] for k in ('slot','token','kind','platform','algorithm')}]
              and facts['slot']==slot and facts['token']==terminal['token']==row['token'] and facts['source']==name
              and facts['kind']==row['kind']==kind and facts['rep']==rep and facts['parent']==(SLOT if i==0 else None)
              and facts['manifest']==row['manifest_sha256'] and facts['result']==row['result_digest']
              and facts['platform']=='通过' and facts['triggered'] is True and facts['source_time']['ok'] is True
              and terminal['applicable'] is True and terminal['new_monitor'] is True and terminal['listener']['ok'] is True,
              f'{slot} 单车身份、原判、源时间、暂停、末帧交接或复核顺序不符')


def validation_offset(old, ticket):
    """按真实关联与已归档集合判进度。只有前三车均获同版独立确认才返回 None。"""
    check(old['source']==ticket['source'] and old['representative']['used_ns']==ticket['used_ns'],
          '4259 后续票的前序或累计时间与关闭点不符')
    prior = unique(old['records'],'slot')
    seen = {slot for slot,_,_ in VALIDATION if slot in prior}
    count = len(seen)
    check(seen=={n for n,_,_ in VALIDATION[:count]} and len(prior)>=PRIOR_RECORDS+count
          and (count==len(VALIDATION) or len(prior)==PRIOR_RECORDS+count)
          and prior.get(SLOT,{}).get('source')==SOURCE and prior[SLOT]['token']==TOKEN
          and prior[SLOT]['result_digest']==RESULT,'4259 后已归档前缀断裂或夹入其他车次')
    links = old['repair_links']
    if old['source']==SOURCE:
        check(not count and links[-len(LINKS):]==LINKS and old['representative']['ticket']==TICKET,
              '4259 原关闭点误登记或提前执行 4267')
    else:
        check(links.count(LINK)==1 and links[links.index(LINK)-len(LINKS):links.index(LINK)]==LINKS
              and old['implementation']==ticket['implementation'], '4259 后续票缺少唯一关联或跨版本')
    if len(prior)==PRIOR_RECORDS+count:
        check_history({k:r for k,r in prior.items() if k not in seen})
    check_prior_reviews(prior,count,old['implementation'])
    if count==len(VALIDATION):
        return None
    validation_limit(ticket,count)
    return count


def check_successor(old, current, ticket, cars):
    offset = validation_offset(old,ticket)
    check(offset is not None and len(cars)<=1,'4259 单车票超出复核范围')
    prior,records = (unique(v['records'],'slot') for v in (old,current))
    links = old['repair_links']
    if old['source']==SOURCE:
        links = links+[LINK]
    else:
        src = source_directory(old['source'])
        last = read(src/'prepare')
        q = read(src/'next-stage.json')
        keys = ('selection','approval','implementation','revision','support','environments','writer_review','time_extension')
        proof = source_directory(current['source'])/'S/runs/tad-sim/representative-migration.json'
        check(last['pause_after']==1 and last['out']==old['source'] and digest(last)==old['representative']['ticket']
              and all(last[k]==ticket[k] for k in keys) and all(ticket.get(k)==v for k,v in q.items())
              and old['bindings']==current['bindings'] and not proof.exists() and not proof.is_symlink(),
              '4259 同版续票、既有绑定或迁移凭证变化')
    jobs = VALIDATION[offset:offset+len(cars)]
    check(old['source']==current['previous'] and current['source']==ticket['out']
          and current['representative']['ticket']==digest(ticket) and current['implementation']==ticket['implementation']
          and links[-len(LINKS)-1:]==LINKS+[LINK] and current['repair_links']==links
          and current['bindings'].keys()==old['bindings'].keys() and current['batch']==old['batch']
          and [(c['slot'],c['kind']) for c in cars]==[(slot,kind) for slot,kind,_ in jobs]
          and all(records.get(k)==v for k,v in prior.items()) and records.keys()-prior.keys()=={c['slot'] for c in cars}
          and len(unique(current['records'],'token'))==PRIOR_RECORDS+offset+len(cars),
          '4259 后旧档、补测登记、批次、实装或本票派车身份错误')
    for car,(slot,kind,rep) in zip(cars,jobs):
        rec = records[slot]
        replay = read(source_directory(current['source'])/f'verified/replay-{slot}.json')
        entry = replay['entry']
        job = entry['campaign']
        check(car['token']==rec['token']==replay['token'] and rec['replay']==digest(replay)
              and rec['source']==entry['origin']==current['source'] and rec['manifest_sha256']==entry['manifest']
              and rec['result_digest']==entry['result'] and rec['archive_digest']==entry['archive']
              and entry['slot']==job['slot']==slot and job['batch']==old['batch']
              and job['side']==0 and job['cid']==CID and job['kind']==rec['kind']==kind and job['rep']==rep
              and replay['platform']==car['platform'] and replay['algorithm']==car['algorithm'],
              f'{slot} 单车复核条件、重复序号、原判或回放身份错误')


def validation_log(ticket, logs, offset=0):
    limit = validation_limit(ticket,offset)
    check(logs and logs[-1]['event']=='暂停'
          and not any(e['event'] in ('异常','复核后复测','容量预测','拒控留档') for e in logs),
          '4259 后单车票异常或额外预测、补测，须按实际停派另行核实')
    starts = [e for e in logs if e['event']=='开始']
    budgets = [e for e in logs if e['event']=='派发预算']
    slot,kind,rep = VALIDATION[offset]
    check(len(starts)<=len(budgets)<=limit
          and all((v['slot'],v['completed'])==(slot,360+offset) for v in budgets)
          and all((v['slot'],v['rep'],v['cid'])==(slot,rep,CID) and v['recover'] is False for v in starts),
          '4259 后单车票次数、位置、重复序号或预算错位')
    return offset,starts,budgets


def validation_stop(d, ticket, logs, current, summary, cars, dispatched):
    offset,starts,budgets = dispatched
    check(dispatched==validation_log(ticket,logs,offset),'4259 后派发日志复核不符')
    n = len(cars)
    q = read(d/'next-stage.json')
    _schedule(q,offset+n)
    next_slot = q['next']
    check([(c['slot'],c['token']) for c in cars]==[(x['slot'],x['token']) for x in starts]
          and current['source']==d.name==ticket['out']==summary['source'] and summary['sealed']==n
          and 'recovery' not in current and 'writer_interruption' not in current
          and ('next_stage_digest' not in current or current['next_stage_digest']==digest(q))
          and all(q[k]==ticket[k] for k in ('blocked','scope','reopen'))
          and summary['next']==summary['budget']['slot']==next_slot
          and current['last_event']==logs[-1]['event']=='暂停'
          and logs[-1]['budget']==(budgets[-1]['head'] if budgets else ticket['budget'])
          and logs[-1]['reason']==summary['reason']==summary['budget']['stop'],
          '4259 后实采、暂停、下一待执行位置或队列与收尾错配')
    cause = summary['pause_request']
    request = d/'pause-request.json'
    check((d/'pause').is_file() and not (d/'pause').is_symlink() and not request.is_symlink(),
          '4259 后暂停标记缺失或路径错误')
    if request.is_file():
        check(cause==read(request) and 0<cause['ns']<=logs[-1]['ns']
              and (summary['reason']=='收到暂停' or cause['origin']==summary['reason']),
              '4259 后暂停原因或时序不符')
    else:
        check(summary['reason']=='收到暂停' and cause==dict(origin='外部暂停文件，来源未记录'),
              '4259 后缺少暂停依据')
    if cause['origin']=='指定归档次数':
        waits = [e for e in logs if e['event']=='等待前车复核']
        check(n==len(budgets)==len(waits)==1 and summary['reason']=='收到暂停'
              and not any(e['event']=='前车复核完成' for e in logs)
              and waits[0]['slot']==cars[0]['slot'] and cars[0]['sealed_ns']<cause['ns']<waits[0]['ns']<logs[-1]['ns'],
              '4259 后指定次数暂停与实际归档、前车复核或请求时序不符')
    return dict(basis=SOURCE,limit=ticket['pause_after'],offset=offset,archived=[c['slot'] for c in cars],
                queue_digest=digest(q),outcomes=[{k:c[k] for k in ('slot','token','kind','platform','algorithm')}
                                                for c in cars],
                unstarted=budgets[-1]['slot'] if len(budgets)>n else None,next=next_slot,
                reason=summary['reason'],origin=cause['origin'],budgets=[r['head'] for r in budgets],
                forecast=None,forecast_digest=None)


def validation_budget(ticket, current, capture, summary, rows):
    cars,stop = capture['cars'],capture['validation']
    offset = stop['offset']
    limit = validation_limit(ticket,offset)
    n = len(cars)
    check(stop['basis']==SOURCE and n<=limit and stop['limit']==limit
          and stop['archived']==[c['slot'] for c in cars]==[slot for slot,_,_ in VALIDATION[offset:offset+n]]
          and stop['outcomes']==[{k:c[k] for k in ('slot','token','kind','platform','algorithm')} for c in cars]
          and (n<limit or stop['unstarted'] is None) and stop['next']==pending_after(offset+n)[0]
          and stop['unstarted'] in (None,stop['next']) and stop['forecast'] is stop['forecast_digest'] is None
          and stop['reason']==summary['stop'] and current['source']==ticket['out']
          and [r['hash'] for r in rows if r['data']['point']=='派发前']==stop['budgets']
          and (not cars or rows and rows[-1]['data']['wall_ns']>cars[-1]['sealed_wall']*1e9),
          '4259 后实采、未发车、暂停或预算对应关系不符')
    used = ticket['used_ns']
    done = 360+offset
    expected = [('副本前',ticket['source'],ticket['next'],done,used)]
    if cars or stop['unstarted'] is not None:
        expected.append(('派发前',current['source'],ticket['next'],done,used))
    if cars:
        check(type(cars[0]['elapsed_ns']) is int and cars[0]['elapsed_ns']>0,'4259 后单车计时错误')
        used += cars[0]['elapsed_ns']
    expected.append(('收尾',current['source'],stop['next'],done+n,used))
    _budget(ticket,current,capture,summary,rows,expected)
