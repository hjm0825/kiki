"""Q26.8 关闭后逐车复核。仅输出本车证据，不签发、补采、改判或代替整组复核。"""
import argparse
from collections import Counter
import json
from math import isfinite
from pathlib import Path

from acceptance_review import block_pause
from audit_capture import capture
from audit_lease import windows
from critical_review import safety, SAFETY
from failure_review import metric_check
from review_index import EVIDENCE, METRICS, check, digest, read, sha, source_directory
from sampling_review import verify_car
import wait_pause_review as pause_review
import wait_retry_4265 as retry


def ruleset():
    from formal import APPROVAL
    approval = read(EVIDENCE/'scope-approval.json')
    raw = (EVIDENCE/'rules.json').read_bytes()
    rules = json.loads(raw)
    check(digest(approval)==APPROVAL and approval['approved'] is True
          and sha(raw)==approval['files']['rules.json'] and rules['metrics'].keys()==METRICS.keys(),
          '非审定版本的六维门限')
    return rules


def metrics(n, result, rules):
    from representative_verdict import applicability
    v = result['review']
    m = result['metrics']
    sweep = v['sweep']
    check(result['rule_version']==rules['version'] and result['condition']==retry.CID
          and result['frame_count']==v['count']==sweep['frames']==sweep['intervals']+1
          and sweep['unresolved']==v['unresolved_sweep'] and result['last_ms']==50*sweep['intervals'],
          '审定版本、条件、扫掠或时长错位')
    excluded=applicability(dict(category='S08',clause='Q26.8'),v)
    failures={k:m[k]['ms'] for k in SAFETY if m[k]['value']}
    for k in failures:
        excluded.pop(k,None)
    check(excluded==result['not_applicable'] and failures==result['actual_failures']
          and (not failures or result['algorithm']=='失败'),'安全失败或不适用范围错位')
    failed=metric_check(result,rules['metrics'],n)
    pending=sorted(k for k,x in result['verdicts'].items() if x in ('待判定','证据不足'))
    check(pending==sorted(v['pending_metrics']) and
          (result['algorithm']!='通过' or not (failed or pending or sweep['unresolved'] or v['issues'])
           and result['triggered'] is True and result['obligations'] is True),'缺少待判指标或总判与证据冲突')
    perf={k:dict(value=m[k]['value'],samples=m[k]['samples'],ms=m[k]['ms'],unit=m[k]['unit'],
                 verdict=result['verdicts'][k],limit=rules['metrics'][k]['limit'])
          for k in ('cpu_pct','planning.p95','planning.p99','control.p95','control.p99','jerk')}
    safety_keys=(*SAFETY,'clearance')
    safety_open=[k for k in safety_keys if k in pending]
    return dict(rule_version=rules['version'],failed=failed,pending=pending,performance=perf,
                safety_open=safety_open,safety_values={k:m[k] for k in safety_keys},
                safety=safety(n,result,None),sweep=sweep,not_applicable=excluded,issues=v['issues'],
                obligations=result['obligations'],reason=result['reason'],reason_ms=result['ms'])


def pause_claim(n, result):
    v=result['review']
    detail=v['details']
    w=detail['waiting']
    pause=detail['clock_pause']
    block_pause(n,result,dict(pause=pause,marks=v['frames'],calls=w['calls'],periods=w['intervals_ms'],
                             groups=w['groups'],stops=[dict(confirmed_ms=s['confirmed']) for s in detail['stops']]))
    return pause


def numeric(x):
    return type(x) in (float,int) and isfinite(x)


def movement(samples, result, pause):
    """复用全段时效核对，再逐帧查刹车与油门。CPU 取首次达到峰值的实测区间右端。"""
    counts=Counter()
    cpu=[]
    observed=[]
    concerns=[]
    held=pause['receipt'].get('frozen',{}).get('ms')
    after_motion=None
    def scan():
        nonlocal after_motion
        for f in samples:
            t=f['sim_ms']
            c=f['control']
            age=c['lease_age']
            value=f['resources'].get('cpu_pct')
            if t or value is not None:
                check(numeric(value) and value>=0, f'{t} ms CPU 原始样本缺失或异常')
                cpu.append((value,t))
            denied=(age['wall_only_expired'] or age['confirming_renewal'])
            accepted=c['accepted']
            counts[c['reason']]+=1
            check(type(accepted) is bool and type(c['sequence']) is int
                  and all(type(age[k]) is bool for k in ('wall_only_expired','confirming_renewal'))
                  and all(numeric(c[k]) for k in ('throttle','brake','steer')),
                  f'{t} ms 控制或授权标志错误')
            if accepted:
                check(c['reason']=='accepted' and c['sequence']>0 and not denied
                      and numeric(age['sim_ms']) and -.001<=age['sim_ms']<=500
                      and numeric(age['wall_ms']) and 0<=age['wall_ms']<=500,
                      f'{t} ms 无有效授权却接受控制')
            else:
                check(c['reason']!='accepted' and c['sequence']==0 and c['source_ms'] is None
                      and c['throttle']==c['steer']==0 and c['brake']==1
                      and (not denied or c['reason']=='control_not_allowed'),
                      f'{t} ms 拒控与制动、油门或授权原因矛盾')
            if held is not None and t>=held:
                if abs(f['speed'])>.05 and after_motion is None:
                    after_motion=t
                if t<=held+1000:
                    observed.append(dict(ms=int(t),stamp=f['monotonic_ns'],speed=f['speed'],
                        accepted=accepted,age=age,sequence=c['sequence'],brake=c['brake'],reason=c['reason'],
                        throttle=c['throttle'],source_ms=c['source_ms']))
            yield f
    spans,stale=windows(scan(),result['frame_count'])
    check(dict(counts)==result['review']['control_gate'],'原判全段控制原因错位')
    value,at=max(cpu,key=lambda p:p[0])
    m=result['metrics']['cpu_pct']
    check((value,at,len(cpu))==(m['value'],m['ms'],m['samples']),'CPU 峰值、首次出现时刻或样本数不符')
    denied_motion=[t for s in spans for t in s['moving']]
    braked=[b for s in spans for b in s['braked']]
    if denied_motion or braked or any(x['moving'] for x in stale):
        concerns.append('全程存在运动拒控、一步制停或运动状态过期，须按原帧复核')
    proof=dict(controls=dict(counts),cpu=dict(value=value,ms=at,samples=len(cpu),
               relative_to_hold_ms=None if held is None else at-held,relative_to_end_ms=at-50*(result['frame_count']-1)),
               lease_windows=len(spans),
               lease_sha256=digest(spans),moving_denied_ms=denied_motion,braked=braked,stale=stale,
               concerns=concerns)
    if held is None:
        concerns.append('本次未触发冻结，无暂停保护实测')
        return dict(proof,pause=None)
    view=[{k:v for k,v in x.items() if k not in ('throttle','source_ms')} for x in observed]
    check(digest(view)==digest(pause['controls']),'暂停控制与实际全段录制不符')
    after=observed[1:]
    first=next((q for q in after if q['accepted']),None)
    rejected=[q for q in after if not q['accepted']]
    if not rejected or after[0]['accepted'] or not first:
        concerns.append('恢复一秒窗口内未核清首次拒控至重新接收控制的过程')
    if first and (first['sequence']<=observed[0]['sequence'] or any(x['ms']>first['ms'] for x in rejected)):
        concerns.append('首次恢复控制未更新序号或恢复后再次拒控')
    if any(not (x['age']['wall_only_expired'] or x['age']['confirming_renewal']) for x in rejected):
        concerns.append('存在未由墙钟失效或续租确认解释的恢复后拒控')
    for q in after:
        a=q['age']
        if numeric(a['wall_ms']) and numeric(a['sim_ms']):
            check(a['wall_only_expired'] is (a['wall_ms']>500 and -.001<=a['sim_ms']<=500),
                  '恢复后授权墙钟过期标志与时龄不符')
        else:
            concerns.append('恢复后未记录有效授权时龄')
            break
    if after_motion is not None:
        concerns.append('停稳冻结后再次运动，须核清通行依据')
    return dict(proof,pause=dict(held_ms=held,window_end_ms=after[-1]['ms'],rejected=rejected,
        first_accepted=first,first_motion_ms=after_motion,peak_speed_mps=max(abs(x['speed']) for x in after),
        min_brake=min(x['brake'] for x in after),max_throttle=max(x['throttle'] for x in after)))


def after_frame(root,slot,token,waiting,facts):
    """S 复算使用完整监测，不能拿发车时两个锚点的时间范围代替。"""
    from representative_wait_window import verify_after
    window=facts['window']
    count=window['after_end_waits']
    check(type(count) is int and count>=0 and window['unread_before_end']==0,'末帧等待数或未读分支异常')
    if 'after_frame' not in waiting:
        check(count==0 and facts['after_frame'] is None,'末帧外存在等待分支却无对应回执')
        return dict(applicable=False,status='不适用',after_end_waits=0)
    tail=waiting['after_frame']
    check(isinstance(tail,dict) and count>0 and count==tail['after_calls']
          and facts['after_frame']['calls']==count and facts['after_frame']['proof']==digest(tail),
          '末帧外等待次数或凭证摘要与独立复核不符')
    bounds=verify_after(root,slot,token,waiting)
    check(isinstance(bounds,list) and len(bounds)==2 and all(type(x) is int for x in bounds)
          and 0<bounds[0]<=bounds[1] and digest(bounds)==digest(window['wall_bounds_ns']),
          'S 与独立复核的双路末帧墙钟范围不符')
    return dict(applicable=True,status='已交叉核实',after_end_waits=count,
                wall_bounds_ns=bounds,dispatch_wall_bounds_ns=tail['wall_bounds_ns'])


def current_job(root,jobs,part,ticket):
    stop=part['validation']
    offset=stop['offset']
    retry.validation_limit(ticket,offset)
    slot,kind,rep=retry.VALIDATION[offset]
    check(ticket['out']==root.name==part['source'] and stop['limit']==1
          and stop['archived']==[slot] and stop['origin']=='指定归档次数'
          and part['independent_reviews']['verified']==1 and len(part['cars'])==1
          and [(e['slot'],e['kind'],e['rep']) for e,_ in sorted(jobs,key=lambda x:x[0]['slot'])]
             ==sorted(retry.VALIDATION[:offset+1]),'三票各一车的来源、次序或已锁定前缀不符')
    selected=[(e,r) for e,r in jobs if r['source']==root.name]
    check(len(selected)==1,'本票未执行或执行不止一车')
    entry,rec=selected[0]
    car=part['cars'][0]
    check((entry['slot'],entry['kind'],entry['rep'])==(slot,kind,rep)
          and car['slot']==rec['slot']==slot and car['token']==rec['token']
          and car['platform']==entry['result']['platform']=='通过'
          and all(e['result']['platform']=='通过' for e,r in jobs),'本票未通过平台核验或前序存在未核清原判')
    return car,entry,rec


def audit(source):
    from history import read_run
    root=source_directory(source)
    check(root.resolve()==root,'来源路径不符')
    current=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    ticket=read(root/'dispatch')
    check(current['source']==source and root.name==ticket['out'] and current['previous']==ticket['source']
          and current['before_after_equal'] and not current['pending_attempts'] and not current['services']
          and current['implementation']==ticket['implementation'],'仅支持已关闭的同版本实采副本')
    previous=source_directory(current['previous'])
    old=read(EVIDENCE/f'checkpoint-R1-{previous.name}.json')
    count=len(old['records'])
    retry.validation_limit(ticket,count-retry.PRIOR_RECORDS)
    part=capture(root,current,count,read(EVIDENCE/'checkpoint-103.json')['source'])
    retry.check_successor(old,current,ticket,part['cars'])
    if previous.name==retry.SOURCE:
        retry.check_environment(root,ticket,old,read(root/'S/runs/tad-sim/representative-migration.json'))
    jobs,closed=pause_review.closed(root)
    car,entry,rec=current_job(root,jobs,part,ticket)
    slot,token=entry['slot'],rec['token']
    result=entry['result']
    performance=verify_car(root,EVIDENCE,car,rec)
    report=metrics(slot,result,ruleset())
    claim=pause_claim(slot,result)
    facts=pause_review.verify(root,entry,rec)
    check(facts['source_time']['ok'] is True and digest(claim)==facts['clock_pause']['sha256']
          and facts['ready']==digest(read(root/f'timing/{slot}.ready')),'源时序、冻结或独立就绪凭证不符')
    waiting=result['review']['details']['waiting']
    tail=after_frame(root,slot,token,waiting,facts)
    run=read_run(root/'S/runs/tad-sim/runs',token)
    check(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==slot
          and run.manifest['frame_count']==result['frame_count']
          and sha((run.path/'manifest.json').read_bytes())==rec['manifest_sha256'],'复核期间本车原件变化')
    protection=movement(run.frames({'control'}),result,claim)
    concerns=list(protection['concerns'])
    if report['safety']['violations'] or report['sweep']['contacts'] or report['sweep']['unresolved']:
        concerns.append('原判存在安全事件、扫掠接触或未决区间')
    return dict(source=source,slot=slot,token=token,implementation=ticket['implementation'],
                previous=current['previous'],ledger=closed['ledger'],ticket=digest(ticket),
                validation=part['validation'],sampling=performance,wait=facts,
                after_frame=tail,metrics=report,protection=protection,concerns=concerns,
                scope='single_car',signed_off=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--check',type=Path,help='重算并核对同车离线复核 JSON')
    args=parser.parse_args()
    doc=audit(args.source)
    if args.check:
        check(digest(doc)==digest(read(args.check)),'同车复核结果不一致')
    print(json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False))
    return int(bool(doc['concerns']))


if __name__=='__main__':
    raise SystemExit(main())
