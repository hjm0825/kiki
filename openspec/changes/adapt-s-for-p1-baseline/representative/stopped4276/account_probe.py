"""只读核对单车段的实际时间、顺序和中断归属。反例只改内存入参，不生成关段文件。"""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
A=ROOT/'S/runs/s-q11-ociw3bey'
B=ROOT/'S/runs/s-q11-v66j_8rv'
BUDGET=ROOT/'S/runs/Q28-R1-budget.jsonl'
IDS={3943:'b1ce8fcbe04d4344a180e614390b39f0',3945:'48cb581621e84bc8875648d9d2b3d8eb',
     4276:'1203a2c8e4204101a8d750908cf80d2e'}
KIND={3943:'original',3945:'original',4276:'retest'}
ACTIVE={3943:58507296286,3945:45569277928,4276:46197772166}
SIZE={3943:57376768,3945:49729536,4276:52936704}


def read(path):
    return json.loads(path.read_bytes())


def lines(path):
    return [json.loads(s) for s in path.read_bytes().splitlines()]


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def require(ok,why):
    if not ok:
        raise ValueError(why)


def verify(v):
    rows=v['items']
    require([row['slot'] for row in rows]==list(IDS) and
            [row['token'] for row in rows]==list(IDS.values()),'中断缺失、重复、互换或逆序')
    for row in rows:
        n=row['slot']
        require(row['kind']==KIND[n] and row['active_ns']==ACTIVE[n] and row['bytes']==SIZE[n],
                '类别、实耗或字节错配')
    require(v['completed']==561 and v['executed']==v['completed']+len(rows)==564
            and v['started_after_103']==v['executed']-181==383,'实发与完整回放口径混用')
    require(v['active_before']==86553653907298 and v['active_total']==v['active_before']+ACTIVE[4276]
            and v['before_count']+1==v['started_after_103'],'重复或遗漏扣费')
    require(v['allocation']==dict(original=SIZE[3943]+SIZE[3945],retest=SIZE[4276])
            and sum(v['allocation'].values())==sum(row['bytes'] for row in rows),'分类占用重算不守恒')
    require(v['boot'][0]==v['boot'][1] and v['prior_end']<v['precheck']<v['budget']<v['drive']<
            v['start']<v['read']<v['account']<v['halt'] and v['account']-v['start']==ACTIVE[4276],
            '前段与本段事件重叠、乱序或计时不符')
    require(v['starts']==1 and v['sealed']==0 and v['interrupted']==1 and not v['before_dispatch_stop']
            and v['in_scope'] and v['issued_slot']==4276,'已发车的单车中断不能按发车前空段或正常完车计量')


def inspect():
    a=read(HERE/'audit.json')
    chain=read(HERE/'chain.json')
    space=read(HERE/'space.json')
    prior,current=lines(A/'progress.jsonl'),lines(B/'progress.jsonl')
    ticket=read(B/'dispatch')
    head=lines(BUDGET)[-1]
    require(sha(B/'progress.jsonl')==a['work']['log_sha256'] and
            sha(BUDGET)==a['hashes']['S/runs/Q28-R1-budget.jsonl'] and
            head['hash']==a['budget']['dispatch_head']==space['head'] and
            head['data']['point']=='派发前' and head['data']['slot']==4276 and
            head['data']['source']==B.name and not (B/'summary.json').exists(),'预算头或现场变化')
    def only(k):
        event,=[e for e in current if e['event']==k]
        return event
    pre,charge,write,start,end,bill,stop=[only(k) for k in ('预检通过','派发预算','发车写盘检查','开始','回读','归档对账','异常')]
    require(prior[-4]['slot']==3945 and prior[-2]['event']=='归档对账' and prior[-1]['event']=='异常'
            and prior[-2]['ns']-prior[-4]['ns']==ACTIVE[3945] and ticket['source']==A.name
            and start['token']==end['token']==IDS[4276] and charge['slot']==start['slot']==end['slot']==4276
            and write['ok'] and end['audit']=='missing' and bill['result']['warning']
            and not any(e['event']=='前车复核完成' for e in current),'实际派发对象或单车边界不符')
    prices={v['slot']:v for v in head['data']['interruption']['items']}
    require(list(prices)==[3943,3945] and sum(v['bytes'] for v in prices.values())==107106304,
            '前两笔中断已入账明细不符')
    by_number={r['slot']:r for r in chain['history']['bindings']}
    rows=[dict(slot=n,token=by_number[n]['token'],kind=by_number[n]['kind'],
               active_ns=prices[n]['active_ns'] if n in prices else bill['ns']-start['ns'],
               bytes=prices[n]['bytes'] if n in prices else space['interrupted_retest_bytes'][str(n)]) for n in IDS]
    costs=Counter()
    for row in rows:
        costs[row['kind']]+=row['bytes']
    tested=dict(items=rows,completed=chain['history']['complete'],executed=chain['history']['executed'],
                started_after_103=space['observed_starts'],active_before=head['data']['used_ns'],
                active_total=a['budget']['observed_total_ns'],before_count=head['data']['completed'],
                allocation=dict(costs),boot=[read(A/'dispatch')['boot'],ticket['boot']],prior_end=prior[-2]['ns'],
                precheck=pre['ns'],budget=charge['ns'],drive=write['ns'],start=start['ns'],read=end['ns'],
                account=bill['ns'],halt=stop['ns'],starts=len(a['work']['jobs']),sealed=len(a['ledger']['new']),
                interrupted=sum(1 for x in current if x['event']=='异常'),before_dispatch_stop=False,
                in_scope=start['cid'] in ticket['scope'] and start['cid'] in {e['entry']['frozen_cid']
                for e in current if e['event'] in ('原场景重开','专项重开')},issued_slot=ticket['next'])
    verify(tested)
    bad={'omit_original':('items',rows[1:]),'duplicate_retry':('items',rows+[rows[-1]]),
         'reverse':('items',rows[::-1]),'wrong_kind':('items',rows[:2]+[dict(rows[-1],kind='original')]),
         'wrong_token':('items',rows[:2]+[dict(rows[-1],token=IDS[3945])]),
         'wrong_size':('items',rows[:2]+[dict(rows[-1],bytes=SIZE[4276]+1)]),
         'double_charge':('active_total',tested['active_total']+ACTIVE[4276]),
         'charge_previous_again':('active_total',tested['active_total']+ACTIVE[3945]),
         'reclaim':('active_total',tested['active_before']),'complete_retry':('completed',562),
         'attempt_count':('executed',565),'fake_finish':('sealed',1),'skip':('starts',0),
         'wrong_bucket':('allocation',dict(original=sum(SIZE.values()),retest=0)),
         'empty':('before_dispatch_stop',True),'overlap':('prior_end',tested['start']),
         'late_end':('account',tested['account']+1),'no_scope':('in_scope',False),
         'bypass_retry':('issued_slot',3973),'no_receipt':('read',tested['start'])}
    refused={}
    for label,(key,value) in bad.items():
        changed=deepcopy(tested)
        changed[key]=value
        try:
            verify(changed)
        except ValueError as e:
            refused[label]=str(e)
        else:
            raise AssertionError(label)
    require(len(refused)==20,'反例覆盖变化')
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,booking_written=False,
                interruption_only=True,previous_complete_in_same_segment=False,observed=tested,negative=refused,
                total_interrupted_ns=sum(ACTIVE.values()),total_interrupted_bytes=sum(SIZE.values()),
                references={p:sha(HERE/p) for p in ('audit.json','chain.json','space.json')})


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
