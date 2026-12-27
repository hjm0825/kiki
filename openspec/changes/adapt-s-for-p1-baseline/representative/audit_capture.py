"""逐车核对原始 Q28-R1 关闭链、准入、四项监测及相邻采集时段。仅在采样窗口外运行。"""
from collections import Counter
from contextlib import closing
from statistics import median
import json
import math
import sqlite3
import sys
from uuid import UUID

from review_index import EVIDENCE, RUNS, HERE, check, digest, read, sha, source_directory, unique
import wait_missing_4249 as missing
import wait_retry_4255 as retry_wait
import wait_boundary_4252 as boundary
import wait_order_3801 as order_wait
import wait_retry_4265 as order_retry
import wait_retry_4259 as terminal_retry

HEARTBEAT_STOP='s-q11-joloof6i'
LD_STOP='s-q11-70ywb3rd'
WAIT_STOP='s-q11-lbh8_hsj'
TAIL_STOP='s-q11-dpi40csk'
BEFORE_FIRST_ROUND='4213 首轮复检前监测心跳超时，未发车'


def monitor(d, tag, start, end):
    n, token = start['slot'], start['token']
    proof = read(d / tag / f'{n}-{token}.json')
    samples = proof['samples']
    times = [q[0] for q in samples]
    check((proof['stage'], proof['slot'], proof['token']) == (d.name, n, token)
          and len(times) > 1 and all(len(q) == len(proof['columns']) for q in samples)
          and all(b > a for a, b in zip(times, times[1:])), f'{n} {tag} 监测时序')
    return dict(samples=len(times), first_ms=(times[0]-start['ns'])/1e6, tail_ms=(end['ns']-times[-1])/1e6,
                max_interval_ms=max(b-a for a, b in zip(times, times[1:]))/1e6)


def validate_car(d, drive, start, end, seal, item):
    n, token = start['slot'], start['token']
    timing = read(d / 'timing' / f'{n}.json')
    receipt = read(EVIDENCE / f'log-receipt-{n}.json')
    replay = read(d / 'verified' / f'replay-{n}.json')
    check(drive['ok'] and drive['ns'] < start['ns'] < end['ns'] < seal['ns']
          and end['audit'] == 'verified' and d.name == item['source']
          and end['platform'] == replay['platform'] == timing['platform']
          and end['algorithm'] == replay['algorithm'], f'{n} 时序、回读或归档不符')
    check(n == receipt['slot'] == timing['slot'] == end['slot'] == replay['entry']['slot'] == item['slot']
          and all(z['token'] == token for z in (timing, receipt, replay, item, end))
          and item['manifest_sha256'] == replay['entry']['manifest'] == timing['manifest'] == receipt['manifest']
          and digest(replay) == item['replay'], f'{n} 四项监测与录制对应关系')
    count = timing['samples']
    check(count == receipt['frames'] and count == timing['regular_frames'] + 1
          and 50*(count-1) == replay['mapping']['last'] == timing['terminal']['at'], f'{n} 帧数或终帧')
    return dict(slot=n, token=token, kind=item['kind'], start_ns=start['ns'], read_ns=end['ns'],
                sealed_ns=seal['ns'], elapsed_ns=seal['ns']-start['ns'], start_wall=start['wall'],
                sealed_wall=seal['wall'],
                write_ms=drive['max_ms'], frames=count, terminal_ms=replay['mapping']['last'],
                platform=end['platform'], algorithm=end['algorithm'], coordinator=timing['peaks']['total'],
                pressure=monitor(d, 'pressure', start, end), native=monitor(d, 'native-waits', start, end))


def writer_reviews(d,ticket,logs):
    """从原始样本独立核对原地复核。返回供车次对账的视图，保留原日志不动。"""
    def peak(item):
        values=item['sync_ms']
        check(len(values)==200 and all(type(x) in (float,int) and math.isfinite(x) and x>=0 for x in values)
              and item['ok'] is (max(values)<50),'复检样本或门限变化')
        return max(values)
    result=[]
    seen=set()
    for i,e in enumerate(logs):
        if e['event']=='写盘原地复核' or 'recheck' in e:
            check(i>0 and logs[i-1]['event']==('写盘超限待复核' if e['event']=='写盘原地复核' else '写盘原地复核'),
                  '出现孤立复检或末检')
        if e['event']!='写盘超限待复核':
            continue
        n=e['job']['slot']
        nonce=e['nonce']
        prior=i-1
        if prior>0 and logs[prior]['event']=='磁盘预警':
            check(logs[prior-1]['ns']<logs[prior]['ns']<e['ns'],'原地复核前预警顺序')
            prior-=1
        check(ticket.get('writer_review')==sha((d/'S/tools/tad_sim/probes/representative_writer.py').read_bytes())
              and UUID(nonce).hex==nonce and nonce not in seen and 0<i<len(logs)-1
              and e['ticket']==digest(ticket) and e['deployment']==digest(read(d/'deployment.json'))
              and e['prefix']==digest(logs[:i]) and e['job']['cid'] in ticket['scope']
              and logs[prior]['event']=='派发预算' and logs[prior]['slot']==n and logs[prior]['head']==e['budget']
              and logs[prior]['completed']==e['completed'] and peak(e['probe'])>=50,'停派凭证或旧预算错配')
        seen.add(nonce)
        v=logs[i+1]
        if d.name==HEARTBEAT_STOP and v['event']=='异常':
            reply=read(d/f'writer-{nonce}.json')
            check(i+2==len(logs) and n==4213 and e['job']['kind']=='diagnostic' and e['job']['rep']==2
                  and digest(logs)=='c25d096b29247880451f00f6ff09b6594bf7100c4f37039f2cad92f05f95e38b'
                  and reply==dict(hold=digest(e),count=457,records='38e826fc9e8a37895771415a3a4c7b03ef07762e393a0040bf4a404416c2ceff')
                  and 'before_rounds' in v['error'] and '监测中断，停止派车' in v['error'],
                  '4213 复检中断未核实或中断后仍有派车')
            result.append(dict(slot=n,initial_ms=peak(e['probe']),rounds_ms=[],nonce=nonce,
                               stop=BEFORE_FIRST_ROUND,interrupted=True))
            continue
        check(v['event']=='写盘原地复核' and v['nonce']==nonce and v['hold']==digest(e)
              and e['ns']<v['ns'] and len(v['rounds'])<=2,'复核前后错位')
        scans=[peak(q['probe']) for q in v['rounds']]
        item=dict(slot=n,initial_ms=peak(e['probe']),rounds_ms=scans,stop=v['stop'],nonce=nonce)
        result.append(item)
        if v['stop']:
            check(i+3==len(logs) and logs[-1]['event']=='暂停' and logs[-1]['reason']==v['stop'],
                  '复核失败后未停派')
            if v['stop']=='同盘复检超限':
                check(scans and scans[-1]>=50 and all(x<50 for x in scans[:-1]),'复检超限无依据')
            continue
        check(len(scans)==2 and max(scans)<50 and i+3<len(logs)
              and v['response']==read(d/f'writer-{nonce}.json') and v['response']['hold']==digest(e)
              and v['response']['count']==e['completed']+181 and not v['reserve']['stop']
              and all(v['reserve'][k]==e[k] for k in ('used_ns','completed')) and v['reserve']['slot']==n,
              '同盘双检、逐车回执或重新准入错误')
        final,after=logs[i+2:i+4]
        check(e['ns']<v['checked_ns']<v['rounds'][0]['ns']<v['rounds'][1]['ns']<v['admitted_ns']
              <v['final_ns']<v['ns']<final['ns']<after['ns'] and final['event']=='发车写盘检查'
              and final['probe']==v['final']
              and final['recheck']==nonce and final['frames']==200 and final['ok'] is final['probe']['ok']
              and peak(final['probe'])==final['max_ms'] and
              ((after['event']=='暂停' and i+4==len(logs)) or
               (final['ok'] and after['event'] in ('开始','启动前取消') and after['slot']==n and
                (after['event']!='开始' or all(after[k]==e['job'][k] for k in ('cid','rep'))))),
              '重检缺失、越序、错车或超限后发车')
        item['formal_ms']=final['max_ms']
    return result


def dispatch_checks(logs, summary, receipt):
    """末次检查如未获准发车，独立核实停派与预算指向，不将其计入采集用时。"""
    logs=[v for v in logs if v['event']!='磁盘预警']
    tests = [q for q in logs if q['event']=='发车写盘检查']
    stopped = None
    reason = '写盘延迟超限'
    if receipt.get('source')==HEARTBEAT_STOP:
        before,held,error=logs[-3:]
        proof=receipt['writer_interruption']
        check(before['event']=='派发预算' and held['event']=='写盘超限待复核'
              and error['event']==receipt['last_event']=='异常'
              and proof==summary['writer_interruption'] and digest(proof)=='4ff4ecb71e3ac13e13bc9025081e21377012ec5e2c1690a55f196199a693272a'
              and proof['hold']==digest(held) and proof['budget']==before['head']==held['budget']
              and proof['rounds']==0 and not proof['dispatched'] and proof['error_ns']==error['ns']
              and held['ns']<proof['watch_ns']<proof['pause_ns']<=error['ns']
              and proof['pause_ns']-proof['watch_ns']>=15_000_000_000
              and proof['slot']==held['job']['slot']==before['slot']==summary['next']==summary['budget']['slot']==4213
              and summary['reason']==summary['budget']['stop']==BEFORE_FIRST_ROUND
              and all(r['slot']!=4213 for r in receipt['records'])
              and 'recovery' not in receipt and 'recovery' not in summary,'4213 未发车凭证、心跳或预算错配')
        stopped=dict(slot=4213,frames=200,peak_ms=max(held['probe']['sync_ms']),reason=BEFORE_FIRST_ROUND,
                     budget=before['head'],at_ns=held['ns'],review_exit=True,interrupted=True)
    elif len(logs)>=4 and logs[-2]['event']=='写盘原地复核' and logs[-2].get('stop'):
        before,held,failed,pause=logs[-4:]
        n=before['slot']
        check(before['event']=='派发预算' and held['event']=='写盘超限待复核' and pause['event']=='暂停'
              and held['job']['slot']==summary['next']==n==summary['budget']['slot']
              and before['head']==held['budget']==pause['budget'] and receipt['last_event']=='暂停'
              and pause['reason']==summary['reason']==failed['stop']==summary['budget']['stop']
              and all(q['slot']!=n for q in receipt['records']),'原地复核退出与预算不一致')
        stopped=dict(slot=n,frames=200,peak_ms=max(held['probe']['sync_ms']),reason=failed['stop'],
                     budget=before['head'],at_ns=held['ns'],review_exit=True)
    elif summary['reason']==reason:
        if len(logs)>=5 and 'recheck' in logs[-2]:
            logs=logs[:-4]+logs[-2:]
        check(len(logs)>=3 and [v['event'] for v in logs[-3:]]==['派发预算','发车写盘检查','暂停'],
              '写盘停派缺预算、检查或停止记录')
        before, rejected, pause = logs[-3:]
        budget = summary['budget']
        n = before['slot']
        check(rejected==tests.pop() and rejected['ok'] is False and rejected['frames']==200
              and rejected['max_ms']>=50 and before['ns']<rejected['ns']<pause['ns']
              and before['head']==pause['budget'] and pause['reason']==budget['stop']==reason
              and n==summary['next']==budget['slot'] and receipt['last_event']=='暂停'
              and all(q['slot']!=n for q in receipt['records'])
              and all(q['ns']<before['ns'] for q in logs if q['event'] in ('开始','回读','归档对账')),
              '写盘停派与实测、预算或下一编号冲突')
        stopped = dict(slot=n, frames=rejected['frames'], peak_ms=rejected['max_ms'],
                       reason=reason, budget=before['head'], at_ns=rejected['ns'])
    check(all(v['ok'] is True and v['frames']==200 and 0<=v['max_ms']<50 for v in tests),
          '已派发检查未全部合格')
    return tests, stopped


def serial_reviews(d, ticket, logs, cars):
    """将车间就绪凭证与前车实录、下一次准入和原始调度日志独立对齐。"""
    version = ticket.get('support', {}).get('post')
    if version in (None, '1f608fa0b5a2caf99ad28b91ad42f775c0536a208e7d8f3d18a9127674cc7f83',
                   '7487ca9f32c339a71efdef8d36d89047b791c30ff87d271fcc88b894eb3ea467'):
        check(not any(e['event'] in ('等待前车复核', '前车复核完成') for e in logs), '旧批不应有新凭证')
        return None
    check(version == 'a06a792400a593829a0693d05fe30854d9029e77ec3d4b06fbaaae59d3bf813f'
          and sha((d/'S/tools/tad_sim/probes/representative_post.py').read_bytes()) == version, '旁路核验版本')
    waits = unique([v for v in logs if v['event']=='等待前车复核'], 'slot')
    done = unique([v for v in logs if v['event']=='前车复核完成'], 'slot')
    budgets = [v for v in logs if v['event']=='派发预算']
    terminal = {973} if d.name=='s-q11-yo2qfkhd' else set()
    if terminal:
        check([c['slot'] for c in cars]==[4117,973] and
              digest(logs)=='31d21cb43da3c0694259ffc6f0340c8c732f43037eae7003f5096d129af3c85a',
              '973 停派后存在额外事件或原日志改变')
    elif d.name=='s-q11-_05zkq36':
        terminal={1562}
        check([c['slot'] for c in cars]==[1558,1559,1560,1561,1562] and
              digest(logs)=='329b2c45b467dd2ee22c57a55fd7b8c95702bf8ad2aca5a2263d5b594b91725a',
              '1562 停派后存在额外事件或原日志改变')
    elif d.name=='s-q11-kkgwuo1_':
        terminal={1837}
        check([c['slot'] for c in cars]==[1791,1837] and
              digest(logs)=='1d43e52d5ae586a81aa2e805891fee8aed298fc11179afbb45fe7dbf8d13a28a',
              '1837 停派后存在额外事件或原日志改变')
    elif d.name=='s-q11-9ptpqmuf':
        terminal={4171}
        check([c['slot'] for c in cars]==[4167,4168,4169,4170,4171] and
              digest(logs)=='bea6ba0579b7c48280bb949e066e5eb2ffdeca24119928855ae7d368dfe551b6',
              '4171 停派后存在额外事件或原日志改变')
    elif d.name=='s-q11-kq7um376':
        terminal={2740}
        expected=[4173,4172,*range(1891,1894),*range(1930,1933),*range(1954,1957),*range(1981,1984),
                 *range(2020,2023),*range(2092,2095),*range(2119,2122),*range(2149,2152),*range(2194,2197),
                 4181,*range(4174,4181),*range(2224,2227),*range(2269,2272),2740]
        check([c['slot'] for c in cars]==expected and
              digest(logs)=='129705fc9b1b38edec858141ba432e98d15a29dfcd0700503d542801912c85f5',
              '2740 前后派车顺序或原始日志变化')
    elif d.name=='s-q11-pqel1gul':
        terminal={4184}
        check([c['slot'] for c in cars]==[4182,4183,2741,4184] and
              digest(logs)=='fd00641f879719b125bee70dfb4964ddaa21a0413a95319311bd502f85794d9f',
              '4184 补测前后车次或原始日志变化')
    elif d.name=='s-q11-x972ftk0':
        terminal={3501}
        check([c['slot'] for c in cars]==[3501] and
              digest(logs)=='690f15b5112e0c65add132479d0f328f73a706ec1c1008dcc5832361836c97a3',
              '3501 停派前派车或原始日志变化')
    elif d.name=='s-q11-lx78f4s3':
        terminal={3518}
        check([c['slot'] for c in cars]==[4227,*range(4220,4227),3517,3518] and
              digest(logs)=='8851718b4cdf462dda20852e67d494acb6331ef7d70b3300920c3606eec6d558',
              '3518 既有补测、七次诊断、派车或停派顺序变化')
    elif d.name==LD_STOP:
        terminal={4238}
        check([c['slot'] for c in cars]==[4228,3519,*range(4229,4236),3661,3662,3663,3676,3677,3678,
                                          4243,4236,4237,4238] and len(done)==18
              and digest(logs)=='ecb528adf7fc504fbe8193e5beacd7876f2164dab59e5f52aab2c71fec2f88de',
              '4238 前 18 车复核、派车或原始日志变化')
    elif d.name==WAIT_STOP:
        terminal={3682}
        check([c['slot'] for c in cars]==[4242,3682] and list(done)==[4242]
              and digest(logs)=='898300922f183ee48be93705fb9a358ae32e46f1496611501c9d7af390cba099',
              '3682 的前车、计数停派或原件发生变化')
    elif d.name==TAIL_STOP:
        terminal={4246}
        check([c['slot'] for c in cars]==[4245,4246] and list(done)==[4245]
              and digest(logs)=='7b4213c69a923b5083188448a9649cec062f682b75458c97a62594808db0d140',
              '4246 的前车、计数停派或原件发生变化')
    elif d.name==missing.SOURCE:
        terminal={4249}
        check([(c['slot'],c['kind']) for c in cars]==[(4248,'diagnostic'),(4249,'diagnostic')]
              and list(done)==[4248] and digest(logs)==missing.LOG,
              '4249 诊断顺序、前车复核或原始停派日志不符')
    elif d.name==retry_wait.SOURCE:
        terminal={4255}
        check([(c['slot'],c['kind'],c['token']) for c in cars]==[(4255,'retest',retry_wait.TOKEN)]
              and not waits and not done and digest(logs)==retry_wait.LOG,
              '4255 首车即停派，不应有前车、后车或前车复核')
    elif d.name==boundary.SOURCE:
        terminal={4252}
        check([c['slot'] for c in cars]==boundary.ORDER and list(done)==list(waits)==boundary.ORDER[:-1]
              and digest(logs)==boundary.LOG,'4252 前三车复核、诊断次序或停派日志不同')
    elif d.name==order_wait.SOURCE:
        terminal={3801}
        check([c['slot'] for c in cars]==order_wait.ORDER and list(done)==list(waits)==order_wait.ORDER[:-1]
              and digest(logs)==order_wait.LOG,'3801 前十一车复核、派发次序或停派日志不同')
    elif d.name==order_retry.SOURCE:
        terminal={4265}
        check([(c['slot'],c['kind'],c['token']) for c in cars]==[(4265,'retest',order_retry.TOKEN)]
              and not waits and not done and digest(logs)==order_retry.LOG,
              '4265 首车停派，应无前车、后车或前车复核')
    elif d.name==terminal_retry.SOURCE:
        terminal={terminal_retry.SLOT}
        check([(c['slot'],c['kind'],c['token']) for c in cars]==[(4259,'diagnostic',terminal_retry.TOKEN)]
              and not waits and not done and digest(logs)==terminal_retry.LOG,
              '4259 单车异常停派原日志、位置或前车复核不符')
    check(set(waits)=={x['slot'] for x in cars}-terminal and set(done)<=set(waits)
          and len(cars)<=len(budgets)<=len(cars)+1, '等待或检查车次遗漏')
    intervals = []
    for i,car in enumerate(cars):
        n,token = car['slot'], car['token']
        wait,finish = waits.get(n),done.get(n)
        replay = read(d/f'verified/replay-{n}.json')
        ready = read(d/f'timing/{n}.ready')
        proof = dict(slot=n,token=token,ticket=digest(ticket),manifest=replay['entry']['manifest'],
                     replay=digest(replay),timing=digest(read(d/f'timing/{n}.json')),
                     log=digest(read(EVIDENCE/f'log-receipt-{n}.json')))
        check(ready==proof and budgets[i]['slot']==n and budgets[i]['ns']<car['start_ns'],
              f'{n} 就绪或准入凭证错配')
        if d.name==retry_wait.SOURCE:
            check(digest(ready)==retry_wait.READY,'4255 补封后的独立就绪凭证变化')
        if d.name==boundary.SOURCE and n==4252:
            check(digest(ready)==boundary.READY,'4252 补封后的独立就绪凭证变化')
        if d.name==order_wait.SOURCE and n==3801:
            check(digest(ready)==order_wait.READY,'3801 补封后的独立就绪凭证变化')
        if d.name==order_retry.SOURCE:
            check(digest(ready)==order_retry.READY,'4265 补封后的独立就绪凭证变化')
        if d.name==terminal_retry.SOURCE:
            check(digest(ready)==terminal_retry.READY,'4259 补封后的独立就绪凭证变化')
        if n in terminal:
            at=car['initial_receipt_ns'] if d.name in (LD_STOP,WAIT_STOP,TAIL_STOP,missing.SOURCE,
                                                     retry_wait.SOURCE,boundary.SOURCE,order_wait.SOURCE,
                                                     order_retry.SOURCE,terminal_retry.SOURCE) else car['sealed_ns']
            check(i+1==len(budgets)==len(cars) and wait is None and finish is None and
                  logs[-1]['event']=='异常' and logs[-1]['ns']>at,f'{n} 停派尾部次序')
            continue
        check(car['sealed_ns']<wait['ns'] and wait['token']==token,f'{n} 等待凭证错配')
        if finish is None:
            check(i+1==len(budgets)==len(cars) and logs[-1]['event']=='暂停'
                  and logs[-1]['ns']>wait['ns'], f'{n} 未等复核完成即继续发车')
            continue
        bound = budgets[i+1] if i+1<len(budgets) else logs[-1]
        check(finish['token']==token and finish['proof']==digest(proof) and
              wait['ns']<finish['ns']<bound['ns'], f'{n} 复核与下一车重叠')
        intervals.append(dict(slot=n,seconds=(finish['ns']-wait['ns'])/1e9,
                              next_slot=bound.get('slot'),margin_ms=(bound['ns']-finish['ns'])/1e6))
    report=dict(verified=len(cars),completed_before_stop=len(done),intervals=intervals)
    if terminal:
        report['verified_after_incident']=sorted(terminal)
    return report


def empty_repairs(d,ticket,prior,receipt,held):
    """补封后的首个副本在准入时预登记一次复测，首车停派时仍不得产生尝试。"""
    recovery=prior.get('recovery')
    fields={'lease_retry','ld_retry','wait_retry'}.intersection(ticket)
    if not recovery and not fields:
        return receipt['repair_links']==prior['repair_links']
    field={LD_STOP:'ld_retry',WAIT_STOP:'wait_retry',TAIL_STOP:'wait_retry',
           missing.SOURCE:'wait_retry',retry_wait.SOURCE:'wait_retry',
           boundary.SOURCE:'wait_retry',order_wait.SOURCE:'wait_retry',
           order_retry.SOURCE:'wait_retry',terminal_retry.SOURCE:'wait_retry'}.get(prior['source'],'lease_retry')
    check(recovery and held and fields=={field}
          and ticket.get(field)==recovery['retry']==ticket['next']
          ==ticket['full_plan_next']==ticket['queue'][0]==held['job']['slot']
          and recovery['source']==prior['source']==ticket['source']==receipt['previous'],
          '首车前补测来源或优先级不符')
    original,retry=recovery['slot'],recovery['retry']
    link=dict(original=original,retry=retry)
    repair=read(EVIDENCE/f'repair-{original}.json')
    record=unique(prior['records'],'slot')[original]
    check(receipt['repair_links']==prior['repair_links']+[link] and repair['retry_slot']==retry
          and repair['original']==record['token']==recovery['original']
          and repair['original_digest']==recovery['position'] and digest(repair)==recovery['repair'],
          '首车前补测关联或修复凭证不符')

    def ledger(folder,ck):
        key='S/runs/tad-sim/batches.sqlite'
        path=folder/key
        check(path.is_file() and not path.is_symlink() and sha(path.read_bytes())==ck['sha256'][key]
              and not any(path.with_name(path.name+k).exists() for k in ('-wal','-journal')),
              '首车前补测台账未关闭或摘要不符')
        return closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True))

    with ledger(source_directory(prior['source']),prior) as old, ledger(d,receipt) as new:
        batch,cid,side,value=old.execute('SELECT batch,cid,side,result FROM slots WHERE slot=?',
                                         (original,)).fetchone()
        value=json.loads(value)
        rep=old.execute("""SELECT coalesce(max(rep),0)+1 FROM slots WHERE
                           batch=? AND cid=? AND side=? AND kind='retest'""",(batch,cid,side)).fetchone()[0]
        check(value.get('halt') and value['run_id']==record['token'] and digest(value)==record['result_digest']
              and retry==old.execute('SELECT max(slot)+1 FROM slots').fetchone()[0]
              and held['job']==dict(batch=batch,cid=cid,slot=retry,rep=rep,kind='retest',side=side)
              and not old.execute('SELECT 1 FROM formal_repairs WHERE original=?',(original,)).fetchone(),
              '首车前补测与原停派身份不符')
        # 两个独立只读事务。除补测登记三行外，所有旧行逐值相等，包括尝试和派车历史。
        changes={'slots':('slot',retry,(retry,batch,cid,rep,side,'retest',None)),
                 'retests':('slot',retry,(retry,original)),
                 'formal_repairs':('original',original,(original,retry))}
        for name in ('batches','configs','conditions','attempts','dispatches','formal_mount',*changes):
            query='SELECT * FROM '+name
            args=()
            if name in changes:
                key,n,expected=changes[name]
                added=new.execute(query+' WHERE '+key+'=?',(n,)).fetchall()
                if name=='formal_repairs':
                    check(len(added)==1 and 'retry_slot' not in json.loads(added[0][2]) and
                          dict(json.loads(added[0][2]),retry_slot=retry)==repair,'首车前补测理由变化')
                    added=[added[0][:2]]
                check(added==[expected],'首车前补测登记错误 '+name)
                args=(n,)
                query+=' WHERE '+key+'<>?'
            check(new.execute(query+' ORDER BY rowid',args).fetchall()==
                  old.execute('SELECT * FROM '+name+' ORDER BY rowid').fetchall(),
                  '首车前补测改写历史 '+name)
    return True


def empty_bindings(d,ticket,prior,receipt,reopens,held=None):
    """首车前停派时，只有逐份签定的迁移可以改变场景版本和封印。"""
    before,after=prior['bindings'],receipt['bindings']
    added={}
    if held and after.keys()-before.keys():
        job=held['job']
        cid=job['cid']
        check(after.keys()-before.keys()=={cid} and job['slot']==ticket['next'] and cid in ticket['reopen'],
              '未发车时新增非目标绑定')
        records=[json.loads(line) for line in (d/'progress.jsonl').read_bytes().splitlines()]
        matched=[[v['entry'] for v in records if v['event']==label and v['entry']['frozen_cid']==cid
                  and v['ns']<held['ns']] for label in ('专项重开','重开核验')]
        check(len(matched[0])==1 and matched[0]==matched[1] and
              after[cid]==dict(seal=digest(matched[0][0]),implementation=ticket['implementation'])
              and after[cid]['seal']==held['frozen']['binding'],'未发车绑定与专项重开不符')
        added[cid]=matched[0][0]
        after={k:v for k,v in after.items() if k!=cid}
    if not ticket.get('transition'):
        return before==after and prior['implementation']==receipt['implementation']
    proof=read(d/'S/runs/tad-sim/representative-migration.json')
    old,new=prior['implementation'],receipt['implementation']
    live=unique([e['entry'] for e in reopens],'frozen_cid')
    check(proof==read(EVIDENCE/f"migration-R1-{prior['source']}.json") and
          ticket['transition']==digest(proof) and proof['source']==prior['source']==ticket['source']
          and proof['checkpoint']==digest(prior) and proof['previous']==old and old!=new
          and ticket['implementation']==new and proof['new_environment']==ticket['environments']
          and proof['count']==len(prior['records'])
          and proof['scenes'].keys()==before.keys()==after.keys()==live.keys(),
          '首车前停派迁移凭证、版本或场景集合不符')
    if prior['source']==retry_wait.SOURCE:
        retry_wait.check_environment(d,ticket,prior,proof)
    elif prior['source']==boundary.SOURCE:
        boundary.check_environment(d,ticket,prior,proof)
    elif prior['source']==order_wait.SOURCE:
        order_wait.check_environment(d,ticket,prior,proof)
    elif prior['source']==order_retry.SOURCE:
        order_retry.check_environment(d,ticket,prior,proof)
    elif prior['source']==terminal_retry.SOURCE:
        terminal_retry.check_environment(d,ticket,prior,proof)
    elif proof['changed']:
        from audit_native import third_environment
        third_environment(d,ticket,prior,proof)
    else:
        check(proof['old_environment']==proof['new_environment'],'首车前旧环境未经核对即变化')
    previous={}
    for cid,entry in live.items():
        move=proof['scenes'][cid]
        previous[cid]=dict(entry,implementation=old,checked=move['before'])
        check((proof['changed'] or move['before']==move['after'])
              and move['after']==entry['checked'] and len(entry['checked'])==1
              and entry['implementation']==new and before[cid]==dict(seal=digest(previous[cid]),implementation=old)
              and before[cid]['seal']==move['seal'] and after[cid]==dict(seal=digest(entry),implementation=new),
              '首车前原生重开与迁移前后场景封印不符')
    def records(stage,ck,expected):
        key='S/runs/tad-sim/batches.sqlite'
        path=stage/key
        check(path.is_file() and not path.is_symlink() and sha(path.read_bytes())==ck['sha256'][key] and
              not any(path.with_name(path.name+k).exists() for k in ('-wal','-journal')),
              '首车前迁移台账摘要或关闭状态不符')
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            scenes={k:json.loads(data) for k,data in db.execute('SELECT cid,data FROM formal_scenes')}
            check(scenes==expected,'首车前实际绑定与原生重开不符')
            history={k:json.loads(data) for k,data in db.execute('SELECT token,data FROM formal_prior_bindings')}
            for table in ('formal_scenes','formal_prior_bindings'):
                check(all(digest(json.loads(data))==seal for data,seal in db.execute('SELECT data,seal FROM '+table)),
                      '首车前迁移台账封印不符')
            return history
    saved=records(source_directory(prior['source']),prior,previous)
    migrated=records(d,receipt,{**live,**added})
    by_token={k:cid for cid,v in proof['scenes'].items() for k in v['records']}
    check(saved.keys()<=migrated.keys()==by_token.keys()=={r['token'] for r in prior['records']}
          and len(by_token)==sum(len(v['records']) for v in proof['scenes'].values())==proof['count'],
          '首车前迁移覆盖与原实录不符')
    rows=[]
    for r in prior['records']:
        token=r['token']
        cid=by_token[token]
        expected=saved.get(token,previous[cid])
        check(migrated[token]==expected and expected['frozen_cid']==cid and
              digest(expected)==proof['scenes'][cid]['records'][token],'首车前历史实录绑定有变化')
        rows.append([r['slot'],token,r['manifest_sha256'],digest(expected),live[cid]['checked'][0]])
    return digest(rows)==proof['records_sha256']


def clock_recovery(d,ticket,logs,receipt,summary,car,record):
    """逐项核实末车未完成压缩即停派，再核对独立补封，不把中间停服计作采集。"""
    proof=receipt['recovery']
    begin=read(d/'verified/seal-start-4238.json')
    extra=read(d/'verified/seal-4238.json')
    q=read(d/'next-stage.json')
    repair=read(EVIDENCE/'repair-4238.json')
    safety=read(EVIDENCE/'safety-4238.json')
    clock=read(EVIDENCE/'ld-clock-4238.json')
    bad,=clock['rejected']
    elapsed=extra['end_ns']-begin['ns']
    check(proof==summary['recovery'] and len(receipt['records'])==507
          and car['kind']=='diagnostic' and car['slot']==proof['slot']==4238
          and proof['original']==car['token']==repair['original']==clock['token']==begin['token']
          and car['algorithm']==car['platform']=='证据不足' and car['frames']==2086
          and [v['event'] for v in logs[-4:]]==['开始','回读','归档对账','异常']
          and 'LD 输入时钟或顺序' in logs[-1]['error'] and ticket['boot']['id']==begin['boot']
          and summary['pause_request']==read(d/'pause-request.json')
          and car['sealed_ns']<summary['pause_request']['ns']<logs[-1]['ns']<begin['ns']<extra['end_ns']
          and car['elapsed_ns']==proof['active_ns']==125989388515
          and proof['supplement_ns']==elapsed==4897834150 and abs((extra['wall']-begin['wall'])*1e9-elapsed)<1e7
          and begin==extra['begin'] and proof['raw']==clock['raw']==begin['raw']
          and proof['inputs']==extra['inputs'] and extra['archive']==record['archive_digest']
          and proof['seal']==digest(extra)=='807c1df14ecd1fc68f7d17d11ed1b17814ce1d4efe49271b5e8d2c1db875d633',
          '4238 原始对账、停派、补封时序或原件不符')
    check(proof['trace']==repair['trace']==digest(clock)=='94bbc4e9d3cc580c5804f3bed9f49ce615739ea1896f5c02ebd45f1ee3b9454e'
          and bad['sample']==dict(seq=690,objects=0,sample_ms=72200,snapshot_ms=72200,received_ms=72150)
          and (bad['sequence'],bad['frame_ms'],clock['strict_matches'],clock['with_ids'])==(45429,72250,382,66)
          and proof['safety']==repair['safety']==digest(safety)=='0319defd7bca79954f01c1c822a248f21edfb4474190cec66378d809da7ce881'
          and safety['minimum']==clock['trace']['sweep']['minimum'] and safety['intervals']==2085
          and not safety['violations'] and not safety['unresolved'] and not safety['rejected_in_motion_ms']
          and proof['repair']==digest(repair)=='9789df6ff625ceeaf3cc64ed8a22b16415843391402b9a2eb59fbd3626e0bb6a'
          and proof['position']==repair['original_digest']==digest(read(d/'verified/position-4238.json'))
          and q['next']==q['full_plan_next']==proof['retry']==repair['retry_slot']==4244
          and receipt['next_stage_digest']==digest(q) and ticket['stage_index']==q['stage_index']==2
          and q['queue']==[4244,*ticket['queue'][8:],4239,4240,4241,4242]
          and len(q['pending_originals'])==len(q['available_originals'])==36 and not q['new_rechecks']
          and [(v['slot'],v['retry']) for v in logs if v['event']=='复核后复测']==[(3678,4243)],
          '4238 时钟冲突、控制、独立复测或原有诊断队列错配')
    car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=extra['end_ns'],sealed_wall=extra['wall'],
               supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)


def wait_recovery(d,ticket,logs,receipt,summary,car,record):
    """按原始停派、补封及独立重算的顺序核对 3682，不能把旁证算成实跑通过。"""
    proof=receipt['recovery']
    seal=read(d/'verified/seal-3682.json')
    begin=read(d/'verified/seal-start-3682.json')
    elapsed=seal['end_ns']-begin['ns']
    repair=read(EVIDENCE/'repair-3682.json')
    safety=read(EVIDENCE/'safety-3682.json')
    trace=read(EVIDENCE/'wait-count-3682.json')
    q=read(d/'next-stage.json')
    check(proof==summary['recovery'] and len(receipt['records'])==513 and car['kind']=='original'
          and car['slot']==proof['slot']==3682 and car['frames']==3647
          and car['token']==proof['original']==repair['original']==begin['token']=='017ca5fec8db488397692c66f8e5e5dd'
          and car['algorithm']==car['platform']=='证据不足'
          and [v['event'] for v in logs[-4:]]==['开始','回读','归档对账','异常']
          and '原始等待参数、计数值或余量' in logs[-1]['error'] and ticket['boot']['id']==begin['boot']
          and summary['pause_request']==read(d/'pause-request.json')
          and car['sealed_ns']<summary['pause_request']['ns']<logs[-1]['ns']<begin['ns']<seal['end_ns']
          and car['elapsed_ns']==proof['active_ns']==208452258898
          and proof['supplement_ns']==elapsed==9624381952 and abs((seal['wall']-begin['wall'])*1e9-elapsed)<1e7
          and begin==seal['begin'] and proof['raw']==begin['raw']=='42a36e1fdb96063e908aa440a3d48ec885a857d5ac62fddf992fc1d75f21d297'
          and proof['inputs']==seal['inputs']=='ca98c2b07c516ca71178cc9395585a6b14209ba232df4221dedfb3fad52491be' and seal['archive']==record['archive_digest']
          and proof['seal']==digest(seal)=='3e381b0aaaea513bbd8e53ba195e6ec43a00b659d9d3b7730476bd6e94782630',
          '3682 原始等待异常、补封时序或归档来源不符')
    w=trace['details']['waiting']
    check(proof['trace']==repair['trace']==digest(trace)=='61374deb84c5f0379085b327c634925e3bfe6b5892d34e79d7c0c752cdc96928'
          and [g['calls'] for g in w['groups']]==[2,422,256,349,261]
          and [g['reset']['line'] for g in w['groups']]==[179,7309,15876,21086,28175]
          and w['calls']==1290 and w['intervals_ms']['0']==5
          and trace['frames']['wait_source']==2600 and trace['frames']['observed_objects']==34400
          and trace['frames']['stopped']==41150 and trace['frames']['resume']==156150
          and proof['safety']==repair['safety']==digest(safety)=='3addc1988d4e67f6717fd536ba9480acf5a4bf07a941a2a33454bb4bb0df753a'
          and safety['minimum']==trace['sweep']['minimum'] and safety['intervals']==3646
          and not safety['violations'] and not safety['unresolved'] and not safety['rejected_in_motion_ms']
          and proof['repair']==digest(repair)=='e70182345f158d1e2bc258651c8c676ed47117d84383d5feec250d0a88bf193a'
          and proof['position']==repair['original_digest']==digest(read(d/'verified/position-3682.json'))
          and q['next']==q['full_plan_next']==proof['retry']==repair['retry_slot']==4245
          and receipt['next_stage_digest']==digest(q) and ticket['stage_index']==q['stage_index']==2
          and ticket['queue'][0]==3682 and ticket['queue'][-1]==4242 and q['queue']==[4245,*ticket['queue'][1:-1]]
          and len(q['pending_originals'])==len(q['available_originals'])==35 and not q['new_rechecks'],
          '3682 等待分段、实际停稳、复算安全或独立复测错配')
    car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=seal['end_ns'],sealed_wall=seal['wall'],
               supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)


def tail_recovery(d,ticket,logs,receipt,summary,car,record):
    """按原始停派、补封及独立重算的顺序核对 4246，不能把旁证算成实跑通过。"""
    proof=receipt['recovery']
    seal=read(d/'verified/seal-4246.json')
    begin=read(d/'verified/seal-start-4246.json')
    elapsed=seal['end_ns']-begin['ns']
    repair=read(EVIDENCE/'repair-4246.json')
    safety=read(EVIDENCE/'safety-4246.json')
    trace=read(EVIDENCE/'wait-count-4246.json')
    q=read(d/'next-stage.json')
    check(proof==summary['recovery'] and len(receipt['records'])==515 and car['kind']=='retest'
          and car['slot']==proof['slot']==4246 and car['frames']==3648
          and car['token']==proof['original']==repair['original']==begin['token']=='bc7282eaf8ea44ea94f7cbdbc81aaea8'
          and car['algorithm']==car['platform']=='证据不足'
          and [v['event'] for v in logs[-4:]]==['开始','回读','归档对账','异常']
          and '等待分支缺少对应消息' in logs[-1]['error'] and ticket['boot']['id']==begin['boot']
          and summary['pause_request']==read(d/'pause-request.json')
          and car['sealed_ns']<summary['pause_request']['ns']<logs[-1]['ns']<begin['ns']<seal['end_ns']
          and car['elapsed_ns']==proof['active_ns']==247318593467
          and proof['supplement_ns']==elapsed==9671151973 and abs((seal['wall']-begin['wall'])*1e9-elapsed)<1e7
          and begin==seal['begin'] and proof['raw']==begin['raw']=='c61bef71de49d18df4b0ddc5db9482b6536312ae143ce7569fbfc139c7585dec'
          and proof['inputs']==seal['inputs']=='d254cc66d04c4d842a747603e52b934170478dab81c8556e617cd324005970cb' and seal['archive']==record['archive_digest']
          and proof['seal']==digest(seal)=='fd9b257fb13689bbc4af58b153c4dea6d1ff95ce5f26125ea160b5bcf9d6d292',
          '4246 原始等待异常、补封时序或归档来源不符')
    w=trace['details']['waiting']
    check(proof['trace']==repair['trace']==digest(trace)=='55afe8bb22af664ed12c2ba1fe613292bca17ce1795627aafc395cef13db759b'
          and [g['calls'] for g in w['groups']]==[350,1069]
          and w['calls']==1401 and w['intervals_ms']['0']==4 and w['stopped'][0]['calls']==1392
          and digest(w['after_frame'])=='addbbbaa3bb58105dc1664cca8095367ccb876066e18495223740b03aa5a1ffb'
          and w['after_frame']['after_calls']==18 and w['after_frame']['offset']==5342811
          and trace['frames']['stopped']==41000 and 'resume' not in trace['frames']
          and proof['safety']==repair['safety']==digest(safety)=='f2c7cf7a58d66eafd37f2f26605333a1a2b9d0e8e5e5027bcb63dd311d941bfa'
          and safety['minimum']==trace['sweep']['minimum'] and safety['intervals']==3647
          and not safety['violations'] and not safety['unresolved'] and not safety['rejected_in_motion_ms']
          and proof['repair']==digest(repair)=='5eed952ffd2225d8c76c28fa2925b34620092f800825ef78ee5d4044892e40d1'
          and proof['position']==repair['original_digest']==digest(read(d/'verified/position-4246.json'))
          and q['next']==q['full_plan_next']==proof['retry']==repair['retry_slot']==4247
          and receipt['next_stage_digest']==digest(q) and ticket['stage_index']==q['stage_index']==2
          and ticket['queue'][0]==ticket['wait_retry']==4245 and q['queue']==[4247,*ticket['queue'][1:]]
          and [(e['slot'],e['retry']) for e in logs if e['event']=='复核后复测']==[(4245,4246)]
          and read(EVIDENCE/'safety-4245.json')['rejected_in_motion_ms']==[20400,20450,20500,20550]
          and len(q['pending_originals'])==len(q['available_originals'])==35 and not q['new_rechecks'],
          '4246 等待分段、实际停稳、复算安全或独立复测错配')
    car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=seal['end_ns'],sealed_wall=seal['wall'],
               supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)


def validation_for(d, ticket, logs, previous, parent):
    """先分离已核实的第三票异常。旧正常单车票和新实装票保留各自门槛。"""
    offset = previous-order_retry.PRIOR_RECORDS
    if d.name==terminal_retry.SOURCE:
        check(offset==2 and ticket['source']==terminal_retry.PREVIOUS,'4259 停派来源或前序数量不符')
        order_retry.validation_limit(ticket,offset)
        return None,None
    if ticket['source']==order_retry.SOURCE or 0<=offset<len(order_retry.VALIDATION):
        check(offset!=2,'4259 已有唯一异常来源，不能改为其他副本的正常第三票')
        return order_retry,order_retry.validation_log(ticket,logs,offset)
    if previous>=terminal_retry.PRIOR_RECORDS or ticket['source']==terminal_retry.SOURCE:
        prior = read(EVIDENCE/f'checkpoint-{parent}.json')
        check(len(prior['records'])==previous,'4259 后票据与实际前序数量不符')
        if prior.get('interruptions'):
            # 旧三车凭证与当时部署绑定。新的 LP 部署只允许从中断的唯一关闭点进入。
            import representative_interruption as inc
            cases=inc.check_list(prior,expected=True)
            for case in cases:
                anchor=read(EVIDENCE/f'checkpoint-R1-{case.SOURCE}.json')
                slots={v['slot'] for v in anchor['records']}
                check(len(anchor['records'])==case.RECORDS and anchor['records']==[
                      r for r in prior['records'] if r['slot'] in slots]
                      and anchor['interruptions']==prior['interruptions'][:case.NUMBER],'LP 旧档或中断漂移')
                if case is inc.FIRST:
                    terminal_retry.check_prior_reviews(unique(anchor['records'],'slot'),3,anchor['implementation'])
            case=cases[-1]
            if prior['source']==case.SOURCE:
                check(ticket['next']==ticket['lp_retry']==case.RETRY and ticket['pause_after']==1
                      and ticket['transition']==digest(read(EVIDENCE/f'migration-R1-{case.SOURCE}.json'))
                      and (case is inc.FIRST or ticket['lp_release']==inc.FIRST.require_vehicle_release(prior)),
                      '首次 LP 补测未独立准入')
            else:
                check(ticket['lp_release']==inc.require_vehicle_release(prior)
                      and ticket['implementation']==prior['implementation'],'缺少独立车辆复核或跨版本')
            return None,None
        offset = terminal_retry.validation_offset(prior,ticket)
        if offset is not None:
            return terminal_retry,terminal_retry.validation_log(ticket,logs,offset)
    return None,None


def capture(d, receipt, previous, initial_source):
    ticket, deploy, watch = (read(d / name) for name in ('prepare', 'deployment.json', 'watch.json'))
    summary = read(d / 'summary.json')
    check(ticket == deploy['ticket'] == read(d / 'dispatch') and ticket['source'] == receipt['previous']
          and digest(ticket) == watch['ticket'] == receipt['representative']['ticket']
          and sorted(watch['alive']) == ['audit', 'native', 'post', 'pressure']
          and deploy['verified'] == previous and d.name == ticket['out'] == receipt['source']
          and read(d / 'before.json') == read(d / 'after.json') and not read(d / 'after.json')['services']
          and not receipt['pending_attempts'] and receipt['before_after_equal'], f'{d.name} 准入或关闭不符')
    raw_log = (d / 'progress.jsonl').read_bytes()
    parent = '103' if ticket['source'] == initial_source else 'R1-' + ticket['source']
    check(ticket['tag'] == parent and ticket['checkpoint'] == sha(
          (EVIDENCE / f'checkpoint-{parent}.json').read_bytes())
          and sha(raw_log) == receipt['sha256']['progress.jsonl'], f'{d.name} 来源断点或进度日志变化')
    logs = [json.loads(raw) for raw in raw_log.splitlines()]
    validator,validation = validation_for(d,ticket,logs,previous,parent)
    def events(tag):
        return [v for v in logs if v['event'] == tag]
    from writer_timing import delays
    waits = delays(logs)
    reviewed = writer_reviews(d,ticket,logs)
    checks, stopped = dispatch_checks(logs, summary, receipt)
    starts, ends, seals = map(events, ['开始', '回读', '归档对账'])
    if (stopped and stopped.get('review_exit') and stopped['reason']=='收到暂停'
            and not (d/'pause-request.json').exists()):
        check((d/'pause').is_file() and not (d/'pause').is_symlink()
              and summary['pause_request']==dict(origin='外部暂停文件，来源未记录'), '外部暂停证据不符')
    elif stopped:
        request=read(d/'pause-request.json')
        check(request==summary['pause_request'] and (request['origin']==stopped['reason']
              or stopped.get('interrupted') and request['origin']=='本机服务异常'
              or stopped.get('review_exit') and stopped['reason']=='收到暂停')
              and stopped['at_ns']<=request['ns']<=logs[-1]['ns'], '写盘停派请求与关闭不符')
    dispatched=list(starts)
    interruptions=[]
    from representative_interruption import CASES,check_list
    if d.name in CASES:
        inc=CASES[d.name]
        from representative_budget import history
        check_list(receipt,expected=True)
        used,recovery=inc.account(d,ticket,history(d.parent/'Q28-R1-budget.jsonl',True),logs,closing=False)
        check(used==inc.USED_NS and recovery==receipt['recovery']==summary['recovery']
              and len(checks)==len(starts)==len(ends)==len(seals)==len(inc.ORDER)
              and previous==inc.RECORDS-len(inc.ORDER)+1 and summary['interrupted']==1
              and summary['sealed']==len(inc.ORDER)-1 and summary['next']==inc.RETRY
              and summary['reason']==inc.REASON and summary['pause_request']==read(d/'pause-request.json')
              and [v['slot'] for v in starts]==list(inc.ORDER) and starts[-1]['cid'] in ticket['scope']
              and not stopped,'中断丢失或冒充已完成档案')
        start,end,bill,drive=starts.pop(),ends.pop(),seals.pop(),checks.pop()
        check(drive['ns']<start['ns']<end['ns']<bill['ns'] and (not seals or seals[-1]['ns']<start['ns'])
              and start['rep']==inc.repetition and start['cid']==inc.CID
              and start['token']==end['token']==inc.TOKEN and bill['ns']-start['ns']==inc.ACTIVE_NS,
              '中断发车或计时顺序错配')
        if not seals:
            prior=read(EVIDENCE / f'checkpoint-{parent}.json')
            budget,=events('派发预算')
            check(inc.PARENT and not starts and not events('启动前取消')
                  and len(dispatched)==1 and not events('前车复核完成') and not events('等待前车复核')
                  and receipt['records']==prior['records'] and receipt['repair_links']==prior['repair_links']+
                      [dict(original=inc.PARENT,retry=inc.SLOT)]
                  and budget['slot']==ticket['next']==inc.SLOT and ticket['pause_after']==1
                  and logs[0]['event']=='复核准入' and logs[0]['ns']<budget['ns']<drive['ns']
                  and logs[-1]['event']=='异常' and bill['ns']<logs[-1]['ns'],
                  '只有一次补测中断的段缺少发车、预算或关联')
        interruptions.append(dict(slot=inc.SLOT,kind=inc.KIND,token=inc.TOKEN,start_ns=start['ns'],
            read_ns=end['ns'],account_ns=bill['ns'],elapsed_ns=inc.ACTIVE_NS,start_wall=start['wall'],
            account_wall=bill['wall'],platform=end['platform'],algorithm=end['algorithm'],frames=inc.FRAMES,
            audit=end['audit'],write_ms=drive['max_ms'],proof=inc.PROOF,
            pressure=monitor(d,'pressure',start,end),native=monitor(d,'native-waits',start,end)))
    rows = unique([r for r in receipt['records'] if r['source'] == d.name], 'slot')
    empty = None
    if not dispatched:
        prior=read(EVIDENCE / f'checkpoint-{parent}.json')
        held=events('写盘超限待复核')[0] if reviewed else None
        check(stopped and ticket['next']==stopped['slot'] and receipt['records']==prior['records']
              and empty_repairs(d,ticket,prior,receipt,held)
              and empty_bindings(d,ticket,prior,receipt,events('原场景重开'),held)
              and not events('启动前取消') and not events('异常') and
              logs[0]['event']=='复核准入' and logs[0]['ns']<logs[-1]['ns']
              and logs[0]['wall']<=logs[-1]['wall'], f'{d.name} 首车前停派与历史实际记录不符')
        empty = dict(start_ns=logs[0]['ns'],start_wall=logs[0]['wall'],sealed_ns=logs[-1]['ns'],
                     sealed_wall=logs[-1]['wall'])
    check(len(rows) == len(starts) == len(checks) == len(ends) == len(seals) == summary['sealed']
          and len(receipt['records']) == previous + len(starts) and len(events('预检通过')) == 1
          and (empty or (events('预检通过')[0]['ns'] < dispatched[0]['ns'] and ticket['next'] == dispatched[0]['slot']))
          and all(seal['ns'] < nxt['ns'] for seal, nxt in zip(seals, starts[1:])), f'{d.name} 单车次序')
    authorized = {e['entry']['frozen_cid'] for e in events('专项重开') + events('原场景重开')}
    if 'stage_index' in ticket:
        check(all(e['cid'] in authorized and e['cid'] in ticket['scope'] for e in dispatched)
              and set(ticket['reopen']) == {e['entry']['frozen_cid'] for e in events('专项重开')},
              f'{d.name} 派发条件与重开清单不符')
    cars = [validate_car(d, drive, start, end, seal, rows[start['slot']])
            for drive, start, end, seal in zip(checks, starts, ends, seals)]
    boot = ticket.get('boot')
    if d.name=='s-q11-odu3az9p':
        car,=cars
        extra=read(d/'verified/seal-652.json')
        proof=receipt['recovery']
        begin=read(d/'verified/seal-start-652.json')
        elapsed=extra['end_ns']-begin['ns']
        check(logs[-1]['event']=='异常' and '控制与实测速度不符' in logs[-1]['error']
              and proof==summary['recovery'] and proof['slot']==car['slot']==652
              and car['platform']==car['algorithm']=='证据不足'
              and car['token']==proof['original']==begin['token'] and begin==extra['begin']
              and digest(extra)==proof['seal']=='05920042b9d32457fbe581c91ba7120a2f515a0d1236e70c45a11965ed407377'
              and digest(read(EVIDENCE/'motion-652.json'))==proof['trace']
              and extra['archive']==rows[652]['archive_digest']
              and proof['active_ns']==car['elapsed_ns'] and proof['supplement_ns']==elapsed
              and car['sealed_ns']<begin['ns']<extra['end_ns']
              and abs((extra['wall']-begin['wall'])*1e9-elapsed)<1e7,'652 原件或独立补封用时不符')
        boot = dict(id=begin['boot'])
        car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=extra['end_ns'],sealed_wall=extra['wall'],
                   supplement_ns=elapsed,elapsed_ns=car['elapsed_ns']+elapsed)
    else:
        if d.name=='s-q11-yo2qfkhd':
            proof=receipt['recovery']
            lease=read(EVIDENCE/'lease-review-973.json')
            tail=lease['review']['intervals'][-1]
            check(proof==summary['recovery'] and proof['slot']==973 and proof['retry']==summary['next']==4121
                  and proof['original']==cars[-1]['token']==lease['original']
                  and cars[-1]['platform']==cars[-1]['algorithm']=='证据不足'
                  and proof['terminal_recovered'] is lease['review']['terminal_recovered'] is False
                  and tail['after'] is None and len(tail['frames'])==58 and all(f['speed']==0 for f in tail['frames'])
                  and proof['lease']==digest(lease)=='0bc855bac96a389035537dd576690577eb58693df07424f90f44f7574f8b0d3d'
                  and proof['safety']==digest(read(EVIDENCE/'safety-973.json'))
                  and proof['repair']==digest(read(EVIDENCE/'repair-973.json'))
                  and proof['position']==digest(read(d/'verified/position-973.json'))
                  and proof['incident_ns']==events('拒控留档')[0]['ns']-cars[-1]['sealed_ns']==106137465161
                  and proof['active_ns']==events('拒控留档')[0]['ns']-cars[-1]['start_ns']==1035828287597,
                  '973 独立拒控、补测或计时不符')
        elif d.name=='s-q11-_05zkq36':
            proof=receipt['recovery']
            lease=read(EVIDENCE/'lease-review-1562.json')
            span,=lease['review']['intervals']
            hold,=events('拒控留档')
            repair=read(EVIDENCE/'repair-1562.json')
            check(proof==summary['recovery'] and proof['slot']==hold['slot']==1562
                  and proof['retry']==summary['next']==repair['retry_slot']==4156
                  and proof['original']==cars[-1]['token']==lease['original']==repair['original']
                  and cars[-1]['platform']==cars[-1]['algorithm']=='证据不足'
                  and proof['terminal_recovered'] is lease['review']['terminal_recovered'] is True
                  and span['before']==dict(ms=5200,sequence=93) and span['after']==dict(ms=5400,sequence=107)
                  and [f['ms'] for f in span['frames']]==[5250,5300,5350] and span['frames'][-1]['speed']==0
                  and max(span['wall_intervals_ms'])==763.816703 and lease['review']['over_500']==1
                  and logs[-8]['head']=='964ac78fd8a45296ef2fc0375e13c9020296da23afe306f3f301cac9c8c9cd08'
                  and proof['lease']==digest(lease)=='d66784376927d5090123e07d970cdbb97f281c04e3d97a7c3293801cf9bd117a'
                  and proof['safety']==digest(read(EVIDENCE/'safety-1562.json'))==
                      '8545ed658d4e0e0ab0588f4f923a55a4f4c4d42e72ff23940273b235e08b03a6'
                  and proof['repair']==digest(repair)=='9d56fa30fd98ece9d7419c2076a075f94f54a93b67edd89c3f2f24820b73ef2b'
                  and proof['position']==digest(read(d/'verified/position-1562.json'))==hold['digest']
                  and proof['incident_ns']==hold['ns']-cars[-1]['sealed_ns']==46732666262
                  and proof['active_ns']==hold['ns']-cars[-1]['start_ns']==264634587099,
                  '1562 独立拒控、恢复、关联复测或计时不符')
        elif d.name=='s-q11-kkgwuo1_':
            proof=receipt['recovery']
            lease=read(EVIDENCE/'lease-review-1837.json')
            safety=read(EVIDENCE/'safety-1837.json')
            repair=read(EVIDENCE/'repair-1837.json')
            span,=lease['review']['intervals']
            hold,=events('拒控留档')
            check(proof==summary['recovery'] and proof['slot']==hold['slot']==1837
                  and proof['retry']==summary['next']==repair['retry_slot']==4165
                  and proof['original']==cars[-1]['token']==lease['original']==repair['original']==safety['token']
                  and cars[-1]['platform']==cars[-1]['algorithm']=='证据不足'
                  and proof['terminal_recovered'] is lease['review']['terminal_recovered'] is True
                  and span['before']==dict(ms=26700,sequence=527) and span['after']==dict(ms=26950,sequence=560)
                  and [f['ms'] for f in span['frames']]==[26750,26800,26850,26900] and span['frames'][-1]['speed']==0
                  and max(span['wall_intervals_ms'])==1571.310702 and lease['review']['over_500']==1
                  and safety['rejected_in_motion_ms']==[26750,26800,26850] and not safety['violations']
                  and not safety['unresolved'] and safety['minimum']['object_3221225494']['lower_m']>=5
                  and logs[-8]['head']=='cd610a7e3ca7a76c7d380b4e0daf0e1669058e19bd933aa13a6f7460dff4854a'
                  and proof['lease']==digest(lease)=='e3d9fb46b10f51240b526e6f5904de07bc5dfe5bbaf4e786fc93b0565b635f41'
                  and proof['safety']==digest(safety)=='6c94158171d08edf1ee9606a203948c324aefc997c827305a0e952a61550057c'
                  and proof['repair']==digest(repair)=='15ce8d59ca96d0a159140717df477b4c47d0ff65615b4dfad71cd70a7f78d443'
                  and proof['position']==digest(read(d/'verified/position-1837.json'))==hold['digest']
                  and proof['incident_ns']==hold['ns']-cars[-1]['sealed_ns']==10724073071
                  and proof['active_ns']==hold['ns']-cars[-1]['start_ns']==117275543292,
                  '1837 动态交通拒控、恢复、关联复测或计时不符')
        elif d.name=='s-q11-9ptpqmuf':
            proof=receipt['recovery']
            lease=read(EVIDENCE/'lease-review-4171.json')
            gaps=read(EVIDENCE/'lease-gaps-4171.json')
            safety=read(EVIDENCE/'safety-4171.json')
            repair=read(EVIDENCE/'repair-4171.json')
            span,=lease['review']['intervals']
            hold,=events('拒控留档')
            idle,active=gaps['gaps']
            check(proof==summary['recovery'] and proof['slot']==hold['slot']==4171
                  and proof['retry']==summary['next']==repair['retry_slot']==4173
                  and proof['original']==cars[-1]['token']==lease['original']==repair['original']==safety['token']
                  and cars[-1]['kind']=='diagnostic' and logs[-6]['rep']==6
                  and cars[-1]['platform']==cars[-1]['algorithm']=='证据不足'
                  and proof['terminal_recovered'] is lease['review']['terminal_recovered'] is True
                  and span['before']==dict(ms=65550,sequence=1300) and span['after']==dict(ms=65750,sequence=1330)
                  and [f['ms'] for f in span['frames']]==[65600,65650,65700]
                  and [f['speed'] for f in span['frames'][1:]]==[0,0] and span['frames'][0]['speed']>.05
                  and lease['review']['over_500']==2 and gaps==repair['grant_gaps']
                  and idle['elapsed_ns']==501405529 and not idle['before']['enabled'] and not idle['after']['enabled']
                  and all(not r['accepted'] and r['speed']==0 and r['brake']==1 for r in idle['steps'])
                  and max(span['wall_intervals_ms'])==active['elapsed_ns']/1e6==1685.124449
                  and active['before']['enabled'] and active['after']['enabled']
                  and safety['rejected_in_motion_ms']==[65600] and not safety['violations']
                  and not safety['unresolved'] and safety['minimum']['object_3221225494']['lower_m']>=5
                  and logs[-8]['head']=='9bad7b14ea9db20690f12d2fba839c1fe01ad0e6f1817ccf15bb1007b3433b3f'
                  and proof['lease']==gaps['lease']==digest(lease)=='6e6aaa83466df64e49d1c3a117fadce0ce69d49eb61c646d1353c8fea2312c9a'
                  and proof['safety']==digest(safety)=='b0429fcf16733a222c83bfdb6cad9142e0da38633f92c6a04512c8e7c042304d'
                  and proof['repair']==digest(repair)=='b44a3769cdf48462411b417dd4814d15855a4ae82a7878a3db390b1c61480027'
                  and proof['position']==digest(read(d/'verified/position-4171.json'))==hold['digest']
                  and proof['incident_ns']==hold['ns']-cars[-1]['sealed_ns']==10574460045
                  and proof['active_ns']==hold['ns']-cars[-1]['start_ns']==122121961782,
                  '4171 诊断拒控、授权时序、关联复测或计时不符')
        elif d.name=='s-q11-kq7um376':
            proof=receipt['recovery']
            repair=read(EVIDENCE/'repair-2740.json')
            lease=read(EVIDENCE/'lease-review-2740.json')
            controls=read(EVIDENCE/'lease-controls-2740.json')
            gaps=read(EVIDENCE/'lease-gaps-2740.json')
            safety=read(EVIDENCE/'safety-2740.json')
            first,last=controls['intervals']
            earlier,hold=events('拒控留档')
            parent,=[r for r in cars if r['slot']==2196]
            retry,=[r for r in cars if r['slot']==4181]
            action,=events('复核后复测')
            check(earlier['slot']==action['slot']==2196 and action['retry']==4181
                  and retry['kind']=='retest' and retry['platform']=='通过'
                  and earlier['ns']-parent['start_ns']==246201585475
                  and earlier['ns']-parent['sealed_ns']==34276535738
                  and earlier['ns']<action['ns']<retry['start_ns'] and
                  read(EVIDENCE/'safety-2196.json')['rejected_in_motion_ms']==[21900,21950,22000,22050],
                  '2196 与 4181 的关联、安全或计时不符')
            check(proof==summary['recovery'] and proof['slot']==hold['slot']==2740
                  and proof['retry']==summary['next']==repair['retry_slot']==4182
                  and proof['original']==cars[-1]['token']==lease['original']==repair['original']==safety['token']
                  and cars[-1]['kind']=='original' and cars[-1]['platform']==cars[-1]['algorithm']=='证据不足'
                  and proof['terminal_recovered'] is lease['review']['terminal_recovered'] is True
                  and gaps==repair['grant_gaps'] and controls==repair['applied_controls']
                  and [v['elapsed_ns'] for v in gaps['gaps']]==[979028940,1713335927]
                  and [s['ms'] for s in first['steps']]==list(range(65050,65301,50))
                  and [s['ms'] for s in last['steps']]==list(range(68400,68601,50))
                  and 0<first['steps'][-2]['speed']<.05 and first['steps'][-1]['speed']==0
                  and first['steps'][-1]['status'] is None and last['displacement_m']==0
                  and [item['first_drive']['sequence'] for item in (first,last)]==[2135,2270]
                  and controls['accepted']==1744 and len(controls['missing'])==30
                  and safety['rejected_in_motion_ms']==[65100,65150,65200] and not safety['violations']
                  and not safety['unresolved'] and safety['minimum']['object_3221225473']['lower_m']>15
                  and logs[-8]['head']=='4a34de48a8fbf68ed1726ed6910a9c229f0b3d20d49bd1a2386380e197873461'
                  and proof['lease']==controls['lease']==gaps['lease']==digest(lease)==
                      '8edcbc497d67473612bc6e11a80b21048c6c2523806fe1b85c21e2bb60867dec'
                  and proof['safety']==digest(safety)=='a8c06f7fbc52237d0be756bd443d4fa3acd37d0a68e36fad53b0db9d7e522e8b'
                  and proof['repair']==digest(repair)=='d2ce57e8bf200db2e1889b46290f2806e1a8596f02df132884d86730f38777d9'
                  and proof['position']==digest(read(d/'verified/position-2740.json'))==hold['digest']
                  and proof['incident_ns']==hold['ns']-cars[-1]['sealed_ns']==26369445043
                  and proof['active_ns']==hold['ns']-cars[-1]['start_ns']==249576423920,
                  '2740 两段拒控、授权时序、独立补测或计时不符')
        elif d.name=='s-q11-pqel1gul':
            proof=receipt['recovery']
            lease=read(EVIDENCE/'lease-review-4184.json')
            repair=read(EVIDENCE/'repair-4184.json')
            controls=read(EVIDENCE/'lease-controls-4184.json')
            gaps=read(EVIDENCE/'lease-gaps-4184.json')
            safety=read(EVIDENCE/'safety-4184.json')
            forecast=read(EVIDENCE/'capacity-recovery-210.json')
            record=forecast['record']
            data=record['data']
            first,second,hold=events('拒控留档')
            span,=lease['review']['intervals']
            act,=controls['intervals']
            check([(e['slot'],e['retry']) for e in events('复核后复测')]==[(4182,4183),(2741,4184)]
                  and [(e['slot'],e['root'],e['depth']) for e in (first,second,hold)]==
                      [(4182,2740,1),(2741,2741,0),(4184,2741,1)]
                  and [(r['kind'],r['platform'],r['algorithm']) for r in cars]==[
                      ('retest','证据不足','证据不足'),('retest','通过','未触发'),
                      ('original','证据不足','证据不足'),('retest','证据不足','证据不足')]
                  and receipt['repair_links'][-2:]==[dict(original=4182,retry=4183),dict(original=2741,retry=4184)]
                  and digest(read(EVIDENCE/'safety-4182.json'))=='7ceaa923f6d3e030a35f6969bb85fcb92c15e248072255e7d44ec5511744a42d'
                  and digest(read(EVIDENCE/'safety-2741.json'))=='66b7d274fe495d610835959ef13c5f3a4babf7a100feb0a8752a63bfc1c87ca6',
                  '切入两条补测链或前车安全凭证变化')
            check(proof==summary['recovery'] and proof['slot']==hold['slot']==4184
                  and proof['retry']==summary['next']==repair['retry_slot']==4185 and logs[-6]['rep']==3
                  and proof['original']==cars[-1]['token']==lease['original']==repair['original']==safety['token']
                  and proof['terminal_recovered'] is lease['review']['terminal_recovered'] is True
                  and gaps==repair['grant_gaps'] and controls==repair['applied_controls']
                  and [v['elapsed_ns'] for v in gaps['gaps']]==[514908958,1416069500]
                  and [v['ms'] for v in span['frames']]==[46200,46250,46300,46350]
                  and all(v['speed']==0 and v['confirming_renewal'] for v in span['frames'][2:])
                  and act['first_drive']['sequence']==1487 and act['first_drive']['status']['reason']=='tracking'
                  and safety['rejected_in_motion_ms']==[46200,46250] and not safety['violations']
                  and not safety['unresolved'] and safety['minimum']['object_3221225473']['lower_m']>=15
                  and proof['lease']==digest(lease)==gaps['lease']==controls['lease']
                  and proof['safety']==digest(safety)=='c12a664dfbe79c57aac9fc8dad63790fbb736868366fa4e76bf18c891da5d428'
                  and proof['repair']==digest(repair)=='c18e844437b450b8811a0e8460268be86e9bc00add219c33c62d189af3d48d2f'
                  and proof['position']==digest(read(d/'verified/position-4184.json'))==hold['digest']
                  and proof['incident_ns']==hold['ns']-cars[-1]['sealed_ns']==26863799380
                  and proof['active_ns']==hold['ns']-cars[-1]['start_ns']==230356472034,
                  '4184 授权超时、静止确认或恢复凭据不符')
            check(not events('容量预测') and forecast['closed_log']==digest(logs)
                  and proof['forecast_210']==digest(forecast)=='ab561f3abc2d82fb338ddd17daa89e0150a7474574b446f0555c7f3a86eee843'
                  and forecast['original_head']==logs[-8]['head']==data['previous']
                  and digest(data)==record['hash']==forecast['head'] and data['slot']==4184
                  and data['completed']==210 and data['wall_ns']>logs[-1]['wall']*1e9
                  and data['point']=='每十次' and data['used_ns']==summary['budget']['used_ns']==54659084066582,
                  '4184 容量补算错位或计时改变')
        elif d.name=='s-q11-x972ftk0':
            proof=receipt['recovery']
            lease=read(EVIDENCE/'lease-review-3501.json')
            repair=read(EVIDENCE/'repair-3501.json')
            controls=read(EVIDENCE/'lease-controls-3501.json')
            gaps=read(EVIDENCE/'lease-gaps-3501.json')
            safety=read(EVIDENCE/'safety-3501.json')
            hold,=events('拒控留档')
            car,=cars
            q=read(d/'next-stage.json')
            check(proof==summary['recovery'] and proof['slot']==hold['slot']==car['slot']==3501
                  and proof['retry']==summary['next']==q['next']==q['full_plan_next']==repair['retry_slot']==4227
                  and q['stage_index']==ticket['stage_index']==2 and q['queue']==[4227,*ticket['queue'][1:],*range(4220,4227)]
                  and len(q['pending_originals'])==len(q['available_originals'])==45 and not events('复核后复测')
                  and proof['original']==car['token']==lease['original']==repair['original']==controls['token']
                  and car['platform']==car['algorithm']=='证据不足' and car['kind']=='original'
                  and proof['terminal_recovered'] and lease['review']['terminal_recovered']
                  and [g['elapsed_ns'] for g in gaps['gaps']]==[2694690531,6565870067]
                  and [(i['first_drive']['sequence'],i['first_drive']['status']['reason']) for i in controls['intervals']]
                      ==[(1674,'tracking'),(1853,'tracking')] and not controls['missing']
                  and 0<controls['intervals'][0]['displacement_m']<.020 and not controls['intervals'][1]['displacement_m']
                  and safety['rejected_in_motion_ms']==[81600] and not safety['unresolved'] and not safety['violations']
                  and safety['minimum']['wall_dock_0']['lower_m']>.39999999 and safety['intervals']==3646
                  and proof['lease']==digest(lease)==gaps['lease']==controls['lease']=='3387b367becd9f3443dd427f312a8fd5276d2d352008797cb31a4265fdc4ef3f'
                  and repair['applied_controls']==controls and repair['grant_gaps']==gaps
                  and proof['safety']==digest(safety)=='639aa68ca8da3ae2fff970b234bb2b010196821fcb95fa44ab95d12febde4521'
                  and proof['repair']==digest(repair)=='2eea67614c28ef5e2a2e84e9c8cfa7bd89e213ffbf10f1800cca72b6dea45845'
                  and proof['position']==digest(read(d/'verified/position-3501.json'))==hold['digest']=='4abc633719f724d393fd95752c47611e3363f20159bd9eacacf643a75ae5be94'
                  and proof['incident_ns']==hold['ns']-car['sealed_ns']==18274853675
                  and proof['active_ns']==hold['ns']-car['start_ns']==226882312220,
                  '3501 拒控、制动、安全间距、已登记诊断或同条件补测错位')
        elif d.name=='s-q11-lx78f4s3':
            proof=receipt['recovery']
            lease=read(EVIDENCE/'lease-review-3518.json')
            repair=read(EVIDENCE/'repair-3518.json')
            controls=read(EVIDENCE/'lease-controls-3518.json')
            gaps=read(EVIDENCE/'lease-gaps-3518.json')
            safety=read(EVIDENCE/'safety-3518.json')
            hold,=events('拒控留档')
            car=cars[-1]
            q=read(d/'next-stage.json')
            active,still=controls['intervals']
            check(proof==summary['recovery'] and proof['slot']==hold['slot']==car['slot']==3518
                  and proof['retry']==summary['next']==q['next']==q['full_plan_next']==repair['retry_slot']==4228
                  and ticket['lease_retry']==ticket['next']==4227 and [v['slot'] for v in reviewed]==[4225,3517]
                  and receipt['repair_links'][-1]==dict(original=3501,retry=4227) and not events('复核后复测')
                  and all(c['platform']=='通过' and c['algorithm']=='失败' for c in cars[:-1])
                  and q['stage_index']==ticket['stage_index']==2 and q['queue']==[4228,*ticket['queue'][3:-7]]
                  and q['queue'][1]==3519 and len(q['pending_originals'])==len(q['available_originals'])==43
                  and proof['original']==car['token']==lease['original']==repair['original']==controls['token']
                  and car['platform']==car['algorithm']=='证据不足' and car['kind']=='original'
                  and proof['terminal_recovered'] and lease['review']['terminal_recovered']
                  and [g['elapsed_ns'] for g in gaps['gaps']]==[2629535857,4934434235]
                  and active['first_drive']['sequence']==727 and active['first_drive']['status']['at']==34600
                  and active['first_drive']['status']['reason']=='tracking' and not controls['missing']
                  and 0<active['displacement_m']<.025 and not still['displacement_m'] and still['first_drive'] is None
                  and repair['terminal_hold']==dict(count=658,start=149450,end=182300,all_accepted_brake=True,
                        digest='e3bf64e5199d6837e3a9b9c7ca15e70227e4f99dbd22111a9dc617c038a03982')
                  and safety['rejected_in_motion_ms']==[34300,34350] and not safety['unresolved'] and not safety['violations']
                  and safety['minimum']['wall_dock_0']['lower_m']>.39999999 and safety['intervals']==3646
                  and proof['lease']==digest(lease)==gaps['lease']==controls['lease']=='8d81cc7c059b504867b1b218ede397fc475f73b85243a08d3efbd87e95365d01'
                  and repair['applied_controls']==controls and repair['grant_gaps']==gaps
                  and proof['safety']==digest(safety)=='6ed474fa130aa6ba2034a09173c65f63e586e5ca159690530142f2a03fd20d5f'
                  and proof['repair']==digest(repair)=='b8c82b57cd5884ac43983a7cf8adbb739a111258d4cb3379b2fd2f3300c25cc3'
                  and proof['position']==digest(read(d/'verified/position-3518.json'))==hold['digest']=='8f9ba0549c09a83ead98c386fb96c6f4ef13764f45a3bc328fa9b6336ee1cf39'
                  and proof['incident_ns']==hold['ns']-car['sealed_ns']==13288230901
                  and proof['active_ns']==hold['ns']-car['start_ns']==213895874102,
                  '3518 拒控、恢复接收、结尾制动或前次补测有误')
        elif d.name==LD_STOP:
            clock_recovery(d,ticket,logs,receipt,summary,cars[-1],rows[4238])
        elif d.name==WAIT_STOP:
            wait_recovery(d,ticket,logs,receipt,summary,cars[-1],rows[3682])
        elif d.name==TAIL_STOP:
            tail_recovery(d,ticket,logs,receipt,summary,cars[-1],rows[4246])
        elif d.name==missing.SOURCE:
            missing.inspect(d,ticket,logs,receipt,summary,cars,rows,reviewed)
        elif d.name==retry_wait.SOURCE:
            retry_wait.inspect(d,ticket,logs,receipt,summary,cars,rows,reviewed)
        elif d.name==boundary.SOURCE:
            boundary.inspect(d,ticket,logs,receipt,summary,cars,rows,reviewed)
        elif d.name==order_wait.SOURCE:
            order_wait.inspect(d,ticket,logs,receipt,summary,cars,rows,reviewed)
        elif d.name==order_retry.SOURCE:
            order_retry.inspect(d,ticket,logs,receipt,summary,cars,rows,reviewed)
        elif d.name==terminal_retry.SOURCE:
            terminal_retry.inspect(d,ticket,logs,receipt,summary,cars,rows,reviewed)
        elif interruptions:
            check(len(events('异常'))==1 and not events('拒控留档')
                  and len(events('前车复核完成'))==len(inc.ORDER)-1,'中断前的完整复核未闭合')
        elif d.name==HEARTBEAT_STOP:
            proof=receipt['writer_interruption']
            q=read(d/'next-stage.json')
            check(stopped and stopped.get('interrupted') and len(events('异常'))==1
                  and digest(logs)==proof['log'] and watch['ns']==proof['watch_ns']
                  and read(d/'pause-request.json')['ns']==proof['pause_ns']
                  and [r['slot'] for r in reviewed]==[3382,3384,4213] and reviewed[-1]['interrupted']
                  and [c['slot'] for c in cars]==[3272,3273,3382,4211,3383,3384,4212,4219]
                  and digest(receipt['records'])=='9cd730382c4fdb099d21836482074d70fe35948be1585776e17bc14383985fd7'
                  and len(receipt['records'])==457 and digest(q)==proof['queue']
                  and q['next']==q['full_plan_next']==4213 and q['queue'][-6:]==list(range(4213,4219))
                  and digest(read(HERE/f'writer-{d.name}-recheck.json'))==proof['cold']
                  and [(e['slot'],e['retry']) for e in events('复核后复测')]==[(3382,4211),(4212,4219)],
                  '4213 异常前封存或诊断续派发生变化')
        else:
            check(not events('异常') and 'recovery' not in receipt and 'writer_interruption' not in receipt,
                  '未核对的异常或补封')
        for event in events('拒控留档'):
            car,=[c for c in cars if c['slot']==event['slot']]
            check(event['ns']>car['sealed_ns'] and 'initial_receipt_ns' not in car,'拒控留档顺序不符')
            car.update(initial_receipt_ns=car['sealed_ns'],sealed_ns=event['ns'],sealed_wall=event['wall'],
                       elapsed_ns=event['ns']-car['start_ns'])
    if boot is not None:
        check(str(UUID(boot['id'])) == boot['id'], '无效开机标识')
    check(all(a['sealed_ns'] < b['start_ns'] for a, b in zip(cars, cars[1:])), f'{d.name} 封存时序重叠')
    used = ticket['used_ns'] + sum(c['elapsed_ns'] for c in cars+interruptions)
    check(used == summary['budget']['used_ns'] == receipt['representative']['used_ns']
          and summary['budget']['completed'] == previous + len(cars) + len(receipt.get('interruptions',[])) - 181, f'{d.name} 累计运行不符')
    if validation:
        validation = validator.validation_stop(d,ticket,logs,receipt,summary,cars,validation)
    return dict(source=d.name, previous=receipt['previous'], stage=ticket.get('stage_index', 0), boot=boot,
                **({'validation':validation} if validation else {}),
                independent_reviews=serial_reviews(d,ticket,logs,cars),empty_window=empty,
                **(dict(interruptions=interruptions) if interruptions else {}),
                implementation=receipt['implementation'], admission=receipt['admission'],
                reopened={k: v for k, v in Counter(e['event'] for e in logs).items() if '重开' in k},
                historical=previous, used_ns=used, cars=cars, blocked_before_start=stopped,
                **({'pressure_waits':waits} if waits else {}),
                **({'writer_reviews':reviewed} if reviewed else {}))


def check_order(prior, current):
    """无重启证据时严格沿用单调时钟。跨重启须有两次开机的独立标识及完整时间界限。"""
    end = prior['cars'][-1] if prior['cars'] else prior['empty_window']
    if prior.get('interruptions'):
        last,=prior['interruptions']
        check(not prior['empty_window'] and last['start_ns']<last['account_ns'] and
              (not end or end['sealed_ns']<last['start_ns']),'前车封存与中断重叠')
        end=dict(sealed_ns=last['account_ns'],sealed_wall=last['account_wall'])
    start = current['cars'][0] if current['cars'] else current['empty_window']
    if current.get('interruptions') and not current['cars']:
        check(start is None,'中断发车误列为空段')
        start,=current['interruptions']
        check(start['start_ns']<start['account_ns'],'中断段时间异常')
    old, new = prior['boot'], current['boot']
    check(prior['source'] == current['previous'], '跨段前序不符')
    if old and new and old['id'] != new['id']:
        check(type(new.get('wall')) is int and end['sealed_wall'] < new['wall'] <= start['start_wall'],
              '跨重启封存、开机、起车时序不符')
        return
    check(end['sealed_ns'] < start['start_ns'], '跨段时序重叠')


def audit(source):
    first = read(EVIDENCE / 'checkpoint-103.json')
    previous = len(first['records'])
    chain = []
    while source != first['source']:
        d = source_directory(source)
        check(all(d != old[0] for old in chain), '重复引用关闭副本')
        ck = read(EVIDENCE / f'checkpoint-R1-{d.name}.json')
        chain.append((d, ck))
        source = ck['previous']
    parts, cars = [], []
    for d, ck in reversed(chain):
        part = capture(d, ck, previous, first['source'])
        if parts:
            check_order(parts[-1], part)
        parts.append(part)
        cars.extend(part['cars'])
        previous += len(part['cars'])
    interrupted=[v for p in parts for v in p.get('interruptions',[])]
    launches=cars+interrupted
    check(len(launches)==len(unique(launches,'slot'))==len(unique(launches,'token'))
          and parts[-1]['used_ns']==sum(c['elapsed_ns'] for c in launches),'运行重复或累计时长不符')
    return dict(segments=parts, executed=len(launches), kinds=dict(Counter(c['kind'] for c in launches)),
                **(dict(complete=len(cars),interruptions=interrupted) if interrupted else {}),
                frames=sum(c['frames'] for c in cars), used_seconds=parts[-1]['used_ns']/1e9,
                median_seconds=median(c['elapsed_ns']/1e9 for c in cars),
                longest_write_ms=max(c['write_ms'] for c in cars),
                over_500_ms={str(c['slot']): c['coordinator'] for c in cars if c['coordinator']['above_500_ms']},
                monitoring={k: dict(samples=sum(c[k]['samples'] for c in launches),
                                    max_interval_ms=max(c[k]['max_interval_ms'] for c in launches),
                                    max_initial_ms=max(c[k]['first_ms'] for c in launches),
                                    max_tail_ms=max(c[k]['tail_ms'] for c in launches))
                            for k in ('pressure', 'native')})


if __name__ == '__main__':
    result = audit(sys.argv[1])
    if sys.argv[2:] == ['--save']:
        (HERE / 'acquisition-audit.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print({k: v for k, v in result.items() if k not in ('segments', 'over_500_ms')})
    print('协调器超过 500 ms 的位置', list(result['over_500_ms']))
