"""仅复核 3799 组原始 3801、一次写盘原地复核和独立补测 4265。"""
from collections import Counter

from review_index import EVIDENCE, check, digest, read, sha, source_directory, unique
import wait_boundary_4252 as previous


SOURCE = 's-q11-q4tdl6zz'
TOKEN = '1ae8b041ad4049129d8491907a9adada'
TICKET = '3aa286af2ecc31cbd2536df557f912f40cf1ea26efacf26e50334bc05e1eef4c'
LOG = '1a00dfec8561c950845fc949416e10d50a1b8b00d31cc24e220009315f4813a0'
HEAD = '1a9d875b90149d6887db38240e81a5d0d7d01e8f4cf7f8874a87d80ba85ab2ad'
FORECAST = '794cdf6656e875b2d9ee901c40078d7f20c867afbecf63d82f8656f656a96924'
ORDER = [4257,4253,4254,3703,3704,3705,3715,3716,3717,3799,3800,3801]
CID = 'b8364b1720ec4b54d745724cc128b6f1939fb068bf24a5260e66ad78eba2a881'
CIDS = [previous.first_wait.CID]*3 + ['9d818b83783559d14226f58a5729265769446b005e620bf20c0aa8a436274d3e']*3 + [
        '5c693e264b715ed8afb4d1e0acb383e67cf31c37f9c84c56fae33cf124916826']*3 + [CID]*3
TOKENS = ['51823930df4f46269daf58c7a2443cd0', 'd85f6c8a600f4ff280596231b5790dd9',
          '44f6271332ab4e6280be010f93012d4f', '9a5e8a5ebdf7479eb1d0b7d606f7c0a2',
          '8829802319e2452fb4352d6ed23142d9', '43cd5f8f625e4a07a273e1e9a61b535b',
          '51f870f46a5a4f1abeaf2f8052ce6c10', '7a6e157ddcb94c76abd5c42d4ad232ba',
          'd053a53681e74a9b9ddf449fba693b1d', 'a15d88ae3b27403dae36eaeb4338a4a0',
          'b411734092ef4ca4830171346a55ef59', '1ae8b041ad4049129d8491907a9adada']
RESULTS = ['8081c6103604f31338518fedd15a0cee2161f30ea8b0404ab2d04377dfae27fd',
           '287bb091ea1b8306e2a8f04052734ce34fcfab1d7ee4999da5bb7d9df07d5e0d',
           'a7d1c27c7652a8b40bd9aca26f8036b11fb90d1690ff337e5c8e8195f02e107d',
           'eb7526c4f724515b2d31ad36245bd94e04edfe2fbb2f3f4e4f542f60b4abde68',
           'c855748df738dc52df5d61d1bf5011daebfadf33d6d198b690d09347a0b24f8b',
           'b96a9c4025d1f11eef84a8df00bed9dfba45ec5564ab71b9660d3f9dee4d47e4',
           'bff671fb461e3285e928574009b49665ac956c7749aed72a94b01277f0272bd4',
           'eeaa0a81b5f6f7d745d744cae010a44736f3a5c905c5c98d31c03d9cb8b4d648',
           '6807f6c169b8faea1c3d8a308ea8b38652ac3942f3a59aec0b8fe1822b314ae1',
           'c2d0a33f574767d8774189fe63875fe987d5b1885e7593495d7eb5b2b8434ddc',
           '028ae7a15efcd3f9d6e15fbbef1cf42a0776d780e9cb30fad5b9d83a872aee5f']
ELAPSED = [252606586856, 249892279789, 248167298432, 156955043908, 161957432447, 156943448387,
           250989006710, 251060910336, 248404264975, 252032178878, 254503009027, 244945166147]
FRAMES = [3647, 3646, 3647, 2463, 2460, 2460, 3646, 3648, 3646, 3647, 3647, 3647]

KINDS = ['retest']+['diagnostic']*2+['original']*9
START_NS = 79313616935005
BEFORE_NS = 81797128394750
TERMINAL_NS = 12805228931261
LINKS = previous.LINKS+[dict(original=4252,retry=4257)]
DIAGNOSTICS = list(range(4258,4265))
RESULT = 'a1d2b1742e95e648c660290a410d339fdf34ce82a8aae704e2a5bea63d84641f'
WRITER = dict(slot=3801,initial_ms=391.567,rounds_ms=[2.928,2.764],stop=None,
              nonce='b388ad279d5441c3b54f809272eaa91e',formal_ms=7.868)
HOLD = 'b63d7e6c342c8ef040d8a7a38ebbbf3eb45e5a079e3d89e5b9c3af4411db984a'
HELD_RECORDS = '562c03767bd2737408697534241309336b3d9ec7e4ca23fb6ccea90747f7892c'
MANIFEST = 'e33c0614b4a72c4ccd25378713e888650a94aacd60abf2997a95a5432ed1b259'
READY = '9a15958991974d714cd260b553fd0ae1dd548dbcbe9b662ba8eed23ade1d2a6a'
RUNTIME = [previous.RUNTIME[1],'a9cc9a63f8cdb69df0c0a376bf18c557bab496f7743df3797b306942ba5709f1']
MIGRATION = '7703b39208e985c6ec8360290b580b94dc412155fcdee2044f45b88930d8217c'
PINS = dict(
    inputs='92db1ef05bc911c358a7db5f50d55cb98f7237ca22eb10e3f1c938a09893044f',
    raw='9e7cb55b57dc15958d14eb889076dbb5683b9db532037d7071c45e0d7fb0622f',
    supplement_ns=9363250490,
    seal='8efa0bc260d48ae23d5606033794cb25b6af38cb81c10bd85d2f5332b0b2b2df',
    trace='019b6c7f0c9e526a4ad98c2d77957f1fb930a0f58805363e38d5ed3ecc52e2b2',
    safety='86b5833648a793fc1353c1f2c489ad77eab6b032c11de7de1de555e8a5a47f0b',
    position='8851ea40c00e0f1ef39ff4982cf20fd11245485e2869258ba07e811361e77cb7',
    repair='2920771eb2ad659b4eda7a6c43d1aae5cccdfecc00bf7e74b519e2ae8685824a')
POINTS = dict(first_observation=34100,low=39850,first_wait=40000,first_receive=40000,stopped=40850,
              freeze_request=40850,freeze_frozen=40900,freeze_resumed=40950,first_stopped_wait=40900,
              control_accepted=41150,last_wait=182200,last_receive=182250,cut=182300)


def check_dispatch(ticket, logs, cars, reviewed):
    """4257 先行，随后两次诊断与九次原始运行。第 350 次已在停派前例行预测。"""
    starts = [e for e in logs if e['event']=='开始']
    budgets = [e for e in logs if e['event']=='派发预算']
    forecasts = [e for e in logs if e['event']=='容量预测']
    check(digest(ticket)==TICKET and ticket['out']==SOURCE and ticket['source']==previous.SOURCE
          and ticket['transition']==previous.MIGRATION and ticket['used_ns']==START_NS and digest(logs)==LOG
          and [(x['slot'],x['token']) for x in starts]==list(zip(ORDER,TOKENS))
          and [x['rep'] for x in starts]==[6,6,7]+[1,2,3]*3 and [x['cid'] for x in starts]==CIDS
          and [(x['slot'],x['completed']) for x in budgets]==list(zip(ORDER,range(344,356)))
          and budgets[-1]['head']==HEAD and [(x['completed'],x['head']) for x in forecasts]==[(350,FORECAST)]
          and starts[5]['ns']<forecasts[0]['ns']<budgets[6]['ns']
          and [x['event'] for x in logs[-8:]]==['派发预算','写盘超限待复核','写盘原地复核','发车写盘检查',
                                                  '开始','回读','归档对账','异常']
          and logs[-2]['ns']==TERMINAL_NS and '等待回调早于错误码' in logs[-1]['error']
          and '等待回调早于错误码' in logs[-2]['result']['warning']
          and logs[-2]['progress']['extra']==logs[-11]['progress']['extra']+len(DIAGNOSTICS)==238,
          '3801 原派发、迁移来源、例行容量预测、追加诊断或异常日志不符')
    hold, review, final = logs[-7:-4]
    check(reviewed==[WRITER] and hold['nonce']==review['nonce']==final['recheck']==WRITER['nonce']
          and hold['budget']==HEAD and hold['ticket']==TICKET and hold['job']['slot']==3801
          and review['response']==dict(hold=HOLD,count=536,records=HELD_RECORDS) and review['hold']==HOLD
          and hold['used_ns']==review['reserve']['used_ns']==BEFORE_NS==START_NS+sum(ELAPSED[:-1])
          and review['reserve']['completed']==355 and review['stop'] is None and final['ok']
          and hold['ns']<review['ns']<final['ns']<starts[-1]['ns'] and final['max_ms']==WRITER['formal_ms'],
          '3801 单次写盘超限、原地两轮复核、冻结历史或发车末检不符')
    check([(c['slot'],c['token']) for c in cars]==list(zip(ORDER,TOKENS))
          and [c['kind'] for c in cars]==KINDS and [c['elapsed_ns'] for c in cars]==ELAPSED
          and [c['frames'] for c in cars]==FRAMES and all(c['platform']=='通过' for c in cars[:-1])
          and [c['algorithm'] for c in cars[:-1]]==['失败']*3+['未触发']*6+['失败']*2
          and cars[-1]['platform']==cars[-1]['algorithm']=='证据不足',
          '3801 车次顺序、用时、前十一车或停派原判错配')


def check_queue(ticket, q):
    pending = ticket['pending_originals']
    check(ticket['stage_index']==q['stage_index']==2 and len(set(pending))==len(pending)==33
          and pending==ticket['available_originals'] and pending[:9]==ORDER[3:]
          and pending[9:]==q['pending_originals']==q['available_originals']
          and ticket['waiting_for_integration']==q['waiting_for_integration']==81
          and ticket['selected_executed']==197 and q['selected_executed']==206
          and ticket['scope']==q['scope'] and ticket['blocked']==q['blocked']
          and len(set(q['reopen']))==len(q['reopen'])==8
          and ticket['reopen']==sorted([*q['reopen'],CIDS[3],CIDS[6],CID])
          and ticket['wait_retry']==ticket['next']==ticket['full_plan_next']==4257
          and ticket['queue']==[4257,*pending,4253,4254]
          and q['next']==q['full_plan_next']==4265 and ticket['new_rechecks']==q['new_rechecks']==[]
          and q['queue']==[4265,*pending[9:],*DIAGNOSTICS],
          '3801 补测优先级、3799 组七次诊断或其余原始队列变化')


def check_history(rows):
    check(len(rows)==537 and max(rows)==4257
          and Counter(r['kind'] for r in rows.values())==dict(original=306,diagnostic=161,retest=70)
          and (rows[4252]['token'],rows[4252]['result_digest'])==(previous.TOKEN,previous.RESULT)
          and [rows[n]['result_digest'] for n in ORDER]==[*RESULTS,RESULT]
          and [rows[n]['token'] for n in ORDER]==TOKENS and [rows[n]['kind'] for n in ORDER]==KINDS
          and all(rows[n]['source']==SOURCE for n in ORDER),
          '3801 本批十二次、4252 原判或历史数目错配')


def check_successor(old, current, ticket, cars):
    rows = unique(old['records'],'slot')
    check_history(rows)
    links = old['repair_links']
    expected = links+[dict(original=3801,retry=4265)]
    check(old['source']==current['previous']==ticket['source']==SOURCE and links[-3:]==LINKS
          and ticket['wait_retry']==ticket['next']==ticket['full_plan_next']==ticket['queue'][0]==4265
          and ticket['queue'][-7:]==DIAGNOSTICS and current['repair_links'][:len(expected)]==expected
          and ((cars and (cars[0]['slot'],cars[0]['kind'])==(4265,'retest'))
               or (not cars and current['records']==old['records'] and current['repair_links']==expected)),
          '3801 后继首车、关联补测、原判或剩余诊断不符')


def check_environment(d, ticket, old, proof):
    source = source_directory(SOURCE)
    previous_ticket = read(source/'prepare')
    held = [t for move in proof['scenes'].values() for t in move['records']]
    check(MIGRATION is not None and digest(proof)==ticket['transition']==MIGRATION
          and old['source']==ticket['source']==proof['source']==SOURCE and ticket['out']==d.name
          and digest(previous_ticket)==TICKET and ticket['stage_index']==2
          and proof==read(EVIDENCE/f'migration-R1-{SOURCE}.json')
          and proof['checkpoint']==digest(old) and proof['previous']==old['implementation']!=ticket['implementation']
          and proof['count']==len(old['records'])==len(held)==len(set(held))==537
          and set(held)=={r['token'] for r in old['records']} and len(proof['scenes'])==102
          and proof['scenes'].keys()==old['bindings'].keys()
          and set(proof['changed'])=={'tad_ros_runtime.py'} and proof['old_environment']==previous_ticket['environments']
          !=proof['new_environment']==ticket['environments'] and all(m['before']!=m['after']
          and len(m['before'])==len(m['after'])==1
          and old['bindings'][cid]['seal']==m['seal'] for cid,m in proof['scenes'].items()),
          '3801 后继部署、场景或旧档迁移不符')
    paths = [folder/'S/adapter/tad_ros_runtime.py' for folder in (source,d)]
    check(all(p.resolve(strict=True)==p and p.is_file() for p in paths)
          and [sha(p.read_bytes()) for p in paths]==proof['changed']['tad_ros_runtime.py']==RUNTIME,
          '3801 后迁移实装文件与迁移凭证不符')


def check_budget(ticket, current, capture, summary, rows):
    """原始十二次采集、一次补封，累计第 356 次，必须保留第 350 次正常预测。"""
    cars = capture['cars']
    p = current['recovery']
    used = START_NS + sum(ELAPSED) + PINS['supplement_ns']
    expected = [('副本前',previous.SOURCE,4257,344,START_NS)]
    for i,n in enumerate(ORDER):
        expected.append(('派发前',SOURCE,n,344+i,START_NS+sum(ELAPSED[:i])))
        if n==3705:
            expected.append(('每十次',SOURCE,3705,350,START_NS+sum(ELAPSED[:i+1])))
    expected.append(('收尾',SOURCE,4265,356,used))
    check(digest(ticket)==TICKET and len(rows)==15 and len(cars)==12
          and not any(k.startswith('forecast_') for k in p)
          and rows[7]['hash']==FORECAST and rows[-2]['data']['used_ns']==BEFORE_NS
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
          '3801 十二次原计时、例行预测、补封、预算次序或收尾不符')



def check_trace(trace):
    """仅描述回调实收顺序，末帧后的控制周期不计入已收总数。"""
    w = trace['details']['waiting']
    expected = dict(calls=1444,logged=1445,errors=1821,cycles=1821,offset=5475973,
                    tail_bytes=9497,end_ms=182300,stamp=12749360291215,lines=5234,
                    last_native_line=57526,last_glog_line=36518,clock_samples=4453)
    order = dict(wait_first=1444,same_frame=1444,min_ns=66581,max_ns=21725580,
                 monitor_since_ms={'/nav_error_code':800.0,'/obstime_count':600.0})
    after = dict(cycles=1,waiting=1,first_glog_line=36516,last_glog_line=36518,
                 first_wall_ns=1798267266703147000,last_wall_ns=1798267266703171000)
    check(all(type(w.get(k)) is int and w[k]==v for k,v in expected.items())
          and w['offset']==w['transfer']['offset']==w['transfer']['transferred']
          and digest(w['order'])==digest(order) and digest(w['after_end'])==digest(after)
          and 'after_frame' not in w and 'unread_before_end' not in w
          and digest(w['missing_callbacks'])==digest(dict(errors=0,waiting=0))
          and w['logged']==w['calls']+after['waiting'] and w['errors']==w['cycles']
          and [(x['calls'],x['logged'],x['last']['line']) for x in w['groups']]==[(1445,145,36518)]
          and [(w[k]['stamp_ms'],w[k]['frame_ms']) for k in ('first','last')]==[(40000,40000),(182200,182250)]
          and w['last_error']==[4,118102,12749306609790]
          and (w['last']['sequence'],w['last']['monotonic_ns'])==(118096,12749305482845)
          and trace['triggered'] is None and trace['business_metrics']=={} and not trace['drift']
          and trace['frames']['last']==w['end_ms'] and trace['count']==trace['sweep']['frames']==3647,
          '3801 同帧实收、等待与错误码顺序、末帧后独立周期或旁证原判不符')
    lo,hi = w['wall_bounds_ns']
    dispatch_lo,dispatch_hi = w['dispatch_wall_bounds_ns']
    check([lo,hi]==[1798267266691121213,1798267266691147418]
          and [dispatch_lo,dispatch_hi]==[1798267266691121504,1798267266691122453]
          and lo<=dispatch_lo<=dispatch_hi<=hi and hi+1000<after['first_wall_ns']
          and w['tail_sha256']=='61287c7af79b0dcb02069e830817fb5ce39fb061a0c2ee9457e49e9d38a12628',
          '3801 末帧时钟与结束后独立日志错配')
    pause = trace['details']['clock_pause']
    claim = pause['receipt']
    frozen,request = claim['frozen'],claim['request']
    begin,end = claim['begin_ns'],claim['end_ns']
    controls,at = pause['controls'],pause['at_hold']
    check(claim['token']==TOKEN and claim['cid']==CID and claim['status']=='resumed'
          and claim['resume']==dict(token=TOKEN,phase='running')
          and 0<=request['due']==frozen['due']<=request['ms']<=frozen['ms']==40900
          and 0<request['stamp']<=claim['request_ns']<=begin
          and max(abs(frozen['speed']),abs(request['speed']))<=.05
          and end-begin==pause['elapsed_ns']==2_001_580_338 and pause['simulation_advance_ms']==0
          and [x['ms'] for x in controls]==list(range(40900,41901,50))
          and all(x['speed']==0 and x['brake']==1 for x in controls)
          and all(x['accepted'] is False and x['reason']=='control_not_allowed' and x['sequence']==0
                  for x in controls[1:5])
          and all(x['age']['wall_only_expired'] is (i<2) and x['age']['confirming_renewal'] is (i>=2)
                  for i,x in enumerate(controls[1:5]))
          and all(x['accepted'] is True and x['reason']=='accepted' for x in [controls[0],*controls[5:]])
          and controls[0]['sequence']==809 and controls[5]['sequence']==851
          and request['stamp']<=frozen['stamp']==controls[0]['stamp']<=begin<end<=controls[1]['stamp']
          and pause['received_during_hold']==[] and len(at)==22 and all(x['stamp_ms']==40900 for x in at)
          and [x['point'][1] for x in at]==[1.]*10+[2.]*10+[3.]*2
          and at[0]['monotonic_ns']<begin<end<=at[1]['monotonic_ns']
          and all(a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns'] for a,b in zip(at,at[1:])),
          '3801 暂停会话、仿真时钟或同戳等待实收错配')


def check_incident(car, proof, seal, begin, pause, stopped, boot):
    elapsed = seal['end_ns']-begin['ns']
    check(begin==seal['begin'] and begin['boot']==boot and begin['token']==TOKEN
          and pause['origin']=='本机服务异常'
          and car['start_ns']<car['read_ns']<car['sealed_ns']==TERMINAL_NS<pause['ns']
          <stopped['ns']<begin['ns']<seal['end_ns']
          and car['sealed_ns']-car['start_ns']==car['elapsed_ns']==proof['active_ns']==ELAPSED[-1]
          and elapsed==proof['supplement_ns']>0 and abs((seal['wall']-begin['wall'])*1e9-elapsed)<1e7
          and seal['head']==HEAD and seal['inputs']==proof['inputs'] and begin['raw']==proof['raw']
          and digest(seal)==proof['seal'], '3801 原计时、停派顺序、补封时长或来源不符')
    return elapsed


def check_replay(pos, trace, replay):
    mapping = replay['mapping']
    check(replay['proof']==digest(pos) and replay['token']==TOKEN
          and pos['review_frames']==trace['frames'] and mapping['last']==182300
          and pos['wait_frames']==POINTS
          and mapping.get('wait.control_accepted')==41150 and replay['samples'].get('41150',{}).get('speed')==0
          and all(mapping.get(prefix+k)==v for prefix,marks in
                  [('review.',trace['frames']),('wait.',pos['wait_frames'])] for k,v in marks.items())
          and all(type(t) is int and 0<=t<=182300 and t%50==0 for t in mapping.values())
          and set(map(str,mapping.values()))==replay['samples'].keys(),
          '3801 回放身份、末帧或同帧事件标签缺失')


def notice(run):
    pos = read(EVIDENCE/'position-3801.json')
    trace = read(EVIDENCE/'wait-count-3801.json')
    repair = read(EVIDENCE/'repair-3801.json')
    check(run['slot']==3801 and run['source']==SOURCE and run['first']==3799
          and run['token']==pos['original']==repair['original']==TOKEN
          and run['kind']=='original' and run['result']==pos['result_sha256']==RESULT
          and run['platform']==run['algorithm']=='证据不足' and 'frames' not in run
          and digest(pos)==PINS['position']==repair['original_digest'] and pos['kind']=='wait_order_review'
          and digest(repair)==PINS['repair'] and repair['retry_slot']==4265
          and digest(trace)==pos['trace']==repair['trace']==PINS['trace'],
          '3801 旁证被误列为有效原始运行或与补测错配')
    check_trace(trace)
    return ('[原始运行 3801](../evidence/formal/position-3801.json)的末帧位于 182,300 毫秒。'
            '[两份日志](../evidence/formal/wait-count-3801.json)共核对 5,234 行相关记录。'
            '前 1,821 个控制周期的错误码逐次相符，1,444 对同帧回调均先收到等待、后收到错误码。'
            '两者间隔 0.066581–21.725580 毫秒。实收顺序不能证明发送顺序。'
            '仿真 40,900 毫秒时暂停约 2.002 秒，仿真钟未推进。22 条同戳记录均在暂停区间外收到。'
            '恢复后 40,950 和 41,000 毫秒仅墙钟过期，41,050 和 41,100 毫秒确认续期，'
            '四帧均拒控。41,150 毫秒恢复接受序号 851 的控制。40,900–41,900 毫秒始终静止制动。'
            '暂停期间及恢复后的控制以等待旁证中的 `details.clock_pause.controls` 为准。'
            '还有一个控制周期的三行日志晚于末帧约 12 毫秒，单列计数。'
            '平台和算法均保留证据不足。[补测 4265](../evidence/formal/repair-3801.json)'
            '与 3799 组七次诊断 4258–4264 分列。')


def inspect(d, ticket, logs, receipt, summary, cars, rows, reviewed):
    check_dispatch(ticket,logs,cars,reviewed)
    all_rows = unique(receipt['records'],'slot')
    check_history(all_rows)
    check(set(rows)==set(ORDER) and all(rows[n]==all_rows[n] for n in ORDER),
          '3801 分段本次记录与完整关闭记录错配')
    p = receipt['recovery']
    check(all(v is not None and p[k]==v for k,v in PINS.items()) and not any(k.startswith('forecast_') for k in p)
          and d.name==receipt['source']==p['source']==SOURCE and receipt['previous']==previous.SOURCE
          and p==summary['recovery'] and len(receipt['bindings'])==102 and receipt['repair_links'][-3:]==LINKS
          and receipt['last_event']=='异常' and summary['pause_request']==read(d/'pause-request.json'),
          '3801 关闭记录、前车原判、来源或补测链不符')
    car = cars[-1]
    seal = read(d/'verified/seal-3801.json')
    elapsed = check_incident(car,p,seal,read(d/'verified/seal-start-3801.json'),summary['pause_request'],
                             logs[-1],ticket['boot']['id'])
    pos = read(EVIDENCE/'position-3801.json')
    repair = read(EVIDENCE/'repair-3801.json')
    trace = read(EVIDENCE/'wait-count-3801.json')
    safety = read(EVIDENCE/'safety-3801.json')
    entry = safety['entry']
    check(pos==read(d/'verified/position-3801.json') and pos['kind']=='wait_order_review'
          and pos['slot']==p['slot']==entry['slot']==3801
          and car['token']==pos['original']==p['original']==repair['original']==safety['token']==TOKEN
          and pos['source']==entry['origin']==SOURCE and entry['campaign']['cid']==CID
          and entry['campaign']['kind']=='original' and entry['campaign']['rep']==3
          and rows[3801]['manifest_sha256']==entry['manifest']==MANIFEST
          and rows[3801]['result_digest']==entry['result']==pos['result_sha256']==RESULT
          and rows[3801]['archive_digest']==entry['archive']==pos['archive_sha256']==seal['archive']
          and pos['algorithm']==pos['platform']=='证据不足'
          and not safety['algorithm_changed'] and not pos['control_rejections']
          and pos['seal']==p['seal'] and pos['raw']==p['raw']
          and digest(pos)==p['position']==repair['original_digest']
          and digest(trace)==p['trace']==pos['trace']==repair['trace']
          and digest(safety)==p['safety']==pos['safety']==repair['safety']
          and digest(repair)==p['repair'] and repair['retry_slot']==p['retry']==summary['next']==4265,
          '3801 原始运行原判、封存、安全或补测绑定不符')
    check_trace(trace)
    check_replay(pos,trace,read(d/'verified/replay-3801.json'))
    check(car['frames']==pos['frame_count']==safety['frames']==3647 and safety['intervals']==3646
          and safety['minimum']==trace['sweep']['minimum'] and not safety['violations']
          and not safety['unresolved'] and not safety['rejected_in_motion_ms'],
          '3801 实际运动安全有违规、未决或凭证缺失')
    q = read(d/'next-stage.json')
    check(receipt['next_stage_digest']==digest(q) and summary['budget']['completed']==356
          and receipt['representative']['used_ns']==summary['budget']['used_ns']==START_NS+sum(ELAPSED)+elapsed,
          '3801 补测队列、预算或累计收尾用时错误')
    check_queue(ticket,q)
    car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=seal['end_ns'],sealed_wall=seal['wall'],
               supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)
