"""交接时从原始关闭库、六份报告和实机凭证交叉核验同一版代表集。"""
import argparse
from collections import Counter
import gzip
from importlib import import_module
import json
import re

from category_review import retest_chains, render as categories
from failure_review import render as failures
from original_review import inspect as original, require_closed_selection
from review_index import CATEGORIES, EVIDENCE, HERE, REPORTS, build, check, digest, load_reports, read, sha, source_directory, unique


def prerequisites():
    p=read(HERE/'prerequisites.json')
    first,plan,pilot,frozen=(p[k] for k in ('first','plan','pilot','freeze'))
    root=EVIDENCE.parent/'first'/first['directory']
    checks=read(root/'campaign-evidence/admission.json')['checks']
    check(p['signed_off'] is False and len(checks)==7 and digest(checks)==first['checks_sha256'],
          '首测七项或签认状态不符')
    hits=set()
    basis={}
    for name,section in checks.items():
        check(set(section['cases'])==({'C'} if name=='事件执行' else set('ABC')),'首测适用场景错配')
        for case,record in section['cases'].items():
            file=root/'campaign-evidence'/record['file']
            evidence=read(file)
            doc=first['receipts'][record['file']]
            check(file.name not in hits and section['result']==evidence['result']=='通过'
                  and record['sha256']==doc['sha256']==sha(file.read_bytes()) and doc['frames']==evidence['frames']
                  and case==evidence['case']==doc['case'] and name==evidence['check']==doc['check']
                  and first['runs'][case]==evidence['run_id'],'首测凭证错配')
            hits.add(file.name)
            for key,value in evidence['basis']['artifacts'].items():
                check(basis.setdefault(key,value)==value,'首测底稿摘要冲突')
    check(hits==set(first['receipts']) and len(hits)==19 and basis==first['artifacts'] and len(basis)==43
          and all(sha((root/k).read_bytes())==v for k,v in basis.items()),'首测适用凭证或底稿不全')
    raw=gzip.decompress((EVIDENCE.parent/'conditions/plan.json.gz').read_bytes())
    doc=json.loads(raw)
    check(sha(raw)==plan['sha256'] and doc['source_sha256']==plan['source_sha256']
          and len(doc['conditions'])==plan['groups']==1342 and len(doc['slots'])==plan['positions']==4026
          and Counter(c['category'] for c in doc['conditions'])==plan['categories'],'冻结计划输入或数量变化')
    file=EVIDENCE.parent/'pilot/statistics.json'
    data=read(file)
    check(sha(file.read_bytes())==pilot['statistics_sha256']
          and all(data[k]==pilot[k] for k in ('batch','plan','groups','attempts','verified_slots'))
          and len(set(data['verified_slots']))==data['groups']==27 and data['attempts']==29
          and {k:v['sim_s']['n'] for k,v in data['categories'].items()}==dict.fromkeys(CATEGORIES,3),
          '九类试跑缺项或重复')
    check(frozen['modules']==dict(planning='P1.0.0',control='C1.0.0')
          and frozen['step_ms']==doc['step_ms']==50 and (frozen['seed'],frozen['sensor_seed'])==(55,1)
          and frozen['recording']=='locked' and frozen['reset_each_repeat'] and not frozen['manual_tuning']
          and digest(read(EVIDENCE/'rules.json'))==frozen['rules_digest'] and len(frozen['metrics'])==6
          and all(sha((EVIDENCE/k).read_bytes())==v for k,v in frozen['files'].items()),'冻结参数或规则变化')
    return first['checks_sha256']


def verify_totals(items,verified,stage):
    check([q['category'] for q in items]==list(CATEGORIES),'九类专项顺序或来源不全')
    covered=set()
    for item in items:
        require_closed_selection(item)
        rows=[i for ns in item['positions'].values() for i in ns]
        check(item['counts']=={k:len(v) for k,v in item['positions'].items()}
              and len(rows)==len(set(rows))==item['planned']==3*item['groups']
              and not covered.intersection(rows),'专项位置重复、分母或分区有误')
        covered.update(rows)
    totals=Counter()
    for q in items:
        totals.update(q['counts'])
        totals.update({k:q[k] for k in ('groups','planned','selected','newly_run','valid','triggered','passed')})
    original_stops=[r for item in items for r in item.get('interruptions',[])]
    stops=verified.get('interruptions',[])
    check(stops==stage.get('interruptions',[]) and original_stops==[q for q in stops if q['kind']=='original']
          and totals['interrupted']==len(original_stops),'中断实录在报告、专项或跨段核算中不一致')
    if stops:
        import representative_interruption as inc
        cases=inc.ALL[:len(stops)]
        check(stops==[case.marker() for case in cases] and all(case.TOKEN not in verified['records'] for case in cases)
              and items[-1]['positions']['interrupted']==[c.SLOT for c in cases if c.KIND=='original'],'原件位置错误或被当作完整回放')
    check(covered==set(range(1,4027)) and
          (totals['groups'],totals['selected'],totals['newly_run'],totals['recorded']+len(original_stops),
           totals['unsupported'],totals['waiting'],totals['deferred'])==(1342,311,230,330,252,81,3363),
          '冻结分区或新增实跑数不符')
    cov=verified['coverage']['original']
    rep=verified['representative']
    check(verified['unresolved']==totals['waiting']+totals['deferred']
          and (cov['executed'],cov['unexecuted'])==(330,252)
          and all(cov[k]==totals[k] for k in ('planned','valid','triggered','passed'))
          and rep['positions']['实跑']==230 and rep['positions']['待接入']==81 and rep['deferred']==3363
          and not rep['awaiting_recheck'] and not verified['unresolved_stops'],'剩余采集、补测或总览异常')
    check(stage['source']==verified['source'] and stage['recorded']==len(verified['records'])
          and stage['recorded']+len(stops)==sum(verified['coverage'][k]['executed'] for k in ('original','diagnostic','retest'))
          and [r['originals'] for r in stage['stages']]==[41,105,84]
          and all(not q['remaining'] and q['originals']==q['eligible'] for q in stage['stages']),
          '阶段边界、可执行选样或关闭点不一致')
    return totals


def repeats(sections,verified):
    """七次诊断须已实跑，未执行的诊断槽位不算完成。"""
    rows=[]
    different=0
    for section in sections.values():
        for group in section['groups']:
            slots=group['slots']
            by_kind=Counter(q['kind'] for q in slots)
            originals=[s for s in slots if s['kind']=='original']
            states=[(s['result'] or {}).get('algorithm') for s in originals]
            changed=len(set(states))>1
            different+=changed
            check(by_kind['original']==3 and (all(states) or not any(states))
                  and sorted(q['rep'] for q in slots if q['kind']=='diagnostic')==
                  (list(range(1,8)) if changed else []),'原始三次未完成或诊断重复号不符')
            for q in slots:
                if q['kind']!='original':
                    v=q['result']
                    if v and v.get('audit')=='missing':
                        from representative_interruption import SLOTS
                        case=SLOTS[q['slot']]
                        case.check_result(v)
                        check(q['kind']==case.KIND=='retest' and q.get('retest_of')==case.PARENT
                              and q['rep']==case.repetition and case.marker() in verified['interruptions']
                              and case.TOKEN not in verified['records'],'补测中断的归属或完整档案异常')
                        continue
                    check(q['slot']>4026 and v and v['executed'] and v['locked'] and v['audit']=='verified'
                          and verified['records'][v['run_id']]['position']==q['slot'],'附加位置未完成独立录制')
            rows.extend(slots)
    chains=retest_chains(rows,verified)
    check(different==verified['diagnostic_groups']==verified['inconsistent']
          and 7*different==verified['coverage']['diagnostic']['executed']
          and sum(len(c['slots'])-1 for c in chains)==verified['coverage']['retest']['executed']
          and all(c['resolved'] for c in chains),'诊断或补测链未关闭')
    return chains


def physical(v,proof,reports,snapshot,review):
    check(proof['signed_off'] is False and v['signed_off'] is False
          and proof.get('snapshot')==snapshot and re.fullmatch(r'snapshot-R1-[a-zA-Z0-9_-]+',snapshot)
          and isinstance(review,str) and re.fullmatch('[0-9a-f]{64}',review) and proof.get('review')==review
          and proof['source']==v['source'] and proof['ledger']==v['ledger'] and proof['report_files']==v['files'],
          '点验签认、回放快照、台账或报告版本不符')
    checked=proof['checked']
    demos=[t for t in checked if t['action']=='formal-sample']
    failed=[t for t in checked if t['action']=='formal-report']
    gaps=[t for t in checked if t['action']=='formal-gap']
    evidence=[t for t in checked if t['action']=='formal-evidence']
    missing={r['slot']:(r['result']['run_id'],r['result']['ms'] or 0,
                       '查看原始录制' if r['result']['ms'] is None else '回放判定帧')
             for r in reports['能力缺口'] if r['result']['algorithm']=='证据不足'}
    stopped=[t for t in checked if t['action']=='formal-interruption']
    raw=[r for r in reports['失败用例'] if r['result'].get('algorithm')=='执行中断']
    if stopped or raw or v.get('interruptions'):
        import representative_interruption as inc
        cases=inc.ALL[:len(raw)]
        check(len(raw)==len(stopped)==len(cases) and v['interruptions']==[case.marker() for case in cases],
              '中断展示、原始失败或清单数量不符')
        for case,item,entry in zip(cases,sorted(raw,key=lambda r:r['slot']),sorted(stopped,key=lambda r:r['slot'])):
            check(item['slot']==entry['slot']==case.SLOT and entry['interruption']==case.PROOF
                  and item['kind']==case.KIND and item['rep']==case.repetition
                  and entry['arg']==case.TOKEN and entry['ms']==case.LAST
                  and not {'ego','error_m'}.intersection(entry),'中断实录展示或原始边界异常')
            case.check_result(item['result'])
    planned={r['slot']:(r['result']['run_id'],r['result']['ms']) for r in reports['失败用例'] if r not in raw}
    check(len(checked)==len(demos)+len(failed)+len(gaps)+len(evidence)+len(stopped)
          and set(t['category'] for t in demos if t['triggered'])==set(CATEGORIES)
          and len(failed)==len(planned) and {r['slot']:(r['arg'],r['ms']) for r in failed}==planned
          and len(evidence)==len(missing) and {r['slot']:(r['arg'],r['ms'],r['label']) for r in evidence}==missing
          and len(gaps)==len({(g['category'],g['label']) for g in gaps})==7
          and all(q['ego']==1 and 0<=q['error_m']<.02 for q in demos+failed+evidence),
          '演示类别、失败帧、缺证、实机定位或不支持项遗漏')
    return dict(demos=len(demos),failures=len(failed),gaps=len(gaps),evidence=len(evidence),
                **(dict(interruptions=len(stopped)) if stopped else {}),
                worst_mm=1000*max(q['error_m'] for q in demos+failed+evidence))


def critical_coverage(proof,investigations):
    """逐组检查调查中未闭合的记录是否都有同一版本的专项说明。不得代替现场判断。"""
    from critical_review import OPEN,QUESTIONS
    check(proof['signed_off'] is False and investigations['signed_off'] is False
          and all(proof[k]==investigations[k] for k in ('source','snapshot','batch','ledger')),
          '关键缺证复核与调查表来源不符')
    expected={g['first']:(g['cid'],g['state'],sorted(r['slot'] for r in g['runs'] if r['executed']))
              for g in investigations['groups'] if g['state'] in OPEN}
    rows=proof['groups']
    check(len(rows)==len(expected) and
          {g['first']:(g['cid'],g['state'],[r['slot'] for r in g['rows']]) for g in rows}==expected,
          '待查组或逐次实录缺项')
    for g in rows:
        check(g['first'] in QUESTIONS and g['observed'] and set(g['missing'])<=set(g['stopped'])
              and set(g['observed']).isdisjoint(g['missing']) and
              sorted(g['observed']+g['missing'])==expected[g['first']][2],
              f"{g['first']} 仍须查明触发与停派证据")
    return dict(groups=len(rows),runs=sum(len(g['rows']) for g in rows),
                stopped=sum(len(g['stopped']) for g in rows),
                conflicts=sorted(n for g in rows for n in g['conflicts']))


def check_context(proof,context,groups,rows):
    check(context['signed_off'] is False and all(context[k]==proof[k] for k in ('source','batch','ledger'))
          and context.get('snapshot',proof['snapshot'])==proof['snapshot'],'触发前证据来源或版本不同')
    slots={(g['first'],r['slot'],r['token']) for g in proof['groups'] if g['first'] in groups
           for r in g['rows']}
    check(len(rows)==len(slots) and slots=={(r['first'],r['slot'],r['token']) for r in rows}
          and {r['first'] for r in rows}==set(groups),'触发前证据与未核清组的逐次记录不同')


def verify_contexts(proof):
    import merge_interval
    import s03_context
    import trigger_context
    fixed=trigger_context.collect(HERE,proof['source'])
    check_context(proof,fixed,trigger_context.GROUPS,fixed['runs'])
    check(read(HERE/'trigger-context.json')==fixed and
          (HERE/'trigger-context.md').read_text()==trigger_context.render(fixed),'静障与动态交互核查版本不同')
    geometry=read(HERE/'merge-interval.json')
    check_context(proof,geometry,merge_interval.SLOTS,
                  [dict(row,first=row['first_slot']) for row in geometry['runs']])
    check(not geometry['halted_only'] and not geometry['conflicts'] and len(geometry['runs'])==20
          and geometry['records']==read(HERE/f"lease-{proof['source']}.json")['records']
          and all(not r['issues'] and r['hit'] is None for r in geometry['runs'])
          and (HERE/'merge-interval.md').read_text()==merge_interval.render(geometry),
          '邻车几何核对不全、版本错配或发现待查触发反例')
    passage=s03_context.collect(HERE,proof['source'])
    check_context(proof,passage,s03_context.QUESTIONS,passage['rows'])
    s03_context.publish(passage,HERE,True)


def terminal_receipt(slot, facts, result, log):
    """只检查离线报告的读界、轮次和回调归属。原帧复算由 wait_terminal_review 独立完成。"""
    from wait_terminal_review import SINGLE_POLL
    w, extra = facts['window'], facts['drain']
    d, received = extra['receipt'], extra['received']
    check(facts['frames']==result['frame_count'] and facts['dispatch_ms']==d['dispatch_ms']
          and facts['dispatch_ms']+180000==facts['end_ms']==result['last_ms']==d['ms']==50*(facts['frames']-1)
          and log['log_sha256']==w['native_sha256'] and log['bytes']==w['bytes']
          and 0<=d['offset_before']<=d['offset_after']==w['offset']==log['final']['offset']<=log['bytes']
          and w['branch_rows']==w['read_rows']+w['unread_before_end']+w['after_end_rows']
          and w['wall_bounds_ns'][0]<=w['wall_bounds_ns'][1] and w['last_before_ns']+1000<w['wall_bounds_ns'][0]
          and facts['clock_samples']>0 and d['start_ns']<=d['end_ns']<=extra['frame_end_ns']
          and extra['elapsed_ns']==d['end_ns']-d['start_ns']
          and d['sequence_after']-d['sequence_before']==len(received)
          and Counter(x['topic'] for x in received)==extra['topics'], f'{slot} 等待观察窗、读界或回调数不符')
    second=d.get('second')
    if slot in SINGLE_POLL:
        check('second' not in d and 'result_unrecorded' not in d, f'{slot} 旧收尾混入新版回执')
    else:
        check('second' in d and d.get('result_unrecorded') is False,
              f'{slot} 缺少末帧收取记录或动作结果仍待查')
        if second is None:
            check(not received, f'{slot} 首轮有活动却缺少第二轮')
        else:
            check(type(second) is dict and d['offset_before']<=second['offset_before']<=d['offset_after']
                  and d['sequence_before']<second['sequence_before']<=d['sequence_after']
                  and d['start_ns']<=second['first_end_ns']<=second['start_ns']<=d['end_ns'],
                  f'{slot} 二次收取边界错误')
    prev=d['start_ns']
    for seq,row in enumerate(received,d['sequence_before']+1):
        t=row['ns']
        check(row['sequence']==seq and row['source'] in ('S.monitor','S.rx') and prev<=t<=d['end_ns']
              and (second is None or (t<=second['first_end_ns'] if seq<=second['sequence_before']
                                     else t>=second['start_ns'])), f'{slot} 收尾回调错时或错序')
        prev=t


def terminal_after_frame(slot,f,waiting,block):
    """仅在末帧后另有等待调用时，核对分段凭证。末帧后可以单独有非等待控制日志。"""
    w=f['window']
    calls=w['after_end_waits']
    check(type(calls) is int and calls>=0
          and ('after_frame' in waiting)==('after_frame' in block)==(calls>0),
          f'{slot} 末帧后等待凭证缺失或多余')
    if not calls:
        return
    q,b=waiting['after_frame'],block['after_frame']
    check(isinstance(q,dict) and isinstance(b,dict) and b.get('proof')==digest(q)
          and all(type(n) is int for n in (b['calls'],q['after_calls'],q['after_cycles'],
                                            w['after_end_errors'],q['after_sleep']))
          and b['observed']==q['observed']==f['waits'] and b['error_codes']==q['cycles']==f['errors']
          and b['cut']==q['offset']==w['offset'] and q['tail_bytes']==w['bytes']-w['offset']>0
          and q['end_ms']==f['end_ms'] and q['stamp']==f['drain']['frame_end_ns']
          and b['pairs']==f['clock_samples'] and b['wall_bounds_ns']==w['wall_bounds_ns']
          and w['unread_before_end']==0 and calls==b['calls']==q['after_calls']<=q['after_cycles']
          and q['after_cycles']==w['after_end_errors'] and 0<=q['after_sleep']<=calls
          and w['after_end_rows']==2*q['after_cycles']+calls+q['after_sleep'],
          f'{slot} 末帧后等待日志、读界或复核摘要不一致')
    # q 用发车锚点，b 与 w 用全程双路样本。b 的间隔来自等待行，w 的绝对时刻来自首条控制行。
    lo,hi=w['wall_bounds_ns']
    start,end=q['wall_bounds_ns']
    first,last=hi+b['first_after_ns'],lo+b['last_after_ns']
    check(w['last_before_ns']+1000<start<=end and type(w['first_after_ns']) is int
          and min(w['first_after_ns'],first,last)>max(end,hi)+1000
          and (calls!=1 or first==last), f'{slot} 末帧后等待的时钟区间或相对间隔错误')


def terminal_car(item, result, record, block, version):
    """绑定单车关闭凭证。4252 单列双项缺证，不能借其他车的回执填平。"""
    from wait_terminal_review import UNREAD, MIXED, check_mixed, unread_trace
    n=item['slot']
    origin=source_directory(record['source'])
    ticket=read(origin/'dispatch')
    ready=read(origin/f'timing/{n}.ready')
    timing=read(origin/f'timing/{n}.json')
    log=read(EVIDENCE/f'log-receipt-{n}.json')
    check(item['manifest']==record['manifest_sha256']==log['manifest']==timing['manifest']
          and item['archive']==record['archive_digest'] and item['implementation']==version==ticket['implementation']
          and item['environment']==log['environment'] and origin.name==timing['origin']==ticket['out']
          and item['token']==log['token']==timing['token'] and n==log['slot']==timing['slot']
          and item['platform']==timing['platform'] and result['last_ms']==timing['terminal']['at']
          and result['frame_count']==log['frames']==timing['samples'] and item['ready']==digest(ready)
          and ready==dict(slot=n,token=item['token'],manifest=item['manifest'],replay=record['replay'],
                          ticket=digest(ticket),log=digest(log),timing=digest(timing)),
          f'{n} 末帧复核与实采来源、录制、回放或部署不符')
    if n!=UNREAD and (result['task_failed'] or result['outcome']['arrived']):
        check('facts' not in item and item['scope']=='任务已结束，无超时收尾'
              and item['end_ms']==result['last_ms'] and bool(item['failed'])==result['task_failed']
              and item['arrived']==result['outcome']['arrived'], f'{n} 已终止任务不应补收回调')
        return
    check('facts' in item, f'{n} 缺末帧等待复核')
    f=item['facts']
    terminal_receipt(n,f,result,log)
    if n==UNREAD:
        proof=read(EVIDENCE/'position-4252.json')
        replay=read(origin/'verified/replay-4252.json')
        safety=read(EVIDENCE/'safety-4252.json')
        repair=read(EVIDENCE/'repair-4252.json')
        q=unread_trace(proof,replay,result)
        check(item['scope']=='4252 末帧前未读一周期，平台和算法均保留证据不足'
              and digest(proof)==replay['proof']==repair['original_digest'] and digest(replay)==record['replay']
              and repair['original']==item['token'] and repair['retry_slot']==4257 and repair['trace']==proof['trace']
              and proof['safety']==repair['safety']==digest(safety) and safety['entry']==replay['entry']
              and safety['token']==item['token'] and safety['algorithm_changed'] is False
              and not safety['unresolved'] and not safety['violations']
              and digest(f['drain']['receipt'])==digest(q['drain'])
              and digest(f['unread_before_end'])==digest(q['unread_before_end'])
              and digest(f['missing_callbacks'])==digest(q['missing_callbacks'])==digest(dict(errors=1,waiting=1))
              and f['cycles']==q['cycles']==1801 and f['errors']==q['errors']==1800
              and f['logged']==q['logged']==1422 and f['waits']==q['calls']==1421
              and f['window']['unread_before_end']==3 and f['window']['after_end_rows']==f['window']['after_end_waits']==0
              and f['window']['first_unread_line']==q['unread_before_end']['first_glog_line']
              and f['window']['last_unread_line']==q['unread_before_end']['last_glog_line']
              and f['errors_sha256']==q['errors_sha256'] and f['last_error']==q['last_error']
              and f['window']['wall_bounds_ns']==q['wall_bounds_ns']
              and f['window']['last_before_ns']==q['last_wait_wall_ns']
              and f['counts_sha256']==q['sequence_sha256'] and f['last_wait']==q['last'],
              '4252 未读一周期、缺少一对监视回调的原判或补封依据不符')
        return
    check(item['scope']=='正式等待超时收尾' and 'missing_callbacks' not in f
          and f['cycles']==f['errors'] and result['outcome']['status']=='timeout',
          f'{n} 等待收尾缺监视回调或实际终态错配')
    if n==MIXED:
        check_mixed(origin.name,item['token'],f['window'],f['counts_sha256'],f['sequence_sha256'],f.get('cross_topic'))
        check(result['platform']=='通过' and result['algorithm']=='失败'
              and 'after_frame' not in result['review']['details']['waiting'],
              '4253 原判或末帧边界变化')
    else:
        check('cross_topic' not in f,'4253 回调交错记录不能用于其他位置')
    if result['platform']=='通过':
        q=result['review']['details']['waiting']
        check(f['dispatch_ms']==result['review']['frames']['dispatch'] and f['frames']==block['frames']
              and f['waits']==q['calls']==block['calls'] and f['counts_sha256']==q['sequence_sha256']==block['counts']
              and f['last_wait']==q['last'] and q['branch_logs']==block['logs']
              and sum(v['calls'] for v in block['logs'])==f['waits']+f['window']['after_end_waits'],
              f'{n} 末帧回调、分支日志和 S08 阻塞专项不一致')
        terminal_after_frame(n,f,q,block)


def terminal_coverage(v,ck,section,stage,block,report):
    """取冻结组在本次报告的全部位置，旧版单列，新版逐车核对。"""
    from wait_terminal_review import CID, EARLIER, SINGLE_POLL
    check(report['source']==v['source']==ck['source']==block['source']==stage['source']
          and report['ledger']==v['ledger']==block['ledger'] and report['cid']==CID
          and report.get('pending')==report.get('unresolved')==[] and block['pending']==[],
          'Q26.1 末帧复核来源或台账不符，另查尚未执行或未决的位置')
    groups=[g for g in section['groups'] if digest(g['condition'])==CID]
    check(len(groups)==1 and groups[0]['condition']['clause']=='Q26.1','缺 3682 冻结组或条件重复')
    slots=unique(groups[0]['slots'],'slot')
    records=unique(ck['records'],'slot')
    prior=unique(report['prior'],'slot')
    runs=unique(report['runs'],'slot')
    blockers=unique([q for q in block['runs'] if q['first']==3682],'slot')
    versions=unique(stage['parts'],'source')
    check(prior.keys()==EARLIER and runs.keys()==slots.keys()-EARLIER and slots.keys()==blockers.keys()
          and (EARLIER|SINGLE_POLL|{4253,4254,4257})<=slots.keys()<=records.keys() and slots[4257].get('retest_of')==4252
          and slots[4256].get('retest_of')==4255 and slots[4255].get('retest_of')==4249
          and len({r['token'] for r in [*prior.values(),*runs.values()]})==len(slots),
          '3682 原始、诊断、补测或新旧版本末帧覆盖不全')
    for n,row in slots.items():
        rec,proof,item=records[n],blockers[n],(prior if n in prior else runs)[n]
        result=row['result']
        check(row['cid']==CID and result and result['condition']==CID and result['executed'] is True
              and result['locked'] is True and result['audit']=='verified'
              and result['run_id']==item['token']==proof['token']==rec['token']
              and item['source']==rec['source']==proof['source']
              and digest(result)==item['result']==proof['result']==rec['result_digest']
              and row['kind']==rec['kind']==proof['kind']==item['kind']
              and all(result[k]==proof[k]==item[k] for k in ('platform','algorithm'))
              and proof['triggered'] is result.get('triggered'), f'{n} 等待复核、阻塞专项或锁定原判错配')
        if n in runs:
            terminal_car(item,result,rec,proof,versions[rec['source']]['implementation'])
    return dict(prior=len(prior),runs=len(runs),sha256=digest(report))


def listener_coverage(v,ck,section,stage,block,report):
    """按同一关闭点核对 Q26.8 的三次原始、七次诊断、三次关联补测及逐车复核。"""
    import wait_listener_review as listener
    from wait_retry_4259 import CID, REVIEW_PINS, VALIDATION, SOURCE
    from wait_pause_review import ORIGINALS
    source=v['source']
    check(source==ck['source']==stage['source']==block['source']==report['source']
          and report['ledger']==v['ledger']==block['ledger']==ck['sha256']['S/runs/tad-sim/batches.sqlite']
          and report['cid']==CID and report['signed_off'] is False and report['complete'] is True
          and listener.partition(report) and all(REVIEW_PINS.values()),
          'Q26.8 关闭来源、台账或同版连续三次复核未完成')
    groups=[g for g in section['groups'] if digest(g['condition'])==CID]
    check(len(groups)==1 and groups[0]['condition']['clause']=='Q26.8','缺少或重复 3799 冻结组')
    slots=unique(groups[0]['slots'],'slot')
    records=unique(ck['records'],'slot')
    blocks=unique([r for r in block['runs'] if r['first']==3799],'slot')
    parts=unique(stage['parts'],'source')
    entries=unique(report['prior']+report['stopped']+report['runs'],'slot')
    expected=ORIGINALS|listener.NORMAL|{4259,4265}
    check(slots.keys()==entries.keys()==blocks.keys()==expected<=records.keys()
          and len(unique(list(entries.values()),'token'))==len(expected), 'Q26.8 组内位置或运行号缺失、重复')
    links={4265:3801,4266:4265,4267:4259}
    for n,r in slots.items():
        result=r['result']
        item,rec,b=entries[n],records[n],blocks[n]
        kind='original' if n in ORIGINALS else 'retest' if n in links else 'diagnostic'
        check(r['cid']==CID and r.get('retest_of')==links.get(n) and r['kind']==rec['kind']==b['kind']==kind
              and result and result['condition']==CID and result['locked'] is True and result['executed'] is True
              and result['audit']=='verified' and result['run_id']==item['token']==rec['token']==b['token']
              and rec['source']==b['source'] and rec['result_digest']==b['result']==digest(result)
              and all(result[k]==b[k] for k in ('platform','algorithm')) and result.get('triggered') is b['triggered'],
              f'{n} 暂停组位置、绑定、补测关联或原判不符')
        if n in listener.NORMAL:
            check(item['legacy'] is (n in listener.OLD) and item['source']==rec['source']
                  and result['platform']=='通过' and result['triggered'] is True and not result.get('halt')
                  and (n not in REVIEW_PINS or item['report']==REVIEW_PINS[n]),f'{n} 逐车报告或版本不符')
        else:
            check(item['result']==rec['result_digest'] and all(item[k]==result[k] for k in ('platform','algorithm'))
                  and (n not in (3801,4265,4259) or result['platform']==result['algorithm']=='证据不足'
                       and result.get('triggered') is None),f'{n} 历史原判被替代')
    sequential=[p for p in stage['parts'] if p.get('validation',{}).get('basis')==SOURCE
                and p['validation']['archived']]
    check([p['validation']['archived'] for p in sequential]==[[n] for n,_,_ in VALIDATION]
          and all(p['source']==records[n]['source'] and p['validation']['limit']==1
                  and p['validation']['offset']==i and p['validation']['origin']=='指定归档次数'
                  for i,(p,(n,_,_)) in enumerate(zip(sequential,VALIDATION)))
          and len({parts[records[n]['source']]['implementation'] for n in listener.NORMAL-listener.OLD})==1,
          'Q26.8 三张单车票同版顺序、关段或批量版本不符')
    check(digest(listener.group(source))==digest(report), 'Q26.8 逐车原件复算与整组报告不符')
    return digest(report)


def block_tail(n, result, proof, waiting):
    """所有 S08 的已读分支与末帧后分支分开计数。Q26.1 另有独立逐周期时钟核验。"""
    calls=proof['calls']
    groups=proof['groups']
    logged=sum(line['calls'] for line in proof['logs'])
    extra=logged-calls
    check(type(calls) is int and calls>=0 and proof['logs'] and extra>=0
          and sum(proof['periods'].values())==max(0,calls-1)
          and logged==sum(g['calls'] for g in groups)
          and all(type(g['calls']) is int and g['calls']>0 and g['logged']==(g['calls']+9)//10 for g in groups)
          and ('after_frame' in waiting)==('after_frame' in proof)==(extra>0),
          f'{n} S08 实收、分段计数或末帧后分支缺失')
    if not extra:
        return
    # 计数行在组内下标 0、10、20…出现。尾部可横跨一次重置，不能以总数取模。
    remaining=calls
    sleep=0
    for g in groups:
        observed=min(remaining,g['calls'])
        remaining-=observed
        sleep+=g['logged']-(observed+9)//10
    p,b=waiting['after_frame'],proof['after_frame']
    check(isinstance(p,dict) and isinstance(b,dict) and b.get('proof')==digest(p)
          and all(type(j) is int for j in (p['cycles'],p['after_cycles'],p['after_calls'],p['after_sleep'],
                                            b['calls'],b['observed'],b['pairs'],b['cut'],b['error_codes']))
          and p['end_ms']==result['last_ms'] and p['tail_bytes']>0 and b['pairs']>0
          and b['observed']==p['observed']==calls<=p['cycles']==b['error_codes']
          and b['cut']==p['offset']>0 and b['calls']==p['after_calls']==extra<=p['after_cycles']
          and p['after_sleep']==sleep and 0<p['first_line']<=p['last_line']
          and (p['first_line']==p['last_line'])==(extra==1),
          f'{n} S08 末帧后分支的原判、日志或读界不符')
    # 发车锚点和全程监测样本是不同的时钟估计。复算所用的两条相对时差分别以区间两端为基准。
    lo,hi=b['wall_bounds_ns']
    left,right=p['wall_bounds_ns']
    first,last=hi+b['first_after_ns'],lo+b['last_after_ns']
    check(all(type(t) is int for t in (lo,hi,left,right,b['first_after_ns'],b['last_after_ns']))
          and lo<=hi and left<=right and min(first,last)>max(hi,right)+1000
          and (extra!=1 or first==last), f'{n} S08 末帧后等待时钟无法分界')


def block_pause(n, result, proof):
    """按源戳和按单调收取时钟独立筛选。载荷相同仍须保留各条实收。"""
    pause=proof.get('pause')
    check(isinstance(pause,dict) and digest(pause)==digest(result['review']['details']['clock_pause']),
          f'{n} 协调器暂停凭证与原判不符')
    claim=pause['receipt']
    token=result['run_id']
    marks={k:v for k,v in proof['marks'].items() if k.startswith('freeze_')}
    check(claim['token']==token and claim['cid']==result['condition'], f'{n} 暂停跨运行或跨条件')
    if claim['status']=='unreached':
        check(not marks and result['triggered'] is False and set(pause)=={'receipt'}
              and set(claim)=={'token','cid','status'}, f'{n} 暂停未触发却有执行凭证')
        return
    req,held=claim['request'],claim['frozen']
    start,end=claim['begin_ns'],claim['end_ns']
    t=held['ms']
    check(claim['status']=='resumed' and result['triggered'] is True
          and claim['resume']==dict(token=token,phase='running')
          and marks==dict(freeze_due=held['due'],freeze_request=req['ms'],freeze_frozen=t,freeze_resumed=t+50)
          and req['due']==held['due']<=req['ms']<=t and held['due'] in [s['confirmed_ms'] for s in proof['stops']]
          and max(abs(held['speed']),abs(req['speed']))<=.05
          and 0<req['stamp']<=held['stamp']<=start and req['stamp']<=claim['request_ns']<=start
          and end-start==pause['elapsed_ns']>=2_000_000_000 and pause['simulation_advance_ms']==0,
          f'{n} 暂停与触发、停稳或恢复时刻错配')
    controls=pause['controls']
    check(len(controls)>=2 and [v['ms'] for v in controls]==list(range(t,min(t+1000,int(result['last_ms']))+1,50))
          and controls[0]['stamp']==held['stamp'] and controls[0]['speed']==held['speed']
          and controls[1]['stamp']>=end and all(a['stamp']<b['stamp'] for a,b in zip(controls,controls[1:])),
          f'{n} 暂停首帧、恢复帧或恢复后控制序列不完整')
    at=pause['at_hold']
    during=pause['received_during_hold']
    before,after=pause['before'],pause['after']
    window=([before] if before else [])+at+([after] if after else [])
    check(bool(window)==bool(proof['calls'])
          and (before is None or before['stamp_ms']<t) and (after is None or after['stamp_ms']>t)
          and all(x['stamp_ms']==t for x in at) and all(start<=x['monotonic_ns']<end for x in during)
          and [x for x in at if start<=x['monotonic_ns']<end]==[x for x in during if x['stamp_ms']==t]
          and len(at)<=proof['periods'].get('0',0)+1, f'{n} 冻结同戳和暂停期间实际收取混淆')
    if len(proof['groups'])==1 and window:
        check(all(a['branch_index']+1==b['branch_index'] for a,b in zip(window,window[1:]))
              and (before is not None or window[0]['branch_index']==0)
              and (after is not None or window[-1]['branch_index']==proof['calls']-1),
              f'{n} 暂停前后同一等待段的消息序号不连续')
    stamps={v['ms']:v['stamp'] for v in controls}
    for stream in (window,during):
        check(len(stream)<=proof['calls'] and all(
            a['stamp_ms']<=b['stamp_ms'] and a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns']
            for a,b in zip(stream,stream[1:])), f'{n} 暂停等待消息重复或顺序异常')
        for msg in stream:
            i=msg['branch_index']
            frame=msg['frame_ms']
            check(type(i) is int and i>=0 and msg['point']==[5000.,(i+1)//10,5000.-(i+1)//10]
                  and 0<=msg['stamp_ms']<=msg['observed_ms']<=frame<=result['last_ms']
                  and stamps.get(frame-50,0)<msg['monotonic_ns']<=stamps.get(frame,float('inf')),
                  f'{n} 暂停等待源戳、计数或回调帧不符')


def block_sample(n, first, result, proof):
    """只比较原判中能独立绑定的字段，不能从停派旁证补造正常专项明细。"""
    if result['platform']!='通过':
        check(set(proof)=={'first','slot','kind','token','source','result','platform','algorithm','triggered'},
              f'{n} 缺证或无效实录被加入有效阻塞观察')
        return
    review=result['review']
    detail=review['details']
    w=detail['waiting']
    marks=proof['marks']
    keys=('observed_objects','stopped','wait_source','wait_callback','simultaneous_stop_and_wait',
          'remove','empty_after_remove','resumed_after_remove','left_route_A')
    check(type(result['triggered']) is bool and result['triggered'] is review['triggered']
          and not result.get('drift') and proof['frames']==result['frame_count']
          and result['last_ms']==50*(proof['frames']-1) and proof['issues']==review['issues']
          and marks=={k:v for k,v in review['frames'].items() if k in keys or k.startswith(('wait_stop.','freeze_'))}
          and all(type(t) is int and 0<=t<=result['last_ms'] and t%50==0 for t in marks.values())
          and all(proof[k]==w[j] for k,j in (('calls','calls'),('counts','sequence_sha256'),
              ('logs','branch_logs'),('groups','groups'),('periods','intervals_ms'))),
          f'{n} S08 触发位、关键帧或等待原判不符')
    block_tail(n,result,proof,w)
    stops=proof['stops']
    check(len(stops)==len(detail['stops']), f'{n} S08 停稳记录不全')
    pairs=[]
    for i,(stop,origin) in enumerate(zip(stops,detail['stops'])):
        branch=origin['branch']
        at=stop['confirmed_ms']
        check((stop['low_ms'],at,stop.get('resume_ms'))==(origin['low'],origin['confirmed'],origin.get('resume'))
              and stop['within_entry'] is bool(branch) and (not branch or all(
                  abs(stop[k]-branch[k])<1e-8 for k in ('front_to_fork_m','rear_to_fork_m','front_to_wall_m'))),
              f'{n} 阻塞停稳或入口余量错位')
        if stop['calls']:
            pairs.append(dict(stop=i,start=at,first=stop['first_source'],last=stop['last_source'],
                              calls=stop['calls'],branch=branch))
    check(pairs==w['stopped'] and sum(p['calls'] for p in pairs)<=proof['calls'],
          f'{n} 停稳内等待与实收回调不符')
    check(('pause' in proof)==('clock_pause' in detail)==(first==3799)
          and ('clear' in proof)==(first==3703 and 'remove' in marks), f'{n} 暂停或清障凭证跨条件')
    if first==3799:
        block_pause(n,result,proof)
    if first==3715:
        alt=detail['alternative']
        check(alt['authorized'] is None and alt['actual_entry']==[p['branch'] for p in pairs if p['branch']],
              f'{n} 备选入口或授权状态需重新核查')
    if 'clear' in proof:
        clear=proof['clear']
        check(clear['low']+11000==clear['confirmed']+10000==clear['remove']==marks['remove']
              and marks['empty_after_remove']==marks['remove'] and proof['before']['box'] is True
              and proof['after']['box'] is False and proof['after']['ms']==proof['before']['ms']+50==marks['remove']
              and all(q['stamp_ms']==marks['remove'] for q in proof['simultaneous']),
              f'{n} 清障、空观测或同戳等待明细不符')


def block_coverage(v,ck,section,original,block):
    """全 S08 闭合。按九类报告重建位置全集，台账未运行位置绝不当作阻塞实测。"""
    parts=original['positions']
    check(v['source']==ck['source']==original['source']==block['source']
          and v['ledger']==ck['sha256']['S/runs/tad-sim/batches.sqlite']==block['ledger']
          and original['category']=='S08' and parts['pending']==block['pending']==[]
          and sorted(parts['waiting'])==block['waiting'], 'S08 关闭来源、台账、待接入或在途位置不符')
    records=unique(ck['records'],'slot')
    runs=unique(block['runs'],'slot')
    check(len(unique(block['runs'],'token'))==len(runs), '阻塞专项存在重复运行号')
    seen=set()
    origin={k:set() for k in ('waiting','recorded','deferred','unsupported')}
    active=set()
    for group in section['groups']:
        condition=group['condition']
        cid=digest(condition)
        base=sorted(s['slot'] for s in group['slots'] if s['kind']=='original')
        check(condition['category']=='S08' and len(base)==3 and base==list(range(base[0],base[0]+3)),
              'S08 条件类别或原始三次不全')
        first=base[0]
        for row in group['slots']:
            n,r=row['slot'],row['result']
            kind=row['kind']
            check(n not in seen and row['cid']==cid and kind in ('original','diagnostic','retest'),
                  f'{n} 阻塞重复位置或条件、类型不符')
            seen.add(n)
            if r is None or r['executed'] is False:
                check(kind=='original' and n not in records and (r is None or
                      (r['condition']==cid and r.get('unsupported') and r['algorithm']=='不支持' and not r.get('run_id'))),
                      f'{n} 未执行位置误入实录或未完成追加')
                state='unsupported' if r else 'waiting' if n in block['waiting'] else 'deferred'
                origin[state].add(n)
                continue
            check(n in records and n in runs, f'{n} S08 已执行位置缺少关闭记录或阻塞专项')
            if kind=='original':
                origin['recorded'].add(n)
            active.add(n)
            rec,proof=records[n],runs[n]
            check(r['executed'] is True and r['locked'] is True and r['audit']=='verified'
                  and r['condition']==cid and proof['first']==first and rec['kind']==proof['kind']==kind
                  and r['run_id']==rec['token']==proof['token'] and rec['source']==proof['source']
                  and v['records'][rec['token']]['position']==n
                  and digest(r)==rec['result_digest']==proof['result']
                  and all(proof[k]==r[k] for k in ('platform','algorithm'))
                  and proof['triggered'] is r.get('triggered'), f'{n} S08 运行身份、触发位或原判错配')
            block_sample(n,first,r,proof)
    totals=Counter(p['kind'] for p in runs.values())
    check(active==runs.keys() and all(sorted(origin[k])==sorted(parts[k]) for k in origin)
          and all(totals[k]==section['coverage'][k]['executed'] for k in ('original','diagnostic','retest')),
          '阻塞专项实录全集或原始处分与九类报告不同')


def quick_links(index,v,snapshot,recordings):
    """快捷入口只取本次逐位置索引。两条带时刻的实录固定，其余从原始位置选例。"""
    check(index['source']==v['source'] and index['batch']==v['batch'] and index['snapshot']==snapshot
          and index['counts']==v['coverage'],'快捷入口与本次关闭快照不符')
    rows=unique(index['rows'],'slot')
    links=[]
    for status,kind,n in [('失败','补测',4256),('未触发','原始',None),('证据不足','诊断',4252),
                          ('不支持','原始',None),('待接入','原始',None),('延期','原始',None)]:
        if n is None:
            n=min((k for k,r in rows.items() if r['kind']==kind and r['status']==status
                   and (status!='未触发' or r.get('triggered') is False)),default=None)
        row=rows.get(n)
        check(row and row['kind']==kind and row['status']==status,f'快捷入口缺少{kind}{status}位置')
        token=row.get('token')
        if status in ('失败','未触发','证据不足'):
            check(token and v['records'].get(token,{}).get('position')==n
                  and recordings.get(token,{}).get('slot')==n,f'{n} 快捷入口与录制位置不符')
            rec=recordings[token]
            if n==4252:
                check(row['platform']=='证据不足' and rec['decision_ms'] is None and rec['last_ms']==182250,
                      '4252 首帧入口或末帧不符')
            elif n==4256:
                check(row['platform']=='通过' and row['triggered'] is True and rec['decision_ms']==1550
                      and rec['key_frames'].get('dispatch')==2250
                      and {'cpu_pct','jerk'}<=set(rec['failed_metrics'])
                      and row['flags'].get('cpu_pct',{}).get('ms')==1550
                      and row['flags'].get('jerk',{}).get('ms')==41700,'4256 判定、派发或超限项时刻不符')
        else:
            check(not token,f'{n} 未执行示例混入实录')
        label=status if kind=='原始' else kind+status
        links.append(f'[{label} {n}](review.html#slot={n})')
    return '快速定位　'+'　·　'.join(links)


def collect(path):
    from desktop_index import validated
    from desktop_review import RUNS, review_id
    from critical_review import collect as critical, publish as verify_critical
    from investigation_review import collect as investigate, publish as verify_investigations
    prerequisites()
    v,ck,reports,links=load_reports(path)
    stage=read(HERE/'stage-review.json')
    source=v['source']
    check(stage['source']==source and stage['budget']['used_ns']==ck['representative']['used_ns']
          and read(HERE/'acquisition-audit.json')['segments'][-1]['source']==source
          and read(HERE/'lease-{}.json'.format(source))['records']==digest(ck['records']),
          '采集与控制复核来源不符')
    import sampling_review as sampling
    changed=[]
    windows=sampling.collect(HERE,source,HERE/'sampling-stamps.json',changed)
    check(windows==read(HERE/'sampling-review.json') and windows['ledger']==v['ledger']
          and (HERE/'sampling-review.md').read_text()==sampling.render(windows),
          '采样窗口核对与当前关闭点或历史时刻旁证不符')
    items=[original(source,cat) for cat in CATEGORIES]
    totals=verify_totals(items,v,stage)
    sections=reports['九类专项']
    chains=repeats(sections,v)
    investigations=investigate(path)
    verify_investigations(investigations,HERE,True)
    check(investigations['source']==source and investigations['ledger']==v['ledger']
          and not investigations['awaiting_recheck'] and not investigations['signed_off'],
          '补测仍有待执行项或缺证追查来源不一致')
    record=critical(HERE,source)
    verify_critical(record,HERE,True)
    risk=critical_coverage(record,investigations)
    verify_contexts(record)
    for r in items:
        spec=sections[r['category']]
        c=spec['coverage']['original']
        for kind in ('diagnostic','retest'):
            r[kind]=spec['coverage'][kind]['executed']
        check(len(spec['groups'])==r['groups'] and r['counts']['recorded']+r['counts'].get('interrupted',0)==c['executed']
              and all(c[k]==r[k] for k in ('planned','valid','triggered','passed')),'专项原始位置与报告不符')
    index=build(path)
    shortcuts=quick_links(index,v,path.name,reports['基线版本']['recordings'])
    check((HERE/'category-review.md').read_text()==categories(index,v,sections)
          and (HERE/'failure-review.md').read_text()==failures(path),'逐类对账或失败表指向旧版')
    for key in ('narrow','follow','crossing','permit','dock','side','block','recovery'):
        report=read(HERE/f'{key}-review.json')
        check(report['source']==source and report['ledger']==v['ledger']
              and not report.get('pending') and report.get('snapshot',path.name)==path.name
              and (HERE/f'{key}-review.md').read_text()==import_module(key+'_review').render(report),
              key+' 专项仍有在途位置或不属于本次关闭点')
        if key=='block':
            block_coverage(v,ck,sections['S08'],next(r for r in items if r['category']=='S08'),report)
            terminal=terminal_coverage(v,ck,sections['S08'],stage,report,read(HERE/f'wait-terminal-{source}.json'))
            terminal['listener']=listener_coverage(v,ck,sections['S08'],stage,report,
                                                   read(HERE/f'listener-group-{source}.json'))
    check((HERE/'desktop.html').read_text()==validated(path),'实机入口与重新核对的屏幕凭证不符')
    proof=read(HERE/'desktop-review.json')
    demo=physical(v,proof,reports,path.name,review_id(RUNS/proof['viewer']))
    from waiting_audit import CURRENT, verify_change, verify_deployed, verify_shared_deployed
    pending=read(HERE/'waiting-audit.json')
    verify_change(pending,read(CURRENT))
    verify_deployed()
    verify_shared_deployed()
    check(digest(pending)=='00b80ca31c324895c4d6a74f61fa17388b014257a3a4f967b37027efc0761da3'
          and pending['groups']==27 and pending['originals']==81 and pending['status']=='待接入' and
          all(pending['positions'].get(r['category'],0)==r['counts']['waiting'] for r in items),
          '待接入依据与实际未执行位置不符')
    check(not any(s['unresolved'] or s['violations'] for s in v['stopped_safety']),'停派安全复核仍有未决项')
    return render(v,stage,totals,items,chains,demo,links,investigations,path.name,risk,terminal,shortcuts)


def render(v,stage,totals,items,chains,demo,links,investigations,snapshot,risk,terminal,shortcuts):
    cov=v['coverage']
    n=totals['recorded']+totals['interrupted']
    fail=cov['original']['algorithm'].get('失败',0)
    note=['# Q28-R1 代表性基线 · 实机复核入口','',
          '**待用户实机确认。** 本次使用单车 T100、P1.0.0 与 C1.0.0。'
          f"共封存 {len(v['records']):,} 份完整实录，另存 {len(v.get('interruptions',[]))} 份中断记录，其中原始 {totals['interrupted']} 份、"
          f"补测 {sum(q['kind']=='retest' for q in v.get('interruptions',[]))} 份。原始位置实跑 {n} 次，"
          f"有效 {totals['valid']} 次，触发 {totals['triggered']} 次，"
          f"算法判定失败 {fail} 次，通过 {totals['passed']} 次。"
          f"按冻结计划计算通过率为 {totals['passed']}/4,026（{totals['passed']/4026:.2%}）。"
          '该比例只记录计划内已通过的次数，不能用来估计未测条件的表现。','',
          '1. 先打开[实机点验页](desktop.html)。每类有演示截图和实际时刻，展开失败入口可查报告与回放。'
          '无实录的能力缺口请查看[不支持依据](desktop.html#gaps)。',
          '2. 用[逐位置索引](review.html)查条件、三次原始运行、补测关联与录制原件。'
          '需要逐帧操作时，按[复核指南](review-guide.md)和下方命令打开隔离回放。原始判定保持不变。',
          '3. '+('请先看[优先复核的安全证据](delivery4283/priorities.md)和[待查组](critical-review.md)。'
                 if snapshot=='snapshot-R1-4283' else '')
          +'核对[节点三要求](../../design-p2-planning/review/stage-3/plan.md#L1457)和下列例外。'
          '实际复核后请分别确认单 T100 牵引车头、九类场景与 P1 代表性基线，'
          '包括安全证据、失败回放、能力缺口与延期范围。如有疑问，请指出位置和时刻。'
          '[节点 6.3](../../design-p2-planning/tasks.md#L64)仍待你的确认。节点一和节点二已通过。'
          '当前停在实机复核，不启动 P2。','',
          shortcuts,'','## 九类专项','',
          '点击专项打开实机演示。实跑、有效、触发及通过均统计原始位置。诊断与补测另计。','',
          '| 专项 | 计划 | 实跑 | 有效 | 触发 | 通过 | 待接入 | 不支持 | 延期 | 诊断 | 补测 |',
          '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    # 逐类的附加数来自同一批次的专项报告，原始位置另从冻结清单和台账独立核定。
    for item in items:
        cat=item['category']
        counts=item['counts']
        note.append(f"| [{cat} {CATEGORIES[cat]}](desktop.html#{cat}) | {item['planned']} | {counts['recorded']+counts.get('interrupted',0)} | "
                    f"{item['valid']} | {item['triggered']} | {item['passed']} | {counts['waiting']} | "
                    f"{counts['unsupported']} | {counts['deferred']} | {item['diagnostic']} | {item['retest']} |")
    open_cases=[]
    for state in ('追加后仍未核清','仍待追查'):
        groups=[g['first'] for g in investigations['groups'] if g['state']==state]
        check(len(groups)==investigations['counts'].get(state,0), '调查组首或追查状态不符')
        refs='、'.join(f'[{g}](review.html#slot={g})' for g in groups)
        open_cases.append(f'  - {state}共 {len(groups)} 组'+('，组首为 '+refs if refs else '')+'。')
    note.extend([f"| **合计** | 4,026 | {n} | {totals['valid']} | {totals['triggered']} | {totals['passed']} | "
                 f"81 | 252 | 3,363 | {cov['diagnostic']['executed']} | {cov['retest']['executed']} |",'',
                 '## 证据边界与检查结果','',
                 '- **原始位置**　起点保留 100 次实跑，本轮选中 311 个，已接入并运行 230 个。'
                 '[27 组待接入](waiting-review.md)仍缺实际输入或回执，不能计作已证实不支持。'
                 '[252 个不支持位置](../evidence/formal/capability-gaps.md)有独立依据。'
                 '[3,363 个延期位置](deferred.jsonl)分别保留原因、原编号和后续补测条件。'
                 '总览的“采集中”指全量计划仍有 3,444 个位置留空，含 81 个待接入和 3,363 个延期。'
                 '本轮已接入的原始位置均已执行。',
                 *[f"- **局部规划重启**　[{r['slot']}](review.html#slot={r['slot']}) 的 {r['frames']:,} 帧锁定前缀止于 {r['last_ms']:,} 毫秒。"
                   f"缺 {r['missing_ms']:,} 毫秒末帧及完成凭证，只计{'原始' if r['kind']=='original' else '补测'}执行，不计有效、触发、通过或完整回放。"
                   f"[关联补测 {n}](review.html#slot={n}) 另计。"
                   f"[链末单车 {end} 的逐帧双观察及预算](../evidence/formal/lp-recovery-{end}.json)核对进程、端点与参数，"
                   "保留原判及缺少本次人工确认的限制。"
                   for r in v.get('interruptions',[]) for n in [{3943:4268,3945:4276,4276:4277}[r['slot']]]
                   for end in [4277 if n==4276 else n]],
                 f"- **复现与补测**　{v['diagnostic_groups']} 组三次原始总判定不一致，每组另跑七次。"
                 f"{len(chains)} 个补测起点均追到最后一次平台有效的独立运行。"
                 '原判与单项指标变化详见[稳定性对账](category-review.md)。',
                 f"- **缺证追查**　总览列出 {v['representative']['investigations']} 组调查。"
                 f"另有 {investigations['supplementary']} 组仅附加位置需要追查。"
                 '按[条件与关键帧](investigation-review.md)核对原始三次、诊断、补测、原判依据及待查事项。'
                 '若关键安全场景仍有未解释的重大缺证，须先查清才能签认。',
                 *open_cases,
                 f"- **触发与安全边界**　[逐组检查](critical-review.md)覆盖上述 {risk['groups']} 组、{risk['runs']} 次实录，"
                 f"其中 {risk['stopped']} 次停派另做安全复算。"
                 +('须先核查安全记录异常或缺项的位置 '+ '、'.join(map(str,risk['conflicts']))+'。'
                   if risk['conflicts'] else '已发生的运动未见碰撞、越界等适用安全项冲突。')
                 +'未触发后的行为仍缺直接证据，不能据此认定该行为安全或 P1 不支持。',
                 '  - 对照[静障与邻车交互](trigger-context.md)、[窄道停车与实收控制](s03-context.md)'
                 '和[区域回调与停因](permit-review.md#区域识别放行和独立停因)，区分未达触发条件、实测保护和未证实的行为。',
                 f"- **停派与安全**　逐条核对 {len(v['stopped_safety'])} 份停派安全记录，"
                 '未发现未决区间或违规记录。该检查只覆盖具有完整回放的停派实录。其他原始结果、性能超限和控制保护见'
                 '[失败复核](failure-review.md)、[月台](dock-review.md)、[阻塞](block-review.md)和[恢复](recovery-review.md)。',
                 f"- **持续阻塞末帧**　[Q26.1 逐车复核（组首 3682）](wait-terminal-{v['source']}.json)保留此前 {terminal['prior']} 次原判，"
                 f"另核对增加末帧收取后的 {terminal['runs']} 次实录。"
                 '[4252](review.html#slot=4252) 的[两份日志与实收记录](../evidence/formal/wait-count-4252.json)'
                 '显示，最后一个控制周期的三行日志在末帧结束前产生，位于整行读取边界外。'
                 '录制缺少该周期的错误码和等待回调，平台与算法均保留证据不足。'
                 '见[停派安全复算](../evidence/formal/safety-4252.json)、[补测依据](../evidence/formal/repair-4252.json)'
                 '和[独立补测 4257](review.html#slot=4257)。'
                 '[4253](review.html#slot=4253) 各话题实收与分支相符，无末帧外分支。'
                 '逐周期核对发现 1,409 对先收到等待、14 对先收到错误码，保留原判及顺序差异。'
                 f"末帧报告的规范化摘要为 `{terminal['sha256']}`。",
                 f"- **暂停与恢复**　[Q26.8 同组核验](listener-group-{v['source']}.json)包含三次原始、七次诊断和三次补测。"
                 "3801、4265、4259 均保留两项证据不足。4259 的第 1,822 个周期缺少两路实收。"
                 "新部署按 4267、4260、4261 单独关段，随后核对其余三次诊断。"
                 f"报告的规范化摘要为 `{terminal['listener']}`。",
                 '- **性能**　从[按指标复算](failure-review.md#按指标复算)打开 CPU 或 P95、P99 超限的位置与时刻。'
                 '按[采集来源和 S 实现摘要](stage-review.md#预算与各副本依据)区分平台变更。'
                 '协调器常规步长等待和模块超时率分别核对。系统时钟跳变时查[单调时钟复算](clock-s-q11-8d6mcwwv.json)。'
                 '早期 48 对相邻实采存在前车内置复核与后车采样交叠的迹象。'
                 '请查[涉及位置和时间依据](sampling-review.md)及[原始帧的 CPU 超限先后](delivery4283/cpu-order.md)。'
                  '现有记录无法排除或量化其他并行工作的干扰，10.12 的这项确认仍待核实。原值未调整。',
                 '- **控制保护**　[实收控制和同条件对照](category-review.md#运动相关控制时效与同条件对照)'
                 '列出拒控、状态过期和缺少有效触发对照的区间。受保护时段不能用来证明 P1 自主停车或恢复。',
                 f"- **实际桌面**　九类代表样本共 {demo['demos']} 个演示时刻，"
                 f"{demo['failures']} 个失败回放入口、{demo.get('interruptions',0)} 个中断说明、{demo['evidence']} 个证据不足入口和 {demo['gaps']} 项不支持依据均已点验。"
                 f"回放帧均为一台主车，最大平面位置偏差 {demo['worst_mm']:.3f} 毫米。"
                 '核对[实机凭证](desktop-review.json)及截图。',
                 '- **前置条件**　[七项平台检查](../evidence/first/s-q18-tohmrtp7/README.md)、'
                 '[九类条件](../evidence/conditions/README.md)、[试跑与补测](../evidence/pilot/index.md)、'
                 '[冻结参数和门限](prerequisites.json)与[三段准入](stage-review.md)分开保存。'
                 '同向左借的行为判定仅限已批准的 S01 和 S02 条件，独立方向授权仍未通过。',
                 f"- **采集用量**　关闭时本轮累计采集 {stage['budget']['used_ns']/3.6e12:.3f} 小时。"
                 f"累计上限 {stage['budget'].get('time_limit_h',24)} 小时。"
                 '派车前等待、离线复算与回放不计入采集时长。详见[原始预算和分段核对](stage-review.md)。','',
                 '## 六份报告与版本','',
                 '　·　'.join(f'[{name}]({links[name]})' for name in REPORTS),'',
                 f"关闭来源 `{v['source']}`，批次 `{v['batch']}`。"
                 f"[关闭凭证]({links['关闭断点']})和[复算凭证]({links['复算凭证']})可核对台账及各文件摘要。",'',
                 '## 在采集机打开只读回放','',
                 '本次实机点验已逐项检查回放入口。用户复核时，按[实机点验页](desktop.html)选取九类代表场景、失败及缺证位置即可。'
                 '在采集机的图形会话中，从项目根目录运行下列命令。入口检查采集服务和剩余空间，单独建立回放副本。'
                 '记下终端打印的 `s-replay-` 目录完整路径。','',
                 '```bash',
                 'export PYTHONPATH="$PWD/S:$PWD/S/maps:$PWD/S/tools/tad_sim:$PWD/S/tools/tad_sim/probes"',
                 f"S/venv/bin/python -B S/tools/tad_sim/probes/formal_replay.py --source \"$PWD/S/runs/{v['source']}\" --snapshot {snapshot}",
                 '```','',
                 '从“播放”进入“项目录制”。待锁定录制列表显示、入口文字变为“正式基线报告与回放”后再点击。首次加载时按钮会移位。'
                 '在“九类专项”中选择专项，'
                 '展开对应条件与位置的“实录关键帧”，点击要复核的时刻。'
                 '在“失败用例”或“能力缺口”中核对相同位置的运行号、仿真时刻和车辆。'
                 '对照实机点验页区分模拟输入、算法回执和实际运动。','',
                 '- **4252 诊断**　在“能力缺口”点击“查看原始录制”，从首帧进入。'
                 '“回看进度”没有时刻输入框。将滑块拖到最右端，打开“运行分析”，'
                 '待“查看”显示末帧 182.25 s（182,250 ms），点“上一帧”回到 182.20 s（182,200 ms）。'
                 '对照[等待记录](../evidence/formal/wait-count-4252.json)，最后一条实收等待消息在此帧写入，'
                 '源戳为 182,150 ms。仅凭画面无法确认缺失的回调。',
                 '- **4256 补测**　在“失败用例”的超限项表点击“1550 ms”核对规划 SDK 进程 CPU 峰值，'
                 '早于任务派发的 2250 ms。点“退出回放”后重新打开该条目，点击“41700 ms”核对加加速度超限。','',
                 '全部复核后关闭主窗口，等待启动命令退出。'
                 '在同一终端运行下列命令，按提示粘贴刚才的目录路径。每份回放副本只需验源并登记一次。','',
                 '```bash','read -r -p "本次回放目录 " viewer && '
                 'S/venv/bin/python -B S/tools/tad_sim/probes/formal_replay.py --check "$viewer" && '
                 'echo "回放验源和空间登记完成"','```',''])
    return '\n'.join(note)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+',args.snapshot),'快照目录名不符')
    body=collect(EVIDENCE/args.snapshot)
    for page in re.findall(r'\]\(([^)#]+)',body):
        check((HERE/page).resolve(strict=True).is_relative_to(HERE.parents[3]) and (HERE/page).is_file(),
              '交接材料链接失效 '+page)
    target=HERE/'acceptance.md'
    if args.check:
        check(body==target.read_text(),'验收入口与实机或版本核验结果不符')
    else:
        target.write_text(body)
    print(target,args.snapshot,len(body))
