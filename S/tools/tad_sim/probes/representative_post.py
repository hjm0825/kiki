"""逐车复核规划日志及原生模块时序。按场地核对实际加载的环境文件。"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time

from formal import BATCH, digest, require
from formal_scene import BUNDLE
import formal_stop
from history import read_run
from probes.formal_log_receipt import review
from probes.formal_migration_check import world
from release_store import digest_file
from representative import read
from representative_guard import events

PILOT_FILES = {'pilot.py','pilot_business.py','pilot_events.py','pilot_yard.py','batch_runtime.py'}
STOP_ENV = '8009fa783c253ffb4f3df9c5f3135da8f3faecc0e6f52fc99300857b790ac3fb'
CHANNELS = ('P1_Planning','C1_Control','Traffic','Enviroment')


def verify_environment(root, migration, manifest):
    """复算 Control.resources 的两份文件集，须符合条件、场地和本次部署。"""
    standard, files = world(root)
    require(standard == migration['environment'] and len(files)==47 and PILOT_FILES<=files.keys(),
            '正式采样的部署文件不符')
    snap, ref = manifest['snapshot'], manifest['campaign']
    require(ref['batch']==BATCH, '非正式批次')
    if ref['cid'] == formal_stop.CID:
        subset = [(n,v) for n,v in files.items() if n not in PILOT_FILES]
        expected = hashlib.sha256(json.dumps(subset).encode()).hexdigest()
        require(snap['bundle_id']==formal_stop.HASHES[0] and expected==STOP_ENV and
                manifest['formal'].get('strict_stop') is True, '禁借场地或执行环境变化')
    else:
        require(snap['bundle_id']==BUNDLE and not manifest['formal'].get('strict_stop'),
                '非本段地图或禁借身份错配')
        expected = standard
    require(snap['environment_sha256']==expected, '执行环境摘要变化')
    return expected


def deployment_environment(root, ticket, manifest):
    """新部署由闭账凭证、分段范围和实际文件共同核对，不将旧环境当成新环境。"""
    from formal import implementation
    from representative_cases import SEGMENTS, active_row, driver
    from representative_transition import environments, environment
    ref, snap = manifest['campaign'], manifest['snapshot']
    info = manifest['formal']
    versions, _ = environments(root)
    stage = ticket['stage_index']
    require(type(stage) is int and 0<=stage<len(SEGMENTS) and ref['batch']==BATCH
            and ticket['preview_only'] is False and ref['cid'] in ticket['scope']
            and ref['cid']==info['condition_sha256'] and info['condition_id'][:3] in SEGMENTS[stage]
            and ticket['implementation']==implementation(root) and versions==ticket['environments'],
            '正式部署、阶段或条件不符')
    row = active_row(manifest)
    stop = ref['cid']==formal_stop.CID
    expected_map = driver(row).hashes(row)[0] if row else formal_stop.HASHES[0] if stop else BUNDLE
    require((row is not None)==(stage>0) and snap['bundle_id']==expected_map
            and info.get('strict_stop',False) is stop, '实际场地、方向或禁借身份变化')
    expected = environment(versions,expected_map)
    require(snap['environment_sha256']==expected,'实际部署的环境摘要变化')
    return expected


def timings(run, proof, native, pressure):
    token, n = proof['token'], proof['slot']
    manifest = run.manifest
    end = manifest['last_ms']
    stream = run.channel('diagnostics',0,end)
    require(stream['status']=='ok' and len(stream['samples'])==manifest['frame_count']==1+end//50,
            '协调器诊断帧缺失')
    rows = []
    for i, sample in enumerate(stream['samples']):
        v = sample['value']
        msg = v['packet']
        at = 50*i
        require(at==sample['sim_ms']==sample['sample_ms']==msg['stepMessage']['timestamp'] and
                sample['source']=='coordinator' and not sample['gaps'], '协调器诊断帧序')
        modules = [[s['name'],s['elapsedTime']] for s in msg['moduleStatus']]
        if at == end:
            tail = dict(at=at,code=msg['ec'],total_ms=msg['totalTimeCost'],modules=modules)
            break
        by_name = dict(modules)
        require(msg['ec']==0 and len(modules)==len(CHANNELS) and set(by_name)==set(CHANNELS)
                and all(type(x) is int and x>=0 for x in by_name.values()), '模块时序缺失')
        rows.append((at,v['monotonic_ns'],msg['totalTimeCost'],*(by_name[k] for k in CHANNELS)))
    require(rows and all(r[1]<s[1] for r,s in zip(rows,rows[1:])), '协调器时序倒退')
    peaks = {}
    for col, key in enumerate(('total',*CHANNELS),2):
        vals = [r[col] for r in rows]
        peaks[key] = dict(max_ms=max(vals),first_at=50*vals.index(max(vals)),
                          above_500_ms=sum(x>500 for x in vals))
    trace = []
    for j,row in enumerate(rows):
        if row[2]<400 and row[-1]<25:
            continue
        t = row[0]
        frames = [run.at(k,observed=True) for k in (t,t+50)]
        require(all(v['status']=='ok' and not v['gaps'] and v['sample_ms']==t+50*i
                    for i,v in enumerate(frames)), '峰值回读帧缺失')
        a,b = [v['frame'] for v in frames]
        lo, hi = a['monotonic_ns'], b['monotonic_ns']
        prior = rows[j-1][1] if j else lo
        waits = Counter((name,where) for seq in (pressure,native)
                        for stamp,*_,stuck in seq['uninterruptible']
                        if min(prior,lo)<=stamp<=max(row[1],hi) for name,pid,tid,where in stuck)
        def motion(f):
            return dict(speed=f['speed'],accepted=f['control']['accepted'],age=f['control'].get('lease_age'))
        trace.append(dict(at_ms=t,total_ms=row[2],modules=dict(zip(CHANNELS,row[3:])),
                          prior_diag_ms=(row[1]-prior)/1e6,step_ms=(hi-lo)/1e6,current=motion(a),
                          following=motion(b),waits=[[k,l,c] for (k,l),c in sorted(waits.items())]))
    return dict(slot=n,origin=pressure['stage'],token=token,manifest=proof['manifest'],
                platform=proof['platform'],samples=len(rows)+1,regular_frames=len(rows),peaks=peaks,
                terminal=tail,trace=trace,native_observations=len(native['samples']),
                native_d=len(native['uninterruptible']))


def save(path,data):
    require(not path.is_symlink(), '凭证路径异常')
    with path.open('x') as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
    require(read(path)==data, '凭证回读不符')


def audit(out, evidence, slot, token):
    replay = read(out/'verified'/f'replay-{slot}.json')
    entry = replay['entry']
    run = read_run(out/'S/runs/tad-sim/runs',token)
    m = run.manifest
    require(entry['origin']==out.name and entry['slot']==slot and
            digest_file(run.path/'manifest.json')==entry['manifest'] and
            entry['campaign']==m['campaign'] and token==replay['token']==m['run_id'] and
            m['recording']=='locked' and m['status']=='complete', '日志身份、归档或来源不符')
    ticket = read(out/'prepare')
    if 'implementation' in ticket:
        require(ticket==read(out/'dispatch') and ticket['out']==out.name,'派车凭证变化')
        expected = deployment_environment(out/'S',ticket,m)
    else:
        expected = verify_environment(out/'S',read(evidence/'log-migration.json'),m)
    log = review(run)
    require(log['slot']==slot and log['manifest']==entry['manifest'] and log['environment']==expected,
            '逐帧日志环境不符')
    pressure, native = [read(out/k/f'{slot}-{token}.json') for k in ('pressure','native-waits')]
    require(all(p['stage']==out.name and p['token']==token and p['slot']==slot and p['samples']
                for p in (pressure,native)), '旁路监测身份不符或无样本')
    samples = [v for v in pressure['samples'] if v[17]>0 and v[19]>0]
    if samples:
        log['stamps'] = dict(count=len(samples),growth=samples[-1][17]-samples[0][17],
                             distinct_access_ns=len({v[19] for v in samples}))
    timing = timings(run,dict(log,platform=replay['platform']),native,pressure)
    require(timing['samples']==log['frames'], '时序和日志帧数不同')
    save(evidence/f'log-receipt-{slot}.json',log)
    save(out/'timing'/f'{slot}.json',timing)


def receipt(out, evidence, ticket, slot, token):
    """独立读回上次实录、回放、时序和规划日志。只引用当前隔离副本。"""
    replay = read(out/'verified'/f'replay-{slot}.json')
    doc = read(out/'verified'/f'position-{slot}.json')
    timing = read(out/'timing'/f'{slot}.json')
    log = read(evidence/f'log-receipt-{slot}.json')
    entry = replay['entry']
    require(doc.get('run_id',doc.get('original'))==token and digest(doc)==replay['proof']
            and doc['result_sha256']==entry['result'] and doc['archive_sha256']==entry['archive']
            and digest_file(out/'S/runs/tad-sim/runs'/token/'manifest.json')==entry['manifest'],
            '前车位置凭证或实录身份不符')
    require(ticket['out']==entry['origin']==timing['origin']==out.name and
            token==replay['token']==timing['token']==log['token'] and
            slot==entry['slot']==timing['slot']==log['slot'] and
            timing['platform']==replay['platform'] and
            entry['manifest']==timing['manifest']==log['manifest'] and
            log['frames']==timing['samples']>0 and
            50*(log['frames']-1)==timing['terminal']['at']==replay['mapping']['last'] and
            set(map(str,replay['mapping'].values()))==set(replay['samples']), '车间复核凭证错配')
    return dict(slot=slot,token=token,ticket=digest(ticket),manifest=entry['manifest'],
                replay=digest(replay),timing=digest(timing),log=digest(log))


def complete(out, evidence, slot, token):
    """先完整回读，再发布就绪文件。绝不以正在写入的时序文件存在为准。"""
    proof=receipt(out,evidence,read(out/'dispatch'),slot,token)
    path=out/'timing'/f'{slot}.ready'
    tmp=path.with_suffix('.part')
    save(tmp,proof)
    os.link(tmp,path)
    tmp.unlink()


def inputs_complete(out, slot, token):
    # audit、pressure 和 native 用独占创建后逐段写 JSON，半份文件还没有可读完的对象。
    paths=[out/'verified'/f'replay-{slot}.json',
           *(out/k/f'{slot}-{token}.json' for k in ('pressure','native-waits'))]
    for path in paths:
        try:
            read(path)
        except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
            return False
    return True


def follow(out, evidence):
    os.nice(17)
    require(out.resolve(strict=True)==out and out.parent==Path.cwd()/'S/runs'
            and evidence.resolve(strict=True)==Path.cwd()/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal'
            and not (out/'after.json').exists(), '复核路径不符')
    (out/'timing').mkdir()
    processed = set()
    deadline = None
    while True:
        log = events(out)
        last = log[-1]
        stopped = last['event'] in ('暂停','停派','异常','录制无进展','本段结束') or (out/'after.json').exists()
        pending = [(e['slot'],e['token']) for e in log if e['event']=='回读' and e['slot'] not in processed]
        if stopped:
            if not pending:
                print('复核结束',len(processed),flush=True)
                return
            deadline = deadline or time.monotonic()+300
            require(time.monotonic()<deadline,'仍有待核档案 '+str(pending[:2]))
        if pending and (stopped or last['event']=='等待前车复核'):
            slot, token = pending[0]
            require(stopped or (slot,token)==(last['slot'],last['token']), '车间复核顺序或运行号错配')
            if inputs_complete(out,slot,token):
                audit(out,evidence,slot,token)
                complete(out,evidence,slot,token)
                processed.add(slot)
                print('逐帧核对',slot,token,flush=True)
                continue
        time.sleep(1 if pending else 5)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('evidence',type=Path)
    args = parser.parse_args()
    follow(args.directory,args.evidence)
