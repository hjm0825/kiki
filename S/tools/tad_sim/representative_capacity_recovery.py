"""仅核对 4255 和 4259 各自漏记的十次预测。停服、原件和单实例锁由等待恢复入口先核对。"""
import json
import os
import time

from formal import GIB, digest, require
from representative import EVIDENCE, ROOT, VERSION, read
from representative_budget import CLASSES, LIMIT, append, decision, history, time_record
from representative_guard import HOUR_NS, TIME_APPROVAL, events, time_limit


SOURCE='s-q11-a_2ivsov'
TICKET='eeafd4f1ebdddd25a5ce08aa384c11c602476e00e0ec6030861a71eb5b3f1217'
LOG='fc80b9b92bde67be4703ae2d6563f9cef8a4fffe4e51767fc1c69b4738a6e9a7'
HEAD='0a3d87b8edc43c7af5bb8a6a3b0ae5c50e7ec1e32269f1fe8c48bfde25e16ba1'
TOKEN='326a203508c842e08be6496cc141c085'
BEFORE_NS=78059547218846
ACTIVE_NS=245836965723
FILE='capacity-recovery-340.json'
SCOPE=('第 340 次在等待核验异常后停派。补封和独立复核完成后按实际时间追加容量预测。'
       '原派发预算与异常日志保留，等待及离线复核不计入采集用时。')


def _identity(ticket,log,fault):
    require(ticket['out']==fault.SOURCE==SOURCE and ticket['source']=='s-q11-ja4qo03i'
            and ticket['wait_retry']==ticket['next']==fault.SLOT==4255 and fault.RECORDS==521
            and digest(ticket)==fault.TICKET==TICKET and digest(log)==fault.LOG==LOG
            and fault.TOKEN==TOKEN and fault.HEAD==HEAD and fault.ACTIVE_NS==ACTIVE_NS
            and ticket['used_ns']==fault.BEFORE_NS==BEFORE_NS and time_limit(ticket)==28*HOUR_NS
            and ticket['budget_format']==2 and ticket['stage_index']==2, '第 340 次原始票据、累计时间或停派来源不符')
    require([r['event'] for r in log[-6:]]==['派发预算','发车写盘检查','开始','回读','归档对账','异常']
            and [(r['slot'],r['token']) for r in log if r['event']=='开始']==[(4255,TOKEN)]
            and not any(r['event']=='容量预测' for r in log)
            and log[-6]['head']==HEAD and log[-6]['completed']==339 and log[-6]['slot']==4255
            and log[-2]['ns']-log[-4]['ns']==ACTIVE_NS, '第 340 次原派发、归档顺序或异常末行不符')


def _dispatch(ticket,item):
    data=item['data']
    require(digest(data)==item['hash']==HEAD and data['previous']==ticket['budget']
            and data['point']=='派发前' and data['source']==SOURCE and data['slot']==4255
            and data['completed']==339 and data['used_ns']==BEFORE_NS
            and data['time_approval']==TIME_APPROVAL and data['time_limit_ns']==28*HOUR_NS
            and data['limit']==LIMIT==200*GIB and not data['stop'], '第 340 次原派发预算不符')
    return data


def _total(ticket,log,seal,fault):
    begin=seal['begin']
    require(digest(seal)==fault.SEAL and seal['head']==HEAD and seal['inputs']==fault.INPUTS
            and begin['boot']==ticket['boot']['id'] and begin['token']==TOKEN and begin['raw']==fault.RAW
            and log[-1]['ns']<begin['ns']<seal['end_ns'] and log[-1]['wall']<begin['wall']<seal['wall']
            and seal['end_ns']-begin['ns']==fault.EXTRA_NS
            and abs((seal['wall']-begin['wall'])*1e9-fault.EXTRA_NS)<10**7,
            '第 340 次补封身份、原始预算或耗时不符')
    return BEFORE_NS+ACTIVE_NS+fault.EXTRA_NS


def _forecast(ticket,dispatch,data,total):
    f=data['forecast']
    ref=f['reference']
    require(data['point']=='每十次' and data['source']==SOURCE and data['slot']==4255
            and data['completed']==340 and data['used_ns']==total
            and data['time_approval']==TIME_APPROVAL and data['time_limit_ns']==time_limit(ticket)
            and set(data['allocated'])==set(CLASSES)
            and all(type(v) is int and v>=dispatch['allocated'][k] for k,v in data['allocated'].items())
            and sum(data['allocated'].values())==data['bytes']
            and data['remaining_bytes']==LIMIT-data['bytes'] and data['required_bytes']==f['peak_increment']>=GIB
            and data['shortage_bytes']==data['disk_shortage_bytes']==0
            and not data['stop'] and not decision(total,data['bytes'],data['free_bytes'],data['required_bytes'],ticket=ticket),
            '第 340 次补算的时间、空间门槛或分类占用不符')
    require((ref['original'],ref['diagnostic'],ref['retest'],ref['long_samples'])==(297,156,68,376)
            and f['remaining']==114 and sum(v['archived'] for v in f['by_category'].values())==340
            and sum(v['remaining'] for v in f['by_category'].values())==114
            and f['shortfall']==max(0,f['projected_bytes']-LIMIT)
            and f['stress_shortfall']==max(0,f['stress_bytes']-LIMIT)
            and f['warning'] is (f['stress_bytes']>LIMIT), '第 340 次原始、诊断、补测数或容量预测不符')


def _proof(ticket,log,receipts,seal,fault):
    _identity(ticket,log,fault)
    require(len(receipts)==2, '第 340 次须恰有一次原派发和一次事后预测')
    dispatch=_dispatch(ticket,receipts[0])
    total=_total(ticket,log,seal,fault)
    item=receipts[1]
    data=item['data']
    require(item['hash']==digest(data) and data['previous']==HEAD and data['version']==VERSION
            and data['limit']==LIMIT and data['wall_ns']>seal['wall']*1e9,'第 340 次补算行来源或时序不符')
    _forecast(ticket,dispatch,data,total)
    return dict(scope=SCOPE,source=SOURCE,slot=4255,token=TOKEN,ticket=TICKET,closed_log=LOG,
                original_head=HEAD,head=item['hash'],checkpoint=ticket['checkpoint'],terminal_ns=log[-2]['ns'],
                original_used_ns=BEFORE_NS,active_ns=ACTIVE_NS,supplement_ns=fault.EXTRA_NS,
                seal=fault.SEAL,used_ns=total,record=item)


def verify_forecast_340(ticket,log,receipts,supplement,fault):
    """收尾和后续核对都必须同时命中外部凭证与预算链。"""
    expected=_proof(ticket,log,receipts,supplement,fault)
    path=EVIDENCE/FILE
    require(path.resolve(strict=True)==path and path.is_file() and path.stat().st_nlink==1
            and expected['head']==fault.CAPACITY_HEAD and digest(expected)==fault.CAPACITY_PROOF
            and read(path)==expected and digest(read(path))==fault.CAPACITY_PROOF,
            '第 340 次独立凭证、新预算摘要或文件身份不符')


def verified_dispatch(budget,ticket,fault):
    """补封只能引用派发头；已有补算时以单独固定的预测摘要验证延续关系。"""
    out=ROOT/'runs'/SOURCE
    require(budget.out==budget.source==out and budget.root==ROOT and budget.ticket==ticket
            and budget.path==ROOT/'runs/Q28-R1-budget.jsonl' and budget.evidence==EVIDENCE,
            '第 340 次独立补算位置错配')
    log=events(out)
    _identity(ticket,log,fault)
    chain=history(budget.path,True)
    require(chain[-1]['hash']==budget.last and chain[-1]['data']==budget.previous,'第 340 次预算末行已变化')
    i,=[i for i,r in enumerate(chain) if r['hash']==ticket['budget']]
    anchor=chain[i]['data']
    require(anchor['point']=='副本前' and anchor['source']==ticket['source'] and anchor['completed']==339
            and anchor['used_ns']==BEFORE_NS and all(anchor[k]==v for k,v in time_record(ticket,chain[:i]).items()),
            '第 340 次副本前预算、授权或计数不符')
    receipts=chain[i+1:]
    require(len(receipts) in (1,2),'第 340 次预算有遗漏或重复记录')
    dispatch=_dispatch(ticket,receipts[0])
    if len(receipts)==1:
        require(not (EVIDENCE/FILE).exists() and not (EVIDENCE/FILE).is_symlink(),
                '第 340 次已有容量凭证但缺少补算行')
    else:
        verify_forecast_340(ticket,log,receipts,read(out/'verified/seal-4255.json'),fault)
    return dispatch


def recover_340(budget,ticket,fault):
    """在等待恢复入口的既有独占锁内调用。成功后由复核者固定返回的两个摘要。"""
    dispatch=verified_dispatch(budget,ticket,fault)
    if budget.last!=HEAD:
        return fault.CAPACITY_HEAD,fault.CAPACITY_PROOF
    out=budget.out
    log=events(out)
    fault.verified()
    seal=read(out/'verified/seal-4255.json')
    total=_total(ticket,log,seal,fault)
    require(seal['begin']==read(out/'verified/seal-start-4255.json')
            and fault.elapsed(log,seal,read(out/'pause-request.json'),ticket['boot'])==fault.EXTRA_NS
            and time.time_ns()>seal['wall']*1e9 and not (out/'summary.json').exists()
            and not (EVIDENCE/f'checkpoint-R1-{SOURCE}.json').exists(),
            '第 340 次已收尾或补封用时不符')
    data=budget.check('每十次',total,4255,save=False)
    _forecast(ticket,dispatch,data,total)
    require(verified_dispatch(budget,ticket,fault)==dispatch and budget.last==HEAD,'第 340 次复核后预算来源变化')
    head=append(budget.path,data,HEAD)
    receipts=history(budget.path,True)[-2:]
    require(receipts[-1]['hash']==head,'第 340 次补算没有成为预算末行')
    proof=_proof(ticket,log,receipts,seal,fault)
    path=EVIDENCE/FILE
    with path.open('x',encoding='utf8') as f:
        json.dump(proof,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    require(digest(read(path))==digest(proof),'第 340 次容量补算凭证回读不符')
    budget.last,budget.previous=head,receipts[-1]['data']
    return head,digest(proof)


# 第 360 次是单车诊断。原票据按 next 派车，队首保留未执行的 S09 位置。
SOURCE_360='s-q11-qiys2knz'
TICKET_360='7c3d6c383627a2e46224a54101bdf7a98befb4ebaf9725f84a203ed39d3e592b'
LOG_360='7f9c30554e0d3bffe3d7e7cc54f2efca0891cb040f8352e2cc162381f631119c'
HEAD_360='07f9783d0894c35f460db72ac3a2439425880eeb5ef585eb00f4c67d02dc0618'
TOKEN_360='94ab04fef38145e18659bfbb55c91a6c'
BEFORE_NS_360=82813997307830
ACTIVE_NS_360=250556683692
FILE_360='capacity-recovery-360.json'
SCOPE_360=('第 360 次保留 4259 原派发和两项证据不足的原判。补封及独立复核完成后'
           '追加一次容量预测。计入原采集和补封实际用时，停派等待和离线复核不计时。')


def _dispatch_360(ticket,log,item,fault):
    require(ticket['out']==fault.SOURCE==SOURCE_360 and ticket['source']==fault.PREVIOUS=='s-q11-os3mos4a'
            and ticket['next']==ticket['full_plan_next']==fault.SLOT==4259 and fault.RETRY==4267
            and ticket['pause_after']==1 and 'wait_retry' not in ticket and fault.RECORDS==541
            and digest(ticket)==fault.TICKET==TICKET_360 and digest(log)==fault.LOG==LOG_360
            and fault.TOKEN==TOKEN_360 and fault.HEAD==HEAD_360 and fault.ACTIVE_NS==ACTIVE_NS_360
            and ticket['used_ns']==fault.BEFORE_NS==BEFORE_NS_360 and time_limit(ticket)==28*HOUR_NS
            and ticket['budget_format']==2 and ticket['stage_index']==2, '第 360 次原票据、时限或停派身份不符')
    require([r['event'] for r in log[-6:]]==['派发预算','发车写盘检查','开始','回读','归档对账','异常']
            and [r['event'] for r in log if r['event'] in ('派发预算','容量预测','开始')]==['派发预算','开始']
            and log[-6]['head']==HEAD_360 and log[-6]['completed']==359 and log[-6]['slot']==4259
            and log[-4]['slot']==log[-3]['slot']==4259 and log[-4]['token']==log[-3]['token']==TOKEN_360
            and log[-3]['platform']==log[-3]['algorithm']=='证据不足' and log[-3]['audit']=='verified'
            and log[-2]['ns']-log[-4]['ns']==ACTIVE_NS_360, '第 360 次原派发、回读或归档顺序不符')
    data=item['data']
    require(digest(data)==item['hash']==HEAD_360 and data['previous']==ticket['budget']
            and data['point']=='派发前' and data['source']==SOURCE_360 and data['slot']==4259
            and data['completed']==359 and data['used_ns']==BEFORE_NS_360
            and data['time_approval']==TIME_APPROVAL and data['time_limit_ns']==28*HOUR_NS
            and data['limit']==LIMIT==200*GIB and not data['stop'], '第 360 次原派发预算不符')
    return data


def _total_360(ticket,log,seal,fault):
    require(seal is not None and digest(seal)==fault.SEAL and seal['head']==HEAD_360
            and seal['inputs']==fault.INPUTS, '第 360 次补封或原预算摘要不符')
    begin=seal['begin']
    require(begin['boot']==ticket['boot']['id'] and begin['token']==TOKEN_360 and begin['raw']==fault.RAW
            and log[-1]['ns']<begin['ns']<seal['end_ns'] and log[-1]['wall']<begin['wall']<seal['wall']
            and type(fault.EXTRA_NS) is int and seal['end_ns']-begin['ns']==fault.EXTRA_NS
            and abs((seal['wall']-begin['wall'])*1e9-fault.EXTRA_NS)<10**7, '第 360 次补封时钟或原件不符')
    return BEFORE_NS_360+ACTIVE_NS_360+fault.EXTRA_NS


def _forecast_360(ticket,dispatch,data,total):
    f=data['forecast']
    ref=f['reference']
    require(data['point']=='每十次' and data['source']==SOURCE_360 and data['slot']==4259
            and data['completed']==360 and data['used_ns']==total
            and data['time_approval']==TIME_APPROVAL and data['time_limit_ns']==time_limit(ticket)
            and set(data['allocated'])==set(CLASSES)
            and all(type(v) is int and v>=dispatch['allocated'][k] for k,v in data['allocated'].items())
            and sum(data['allocated'].values())==data['bytes']
            and data['remaining_bytes']==LIMIT-data['bytes'] and data['required_bytes']==f['peak_increment']>=GIB
            and data['shortage_bytes']==data['disk_shortage_bytes']==0
            and not data['stop'] and not decision(total,data['bytes'],data['free_bytes'],data['required_bytes'],ticket=ticket),
            '第 360 次补算的时间、空间门槛或分类占用不符')
    old=dispatch['forecast']['by_category']
    rows=f['by_category']
    require((ref['original'],ref['diagnostic'],ref['retest'],ref['long_samples'])==(306,163,72,396)
            and f['remaining']==105 and sum(v['remaining'] for v in rows.values())==105
            and sum(v['archived'] for v in rows.values())==360 and set(rows)==set(old) and 'S08' in rows
            and all(v['remaining']==old[k]['remaining'] and v['archived']==old[k]['archived']+(k=='S08')
                    for k,v in rows.items())
            and f['shortfall']==max(0,f['projected_bytes']-LIMIT)
            and f['stress_shortfall']==max(0,f['stress_bytes']-LIMIT)
            and f['warning'] is (f['stress_bytes']>LIMIT), '第 360 次 S08 诊断、原始与补测数量或预测不符')


def _proof_360(ticket,log,receipts,seal,fault):
    require(len(receipts)==2, '第 360 次须恰有一次原派发和一次事后预测')
    dispatch=_dispatch_360(ticket,log,receipts[0],fault)
    total=_total_360(ticket,log,seal,fault)
    item=receipts[1]
    data=item['data']
    require(item['hash']==digest(data) and data['previous']==HEAD_360 and data['version']==VERSION
            and data['limit']==LIMIT and data['wall_ns']>seal['wall']*1e9,'第 360 次补算行来源或时序不符')
    _forecast_360(ticket,dispatch,data,total)
    return dict(scope=SCOPE_360,source=SOURCE_360,slot=4259,token=TOKEN_360,ticket=TICKET_360,closed_log=LOG_360,
                original_head=HEAD_360,head=item['hash'],checkpoint=ticket['checkpoint'],terminal_ns=log[-2]['ns'],
                original_used_ns=BEFORE_NS_360,active_ns=ACTIVE_NS_360,supplement_ns=fault.EXTRA_NS,
                seal=fault.SEAL,used_ns=total,record=item)


def verify_forecast_360(ticket,log,receipts,supplement,fault):
    """收尾和后继核验同时检查原异常日志、补封、预算链和外部固定凭证。"""
    expected=_proof_360(ticket,log,receipts,supplement,fault)
    path=EVIDENCE/FILE_360
    require(path.is_file() and path.resolve(strict=True)==path and path.stat().st_nlink==1
            and expected['head']==fault.CAPACITY_HEAD and digest(expected)==fault.CAPACITY_PROOF
            and digest(read(path))==fault.CAPACITY_PROOF, '第 360 次独立凭证、新预算摘要或文件身份不符')


def verified_dispatch_360(budget,ticket,fault):
    """补封只引用 359 次完成后的派发行。已追加时必须存在独立固定的完整凭证。"""
    out=ROOT/'runs'/SOURCE_360
    require(budget.out==budget.source==out and budget.root==ROOT and budget.ticket==ticket
            and budget.path==ROOT/'runs/Q28-R1-budget.jsonl' and budget.evidence==EVIDENCE
            and not any(os.path.lexists(p) for p in (out/'summary.json',out/'next-stage.json',
                        EVIDENCE/f'checkpoint-R1-{SOURCE_360}.json')), '第 360 次补算位置错配或已收尾')
    log=events(out)
    chain=history(budget.path,True)
    require(chain[-1]['hash']==budget.last and chain[-1]['data']==budget.previous,'第 360 次预算末行已变化')
    i,=[i for i,r in enumerate(chain) if r['hash']==ticket['budget']]
    anchor=chain[i]['data']
    require(i>0 and chain[i-1]['data']['point']=='收尾' and anchor['point']=='副本前'
            and chain[i-1]['data']['source']==anchor['source']==ticket['source']
            and chain[i-1]['data']['completed']==anchor['completed']==359
            and chain[i-1]['data']['used_ns']==anchor['used_ns']==BEFORE_NS_360
            and all(anchor[k]==v for k,v in time_record(ticket,chain[:i]).items()),
            '第 360 次前一关闭预算、副本前授权或计数不符')
    receipts=chain[i+1:]
    require(len(receipts) in (1,2),'第 360 次预算有遗漏或重复记录')
    dispatch=_dispatch_360(ticket,log,receipts[0],fault)
    if len(receipts)==1:
        require(not os.path.lexists(EVIDENCE/FILE_360) and fault.CAPACITY_HEAD is fault.CAPACITY_PROOF is None,
                '第 360 次已固定容量凭证但缺少补算行')
    else:
        verify_forecast_360(ticket,log,receipts,read(out/'verified/seal-4259.json'),fault)
    return dispatch


def recover_360(budget,ticket,fault):
    """仅在恢复入口原有独占锁内调用。先核实完整补封，再追加一次并返回两个待固定摘要。"""
    dispatch=verified_dispatch_360(budget,ticket,fault)
    out=budget.out
    log=events(out)
    fault.verified()
    seal=read(out/'verified/seal-4259.json')
    total=_total_360(ticket,log,seal,fault)
    require(seal['begin']==read(out/'verified/seal-start-4259.json')
            and fault.elapsed(log,seal,read(out/'pause-request.json'),ticket['boot'])==fault.EXTRA_NS
            and time.time_ns()>seal['wall']*1e9, '第 360 次补封起点或实际用时不符')
    if budget.last!=HEAD_360:
        return fault.CAPACITY_HEAD,fault.CAPACITY_PROOF
    data=budget.check('每十次',total,4259,save=False)
    _forecast_360(ticket,dispatch,data,total)
    require(verified_dispatch_360(budget,ticket,fault)==dispatch and budget.last==HEAD_360,
            '第 360 次复核后预算来源变化')
    head=append(budget.path,data,HEAD_360)
    receipts=history(budget.path,True)[-2:]
    require(receipts[-1]['hash']==head,'第 360 次补算没有成为预算末行')
    proof=_proof_360(ticket,log,receipts,seal,fault)
    path=EVIDENCE/FILE_360
    with path.open('x',encoding='utf8') as f:
        json.dump(proof,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    require(digest(read(path))==digest(proof),'第 360 次容量补算凭证回读不符')
    budget.last,budget.previous=head,receipts[-1]['data']
    return head,digest(proof)
