"""只读重算 4276 单车补测停派现场。不得签发完成、补测、预算或断点。使用说明见本目录 README。"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import audit_lease
import representative_interruption as inc
from representative_lp_receipt import Audit
from representative_lp_dual import verify_sample
from representative_business_findings import frame as view
from types import SimpleNamespace
import evidence_blocks as blocks
from formal import BATCH, digest, require
from formal_archive import ReadLedger, lineage, locate
from isolated import protected
from migration_review import files
from pilot_readback import decode
from probes import representative_post, representative_run, representative_writer
from recording_storage import STORE, index
from release_store import digest_file
from representative_budget import count_records, history, measure, new_copies
from representative_guard import events, usage
import representative_lp_restart as lp
from representative_recheck import requests
from review_index import read, digest as review_digest
from work_intervals import intervals

HERE = Path(__file__).resolve().parent
REP = HERE.parent
ROOT = HERE.parents[4]
EVIDENCE = REP.parent/'evidence/formal'
SOURCE = ROOT/'S/runs/s-q11-v66j_8rv'
PRIOR = SOURCE.parent/'s-q11-ociw3bey'
STATE = SOURCE/'S/runs/tad-sim'
TOKEN = '1203a2c8e4204101a8d750908cf80d2e'
P = STATE/'runs'/TOKEN
WORK = REP/'work-intervals/20261227T154104+0800-4276'
CHECKPOINT = EVIDENCE/f'checkpoint-R1-{PRIOR.name}.json'
BUDGET = SOURCE.parent/'Q28-R1-budget.jsonl'
HEAD = '1bd09e9f47b8418d60c48764951167998d151eb56f87e10327f32ffd75ac97df'
VERSION = 'fbe414f2ccd334bbc63ac342a824de79b70fbbc84fc84c182f7fb1e71cd8a875'
QUEUE = [4276,*inc.SECOND.REMAIN,*inc.SECOND.DIAGNOSTICS]


def rejected(why, func, *args):
    try:
        func(*args)
    except ValueError as error:
        require(str(error).endswith(why), '出现非预期拒绝原因 '+str(error))
        return str(error)
    raise ValueError('停派防线失效 '+why)


def raw_inventory():
    result = {}
    for path in sorted(P.rglob('*')):
        key = str(path.relative_to(P))
        if path.is_symlink():
            result[key] = dict(link=str(path.readlink()))
        elif not path.is_dir():
            require(path.is_file() and path.resolve()==path,'异常实录文件')
            result[key] = dict(bytes=path.stat().st_size, sha256=digest_file(path))
    return result


def work(ticket, ck, log):
    first, last = read(WORK/'before.json'), read(WORK/'after.json')
    require(first['source']==ticket['source']==last['parent']==ck['source']==PRIOR.name
            and first['previous_records']==len(ck['records'])==561
            and first['previous_budget']==ck['representative']['budget']
            and first['checkpoint']==review_digest(ck) and ticket['checkpoint']==digest_file(CHECKPOINT)
            and first['active_local_agents_declared']==0 and last['status']==1
            and last['previous']==review_digest(first) and last['ticket']==review_digest(ticket)
            and last['source']==ticket['out']==SOURCE.name and first['begin']['boot']==ticket['boot']['id']
            and ticket['boot']==last['boot'] and first['planned_limit']==ticket['pause_after']==1
            and last['log']==digest_file(SOURCE/'progress.jsonl') and ticket['queue']==QUEUE
            and not ck['services'] and ck['before_after_equal'] and not ck['pending_attempts'],
            '两端登记、来源或派发票据不一致')
    jobs = intervals(log, first['begin'], last['end'])
    require([v['slot'] for v in jobs]==QUEUE[:1] and jobs[-1]['token']==TOKEN
            and [v['event'] for v in log[-4:]]==['开始','回读','归档对账','异常']
            and log[-2]['result']['warning']=='正式录制中断或证据缺失，暂停分派'
            and sum(e['event']=='异常' for e in log)==1, '实际发车与异常日志不一致')
    representative_writer.pinned(SOURCE/'S',ticket)
    representative_writer.audit(ticket,log)
    checks = [e for e in log if e['event']=='发车写盘检查']
    require(len(checks)==1 and all(e['ok'] and e['max_ms']<50 and e['frames']==200 for e in checks)
            and not any('原地复核' in e['event'] for e in log), '写盘检验不匹配')
    return dict(jobs=jobs,controller_exit=last['status'],log_sha256=last['log'],
                writer_max_ms=[e['max_ms'] for e in checks])


def ledger(ticket, ck, jobs, log, groups):
    roots = lineage(STATE,ROOT/'S')
    representative_run.verify_replays(SOURCE,ck)
    inc.check_list(ck,expected=True)
    from formal_archive import validate_binding
    from representative_transition import require_pinned
    from probes.formal_delivery import verify_retests,verify_repairs
    release=inc.FIRST.require_vehicle_release(ck)
    transition=require_pinned(read(STATE/'representative-migration.json'))
    deploy=read(SOURCE/'deployment.json')
    signed=read(REP/'restart3945/regression-20261227T153517+0800/regression.json')
    require(signed['unchanged'] and signed['returncode']==0 and signed['deployment']==VERSION
            and signed['implementation']==ticket['implementation'] and signed['revision']==ticket['revision']
            and signed['output_sha256']==digest_file(REP/'restart3945/regression-20261227T153517+0800/regression.txt')
            and deploy['verified']==len(ck['records'])==561 and deploy['checks']['repair_from']==3945
            and deploy['checks']['old']==561 and deploy['checks']['reopened']==107 and deploy['checks']['detached']==3
            and release==ticket['lp_release'] and ticket['source']==PRIOR.name
            and ticket['lp_retry']==ticket['next']==ticket['full_plan_next']==deploy['checks']['priority']==4276
            and signed['migration']==ticket['transition']==digest(transition) and not transition['changed']
            and transition['complete']==561 and transition['count']==563
            and transition['interruptions']==ck['interruptions']==[c.marker() for c in inc.ALL],
            '单车准入、旧凭证或版本漂移')
    with ReadLedger(STATE).transaction() as db:
        require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','台账完整性异常')
        rows=ReadLedger._positions(db,BATCH)
        links=dict(db.execute('SELECT slot,original FROM retests'))
        for row in rows:
            if row['kind']=='retest':
                row['retest_of']=links[row['slot']]
        repairs={r['original']:dict(retry=r['retry'],review=json.loads(r['review']))
                 for r in db.execute('SELECT * FROM formal_repairs')}
        verify_repairs(SOURCE,repairs)
        stopped=verify_retests(rows,repairs)
        require(stopped==dict(links=66,unresolved_stops=[4276]),'未解决的停派或补测关系不符')
        for case in inc.ALL:
            case.stopped(db)
            require(links[case.RETRY]==case.SLOT and repairs[case.SLOT]==dict(retry=case.RETRY,review=case.verified()),
                    '3943 或 3945 的关联被覆盖')
        require(not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone()
                and db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4276
                and 4276 not in repairs and not db.execute('SELECT 1 FROM retests WHERE original=4276').fetchone(),
                '出现未决任务或擅自补测')
        meta,=db.execute('SELECT config,rules FROM batches WHERE id=?',(BATCH,))
        item,=db.execute("""SELECT s.*,a.id,a.result attempt,c.data AS condition,
                    coalesce(h.data,f.data) entry,coalesce(h.seal,f.seal) seal FROM slots s
                    JOIN attempts a ON a.slot=s.slot AND a.id=json_extract(s.result,'$.run_id')
                    JOIN conditions c ON c.cid=s.cid AND c.config=?
                    JOIN formal_scenes f ON f.cid=s.cid AND f.batch=s.batch
                    LEFT JOIN formal_prior_bindings h ON h.token=a.id
                    WHERE s.batch=? AND s.slot=4276""",(meta['config'],BATCH))
        require(item['id']==TOKEN and item['cid']==lp.CID and item['kind']=='retest' and item['side']==0
                and item['rep']==2 and item['result']==item['attempt'],'补测归属或判定变化')
        binding=validate_binding(db,item,read(P/'manifest.json'),json.loads(meta['rules']))
        values = {}
        kinds = Counter()
        for n,kind,raw in db.execute('SELECT slot,kind,result FROM slots WHERE batch=? AND result IS NOT NULL',(BATCH,)):
            value = json.loads(raw)
            if not value.get('executed'):
                continue
            token = value['run_id']
            require(value['locked'] and value['audit']==('missing' if n in (3943,3945,4276) else 'verified')
                    and db.execute('SELECT result FROM attempts WHERE id=? AND slot=?',(token,n)).fetchone()[0]==raw,
                    f'{n} 尝试、结果或锁定不一致')
            values[n] = value
            if n not in (3943,3945,4276):
                kinds[kind] += 1
        require(kinds==dict(original=319,diagnostic=168,retest=74) and len(values)==564
                and len({v['run_id'] for v in values.values()})==564
                and set(values)=={r['slot'] for r in ck['records']}|{3943,3945,4276}, '历史覆盖变化')
        diagnostics = list(range(4269,4276))
        derived = db.execute('SELECT slot,rep,cid,kind FROM slots WHERE slot BETWEEN 4269 AND 4275 ORDER BY slot')
        require([tuple(r) for r in derived]==[(n,i,lp.CID,'diagnostic') for i,n in enumerate(diagnostics,1)],
                '同条件七次诊断未按原判登记')
        for n in QUEUE[1:]:
            require(db.execute('SELECT result FROM slots WHERE slot=?',(n,)).fetchone()[0] is None
                    and not db.execute('SELECT 1 FROM attempts WHERE slot=?',(n,)).fetchone(), '待派位置被占用')
        review = requests(db,{g['cid']:g for g in groups if g['cid'] in ticket['scope']})
        originals = [x['original'] for x in review]
        require(originals==[3226,3238,3703,3715,3823,3850], '预期段末复查组变化')
    for entry in ck['records']:
        n, token = entry['slot'], entry['token']
        path = locate(roots,token)
        require(values[n]['run_id']==token and path.parents[4].name==entry['source']
                and digest(values[n])==entry['result_digest']
                and digest_file(path/'manifest.json')==entry['manifest_sha256']
                and digest(index(path/STORE))==entry['archive_digest'],f'{n} 旧实录身份、归档或原判变化')
    require(not any(v['event']=='前车复核完成' for v in log)
            and len(list((SOURCE/'verified').glob('replay-*.json')))==561,'中断出现完整回放或就绪记录')
    require(locate(roots,TOKEN)==P and not (SOURCE/'timing/4276.ready').exists()
            and not any((SOURCE/'verified'/f'{k}-{n}.json').exists()
                        for n in [3943,3945,4276] for k in ['position','seal','replay'])
            and not any((EVIDENCE/f'{k}-4276.json').exists() for k in ['position','safety','interruption','repair','lp-recovery']),
            '中断出现关闭、复测或独立放行')
    s09 = [n for g in groups if g['condition']['category']=='S09' and g['cid'] in ticket['scope'] for n in g['slots']]
    require(len(s09)==24 and sorted(set(s09)-values.keys())==inc.SECOND.REMAIN, 'S09 范围变化')
    return dict(prior_count=561,prior_interruptions=ck['interruptions'],prior_single=release,prior_records=review_digest(ck['records']),
                verified=kinds,new=[],interrupted=values[4276],interrupted_result=digest(values[4276]),pending_diagnostics=diagnostics,
                pending_attempts=0,s09_integrated=len(s09),s09_untouched=inc.SECOND.REMAIN,review_groups_not_issued=originals,
                repairs=stopped,binding=binding,original=3945,retest=4276,versions=digest(signed),migration=digest(transition))

def prefix(outcome, ticket):
    m, sdk = read(P/'manifest.json'), read(P/'sdk-execution.json')
    require(m['mode']=='formal' and m['recording']=='locked' and m['status']=='interrupted'
            and m['events_complete'] is False and m['run_id']==m['request_id']==outcome['run_id']==TOKEN
            and m['campaign']['slot']==4276 and m['campaign']['cid']==m['formal']['condition_sha256']==lp.CID
            and outcome['algorithm']==outcome['platform']=='执行中断' and outcome['audit']=='missing'
            and m['step_ms']==50 and m['frame_count']==outcome['frame_count']==763
            and m['last_ms']==outcome['last_ms']==38100 and sdk['steps']==764
            and sdk['last_sdk_ms']==38150 and any(g['channel']=='frame' and g['sim_ms']==38150
                                                 for g in outcome['gaps'])
            and m['write_queue']['received']==m['write_queue']['committed']==763
            and not any((P/k).exists() or (P/k).is_symlink() for k in
                        ('history.db-journal','formal-finished.json',STORE))
            and (P/'history.db-wal').stat().st_size==0
            and 'LP 新标识替换、复用或混代' in (P/'worker-error.log').read_text(), '中断、缺帧或完成状态变化')
    rows = []
    probe=Audit(SimpleNamespace(path=P,run_id=TOKEN,manifest=m))
    streams = Counter()
    channels = 0
    with closing(sqlite3.connect((P/'history.db').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        require(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'录制索引损坏')
        frames = {block:(t,x,y,h) for t,x,y,block,h in db.execute('SELECT * FROM frames')}
        for block,stream,t in db.execute('SELECT id,stream,t FROM blocks ORDER BY id'):
            parts, gaps = blocks.read(P,db,block,t)
            require(parts and not gaps,f'块 {block} 已提交通道损坏 {gaps}')
            streams[stream] += 1
            channels += len(parts)
            if stream!='sdk':
                continue
            frame = blocks.unpack(parts)
            stamp,x,y,h = frames.pop(block)
            require(t==stamp==frame['sdk_ms']==frame['sim_ms']==50*len(rows)
                    and (x,y)==(frame['x'],frame['y']) and h==blocks.position_digest(t,x,y),
                    f'第 {block} 块时刻或位置异常')
            frame.setdefault('wire',{})
            probe.step(frame,view(frame),frame['control'].get('lease_age'))
            rows.append({k:frame[k] for k in ('sim_ms','sdk_ms','x','y','speed','acceleration','control',
                                             'tracker_reason','lp_restart','collision')})
            rows[-1]['wire'] = {k:v for k,v in frame.get('wire',{}).items()
                                 if k in (lp.INPUT,*lp.OUTPUT,'/monitor/heartbeat','/sim/module_health')}
        require(not frames and streams==dict(sdk=763,diagnostics=779)
                and channels==db.execute('SELECT count(*) FROM channels').fetchone()[0]==31418
                and db.execute('SELECT count(*) FROM events').fetchone()[0]==m['event_count']==0,
                '录制块或通道数不一致')
    spans, stale = audit_lease.windows(iter(rows),len(rows))
    receipts = [f['lp_restart']['receipt'] for f in rows if f['lp_restart']['receipt']]
    sent, offline, spawn = receipts
    proc = lp.original(P)
    require([(v['phase'],v['ms']) for v in receipts]==[('sent',37050),('offline',37100),('starting',38100)]
            and sent['scope']==TOKEN and sent['signal']=='SIGTERM' and lp.generation(sent['before'])
            and sent['old_pid']==offline['old_pid']==proc['pid']!=spawn['new_pid']
            and sent['old_start']==offline['old_start'] and offline['pidfd_exit'] is True
            and spawn['ms']-offline['ms']==lp.DELAY==1000 and spawn['domain']==sent['domain']
            and sent['command']==spawn['command']==digest(lp.invocation(SOURCE/'S',proc))
            and sent['binary']==spawn['binary']==digest_file(Path(proc['entry']))
            and sent['parameters']==digest(lp.lp_parameters(P)) and sdk['last_sdk_ms']-spawn['ms']==50
            and rows[-1]['lp_restart']['phase']=='starting','LP 身份、参数或重启时序变化')
    def messages(topic):
        for row in rows:
            if row['sim_ms']>=spawn['ms']:
                for message in row['wire'].get(topic,()):
                    yield row['sim_ms'],message
    def observed(topic):
        return [(t,msg) for t,raw in messages(topic) if (msg:=decode(raw)).process_id==spawn['new_pid']]
    heart = observed('/monitor/heartbeat')
    health = observed('/sim/module_health')
    activity = {k:sum(1 for _ in messages(k)) for k in (lp.INPUT,*lp.OUTPUT)}
    require(not heart and not health and all(activity[k]==0 for k in lp.OUTPUT)
            and list(probe.reports.values())==receipts and probe.phase=='starting' and probe.last==38100
            and not probe.observations,'保留前缀、健康消息或重启过程不一致')
    rejection=read(P/'lp-rejection.json')
    require(rejection['scope']==TOKEN and rejection['version']=='lp-dual-v2' and rejection['phase']=='starting'
            and rejection['accepted'] is False and rejection['requested'] is False and not rejection['prior']
            and rejection['process']==dict(sent=sent,offline=offline,spawned=spawn) and not probe.stop
            and rejection['ms']==38150 and rejection['wall_ns']>spawn['wall_ns']
            and rejection['stage']=='raw' and digest_file(P/'lp-rejection.json')==
            '7cca349ba28ced791cd745ea7ce172f9b62fe5f9c3b277d092bcb7e8314509fc','拒绝材料与 SDK 前缀不符')
    refusal=rejected('LP 故障注入已开始但未完整重启并读回',probe.finish)
    native,=(q for q in (P/'glog').glob('local_path_planner_'+str(spawn['new_pid'])+'_*.log') if not q.is_symlink())
    log_events=native.read_text().splitlines()
    require(len(log_events)==1 and 'signal_handler(SIGINT/SIGTERM)' in log_events[0],
            '新 LP 启动或收尾证据变动')
    return dict(streams=streams,channels=channels,first_ms=rows[0]['sim_ms'],last_ms=rows[-1]['sim_ms'],
                last_speed=rows[-1]['speed'],last_brake=rows[-1]['control']['brake'],
                last_accepted=rows[-1]['control']['accepted'],motion_denied_windows=len(spans),
                stale=stale,collisions=sum(bool(f['collision']) for f in rows),events_complete=False,
                sdk_steps=sdk['steps'],sdk_last_ms=sdk['last_sdk_ms'],write_queue=m['write_queue'],
                restart=receipts,after_spawn=activity,heartbeats=len(heart),health=len(health),
                health_phase=Counter(v.work_phase for _,v in health),
                health_status=Counter(v.health for _,v in health),
                health_result=Counter(v.request_result for _,v in health),
                observer=None,rejection=rejection,trajectory=probe.trajectory,marks=probe.marks,stop_confirmed_ms=probe.stop,
                native_log=str(native.relative_to(P)),log_events=log_events,refused_finish=refusal,
                failing_endpoint_trace_available=True)

def boundary(ticket, log, groups):
    copies = new_copies(ROOT/'S')
    selected = {n:g['condition']['category'] for g in groups for n in g['slots']}
    chain = history(BUDGET,True)
    last = chain[-1]['data']
    spent = usage(log[:-4],ticket['used_ns'])
    interrupted_ns = log[-2]['ns']-log[-4]['ns']
    require(copies[-2:]==[PRIOR,SOURCE] and chain[-1]['hash']==HEAD and last['point']=='派发前'
            and last['source']==SOURCE.name and last['slot']==4276 and last['completed']==382
            and last['used_ns']==spent==86553653907298 and interrupted_ns==46197772166
            and last['time_limit_ns']==100800000000000 and last['limit']==200*2**30
            and not any(e['data']['source']==SOURCE.name and e['data']['point']=='收尾' for e in chain),
            '预算链、时钟或实际用量不匹配')
    seq=chain[1+next(i for i,row in enumerate(chain) if row['hash']==read(CHECKPOINT)['representative']['budget']):]
    require([(entry['data']['point'],entry['data']['completed']) for entry in seq]
            ==[('副本前',382),('派发前',382)]
            and all(r['data']['interruption']==read(PRIOR/'summary.json')['budget']['interruption'] for r in seq)
            and [r['data']['source'] for r in seq]==[PRIOR.name,SOURCE.name]
            and spent==ticket['used_ns'] and seq[0]['hash']==ticket['budget'],'上段预算或本车派发错误')
    rejected_by = dict(usage=rejected('未完整归档',usage,log,ticket['used_ns']),
                       count_records=rejected('未封存位置不能核算预算',count_records,SOURCE,copies,selected),
                       latest=rejected('跨段预算未关闭',representative_run.latest))
    require(rejected_by['latest'] in (HERE/'preview-after-stop.txt').read_text(),'预览拒绝依据变化')
    return dict(observed_starts=383,prior_complete=561,already_charged_interruptions=2,dispatch_head=HEAD,pre_dispatch={k:last[k] for k in
                ('used_ns','completed','remaining_bytes','limit','time_limit_ns')},
                prefix_directory_allocated_bytes=measure(P,set()),interrupted_ns=interrupted_ns,
                observed_total_ns=spent+interrupted_ns,estimated_remaining_ns=last['time_limit_ns']-spent-interrupted_ns,
                reconciled=False,blocked_by=rejected_by)

def audit():
    ticket,ck = read(SOURCE/'dispatch'),read(CHECKPOINT)
    plan = read(REP/'selection.json')
    log = events(SOURCE)
    original = read(SOURCE/'before.json')
    require(Path.cwd()==ROOT and SOURCE.resolve(strict=True)==SOURCE
            and ticket==read(SOURCE/'prepare')==read(SOURCE/'deployment.json')['ticket']
            and digest(plan)==ticket['selection'] and (SOURCE/'pause').exists()
            and read(SOURCE/'pause-request.json')['origin']=='本机服务异常'
            and not (SOURCE/'summary.json').exists() and not (EVIDENCE/f'checkpoint-R1-{SOURCE.name}.json').exists()
            and original==read(SOURCE/'after.json')==read(PRIOR/'after.json')==protected()
            and not original['services'] and len(original['files'])==8
            and digest(files(SOURCE/'S',ticket))==digest(files(ROOT/'S',ticket))==VERSION,
            '原件、停服、部署、原库保护或正式断点出现变化')
    inventory = raw_inventory()
    hashes = {str(p.relative_to(ROOT)):digest_file(p) for p in
              (BUDGET,STATE/'batches.sqlite',SOURCE/'dispatch',SOURCE/'pause-request.json',
               SOURCE/'before.json',SOURCE/'after.json',CHECKPOINT,WORK/'before.json',WORK/'after.json',
               WORK/'controller.log',HERE/'preview-after-stop.txt',SOURCE/'deployment.json',SOURCE/'audit.log',
               SOURCE/'post.log',SOURCE/'native.log',SOURCE/'pressure.log',SOURCE/'desktop.log',
               SOURCE/'watch.json',SOURCE/'prepare',STATE/'representative-migration.json')}
    w = work(ticket,ck,log)
    records = ledger(ticket,ck,w['jobs'],log,plan['groups'])
    bounds = boundary(ticket,log,plan['groups'])
    verified = prefix(records['interrupted'],ticket)
    require(inventory==raw_inventory() and all(digest_file(ROOT/path)==h for path,h in hashes.items()),
            '核查期间现场变动')
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,source=SOURCE.name,
                last_closed=PRIOR.name,protected=original,deployment_sha256=VERSION,
                work=w,ledger=records,budget=bounds,committed_prefix=verified,raw_files=inventory,hashes=hashes)


if __name__=='__main__':
    print(json.dumps(audit(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
