"""用当前正式 LP 逐帧复核入口检查 3943 保存的前缀。缺少在线回执须被拒绝。"""
from contextlib import closing
from collections import Counter
import json
import sqlite3
from types import SimpleNamespace

from audit_incident import P, HERE, SOURCE, TOKEN, blocks, digest_file, digest, lp, read, rejected, require
from representative_business_findings import frame
from representative_lp_receipt import Audit


def inspect():
    record = read(HERE/'audit.json')
    m = read(P/'manifest.json')
    require(record['source']==SOURCE.name and record['allow_continue'] is False
            and record['ledger']['interrupted']['run_id']==m['run_id']==TOKEN
            and record['raw_files']['manifest.json']['sha256']==digest_file(P/'manifest.json')
            and m['status']=='interrupted' and (P/'history.db-wal').stat().st_size==0
            and not (P/'history.db-journal').exists(), '原件或日志变化')
    run = SimpleNamespace(path=P,run_id=TOKEN,manifest=m)
    probe = Audit(run)
    spawn = record['committed_prefix']['restart'][-1]
    native, = (f for f in (P/'glog').rglob('*.'+str(spawn['new_pid'])) if f.is_file() and not f.is_symlink())
    files = [native,P/'history.db',P/'sdk.blocks',P/'module-readback.json',P/'planning-processes.json',
             P/'planning-registration.json']
    require(all(record['raw_files'][str(f.relative_to(P))]['sha256']==digest_file(f) for f in files),
            '前缀或规划日志摘要变化')
    lines = native.read_text().splitlines()
    inputs = [i for i,line in enumerate(lines,1) if '[onPlanningInput] 收到规划输入' in line]
    empty = [i for i,line in enumerate(lines,1) if '[onPlanningInput] global_plan_为空' in line]
    require(len(inputs)==len(empty)==26 and all(a<b for a,b in zip(inputs,empty))
            and not any('发布PlanningResult' in line for line in lines),'原生日志与观测不匹配')
    wire = Counter()
    before = Counter()
    samples = []
    topics = (lp.INPUT,*lp.OUTPUT,'/move_base/GlobalPlanner/plan','/planning/global_path','/global_route_path')
    selected = {'motion','control','decision','plan',*('wire:'+topic for topic in topics)}
    with closing(sqlite3.connect((P/'history.db').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        for t,ref in db.execute('SELECT t,block FROM frames ORDER BY t'):
            parts,gaps = blocks.read(P,db,ref,t,selected)
            require(not gaps, '重启复核所需通道缺失')
            f = blocks.unpack(parts)
            f.setdefault('wire',{})
            v = frame(f)
            probe.step(f,v,f['control'].get('lease_age'))
            for topic in topics:
                (wire if t>=spawn['ms'] else before)[topic] += len(f['wire'].get(topic,()))
            if t>=probe.reports.get('sent',{}).get('ms',float('inf')):
                samples.append(v)
    require(probe.phase=='starting' and probe.last==51550 and
            list(probe.reports.values())==record['committed_prefix']['restart']
            and [wire[t] for t in topics]==[30,0,0,0,0,13], '重启阶段或通道变化')
    blocked = rejected('LP 故障注入已开始但未完整重启并读回',probe.finish)
    metrics=[]
    for rec in record['ledger']['new']:
        n=rec['proof']['slot']
        value=read(SOURCE/'verified'/f'position-{n}.json')['result']
        require(digest(value)==rec['original_result'],'原始判定变化')
        failed = {k:{f:value['metrics'][k][f] for f in ('ms','unit','value') if f in value['metrics'][k]}
                  for k,result in value['verdicts'].items() if result=='失败'}
        require(set(failed)==({'cpu_pct','jerk','planning.p95'} if n==3921 else {'cpu_pct','jerk'}),
                '失败项变化')
        metrics.append(dict(slot=n,reason=value['reason'],failed=failed))
    return dict(source=SOURCE.name,token=TOKEN,diagnostic_only=True,allow_continue=False,
                audit_sha256=digest_file(HERE/'audit.json'),new_verified_metrics=metrics,
                last_ms=probe.last,phase=probe.phase,trajectory=probe.trajectory,marks=probe.marks,
                stop_confirmed_ms=probe.stop,frame_count_from_signal=len(samples),
                maximum_abs_speed_from_confirmed_stop=max(abs(s['speed']) for s in samples if s['ms']>=probe.stop),
                before_spawn_wire=before,from_spawn_wire=wire,log=str(native.relative_to(P)),
                received_input_lines=inputs,empty_global_plan_lines=empty,completion_refusal=blocked)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
