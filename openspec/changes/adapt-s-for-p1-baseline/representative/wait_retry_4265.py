"""只读核对 3801 的关联补测 4265。保留原始、补测及七个待跑诊断的各自身份。"""
from review_index import EVIDENCE, check, digest, read, sha, source_directory, unique
import wait_order_3801 as previous


SOURCE = 's-q11-9hra2esd'
CID = previous.CID
DIAGNOSTICS = previous.DIAGNOSTICS
PENDING = [n for first in (3823,3850,3901,3919,3943,3973,4003,4021) for n in range(first,first+3)]
LINKS = previous.LINKS+[dict(original=3801,retry=4265)]
BEFORE_NS = 82051436811387
NEXT = 4266
TOKEN = '3acb9b3e17bf43c9964569bdad520238'
TICKET = '004d0c0a616062e79598886161d5684943ab02e3f3f61aa6af4108f332cff676'
LOG = '5f861302a4ffd02917f8753a0427b260c4376070dd1c0802c69c970713d1f884'
HEAD = '3a3cdfd329e2aa110a75e375a9a0dac69c0aa9f4bdf9265a76f87318e8c17771'
ACTIVE_NS = 246690568267
TERMINAL_NS = 15112517159918
MANIFEST = '52f39c23c48628309da26e2437f42515bc33479ed95884c30c5d395c49774ce5'
RESULT = 'ebb3f34468437e2ee951cd0bd593847f612b1f127f744bbe279096627cb4ca2c'
READY = 'ec858c3dcb435eb9cd866e7a865404f98489a364dfc42ee9cbfc72529791c3f7'
WARNING = '导航错误码或等待到达顺序不符'
FRAMES = 3646
KIND = 'wait_interleave_review'
POINTS = dict(first_observation=34050,low=39900,first_wait=40050,first_receive=40050,stopped=40900,
              freeze_request=40900,freeze_frozen=40950,freeze_resumed=41000,first_stopped_wait=40950,
              control_accepted=41200,last_wait=182150,last_receive=182200,cut=182250)
PINS = dict(
    inputs='dd5c9fa58678ad3b16b7771e79c2ac045c9ad7c892a5a3bc127d1b56750744f7',
    raw='7b6f4cb3a3bd8a08248cf9ca7a4ad58a8a5b95e8bcd5c2aa06f8dcdec8294248',
    supplement_ns=9494593466,
    seal='d6e019248cbd65289928777e500e3faa33a89066a5558900a518dabfc151e766',
    trace='7126fe18ffa2a88402d0228b8a29fccb2b40b7a4fbeedcb33028b14d6d4a7498',
    safety='9bdd914dce312ad9bc85eb10368be80570b251d1b94b8593575ac3ab15aa9d88',
    position='39f01f661c1795de21f37b94a6515bc9f54ed2fe805402be0eed1e5dfda50cfe',
    repair='d7b411a874e3fb4a63d319d6312d57ff5eb2cf7a017bf97cad3457db79a6731d')
STAGE_NOTE = (
    '第 357 次实采为[关联补测 4265](../evidence/formal/position-4265.json)，沿用原始运行 3801 的条件。'
    '首车因导航错误码和等待回调到达顺序不符停派，保留平台与算法两项证据不足。'
    '计入原实采和实际补封，停派等待与离线核查不计入。[复测位置 4266](../evidence/formal/repair-4265.json)'
    '在此关闭点仅列为待执行，未发车。3799 组七次诊断 4258–4264 和 S09 的 24 个原始位置仍待执行。')


def check_queue(ticket, q):
    """只消耗一条补测，不占用剩余原始位置或追加的诊断。"""
    check(ticket['source']==previous.SOURCE and ticket['out']==SOURCE and ticket['transition']==previous.MIGRATION
          and ticket['stage_index']==q['stage_index']==2
          and ticket['pending_originals']==ticket['available_originals']==PENDING
          and q['pending_originals']==q['available_originals']==PENDING
          and ticket['selected_executed']==q['selected_executed']==206
          and ticket['waiting_for_integration']==q['waiting_for_integration']==81
          and ticket['scope']==q['scope'] and ticket['blocked']==q['blocked']
          and ticket['reopen']==q['reopen'] and len(q['reopen'])==len(set(q['reopen']))==8
          and ticket['wait_retry']==ticket['next']==ticket['full_plan_next']==4265
          and ticket['queue']==[4265,*PENDING,*DIAGNOSTICS]
          and q['next']==q['full_plan_next']==NEXT and q['queue']==[NEXT,*PENDING,*DIAGNOSTICS]
          and ticket['new_rechecks']==q['new_rechecks']==[],
          '4265 补测优先级、七次诊断、S09 原始位置或待接入条件变化')


def check_history(rows):
    check(len(rows)==538 and max(rows)==4265 and rows[4265]['source']==SOURCE
          and rows[4265]['kind']=='retest' and rows[4265]['token']==TOKEN!=previous.TOKEN
          and rows[4265]['result_digest']==RESULT!=previous.RESULT
          and not set(rows).intersection([*DIAGNOSTICS,*PENDING]),
          '4265 补测身份、原判或记录数量错配')
    previous.check_history({n:r for n,r in rows.items() if n!=4265})


def check_budget(ticket, current, capture, summary, rows):
    """第 357 次采集未过十次预测点。异常后只计补封，不计停派和离线复核。"""
    check(len(rows)==3 and len(capture['cars'])==1,'4265 副本前、派发前或收尾预算遗漏、重复')
    car, = capture['cars']
    first, dispatch, close = rows
    p = current['recovery']
    used = BEFORE_NS + ACTIVE_NS + PINS['supplement_ns']
    check(digest(ticket)==TICKET and ticket['used_ns']==BEFORE_NS
          and not any(k.startswith('forecast_') for k in p)
          and car['slot']==4265 and car['kind']=='retest' and car['token']==TOKEN
          and car['initial_receipt_ns']==TERMINAL_NS
          and car['initial_receipt_ns']-car['start_ns']==p['active_ns']==ACTIVE_NS
          and car['supplement_ns']==p['supplement_ns']==PINS['supplement_ns']>0
          and car['elapsed_ns']==ACTIVE_NS+p['supplement_ns'] and p['seal']==PINS['seal']
          and first['hash']==ticket['budget'] and dispatch['hash']==HEAD
          and close['hash']==current['representative']['budget']
          and close['data']['wall_ns']>car['sealed_wall']*1e9
          and all(r['hash']==digest(r['data']) for r in rows)
          and all(b['data']['previous']==a['hash'] for a,b in zip(rows,rows[1:]))
          and [(q['point'],q['source'],q['slot'],q['completed'],q['used_ns']) for q in
               (v['data'] for v in rows)]==[('副本前',previous.SOURCE,4265,356,BEFORE_NS),
                                            ('派发前',SOURCE,4265,356,BEFORE_NS),
                                            ('收尾',SOURCE,NEXT,357,used)]
          and summary=={k:v for k,v in close['data'].items() if k not in ('version','limit','previous','wall_ns')}
          and current['representative']['used_ns']==capture['used_ns']==used,
          '4265 原计时、补封、预算次序或收尾不符')


def check_incident(car, proof, seal, begin, pause, stopped, boot):
    elapsed = seal['end_ns']-begin['ns']
    check(begin==seal['begin'] and begin['boot']==boot and begin['token']==TOKEN
          and pause['origin']=='本机服务异常'
          and car['start_ns']<car['read_ns']<car['sealed_ns']==TERMINAL_NS<pause['ns']
          <stopped['ns']<begin['ns']<seal['end_ns']
          and car['sealed_ns']-car['start_ns']==car['elapsed_ns']==proof['active_ns']==ACTIVE_NS
          and elapsed==proof['supplement_ns']>0 and abs((seal['wall']-begin['wall'])*1e9-elapsed)<1e7
          and seal['head']==HEAD and seal['inputs']==proof['inputs'] and begin['raw']==proof['raw']
          and digest(seal)==proof['seal'], '4265 原计时、停派顺序、补封时长或来源不符')
    return elapsed


def check_dispatch(ticket, logs, cars, reviewed):
    check(digest(ticket)==TICKET and ticket['used_ns']==BEFORE_NS and digest(logs)==LOG
          and not reviewed and [(x['slot'],x['token'],x['kind']) for x in cars]==[(4265,TOKEN,'retest')]
          and [(e['slot'],e['token'],e['rep'],e['cid']) for e in logs if e['event']=='开始']==[(4265,TOKEN,1,CID)]
          and [e['event'] for e in logs[-6:]]==['派发预算','发车写盘检查','开始','回读','归档对账','异常']
          and [(e['slot'],e['completed'],e['head']) for e in logs if e['event']=='派发预算']==[(4265,356,HEAD)]
          and logs[-2]['ns']==TERMINAL_NS and not any(e['event']=='容量预测' for e in logs)
          and WARNING in logs[-1]['error'] and WARNING in logs[-2]['result']['warning']
          and cars[0]['algorithm']==cars[0]['platform']=='证据不足',
          '4265 原始票据、首车补测、派发预算或异常日志不符')


def check_trace(trace):
    w = trace['details']['waiting']
    expected = dict(calls=1443,logged=1444,errors=1821,cycles=1821,offset=5475986,
                    tail_bytes=8868,end_ms=182250,stamp=15056322277521,lines=5233,
                    last_native_line=57525,last_glog_line=36517,clock_samples=4485)
    order = dict(error_first=1443,wait_first=0,same_frame=1440,min_ns=25873,max_ns=46610692,
                 late_wait_cycles=[409,410,411,412,413,414],
                 first_conflict=dict(frame_ms=41500,error_sequence=26238,wait_sequence=26239,lead_ns=44639),
                 monitor_since_ms={'/nav_error_code':0.,'/obstime_count':0.})
    after = dict(cycles=1,waiting=1,first_glog_line=36515,last_glog_line=36517,
                 first_wall_ns=1798269573662369000,last_wall_ns=1798269573662384000)
    check(all(type(w.get(k)) is int and w[k]==v for k,v in expected.items())
          and w['offset']==w['transfer']['offset']==w['transfer']['transferred']
          and digest(w['order'])==digest(order) and digest(w['after_end'])==digest(after)
          and 'after_frame' not in w and 'unread_before_end' not in w
          and digest(w['missing_callbacks'])==digest(dict(errors=0,waiting=0))
          and w['logged']==w['calls']+after['waiting'] and w['errors']==w['cycles']
          and [(x['calls'],x['logged'],x['last']['line']) for x in w['groups']]==[(1444,145,36517)]
          and [(w[k]['stamp_ms'],w[k]['frame_ms']) for k in ('first','last')]==[(40050,40050),(182150,182200)]
          and w['sequence_sha256']=='b94aa2f40b2463d83b7419c07ecd37d928a35a6dd82c81dbadf6e38ec752486e'
          and w['errors_sha256']=='b59cb690a5661ab151ca8c6ad4d7be513fe6356577727281312965674eb3ac4b'
          and w['last_error']==[4,118063,15056275486303]
          and (w['last']['sequence'],w['last']['monotonic_ns'])==(118064,15056275518948)
          and trace['triggered'] is None and trace['business_metrics']=={} and not trace['drift']
          and trace['frames']['last']==w['end_ms'] and trace['count']==trace['sweep']['frames']==FRAMES,
          '4265 原判、同周期回调、跨周期次序或末帧后分支错配')
    lo,hi = w['wall_bounds_ns']
    send,done = w['dispatch_wall_bounds_ns']
    check([lo,hi]==[1798269573653107443,1798269573653136939]
          and [send,done]==[1798269573653108206,1798269573653109500]
          and lo<=send<=done<=hi and hi+1000<after['first_wall_ns']
          and w['tail_sha256']=='c95dfbf32afdca6ac93919d9a5e77434aa349c361af53d41cf1f973bae56dec2',
          '4265 双时钟边界或末帧后日志范围不符')
    pause = trace['details']['clock_pause']
    claim = pause['receipt']
    frozen,request = claim['frozen'],claim['request']
    begin,end = claim['begin_ns'],claim['end_ns']
    controls,at = pause['controls'],pause['at_hold']
    check(claim['token']==TOKEN and claim['cid']==CID and claim['status']=='resumed'
          and claim['resume']==dict(token=TOKEN,phase='running')
          and request['due']==frozen['due']==request['ms']==40900 and frozen['ms']==40950
          and 0<request['stamp']<=claim['request_ns']<=begin
          and request['speed']==frozen['speed']==0
          and end-begin==pause['elapsed_ns']==2_002_160_816 and pause['simulation_advance_ms']==0
          and [x['ms'] for x in controls]==list(range(40950,41951,50))
          and all(x['speed']==0 and x['brake']==1 for x in controls)
          and all(x['accepted'] is False and x['reason']=='control_not_allowed' and x['sequence']==0
                  for x in controls[1:5])
          and all(x['age']['wall_only_expired'] is (i<2) and x['age']['confirming_renewal'] is (i>=2)
                  for i,x in enumerate(controls[1:5]))
          and all(x['accepted'] is True and x['reason']=='accepted' for x in [controls[0],*controls[5:]])
          and controls[0]['sequence']==811 and controls[5]['sequence']==855
          and request['stamp']<=frozen['stamp']==controls[0]['stamp']<=begin<end<=controls[1]['stamp']
          and pause['received_during_hold']==[] and len(at)==22 and all(x['stamp_ms']==40950 for x in at)
          and [x['point'][1] for x in at]==[1.]*10+[2.]*10+[3.]*2
          and at[0]['monotonic_ns']<begin<end<=at[1]['monotonic_ns']
          and at[-1]['sequence']==order['first_conflict']['wait_sequence']
          and at[-1]['frame_ms']==order['first_conflict']['frame_ms'] and at[-1]['branch_index']==30
          and all(a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns'] for a,b in zip(at,at[1:])),
          '4265 冻结、拒控续期、同戳实收或首次跨周期等待错配')


def notice(run):
    pos = read(EVIDENCE/'position-4265.json')
    trace = read(EVIDENCE/'wait-count-4265.json')
    repair = read(EVIDENCE/'repair-4265.json')
    check(run['slot']==4265 and run['source']==SOURCE and run['first']==3799
          and run['token']==pos['original']==repair['original']==TOKEN
          and run['kind']=='retest' and run['result']==pos['result_sha256']==RESULT
          and run['platform']==run['algorithm']==pos['platform']==pos['algorithm']=='证据不足' and 'frames' not in run
          and digest(pos)==PINS['position']==repair['original_digest'] and pos['kind']==KIND
          and digest(repair)==PINS['repair'] and repair['retry_slot']==NEXT
          and digest(trace)==pos['trace']==repair['trace']==PINS['trace'],
          '4265 旁证被计为有效补测或与后续待执行位置错配')
    check_trace(trace)
    return ('[补测 4265](../evidence/formal/position-4265.json)沿用 3801 条件。'
            '[等待旁证](../evidence/formal/wait-count-4265.json)与[独立时序复算](wait-order-4265.json)'
            '核对了 1,821 条错误码和 1,443 次等待回调。按原控制周期配对，第 409–414 周期的'
            '等待回调（第 31–36 次）均晚于下一周期的错误码回调到达。'
            '首次冲突在 41,500 毫秒，序号 26238 的错误码比序号 26239 的等待回调早 44,639 纳秒。'
            '回调顺序不能证明发送顺序或差异成因。'
            '40,950 毫秒时冻结约 2.002 秒，22 条同源戳等待均在冻结区间外收到。'
            '41,000 和 41,050 毫秒仅墙钟过期，41,100 和 41,150 毫秒确认续期，四帧均拒控、静止、全制动。'
            '41,200 毫秒恢复接受序号 855 的控制。末帧 182,250 毫秒后另有一个周期的三行日志，单列。'
            '平台与算法均保留证据不足。[复测位置 4266](../evidence/formal/repair-4265.json)在本次关闭点待执行。')


def check_replay(pos, trace, replay):
    mapping = replay['mapping']
    check(replay['proof']==digest(pos) and replay['token']==TOKEN
          and pos['review_frames']==trace['frames'] and mapping['last']==POINTS['cut']==(FRAMES-1)*50
          and digest(pos['wait_frames'])==digest(POINTS)
          and mapping.get('wait.control_accepted')==POINTS['control_accepted']
          and replay['samples'].get(str(POINTS['control_accepted']),{}).get('speed')==0
          and all(mapping.get(prefix+k)==v for prefix,marks in
                  [('review.',trace['frames']),('wait.',pos['wait_frames'])] for k,v in marks.items())
          and all(type(t) is int and 0<=t<=POINTS['cut'] and t%50==0 for t in mapping.values())
          and set(map(str,mapping.values()))==replay['samples'].keys(),
          '4265 回放身份、末帧或同帧事件标签缺失')


def inspect(d, ticket, logs, receipt, summary, cars, rows, reviewed):
    check_dispatch(ticket,logs,cars,reviewed)
    all_rows = unique(receipt['records'],'slot')
    check_history(all_rows)
    check(rows=={4265:all_rows[4265]},
          '4265 分段本次记录与完整关闭记录错配')
    p = receipt['recovery']
    check(all(v is not None and p[k]==v for k,v in PINS.items()) and not any(k.startswith('forecast_') for k in p)
          and d.name==receipt['source']==p['source']==SOURCE and receipt['previous']==previous.SOURCE
          and p==summary['recovery'] and len(receipt['bindings'])==102 and receipt['repair_links'][-len(LINKS):]==LINKS
          and receipt['last_event']=='异常' and summary['pause_request']==read(d/'pause-request.json'),
          '4265 关闭记录、原始判定、来源或补测链不符')
    car = cars[-1]
    seal = read(d/'verified/seal-4265.json')
    elapsed = check_incident(car,p,seal,read(d/'verified/seal-start-4265.json'),summary['pause_request'],
                             logs[-1],ticket['boot']['id'])
    pos = read(EVIDENCE/'position-4265.json')
    repair = read(EVIDENCE/'repair-4265.json')
    trace = read(EVIDENCE/'wait-count-4265.json')
    safety = read(EVIDENCE/'safety-4265.json')
    entry = safety['entry']
    check(pos==read(d/'verified/position-4265.json') and pos['kind']==KIND
          and pos['slot']==p['slot']==entry['slot']==4265
          and car['token']==pos['original']==p['original']==repair['original']==safety['token']==TOKEN
          and pos['source']==entry['origin']==SOURCE and entry['campaign']['cid']==CID
          and entry['campaign']['slot']==4265 and entry['campaign']['kind']=='retest' and entry['campaign']['rep']==1
          and rows[4265]['manifest_sha256']==entry['manifest']==MANIFEST
          and rows[4265]['result_digest']==entry['result']==pos['result_sha256']==RESULT
          and rows[4265]['archive_digest']==entry['archive']==pos['archive_sha256']==seal['archive']
          and pos['algorithm']==pos['platform']=='证据不足'
          and not safety['algorithm_changed'] and not pos['control_rejections']
          and pos['seal']==p['seal'] and pos['raw']==p['raw']
          and digest(pos)==p['position']==repair['original_digest']
          and digest(trace)==p['trace']==pos['trace']==repair['trace']
          and digest(safety)==p['safety']==pos['safety']==repair['safety']
          and digest(repair)==p['repair'] and repair['retry_slot']==p['retry']==summary['next']==NEXT,
          '4265 补测原判、封存、安全或待执行位置错配')
    check_trace(trace)
    replay = read(d/'verified/replay-4265.json')
    check(replay['entry']==entry and rows[4265]['replay']==digest(replay),'4265 补测回放与安全复算条目不同')
    check_replay(pos,trace,replay)
    check(car['frames']==pos['frame_count']==safety['frames']==FRAMES and safety['intervals']==FRAMES-1
          and safety['minimum']==trace['sweep']['minimum'] and not safety['violations']
          and not safety['unresolved'] and not safety['rejected_in_motion_ms'],
          '4265 实际运动安全有违规、未决或凭证缺失')
    q = read(d/'next-stage.json')
    check(receipt['next_stage_digest']==digest(q) and summary['budget']['completed']==357
          and receipt['representative']['used_ns']==summary['budget']['used_ns']==BEFORE_NS+ACTIVE_NS+elapsed,
          '4265 补测队列、预算或累计收尾用时错误')
    check_queue(ticket,q)
    car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=seal['end_ns'],sealed_wall=seal['wall'],
               supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)


# 仅核对本次短程复核。未固定迁移底稿和实装适配器前不接受新来源。
MIGRATION = '0fb7ea61017923bf6dfa8bf33a457a710d91c1ae4523cf87642e57e341a40e1f'
RUNTIME = [previous.RUNTIME[1],'5368bc4764f8834c209e32093dacfe17092c9b3a1c2fcd149de9c9df9ab16106']
CLOSED_NS = BEFORE_NS + ACTIVE_NS + PINS['supplement_ns']
PRIOR_RECORDS = 538
VALIDATION = [(4266,'retest',2),(4258,'diagnostic',1),(4259,'diagnostic',2)]


def pending_after(count):
    # 队列包含未绑定的 S09。实际下一车优先取已绑定的补测或诊断。
    if count==0:
        return NEXT,[NEXT,*PENDING,*DIAGNOSTICS]
    return DIAGNOSTICS[count-1],[*PENDING,*DIAGNOSTICS[count-1:]]


def validation_limit(ticket, offset=0):
    """只核对 4265 后的三张独立单车票，首车补测与后两次诊断逐车关闭。"""
    limit = ticket.get('pause_after')
    check(type(offset) is int and 0<=offset<len(VALIDATION) and MIGRATION is not None and RUNTIME[1] is not None,
          '4265 后迁移尚未核实或超出指定复核范围')
    first, queue = pending_after(offset)
    check(type(limit) is int and limit==1 and ticket.get('preview_only') is False,
          '4265 后每张正式票只能归档一次')
    fields = {'motion_retry','lease_retry','ld_retry','wait_retry'}.intersection(ticket)
    if offset:
        check(ticket['source']!=SOURCE and ticket['transition'] is None and not fields and ticket['used_ns']>CLOSED_NS,
              '4265 后逐车复核的续票必须保持版本、不得重复迁移、增加车次或重复登记补测')
    else:
        check(ticket['source']==SOURCE and ticket['transition']==MIGRATION
              and fields=={'wait_retry'} and ticket['wait_retry']==NEXT and ticket['used_ns']==CLOSED_NS,
              '4265 迁移、优先复测或累计用时不符')
    check(ticket['stage_index']==2 and ticket['next']==ticket['full_plan_next']==first
          and ticket['queue']==queue and ticket['pending_originals']==ticket['available_originals']==PENDING
          and ticket['selected_executed']==206 and ticket['waiting_for_integration']==81
          and ticket['new_rechecks']==[] and len(ticket['reopen'])==len(set(ticket['reopen']))==8,
          '4265 后仅核对指定的至多三次复核，待跑位置或暂停上限不符')
    return limit


def check_environment(d, ticket, old, proof):
    validation_limit(ticket)
    origin = source_directory(SOURCE)
    prior = read(origin/'prepare')
    queue = read(origin/'next-stage.json')
    check(digest(queue)==old['next_stage_digest'] and all(ticket.get(k)==v for k,v in queue.items()),
          '4265 已封存的下一阶段与新票据不符')
    held = [t for m in proof['scenes'].values() for t in m['records']]
    check(digest(proof)==MIGRATION and proof==read(EVIDENCE/f'migration-R1-{SOURCE}.json')
          and old['source']==proof['source']==SOURCE and ticket['out']==d.name
          and old['representative']['ticket']==digest(prior)==TICKET and old['representative']['used_ns']==CLOSED_NS
          and proof['checkpoint']==digest(old) and proof['previous']==old['implementation']!=ticket['implementation']
          and proof['count']==len(old['records'])==len(held)==len(set(held))==538
          and set(held)=={r['token'] for r in old['records']} and len(proof['scenes'])==102
          and proof['scenes'].keys()==old['bindings'].keys()
          and set(proof['changed'])=={'tad_ros_runtime.py'} and proof['old_environment']==prior['environments']
          !=proof['new_environment']==ticket['environments'] and all(m['before']!=m['after']
          and len(m['before'])==len(m['after'])==1 and m['records']
          and old['bindings'][cid]['seal']==m['seal'] for cid,m in proof['scenes'].items()),
          '4265 后短程复核的迁移、车型环境、102 组绑定或 538 份旧录制错配')
    paths = [folder/'S/adapter/tad_ros_runtime.py' for folder in (origin,d)]
    check(all(p.resolve(strict=True)==p and p.is_file() for p in paths)
          and [sha(p.read_bytes()) for p in paths]==proof['changed']['tad_ros_runtime.py']==RUNTIME,
          '4265 后实装适配器与迁移凭证不符')


def check_successor(old, current, ticket, cars):
    offset = len(old['records'])-PRIOR_RECORDS
    limit = validation_limit(ticket,offset)
    prior, records = (unique(c['records'],'slot') for c in (old,current))
    seen = {slot for slot,_,_ in VALIDATION[:offset]}
    check_history({n:r for n,r in prior.items() if n not in seen})
    link = dict(original=4265,retry=NEXT)
    links = old['repair_links'] if offset else old['repair_links']+[link]
    if offset:
        origin = source_directory(old['source'])
        prior_ticket = read(origin/'prepare')
        q = read(origin/'next-stage.json')
        keys = ('selection','approval','implementation','revision','support','environments','writer_review','time_extension')
        check(prior_ticket['pause_after']==1 and digest(prior_ticket)==old['representative']['ticket']
              and all(ticket[k]==prior_ticket[k] for k in keys) and all(ticket.get(k)==v for k,v in q.items())
              and old['implementation']==current['implementation']==ticket['implementation']
              and old['bindings']==current['bindings']
              and not (source_directory(current['source'])/'S/runs/tad-sim/representative-migration.json').exists(),
              '4265 后逐车复核的版本、续票、场景绑定或迁移凭证错配')
    n = len(cars)
    jobs = VALIDATION[offset:offset+n]
    check(old['source']==current['previous']==ticket['source'] and current['source']==ticket['out']
          and ticket['used_ns']==old['representative']['used_ns']
          and current['representative']['ticket']==digest(ticket)
          and links[-len(LINKS)-1:]==LINKS+[link] and current['repair_links']==links
          and current['bindings'].keys()==old['bindings'].keys() and n<=limit
          and [(c['slot'],c['kind']) for c in cars]==[(slot,kind) for slot,kind,_ in jobs]
          and all(records.get(k)==v for k,v in prior.items())
          and records.keys()-prior.keys()=={c['slot'] for c in cars}
          and len(unique(current['records'],'token'))==538+offset+n,
          '4265 后旧档变化、复测关联、车次顺序或数量不符')
    for car,(slot,kind,rep) in zip(cars,jobs):
        rec = records[slot]
        replay = read(source_directory(current['source'])/f'verified/replay-{slot}.json')
        entry = replay['entry']
        job = entry['campaign']
        check(car['token']==rec['token']==replay['token'] and rec['replay']==digest(replay)
              and rec['source']==entry['origin']==current['source'] and rec['manifest_sha256']==entry['manifest']
              and rec['result_digest']==entry['result'] and rec['archive_digest']==entry['archive']
              and entry['slot']==job['slot']==slot and job['batch']==old['batch']==current['batch']
              and job['side']==0 and job['cid']==CID and job['kind']==rec['kind']==kind and job['rep']==rep
              and replay['platform']==car['platform'] and replay['algorithm']==car['algorithm'],
              f'{slot} 复核条件、重复序号、原判或回放身份错误')


def validation_log(ticket, logs, offset=0):
    """先核实实际前缀，故障只能停在真正触发位置，不向后补齐计划车次。"""
    limit = validation_limit(ticket,offset)
    jobs = VALIDATION[offset:]
    check(logs and not any(e['event']=='异常' for e in logs[:-1]),'4265 后缺少实采日志或发生异常后仍继续派车')
    starts = [e for e in logs if e['event']=='开始']
    budgets = [e for e in logs if e['event']=='派发预算']
    for e in logs:
        if e['event']=='复核后复测':
            raise ValueError(f"位置 {e['slot']} 已另登记复测 {e['retry']}，须按实际停派链核实")
    n = len(starts)
    check(n<=len(budgets)<=min(n+1,limit)
          and [(r['slot'],r['completed']) for r in budgets]==[(job[0],357+offset+i)
              for i,job in enumerate(jobs[:len(budgets)])]
          and [(r['slot'],r['rep']) for r in starts]==[(slot,rep) for slot,_,rep in jobs[:n]]
          and all(r['cid']==CID and r['recover'] is False for r in starts),
          f"4265 后超出三次上限或实际派车错位，派发预算 {[r['slot'] for r in budgets]}，开始 {[r['slot'] for r in starts]}")
    if logs[-1]['event']=='异常':
        slot = budgets[-1]['slot'] if budgets else '首车前'
        raise ValueError(f'4265 后短程复核在 {slot} 异常停派，须按实际记录单独核实')
    return offset,starts,budgets


def validation_stop(d, ticket, logs, current, summary, cars, dispatched):
    offset,starts,budgets = dispatched
    n = len(cars)
    q = read(d/'next-stage.json')
    next_slot,queue = pending_after(offset+n)
    unchanged = ('stage_index','pending_originals','available_originals','selected_executed',
                 'waiting_for_integration','scope','blocked','new_rechecks','reopen')
    # 普通暂停的正式关闭点没有异常补封专用的 next_stage_digest。
    check([(c['slot'],c['token']) for c in cars]==[(x['slot'],x['token']) for x in starts]
          and current['source']==d.name==ticket['out']==summary['source'] and summary['sealed']==n
          and 'recovery' not in current and 'writer_interruption' not in current
          and ('next_stage_digest' not in current or current['next_stage_digest']==digest(q))
          and all(q[k]==ticket[k] for k in unchanged) and q['queue']==queue
          and q['next']==q['full_plan_next']==summary['next']==summary['budget']['slot']==next_slot
          and current['last_event']==logs[-1]['event']=='暂停'
          and logs[-1]['reason']==summary['reason']==summary['budget']['stop'],
          '4265 后实采与暂停、下一待执行位置或完整队列不符')
    cause = summary['pause_request']
    check((d/'pause').is_file() and not (d/'pause').is_symlink()
          and not (d/'pause-request.json').is_symlink(),'4265 后暂停标记缺失或路径错误')
    if (d/'pause-request.json').is_file():
        check(cause==read(d/'pause-request.json') and 0<cause['ns']<=logs[-1]['ns']
              and (summary['reason']=='收到暂停' or cause['origin']==summary['reason']),
              '4265 后暂停原因或时序不符')
    else:
        check(summary['reason']=='收到暂停' and cause==dict(origin='外部暂停文件，来源未记录'),'4265 后缺少暂停依据')
    forecasts = [e for e in logs if e['event']=='容量预测']
    if cause['origin']=='指定归档次数':
        waits = [e for e in logs if e['event']=='等待前车复核']
        done = [e['slot'] for e in logs if e['event']=='前车复核完成']
        # 服务在末车等待前已写入暂停请求，ready 仍由 serial_reviews 独立核实。
        check(not done and n==ticket['pause_after']==len(budgets) and summary['reason']=='收到暂停'
              and len(waits)==n and waits[-1]['slot']==cars[-1]['slot']
              and cars[-1]['sealed_ns']<cause['ns']<waits[-1]['ns']<logs[-1]['ns']
              and all(e['ns']<cause['ns'] for e in forecasts),'4265 后指定次数暂停与实采不符')
    check(len(forecasts)==int(offset+n==3) and (not forecasts or
          (forecasts[0]['completed']==360 and cars[-1]['sealed_ns']<forecasts[0]['ns']<logs[-1]['ns']))
          and logs[-1]['budget']==((forecasts or budgets)[-1]['head'] if budgets else ticket['budget']),
          '4265 后第 360 次容量预测、停派预算或归档顺序错配')
    return dict(limit=ticket['pause_after'], offset=offset, archived=[c['slot'] for c in cars], queue_digest=digest(q),
                outcomes=[{k:c[k] for k in ('slot','token','kind','platform','algorithm')} for c in cars],
                unstarted=budgets[-1]['slot'] if len(budgets)>n else None, next=next_slot,
                reason=summary['reason'], origin=cause['origin'], budgets=[r['head'] for r in budgets],
                forecast=forecasts[0]['head'] if forecasts else None,
                forecast_digest=digest(forecasts[0]['forecast']) if forecasts else None)


def validation_budget(ticket, current, capture, summary, rows):
    cars,stop = capture['cars'],capture['validation']
    offset = stop['offset']
    limit = validation_limit(ticket,offset)
    n = len(cars)
    check(n<=limit and stop['limit']==limit and stop['archived']==[c['slot'] for c in cars]
          ==[slot for slot,_,_ in VALIDATION[offset:offset+n]] and (n<limit or stop['unstarted'] is None)
          and stop['next']==pending_after(offset+n)[0] and stop['unstarted'] in (None,stop['next'])
          and (offset+n==3)==bool(stop['forecast'])==bool(stop['forecast_digest'])
          and stop['reason']==summary['stop'] and current['source']==ticket['out'],
          '4265 后归档与下一待跑位置、预算或上限错配')
    used = ticket['used_ns']
    done = 357+offset
    expected = [('副本前',ticket['source'],ticket['next'],done,used)]
    for i,car in enumerate(cars):
        expected.append(('派发前',current['source'],car['slot'],done+i,used))
        used += car['elapsed_ns']
    if stop['unstarted'] is not None:
        expected.append(('派发前',current['source'],stop['unstarted'],done+n,used))
    if offset+n==3:
        expected.append(('每十次',current['source'],4259,360,used))
    expected.append(('收尾',current['source'],stop['next'],done+n,used))
    check(len(rows)==len(expected) and rows[0]['hash']==ticket['budget']
          and rows[-1]['hash']==current['representative']['budget']
          and (not cars or rows[-1]['data']['wall_ns']>cars[-1]['sealed_wall']*1e9)
          and all(r['hash']==digest(r['data']) and r['data']['limit']==200*2**30
                  and r['data']['time_approval']==digest(ticket['time_extension'])
                  and r['data']['time_limit_ns']==28*3_600_000_000_000 for r in rows)
          and all(b['data']['previous']==a['hash'] for a,b in zip(rows,rows[1:]))
          and [r['hash'] for r in rows if r['data']['point']=='派发前']==stop['budgets']
          and [(r['hash'],digest(r['data']['forecast'])) for r in rows if r['data']['point']=='每十次']
          ==([(stop['forecast'],stop['forecast_digest'])] if offset+n==3 else [])
          and [(v['point'],v['source'],v['slot'],v['completed'],v['used_ns']) for v in
               (r['data'] for r in rows)]==expected
          and summary=={k:v for k,v in rows[-1]['data'].items() if k not in ('version','limit','previous','wall_ns')}
          and current['representative']['used_ns']==capture['used_ns']==used,
          '4265 后派发预算、累计计时、第 360 次容量预测或收尾错误')
