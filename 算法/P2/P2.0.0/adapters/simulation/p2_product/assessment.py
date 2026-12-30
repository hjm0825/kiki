"""Independent product assessment. Never resumes or edits a completed recording."""
import argparse
from collections import Counter
from contextlib import contextmanager,ExitStack
import fcntl
import json
import os
from pathlib import Path
import tempfile

from . import receipt_audit,metrics,coordinator_counts
from .candidate import S,ROOT,sha
from .scenarios import STEP,vehicle
from .capture import ENGINE_FILES,frozen_inputs
from .catalog import Catalog,read,require,RECORD_FILES,hash_file,secure,ERRORS,digest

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
    if monitors and (any(counts[x]!=1 for x in components) or set(counts)-components-{'p2_lp','s03_dds_pub'}
                     or counts['p2_lp']>1 or counts['s03_dds_pub']>1):
        issues.append('仿真进程缺失、重叠或出现其他编译测试任务')
    prev=clocks[0]
    slots=[]
    dispatch=catalog.dispatched()
    if list(dispatch)!=[n for n,c in catalog.cases.items() if c['supported']]:
        issues.append('派发缺项或顺序异常')
    isolated=set()
    publishers=set()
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
        c=catalog.cases[slot]
        if c.get('clause')=='Q21.15':
            from .cases.wall_proof import required, presence
            if required(catalog.freeze,c):
                binding=catalog.get(token).at(0)['frame']['s03_prediction']['binding']
                publishers.update(presence(binding,observed))
        from .lp_stall import matches
        deadline=matches(c)
        speed=bool(c.get('speed_exercise'))
        if (c['clause']=='Q27.6' and c['condition']['params'].get('module')=='LP') or deadline or speed:
            children=set()
            identities=set()
            for sample in observed:
                tree=sample.get('planning_tree',{})
                for identifier,child in tree.items():
                    if child['name']!='p2_lp':continue
                    parent=tree.get(str(child['parent'])) or {}
                    if parent.get('name')!='p2_sim' or parent.get('start_ticks',0)>child['start_ticks']:
                        issues.append('LP 不是当前私有规划进程子实例 '+token)
                        continue
                    children.add(child['start_ticks'])
                    identities.add((identifier,child['start_ticks'],child['parent'],parent['start_ticks']))
                    isolated.add(sample['monotonic_ns'])
            if deadline or speed:
                # The recorded PIDs belong to the SDK namespace. Bind their
                # kernel start tick to one observed host parent/child pair.
                initial=catalog.get(token).at(0)['frame']['p2']['decision']['product']
                if (len(identities)!=1 or children!={initial['lp_instance']['start_ticks']}
                        or initial['lp_process_observed']['start_ticks'] not in children):
                    issues.append('限时求解子进程与唯一主机实例不符 '+token)
            if len(children)!=(2 if not (deadline or speed) and c['condition']['params']['restart'] else 1):
                issues.append('原 LP 或重启后 LP 进程缺少独立主机在场记录 '+token)
        slots.append(dict(run_id=token,**block,samples=len(observed)))
    if any(s.get('processes',{}).get('p2_lp',0) and s['monotonic_ns'] not in isolated for s in samples):
        issues.append('有未绑定当前 LP 试验的额外进程')
    if any(s.get('processes',{}).get('s03_dds_pub',0) and s['monotonic_ns'] not in publishers
           for s in samples):
        issues.append('有未绑定当前窄通道运行的预测发布实例')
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
    from .cases.wall_proof import proof
    extra=proof(catalog.freeze,run,frames,folder,members,times,resume)
    return dict(**early,setup_ms=(early['end_ns']-early['start_ns'])/1e6,
                before_resume_ns=resume['before_resume_ns'],**extra)

SAFETY={'collision','boundary','clearance','unauthorized','wrong_restart'}
PRIORITY=('安全违规','失败','不支持','未触发','缺证')


def source_proof(cat):
    v=cat.freeze['versions']
    issues=[]
    if not (cat.freeze['vehicle']==vehicle() and cat.freeze['step_ms']==STEP and
            v['control']['version']=='C1.0.0' and v['planning']['version']=='P2.0.0' and
            digest(v['sources'])==v['planning']['source_sha256']):
        issues.append('车型、版本、来源或步长不符')
    if cat.freeze['acceptance']:
        if not cat.state.name.startswith('p2-product-batch-') or cat.freeze.get('interactive'):
            issues.append('目录或交互标识与正式批次不符')
        from .candidate import files
        if {str(x):sha(ROOT/x) for x in files(ROOT)}!=v['sources']:
            issues.append('本次评估代码与封存构建不同，请从原候选独立复算')
        expected=frozen_inputs(True)
        if not all(cat.freeze.get(k)==obj for k,obj in expected.items()):
            issues.append('S 平台、规则、原生模块或配置摘要不符')
        from .cases import verify
        for case in cat.cases.values():
            verify(case)
    return dict(ok=not issues,issues=issues,planning=v['planning'],control=v['control'],
                build_record=v['build_record'],inputs=digest(cat.freeze['inputs']))


def evaluate_function(case,frames,trigger,outcome,permits,*,strict=False):
    category=case['category']
    if case.get('speed_exercise'):
        from .speed_exercise import assess
    elif category in ('S01','S02'):
        from .verdict_static import assess
    elif category in ('S08','S09'):
        from .verdict_recovery import assess
    else:
        from .verdict_traffic import assess
    options={'strict':True} if strict and not case.get('speed_exercise') else {}
    result=assess(case,frames,trigger,outcome,permits,**options)
    if outcome['status']=='observed_follow':
        from .traffic_window import verify_follow
        from .queue_window import selected as queue_selected
        # A partial observation cannot replace a failed independent permission audit.
        from .drive_channel import selected as drive_selected
        from .restart_bound import selected as restart_selected
        if (not queue_selected(case) and not drive_selected(case) and not restart_selected(case)
                and 'timed_follow' not in result['events']):
            result['events']['timed_follow']=verify_follow(case,frames,outcome,trigger)
    require(all(type(result[k]) is bool for k in ('bypass','obstacle','arrival','recovery')) and
            (result['recovered'] is None or type(result['recovered']) is bool)
            and all(k in result for k in ('trigger_ms','response_ms','bypass_ms','returned_ms','prohibited_ms'))
            and isinstance(result['events'],dict) and isinstance(result['findings'],list)
            and all(f['kind'] in PRIORITY and isinstance(f['reason'],str) and f['reason'].strip()
                    for f in result['findings']),'场景核验没有完整义务或证据清单')
    return result


def common(case,frames,trigger,outcome):
    result=[]
    def add(kind,why,ms=None):
        result.append(dict(kind=kind,reason=why,ms=ms))
    if (trigger['slot']!=case['slot'] or trigger['cid']!=case['cid'] or
            trigger['case_sha256']!=case['case_sha256'] or trigger['verified_frames']!=len(frames) or
            trigger['last_ms']!=frames[-1]['sim_ms'] or trigger['program_sha256']!=digest(case['program'])):
        add('缺证','场景回读与任务、输入或帧数不符')
    for key,why,kind in (
        ('untriggered','场景事件未发生','未触发'),('missing_external_ops','缺少指定操作','未触发'),
        ('incomplete_actions','操作未完成','缺证'),('unconfirmed','未收到当前操作回执','缺证'),
        ('errors','场景执行错误','失败'),('interruption','原始输入中断','缺证')):
        if trigger.get(key):
            add(kind,why+' '+str(trigger[key])[:400])
    for key in ('reroute','incident'):
        state=trigger.get(key) or {}
        if state.get('conflicts'): add('安全违规','时钟或封路记录冲突 '+str(state['conflicts'])[:300])
        if state.get('unconfirmed'): add('缺证','未获独立操作回执 '+str(state['unconfirmed'])[:200])
        if state.get('missing'): add('未触发','预定操作未触发 '+str(state['missing'])[:200])
    if outcome['status']=='failed':
        add('失败',outcome.get('reason') or '原生录制失败',frames[-1]['sim_ms'])
    if outcome['status']=='observed_follow':
        from .traffic_window import verify_follow
        try:
            verify_follow(case,frames,outcome,trigger)
        except ValueError as exc:
            add('缺证','定时跟车观察终点证据不足 '+str(exc),frames[-1]['sim_ms'])
    elif not outcome.get('measured_stop'):
        add('缺证','终态未取得实测停稳',frames[-1]['sim_ms'])
    for f in frames:
        gap=f['swept_clearance_lower_m']
        if f['collision'] or f['road_contact'] is not None or f['road_margin']<0 or (
                f['clearance'] is not None and f['clearance']<.1):
            add('安全违规','实测碰撞、路界接触或整车净距低于 0.1 m',f['sim_ms'])
            break
        if (f['sweep_unknown'] or f['swept_road_lower_m']<0 or
                (gap is not None and gap<.1)):
            add('缺证','区间内无法证明净距或车体扫掠安全',f['sim_ms'])
            break
    return result


def judge(row,cat,host,source):
    q=row['metrics']
    checks=q['metrics']
    require(len(checks)==33 and len(q['service_metrics'])==16 and
            {k for k,m in checks.items() if m['dimension']=='安全性'}==SAFETY,'六维评估项不完整')
    violations=sorted(k for k in SAFETY if checks[k]['verdict']=='失败')
    findings=row['findings']
    for k in q['failed_metrics']:
        findings.append(dict(kind='安全违规' if k in SAFETY else '失败',reason='指标超限 '+k,ms=checks[k]['ms']))
    if q['missing_metrics']:
        findings.append(dict(kind='缺证',reason='指标缺证 '+', '.join(q['missing_metrics']),ms=None))
    for block in (source,host):
        if not block['ok'] and cat.freeze['acceptance']:
            findings.append(dict(kind='缺证',reason='，'.join(block['issues']),ms=None))
    uncertain=sorted(set(q['missing_metrics']) & SAFETY)
    row['safety']=dict(observed=any(f['kind']=='安全违规' for f in findings),
        failed_metrics=violations,missing_metrics=uncertain,
        known=not uncertain and q['continuous'] and row['audit']['ok'] and
              not any(f['kind']=='缺证' and any(k in f['reason'] for k in ('扫掠','停稳','越线','区域许可','许可回显')) for f in findings))
    def valid(ms):
        return type(ms) is int and 0<=ms<=row['last_ms'] and ms%STEP==0
    def sort_key(x):
        return PRIORITY.index(x['kind']),x['ms'] if valid(x['ms']) else float('inf')
    findings.sort(key=sort_key)
    compliant=not findings and row['safety']['known'] and row['outcome']['status']!='failed'
    official=cat.freeze['acceptance']
    at=next((f['ms'] for f in findings if valid(f['ms'])),row['obligations'].get('response_ms'))
    verdict=findings[0]['kind'] if findings else '符合' if compliant else '缺证'
    row.update(passed=bool(official and compliant),verdict=('' if official else '工程实录 · ')+verdict,
               reason=findings[0]['reason'] if findings else row['outcome']['reason'] or '已核实时序',
               focus_ms=at if valid(at) else row['last_ms'])
    return row


def base(cat,slot,token):
    c=cat.cases[slot]
    return dict(slot=slot,run_id=token,cid=c['cid'],case_id=c['case_id'],repeat=c['rep'],
                layer=c['layer'],supplement=c.get('supplement'),category=c['category'],candidate=cat.freeze['versions']['planning']['build_sha256'],
                complete=False,passed=False,verdict='缺证',reason='尚未核验',focus_ms=None)


def assess_run(cat,slot,token,counts,host,source):
    row=base(cat,slot,token)
    run=cat.get(token)
    ready,reason=cat.verify(run)
    if not ready:
        return dict(row,verdict=reason,reason=run.outcome.get('reason') or reason)
    case=cat.cases[slot]
    frames=list(run.frames())
    require(len(frames)>0,'录制为空')
    archive={name:hash_file(secure(run.path/name,run.path)) for name in set(RECORD_FILES)|{'audit.json'}}
    diag=run.channel('diagnostics',0,frames[-1]['sdk_ms'])['samples']
    ack=receipt_audit.audit(run,frames)
    row.update(complete=True,archive=archive,outcome=run.outcome,frames=len(frames),
               last_ms=frames[-1]['sim_ms'],audit=ack)
    trigger=read(run.path/'trigger.json')
    extra=run.path/'permits.json'
    permits=read(secure(extra,run.path)) if extra.exists() else None
    if permits is not None: row['permit_sha256']=sha(extra)
    findings=common(case,frames,trigger,run.outcome)
    try:
        row['service']=service_proof(cat,run,frames)
    except ERRORS as e:
        findings.append(dict(kind='缺证',reason='加载证据 '+str(e),ms=None))
    for item in ack['issues']:
        findings.append(dict(item,kind='失败' if item['kind']=='不符' else item['kind']))
    try:
        obligations=evaluate_function(case,frames,trigger,run.outcome,permits)
        findings.extend(obligations['findings'])
    except ERRORS+(ImportError,ArithmeticError) as e:
        findings.append(dict(kind='缺证',reason='场景判据不可复算 '+str(e),ms=None))
        obligations={'unknown':True}
    q=metrics.evaluate(frames,run.manifest,diag,obligations=obligations,deadline_run=run,counts=counts)
    if 'speed_exercise' in case:
        from .speed_pause import observe
        q['supplementary']['speed_pause']=observe(run,frames,obligations,q,ack)
    row.update(findings=findings,metrics=q,obligations=obligations)
    return judge(row,cat,host,source)


def compute(state):
    cat=Catalog(state)
    host=check_host(state,cat)
    source=source_proof(cat)
    dispatched=cat.dispatched()
    rows=[]
    for slot,token in dispatched.items():
        case=cat.cases[slot]
        try:
            n=cat.get(token).manifest['frame_count']
        except ERRORS:
            n=None
        rows.append(dict(run_id=token,slot=slot,case_id=case['case_id'],repeat=case['rep'],cid=case['cid'],frames=n))
    counts=coordinator_counts.summarize(state,rows)
    details={x['run_id']:x for x in counts['runs']}
    results=[]
    for item in rows:
        slot,token=item['slot'],item['run_id']
        try:
            row=assess_run(cat,slot,token,details.get(token),host,source)
        except ERRORS+(ArithmeticError,) as exc:
            row=dict(base(cat,slot,token),reason='原始证据无法复核 '+str(exc))
        results.append(row)
    untouched=[dict(slot=n,cid=c['cid'],layer=c['layer'],repeat=c['rep'],
                    verdict='未执行' if c['supported'] else '不支持',reason='，'.join(c['reasons']))
               for n,c in cat.cases.items() if n not in dispatched]
    require(cat.dispatched()==dispatched,'复核期间派发变化')
    return dict(schema=1,campaign=state.name,acceptance=cat.freeze['acceptance'],freeze_sha256=cat.header_hash,
                dispatch_sha256=hash_file(state/'dispatch.jsonl') if dispatched else None,
                source=source,host=host,coordinator=counts,runs=results,unrun=untouched,
                totals=dict(scheduled=len(cat.cases),dispatched=len(results),
                            complete=sum(x['complete'] for x in results),passed=sum(x['passed'] for x in results),
                            verdicts=dict(Counter(x['verdict'] for x in results+untouched))))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('state',type=Path)
    parser.add_argument('--bind-report',action='store_true')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    state=directory(args.state,('p2-product-batch-','p2-product-probe-'))
    with after_collection(state):
        result=compute(state)
        print(json.dumps(result['totals'],ensure_ascii=False))
        for row in result['runs']:
            print(row['slot'],row['verdict'],row['reason'],row['focus_ms'],flush=True)
        if args.bind_report:
            require(result['acceptance'] and result['source']['ok'],'非正式候选不得加入正式报告')
            preserve(state/'assessment.json',encode(result))
        if args.output:
            require(not args.output.resolve().is_relative_to((S/'runs').resolve()),'独立复核不能混入原始录制')
            preserve(args.output,encode(result))


if __name__=='__main__':
    main()
