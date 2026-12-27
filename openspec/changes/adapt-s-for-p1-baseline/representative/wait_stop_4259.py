"""4259 原判与单车双日志的只读核对。不得用于补封、补造回执或派发。"""
import argparse
from collections import Counter
from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import sqlite3

import read_stopped
from block_review import counter_log
from review_index import HERE, EVIDENCE, check, digest, read, sha, source_directory
from wait_cycle_review import pairs, sequences
from wait_order_trace import CID, read_monitors
from wait_pause_review import monitor, strict_order
from wait_source_review import Collector, _branches, _check_events, META
from wait_terminal_review import CODE, WAIT, log_window, parse

SOURCE = 's-q11-qiys2knz'
PREVIOUS = 's-q11-os3mos4a'
FIRST = 's-q11-nhbconvi'
SLOT = 4259
TOKEN = '94ab04fef38145e18659bfbb55c91a6c'
MANIFEST = '5a13b4454c4a51887f98c1f34cfbfbd9ee74cf13826fc19343606a1cf4746531'
FILES = '50ee152e9424665d7f14f7fcc8d799d667ea4afdddd8c38fc85b8891ded144fc'
HEAD = '07f9783d0894c35f460db72ac3a2439425880eeb5ef585eb00f4c67d02dc0618'
RESULT = 'd95044572f480a5775f1db26a3672c7480ad994eba7c911845df3c9a665767d7'
STOPPED = '6bf08f1b644427ec4932debefbc4f82488ab8c81e807863fc5bfb91560970d97'
VERSION = '89785caee63b6bebf12c71a78050edbc9af6649265c84cfb5c342e5ff0d346ac'
DB = 'S/runs/tad-sim/batches.sqlite'


def bindings(out, path, ledger):
    from recording_storage import _targets
    from release_store import digest_file
    inputs = [out / k for k in ('progress.jsonl', 'prepare', 'dispatch', 'before.json', 'after.json', 'watch.json',
              'deployment.json', 'pause-request.json', 'pause', 'audit.log', 'post.log', 'native.log', 'pressure.log',
              f'pressure/{SLOT}-{TOKEN}.json', f'native-waits/{SLOT}-{TOKEN}.json')]
    inputs.append(ledger)
    inputs.extend(path/k for k in ('history.db', 'manifest.json', 'formal-finished.json',
                 'module-readback.json', 'map-readback.json', 'sdk-execution.json', 'navigation-stages.jsonl',
                 'control-processes.json', 'planning-processes.json', 'sdk-members.json',
                 'control-registration.json', 'planning-registration.json'))
    check(all(a.resolve(strict=True)==a and a.is_file() for a in inputs), '原件路径异常')
    hashes = {str(a.relative_to(out)): digest_file(a) for a in inputs}
    raw, links = _targets(path)
    targets = {n: digest_file(a) for n, a in raw.items()}
    return dict(files=hashes, raw=targets, links=links)


def ledger_rows(dbfile):
    from formal import BATCH
    check(dbfile.is_file() and dbfile.resolve()==dbfile and
          not any(os.path.lexists(str(dbfile)+s) for s in ('-journal', '-wal', '-shm')), '批次库未关闭')
    uri = dbfile.as_uri()+'?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        check(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and
              not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(), '台账完整性或未决尝试')
        rows = list(db.execute('SELECT slot,kind,rep,cid,result FROM slots WHERE batch=? ORDER BY slot', (BATCH,)))
        attempts = list(db.execute('SELECT id,slot,result FROM attempts ORDER BY id'))
        return rows, attempts


def account(out, old, ck):
    from representative_budget import history
    from representative_guard import events
    from release_store import digest_file
    from migration_review import files
    check(digest(ck)=='c595ba8321fc9233c3e1483d954abf7d1cc3e3b90bad871eefa6fb2f47ac4d01'
          and ck['source']==old.name==PREVIOUS and ck['before_after_equal'] and not ck['pending_attempts']
          and not ck['services'] and digest_file(old/DB)==ck['sha256'][DB], '前一关闭点或保护状态变化')
    ticket = read(out/'prepare')
    deployment = read(out/'deployment.json')
    entered = events(out)
    check(ticket==read(out/'dispatch')==deployment['ticket'] and deployment['verified']==len(ck['records'])==540
          and ticket['next']==SLOT and ticket['pause_after']==1 and ticket['source']==old.name
          and [e['slot'] for e in entered if e['event']=='开始']==[SLOT], '第三张票或服务事件不符')
    deployed = []
    previous = 's-q11-9hra2esd'
    for src, slot in ((FIRST, 4266), (PREVIOUS, 4258), (SOURCE, SLOT)):
        d = source_directory(src)
        t = read(d/'dispatch')
        index = files(d/'S', t)
        check(t['source']==previous and t['out']==src and t['next']==slot and t['pause_after']==1
              and t['revision']==ticket['revision'] and t['implementation']==ticket['implementation']
              and digest(index)==VERSION and len(index)==413, f'{slot} 部署或单车次序不符')
        deployed.append(dict(slot=slot, source=src, files=digest(index), ticket=digest(t)))
        previous = src
    before, a0 = ledger_rows(old/DB)
    rows, a1 = ledger_rows(out/DB)
    check([(n,k,r,c) for n,k,r,c,_ in rows]==[(n,k,r,c) for n,k,r,c,_ in before]
          and [n for (n,_,_,_,x), oldrow in zip(rows,before) if x!=oldrow[-1]]==[SLOT]
          and len(a1)==len(a0)+1 and [a for a in a1 if a[0]!=TOKEN]==a0,
          '既有位置、尝试或登记有其他变化')
    (_,kind,rep,cid,raw), = [r for r in rows if r[0]==SLOT]
    check((kind,rep,cid)==('diagnostic',2,CID) and [a for a in a1 if a[0]==TOKEN]==[(TOKEN,SLOT,raw)],
          '位置与尝试未唯一对应')
    result = json.loads(raw)
    check(result['audit']=='verified' and result['locked'] and result['executed'] and digest(result)==RESULT
          and result['run_id']==TOKEN and result['algorithm']==result['platform']=='证据不足'
          and '两份原始控制、错误与等待日志不符' in result['halt'] and result.get('triggered') is None,
          '锁定缺证原判变化')
    done = {n:(k,json.loads(raw)) for n,k,r,c,raw in rows if raw and json.loads(raw)['executed']}
    check(len(done)==541 and {p['slot'] for p in ck['records']}==set(done)-{SLOT}
          and all(done[p['slot']][1]['run_id']==p['token'] and digest(done[p['slot']][1])==p['result_digest']
                  for p in ck['records']), '既有结果、数量或运行号变化')
    counts = Counter(k for k,_ in done.values())
    check(counts==dict(original=306, diagnostic=163, retest=72), '实录分类不符')
    budget = history(out.parent/'Q28-R1-budget.jsonl', True)
    top = budget[-1]['data']
    check(budget[-1]['hash']==HEAD and top['point']=='派发前' and top['source']==SOURCE
          and top['slot']==SLOT and top['time_limit_ns']==100800000000000 and top['limit']==200*2**30
          and top['used_ns']==ticket['used_ns']==ck['representative']['used_ns']==82813997307830
          and top['completed']==359 and budget[-2]['hash']==ticket['budget'], '预算链或起点变化')
    start, end = entered[-4]['ns'], entered[-2]['ns']
    elapsed = end-start
    check(elapsed==250556683692 and entered[-4]['event']=='开始' and entered[-2]['event']=='归档对账',
          '起止单调时刻变化')
    missing = [out/'summary.json', out/'next-stage.json', out/'timing/4259.ready', out/'timing/4259.json',
               out/'verified/position-4259.json', out/'verified/replay-4259.json', EVIDENCE/'position-4259.json',
               EVIDENCE/f'checkpoint-R1-{SOURCE}.json']
    check(not any(os.path.lexists(p) for p in missing) and not (out/'pause').stat().st_size, '关段或回执状态变化')
    return dict(previous=old.name, checkpoint=digest(ck), actual_records=counts, previous_records=540,
                attempt_rows=len(a1), executed_locked=len(done), committed_slot=SLOT, result=digest(result),
                platform=result['platform'], algorithm=result['algorithm'], triggered=result.get('triggered'),
                pending_attempts=0, summary=False, tenth_check_due=360, actual_started_ns=start, posted_ns=end,
                receipt_ns=elapsed, prior_used_ns=top['used_ns'], spent_including_attempt_ns=top['used_ns']+elapsed,
                remaining_ns=top['time_limit_ns']-top['used_ns']-elapsed, budget_head=HEAD,
                charged_in_official_budget=False, deployments=deployed, files_checked_per_copy=413,
                implementation=ticket['implementation'], revision=ticket['revision'])


def partition_reason(raw, glog, off):
    from representative_wait_window import branch_rows
    check(type(off) is int and 0<off<len(raw) and raw[off-1]==10, '原始日志偏移无效')
    left, right = branch_rows(raw[:off], native=True), branch_rows(raw[off:], native=True)
    source = branch_rows(glog, native=False)
    equal = [q[1] for q in left+right]==[q[1] for q in source]
    # 另用更严格的解析器识别被原前缀规则跳过的控制行和半行。
    check(len(parse(raw,True))==len(left)+len(right) and len(parse(glog,False))==len(source),
          '两种控制标记扫描结果不符')
    return dict(before=len(left), after=len(right), glog=len(source), equal=equal, tail_bytes=len(raw)-off,
                before_empty=not left, after_empty=not right, disagreement=not equal,
                final_native_line=left[-1][0] if left else None, final_glog_line=source[-1][0] if source else None,
                final_newlines=[raw.endswith(b'\n'),glog.endswith(b'\n')])


def prefix(branches, markers, errors, waits, wire):
    """只在实收的每一项均有唯一时间界时定位首个空缺。末轮必须保留，不能解释为帧后。"""
    check(len(branches)==len(markers)==len(errors)+1 and len(errors)==len(wire[CODE])
          and sum(b['index'] is not None for b in branches)==len(waits)+1
          and len(waits)==len(wire[WAIT])>0 and branches[-1]['index'] is not None, '缺口不是候选末轮 E 和 W')
    check(all(r['cycle']==b['cycle']==i and r['line']==b['lines'][0][0] and r['code']==b['code']
              and r['before'] and r['begin_ns'] and r['end_ns']==b['lines'][0][2] for i,(r,b) in
              enumerate(zip(markers,branches),1)), '原控制分支与同线程前界错位')
    ordered = strict_order([(b['code'],b['index']) for b in branches[:-1]], errors, waits)
    used = Counter()
    events = []
    margins = {k:[] for k in (CODE,WAIT)}
    for i,b in enumerate(branches[:-1]):
        r = markers[i]
        for topic in ((CODE,) if b['index'] is None else (CODE, WAIT)):
            j = used[topic]
            rec,t,prev,stamp = wire[topic][j]
            point = (errors if topic==CODE else waits)[j]
            meta = rec['q26_observer']
            ns = meta['source_timestamp_ns']
            lo, hi = (r['begin_ns'],r['end_ns']) if topic==CODE else (b['lines'][-1][2],markers[i+1]['begin_ns'])
            check(type(ns) is int and lo+1000 < ns < hi, f'{topic} 在周期 {i+1} 的发布时刻不在唯一原序区间内')
            check(rec['sequence']==point['sequence'] and rec['monotonic_ns']==point['monotonic_ns']
                  and prev<point['monotonic_ns']<stamp and point['frame_ms']==t, '投影与实收不符')
            margins[topic].append((ns-lo-1000, hi-ns))
            used[topic]+=1
            events.append(dict(cycle=i+1, topic=topic, ordinal=j+1, sequence=rec['sequence'], frame_ms=int(t),
                        wire_ns=point['monotonic_ns'], observed_ms=rec['observed_sdk_ms'], prev_ns=prev,
                        stamp_ms=point.get('stamp_ms'), payload_sha256=digest(rec['cdr_zlib']),
                        observer={k:meta[k] for k in META}))
    margin = {k:dict(lower_ns=min(a for a,_ in v), upper_ns=min(b for _,b in v)) for k,v in margins.items()}
    return events, dict(order=ordered, margin=margin, last_pair=events[-2:], observed_only=True,
                        full_window_passed=False, missing_cycle=branches[-1]['cycle'],
                        identity=sequences({k:[v[0]['q26_observer'] for v in a] for k,a in wire.items()}))


def observed(run, out, stop):
    from block_boundary import bounds
    from wait_source_review import _hold
    file, = run.path.glob('glog/*/move_base/move_base_2*')
    raw, glog = (run.path/'native-planning.log').read_bytes(), file.read_bytes()
    indices = counter_log(run.path)[2]
    collector = Collector()
    rows, errors, waits, last = read_monitors(run, indices, stop['dispatch_ms'], observe=monitor, collect=collector.record)
    stamp = last['monotonic_ns']
    claim = read(run.path/'formal-finished.json')['pause']
    limits = {}
    lo, hi, n = bounds(out,TOKEN,SLOT,stamp,clock_limits=limits)
    check(n==stop['clock_samples'] and [lo,hi]==stop['end_wall_bounds_ns'] and limits==stop['clock_limits']
          and len(rows)==stop['frames'] and stop['stamp']==stamp and digest([errors,waits])==stop['sequence_sha256']
          and last['planning_log_read']==stop['transfer'], '两次取证的时钟或原序回调变化')
    off = last['planning_log_read']['offset']
    why = partition_reason(raw,glog,off)
    check(why['equal'] and why['before']==why['glog']==5234 and why['after_empty']
          and why['tail_bytes']==6748, '引起停派的原谓词变化')
    cycles, window = log_window(raw,glog,off,(lo,hi))
    check(window==stop['window'] and not window['unread_before_end'] and not window['after_end_rows'],
          '不能将已读等待挪到末帧之外')
    branches = _branches(parse(glog,False), cycles, window)
    markers = pairs(raw,glog,off,(lo,hi))
    data, part = prefix(branches, markers, errors, waits, collector.wire)
    # 这里只检查已有实收项。末次未收的 E/W 不加到任何回调列表。
    summary = _check_events(branches[:-1],data,rows,claim,(lo-stamp,hi-stamp),lo,limits)
    check(not summary['conflicts'] and summary['cycles']==len(errors) and summary['waits']==len(waits)
          and stop['source_time']['publishers']['ok'] and not stop['source_time']['ok'], '实收前缀存在其他时序冲突')
    offsets = summary['source_offsets_ns']
    lower = min(lo, stamp+offsets[0], *stop['dispatch_wall_bounds_ns'])
    upper = max(hi, stamp+offsets[1], *stop['dispatch_wall_bounds_ns'])
    check(markers==pairs(raw,glog,off,(lower,upper)), '扩大时钟不确定区间后出现末帧歧义')
    ms = stop['pause']['anchors']['freeze_frozen']
    held = [e for e in data if e['topic']==WAIT and e['stamp_ms']==ms]
    frozen = Counter((_hold(claim, offsets, e['observer']['source_timestamp_ns'], True),
                      _hold(claim, offsets, e['observer']['take_mono_ns'], False),
                      _hold(claim, offsets, e['wire_ns'], False)) for e in held)
    final = markers[-1]
    before = branches[-1]['lines'][-1]
    check(final['code']==4 and before[1]==3274 and final['cycle']==len(cycles)==1822
          and final['end_ns']+1000<lower and before[2]+1000<lower, '末轮 E 调用或等待日志边界异常')
    part.update(rounds=summary['observed_rounds'], raw_callbacks=len(data), source_sha256=digest(data),
                min_margins=summary['minimum_margins'], pause=summary['pause'], received_reverse=summary['received_reverse'],
                frozen_stamp_ms=ms, frozen_stamps=[dict(source=a,take=b,wire=c,count=n)
                                                  for (a,b,c),n in sorted(frozen.items())])
    terminal = dict(marker=final, lines=branches[-1]['lines'], conservative_bounds_ns=[lower, upper],
                    min_before_end_ns=dict(error_log=lower-final['end_ns']-1000,wait_log=lower-before[2]-1000),
                    error_call_before_end=True, wait_call_before_end=None, wait_after_entry_published=None,
                    received_time_known=False, attribution=None,
                    note='3204 与 3226 可夹定 E 调用。3274 只证明进入等待分支。无对应实收，不能断言两者均已发送、丢弃或在帧后接收。')
    return dict(partition=why, observed_prefix=part, missing=terminal)


def audit():
    from history import RecordedRun
    out, old = map(source_directory, (SOURCE,PREVIOUS))
    path = out/'S/runs/tad-sim/runs'/TOKEN
    ck = read(EVIDENCE/f'checkpoint-R1-{PREVIOUS}.json')
    original = read(HERE/'wait-stopped-4259.json')
    check(digest(original)==STOPPED and original['unresolved'] and not original['allow_continue'],
          '缺少原始异常报告')
    check(digest(read_stopped.inspect(SOURCE,SLOT,TOKEN,MANIFEST))==STOPPED, '未通过原件独立复算')
    state = read_stopped.snapshot(out,path,SLOT,TOKEN)
    with (path/'.writer').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH|fcntl.LOCK_NB)
        check(state==read_stopped.snapshot(out,path,SLOT,TOKEN), '原件变化')
        bound = bindings(out,path,out/DB)
        check(digest(bound)==FILES, '停派时文件摘要不符')
        actual = account(out,old,ck)
        facts = observed(RecordedRun(path),out,original)
        check(state==read_stopped.snapshot(out,path,SLOT,TOKEN) and bound==bindings(out,path,out/DB),
              '复核期间单车、票据、日志或账本变化')
    scope = dict(read_stopped.SCOPE, scope='只读核对前一关闭库与本次停派库。未写台账或预算，未补封，不构成准入。')
    return dict(**scope, source=SOURCE, slot=SLOT, token=TOKEN, manifest=MANIFEST,
                stopped_sha256=STOPPED, bindings_sha256=FILES, bindings=bound, status=actual, **facts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='只核对保留的停派旁证')
    args = parser.parse_args()
    try:
        doc = audit()
        if args.check:
            check(digest(doc)==digest(read(HERE/'wait-stop-4259.json')), '重新取证与已保存的旁证不一致')
            print('4259 停派旁证相符，仍禁止放行', digest(doc))
        else:
            print(json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2))
    except read_stopped.FAILURES as exc:
        parser.exit(2, f'4259 无法复核，保留停派。{exc}\n')
    raise SystemExit(1)  # 相符的停派旁证也不是准入
