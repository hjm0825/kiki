"""仅在 3945 经 4276 中断后关联的补测 4277 独立关闭后复核。原判、原始帧与台账均只读。"""
import argparse
import fcntl
import json
import os
from pathlib import Path

from formal import BATCH,approved,digest,require
from formal_archive import Catalog,ReadLedger
from formal_writer import completion
from probes import formal_audit,formal_delivery,representative_run as ctl
from probes.formal_safety import check_run
from probes.isolated import protected
from recording_storage import _verify,STORE
from release_store import digest_file
from representative import ROOT,EVIDENCE,read,check_source
from representative_budget import history
from representative_guard import events
from representative_lp_receipt import Audit
from representative_business_findings import frame
from representative_lp_restart import INPUT,OUTPUT
from representative_interruption import ALL,FIRST,SECOND,THIRD as inc,check_list
from representative_budget import interruption_total
from representative_lp_identity import SHARED_VERSION as VERSION,baseline
import audit_lease
import migration_review
import recovery_review
import work_intervals

HERE=Path(__file__).resolve().parent
PROOF=EVIDENCE/'lp-recovery-4277.json'


def save(path,item):
    if not path.exists():
        with path.open('x') as fp:
            json.dump(item,fp,ensure_ascii=False,indent=2,allow_nan=False)
            fp.write('\n')
            fp.flush()
            os.fsync(fp.fileno())
        fd=os.open(path.parent,os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    require(path.resolve(strict=True)==path and digest(read(path))==digest(item),'复核凭证内容冲突')


def compare_runtime(before,events):
    """LP 使用本车分配的私有域，桌面启动器的 ROS_DOMAIN_ID 并非该域。"""
    sent,off,start,online=(events[k] for k in ('sent','offline','starting','online'))
    require(type(sent['domain']) is int and sent['domain'] in range(30,100)
            and before['domain']==sent['domain']==off['observer_domain']==start['domain'],
            '补测私有域与原始进程或独立观察记录不符')
    require(len(online['parameters'])==137 and digest(online['parameters'])==before['parameters']==sent['parameters']
            and before['binary']==sent['binary']==start['binary']==online['binary'],
            '补测 LP 与原件二进制或参数摘要不符')
    require(off['ms']+1000==start['ms'] and 0<online['ms']-start['ms']<=15000,
            '离线间隔或重新上线时限不符')


def check_graph(run,review):
    from representative_business_trace import Lease,location_frame,LOCATION
    topics=(INPUT,*OUTPUT,*LOCATION,'/clock','/chassis_info','/sim/task_context','/sim/control_lease')
    channels={'motion','control','decision','plan','navigation','world','native',*('wire:'+t for t in topics)}
    audit=Audit(run)
    leases=Lease()
    for packet in run.frames(channels):
        location=packet['representative_business']['location']
        lease=location_frame(packet,location,leases)
        audit.step(packet,frame(packet),lease)
    require(vars(leases)==review['details']['leases'],'实发租约与判定凭据不符')
    triggered,details,marks,issues=audit.finish()
    require(triggered and details==review['details']['lp_restart'] and
            all(review['frames'][k]==ms for k,ms in marks.items()) and not details['confirmation'],
            '重启过程与原判、SDK 或关键帧不符')
    sent,off,start,online=(details['events'][k] for k in ('sent','offline','starting','online'))
    before=read(HERE.parent/'stopped4276/audit.json')['committed_prefix']['restart'][0]
    compare_runtime(before,details['events'])
    compare_runtime(read(HERE.parent/'stopped3945/audit.json')['committed_prefix']['restart'][0],details['events'])
    names=set(baseline(sent['before'],sent['baseline']).values())
    require(names=={('/','c1_control'),('/','tad_t100_runtime'),('/','local_decision_node')},
            '共享输入订阅者与原场景不符')
    require(audit.slot==inc.RETRY and audit.token==run.run_id
            and all(v['version']==VERSION and v['raw'] and (not v['pending'] or not v['requested'])
                    for t,v in audit.observations) and not (run.path/'lp-rejection.json').exists(),
            '单车双观察版本、身份待核实阶段或拒绝记录异常')
    pending=[t for t,v in audit.observations if v['pending']]
    requested=next(t for t,v in audit.observations if v['requested'])
    peers=[t for t,v in audit.observations if v['peer_pending'] or v['peer_missing']]
    unbound=[t for t,v in audit.observations if v['unconfirmed_outputs']]
    require(all(t<requested for t in pending+peers+unbound) and requested<online['ms'],'未消解即发起请求或未分步回读')
    return dict(observer=details['observer'],marks=marks,issues=issues,parameters=sent['parameters'],
                domain=sent['domain'],binary=sent['binary'],offline_ms=1000,readback_ms=online['ms']-start['ms'],
                start=start['new_start'],old_pid=sent['old_pid'],new_pid=online['new_pid'],
                confirmation=False,version=VERSION,pending_ms=pending,requested_ms=requested,
                peer_wait_ms=peers,unconfirmed_output_ms=unbound,baseline=digest(sent['baseline']))


def check_budget(out,prior,ck,t):
    chain=history(ROOT/'runs/Q28-R1-budget.jsonl',True)
    start,=[i for i,v in enumerate(chain) if v['hash']==t['budget']]
    end,=[i for i,v in enumerate(chain) if v['hash']==ck['representative']['budget']]
    log=events(out)
    used,recovery=ctl.account(out,t,chain,log,closing=False)
    seq=chain[start:end+1]
    rows=[v['data'] for v in seq]
    require(start>0 and seq[0]['data']['previous']==prior['representative']['budget']
            and prior['representative']['used_ns']==t['used_ns']==inc.USED_NS
            and not recovery and used==ck['representative']['used_ns']
            and [(v['point'],v['completed']) for v in rows]==
            [('副本前',383),('派发前',383),('收尾',384)]
            and rows[1]['slot']==4277 and rows[-1]['slot']==4269
            and all(v['time_limit_ns']==28*3600*10**9 and v['limit']==200*2**30
                    and v['interruption']==interruption_total(ALL)
                    and v['used_ns']==(inc.USED_NS if i<2 else used) for i,v in enumerate(rows)),
            '预算累计、实际次数、中断计量或十车预测异常')
    return dict(before_ns=inc.USED_NS,after_ns=used,elapsed_ns=used-inc.USED_NS,
                completed=rows[-1]['completed'],used_ns=used,closed=seq[-1]['hash'],
                prior=seq[0]['data']['previous'],remaining_bytes=rows[-1]['remaining_bytes'])


def verify(out,interval,regression):
    require(out.parent==ROOT/'runs' and out.resolve(strict=True)==out,'仅接受本机独立副本')
    t=read(out/'dispatch')
    ck=read(ctl.checkpoint('R1-'+out.name))
    prior=read(ctl.checkpoint('R1-'+inc.SOURCE))
    check_source(out,ck)
    require(check_list(ck,expected=True)==list(ALL) and check_list(prior,expected=True)==list(ALL)
            and t['lp_release']==FIRST.require_vehicle_release(prior),'前序中断或补测放行凭证变化')
    inc.verified(check_fix=True)
    require(t['source']==inc.SOURCE==ck['previous'] and t['out']==ck['source']==out.name
            and len(ck['records'])==562 and read(out/'next-stage.json')['queue']==[*inc.REMAIN,*inc.DIAGNOSTICS]
            and read(out/'next-stage.json')['next']==4269 and ctl.schedule(out)==read(out/'next-stage.json')
            and ck['last_event']=='暂停' and t['pause_after']==1 and t['lp_retry']==4277
            and protected()==read(out/'after.json') and t['implementation']==ck['implementation']
            and t['transition']==digest(read(EVIDENCE/f'migration-R1-{inc.SOURCE}.json')),
            '单车来源、部署、关闭或后续队列不符')
    signed=read(regression/'regression.json')
    require(signed['deployment']==digest(migration_review.files(out/'S',t)) and signed['unchanged']
            and signed['output_sha256']==digest_file(regression/'regression.txt')
            and signed['returncode']==0 and signed['local_only']=='1'
            and signed['implementation']==t['implementation'] and signed['revision']==t['revision']
            and signed['migration']==t['transition'],'回归与实际部署错配')
    migration=migration_review.inspect(out.name)
    require(len(migration['records'])==561 and migration['interruptions']==[FIRST.marker(),SECOND.marker(),inc.marker()] and
            migration['environment_files']==47 and len(migration['scenes'])==107,'旧档复核数量不符')
    print('已核对原件、完整部署、场景重开和旧档迁移',flush=True)
    observations=work_intervals.audit(argparse.Namespace(source=out.name,begin=interval/'before.json',
                                                          end=interval/'after.json'))
    require([v['slot'] for v in observations['observations']]==[4277],'单车区间登记错配')
    account=check_budget(out,prior,ck,t)
    state=out/inc.STATE
    cats=Catalog(state,ROOT)
    require(len(cats.entries)==562 and list(cats.interruptions.values())==[FIRST.marker(),SECOND.marker(),inc.marker()],
            '完整回放与中断的数量或身份错位')
    rec,=[v for v in ck['records'] if v['source']==out.name]
    token=rec['token']
    require(rec['slot']==4277 and rec['kind']=='retest' and token!=inc.TOKEN
            and token==observations['observations'][0]['token'],'新编号或独立运行号不符')
    with ReadLedger(state).transaction() as db:
        FIRST.stopped(db)
        inc.stopped(db)
        row,=db.execute("""SELECT s.*,a.id,a.result attempt,f.review FROM slots s JOIN attempts a ON s.slot=a.slot
                           JOIN retests r ON r.slot=s.slot JOIN formal_repairs f ON f.retry=s.slot AND f.original=r.original
                           WHERE s.batch=? AND s.slot=4277 AND r.original=4276""",(BATCH,))
        require(db.execute('SELECT count(*) FROM attempts').fetchone()[0]==566 and
                db.execute("SELECT sum(json_extract(result,'$.executed')) FROM attempts").fetchone()[0]==565
                and db.execute('SELECT count(*) FROM formal_repairs').fetchone()[0]==67
                and ck['repair_links']==prior['repair_links']+[dict(original=4276,retry=4277)]
                and [r for r in ck['records'] if r['source']!=out.name]==prior['records'],
                '尝试、完整档、原判或关联总量有误')
        require(row['rep']==3 and row['id']==token and row['cid']==inc.CID and row['side']==0 and row['kind']=='retest'
                and row['result']==row['attempt'] and json.loads(row['review'])==inc.verified(),
                '原始尝试、修复依据或关联关系错配')
        result=json.loads(row['result'])
    proof=read(EVIDENCE/'position-4277.json')
    run=cats.recorded_run(token)
    require(run.status=='complete' and run.locked and completion(run)==result['completion']
            and digest(_verify(run.path,run.path/STORE,False))==proof['archive_sha256']==rec['archive_digest']
            and run.audit()['status']=='verified' and proof==read(out/'verified/position-4277.json')
            and proof['result']==cats.results[token]==result and result['condition']==inc.CID
            and result['platform']=='通过' and result['audit']=='verified' and result['triggered']
            and not result.get('halt') and result.get('storage') and result['locked'] and result['executed']
            and not result.get('drift'),'平台、双流完成、全量归档、原判或触发核验失败')
    plan,candidates,_,rules=approved(state)
    condition,=[v for v in plan if digest(v)==inc.CID]
    formal_delivery.verify_metrics(result,rules)
    replay=formal_audit.replay(cats,formal_audit.player(cats),token,proof)
    require(replay==read(out/'verified/replay-4277.json') and digest(replay)==rec['replay'],
            '实机回放入口或关键帧不一致')
    graph=check_graph(run,result['review'])
    recovery=recovery_review.one(3943,run,result['review'],replay)
    require(graph['observer']['digest']==recovery['evidence']['observer']['digest']
            and recovery['evidence']['confirmation'] is False,'两种独立核验不一致')
    require(graph['version']==recovery['evidence']['observer']['version']==VERSION
            and all(graph[k]==recovery['evidence']['observer'][k] for k in ('pending_ms','peer_wait_ms','baseline')),
            '身份待核实双重重算不一致')
    print('实录回读、原生回放与双路代次复核通过',graph['readback_ms'],graph['observer'],flush=True)
    audit=audit_lease.inspect(rec,result)
    safety=check_run(run,condition,candidates,cats.entries[token])
    require(not safety['unresolved'] and not audit['motion'] and not safety['rejected_in_motion_ms']
            and (not safety['violations'] or result['algorithm']=='失败')
            and (not recovery['wrong'] or result['algorithm']=='失败'),'控制拒绝、安全证据或错误恢复判定不符')
    report=dict(source=out.name,slot=4277,token=token,checkpoint=digest(ck),original=inc.TOKEN,
                interruption=inc.PROOF,implementation=t['implementation'],revision=t['revision'],
                regression=digest(signed),migration=digest(migration),work=digest(observations),
                prior_release=t['lp_release'],identity_version=VERSION,lineage=[3945,4276,4277],
                budget=account,manifest=rec['manifest_sha256'],result=digest(result),archive=rec['archive_digest'],
                completion=digest(result['completion']),frames=result['frame_count'],replay=rec['replay'],
                graph=graph,observer=graph['observer'],platform=result['platform'],algorithm=result['algorithm'],
                failed=sorted(k for k,v in result['verdicts'].items() if v=='失败'),
                recovery=recovery,control=audit,safety=safety,
                checks=dict(archive=True,readback=True,dual=True,motion=True,replay=True,budget=True),
                signed_off=False)
    save(HERE/f'migration-{out.name}.json',migration)
    save(interval/'audit.json',observations)
    save(PROOF,report)
    require(inc.require_vehicle_release(ck)==digest(report),'复核与下一票准入摘要不符')
    print(json.dumps({k:report[k] for k in ['slot','token','platform','algorithm','failed','graph','budget']},
                     ensure_ascii=False),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    parser.add_argument('interval',type=Path)
    parser.add_argument('regression',type=Path)
    args=parser.parse_args()
    require(Path.cwd()==ROOT.parent and __debug__,'工作目录或检查模式不符')
    with (ROOT/'runs/Q28-R1.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        verify(args.out.absolute(),args.interval.absolute(),args.regression.absolute())
