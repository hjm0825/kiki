"""Recompute the P2 milestone from original S archives, never from a case's label."""
import argparse
from collections import Counter
from contextlib import contextmanager, ExitStack
import csv
import fcntl
import io
import json
import os
from pathlib import Path
import tempfile
import sqlite3

from site_map import SiteMap
from P2.adapters.simulation.candidate import sha
from P2.adapters.simulation.scenarios import NAMES, PROJECT, S, SITE, STEP, digest, scenario, vehicle
from P2.tests.assessment import comparison, functional, metrics, receipt_audit
from .capture import ENGINE_FILES, frozen_inputs
from .catalog import Catalog, read, require


def directory(path, kinds):
    folder=path.resolve(strict=True)
    require(folder.parent==(S/'runs').resolve() and folder.is_dir() and
            folder.name.startswith(kinds),'只接受本项目 S/runs 下的独立 P2 目录')
    return folder


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


@contextmanager
def after_collection(state):
    with (S/'runs/.p2-mvp.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        # A crashed coordinator can leave an active token. Never edit the
        # marker, and never read through a live SDK/diagnostics writer.
        with ExitStack() as holders:
            root=state/'runs'
            for marker in (*root.glob('*/.writer'),*root.glob('.diagnostics-*')):
                try:
                    writer=holders.enter_context(marker.open('rb'))
                    fcntl.flock(writer,fcntl.LOCK_SH|fcntl.LOCK_NB)
                except FileNotFoundError:
                    continue
            yield


def preserve(path,content):
    # Do not replace a pre-existing result, even on a retry after interruption.
    if path.exists():
        require(path.is_file() and not path.is_symlink() and path.read_bytes()==content,
                '新计算结果与已有证据有差异，保留原文件 '+str(path))
        return
    with tempfile.NamedTemporaryFile(dir=path.parent) as draft:
        draft.write(content)
        draft.flush()
        os.fsync(draft.fileno())
        os.link(draft.name,path,follow_symlinks=False)


def encode(value):
    return (json.dumps(value,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2)+'\n').encode()


def check_host(state,catalog):
    try:
        status=_check_host(state,catalog)
        if (state/'active.json').is_file() and read(state/'active.json')['token']:
            status['ok']=False
            status['issues'].append('有未正常关闭的派发标记，保留已完成实录，不核准性能')
        return status
    except (KeyError,IndexError,OSError,TypeError,ValueError,ArithmeticError) as exc:
        path=state/'host.jsonl'
        return dict(ok=False,issues=['主机采样或区间证据不足 '+str(exc)],
                    sha256=sha(path) if path.is_file() else None)


def _check_host(state,catalog):
    samples=lines(state/'host.jsonl')
    require(len(samples)>1 and samples[0]['kind']=='host' and samples[-1].get('end'),
            '缺少头尾主机采样')
    issues=[]
    clocks=[s['monotonic_ns'] for s in samples]
    gaps=[(b-a)/1e6 for a,b in zip(clocks,clocks[1:])]
    if min(gaps)<=0 or max(gaps)>2500:
        issues.append('主机采样存在乱序或超过 2.5 秒的空隙')
    if not samples[0].get('exclusive'):
        issues.append('工程采集未持有独占测量锁')
    if 'sample_seq' in samples[0] or getattr(catalog,'freeze',{}).get('versions',{}).get('planning',{}).get('interface')=='p2-simulation-v3':
        proof=samples[-1].get('host_queue',{})
        if not (all(r.get('sample_seq')==i for i,r in enumerate(samples)) and
                proof.get('submitted')==proof.get('committed')==len(samples)-2 and
                proof.get('version')==1 and proof.get('period_s')==1 and
                0<=proof.get('peak_pending',-1)<=proof.get('capacity',-2)):
            issues.append('主机采样队列或序号未通过核验')
    monitors=all('processes' in s for s in samples)
    components={'txsim-local-ser','txSimTraffic','txsim-module-la','p2_sim'}
    if not monitors:
        issues.append('未监测并行实例')
    counts=Counter()
    for s in samples:
        for key,n in s.get('processes',{}).items():
            counts[key]=max(counts[key],n)
    if monitors and (any(counts[x]!=1 for x in components) or set(counts)-components):
        issues.append('仿真进程缺失、重叠或出现其他编译测试任务')
    prev=clocks[0]
    slots=[]
    dispatch=catalog.dispatched()
    if list(dispatch)!=catalog.slots:
        issues.append('派发缺项或顺序异常')
    for slot,token in dispatch.items():
        path=state/'sessions'/token/'interval.json'
        if not path.exists():
            issues.append('派发无完整区间 '+token)
            continue
        block=read(path)
        a,b=block['start_ns'],block['end_ns']
        if not prev<=a<b<=clocks[-1]:
            issues.append('调度区间重叠或不在主机采样范围 '+token)
        prev=b
        observed=[s for s in samples if a<=s['monotonic_ns']<=b]
        if monitors and not any(s['processes'].get('txsim-local-ser')==1 and
                                s['processes'].get('p2_sim')==1 for s in observed):
            issues.append('无单实例在场采样 '+token)
        slots.append(dict(run_id=token,**block,samples=len(observed)))
    utilization=[]
    for x,y in zip(samples,samples[1:]):
        dt=[b-a for a,b in zip(x['cpu_ticks'],y['cpu_ticks'])]
        if sum(dt)>0:
            utilization.append(100*(sum(dt)-dt[3]-dt[4])/sum(dt))
    require(utilization,'主机 CPU 计数不可复算')
    return dict(ok=not issues,issues=issues,observations=len(samples),intervals=slots,
                max_process_counts=dict(counts),maximum_gap_ms=max(gaps),sha256=sha(state/'host.jsonl'),
                load1_peak=max(s['load'][0] for s in samples),
                cpu_busy_mean_pct=sum(utilization)/len(utilization),cpu_busy_peak_pct=max(utilization),
                start_utc=samples[0]['utc'],end_utc=samples[-1]['utc'],
                hardware={k:samples[0][k] for k in ('system','python','cpus','model','clock_ticks')},
                limit='独占派发锁及逐秒主机采样。短于采样周期的外部干扰不能完全排除。')


def verify_inputs(catalog):
    state=catalog.state
    frozen=catalog.freeze
    official=frozen['repetitions']==3
    require(official==state.name.startswith('p2-mvp-') and
            frozen['repetitions'] in (1,3),'目录与冻结用途不匹配')
    require(frozen['vehicle']==vehicle() and frozen['step_ms']==STEP and
            frozen['versions']['control']['version']=='C1.0.0' and
            frozen['versions']['planning']['version']=='P2.0.0-MVP','车型、版本或步长不符')
    keys=list(NAMES) if official else list(catalog.conditions)
    ring=SiteMap.load(state,SITE)
    require(frozen['cases']==[scenario(ring,key) for key in keys],
            '重建的场景、地图连通性或事件与冻结输入不符')
    if official:
        policy=frozen_inputs(True)
        require(all(frozen[k]==v for k,v in policy.items()),'正式测量的规则或验收输入有变化')
        require(all(sha(PROJECT/'P2'/name)==expected
                    for name,expected in frozen['versions']['sources'].items()),
                '源快照与冻结候选不符')
    return official


def service_proof(catalog,run,frames):
    folder=catalog.state/'sessions'/run.run_id
    times=read(folder/'interval.json')
    early=read(folder/'service-ready.json')
    resume=read(folder/'resume.json')
    members=read(run.path/'sdk-members.json')
    require(early['pid']==members['planning']['pid'] and
            early['token']==resume['token']==run.run_id and early['ready'] is True and
            early['wire_version']==receipt_audit._wire_version(catalog.freeze['versions']) and early['domain']==156 and
            early['path']==frames[0]['p2']['control']['diagnostics']['service'] and
            times['start_ns']<=early['start_ns']<=early['end_ns']<=resume['before_resume_ns']
            <=frames[0]['resources']['wall_ns']<=frames[-1]['resources']['wall_ns']<=times['end_ns'],
            '服务未在本次发车前就绪或时序不可证')
    base='S/vendor/tadsim-1.0.0/opt/tadsim/resources/app/service/'
    require(run.manifest['snapshot']['native_engines']=={
        k:catalog.freeze['inputs'][base+k] for k in ENGINE_FILES},'原生引擎版本不符')
    return dict(**early,setup_ms=(early['end_ns']-early['start_ns'])/1e6,before_resume_ns=resume['before_resume_ns'])

SAFETY={'collision','boundary','clearance','unauthorized','wrong_restart'}
ARCHIVE=('manifest.json','sdk-members.json','sdk-execution.json','route.json',
         'diagnostics.blocks','history.db','sdk.blocks','audit.json')


def judge(row,f,q):
    checks=q['metrics']
    require(len(checks)==33 and len(q['service_metrics'])==16 and
            {k for k,m in checks.items() if m['dimension']=='安全性'}==SAFETY,'六维评估项不完整')
    violations=[k for k in SAFETY if checks[k]['verdict']=='失败']
    uncertain=sorted(k for k in SAFETY if checks[k]['verdict'] not in ('通过','失败')
                     and not (checks[k]['verdict']=='不适用' and
                              ((k=='clearance' and row['case_id'] not in ('M04','M05','M06'))
                               or (k=='wrong_restart' and row['case_id'] in ('M01','M02','M03','M04')))))
    row['safety']=dict(observed=bool(violations or f['violations']),
                       failed_metrics=sorted(violations),missing_metrics=uncertain,
                       known=not uncertain and q['continuous'] and row['audit']['ok'])
    last=row['last_ms']
    focus=f['at_ms']
    def valid(t):
        return isinstance(t,(int,float)) and not isinstance(t,bool) and 0<=t<=last and t%STEP==0
    markers=[]
    for scope,items in (('六维',checks),('服务分段',q['service_metrics'])):
        for name,m in items.items():
            if m['verdict']=='失败' and valid(m['ms']):
                markers.append(dict(label=scope+' '+name,at_ms=int(m['ms'])))
    if valid(focus):
        markers.append(dict(label='场景判定',at_ms=int(focus)))
    for key,t in f['events'].items():
        if key!='focus' and valid(t):
            markers.append(dict(label=key,at_ms=int(t)))
    if not f['ok']:
        status,why=f['verdict'],f['reason']
    elif violations:
        status,why='失败','安全指标超限 '+', '.join(sorted(violations))
        focus=checks[sorted(violations)[0]]['ms']
    elif uncertain or not row['safety']['known']:
        status,why='缺证','安全证据不足 '+', '.join(uncertain)
    else:
        status,why='功能符合',row['outcome']['reason']
        if q['failed_metrics']:
            status+=' · 指标超限'
            issues=q['failed_metrics']
            key=next((k for k in issues if valid(checks[k]['ms'])),None)
            if key:
                focus=checks[key]['ms']
            why+=' · 超限 '+', '.join(issues)
        elif q['missing_metrics']:
            status+=' · 指标缺证'
        if q['missing_metrics']:
            why+=' · 缺证 '+', '.join(q['missing_metrics'])
    row.update(functional=f,metrics=q,verdict=status,reason=why,
               at_ms=int(focus) if valid(focus) else row['at_ms'],
               evidence=dict(events=f['events'],markers=markers,issues=f['issues'],
                             diagnostics=q['failed_service_metrics'],gaps=q['missing_service_metrics'],
                             archive=row['raw_sha256'],interval=row['interval']))
    row['expected']=f['ok'] and row['safety']['known'] and not row['safety']['observed']


def recorded_hashes(run):
    return {name:sha(run.path/name) for name in ARCHIVE if (run.path/name).is_file()}


def protection_marks(frames):
    """Locate only a recorded revoke, its applied brake, and C1 stop confirmation."""
    previous=None
    waiting=False
    for frame in frames:
        p=frame['p2']
        ms=frame['sim_ms']
        permission=(p.get('decision') or {}).get('permission') or {}
        active=permission.get('move')
        control=p.get('control') or {}
        if previous and previous[0] is True and active is False:
            waiting=True
            yield dict(label='撤销行驶授权',at_ms=ms)
        if previous and previous[1]:
            applied=frame.get('control') or {}
            if (ms==previous[2]+STEP and applied.get('source_ms')==previous[2]
                    and applied.get('brake',0)>0 and applied['brake']==previous[3]
                    and applied.get('throttle')==0):
                yield dict(label='下一拍实际制动',at_ms=ms)
        denied=bool(previous and previous[0] is True and active is False)
        if waiting and active is False and frame['speed']==0 and (control.get('receipt') or {}).get('stopped') is True:
            yield dict(label='T100 模型停稳确认',at_ms=ms)
            waiting=False
        if active is True:
            waiting=False
        previous=(active,denied,ms,control.get('brake'))


def assess_one(catalog,row,counts=None):
    run=catalog.get(row['run_id'])
    raw=row['raw_sha256']=recorded_hashes(run)
    row['outcome']=run.outcome
    frames=list(run.frames())
    start,end=frames[0],frames[-1]
    diagnostic=run.channel('diagnostics',start['sdk_ms'],end['sdk_ms'])['samples']
    audit=receipt_audit.audit(run,frames)
    f=functional.evaluate(run,frames,audit)
    timed='adapters/simulation/deadline.py' in catalog.freeze['versions']['sources']
    q=metrics.evaluate(frames,run.manifest,diagnostic,
                       deadline_run=run if timed else None,counts=counts)
    if timed:
        row['deadline_evidence']=q['supplementary'].get('deadline_evidence',dict(
            verified=False,error='不能在不连续或身份不符的实录中确认时限'))
    require(q['rules_sha256']==catalog.freeze['gates']['rules'],'计划门限与实际评估器不符')
    folder=catalog.state/'sessions'/run.run_id
    row.update(last_ms=end['sim_ms'],frames=len(frames),audit=audit,interval=None)
    judge(row,f,q)
    if timed:
        for role in ('planning','control','dispatch'):
            key=role+'-deadlines.json'
            if (folder/key).is_file():
                raw['sessions/'+key]=sha(folder/key)
        if audit['ok']:
            row['evidence']['markers'].extend(protection_marks(frames))
    require(not read(run.path/'audit.json').get('error'),'原始 SDK 或控制端回执未通过')
    if run.manifest.get('mode')=='formal':
        from formal_writer import verify_queue, diagnostics_proof
        queues=read(run.path/'audit.json')['queues']
        require(queues['sdk']==verify_queue(run.manifest),'原生写入队列回执不符')
        diagnostics_proof(run,queues['diagnostics'])
        row['queues']=queues
    else:
        require(catalog.freeze['repetitions']==1,'验收缺少有序写入回执')
    interval=read(folder/'interval.json')
    for k in ('planning-reset.json','control-reset.json','control-stop.json','native-pose.json','interval.json'):
        raw['sessions/'+k]=sha(folder/k)
    if catalog.freeze['versions']['planning']['interface'] in ('p2-simulation-v2','p2-simulation-v3'):
        row['service']=service_proof(catalog,run,frames)
        for k in ('service-ready.json','resume.json'):
            raw['sessions/'+k]=sha(folder/k)
    row['evidence']['interval']=row['interval']=interval


def aggregate(rows):
    totals=Counter()
    dimensions={}
    for row in rows:
        totals['slots']+=1
        totals['dispatched']+=bool(row['run_id'])
        totals['recorded']+=row['complete']
        totals['expected']+=row.get('expected',False)
        totals['frames']+=row.get('frames',0)
        totals['triggers']+=row.get('functional',{}).get('triggered',False)
        safety=row.get('safety',{})
        totals['runs_with_safety_violations']+=safety.get('observed',False)
        totals['safety_unknown']+=not safety.get('known',False)
        q=row.get('metrics',{})
        totals['runs_with_failed_metrics']+=bool(q.get('failed_metrics'))
        totals['runs_with_missing_metrics']+=bool(q.get('missing_metrics'))
        totals['runs_with_service_overruns']+=bool(q.get('failed_service_metrics'))
        totals['six_dimensions_complete_and_within_limits']+=int(bool(
            row.get('expected') and len(q.get('metrics',{}))==33 and
            all(m.get('verdict') in ('通过','不适用') for m in q['metrics'].values())))
        totals['verified_pairs']+=row.get('audit',{}).get('applied_pairs',0)
        for m in q.get('metrics',{}).values():
            dimensions.setdefault(m['dimension'],Counter())[m['verdict']]+=1
    return dict(**totals,dimensions=dimensions)


def compute(state):
    catalog=Catalog(state)
    require(not (state/'assessment.json').exists() or read(state/'assessment.json').get('freeze_digest')==
            digest(catalog.freeze),'原有复算与冻结清单不一致')
    official=verify_inputs(catalog)
    host=check_host(state,catalog)
    rows=[]
    items=[item for item,_ in catalog.rows(use_assessment=False)]
    native=None
    counts={}
    if catalog.freeze['versions']['planning']['interface']=='p2-simulation-v3':
        from P2.tests.assessment.coordinator_counts import summarize
        identities=[dict(r,frames=catalog.get(r['run_id']).manifest.get('frame_count')
                         if r['complete'] else None) for r in items]
        native=summarize(state,identities)
        if native.get('stable_instances') is True:
            counts={r['run_id']:r for r in native['runs']}
    for item in items:
        row=dict(item)
        if row['complete']:
            try:
                assess_one(catalog,row,counts.get(row['run_id']))
            except (ArithmeticError,AttributeError,IndexError,KeyError,OSError,TypeError,ValueError,sqlite3.Error) as exc:
                # A report error does not destroy an otherwise playable recording.
                gap='证据未通过独立复算 '+repr(exc)
                failed=row.get('verdict')=='失败' or row.get('outcome',{}).get('status')=='failed'
                row.update(verdict='失败' if failed else '缺证',reason=row['reason']+' · '+gap,expected=False)
                row.setdefault('safety',{})['known']=False
                if 'functional' in row:
                    row['functional'].update(ok=False,verdict=row['verdict'])
                    row['functional']['issues'].append(dict(reason=gap,ms=None,kind='缺证'))
        rows.append(row)
        print(row['case_id'],row['repeat'],row['verdict'],row['reason'],flush=True)
    summary=aggregate(rows)
    gates=dict(functional_and_safety=bool(official and summary['expected']==summary['recorded']==36
                      and summary['triggers']==36 and not summary['safety_unknown']
                      and not summary['runs_with_safety_violations']),
               measurement_environment=bool(official and host['ok']),
               all_absolute_metrics=bool(official and summary['six_dimensions_complete_and_within_limits']==36),
               native_review='需另查双入口实测回执',portability='需另查 Linux 和 Windows 原生证据')
    report=dict(freeze_digest=digest(catalog.freeze),campaign=state.name,gates=gates,
                dispatch_sha256=sha(state/'dispatch.jsonl') if (state/'dispatch.jsonl').is_file() else None,
                official=official,host=host,
                summary=summary,runs=rows,comparison=comparison.compare(PROJECT,rows,source=state))
    if native is not None:
        report['native_counters']=native
        report['log_spool_sha256']=sha(state/'native-logs.jsonl') if (state/'native-logs.jsonl').exists() else None
    if not official:
        report['limit']='工程探针，仅供诊断，不计验收'
    else:
        report['limit']='仅评估本批实录。双入口实测和双平台核验须独立复核，不自动签认里程碑。'
    return report


def matrix(rows):
    f=io.StringIO()
    writer=csv.writer(f,lineterminator='\n')
    cols=('dimension','value','unit','limit','direction','verdict','samples','ms','reason','method')
    writer.writerow(['case_id','repeat','run_id','group','name',*cols])
    for row in rows:
        for group in ('metrics','service_metrics'):
            for name,m in sorted(row.get('metrics',{}).get(group,{}).items()):
                writer.writerow([row['case_id'],row['repeat'],row['run_id'],group,name,*[m[k] for k in cols]])
    return f.getvalue().encode('utf-8-sig')

def extra_playback(catalog,ids,proof):
    # Older engineering probes did not have a separate focus receipt. A formal
    # batch always requires it when a peak and a scenario event differ.
    focus={(t,p['at_ms']) for t,row in ids.items() for p in
           (row.get('evidence') or {}).get('markers',[])
           if p['label']=='场景判定' and p['at_ms']!=row['at_ms']}
    metrics={(t,key,m['ms']) for t,row in ids.items() if row['repeat']==1
             for group in ('metrics','service_metrics')
             for key,m in row.get('metrics',{}).get(group,{}).items()
             if m['verdict']=='失败' and m['ms'] is not None}
    evidence={}
    brakes={(t,p['at_ms']) for t,row in ids.items() for p in
            (row.get('evidence') or {}).get('markers',[]) if p['label']=='下一拍实际制动'}
    from P2.tests.native_review import decision_points
    decisions = {(token,ms): labels for token, item in ids.items()
                 for ms,labels in decision_points(item).items()}
    if catalog.freeze['repetitions']==3:
        for token, item in ids.items():
            if item['verdict'].startswith('失败') and item['at_ms'] < item['last_ms']:
                t = item['at_ms']
                control = catalog.get(token).at(t)['frame']['p2']['control']
                if control['reason']=='c1_lease_expired_or_withheld' and control['receipt']['accepted'] is False:
                    decisions[token,t] = ('C1 拒绝执行','运动租约已过期或未获放行','指令未受理')
                    decisions[token,t+STEP] = ('独立保护','前拍指令未确认采纳')
    for name,needed in (('focus',focus),('metric-clicks',metrics),('braking',brakes),
                        ('decisions',set(decisions))):
        path=proof/(name+'.jsonl')
        if catalog.freeze['repetitions']!=3 and not path.exists():
            continue
        rows=lines(path) if path.exists() else []
        found=set()
        for row in rows:
            packet=row['analysis']
            token=row['run_id']
            at=row.get('ms',row.get('at_ms'))
            item=ids[token]
            key=(token,row['metric'],at) if name=='metric-clicks' else (token,at)
            require(key in needed and key not in found and
                    (row['case_id'],row['repeat'])==(item['case_id'],item['repeat']),
                    '实测场景定位或指标入口重复、串场')
            found.add(key)
            if name=='metric-clicks':
                q=item['metrics']
                require(row['value']=={**q['metrics'],**q['service_metrics']}[row['metric']]['value'],
                        '超限实测值与指标不符')
            raw=packet['raw']
            view=row['view']
            frame=catalog.get(token).at(at)['frame']
            require(raw['token']==view['token']==token and raw['t']==view['t']==at
                    and view['visible'] and view['egos']==1 and view['error_m']<.02
                    and view['identity']==view['status']=='ok' and
                    all(raw[k]==frame[k] for k in ('x','y','speed','acceleration','jerk')) and
                    raw['control']==frame['p2']['control']['receipt'] and
                    raw['reason']==frame['p2']['decision']['permission']['reason'],
                    '定位实录、车体、决策或控制证据不符')
            if name=='decisions':
                p=frame['p2']
                d=p['decision']
                ctl=p['control']
                diag=ctl.get('diagnostics') or {}
                require(all(s in view['summary'] for s in decisions[key]) and
                        view['origin']==d.get('origin','') and
                        raw['applied']==frame['control'] and raw['brake']==ctl['brake'] and
                        raw['c1']==ctl['reason'] and raw['phase']==d['permission']['phase'] and
                        raw['pauses']==d.get('pauses') and raw['event_results']==d.get('event_results') and
                        raw['ld']==(d.get('constraints') or {}).get('reason') and
                        raw['lp']==(d.get('trajectory') or {}).get('reason') and
                        all(raw[k]==diag.get(k) for k in ('lease_received','lease_enabled')),
                        '桌面诊断与实际暂停、回执、障碍状态或控制执行不符')
                if ctl['reason']=='c1_lease_expired_or_withheld' and not ctl['receipt']['accepted']:
                    if diag.get('lease_received') is True and diag.get('lease_enabled') is False:
                        require('租约　已实收 · 未启用' in view['summary'], '租约实收与启用未区分')
                    require(diag.get('lease_gap_s') is not None or '实收间隔　缺测' in view['decision'],
                            '不能推断未实测的租约间隔')
                if item['verdict'].startswith('失败') and at==item['at_ms']+STEP:
                    prior=catalog.get(token).at(at-STEP)['frame']['p2']['control']
                    require(view['origin']=='independent_guard' and '由独立保护层处理' in view['summary'] and
                            prior['receipt']['accepted'] is False and raw['applied']['source_ms']==at-STEP and
                            raw['applied']['brake']==prior['brake']>0 and raw['applied']['throttle']==0 and
                            raw['applied']['accepted'] is False, '控制拒绝后实际施加来源不符')
            if name=='braking':
                previous=catalog.get(token).at(at-STEP)['frame']
                receipt=previous['p2']['control']
                before=row['before']
                require(before['visible'] and before['token']==token and before['t']==at-STEP
                        and before['identity']==before['status']=='ok' and before['egos']==1
                        and before['error_m']<.02 and raw['applied']==frame['control']
                        and raw['applied']['source_ms']==at-STEP
                        and raw['applied']['brake']==receipt['brake']>0 and raw['applied']['throttle']==0
                        and raw['stop_view']==frame['p2'].get('stop_view') and
                        raw['stop']==(frame['p2']['control'].get('diagnostics') or {}).get('stop'),
                        '撤权与实际制动不符')
                if ((receipt.get('diagnostics') or {}).get('stop') or {}).get('mode')=='controlled':
                    require('受控停车' in before['decision'] and '仅供停车' in before['decision']
                            and '制动量一致' in view['decision'],'独立停车见证或下一拍制动未显示')
            if item['case_id']=='M10' and at==5000:
                require('过期' in view['sensor'],'过期标记缺失')
        require(found==needed,'缺少场景关键帧或超限项实测回执 '+name)
        if rows:
            evidence[name]=dict(count=len(found),sha256=sha(path))
    return evidence


def playback(catalog,report,proof):
    items=lines(proof/'playback.jsonl')
    ids={x['run_id']:x for x in report['runs'] if x['complete']}
    current={r['run_id']:r for r,_ in catalog.rows() if r['complete']}
    require(set(current)==set(ids),'当前录制目录和原报告冲突')
    require(len(items)==len(ids) and {x['run_id'] for x in items}==set(ids),
            '两个回放入口的实测清单未完整覆盖可回放录制')
    verified=[]
    for record in items:
        token=record['run_id']
        t=record['at_ms']
        item=ids[token]
        require(all(record[k]==item[k] for k in ('case_id','repeat','at_ms','verdict')),
                '回放清单与报告行不匹配')
        run=catalog.get(token)
        issue=catalog.deadline_issue(report,item,run)
        require(not issue,issue)
        captured={k:v for k,v in item['raw_sha256'].items() if k in ARCHIVE}
        require(catalog.verify(run)[0] and recorded_hashes(run)==captured,
                '原始录制发生变化，请重新核对')
        frame=run.at(t)['frame']
        d=frame['p2']['decision']
        entries=record['entries']
        shown=entries['report']['shown']
        require(shown['verdict']==item['verdict']==current[token]['verdict'] and
                shown['recording']=='complete' and shown['run_id']==token and
                shown['enabled'] is True and shown['reason']==current[token]['reason'],
                '桌面报告的可回放状态、结论或原因与当前目录不一致')
        deadline=item.get('deadline_evidence')
        if deadline:
            observed=entries['report']['deadline']
            require('独立时限回执' in observed and '原生逐周期超时字段' in observed
                    and (deadline.get('native_flags')!='absent' or '未提供' in observed)
                    and (('已核验 '+str(item['frames'])+' 拍' in observed)
                         if deadline.get('verified') else '已核验' not in observed),
                    '桌面显示的逐周期回执不符')
        require(entries['report']['opened_ms']==t and entries['playlist']['opened_ms']==0,
                '报告和播放列表入口时间不符')
        for source in ('report','playlist'):
            v=entries[source]['view']
            a=entries[source]['analysis']
            raw=a['raw']
            require(v['token']==raw['token']==token and v['t']==raw['t']==t and
                    v['identity']==v['status']=='ok' and v['visible'] and v['egos']==1 and
                    0<=v['error_m']<.02 and v['path']==t//STEP+1 and
                    len(v['objects'])==len(frame['objects']) and
                    all(o['visible'] and 0<=o['error_m']<.02 for o in v['objects']),
                    '实测车辆或被录制对象不符')
            require(bool(v['gp'])==frame['p2']['gp']['ok'] and v['lp']==len(frame['trajectory']) and
                    (not v['lp'] or d['trajectory']['behavior']=='stop' or v['lpPixels']>0) and
                    all(s in v['decision'] for s in ('P2.0.0-MVP','C1.0.0',frame['p2']['control']['reason']))
                    and v['origin']==d.get('origin',''),'路线、轨迹、版本或决策不符')
            require(all(s in a['curves'] for s in ('实速','加速度','Jerk')) and
                    all(raw[k]==frame[k] for k in ('x','y','speed','acceleration','jerk')) and
                    raw['phase']==d['permission']['phase'] and raw['reason']==d['permission']['reason'] and
                    raw['control']==frame['p2']['control']['receipt'],'原始记录、时间轴或控制回执不符')
        verified.append(dict(run_id=token,at_ms=t,entries=['report','playlist'],
                             case_id=record['case_id'],repeat=record['repeat']))
    extras=extra_playback(catalog,ids,proof)
    return dict(verified=verified,complete=len(ids),planned=len(report['runs']),clicks=2*len(verified),extras=extras,
                proof=proof.name,proof_sha256=sha(proof/'playback.jsonl'),
                report_sha256=sha(catalog.state/'assessment.json'),freeze_digest=digest(catalog.freeze))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('state',type=Path)
    parser.add_argument('--playback',type=Path,help='核对对应批次的 S 原生桌面双入口实测回执')
    parser.add_argument('--check',action='store_true',help='只核验现有结果')
    args=parser.parse_args()
    state=directory(args.state,('p2-mvp-','p2-probe-'))
    with after_collection(state):
        if args.playback:
            catalog=Catalog(state)
            report=read(state/'assessment.json')
            require(report['freeze_digest']==digest(catalog.freeze),'报告与冻结条件不符')
            if 'adapters/simulation/deadline.py' in catalog.freeze['versions']['sources']:
                # The official click receipt binds the report, diagnostic packets,
                # raw kernel receipts, frozen inputs, source files and time windows.
                require(encode(compute(state))==(state/'assessment.json').read_bytes(),
                        '时限、原始采集或独立复算与现有报告不符')
            proof=directory(args.playback,'p2-review-')
            verified=playback(catalog,report,proof)
            payload={proof.name+'.json':encode(verified)}
            print('PLAYBACK',verified['complete'],verified['planned'],verified['clicks'])
        else:
            report=compute(state)
            payload={'metrics.csv':matrix(report['runs']),
                     'comparison.json':encode(report['comparison']),'assessment.json':encode(report)}
            print(report['summary'],report['comparison']['summary'],'HOST',report['host']['issues'])
        for name,data in payload.items():
            path=state/name
            if args.check:
                require(path.read_bytes()==data,'复算结果不一致 '+name)
            else:
                preserve(path,data)
            print('CHECKED',name,sha(path))


if __name__=='__main__':
    main()
