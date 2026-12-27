"""从关闭链核对待采集的原始位置、附加位置及预算。仅用于排期，不参与签发或准入。"""
import argparse
from collections import Counter, defaultdict
import json
from math import ceil
from statistics import median

from audit_capture import audit
from formal import BATCH, digest
from formal_archive import ReadLedger
from representative import check_source
from representative_budget import history, LIMIT, STATE
from representative_guard import time_limit
from representative_recheck import requests
from review_index import HERE, EVIDENCE, RUNS, check, read, source_directory


def classify(db, groups, plan, recovery):
    """从关闭库独立读取。补封待登记、普通补测和预计诊断不假造已签发的运行号。"""
    selected={n:g['cid'] for g in groups.values() for n in g['slots']}
    check(len(selected)==311 and len(groups)==104 and all(
        k==g['cid']==digest(g['condition']) for k,g in groups.items()),'选样集合或条件错配')
    waiting=[n for r in plan['blocked'] for n in r['slots']]
    check(len(set(waiting))==len(waiting)==plan['waiting_for_integration']
          and set(waiting)<=selected.keys(),'待接入位置重复或越界')
    blocked={selected[n] for n in waiting}
    eligible={cid:g for cid,g in groups.items() if cid not in blocked}
    check({n for k in blocked for n in groups[k]['slots']}==set(waiting),'同组待接入不完整')
    records={n:(cid,kind,result) for n,cid,kind,result in db.execute(
        'SELECT slot,cid,kind,json_extract(result,"$.algorithm") FROM slots WHERE batch=?',(BATCH,))}
    check({n for n,(_,k,_) in records.items() if k=='original'}==set(range(1,4027)) and
          all(records[n][0]==cid for n,cid in selected.items()) and
          all(records[n][2] is None for n in waiting),'计划分母、选样位置或待接入原判变化')
    pending={n:cid for n,cid in selected.items() if cid in eligible and records[n][2] is None}
    check(sorted(pending)==plan['available_originals'] and
          len(pending)+len(waiting)+plan['selected_executed']==311,'未执行原始位置对账')
    sides=defaultdict(list)
    for n,(cid,k,v) in records.items():
        if k!='original':
            sides[cid].append((n,k,v))
    planned={n:cid for cid,values in sides.items() for n,k,v in values if v is None}
    check(all(n>4026 and k in ('diagnostic','retest') for values in sides.values() for n,k,v in values)
          and set(planned.values())<=eligible.keys(),'附加位置跨组或越界')
    links={}
    if recovery:
        n,origin=recovery['retry'],recovery['slot']
        if origin in (3943,3945,4276):
            from representative_interruption import SLOTS
            inc=SLOTS[origin]
            check(n==inc.RETRY and recovery['interruption']==inc.PROOF and recovery['original']==inc.TOKEN
                  and recovery['active_ns']==inc.ACTIVE_NS and recovery['source']==inc.SOURCE
                  and records[origin]==(inc.CID,inc.KIND,'执行中断'),'中断与单车补测身份不符')
            inc.stopped(db)
        else:
            check(records[origin][2]=='证据不足','缺少原判证据不足的补封依据')
        check(n==plan['next']==max(records)+1 and records[origin][0] in eligible,'补封与待登记复测不符')
        links[n]=records[origin][0]
    ordinary={v['original']:v['cid'] for v in requests(db,eligible)}
    future={}
    for cid,g in eligible.items():
        values=[records[g['first']+j][2] for j in range(3)]
        known=[a for a in values if a is not None]
        count=sum(k=='diagnostic' for _,k,_ in sides[cid])
        check(count==(7 if len(known)==3 and len(set(known))>1 else 0),'诊断数与原三次总判不符')
        if len(known)==2 and len(set(known))==2:
            future[g['first']]=cid
    check(len(set(planned)|set(links))==len(planned)+len(links),'已登记和补封待登记重叠')
    return dict(original=pending,registered=planned,linked=links,recheck=ordinary,
                diagnostic_if_completed=future,waiting={n:selected[n] for n in waiting}),records


def window(group):
    condition=group['condition']
    if condition['category']=='S04':
        return condition['params'].get('observe_s',90)
    return 180


def hours(cars,groups,records,jobs,delays):
    """优先同类同观察窗实测。未满三次的类别沿用首段和短门组折算。"""
    samples=defaultdict(list)
    first=[]
    for v in cars:
        n=v['slot']
        cid,k,_=records[n]
        check(k==v['kind'] and cid in groups and v['elapsed_ns']>0,'采集时序与计划身份不符')
        cat=groups[cid]['condition']['category']
        seconds=v['elapsed_ns']/1e9
        samples[cat,window(groups[cid])].append(seconds)
        if cat in ('S01','S02'):
            first.append(seconds)
    check(first and delays and min(delays)>0,'缺少时间参照或车间时序重叠')
    ref=median(first)
    short_gate=[v['elapsed_ns']/1e9 for v in cars if v['slot'] in (652,653,654,*range(4110,4121))]
    reference=sorted([ref,median(short_gate) if short_gate else ref])
    narrow=[v['elapsed_ns']/1e9 for v in cars if 1429<=v['slot']<=1431]
    estimates=[]
    low=high=0
    for (cat,period),count in sorted(jobs.items()):
        recent=samples[cat,period][-24:]
        if len(recent)>=3:
            base=median(recent)
            if cat=='S03' and narrow:
                bounds=sorted([base,median(narrow)])
            else:
                bounds=sorted([base, max(base,sorted(recent)[ceil(.75*len(recent))-1])])
            method='同类近24次内中位数与第75百分位' if cat!='S03' else '窄道近24次内中位数与渐窄组中位数'
        else:
            bounds=[x*period/180 for x in reference]
            method='首段与短门组中位数，按观察窗比例折算'
        low+=count*bounds[0]
        high+=count*bounds[1]
        estimates.append(dict(category=cat,seconds=period,count=count,samples=len(recent),
                              assumed_s=[round(x,3) for x in bounds],basis=method))
    typical=median(delays)
    return dict(observations=estimates,active_h=[round(x/3600,3) for x in (low,high)],
                same_copy_intervals=len(delays),median_gap_s=round(typical,3),
                elapsed_h=[round((x+typical*sum(jobs.values()))/3600,3) for x in (low,high)])


def disk(budget,counts,extra):
    """沿用关闭账中的试跑及归档均值、附加档均值、预计副本和临时峰值，仅拆开待接入部分。"""
    f=budget['forecast']
    original=sum(f['by_category'][k]['mean_bytes']*v for k,v in counts.items())
    ref=f['reference']
    per=ref['mean_bytes']
    total=sum(counts.values())
    def scenario(add):
        costs=budget['bytes']+f['copies']*f['copy_bytes']+(total+add)*f['monitoring_per_run']
        if total+add:
            costs+=f['peak_increment']
        typical=costs+original+add*per
        peak=costs+max(original,total*per)+add*per
        return dict(additional_runs=add,projected_GiB=round(typical/2**30,2),
                    stress_GiB=round(peak/2**30,2),shortfall_GiB=round(max(0,typical-LIMIT)/2**30,2),
                    stress_shortfall_GiB=round(max(0,peak-LIMIT)/2**30,2))
    more=sum(ceil(total*ref[k]/ref['original']) for k in ('diagnostic','retest'))
    return dict(known=scenario(extra),historic_ratio=scenario(max(extra,more)),
                full_forecast_GiB=[round(f[k]/2**30,2) for k in ('projected_bytes','stress_bytes')])


def estimate(source):
    root=source_directory(source)
    ck=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    check_source(root,ck)
    plan=read(root/'next-stage.json')
    summary=read(root/'summary.json')
    closed=ck['representative']
    budget=summary['budget']
    chain=history(RUNS/'Q28-R1-budget.jsonl',True)
    line,=[v['data'] for v in chain if v['hash']==closed['budget']]
    check(all(line[k]==v for k,v in budget.items()) and budget['point']=='收尾' and
          source==budget['source']==summary['source'] and closed['used_ns']==budget['used_ns']
          and plan['next']==summary['next']==budget['slot'] and
          summary.get('recovery')==ck.get('recovery'),'预算或下一车与关闭点不一致')
    selected=read(HERE/'selection.json')
    ticket=read(root/'prepare')
    check(digest(selected)==ticket['selection'] and digest(ticket)==closed['ticket'],'选样或计时票据已变化')
    limit=time_limit(ticket)
    if 'time_extension' in ticket:
        check(budget['time_approval']==digest(ticket['time_extension']) and budget['time_limit_ns']==limit,
              '追加采集时限与关闭预算不符')
    groups={g['cid']:g for g in selected['groups']}
    with ReadLedger(root/STATE).transaction() as db:
        parts,records=classify(db,groups,plan,ck.get('recovery'))
    count=Counter(groups[cid]['condition']['category'] for cid in parts['original'].values())
    work=[cid for k,items in parts.items() if k!='waiting' for cid in items.values()
          for _ in range(7 if k=='diagnostic_if_completed' else 1)]
    jobs=Counter((groups[cid]['condition']['category'],window(groups[cid])) for cid in work)
    capture=audit(source)
    check(capture['executed']==budget['completed'] and
          capture['segments'][-1]['used_ns']==closed['used_ns'],'独立累计实测不符')
    cars=[v for s in capture['segments'] for v in s['cars']]
    gaps=[(b['start_ns']-a['sealed_ns'])/1e9 for s in capture['segments'] if s['stage']>0
          for a,b in zip(s['cars'],s['cars'][1:])]
    timing=hours(cars,groups,records,jobs,gaps)
    return dict(source=source,checkpoint=digest(ck),budget=closed['budget'],originals=dict(count),
                positions={k:sorted(v) for k,v in parts.items()},expected_runs=len(work),
                note='recheck 对应原位置，diagnostic_if_completed 为组首，预计各七次。等待接入不计入排期。'
                     '同副本车间间隔已计入，后续新异常、再准入、切段、报告及演示另计。',
                remaining_h=round(max(0,limit-budget['used_ns'])/3.6e12,3),timing=timing,
                **(dict(time_limit_h=limit//3_600_000_000_000) if 'time_extension' in ticket else {}),
                remaining_GiB=round(budget['remaining_bytes']/2**30,2),
                disk=disk(budget,count,len(work)-sum(count.values())))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    report=estimate(args.source)
    path=HERE/f'estimate-{args.source}.json'
    if path.exists():
        check(read(path)==report,'估计与已保存的独立对账不符')
    elif args.save:
        with path.open('x') as output:
            json.dump(report,output,ensure_ascii=False,indent=2,allow_nan=False)
            output.write('\n')
    print(report['source'],report['originals'],report['expected_runs'],report['timing']['active_h'],
          report['timing']['elapsed_h'],report['disk']['known'],report['remaining_h'],report['remaining_GiB'])
