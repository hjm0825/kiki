"""只读重算 3943 停派现场。不得签发完成、补测、预算或断点。使用说明见本目录 README。"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import audit_lease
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
SOURCE = ROOT/'S/runs/s-q11-_0him4ke'
PRIOR = SOURCE.parent/'s-q11-zx67z170'
STATE = SOURCE/'S/runs/tad-sim'
TOKEN = 'b1ce8fcbe04d4344a180e614390b39f0'
P = STATE/'runs'/TOKEN
WORK = REP/'work-intervals/20261227T120915+0800-3902'
CHECKPOINT = EVIDENCE/f'checkpoint-R1-{PRIOR.name}.json'
BUDGET = SOURCE.parent/'Q28-R1-budget.jsonl'
HEAD = '556ec2d80cbd29bd814ade360ac141b536cd5af2246d578e13cd30b4aca2cc01'
VERSION = '509084d6aa1c3ec97b540c5f4424916b62914fe7998cd93f41fa272041c314b6'
QUEUE = [3902,3903,3919,3920,3921,3943,3944,3945,3973,3974,3975,4003,4004,4005,4021,4022,4023]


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
            and first['previous_records']==len(ck['records'])==554
            and first['previous_budget']==ck['representative']['budget']
            and first['checkpoint']==review_digest(ck) and ticket['checkpoint']==digest_file(CHECKPOINT)
            and first['active_local_agents_declared']==0 and last['status']==1
            and last['previous']==review_digest(first) and last['ticket']==review_digest(ticket)
            and last['source']==ticket['out']==SOURCE.name and first['begin']['boot']==ticket['boot']['id']
            and ticket['boot']==last['boot'] and first['planned_limit']==ticket['pause_after']==17
            and last['log']==digest_file(SOURCE/'progress.jsonl') and ticket['queue']==QUEUE
            and not ck['services'] and ck['before_after_equal'] and not ck['pending_attempts'],
            '两端登记、来源或派发票据不一致')
    jobs = intervals(log, first['begin'], last['end'])
    require([v['slot'] for v in jobs]==QUEUE[:6] and jobs[-1]['token']==TOKEN
            and [v['event'] for v in log[-4:]]==['开始','回读','归档对账','异常']
            and log[-2]['result']['warning']=='正式录制中断或证据缺失，暂停分派'
            and sum(e['event']=='异常' for e in log)==1, '实际发车与异常日志不一致')
    representative_writer.pinned(SOURCE/'S',ticket)
    representative_writer.audit(ticket,log)
    hold, = (v for v in log if v['event']=='写盘超限待复核')
    review, = (v for v in log if v['event']=='写盘原地复核')
    probes = [hold['probe'], *(x['probe'] for x in review['rounds']),review['final']]
    require(hold['nonce']==review['nonce'] and hold['job']['slot']==3902 and not review['stop']
            and len(probes)==4 and all(len(x['sync_ms'])==200 for x in probes)
            and review['ns']<jobs[0]['start'],'写盘复查错配')
    return dict(jobs=jobs,controller_exit=last['status'],log_sha256=last['log'],
                writer_max_ms=[max(x['sync_ms']) for x in probes],
                writer_over_or_equal_50ms=[sum(ms>=50 for ms in x['sync_ms']) for x in probes])


def ledger(ticket, ck, jobs, log, groups):
    roots = lineage(STATE,ROOT/'S')
    representative_run.verify_replays(SOURCE,ck)
    with ReadLedger(STATE).transaction() as db:
        require(db.execute('SELECT count(*) FROM attempts WHERE result IS NULL').fetchone()[0]==0
                and db.execute('SELECT max(slot) FROM slots').fetchone()[0]==4267
                and not db.execute('SELECT 1 FROM formal_repairs WHERE original=3943').fetchone(),
                '出现未决任务、补测或关联')
        values = {}
        kinds = Counter()
        for n,kind,raw in db.execute('SELECT slot,kind,result FROM slots WHERE batch=? AND result IS NOT NULL',(BATCH,)):
            value = json.loads(raw)
            if not value.get('executed'):
                continue
            token = value['run_id']
            require(value['locked'] and value['audit']==('missing' if n==3943 else 'verified')
                    and db.execute('SELECT result FROM attempts WHERE id=? AND slot=?',(token,n)).fetchone()[0]==raw,
                    f'{n} 尝试、结果或锁定不一致')
            values[n] = value
            if n!=3943:
                kinds[kind] += 1
        require(kinds==dict(original=318,diagnostic=168,retest=73) and len(values)==560
                and len({v['run_id'] for v in values.values()})==560
                and set(values)=={r['slot'] for r in ck['records']}|set(QUEUE[:6]), '历史覆盖变化')
        for n in QUEUE[6:]:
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
    finished = [v for v in log if v['event']=='前车复核完成']
    require(len(finished)==5 and len(list((SOURCE/'verified').glob('replay-*.json')))==559,
            '回放或车间复核份数不一致')
    added = []
    for job,event in zip(jobs[:-1],finished,strict=True):
        n,token = job['slot'], job['token']
        proof = representative_post.receipt(SOURCE,EVIDENCE,ticket,n,token)
        path = locate(roots,token)
        value = values[n]
        doc = read(SOURCE/'verified'/f'position-{n}.json')
        require(proof==read(SOURCE/'timing'/f'{n}.ready') and digest(proof)==event['proof']
                and n==event['slot'] and value['run_id']==event['token']==token and doc['result']==value
                and digest(value)==doc['result_sha256'] and digest(index(path/STORE))==doc['archive_sha256']
                and value['completion']==read(path/'formal-finished.json') and value['triggered'] is True
                and value['platform']=='通过' and value['algorithm']=='失败',f'{n} 新旧凭证不匹配')
        added.append(dict(proof=proof,original_result=digest(value),archive=doc['archive_sha256'],
                          **{k:value[k] for k in ('platform','algorithm','triggered','reason','frame_count')}))
    require(locate(roots,TOKEN)==P and not (SOURCE/'timing/3943.ready').exists()
            and not (SOURCE/'verified/replay-3943.json').exists(),'中断记录与完整回放混淆')
    s09 = [n for g in groups if g['condition']['category']=='S09' and g['cid'] in ticket['scope'] for n in g['slots']]
    require(len(s09)==24 and sorted(set(s09)-values.keys())==QUEUE[6:], 'S09 范围变化')
    return dict(prior_count=554,prior_records=review_digest(ck['records']),verified=kinds,new=added,
                interrupted=values[3943],interrupted_result=digest(values[3943]),pending_attempts=0,
                s09_integrated=len(s09),s09_untouched=QUEUE[6:],review_groups_not_issued=originals)


def prefix(outcome, ticket):
    m, sdk = read(P/'manifest.json'), read(P/'sdk-execution.json')
    require(m['mode']=='formal' and m['recording']=='locked' and m['status']=='interrupted'
            and m['events_complete'] is False and m['run_id']==m['request_id']==outcome['run_id']==TOKEN
            and m['campaign']['slot']==3943 and m['campaign']['cid']==m['formal']['condition_sha256']==lp.CID
            and outcome['algorithm']==outcome['platform']=='执行中断' and outcome['audit']=='missing'
            and m['step_ms']==50 and m['frame_count']==outcome['frame_count']==1032
            and m['last_ms']==outcome['last_ms']==51550 and sdk['steps']==1033
            and sdk['last_sdk_ms']==51600 and any(g['channel']=='frame' and g['sim_ms']==51600
                                                 for g in outcome['gaps'])
            and m['write_queue']['received']==m['write_queue']['committed']==1032
            and not any((P/k).exists() or (P/k).is_symlink() for k in
                        ('history.db-journal','formal-finished.json',STORE))
            and (P/'history.db-wal').stat().st_size==0
            and 'LP 重启参数或代次未证实' in (P/'worker-error.log').read_text(), '中断、缺帧或完成状态变化')
    rows = []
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
            rows.append({k:frame[k] for k in ('sim_ms','sdk_ms','x','y','speed','acceleration','control',
                                             'tracker_reason','lp_restart','collision')})
            rows[-1]['wire'] = {k:v for k,v in frame.get('wire',{}).items()
                                 if k in (lp.INPUT,*lp.OUTPUT,'/monitor/heartbeat','/sim/module_health')}
        require(not frames and streams==dict(sdk=1032,diagnostics=1045)
                and channels==db.execute('SELECT count(*) FROM channels').fetchone()[0]==39803
                and db.execute('SELECT count(*) FROM events').fetchone()[0]==m['event_count']==0,
                '录制块或通道数不一致')
    spans, stale = audit_lease.windows(iter(rows),len(rows))
    receipts = [f['lp_restart']['receipt'] for f in rows if f['lp_restart']['receipt']]
    sent, offline, spawn = receipts
    proc = lp.original(P)
    require([(v['phase'],v['ms']) for v in receipts]==[('sent',35500),('offline',35550),('starting',36550)]
            and sent['scope']==TOKEN and sent['signal']=='SIGTERM' and lp.generation(sent['before'])
            and sent['old_pid']==offline['old_pid']==proc['pid']!=spawn['new_pid']
            and sent['old_start']==offline['old_start'] and offline['pidfd_exit'] is True
            and spawn['ms']-offline['ms']==lp.DELAY==1000 and spawn['domain']==sent['domain']
            and sent['command']==spawn['command']==digest(lp.invocation(SOURCE/'S',proc))
            and sent['binary']==spawn['binary']==digest_file(Path(proc['entry']))
            and sent['parameters']==digest(lp.lp_parameters(P)) and sdk['last_sdk_ms']-spawn['ms']==15050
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
    require(len(heart)==14 and len(health)==29
            and all(v.process_start_ticks==spawn['new_start'] and v.host_boot_id==ticket['boot']['id']
                    for _,v in health)
            and len({v.source_instance_id for _,v in health})==1
            and [activity[k] for k in (lp.INPUT,*lp.OUTPUT)]==[30,0,0],'新进程或观测消息不匹配')
    return dict(streams=streams,channels=channels,first_ms=rows[0]['sim_ms'],last_ms=rows[-1]['sim_ms'],
                last_speed=rows[-1]['speed'],last_brake=rows[-1]['control']['brake'],
                last_accepted=rows[-1]['control']['accepted'],motion_denied_windows=len(spans),
                stale=stale,collisions=sum(bool(f['collision']) for f in rows),events_complete=False,
                sdk_steps=sdk['steps'],sdk_last_ms=sdk['last_sdk_ms'],write_queue=m['write_queue'],
                restart=receipts,after_spawn=activity,heartbeats=len(heart),health=len(health),
                health_phase=Counter(v.work_phase for _,v in health),
                health_status=Counter(v.health for _,v in health),
                health_result=Counter(v.request_result for _,v in health),
                observed_ms=dict(heartbeat=[heart[0][0],heart[-1][0]],health=[health[0][0],health[-1][0]]),
                starting_endpoint_trace_available=False)


def boundary(ticket, log, groups):
    copies = new_copies(ROOT/'S')
    selected = {n:g['condition']['category'] for g in groups for n in g['slots']}
    chain = history(BUDGET,True)
    last = chain[-1]['data']
    spent = usage(log[:-4],ticket['used_ns'])
    interrupted_ns = log[-2]['ns']-log[-4]['ns']
    require(copies[-2:]==[PRIOR,SOURCE] and chain[-1]['hash']==HEAD and last['point']=='派发前'
            and last['source']==SOURCE.name and last['slot']==3943 and last['completed']==378
            and last['used_ns']==spent==86018421386014 and interrupted_ns==58507296286
            and last['time_limit_ns']==100800000000000 and last['limit']==200*2**30
            and not any(e['data']['source']==SOURCE.name and e['data']['point']=='收尾' for e in chain),
            '预算链、时钟或实际用量不匹配')
    rejected_by = dict(usage=rejected('未完整归档',usage,log,ticket['used_ns']),
                       count_records=rejected('未封存位置不能核算预算',count_records,SOURCE,copies,selected),
                       latest=rejected('跨段预算未关闭',representative_run.latest))
    require(rejected_by['latest'] in (HERE/'preview-after-stop.txt').read_text(),'预览拒绝依据变化')
    return dict(dispatch_head=HEAD,pre_dispatch={k:last[k] for k in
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
               WORK/'controller.log',HERE/'preview-after-stop.txt')}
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
